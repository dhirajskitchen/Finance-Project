import uuid
from datetime import timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import as_utc, hash_token, new_refresh_token, utcnow
from app.models import AuditLog, Identity, RefreshToken, User
from app.services import audit

DEMO_EMAIL = "demo@demo.invalid"


class IdentityInUse(Exception):
    """The external account already belongs to a different user."""


def _role_for(user: User) -> str:
    if user.role == "demo":
        return "demo"
    # The allowlist only promotes; admins set by hand in the database keep their role
    return "admin" if user.email.lower() in settings.admins else user.role


def upsert_user(
    db: Session, provider: str, sub: str, email: str, name: str | None = None, avatar_url: str | None = None
) -> User:
    """Sign-in with a provider-verified email. A second provider with the same verified email joins the
    existing account; callers must never pass an unverified address."""
    email = email.strip().lower()
    identity = db.scalar(select(Identity).where(Identity.provider == provider, Identity.provider_sub == sub))
    by_email = db.scalar(select(User).where(User.email == email))
    if identity is not None:
        user = identity.user
        # A linked account can have a different address; only follow changes to the one the user signed up with
        if identity.email != email:
            if user.email == identity.email and by_email is None:
                user.email = email
            identity.email = email
    else:
        user = by_email or User(email=email, role="user", default_currency="USD")
        db.add(user)
        db.flush()
        db.add(Identity(user_id=user.id, provider=provider, provider_sub=sub, email=email))
        if by_email is not None:
            audit.record(db, "identity_linked", user.id, provider=provider, by="verified_email")
    user.name = name or user.name
    user.avatar_url = avatar_url or user.avatar_url
    user.role = _role_for(user)
    user.last_login_at = utcnow()
    db.commit()
    return user


def link_identity(db: Session, user: User, provider: str, sub: str, email: str) -> None:
    """Explicit linking from Settings, for external accounts whose address differs."""
    existing = db.scalar(select(Identity).where(Identity.provider == provider, Identity.provider_sub == sub))
    if existing is not None:
        if existing.user_id != user.id:
            raise IdentityInUse
        return
    db.add(Identity(user_id=user.id, provider=provider, provider_sub=sub, email=email.strip().lower()))
    audit.record(db, "identity_linked", user.id, provider=provider, by="settings")
    db.commit()


def _issue(db: Session, user_id: int, family_id: str, client: dict | None = None) -> str:
    token = new_refresh_token()
    db.add(
        RefreshToken(
            user_id=user_id,
            token_hash=hash_token(token),
            family_id=family_id,
            expires_at=utcnow() + timedelta(days=settings.refresh_token_days),
            **(client or {}),
        )
    )
    db.commit()
    return token


def start_session(db: Session, user_id: int, client: dict | None = None) -> str:
    """New login: starts a fresh refresh-token family."""
    return _issue(db, user_id, str(uuid.uuid4()), client)


def revoke_family(db: Session, family_id: str) -> None:
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )
    db.commit()


def revoke_all(db: Session, user_id: int) -> None:
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )
    db.commit()


def _find(db: Session, presented: str) -> RefreshToken | None:
    return db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_token(presented)))


def session_user(db: Session, presented: str | None) -> User | None:
    """Who a refresh cookie belongs to, without consuming it. Only used to confirm account linking."""
    row = _find(db, presented) if presented else None
    if row is None or row.revoked_at is not None or as_utc(row.expires_at) <= utcnow():
        return None
    return db.get(User, row.user_id)


def rotate(db: Session, presented: str, client: dict | None = None) -> tuple[int, str] | None:
    """Exchange a refresh token for a new one. Returns (user_id, new_token) or None.

    Presenting an already-used token means it was likely stolen, so the whole family is revoked.
    """
    row = _find(db, presented)
    if row is None:
        return None
    now = utcnow()
    if as_utc(row.expires_at) <= now:
        return None
    # A conditional update, so two simultaneous requests can't both spend the same token
    spent = db.execute(
        update(RefreshToken)
        .where(RefreshToken.id == row.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now, rotated_at=now)
        .execution_options(synchronize_session=False)
    ).rowcount
    if spent != 1:
        db.refresh(row)
        if row.rotated_at is not None:  # a token revoked by signing out isn't evidence of theft
            audit.record(db, "refresh_token_reuse", row.user_id, family_id=row.family_id, **(client or {}))
        revoke_family(db, row.family_id)
        return None
    db.commit()
    db.refresh(row)
    return row.user_id, _issue(db, row.user_id, row.family_id, client)


def logout(db: Session, presented: str) -> int | None:
    row = _find(db, presented)
    if row is None:
        return None
    revoke_family(db, row.family_id)
    return row.user_id


def delete_account(db: Session, user: User) -> None:
    """Removes the user and everything they own; what stays in the audit log no longer identifies them."""
    db.execute(
        update(AuditLog)
        .where(AuditLog.user_id == user.id)
        .values(user_id=None, ip=None, user_agent=None, details=None)
    )
    db.delete(user)  # portfolios, tokens, watchlist and summaries go with it (ON DELETE CASCADE)
    audit.record(db, "account_deleted")
    db.commit()


def purge_tokens(db: Session) -> int:
    """Keep spent tokens until they expire: reuse detection needs them."""
    n = db.execute(
        delete(RefreshToken).where(RefreshToken.expires_at < utcnow() - timedelta(days=1))
    ).rowcount
    db.commit()
    return n
