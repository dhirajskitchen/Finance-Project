from app.core.config import settings


def init_sentry() -> None:
    """Error tracking is off unless SENTRY_DSN is set. Request bodies, cookies and headers are not sent."""
    if not settings.sentry_dsn:
        return
    import sentry_sdk

    sentry_sdk.init(  # type: ignore[call-arg]  # its stubs omit documented options
        dsn=settings.sentry_dsn,
        environment=settings.env,
        send_default_pii=False,
        max_request_body_size="never",
        include_local_variables=False,
    )
