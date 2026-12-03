import time
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.dependencies.security import get_request_user
from app.models.drugs import Drug
from app.models.medications import Medication
from app.models.users import User
from app.services.driving_warning import DW_LABEL, SAFETY_NOTICE, drug_driving_summary, overall_code

analysis_router = APIRouter(prefix="/analysis", tags=["analysis"])


class DrivingCautionRequest(BaseModel):
    item_seqs: list[str] | None = Field(None, description="분석할 품목기준코드 목록")
    medication_ids: list[int] | None = Field(None, description="또는 내 복약 항목 ID 목록 (확인된 항목만)")


@analysis_router.post("/driving-cautions")
async def analyze_driving_cautions(
    body: DrivingCautionRequest, user: Annotated[User, Depends(get_request_user)]
) -> dict[str, Any]:
    """단일·복수 의약품 운전 주의 분석 (DW-01~04). SAF-002·003: 운전 가능 여부를 확정하지 않음."""
    started = time.perf_counter()
    drugs: list[Drug] = []
    if body.medication_ids:
        meds = await Medication.filter(id__in=body.medication_ids, user_id=user.id).prefetch_related("drug")
        if len(meds) != len(set(body.medication_ids)):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="복약 항목을 찾을 수 없습니다.")
        if any(not m.is_active for m in meds):
            # SAF-004: 사용자 확인 전 분석 확정 차단
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="사용자 확인이 끝나지 않은 복약 항목이 있습니다."
            )
        drugs += [m.drug for m in meds if m.drug]
    if body.item_seqs:
        found = await Drug.filter(item_seq__in=body.item_seqs)
        if len(found) != len(set(body.item_seqs)):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="요청한 의약품 중 확인되지 않은 품목이 있습니다."
            )
        drugs += found
    if not drugs:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="최소 1개 이상의 의약품이 필요합니다.")

    analyses = [await drug_driving_summary(d) for d in {d.id: d for d in drugs}.values()]
    overall = overall_code([str(a["caution_code"]) for a in analyses])
    flagged = [a["item_name"] for a in analyses if a["caution_code"] != "DW-04"]
    summary = (
        f"복용 중인 {len(analyses)}개 약 중 {', '.join(map(str, flagged))}에 운전 관련 주의문구가 있습니다."
        if flagged
        else "공식 허가사항에서 운전 관련 주의문구가 확인되지 않았습니다. 이상 증상이 있으면 운전을 피하세요."
    )
    return {
        "overall_caution_code": overall,
        "overall_display_label": DW_LABEL[overall][1],
        "safety_notice": SAFETY_NOTICE,
        "integrated_summary": summary,
        "drug_analyses": analyses,
        "latency_ms": int((time.perf_counter() - started) * 1000),
    }
