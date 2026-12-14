import hashlib

from django.core.cache import cache

LOGIN_FAILURE_LIMIT = 5
LOGIN_LOCK_SECONDS = 15 * 60


def login_cache_keys(email, ip_address):
    normalized = email.strip().lower()
    email_digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:24]
    ip_digest = hashlib.sha256((ip_address or "unknown").encode("utf-8")).hexdigest()[:24]
    return (f"login:email:{email_digest}", f"login:ip:{ip_digest}")


def login_is_rate_limited(email, ip_address):
    return any(cache.get(key, 0) >= LOGIN_FAILURE_LIMIT for key in login_cache_keys(email, ip_address))


def record_failed_login(email, ip_address):
    for key in login_cache_keys(email, ip_address):
        if cache.add(key, 1, timeout=LOGIN_LOCK_SECONDS):
            continue
        try:
            cache.incr(key)
        except ValueError:
            cache.set(key, 1, timeout=LOGIN_LOCK_SECONDS)


def clear_login_failures(email, ip_address):
    cache.delete_many(login_cache_keys(email, ip_address))
