import json
import unittest
from unittest.mock import Mock

from redis import Redis
from redis.exceptions import ConnectionError

from app.services.cache_service import CacheService


class CacheServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = Mock(spec=Redis)
        self.cache = CacheService(self.client)

    def test_fetches_and_stores_on_cache_miss(self) -> None:
        self.client.get.return_value = None
        fetch = Mock(return_value={"value": 1})

        result = self.cache.get_or_fetch("test-key", 30, fetch)

        self.assertEqual(result, {"value": 1})
        fetch.assert_called_once_with()
        self.client.set.assert_called_once_with(
            "test-key", json.dumps({"value": 1}, separators=(",", ":")), ex=30
        )

    def test_returns_cached_value_without_fetching(self) -> None:
        self.client.get.return_value = '{"value":1}'
        fetch = Mock()

        result = self.cache.get_or_fetch("test-key", 30, fetch)

        self.assertEqual(result, {"value": 1})
        fetch.assert_not_called()
        self.client.set.assert_not_called()

    def test_uses_database_fetch_when_redis_is_unavailable(self) -> None:
        self.client.get.side_effect = ConnectionError()
        fetch = Mock(return_value={"value": 1})

        self.assertEqual(self.cache.get_or_fetch("test-key", 30, fetch), {"value": 1})
        fetch.assert_called_once_with()

