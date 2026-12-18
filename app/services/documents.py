import asyncio
import time
from typing import Any
from uuid import UUID, uuid4

from fastapi import HTTPException, UploadFile, status
from tortoise.transactions import in_transaction

from app.core import config, default_logger
from app.core.storage import ALLOWED_MIME_TYPES, detect_file_type
from app.dtos.documents import DocumentResponse, OcrResultSummary
from app.models.documents import DocType, Document, OcrResult, QualityStatus
from app.models.enums import JobStatus
from app.models.users import User
from app.repositories.document_repository import DocumentRepository
from app.services import ocr_text_match
from app.services.medications import create_from_parsed
from app.services.ocr_client import OcrClient, OcrOutput
from app.services.ocr_v97 import V97PrescriptionParser
from app.services.ocr_yejin import ENGINE_MODEL, brief, drop_noise_items, link_items, name_candidates
from app.services.prescription_parser import ParsedItem, PrescriptionParser, get_prescription_parser
from app.services.privacy import mask_pii
from app.services.recovery import fail_stale_documents

# 임시 기준값: OCR 평균 신뢰도가 이보다 낮으면 재촬영 권장. OCR 테스트 후 조정 (논의 안건 보류 항목)
LOW_QUALITY_CONFIDENCE = 0.7
OCR_FAILED_MESSAGE = "사진 인식 서버에서 결과를 받지 못했어요. 잠시 후 다시 시도해 주세요."
PARSE_FAILED_MESSAGE = "사진은 읽었지만 내용을 정리하지 못했어요. 다시 시도해 주세요."
OCR_CONCURRENCY = 5  # 한 번에 올릴 수 있는 최대 장수(UPLOAD_MAX_FILES)와 같게
_READ_CHUNK = 1024 * 1024


class DocumentService:
    def __init__(self):
        self.repo = DocumentRepository()

    async def upload(
        self, user: User, files: list[UploadFile], doc_type: DocType
    ) -> tuple[UUID, list[Document], dict[int, bytes]]:
        """검증 후 문서 행만 만들고, 이미지 바이트는 디스크에 쓰지 않고 OCR 단계로 넘긴다 (즉시 파기)."""
        if not files:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="업로드된 파일이 없습니다.")
        if len(files) > config.UPLOAD_MAX_FILES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"한 번에 최대 {config.UPLOAD_MAX_FILES}장까지 업로드할 수 있습니다.",
            )

        # 전부 검증한 뒤에 기록 (일부만 등록되는 상황 방지)
        validated = [await self._read_and_validate(f) for f in files]
        upload_group_id = uuid4()
        documents: list[Document] = []
        contents: dict[int, bytes] = {}
        async with in_transaction():
            for content, mime, _ext in validated:
                document = await self.repo.create(
                    user=user,
                    upload_group_id=upload_group_id,
                    doc_type=doc_type,
                    mime_type=mime,
                    file_size=len(content),
                )
                documents.append(document)
                contents[document.id] = content
        return upload_group_id, documents, contents

    async def _read_and_validate(self, file: UploadFile) -> tuple[bytes, str, str]:
        max_bytes = config.UPLOAD_MAX_FILE_SIZE_MB * 1024 * 1024
        chunks: list[bytes] = []
        size = 0
        while chunk := await file.read(_READ_CHUNK):
            size += len(chunk)
            if size > max_bytes:
                raise HTTPException(
                    status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                    detail=f"파일당 최대 {config.UPLOAD_MAX_FILE_SIZE_MB}MB까지 업로드할 수 있습니다.",
                )
            chunks.append(chunk)
        content = b"".join(chunks)
        if not content:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="빈 파일은 업로드할 수 없습니다.")

        detected = detect_file_type(content[:16])
        if detected is None:
            raise HTTPException(
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                detail=f"지원하지 않는 파일 형식입니다. 허용: {', '.join(ALLOWED_MIME_TYPES)}",
            )
        mime, ext = detected
        return content, mime, ext

    async def get_document(self, user: User, document_id: int) -> Document:
        # 조회 시점에도 멈춘 작업을 정리 (워커가 재시작돼도 '처리 중'에 계속 머물지 않게)
        await fail_stale_documents(id=document_id, user_id=user.id)
        document = await self.repo.get_for_user(user.id, document_id)
        if document is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="문서를 찾을 수 없습니다.")
        return document

    async def list_documents(self, user: User, upload_group_id: UUID | None, limit: int) -> list[Document]:
        await fail_stale_documents(user_id=user.id)
        return await self.repo.list_for_user(user.id, upload_group_id, limit)

    async def delete_document(self, user: User, document_id: int) -> None:
        document = await self.get_document(user, document_id)
        await self.repo.soft_delete(document)

    async def to_response(self, document: Document) -> DocumentResponse:
        ocr = await self.repo.latest_ocr_result(document.id)
        return self._build_response(document, ocr)

    async def to_responses(self, documents: list[Document]) -> list[DocumentResponse]:
        ocr_map = await self.repo.latest_ocr_results([d.id for d in documents])
        return [self._build_response(d, ocr_map.get(d.id)) for d in documents]

    @staticmethod
    def _build_response(document: Document, ocr: OcrResult | None) -> DocumentResponse:
        response = DocumentResponse.model_validate(document)
        response.ocr_result = OcrResultSummary.model_validate(ocr) if ocr else None
        return response


