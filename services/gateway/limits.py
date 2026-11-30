import threading
import time
from collections import defaultdict

import redis


class Limiter:
    def __init__(self, redis_url: str | None):
        self.redis = redis.Redis.from_url(redis_url, socket_timeout=2) if redis_url else None
        self.local: dict[str, int] = defaultdict(int)
        self.lock = threading.Lock()
        self.last_window = -1

    def allow(self, identity: str, limit: int) -> bool:
        window = int(time.time() // 60)
        key = f"idea-validator:rate:{window}:{identity}"
        if self.redis:
            pipeline = self.redis.pipeline()
            pipeline.incr(key)
            pipeline.expire(key, 90)
            result = pipeline.execute()
            return int(result[0]) <= limit
        with self.lock:
            if window != self.last_window:
                self.local.clear()
                self.last_window = window
            self.local[key] += 1
            return self.local[key] <= limit

    def ready(self) -> bool:
        try:
            return self.redis is None or bool(self.redis.ping())
        except redis.RedisError:
            return False
