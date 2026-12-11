import base64
import hmac
import secrets
from collections.abc import Callable
from typing import Literal

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session, sessionmaker

from .service import (
    COOKIE, DEMO_BROWSER_COOKIE, create_learner, current_learner, initialize_identity,
    set_identity_cookie, valid_token,
)

PROFILES = {"aanya": "Aanya Sharma", "rohan": "Rohan Iyer", "meera": "Meera Kulkarni"}


class ProfileSelection(BaseModel):
    profile: Literal["aanya", "rohan", "meera", "personal"]


def identity_routes(sessions: sessionmaker[Session], *, secure: bool,
                    seed_demo: Callable[[Session, str, str], None] | None = None) -> APIRouter:
    router = APIRouter(prefix="/api/v1/learning", tags=["identity"])

    @router.post("/identity", status_code=204)
    def identity(request: Request, response: Response):
        with sessions.begin() as db:
            initialize_identity(db, request, response, secure=secure)

    if seed_demo is None:
        return router

    @router.get("/identity/profiles")
    def profiles(request: Request):
        with sessions() as db:
            learner = current_learner(db, request)
            return {"active": (learner.demo_profile if learner else None) or "personal",
                    "profiles": {"personal": "My practice", **PROFILES}}

    @router.post("/identity/profiles", status_code=204)
    def switch_profile(body: ProfileSelection, request: Request, response: Response):
        browser_token = request.cookies.get(DEMO_BROWSER_COOKIE, "")
        with sessions.begin() as db:
            if not valid_token(browser_token):
                learner = current_learner(db, request)
                if learner and not learner.demo_profile:
                    browser_token = request.cookies[COOKIE]
                else:
                    browser_token = secrets.token_urlsafe(32)
                    create_learner(db, browser_token)
            token = browser_token
            if body.profile != "personal":
                scope = f"afterclass-demo:{body.profile}".encode()
                derived = hmac.digest(browser_token.encode(), scope, "sha256")
                token = base64.urlsafe_b64encode(derived).decode().rstrip("=")
                learner_id = create_learner(db, token, body.profile)
                if learner_id:
                    seed_demo(db, learner_id, body.profile)
        set_identity_cookie(response, request, DEMO_BROWSER_COOKIE, browser_token, secure=secure)
        set_identity_cookie(response, request, COOKIE, token, secure=secure)

    return router
