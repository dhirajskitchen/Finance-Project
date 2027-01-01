from fastapi import Request
from slowapi.util import get_remote_address
from sqlalchemy.orm import Session

from app.models import AuditLog


def client_info(request: Request | None) -> dict:
    if request is None:
        return {"ip": None, "user_agent": None}
    return {
        "ip": get_remote_address(request),
        "user_agent": request.headers.get("user-agent", "")[:300] or None,
    }


def record(
    db: Session, event: str, user_id: int | None = None, request: Request | None = None, **details
) -> None:
    """Adds the entry to the session; the caller's commit saves it together with the action it describes."""
    db.add(AuditLog(event=event, user_id=user_id, details=details or None, **client_info(request)))
