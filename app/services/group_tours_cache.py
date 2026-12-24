"""In-memory cache for /group-tours/config with 60s TTL and mutation invalidation."""
import time
from typing import Any

_config_cache: dict[str, tuple[float, Any]] = {}
CACHE_TTL = 60.0  # seconds


def get_cached_config() -> Any | None:
    now = time.time()
    if "config" in _config_cache:
        ts, val = _config_cache["config"]
        if now - ts < CACHE_TTL:
            return val
        else:
            del _config_cache["config"]
    return None


def set_cached_config(val: Any):
    _config_cache["config"] = (time.time(), val)


def invalidate_config_cache():
    if "config" in _config_cache:
        del _config_cache["config"]
