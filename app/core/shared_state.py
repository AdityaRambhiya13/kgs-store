"""Pluggable rate-limit and lockout state store (in-memory default, optional Redis)."""
import logging
import os
import threading
import time
from typing import Dict, List, Optional


class InMemoryStateStore:
    """Thread-safe sliding-window rate limiter and lockout store for single-worker deployments."""

    def __init__(self, max_keys: int = 10000):
        self._lock = threading.Lock()
        self._max_keys = max_keys
        self._windows: Dict[str, List[float]] = {}
        self._lockouts: Dict[str, dict] = {}

    def check_and_record(self, key: str, limit: int, window_seconds: int, now: Optional[float] = None) -> bool:
        """Returns True if allowed, False if rate limit exceeded."""
        ts = now if now is not None else time.time()
        with self._lock:
            if len(self._windows) > self._max_keys:
                self.prune(ts)
            kept = [t for t in self._windows.get(key, []) if ts - t < window_seconds]
            if len(kept) >= limit:
                self._windows[key] = kept
                return False
            kept.append(ts)
            self._windows[key] = kept
            return True

    def is_locked(self, key: str, now: Optional[float] = None) -> int:
        """Returns remaining lock seconds (0 if unlocked)."""
        ts = now if now is not None else time.time()
        with self._lock:
            info = self._lockouts.get(key)
            if not info:
                return 0
            remaining = info.get("locked_until", 0) - ts
            return int(remaining) if remaining > 0 else 0

    def record_failure(self, key: str, max_attempts: int = 5, lock_seconds: int = 900, now: Optional[float] = None) -> int:
        """Increment failure count; locks key once max_attempts reached. Returns new attempt count."""
        ts = now if now is not None else time.time()
        with self._lock:
            info = self._lockouts.get(key, {"attempts": 0, "locked_until": 0.0, "last_attempt": 0.0})
            info["attempts"] += 1
            info["last_attempt"] = ts
            if info["attempts"] >= max_attempts:
                info["locked_until"] = ts + lock_seconds
            self._lockouts[key] = info
            return info["attempts"]

    def clear_lockout(self, key: str) -> None:
        with self._lock:
            self._lockouts.pop(key, None)

    def prune(self, now: Optional[float] = None) -> int:
        """Drop expired sliding windows and lockouts."""
        ts = now if now is not None else time.time()
        removed = 0
        with self._lock:
            for k in list(self._windows.keys()):
                kept = [t for t in self._windows[k] if ts - t < 3600]
                if not kept:
                    self._windows.pop(k, None)
                    removed += 1
                else:
                    self._windows[k] = kept
            for k in list(self._lockouts.keys()):
                info = self._lockouts.get(k) or {}
                if info.get("locked_until", 0) < ts and ts - info.get("last_attempt", 0) > 3600:
                    self._lockouts.pop(k, None)
                    removed += 1
        return removed


class RedisStateStore(InMemoryStateStore):
    """Redis-backed sliding-window rate limiter for multi-worker horizontal scaling."""

    def __init__(self, redis_url: str):
        super().__init__()
        import redis  # type: ignore

        self._client = redis.Redis.from_url(redis_url, decode_responses=True, socket_timeout=2)
        self._client.ping()

    def check_and_record(self, key: str, limit: int, window_seconds: int, now: Optional[float] = None) -> bool:
        try:
            pipe = self._client.pipeline()
            rkey = f"kgs:rl:{key}"
            pipe.incr(rkey)
            pipe.expire(rkey, window_seconds, nx=True)
            count, _ = pipe.execute()
            return int(count) <= limit
        except Exception as exc:
            logging.getLogger(__name__).warning(f"Redis rate-limit fallback to memory: {exc}")
            return super().check_and_record(key, limit, window_seconds, now)


def create_state_store() -> InMemoryStateStore:
    """Create Redis store if REDIS_URL is set and reachable, else thread-safe in-memory store."""
    redis_url = os.getenv("REDIS_URL", "").strip()
    if redis_url:
        try:
            store = RedisStateStore(redis_url)
            logging.getLogger(__name__).info("Redis shared state store enabled.")
            return store
        except Exception as exc:
            logging.getLogger(__name__).warning(f"REDIS_URL configured but unavailable ({exc}); using in-memory store.")
    return InMemoryStateStore()
