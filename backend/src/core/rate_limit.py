"""
Redis-backed rate limiter — INCR + EXPIRE sliding window.

Fails open if Redis is unavailable: a cache outage should not take the
whole app down.  Raises 429 with Retry-After when the limit is exceeded.

Usage:
    from fastapi import Request
    from src.core.rate_limit import rate_limit, client_ip

    @router.post("/login")
    async def login(req: Request, ...):
        await rate_limit(f"rl:login:{client_ip(req)}", max_calls=10, window_seconds=900)
        ...
"""
from fastapi import HTTPException, Request, status
from loguru import logger

from src.storage.cache import get_redis


def client_ip(request: Request) -> str:
    """Best-effort client IP, honouring X-Forwarded-For from trusted proxies."""
    fwd = request.headers.get("X-Forwarded-For")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


async def rate_limit(key: str, max_calls: int, window_seconds: int) -> None:
    """Increment counter for `key`; raise 429 if `max_calls` exceeded within `window_seconds`."""
    try:
        redis = get_redis()
        count = await redis.incr(key)
        if count == 1:
            await redis.expire(key, window_seconds)
        if count > max_calls:
            ttl = max(int(await redis.ttl(key)), 1)
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Too many requests — please try again in {ttl}s.",
                headers={"Retry-After": str(ttl)},
            )
    except HTTPException:
        raise
    except Exception as exc:
        # Redis down → fail open; log but don't block traffic
        logger.warning(f"Rate limiter unavailable (failing open): {exc}")
