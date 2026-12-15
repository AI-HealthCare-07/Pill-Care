"""OCR 텍스트 개인정보 가림.

처방전 OCR 결과에는 이름·주민등록번호·전화번호가 들어 있을 수 있어 DB에 저장하기 전에 가린다.
CLOVA 원본 응답(raw_response)은 저장하지 않는다.
이름은 '환자명/성명' 같은 항목 이름 옆에 있는 경우만 가릴 수 있다 (규칙의 한계, 팀 논의 사항).
"""

import re

_RRN = re.compile(r"(?<!\d)(\d{6})\s*[-–]?\s*([1-8])\d{6}(?!\d)")
_PHONE = re.compile(r"(?<!\d)(01[016789]|0\d{1,2})[-\s]?(\d{3,4})[-\s]?(\d{4})(?!\d)")
_NAME_LABEL = re.compile(r"((?:환자|수진자|수진자명|환자명|성명|이름)\s*[:：]?\s*)([가-힣]{2,5})")


def _mask_name(m: re.Match[str]) -> str:
    name = m.group(2)
    return m.group(1) + name[0] + "*" * (len(name) - 1)


def mask_pii(text: str | None) -> str | None:
    if not text:
        return text
    text = _RRN.sub(lambda m: f"{m.group(1)}-{m.group(2)}******", text)
    text = _PHONE.sub(lambda m: f"{m.group(1)}-****-{m.group(3)}", text)
    return _NAME_LABEL.sub(_mask_name, text)
