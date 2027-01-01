import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.core import cache, security
from app.core.config import settings
from app.core.db import Base, get_db
from app.core.rate_limit import limiter
from app.jobs import seed_universe
from app.main import app
from app.services import providers
from app.services.auth import upsert_user
from app.services.llm_client import get_llm


@pytest.fixture(autouse=True)
def _isolation(monkeypatch):
    """Tests never use real keys or reach real providers, whatever .env contains."""
    monkeypatch.setattr(settings, "jwt_secret", "test-secret-test-secret-test-secret-123")
    monkeypatch.setattr(settings, "admin_emails", "")
    for key in (
        "finnhub_api_key",
        "gemini_api_key",
        "alphavantage_api_key",
        "twelvedata_api_key",
        "newsapi_key",
    ):
        monkeypatch.setattr(settings, key, "")
    empty = providers.FallbackProvider([])
    for factory in ("market_provider", "quote_provider", "search_provider"):
        monkeypatch.setattr(providers, factory, lambda: empty)
    limiter.enabled = False
    cache.clear()
    yield
    limiter.enabled = True


@pytest.fixture()
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with sessionmaker(bind=engine, expire_on_commit=False)() as session:
        seed_universe(session)
        yield session


@pytest.fixture()
def client(db):
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_llm] = lambda: None
    yield TestClient(app)
    app.dependency_overrides.clear()


def _headers(db, name: str, role: str = "user") -> dict[str, str]:
    user = upsert_user(db, "google", name, f"{name}@example.com")
    user.role = role
    db.commit()
    return {"Authorization": f"Bearer {security.create_access_token(user.id, role)}"}


@pytest.fixture()
def alice(db):
    return _headers(db, "alice")


@pytest.fixture()
def bob(db):
    return _headers(db, "bob")


@pytest.fixture()
def admin(db):
    return _headers(db, "root", "admin")


@pytest.fixture()
def demo(db):
    return _headers(db, "demo", "demo")


@pytest.fixture()
def api(client, alice):
    """A client already signed in as a normal user."""
    client.headers.update(alice)
    return client
