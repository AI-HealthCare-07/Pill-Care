import re
from datetime import datetime

from app.core import config

MIN_BIRTH_YEAR = 1900


def validate_password(password: str) -> str:
    if len(password) < 8:
        raise ValueError("비밀번호는 8자 이상이어야 합니다.")

    rules = [r"[A-Z]", r"[a-z]", r"[0-9]", r"[^a-zA-Z0-9]"]
    if not all(re.search(rule, password) for rule in rules):
        raise ValueError("비밀번호에는 대문자, 소문자, 특수문자, 숫자가 각 하나씩 포함되어야 합니다.")

    return password


def validate_birth_year(birth_year: int) -> int:
    current_year = datetime.now(tz=config.TIMEZONE).year
    if not MIN_BIRTH_YEAR <= birth_year <= current_year:
        raise ValueError(f"출생연도는 {MIN_BIRTH_YEAR}~{current_year} 사이여야 합니다.")
    return birth_year
