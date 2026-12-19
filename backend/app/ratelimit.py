"""Rate limiting simples por janela fixa, com Redis e alternativa em memória."""
import time
from collections import defaultdict

import redis

from .config import get_settings

_memory: dict[str, list[float]] = defaultdict(list)
_client: redis.Redis | None = None
_redis_ok = True


def _redis() -> redis.Redis | None:
    global _client, _redis_ok
    if not _redis_ok:
        return None
    if _client is None:
        _client = redis.Redis.from_url(get_settings().redis_url, socket_timeout=0.5, socket_connect_timeout=0.5)
    return _client


def hit(key: str, limit: int, window_seconds: int = 60) -> bool:
    """Regista um pedido. Devolve False se o limite foi excedido."""
    global _redis_ok
    client = _redis()
    if client is not None:
        try:
            bucket = f"rl:{key}:{int(time.time() // window_seconds)}"
            count = client.incr(bucket)
            if count == 1:
                client.expire(bucket, window_seconds + 1)
            return count <= limit
        except redis.RedisError:
            _redis_ok = False
    now = time.time()
    entries = [t for t in _memory[key] if now - t < window_seconds]
    entries.append(now)
    _memory[key] = entries
    return len(entries) <= limit


def reset(key_prefix: str = "") -> None:
    for k in list(_memory):
        if k.startswith(key_prefix):
            del _memory[k]
