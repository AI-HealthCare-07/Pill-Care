"""모델 → 응답 dict 변환 (여러 라우터에서 공통 사용)."""

from app.dtos.medications import DrugBrief, MedicationResponse
from app.models.medications import MatchStatus, Medication


def medication_response(med: Medication) -> MedicationResponse:
    drug = med.drug
    return MedicationResponse(
        id=med.id,
        document_id=med.document_id,  # type: ignore[attr-defined]
        drug=DrugBrief(drug_id=drug.id, item_seq=drug.item_seq, item_name=drug.product_name, entp_name=drug.company)
        if drug
        else None,
        raw_name=med.raw_name,
        match_status=med.match_status,
        match_score=float(med.match_score) if med.match_score is not None else None,
        match_candidates=med.match_candidates,
        prescription_text=med.prescription_text,
        dose_per_time=float(med.dose_per_time) if med.dose_per_time is not None else None,
        dose_per_time_max=float(med.dose_per_time_max) if med.dose_per_time_max is not None else None,
        dose_unit=med.dose_unit,
        times_per_day=med.times_per_day,
        times_per_day_max=med.times_per_day_max,
        route=med.route,
        total_days=med.total_days,
        condition_text=med.condition_text,
        start_date=med.start_date,
        end_date=med.end_date,
        is_active=med.is_active,
        input_method=med.input_method,
        confirmed_at=med.confirmed_at,
        requires_user_confirmation=med.confirmed_at is None
        and med.match_status in (MatchStatus.NEEDS_CONFIRM, MatchStatus.UNMATCHED, MatchStatus.AUTO_MATCHED),
    )