async def process_documents(
    contents: dict[int, bytes], ocr_client: OcrClient, parser: PrescriptionParser | None = None
) -> None:
    """업로드 응답 후 백그라운드에서 실행: 문서별 OCR → 처방 항목 정리 → 약 매칭 → 상태 갱신.
    여러 장이면 외부 OCR 호출만 동시에 실행하고(대기 시간 = 가장 느린 1장 수준), DB 저장은 문서 순서대로 한다.
    이미지 바이트는 이 함수가 끝나면 메모리에서 사라진다 (서버 미보관)."""
    parser = parser or get_prescription_parser()
    try:
        documents = [d for doc_id in contents if (d := await _start(doc_id)) is not None]
        semaphore = asyncio.Semaphore(OCR_CONCURRENCY)

        async def recognize(document: Document) -> tuple[OcrOutput | BaseException, int]:
            async with semaphore:
                started = time.perf_counter()
                try:
                    output: OcrOutput | BaseException = await ocr_client.recognize(
                        contents[document.id], document.mime_type
                    )
                except Exception as exc:  # noqa: BLE001 - 문서별 실패로 기록
                    output = exc
                return output, int((time.perf_counter() - started) * 1000)

        results = await asyncio.gather(*(recognize(d) for d in documents))
        for document, (output, ocr_ms) in zip(documents, results, strict=True):
            await _finish(document, output, ocr_ms, ocr_client, parser)
    finally:
        contents.clear()


async def process_document(document_id: int, content: bytes, ocr_client: OcrClient, parser: PrescriptionParser) -> None:
    """문서 1장 처리 (process_documents와 같은 흐름)."""
    await process_documents({document_id: content}, ocr_client, parser)


async def _start(document_id: int) -> Document | None:
    document = await DocumentRepository().get(document_id)
    if document is None or document.status != JobStatus.PENDING:
        return None
    document.status = JobStatus.PROCESSING
    await document.save(update_fields=["status"])
    return document


def _barcode_item(barcode_hits: list[dict[str, Any]], engine_hits: list[dict[str, Any]]) -> ParsedItem:
    """바코드로 찾은 제품 항목. 이름 엔진이 다른 제품을 1순위로 찾았으면 두 쪽 후보를 함께 보여 주고 사용자 확인을 받는다
    (바코드 숫자를 잘못 읽어 다른 실제 제품 코드가 된 경우 대비)."""
    top = barcode_hits[0]
    seqs = {h["item_seq"] for h in barcode_hits}
    usable = [h for h in engine_hits if not h.get("selection_blocked")]
    conflict = bool(usable) and str(usable[0]["item_seq"]) not in seqs
    others = [brief(h) for h in usable if str(h["item_seq"]) not in seqs][:3] if conflict else []
    return ParsedItem(
        raw_text=f"바코드 {', '.join(top['barcodes'])}",
        raw_name=top["name"],
        engine_candidates=barcode_hits + others,
        unconfirmed_fields=["drug_name"] if conflict else [],
    )


async def _package_without_name(items: list[ParsedItem], pages: list[dict[str, Any]]) -> tuple[list[ParsedItem], str]:
    """이름 엔진이 제품을 못 찾은 포장 사진: 이름 복원 → 성분표 매칭 순서로 후보를 찾아 사용자 확인 요청.
    둘 다 없으면 문장 조각·회사명이 약 항목으로 생기지 않게 정리만 한다."""
    rescued = await ocr_text_match.rescue_candidates(pages)
    if rescued:
        label = f"{rescued[0]['name']} (제품명 확인 필요)"
        item = ParsedItem(raw_text=label, raw_name=label, engine_candidates=rescued, unconfirmed_fields=["drug_name"])
        return [item], ocr_text_match.MODEL
    text_hits, info = await ocr_text_match.text_candidates(pages)
    if text_hits:
        words = "·".join(info.get("ingredients") or [])
        label = f"{words} 성분 약 (제품명 확인 필요)" if words else "제품명 확인 필요"
        item = ParsedItem(raw_text=label, raw_name=label, engine_candidates=text_hits, unconfirmed_fields=["drug_name"])
        return [item], ocr_text_match.MODEL
    return drop_noise_items(items), ""


