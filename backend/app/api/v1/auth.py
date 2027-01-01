from typing import Literal

from authlib.integrations.starlette_client import OAuth, OAuthError
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from httpx import HTTPError
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.api.deps import not_demo
from app.core.config import settings
from app.core.db import get_db
from app.core.rate_limit import auth_limit
from app.core.security import create_access_token
from app.models import User
from app.schemas.auth import TokenOut
from app.services import audit
from app.services import auth as auth_service

router = APIRouter(prefix="/auth", tags=["auth"])
Provider = Literal["google", "github"]

# __Host- makes browsers insist on Secure, Path=/ and no Domain. It needs HTTPS, so plain-HTTP dev drops it.
COOKIE = "__Host-rt" if settings.cookie_secure else "rt"

oauth = OAuth()
oauth.register(
    name="google",
    client_id=settings.google_client_id,
    client_secret=settings.google_client_secret,
    server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
    client_kwargs={"scope": "openid email profile", "code_challenge_method": "S256"},
)
oauth.register(
    name="github",
    client_id=settings.github_client_id,
    client_secret=settings.github_client_secret,
    authorize_url="https://github.com/login/oauth/authorize",
    access_token_url="https://github.com/login/oauth/access_token",
    api_base_url="https://api.github.com/",
    client_kwargs={"scope": "read:user user:email", "code_challenge_method": "S256"},
)


def configured_providers() -> list[str]:
    ids = {"google": settings.google_client_id, "github": settings.github_client_id}
    return [name for name, client_id in ids.items() if client_id]


def _set_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        COOKIE,
        token,
        max_age=settings.refresh_token_days * 86400,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,  # type: ignore[arg-type]
        path="/",
    )


def _clear_cookie(response: Response) -> None:
    response.delete_cookie(COOKIE, path="/", secure=settings.cookie_secure, httponly=True)


def require_same_site(request: Request) -> None:
    """CSRF guard for cookie-authenticated POSTs: a custom header (which forces a CORS preflight on other
    origins) plus an Origin allowlist."""
    if request.headers.get("origin") not in settings.origins:
        raise HTTPException(403, "Bad origin")
    if request.headers.get("x-requested-with") != "fetch":
        raise HTTPException(403, "Missing X-Requested-With header")


@router.get("/providers")
def providers() -> dict:
    """Which sign-in buttons the login page should show."""
    return {"providers": configured_providers()}


@router.get("/{provider}/login")
@auth_limit
async def login(request: Request, provider: Provider, link: bool = False, db: Session = Depends(get_db)):
    """link=true attaches the external account to the signed-in user instead of signing in."""
    if provider not in configured_providers():
        return RedirectResponse(f"{settings.frontend_origin}/login?error=unavailable")
    request.session.clear()
    if link:
        user = await run_in_threadpool(auth_service.session_user, db, request.cookies.get(COOKIE))
        if user is None or user.role == "demo":
            return RedirectResponse(f"{settings.frontend_origin}/login")
        request.session["link_user"] = user.id
    callback_url = f"{settings.api_base_url}/api/v1/auth/{provider}/callback"
    try:
        return await oauth.create_client(provider).authorize_redirect(request, callback_url)
    except HTTPError:  # the provider's discovery document couldn't be fetched
        return RedirectResponse(f"{settings.frontend_origin}/login?error=unavailable")


async def _google_profile(request: Request) -> dict:
    token = await oauth.google.authorize_access_token(
        request
    )  # checks state, signature, iss, aud, exp, nonce
    info = token.get("userinfo") or {}
    return {
        "sub": info.get("sub"),
        "email": info.get("email") if info.get("email_verified") is True else None,
        "name": info.get("name"),
        "avatar_url": info.get("picture"),
    }


async def _github_profile(request: Request) -> dict:
    token = await oauth.github.authorize_access_token(request)
    user = (await oauth.github.get("user", token=token)).raise_for_status().json()
    emails = (await oauth.github.get("user/emails", token=token)).raise_for_status().json()
    return {
        "sub": str(user["id"]),
        "email": next((e["email"] for e in emails if e.get("primary") and e.get("verified")), None),
        "name": user.get("name") or user.get("login"),
        "avatar_url": user.get("avatar_url"),
    }


