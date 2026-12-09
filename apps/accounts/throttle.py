from django.core.cache import cache

MAX_FAILURES = 5
WINDOW = 15 * 60


def _key(username, ip):
    return f"login-fail:{(username or '').lower()}:{ip}"


def is_locked(username, ip):
    return cache.get(_key(username, ip), 0) >= MAX_FAILURES or cache.get(f"login-fail-ip:{ip}", 0) >= 4 * MAX_FAILURES


def record_failure(username, ip):
    for k in (_key(username, ip), f"login-fail-ip:{ip}"):
        try:
            cache.incr(k)
        except ValueError:
            cache.set(k, 1, WINDOW)


def reset(username, ip):
    cache.delete(_key(username, ip))
