"""Tiny framework shim so the demo runs with no dependencies (FastAPI/Flask style decorators)."""


class HTTPError(Exception):
    def __init__(self, status, detail=""):
        super().__init__(f"{status} {detail}")
        self.status, self.detail = status, detail


class Model:
    def __init__(self, **kw):
        for k, v in type(self).__dict__.items():
            if not k.startswith("_") and not callable(v):
                setattr(self, k, v)
        for k, v in kw.items():
            setattr(self, k, v)


class Router:
    registry = []

    def __init__(self, prefix=""):
        self.prefix = prefix

    def _add(self, method, path):
        def deco(fn):
            Router.registry.append((method, self.prefix + path, fn))
            return fn
        return deco

    def get(self, path):
        return self._add("GET", path)

    def post(self, path):
        return self._add("POST", path)


class Client:
    """Test client: dispatches '/invoices/7/refund' to the matching handler."""

    def __init__(self, user):
        self.user = user

    def call(self, method, path, **body):
        for m, p, fn in Router.registry:
            parts, want = path.strip("/").split("/"), p.strip("/").split("/")
            if m == method and len(parts) == len(want) and all(
                    w.startswith("{") or w == x for w, x in zip(want, parts)):
                params = {w[1:-1]: x for w, x in zip(want, parts) if w.startswith("{")}
                try:
                    return 200, fn(self.user, **params, **body)
                except HTTPError as e:
                    return e.status, e.detail
        return 404, "not found"
