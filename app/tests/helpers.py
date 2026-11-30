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
