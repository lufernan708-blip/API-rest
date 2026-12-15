import hashlib
import json
import logging
from collections.abc import Callable
from typing import Any

from redis import Redis
from redis.exceptions import RedisError

from app.core.config import settings

logger = logging.getLogger(__name__)
CacheValue = dict[str, Any] | None


class CacheService:
    VERSION_KEY = "segurados:list:version"

    def __init__(self, client: Redis) -> None:
        self.client = client

    def make_list_key(
        self, scope_id: str, filters: dict[str, Any], page: int, limit: int
    ) -> str:
        try:
            version = self.client.get(self.VERSION_KEY) or "0"
        except RedisError:
            logger.warning("Redis key-version lookup failed; continuing without cache")
            version = "0"
        payload = json.dumps(
            [scope_id, filters, page, limit, version],
            sort_keys=True,
            separators=(",", ":"),
        )
        digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        return f"segurados:list:{digest}"

    @staticmethod
    def make_item_key(segurado_id: int) -> str:
        return f"segurados:id:{segurado_id}"

    def get_or_fetch(
        self, key: str, ttl: int | None, fetch: Callable[[], CacheValue]
    ) -> CacheValue:
        try:
            cached = self.client.get(key)
        except RedisError:
            logger.warning("Redis read failed; fetching from PostgreSQL")
            return fetch()
        if cached is not None:
            try:
                value = json.loads(cached)
                if isinstance(value, dict) or value is None:
                    return value
            except json.JSONDecodeError:
                pass
            logger.warning("Invalid Redis cache entry; fetching from PostgreSQL")
            try:
                self.client.delete(key)
            except RedisError:
                logger.warning("Redis invalid-entry removal failed")
        value = fetch()
        try:
            self.client.set(
                key,
                json.dumps(value, separators=(",", ":")),
                ex=ttl if ttl is not None else settings.redis_cache_ttl_seconds,
            )
        except RedisError:
            logger.warning("Redis write failed; returning the PostgreSQL result")
        return value

    def invalidate_lists(self) -> None:
        try:
            self.client.incr(self.VERSION_KEY)
        except RedisError:
            logger.warning("Redis list invalidation failed")

    def invalidate_segurado(self, segurado_id: int) -> None:
        try:
            self.client.delete(self.make_item_key(segurado_id))
        except RedisError:
            logger.warning("Redis item invalidation failed")
        self.invalidate_lists()
