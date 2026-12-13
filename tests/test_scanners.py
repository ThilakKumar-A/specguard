"""Scanner scenarios: what we extract, and what we must NOT be fooled by."""
from specguard.graph import Index, scan_texts
from specguard.config import DEFAULTS
from specguard.scanners import scan_file
from specguard.scanners.js_scanner import scan_js
from specguard.scanners.python_scanner import scan_python

PY = '''
from fastapi import APIRouter, Depends
router = APIRouter(prefix="/orders")
MAX_ITEMS = 100
LIMITS = {"free": 1, "pro": 10}
CACHE = {}

class Order(BaseModel):
    qty: int = Field(gt=0)
    status: str = "new"

@router.post("/{oid}/ship", status_code=202)
def ship(oid, user=Depends(require_role("ops"))):
    """Ship an order."""
    if user.suspended:
        raise HTTPException(403, "suspended")
    if order.total > 500:
        fee = 0
    elif order.total > 100:
        fee = 5
    assert oid
    return {"ok": True}

@app.route("/legacy", methods=["GET", "POST"])
@login_required
def legacy():
    if request.args.get("x") == "1":
        return "bad", 400
'''


def kinds(res):
    return sorted((r.kind, r.statement) for r in res.rules)


def test_python_extracts_all_rule_kinds():
    res = scan_python("svc/orders.py", PY)
    ks = {r.kind for r in res.rules}
    assert ks == {"constant", "field", "route", "permission", "guard", "branch"}
    stm = [r.statement for r in res.rules]
    assert "Exposes POST /orders/{oid}/ship -> 202" in stm
    assert "Requires require_role('ops')" in stm
    assert any("user.suspended" in s and "HTTPException" in s for s in stm)
    assert any(s.startswith("When `order.total > 500`: fee = 0") for s in stm)
    assert any(s.startswith("When `order.total > 100`: fee = 5") for s in stm)   # elif
    assert any("returns HTTP 400" in s for s in stm)
    assert {"Exposes GET /legacy", "Exposes POST /legacy", "Requires login_required"} <= set(stm)
    assert "Order.qty: int = Field(gt=0)" in stm
    assert not any(s.startswith("CACHE") for s in stm), "empty mutable containers are not rules"
    assert [(r.method, r.path) for r in res.routes][:1] == [("POST", "/orders/{oid}/ship")]


def test_semantic_hash_ignores_formatting_comments_docstrings():
    a = scan_python("m.py", "def f(x):\n    '''doc'''\n    return x+1\n")
    b = scan_python("m.py", "def f(x):\n    # a comment\n\n    return x + 1  # trailing\n")
    c = scan_python("m.py", "def f(x):\n    return x + 2\n")
    assert a.symbols[0].norm_hash == b.symbols[0].norm_hash != c.symbols[0].norm_hash


def test_rule_ids_stable_when_unrelated_guard_inserted_and_file_renamed():
    before = scan_texts({"a/pay.py": "def pay(amount, user):\n    if amount <= 0:\n        raise ValueError('x')\n"})
    after = scan_texts({"b/pay.py": "def pay(amount, user):\n    if user is None:\n        raise ValueError('u')\n"
                                    "    if amount <= 0:\n        raise ValueError('x')\n"})
    cfg = {**DEFAULTS, "features": {"pay": ["*"]}}
    ids_before = {r.rule_id for r in Index(before, cfg).rules}
    ids_after = {r.rule_id for r in Index(after, cfg).rules}
    assert ids_before < ids_after


def test_syntax_error_and_binary_files_do_not_crash():
    res = scan_python("bad.py", "def f(:\n")
    assert res.errors and not res.symbols
    assert scan_python("nul.py", "x = 1\x00").errors
    assert scan_js("bin.js", "\x00\x01").errors


def test_unicode_source():
    res = scan_python("ü.py", "PREIS_GRENZE = 'größer'\ndef f(x):\n    if x == 'ß':\n        raise ValueError('ü')\n")
    assert any("größer" in r.statement for r in res.rules)
    assert any("ß" in r.statement for r in res.rules)


JS = r'''
// app.get('/commented-out', handler)
const MAX_SEATS = 25;
const label = "if (x) { throw y }";
router.post('/api/v1/projects/:id/archive', requireRole('admin'), async (req, res) => {
  const tpl = `/* not a comment ${req.params.id} */`;
  if (!req.user) {
    return res.status(401).json({ error: 'auth' });
  }
  if (project.members.length > MAX_SEATS) { throw new Error('too many') }
  if (project.plan === 'free') { discount = 0 }
  res.json({ ok: true });
});
export function archiveAll(list) {
  for (const p of list) { if (p.locked) throw new Error('locked'); }
}
class Billing {
  charge(amount) {
    if (amount < 0) { throw new RangeError('neg') }
    return amount;
  }
}
'''


