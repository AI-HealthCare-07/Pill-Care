import re
from typing import Any

from httpx import AsyncClient, Response

DEFAULT_PASSWORD = "Password123!"
REQUIRED_CONSENTS = ["TERMS", "PRIVACY", "SENSITIVE_HEALTH_INFO", "AI_NOTICE", "AGE_14_PLUS"]


def signup_payload(email: str, **overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "email": email,
        "password": DEFAULT_PASSWORD,
        "name": "테스터",
        "birth_year": 1990,
        "gender": "MALE",
        "consents": [{"consent_type": t, "agreed": True} for t in REQUIRED_CONSENTS],
    }
    payload.update(overrides)
    return payload


def extract_refresh_token(response: Response) -> str:
    for header in response.headers.get_list("set-cookie"):
        match = re.search(r"refresh_token=([^;]*)", header)
        if match:
            return match.group(1)
    return ""


async def signup_and_login(client: AsyncClient, email: str) -> Response:
    await client.post("/api/v1/auth/signup", json=signup_payload(email))
    return await client.post("/api/v1/auth/login", json={"email": email, "password": DEFAULT_PASSWORD})


def auth_header(login_response: Response) -> dict[str, str]:
    return {"Authorization": f"Bearer {login_response.json()['access_token']}"}


async def seed_sample() -> None:
    from app.scripts.seed import seed

    await seed()


async def wait_document_done(client: AsyncClient, headers: dict[str, str], document_id: int) -> dict[str, Any]:
    # 테스트 클라이언트는 백그라운드 작업이 끝난 뒤 응답을 돌려주므로 바로 조회해도 됨
    response = await client.get(f"/api/v1/documents/{document_id}", headers=headers)
    return response.json()


PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


DEMO_BODY = {"consents": [{"consent_type": c, "agreed": True} for c in REQUIRED_CONSENTS]}


async def demo_headers(client: AsyncClient) -> dict[str, str]:
    response = await client.post("/api/v1/auth/demo", json=DEMO_BODY)
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


async def upload_prescription(client: AsyncClient, headers: dict[str, str]) -> dict[str, Any]:
    response = await client.post(
        "/api/v1/documents",
        headers=headers,
        data={"doc_type": "PRESCRIPTION"},
        files=[("files", ("rx.png", PNG_BYTES, "image/png"))],
    )
    assert response.status_code == 202, response.text
    return response.json()
