"""Small in-process sliding-window rate limiter.

Enough to stop one visitor burning the Gemini quota or brute-forcing the login
form on a single-instance deployment. State lives in this process's memory, so
the production server runs one worker with several threads (see Procfile).
"""
import threading
import time
from collections import defaultdict, deque
from functools import wraps

from flask import jsonify, request
from flask_login import current_user

_hits = defaultdict(deque)
_lock = threading.Lock()


def _client_key() -> str:
    if current_user and current_user.is_authenticated:
        return f'user:{current_user.id}'
    return f'ip:{request.remote_addr or "unknown"}'


def check(bucket: str, key: str, limit: int, window: int):
    """Record a hit. Returns (allowed, seconds_until_retry)."""
    now = time.monotonic()
    k = (bucket, key)
    with _lock:
        q = _hits[k]
        while q and now - q[0] >= window:
            q.popleft()
        if len(q) >= limit:
            return False, max(1, int(window - (now - q[0])) + 1)
        q.append(now)
        return True, 0


def reset():
    with _lock:
        _hits.clear()


def rate_limit(bucket: str, limit: int, window: int = 60):
    """Limit a route to ``limit`` calls per ``window`` seconds per user (or IP)."""
    def decorator(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            allowed, retry = check(bucket, _client_key(), limit, window)
            if not allowed:
                resp = jsonify({
                    'success': False,
                    'message': f'Too many requests. Try again in {retry}s.',
                    'error': 'RateLimited',
                })
                resp.status_code = 429
                resp.headers['Retry-After'] = str(retry)
                return resp
            return view(*args, **kwargs)
        return wrapper
    return decorator