def test_js_routes_guards_constants_permissions():
    res = scan_js("src/routes/projects.ts", JS)
    stm = [r.statement for r in res.rules]
    assert [(r.method, r.path) for r in res.routes] == [("POST", "/api/v1/projects/:id/archive")]
    assert "MAX_SEATS = 25" in stm
    assert any(s.startswith("Requires requireRole('admin')") for s in stm)
    assert any("!req.user" in s and "401" in s for s in stm)
    assert any("MAX_SEATS" in s and s.startswith("Rejects") for s in stm)
    assert any(s.startswith("When `project.plan === 'free'`") for s in stm)
    assert any("p.locked" in s for s in stm)
    assert any("amount < 0" in s for s in stm)
    quals = {s.qualname for s in res.symbols}
    assert {"archiveAll", "Billing", "Billing.charge", "POST /api/v1/projects/:id/archive"} <= quals
    assert not any("commented-out" in r.path for r in res.routes)
    # the string containing "if (x) { throw y }" must not produce a rule
    assert not any("(x)" in s for s in stm)


def test_js_hash_ignores_comments_and_whitespace():
    a = scan_js("a.js", "function f(a){ return a+1 }")
    b = scan_js("a.js", "function f(a) {\n  // hi\n  return a + 1\n}")
    assert a.symbols[0].norm_hash == b.symbols[0].norm_hash


def test_js_tests_link_to_routes_via_http_paths():
    files = {
        "src/app.js": "app.post('/invoices/:id/pay', (req, res) => { if (inv.paid) { return res.status(409).end() } });",
        "src/app.test.js": "test('pays once', async () => { await request(app).post('/invoices/42/pay').expect(409) })",
    }
    idx = Index(scan_texts(files), DEFAULTS)
    (tid, t), = idx.tests.items()
    assert tid == "src/app.test.js::pays once"
    assert "src/app.js::POST /invoices/:id/pay" in t["covers"]


def test_python_tests_link_through_call_graph_and_fstrings():
    files = {
        "app/svc.py": "def helper(x):\n    return x\n\ndef api(x):\n    return helper(x)\n",
        "app/routes.py": "@app.post('/items/{id}/close')\ndef close(id):\n    return 1\n",
        "tests/test_svc.py": "def test_api():\n    assert api(1)\n\ndef test_close():\n    c.post(f'/items/{7}/close')\n",
    }
    idx = Index(scan_texts(files), DEFAULTS)
    assert "app/svc.py::helper" in idx.tests["tests/test_svc.py::test_api"]["covers"]
    assert "app/routes.py::close" in idx.tests["tests/test_svc.py::test_close"]["covers"]


def test_non_code_files_ignored():
    assert not scan_file("README.md", "# hi").symbols
    assert not scan_file("lib.min.js", "function a(){}").symbols


FLASK_FORM = '''
bp = Blueprint("blog", __name__)

@bp.route("/")
def index():
    return 1

@bp.route("/create", methods=("GET", "POST"))
@login_required
def create():
    if request.method == "POST":
        title = request.form["title"]
        error = None
        if not title:
            error = "Title is required."
        if error is not None:
            flash(error)
    return 2

def get_post(id):
    if post is None:
        abort(404)
    return post
'''


def test_flask_form_validation_is_a_guard_and_method_dispatch_is_not():
    rules = scan_python("blog.py", FLASK_FORM).rules
    stmts = [r.statement for r in rules]
    assert any("not title" in s and "Title is required." in s for s in stmts)
    assert not any("request.method" in s for s in stmts)
    assert any(r.kind == "permission" and "login_required" in r.statement for r in rules)


def test_action_routes_and_one_new_route_do_not_relabel_a_file():
    idx = Index(scan_texts({"flaskr/blog.py": FLASK_FORM}), DEFAULTS)
    assert {r.feature for r in idx.rules} == {"blog"}
    with_about = FLASK_FORM + '\n@bp.route("/about")\ndef about():\n    return 3\n'
    idx2 = Index(scan_texts({"flaskr/blog.py": with_about}), DEFAULTS)
    old = {r.rule_id for r in idx.rules}
    assert old <= {r.rule_id for r in idx2.rules}, "existing rule ids must survive an added route"


def test_type_annotations_are_not_behaviour():
    a = "def f(lifespan):\n    if lifespan is None:\n        self.ctx: typing.Callable[[Any], Any] = Default(self)\n"
    b = "def f(lifespan):\n    if lifespan is None:\n        self.ctx: Lifespan = Default(self)\n"
    ra, rb = scan_python("r.py", a).rules, scan_python("r.py", b).rules
    assert ra and [r.fingerprint for r in ra] == [r.fingerprint for r in rb]


def test_route_paths_with_regex_characters_do_not_crash():
    from specguard.model import Route
    def m(p, u):
        return bool(Route(method="GET", path=p, handler="h", file="f", line=1).regex().match(u))
    assert m("/api/*", "/api/x/y") and m("/user/:id/:op?", "/user/1") and m("/user/:id/:op?", "/user/1/edit")
    assert m("/a+b", "/a+b") and not m("/a+b", "/aab") and m("/(x)", "/(x)")


def test_js_test_directories_are_tests_not_product():
    from specguard.scanners import is_test_file
    assert is_test_file("test/app.options.js") and is_test_file("packages/api/tests/x.ts")
    assert is_test_file("src/a.spec.ts") and not is_test_file("lib/router/index.js")
    assert not scan_js("test/app.js", "app.get('/users', function(req, res){ res.send(1) })").rules
