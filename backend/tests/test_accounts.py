"""GitHub sign-in, account linking, demo sessions, roles, scopes, export, deletion and the audit trail."""

import httpx
import pytest
from authlib.integrations.starlette_client import OAuthError
from fastapi import Request

from app.api.v1 import auth as auth_api
from app.core import security
from app.core.config import settings
from app.core.rate_limit import limiter, user_or_ip
from app.models import AuditLog, Identity, Portfolio, RefreshToken, Summary, User, WatchlistItem
from app.services import auth as auth_service
from app.services.auth import upsert_user

ORIGIN = {"Origin": settings.frontend_origin, "X-Requested-With": "fetch"}


def _google(client, monkeypatch, sub="g-1", email="a@example.com"):
    async def token(request):
        return {"userinfo": {"sub": sub, "email": email, "email_verified": True, "name": "Ann"}}

    monkeypatch.setattr(auth_api.oauth.google, "authorize_access_token", token)
    return client.get("/api/v1/auth/google/callback", follow_redirects=False)


def _github(client, monkeypatch, emails, uid=42):
    async def token(request):
        return {"access_token": "x"}

    async def get(path, token):
        body = {"id": uid, "login": "ann", "name": None, "avatar_url": "https://a/b.png"} if path == "user" else emails
        return httpx.Response(200, json=body, request=httpx.Request("GET", "https://api.github.com"))

    monkeypatch.setattr(auth_api.oauth.github, "authorize_access_token", token)
    monkeypatch.setattr(auth_api.oauth.github, "get", get)
    return client.get("/api/v1/auth/github/callback", follow_redirects=False)


def _token(client):
    r = client.post("/api/v1/auth/refresh", headers=ORIGIN)
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_github_uses_only_the_primary_verified_email(client, db, monkeypatch):
    unverified = [
        {"email": "x@example.com", "primary": True, "verified": False},
        {"email": "y@example.com", "primary": False, "verified": True},
    ]
    assert "error=email" in _github(client, monkeypatch, unverified).headers["location"]
    assert db.query(User).count() == 0
    ok = [
        {"email": "other@example.com", "primary": False, "verified": True},
        {"email": "Ann@Example.com", "primary": True, "verified": True},
    ]
    assert _github(client, monkeypatch, ok).headers["location"].endswith("/auth/callback")
    assert db.query(User).one().email == "ann@example.com"


def test_same_verified_email_links_providers_to_one_user(client, db, monkeypatch):
    _google(client, monkeypatch)
    _github(client, monkeypatch, [{"email": "a@example.com", "primary": True, "verified": True}])
    assert db.query(User).count() == 1
    assert {i.provider for i in db.query(Identity).all()} == {"google", "github"}


def test_linking_a_different_email_needs_the_same_signed_in_browser(client, db, monkeypatch):
    monkeypatch.setattr(settings, "github_client_id", "cid")
    _google(client, monkeypatch)
    r = client.get("/api/v1/auth/github/login?link=true", follow_redirects=False)
    assert r.headers["location"].startswith("https://github.com/login/oauth/authorize")
    assert "code_challenge_method=S256" in r.headers["location"] and "state=" in r.headers["location"]
    r = _github(client, monkeypatch, [{"email": "work@example.com", "primary": True, "verified": True}])
    assert r.headers["location"].endswith("/settings?linked=github")
    assert db.query(User).count() == 1 and db.query(Identity).count() == 2

    # Another user can't take over an identity that's already connected
    _google(client, monkeypatch, sub="g-2", email="b@example.com")
    client.get("/api/v1/auth/github/login?link=true", follow_redirects=False)
    r = _github(client, monkeypatch, [{"email": "work@example.com", "primary": True, "verified": True}])
    assert r.headers["location"].endswith("/settings?error=in_use")


def test_link_is_dropped_if_the_session_changes_midway(client, db, monkeypatch):
    monkeypatch.setattr(settings, "github_client_id", "cid")
    _google(client, monkeypatch)
    client.get("/api/v1/auth/github/login?link=true", follow_redirects=False)
    client.cookies.delete("rt")
    r = _github(client, monkeypatch, [{"email": "work@example.com", "primary": True, "verified": True}])
    assert "error=oauth" in r.headers["location"] and db.query(Identity).count() == 1