@router.get("/{provider}/callback")
@auth_limit
async def callback(request: Request, provider: Provider, db: Session = Depends(get_db)):
    front = settings.frontend_origin
    link_user = request.session.get("link_user")
    fail = f"{front}/settings" if link_user else f"{front}/login"
    if request.query_params.get("error") == "access_denied":
        return RedirectResponse(f"{fail}?error=denied")
    try:
        profile = await (_google_profile if provider == "google" else _github_profile)(request)
    except (OAuthError, KeyError, ValueError):
        return RedirectResponse(f"{fail}?error=oauth")
    except HTTPError:
        return RedirectResponse(f"{fail}?error=unavailable")
    finally:
        request.session.clear()
    if not profile["sub"] or not profile["email"]:
        return RedirectResponse(f"{fail}?error=email")
    return await run_in_threadpool(_finish, request, db, provider, profile, link_user)


def _finish(request: Request, db: Session, provider: str, profile: dict, link_user: int | None):
    front = settings.frontend_origin
    if link_user:
        # The browser must still hold that user's session, so a link can't be attached to someone else's account
        user = auth_service.session_user(db, request.cookies.get(COOKIE))
        if user is None or user.id != link_user:
            return RedirectResponse(f"{front}/login?error=oauth")
        try:
            auth_service.link_identity(db, user, provider, profile["sub"], profile["email"])
        except auth_service.IdentityInUse:
            return RedirectResponse(f"{front}/settings?error=in_use")
        return RedirectResponse(f"{front}/settings?linked={provider}")
    user = auth_service.upsert_user(
        db, provider, profile["sub"], profile["email"], profile["name"], profile["avatar_url"]
    )
    audit.record(db, "sign_in", user.id, request, provider=provider)
    response = RedirectResponse(f"{front}/auth/callback")
    _set_cookie(response, auth_service.start_session(db, user.id, audit.client_info(request)))
    return response


@router.post("/demo", response_model=TokenOut, dependencies=[Depends(require_same_site)])
@auth_limit
def demo(request: Request, response: Response, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == auth_service.DEMO_EMAIL, User.role == "demo"))
    if user is None:
        raise HTTPException(503, "The demo account isn't set up on this server")
    audit.record(db, "sign_in", user.id, request, provider="demo")
    _set_cookie(response, auth_service.start_session(db, user.id, audit.client_info(request)))
    return TokenOut(access_token=create_access_token(user.id, user.role))


@router.post("/refresh", response_model=TokenOut, dependencies=[Depends(require_same_site)])
def refresh(request: Request, response: Response, db: Session = Depends(get_db)):
    # Runs on every page load, so only the general limit applies. The token is random and can't be guessed.
    presented = request.cookies.get(COOKIE)
    result = auth_service.rotate(db, presented, audit.client_info(request)) if presented else None
    user = db.get(User, result[0]) if result else None
    if result is None or user is None:
        raise HTTPException(401, "Session expired")
    _set_cookie(response, result[1])
    return TokenOut(access_token=create_access_token(user.id, user.role))


@router.post("/logout", status_code=204, dependencies=[Depends(require_same_site)])
def logout(request: Request, db: Session = Depends(get_db)):
    presented = request.cookies.get(COOKIE)
    user_id = auth_service.logout(db, presented) if presented else None
    if user_id:
        audit.record(db, "sign_out", user_id, request)
        db.commit()
    response = Response(status_code=204)
    _clear_cookie(response)
    return response


@router.post("/logout-all", status_code=204)
def logout_all(request: Request, db: Session = Depends(get_db), user: User = Depends(not_demo)):
    auth_service.revoke_all(db, user.id)
    audit.record(db, "sign_out_all", user.id, request)
    db.commit()
    response = Response(status_code=204)
    _clear_cookie(response)
    return response
