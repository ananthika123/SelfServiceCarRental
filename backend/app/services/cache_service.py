"""Redis cache service supporting Redis Cloud (redis-py), Upstash REST, and TTL fallback."""

import json
import logging
from threading import Lock
import time
from typing import Any

import httpx
import redis

from app.core.config import get_settings

logger = logging.getLogger("fleetpass.cache")


class CacheService:
    """Pooled Redis Cloud + Upstash REST cache with graceful in-memory TTL fallback."""

    def __init__(self) -> None:
        self._memory: dict[str, tuple[float, str]] = {}
        self._lock = Lock()
        self._redis_client: redis.Redis | None = None
        self._redis_url_cached: str = ""

    def _get_redis_client(self) -> redis.Redis | None:
        settings = get_settings()
        if not settings.is_redis_url_configured:
            return None
        url = settings.redis_url.strip()
        with self._lock:
            if self._redis_client is None or self._redis_url_cached != url:
                self._redis_client = redis.Redis.from_url(
                    url,
                    max_connections=10,
                    socket_timeout=3.0,
                    socket_connect_timeout=3.0,
                    decode_responses=True,
                    health_check_interval=30,
                )
                self._redis_url_cached = url
            return self._redis_client

    @property
    def backend_mode(self) -> str:
        settings = get_settings()
        if settings.is_redis_url_configured:
            return "redis-cloud"
        if settings.is_upstash_configured:
            return "upstash-redis"
        return "in-memory-fallback"

    def ping(self) -> dict[str, Any]:
        settings = get_settings()
        if settings.is_redis_url_configured:
            try:
                client = self._get_redis_client()
                ok = bool(client and client.ping())
                return {
                    "configured": True,
                    "connected": ok,
                    "mode": "redis-cloud",
                    "status": "connected" if ok else "unreachable",
                }
            except Exception as exc:
                logger.warning("Redis Cloud PING failed: %s", type(exc).__name__)
                return {
                    "configured": True,
                    "connected": False,
                    "mode": "redis-cloud",
                    "status": "unreachable",
                    "error": type(exc).__name__,
                }

        if settings.is_upstash_configured:
            try:
                res = httpx.get(
                    f"{settings.upstash_redis_rest_url.rstrip('/')}/ping",
                    headers={"Authorization": f"Bearer {settings.upstash_redis_rest_token}"},
                    timeout=2.5,
                )
                ok = res.status_code == 200
                return {
                    "configured": True,
                    "connected": ok,
                    "mode": "upstash-redis",
                    "status": "connected" if ok else "unreachable",
                }
            except Exception as exc:
                logger.warning("Upstash Redis PING failed: %s", type(exc).__name__)
                return {
                    "configured": True,
                    "connected": False,
                    "mode": "upstash-redis",
                    "status": "unreachable",
                    "error": type(exc).__name__,
                }

        return {
            "configured": False,
            "connected": False,
            "mode": "in-memory-fallback",
            "status": "unconfigured",
        }

    def get_json(self, key: str) -> Any | None:
        settings = get_settings()
        if settings.is_redis_url_configured:
            try:
                client = self._get_redis_client()
                if client is not None:
                    raw = client.get(key)
                    return json.loads(raw) if isinstance(raw, str) else None
            except Exception as exc:
                logger.warning("Redis Cloud GET fallback (%s): %s", key, type(exc).__name__)

        if settings.is_upstash_configured:
            try:
                res = httpx.get(
                    f"{settings.upstash_redis_rest_url.rstrip('/')}/get/{key}",
                    headers={"Authorization": f"Bearer {settings.upstash_redis_rest_token}"},
                    timeout=2.5,
                )
                if res.status_code == 200:
                    raw = res.json().get("result")
                    return json.loads(raw) if isinstance(raw, str) else raw
            except Exception as exc:
                logger.warning("Upstash GET fallback (%s): %s", key, type(exc).__name__)

        with self._lock:
            entry = self._memory.get(key)
            if not entry:
                return None
            expires_at, payload = entry
            if time.time() > expires_at:
                self._memory.pop(key, None)
                return None
            return json.loads(payload)

    def set_json(self, key: str, value: Any, ttl_seconds: int = 60) -> None:
        serialized = json.dumps(value, default=str)
        settings = get_settings()
        if settings.is_redis_url_configured:
            try:
                client = self._get_redis_client()
                if client is not None:
                    client.setex(key, ttl_seconds, serialized)
                    return
            except Exception as exc:
                logger.warning("Redis Cloud SET fallback (%s): %s", key, type(exc).__name__)

        if settings.is_upstash_configured:
            try:
                httpx.post(
                    f"{settings.upstash_redis_rest_url.rstrip('/')}/set/{key}?EX={ttl_seconds}",
                    headers={
                        "Authorization": f"Bearer {settings.upstash_redis_rest_token}",
                        "Content-Type": "text/plain",
                    },
                    content=serialized,
                    timeout=2.5,
                )
                return
            except Exception as exc:
                logger.warning("Upstash SET fallback (%s): %s", key, type(exc).__name__)

        with self._lock:
            self._memory[key] = (time.time() + ttl_seconds, serialized)

    def delete_prefix(self, prefix: str) -> None:
        with self._lock:
            keys = [k for k in self._memory if k.startswith(prefix)]
            for key in keys:
                self._memory.pop(key, None)

        settings = get_settings()
        if settings.is_redis_url_configured:
            try:
                client = self._get_redis_client()
                if client is not None:
                    matched = list(client.scan_iter(match=f"{prefix}*"))
                    if matched:
                        client.delete(*matched)
                    return
            except Exception as exc:
                logger.warning("Redis Cloud DEL fallback (%s): %s", prefix, type(exc).__name__)

        if settings.is_upstash_configured:
            try:
                res = httpx.get(
                    f"{settings.upstash_redis_rest_url.rstrip('/')}/keys/{prefix}*",
                    headers={"Authorization": f"Bearer {settings.upstash_redis_rest_token}"},
                    timeout=2.5,
                )
                if res.status_code == 200:
                    matched = res.json().get("result") or []
                    for key in matched:
                        httpx.post(
                            f"{settings.upstash_redis_rest_url.rstrip('/')}/del/{key}",
                            headers={"Authorization": f"Bearer {settings.upstash_redis_rest_token}"},
                            timeout=2.5,
                        )
            except Exception as exc:
                logger.warning("Upstash DEL fallback (%s): %s", prefix, type(exc).__name__)


cache_service = CacheService()
