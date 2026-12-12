import functools

from app.web import HTTPError

ROLES = ("owner", "billing_admin", "member")


def require_role(*roles):
    def deco(fn):
        @functools.wraps(fn)
        def inner(user, *a, **kw):
            if user.get("role") not in roles:
                raise HTTPError(403, "forbidden")
            return fn(user, *a, **kw)
        return inner
    return deco