def test_real_callback_rejects_a_forged_state(client, db, monkeypatch):
    """Not mocked: Authlib itself must refuse a callback whose state wasn't issued to this browser."""
    r = client.get("/api/v1/auth/github/callback?code=abc&state=forged", follow_redirects=False)
    assert "error=oauth" in r.headers["location"] and "rt" not in client.cookies


def test_provider_failures_become_friendly_redirects(client, monkeypatch):
    async def bad(request):
        raise OAuthError("invalid_grant")

    monkeypatch.setattr(auth_api.oauth.google, "authorize_access_token", bad)
    get = lambda q: client.get(f"/api/v1/auth/google/callback{q}", follow_redirects=False).headers["location"]  # noqa: E731
    assert get("").endswith("/login?error=oauth")
    assert get("?error=access_denied").endswith("/login?error=denied")
    monkeypatch.setattr(settings, "google_client_id", "")
    r = client.get("/api/v1/auth/google/login", follow_redirects=False)
    assert r.headers["location"].endswith("error=unavailable")


def test_unlink_keeps_one_way_to_sign_in(api, db, monkeypatch):
    assert api.delete("/api/v1/users/me/identities/google").status_code == 409
    assert api.delete("/api/v1/users/me/identities/github").status_code == 404
    db.add(Identity(user_id=db.query(User).one().id, provider="github", provider_sub="1", email="a@x.com"))
    db.commit()
    db.expire_all()  # the test shares one session with the app; real requests each get their own
    body = api.delete("/api/v1/users/me/identities/google").json()
    assert [i["provider"] for i in body["identities"]] == ["github"]


def test_scopes_per_role(client, db, alice, demo, admin):
    assert client.post("/api/v1/portfolios", json={"name": "x"}, headers=demo).status_code == 403
    assert client.post("/api/v1/watchlist", json={"ticker": "AAPL"}, headers=demo).status_code == 403
    assert client.get("/api/v1/portfolios", headers=demo).status_code == 200
    assert client.get("/api/v1/admin/stats", headers=alice).status_code == 403
    assert client.get("/api/v1/admin/stats", headers=admin).status_code == 200


def test_demoted_admin_is_locked_out_before_the_token_expires(client, db, admin):
    db.query(User).one().role = "user"
    db.commit()
    assert client.get("/api/v1/admin/stats", headers=admin).status_code == 403


def test_admin_allowlist_sets_role_at_sign_in(db, monkeypatch):
    monkeypatch.setattr(settings, "admin_emails", "Boss@example.com, x@example.com")
    assert upsert_user(db, "google", "1", "boss@example.com").role == "admin"
    assert upsert_user(db, "google", "2", "other@example.com").role == "user"


def test_demo_session(client, db):
    assert client.post("/api/v1/auth/demo", headers=ORIGIN).status_code == 503  # not seeded
    db.add(User(email=auth_service.DEMO_EMAIL, role="demo", name="Demo"))
    db.commit()
    assert client.post("/api/v1/auth/demo").status_code == 403  # CSRF guard
    r = client.post("/api/v1/auth/demo", headers=ORIGIN)
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    me = client.get("/api/v1/users/me", headers=h).json()
    assert me["role"] == "demo" and "portfolio:write" not in me["scopes"]
    assert client.delete("/api/v1/users/me", headers=h).status_code == 403
    assert client.post("/api/v1/auth/logout-all", headers=h).status_code == 403
    assert client.get("/api/v1/users/me", headers=_token(client)).json()["role"] == "demo"


def test_logout_all_ends_every_session(client, db, monkeypatch):
    _google(client, monkeypatch)
    other_device = client.cookies.get("rt")
    _google(client, monkeypatch)
    h = _token(client)
    assert client.post("/api/v1/auth/logout-all", headers=h).status_code == 204
    client.cookies.set("rt", other_device, path="/")
    assert client.post("/api/v1/auth/refresh", headers=ORIGIN).status_code == 401


def test_reuse_is_audited_but_logged_out_token_is_not(client, db, monkeypatch):
    _google(client, monkeypatch)
    old = client.cookies.get("rt")
    _token(client)
    auth_service.rotate(db, old)
    assert db.query(AuditLog).filter_by(event="refresh_token_reuse").count() == 1
    fresh = auth_service.start_session(db, db.query(User).one().id)
    auth_service.logout(db, fresh)
    auth_service.rotate(db, fresh)
    assert db.query(AuditLog).filter_by(event="refresh_token_reuse").count() == 1