async def _finish(
    document: Document,
    output: OcrOutput | BaseException,
    ocr_ms: int,
    ocr_client: OcrClient,
    parser: PrescriptionParser,
) -> None:
    ocr_failed = isinstance(output, BaseException)
    try:
        if isinstance(output, BaseException):
            raise output

        # 개인정보(주민번호·전화번호·환자명) 가린 텍스트만 저장, CLOVA 원본 응답은 저장하지 않음
        masked_text = mask_pii(output.full_text) or ""
        ocr_result = await OcrResult.create(
            document=document,
            engine=output.engine,
            raw_response=None,
            full_text=masked_text,
            avg_confidence=output.avg_confidence,
            ocr_ms=ocr_ms,
        )

        # OCR 텍스트 → 처방 항목 정리 (규칙 기반 / LLM 교체 가능) → 약 매칭 → medications 생성
        parse_started = time.perf_counter()
        # CLOVA 응답에 OCR 파트 v9.7 결과가 있으면 그 약 후보를 사용 (원본 응답은 여기서만 쓰고 저장 안 함)
        v97 = output.raw_response.get("v97") if output.raw_response else None
        doc_parser: PrescriptionParser = V97PrescriptionParser(v97) if v97 and v97.get("medications") else parser
        parsed = await doc_parser.parse(masked_text)
        parse_model = doc_parser.model
        clova = output.raw_response.get("clova") if output.raw_response else None
        if clova:
            # OCR 파트 Raw V2.2 엔진: DB 제품 사전으로 약 이름 후보를 찾아 파서 항목에 붙이고, 놓친 약은 추가
            hits, pages = await name_candidates(clova)
            package = document.doc_type == DocType.DRUG_PACKAGE or (v97 or {}).get("detected_type") == "packaging"
            # 포장 사진: 바코드(표준코드)가 DB와 일치하면 그 제품으로 정한다 (이름 엔진보다 우선)
            barcode_hits = await ocr_text_match.barcode_candidates(pages) if package else []
            if barcode_hits:
                parsed.items = [_barcode_item(barcode_hits, hits)]
                parse_model = f"{doc_parser.model}+{ocr_text_match.BARCODE_MODEL}"
            elif hits:
                parsed.items = link_items(parsed.items, hits, pages, package=package)
                parse_model = f"{doc_parser.model}+{ENGINE_MODEL}"
            elif package:
                parsed.items, model = await _package_without_name(parsed.items, pages)
                if model:
                    parse_model = f"{doc_parser.model}+{model}"
        ocr_result.parsed_json = parsed.to_json()
        ocr_result.parse_model = parse_model
        ocr_result.prompt_version = doc_parser.prompt_version
        ocr_result.parse_ms = int((time.perf_counter() - parse_started) * 1000)
        await ocr_result.save()

        async with in_transaction():
            document.institution_name = parsed.institution_name  # type: ignore[assignment]
            document.issued_date = parsed.issued_date  # type: ignore[assignment]
            for item in parsed.items:
                await create_from_parsed(document.user_id, document, item)  # type: ignore[attr-defined]

        low_quality = output.avg_confidence is not None and output.avg_confidence < LOW_QUALITY_CONFIDENCE
        document.quality_status = QualityStatus.LOW_QUALITY if low_quality else QualityStatus.OK
        document.status = JobStatus.DONE
        await document.save(update_fields=["institution_name", "issued_date", "quality_status", "status"])
    except Exception as exc:
        # 자세한 원인(호출 주소 등)은 로그에만 남기고, 사용자 화면에는 고정 문구만 보낸다
        default_logger.exception("OCR 처리 실패 (document_id=%s, %s)", document.id, type(exc).__name__)
        await OcrResult.create(
            document=document,
            engine=ocr_client.engine,
            error_message=OCR_FAILED_MESSAGE if ocr_failed else PARSE_FAILED_MESSAGE,
            ocr_ms=ocr_ms,
        )
        document.status = JobStatus.FAILED
        await document.save(update_fields=["status"])
