import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from uuid import uuid4
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session
from app.db.models import AuthToken, User
from app.api.health import get_db

bearer = HTTPBearer(auto_error=False)
TOKEN_TTL_HOURS = 720


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 180_000).hex()
    return "pbkdf2_sha256$" + salt + "$" + digest


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, salt, digest = stored.split("$", 2)
        candidate = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 180_000).hex()
        return scheme == "pbkdf2_sha256" and hmac.compare_digest(candidate, digest)
    except ValueError:
        return False


def issue_token(session: Session, user: User) -> str:
    # Ensure a newly created user is persisted before inserting its FK token row.
    session.flush()
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    session.add(AuthToken(token_hash=hashlib.sha256(token.encode()).hexdigest(),
                          user_id=user.id, created_at=now,
                          expires_at=now + timedelta(hours=TOKEN_TTL_HOURS)))
    session.flush()
    return token


def current_user(credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
                 session: Session = Depends(get_db)) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(401, "Bearer token required")
    token = session.get(AuthToken, hashlib.sha256(credentials.credentials.encode()).hexdigest())
    if token is None or token.expires_at <= datetime.now(timezone.utc):
        raise HTTPException(401, "Invalid or expired token")
    user = session.get(User, token.user_id)
    if user is None:
        raise HTTPException(401, "Invalid token")
    return user


def new_user_id() -> str:
    return str(uuid4())
