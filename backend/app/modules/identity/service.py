import hashlib
import re
import secrets
from uuid import uuid4

from fastapi import Request, Response, WebSocket
from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from .persistence import LearnerRow

COOKIE = "afterclass_learner"
DEMO_BROWSER_COOKIE = "afterclass_demo_browser"


def valid_token(token: str) -> bool:
    return re.fullmatch(r"[A-Za-z0-9_-]{43}", token) is not None


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def current_learner(db: Session, request: Request | WebSocket) -> LearnerRow | None:
    token = request.cookies.get(COOKIE, "")
    if not valid_token(token):
        return None
    return db.scalar(select(LearnerRow).where(LearnerRow.token_hash == token_hash(token)))


def existing_learner(db: Session, request: Request | WebSocket) -> str | None:
    learner = current_learner(db, request)
    return learner.id if learner else None


def create_learner(db: Session, token: str, profile: str | None = None) -> str | None:
    return db.scalar(insert(LearnerRow).values(
        id=str(uuid4()), token_hash=token_hash(token), demo_profile=profile,
    ).on_conflict_do_nothing(index_elements=[LearnerRow.token_hash]).returning(LearnerRow.id))


def set_identity_cookie(response: Response, request: Request, name: str, token: str, *, secure: bool) -> None:
    response.set_cookie(
        name, token, max_age=365 * 24 * 60 * 60, httponly=True, samesite="lax",
        secure=secure or request.url.scheme == "https",
    )


def initialize_identity(db: Session, request: Request, response: Response, *, secure: bool) -> None:
    if current_learner(db, request) is None:
        token = secrets.token_urlsafe(32)
        create_learner(db, token)
        set_identity_cookie(response, request, COOKIE, token, secure=secure)
