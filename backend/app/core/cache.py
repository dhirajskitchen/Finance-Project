"""Small JSON cache: Redis when REDIS_URL is set, otherwise a bounded in-process dictionary."""

import json
import logging
import threading
import time
from collections.abc import Callable
from typing import Any

from app.core.config import settings

log = logging.getLogger(__name__)
_MAX_ENTRIES = 2000
_memory: dict[str, tuple[float, str]] = {}
_lock = threading.Lock()
_redis = None
if settings.redis_url:
    import redis

    _redis = redis.Redis.from_url(settings.redis_url, socket_timeout=2, socket_connect_timeout=2)


def ping() -> bool | None:
    """None when Redis isn't configured."""
    if _redis is None:
        return None
    try:
        return bool(_redis.ping())
    except Exception:
        return False


def _get(key: str) -> str | None:
    if _redis is not None:
        try:
            raw = _redis.get(key)
            return raw.decode() if raw else None  # type: ignore[union-attr]
        except Exception:
            log.warning("cache read failed", exc_info=True)
            return None
    with _lock:
        hit = _memory.get(key)
        return hit[1] if hit and hit[0] > time.monotonic() else None


def _set(key: str, raw: str, ttl: int) -> None:
    if _redis is not None:
        try:
            _redis.setex(key, ttl, raw)
        except Exception:
            log.warning("cache write failed", exc_info=True)
        return
    with _lock:
        if len(_memory) >= _MAX_ENTRIES:
            now = time.monotonic()
            for k in [k for k, (exp, _) in _memory.items() if exp <= now]:
                del _memory[k]
            while len(_memory) >= _MAX_ENTRIES:
                _memory.pop(next(iter(_memory)))
        _memory[key] = (time.monotonic() + ttl, raw)


def cached(key: str, ttl: int, compute: Callable[[], Any]) -> Any:
    """JSON round-trips the value (dates become ISO strings). None results are not cached."""
    raw = _get(key)
    if raw is not None:
        return json.loads(raw)
    value = compute()
    if value is None:
        return None
    raw = json.dumps(value, default=str)
    _set(key, raw, ttl)
    return json.loads(raw)


def clear() -> None:
    with _lock:
        _memory.clear()
