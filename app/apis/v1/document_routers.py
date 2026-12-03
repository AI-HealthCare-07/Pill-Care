from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Query, UploadFile, status

from app.dependencies.security import get_request_user
from app.dtos.documents import DocumentResponse, DocumentUploadResponse
from app.models.documents import DocType
from app.models.users import User
from app.services.documents import DocumentService, process_documents
from app.services.ocr_client import OcrClient, get_ocr_client
from app.services.prescription_parser import PrescriptionParser, get_prescription_parser

document_router = APIRouter(prefix="/documents", tags=["documents"])


@document_router.post("", response_model=DocumentUploadResponse, status_code=status.HTTP_202_ACCEPTED)
async def upload_documents(
    background_tasks: BackgroundTasks,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[DocumentService, Depends(DocumentService)],
    ocr_client: Annotated[OcrClient, Depends(get_ocr_client)],
    parser: Annotated[PrescriptionParser, Depends(get_prescription_parser)],
    files: Annotated[list[UploadFile], File(description="jpg·png·webp·pdf, 최대 5장, 파일당 10MB")],
    doc_type: Annotated[DocType, Form()],
) -> DocumentUploadResponse:
    """처방전·약봉투 이미지 업로드. 저장 후 바로 202를 반환하고 OCR은 백그라운드에서 처리한다.
    결과는 GET /documents/{id}의 status(PENDING→PROCESSING→DONE/FAILED)로 확인하고,
    인식된 약 목록은 GET /medications?document_id={id}로 조회."""
    upload_group_id, documents = await service.upload(user, files, doc_type)
    background_tasks.add_task(process_documents, [d.id for d in documents], ocr_client, parser)
    return DocumentUploadResponse(upload_group_id=upload_group_id, documents=await service.to_responses(documents))


@document_router.get("", response_model=list[DocumentResponse], status_code=status.HTTP_200_OK)
async def list_documents(
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[DocumentService, Depends(DocumentService)],
    upload_group_id: Annotated[UUID | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> list[DocumentResponse]:
    documents = await service.list_documents(user, upload_group_id, limit)
    return await service.to_responses(documents)


@document_router.get("/{document_id}", response_model=DocumentResponse, status_code=status.HTTP_200_OK)
async def get_document(
    document_id: int,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[DocumentService, Depends(DocumentService)],
) -> DocumentResponse:
    document = await service.get_document(user, document_id)
    return await service.to_response(document)


@document_router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(
    document_id: int,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[DocumentService, Depends(DocumentService)],
) -> None:
    await service.delete_document(user, document_id)
