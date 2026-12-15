import datetime
from typing import Any

from tortoise import fields


class NaiveTimeField(fields.TimeField):
    """시각(HH:MM)만 저장하는 TIME 컬럼.

    Tortoise 기본 TimeField는 timezone 설정 시 tzinfo를 붙여 asyncpg가 TIME 컬럼에 저장하지 못하므로 tzinfo를 뗀다.
    """

    def to_python_value(self, value: Any) -> Any:
        value = super().to_python_value(value)
        return value.replace(tzinfo=None) if isinstance(value, datetime.time) else value

    def to_db_value(self, value: Any, instance: Any) -> Any:
        if isinstance(value, datetime.time):
            value = value.replace(tzinfo=None)
        return value

    class _db_postgres:  # noqa: N801 (Tortoise가 찾는 이름)
        SQL_TYPE = "TIME"
