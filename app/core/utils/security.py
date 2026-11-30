import hashlib

from passlib.context import CryptContext

pwd_context = CryptContext(
    schemes=["bcrypt"],
    deprecated="auto",
)


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)


def hash_token(token: str) -> str:
    # refresh token(JWT)은 충분히 무작위라 솔트 없는 SHA-256으로 조회용 해시를 만든다
    return hashlib.sha256(token.encode()).hexdigest()