def test_export_contains_own_data_only(api, db, bob):
    api.post("/api/v1/portfolios", json={"name": "Mine"})
    api.post("/api/v1/watchlist", json={"ticker": "KO"})
    api.post("/api/v1/portfolios", json={"name": "Bobs"}, headers=bob)
    body = api.get("/api/v1/users/me/export").json()
    assert body["profile"]["email"] == "alice@example.com"
    assert [p["name"] for p in body["portfolios"]] == ["Mine"] and body["watchlist"] == ["KO"]


def test_deleting_the_account_removes_everything(api, db):
    user = db.query(User).one()
    pid = api.post("/api/v1/portfolios", json={"name": "Mine"}).json()["id"]
    api.post("/api/v1/watchlist", json={"ticker": "KO"})
    db.add(
        Summary(
            portfolio_id=pid,
            user_id=user.id,
            metrics_hash="h",
            metrics_json={},
            text="t",
            validated=True,
            fallback_used=False,
        )
    )
    db.add(AuditLog(user_id=user.id, event="sign_in", ip="1.2.3.4", user_agent="ua"))
    auth_service.start_session(db, user.id)
    assert api.delete("/api/v1/users/me").status_code == 204
    for model in (User, Identity, Portfolio, WatchlistItem, Summary, RefreshToken):
        assert db.query(model).count() == 0, model
    db.expire_all()
    log = db.query(AuditLog).all()
    assert {e.event for e in log} == {"sign_in", "account_deleted"}
    assert all(e.user_id is None and e.ip is None and e.user_agent is None for e in log)
    assert api.get("/api/v1/users/me").status_code == 401


def test_auth_rate_limit_and_error_shape(client, db, monkeypatch):
    limiter.reset()
    limiter.enabled = True
    codes = [client.post("/api/v1/auth/demo", headers=ORIGIN).status_code for _ in range(11)]
    assert 429 not in codes[:10] and codes[10] == 429
    # Restoring a session is not part of that budget, or reloading the page would sign people out
    assert client.post("/api/v1/auth/refresh", headers=ORIGIN).status_code == 401
    r = client.post("/api/v1/auth/demo", headers=ORIGIN)
    assert r.json()["error"]["code"] == "rate_limited" and 0 < int(r.headers["retry-after"]) <= 61
    limiter.reset()


def test_general_rate_limit_is_per_user(client, alice, bob):
    limiter.reset()
    limiter.enabled = True
    codes = [client.get("/api/v1/portfolios", headers=alice).status_code for _ in range(121)]
    assert codes[119] == 200 and codes[120] == 429
    assert client.get("/api/v1/portfolios", headers=bob).status_code == 200
    assert client.get("/api/v1/health").status_code == 200
    limiter.reset()


def test_demo_visitors_are_limited_by_address_not_by_their_shared_account():
    request = Request(
        {
            "type": "http",
            "headers": [(b"authorization", b"Bearer " + security.create_access_token(1, "demo").encode())],
            "client": ("9.9.9.9", 1),
        }
    )
    assert user_or_ip(request) == "ip:9.9.9.9"


def test_errors_carry_a_request_id_and_headers_are_set(api):
    r = api.get("/api/v1/portfolios/999")
    err = r.json()["error"]
    assert err["code"] == "not_found" and err["request_id"] == r.headers["x-request-id"]
    assert r.headers["x-content-type-options"] == "nosniff"
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    bad = api.post("/api/v1/portfolios", json={})
    assert bad.status_code == 422 and "name" in bad.json()["error"]["message"]


@pytest.mark.parametrize(
    "path",
    ["/users/me", "/users/me/export", "/portfolios", "/portfolios/1/risk", "/watchlist", "/stocks/AAPL/signal",
     "/stocks/AAPL/prices", "/instruments/search?q=a", "/admin/stats", "/admin/jobs"],
)  # fmt: skip
def test_everything_private_needs_a_token(client, path):
    assert client.get(f"/api/v1{path}").status_code == 401


def test_token_claims(db):
    claims = security.decode_access_token(security.create_access_token(3, "demo"))
    assert claims.role == "demo" and "portfolio:write" not in claims.scopes
