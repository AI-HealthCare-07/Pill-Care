"""기존 회원을 관리자로 지정: uv run python -m app.scripts.create_admin admin@example.com"""

import asyncio
import sys

from tortoise import Tortoise

from app.core.db.databases import TORTOISE_ORM
from app.models.users import User, UserRole


async def main(email: str) -> None:
    await Tortoise.init(config=TORTOISE_ORM)
    try:
        updated = await User.filter(email=email.lower()).update(role=UserRole.ADMIN)
        print("관리자 지정 완료" if updated else "해당 이메일의 회원이 없습니다. 먼저 회원가입하세요.")
    finally:
        await Tortoise.close_connections()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("사용법: python -m app.scripts.create_admin <이메일>")
    asyncio.run(main(sys.argv[1]))
