"""Password hashing (scrypt) and cookie sessions."""
import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from database import get_db
from models import SessionToken, User

COOKIE = "airtime_session"
TTL = timedelta(days=30)


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or os.urandom(16)
    key = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"{salt.hex()}${key.hex()}"


def verify_password(password: str, stored: str) -> bool:
    salt = stored.split("$")[0]
    return hmac.compare_digest(hash_password(password, bytes.fromhex(salt)), stored)


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def start_session(db: Session, response: Response, user: User):
    token = secrets.token_urlsafe(32)
    db.add(SessionToken(token_hash=_digest(token), user_id=user.id))
    db.commit()
    response.set_cookie(COOKIE, token, max_age=int(TTL.total_seconds()),
                        httponly=True, samesite="lax",
                        secure=os.getenv("COOKIE_SECURE") == "1")


def end_session(db: Session, request: Request, response: Response):
    token = request.cookies.get(COOKIE)
    if token and (row := db.get(SessionToken, _digest(token))):
        db.delete(row)
        db.commit()
    response.delete_cookie(COOKIE)


def optional_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    token = request.cookies.get(COOKIE)
    row = db.get(SessionToken, _digest(token)) if token else None
    if not row:
        return None
    created = row.created_at.replace(tzinfo=timezone.utc)
    if datetime.now(timezone.utc) - created > TTL:
        return None
    return db.get(User, row.user_id)


def current_user(user: User | None = Depends(optional_user)) -> User:
    if not user:
        raise HTTPException(401, "Sign in to continue.")
    return user
