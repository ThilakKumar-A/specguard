"""Screen checks: the spec's screens section, picking screens for a PR, and checking them on a preview build."""
import contextlib
import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from specguard import screens as sm
from specguard import spec as specmod
from specguard.cli import main as cli_main
from specguard.config import load_config
from specguard.guard import check, to_markdown

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEMO_SPEC = os.path.join(ROOT, "examples", "acme_billing", ".specguard", "spec.json")
PRICING_HTML = "app/templates/pricing.html"
LAYOUT_HTML = "app/templates/layout.html"
USERS = "app/users/accounts.py"


def demo_screens():
    with open(DEMO_SPEC, encoding="utf-8") as f:
        return json.load(f)["screens"]


# ------------------------------------------------------------------------------ helpers
@contextlib.contextmanager
def serve_pages(pages: dict):
    """Serve {path: (status, html)} on a free local port."""
    class H(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            status, body = pages.get(self.path, (404, "<h1>nope</h1>"))
            data = body.encode()
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        yield f"http://127.0.0.1:{srv.server_address[1]}"
    finally:
        srv.shutdown()
        srv.server_close()


@contextlib.contextmanager
def demo_site(repo_path):
    """Run the demo app's pages from the PR's working tree: our stand-in for a preview deploy."""
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    p = subprocess.Popen([sys.executable, "-m", "app.site", "--port", "0"], cwd=repo_path, env=env,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        line = p.stdout.readline()
        assert "http://" in line, p.stderr.read()
        yield line.strip().rsplit(" ", 1)[-1]
    finally:
        p.terminate()
        p.wait(timeout=10)


def with_screens(demo, screens=None):
    """Add the demo's screens to the approved spec on main, then go back to the PR branch."""
    demo.git("checkout", "-q", "main")
    sp = specmod.load(demo.path)
    sp["screens"] = screens if screens is not None else demo_screens()
    specmod.save(demo.path, sp)
    demo.commit("approve screens")
    demo.git("checkout", "-q", "pr")
    demo.git("merge", "-q", "main")
    return demo


def run_check(demo, preview, **opts):
    rep = check(demo.path, "main", demo.cfg, run=False, preview_url=preview,
                screen_opts={"driver": "http", **opts})
    md = to_markdown(rep)
    json.dumps(rep, default=list)
    return rep, md


def cats(rep):
    return {f["category"] for f in rep["findings"]}


# ------------------------------------------------------------------------------ spec format
def test_demo_screens_are_valid():
    assert sm.validate(demo_screens()) == []


@pytest.mark.parametrize("bad, msg", [
    ([{"path": "/x", "expect": {"text": ["a"]}}], "`name` is required"),
    ([{"name": "A", "path": "x", "expect": {"text": ["a"]}}], "must start with '/'"),
    ([{"name": "A", "path": "/", "expect": {}}], "nothing would be checked"),
    ([{"name": "A", "path": "/", "expect": {"text": "a"}}], "list of non-empty strings"),
    ([{"name": "A", "path": "/", "expect": {"colour": ["red"]}}], "unknown expectation"),
    ([{"name": "A", "path": "/", "expect": {"status": "200"}}], "HTTP status"),
    ([{"name": "A", "path": "/", "expect": {"text": ["a"]}, "files": "app/*"}], "list of file globs"),
    ([{"name": "A", "path": "/", "expect": {"text": ["a"]}, "colour": 1}], "unknown key"),
    ([{"name": "A", "path": "/", "expect": {"text": ["a"]}}, {"name": "A", "path": "/b", "expect": {"text": ["b"]}}],
     "duplicate name"),
    ({"name": "A"}, "must be a list"),
])
def test_invalid_screens_are_explained(bad, msg):
    errs = sm.validate(bad)
    assert errs and any(msg in e for e in errs), errs


def test_select_by_changed_files_and_modes():
    screens = demo_screens() + [{"name": "Status", "path": "/status", "expect": {"text": ["OK"]}}]
    pick = lambda paths, mode="changed", changed=(): {s["name"]: why for s, why in sm.select(screens, paths, mode, changed)}
    # a template change picks only its screen (+ the screen with no files, which is always checked)
    assert pick([PRICING_HTML]) == {"Pricing": f"`{PRICING_HTML}` changed", "Status": "no files listed, checked on every PR"}
    # `app/billing/**` matches nested files; the shared layout picks every screen that lists it
    assert set(pick(["app/billing/pricing.py"])) == {"Invoice", "Status"}
    assert set(pick([LAYOUT_HTML])) == {"Home", "Pricing", "Invoice", "Status"}
    assert set(pick(["README.md"])) == {"Status"}
    assert set(pick([], "all")) == {"Home", "Pricing", "Invoice", "Status"}
    assert pick([PRICING_HTML], "none") == {}
    assert pick([], changed={"Home"})["Home"] == "screen spec changed in this PR"
    with pytest.raises(ValueError):
        sm.select(screens, [], "some")


def test_spec_changes_and_urls():
    a = [{"name": "A", "path": "/a", "expect": {"text": ["x"]}}, {"name": "B", "path": "/b", "expect": {"text": ["y"]}}]
    b = [{"name": "A", "path": "/a", "expect": {"text": ["x", "z"]}}, {"name": "C", "path": "/c", "expect": {"text": ["w"]}}]
    assert sm.spec_changes(a, b) == {"added": ["C"], "removed": ["B"], "changed": ["A"]}
    assert sm.spec_changes(a, a) == {"added": [], "removed": [], "changed": []}
    assert sm.screen_url("https://pr-7.example.app/", "/pricing?x=1") == "https://pr-7.example.app/pricing?x=1"
    assert sm.screen_url("https://example.app/base", "/p") == "https://example.app/base/p"


# ------------------------------------------------------------------------------ reading a page
PAGE = """<!doctype html><html><head><title> Shop  ·  Cart </title><style>.x{color:red}</style>
<script>var secret = "Checkout now";</script></head><body>
<nav><a href="/">Home</a> <a>no href</a> <span role="link">Help</span></nav>
<main id="cart" class="box wide" data-state="ready">
  <h1>Your   cart</h1>
  <ul class="items"><li class="item">Tea</li><li class="item">Cake</li></ul>
  <form action="/pay"><input type="submit" value="Pay now"></form>
  <button aria-label="Close dialog">×</button>
  <div hidden><button>Hidden button</button>Hidden text</div>
  <p style="display: none">Invisible promo</p>
  <input type="hidden" value="tok">
</main></body></html>"""


def test_snapshot_reads_what_a_user_sees():
    sels = ["#cart", "main.box.wide", "ul > li.item", "main li", "[data-state=ready]", "[data-state^=rea]",
            "form[action='/pay']", "#missing", "div button", "p", "ul > .nope", "a:has(b"]
    snap = sm.snapshot_html(PAGE, 200, sels)
    assert snap["title"] == "Shop · Cart"
    text = sm._norm(snap["text"])
    assert "your cart" in text and "tea" in text and "pay now" in text
    assert "hidden text" not in text and "invisible promo" not in text and "checkout now" not in text
    assert "Pay now" in snap["buttons"] and "Close dialog" in snap["buttons"] and "Hidden button" not in snap["buttons"]
    assert snap["links"] == ["Home", "Help"]
    e = snap["elements"]
    assert e["#cart"] and e["main.box.wide"] and e["ul > li.item"] and e["main li"] and e["[data-state=ready]"]
    assert e["[data-state^=rea]"] and e["form[action='/pay']"]
    assert e["#missing"] is False and e["div button"] is False   # only inside a hidden div
    assert e["p"] is False and e["ul > .nope"] is False
    assert e["a:has(b"] == "invalid"


def test_evaluate_lists_every_problem_in_plain_words():
    snap = sm.snapshot_html(PAGE, 200, ["#cart", "#gone", "a:has(b"])
    ok = {"title": "cart", "text": ["YOUR CART", "tea"], "buttons": ["pay"], "links": ["home"], "elements": ["#cart"],
          "absent_text": ["Out of stock"]}
    assert sm.evaluate(snap, ok) == []
    bad = {"title": "Basket", "text": ["Coffee"], "buttons": ["Refund"], "links": ["Careers"],
           "elements": ["#gone", "a:has(b"], "absent_text": ["Tea"], "status": 201}
    assert sm.evaluate(snap, bad) == [
        "Page returned HTTP 200, expected 201",
        "Title should contain \"Basket\" but is \"Shop · Cart\"",
        "Text \"Coffee\" is missing",
        "Button \"Refund\" is missing",
        "Link \"Careers\" is missing",
        "Element `#gone` is missing or hidden",
        "Selector `a:has(b` is not valid CSS",
        "Text \"Tea\" should not be shown but is",
    ]
    assert sm.evaluate({**snap, "status": 500}, {"text": ["tea"]}) == ["Page returned HTTP 500"]


def test_http_driver_against_a_live_server():
    pages = {"/": (200, PAGE), "/boom": (500, "<h1>Error</h1>"), "/slow": (200, "<div id='late'></div>")}
    with serve_pages(pages) as url:
        sel = [({"name": "Cart", "path": "/", "expect": {"text": ["Tea"], "buttons": ["Pay now"]}}, "x"),
               ({"name": "Boom", "path": "/boom", "expect": {"text": ["Error"]}}, "x"),
               ({"name": "Gone", "path": "/nope", "expect": {"text": ["nope"], "status": 404}}, "x"),
               ({"name": "Wait", "path": "/slow", "wait_for": "#never", "expect": {"text": ["x"]}}, "x")]
        out = sm.run(sel, url, driver="http")
    res = {r["name"]: r for r in out["results"]}
    assert out["driver"] == "HTML only (no browser)"
    assert res["Cart"]["status"] == "match"
    assert res["Boom"]["status"] == "broken" and res["Boom"]["problems"] == ["Page returned HTTP 500"]
    assert res["Gone"]["status"] == "match"          # a 404 that the spec expects is fine
    assert res["Wait"]["status"] == "broken" and "never appeared" in res["Wait"]["problems"][0]
    assert res["Cart"]["url"] == url + "/"


def test_unreachable_preview_is_reported_not_crashed():
    sel = [({"name": "A", "path": "/", "expect": {"text": ["x"]}}, "x")]
    out = sm.run(sel, "http://127.0.0.1:9", driver="http", wait_s=0)
    assert out["results"][0]["status"] == "error" and "did not answer" in out["warnings"][0]


def test_preview_headers_are_sent():
    seen = {}

    class H(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            seen["h"] = self.headers.get("x-vercel-protection-bypass")
            ok = seen["h"] == "s3cret"
            body = b"<p>Welcome</p>" if ok else b"<p>Login</p>"
            self.send_response(200 if ok else 401)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{srv.server_address[1]}"
        sel = [({"name": "A", "path": "/", "expect": {"text": ["Welcome"]}}, "x")]
        assert sm.run(sel, url, "http")["results"][0]["status"] == "broken"
        out = sm.run(sel, url, "http", headers={"x-vercel-protection-bypass": "s3cret"})
        assert out["results"][0]["status"] == "match"
        assert "s3cret" not in json.dumps(out) and "s3cret" not in "\n".join(sm.to_markdown(out))
    finally:
        srv.shutdown()
        srv.server_close()


# ------------------------------------------------------------------------------ the PR check, end to end
def test_pr_that_breaks_a_screen_fails_even_though_no_backend_rule_changed(demo):
    with_screens(demo)
    demo.replace(PRICING_HTML, '<button type="submit">Upgrade to Pro</button>', '<button type="submit">Buy</button>')
    with demo_site(demo.path) as preview:
        rep, md = run_check(demo, preview)
    assert rep["verdict"] == "fail"
    assert cats(rep) == {"screen_broken"}                 # no approved backend rule changed
    res = {r["name"]: r for r in rep["screens"]["results"]}
    assert set(res) == {"Pricing"} and res["Pricing"]["problems"] == ["Button \"Upgrade to Pro\" is missing"]
    assert set(rep["screens"]["skipped"]) == {"Home", "Invoice"}
    assert "a screen no longer matches the spec" in md and "🔴 broke" in md and "Upgrade to Pro" in md
    assert "How to resolve a broken screen" in md and "ask a spec owner to run" not in md


def test_harmless_pr_passes_with_screens_matching(demo):
    with_screens(demo)
    demo.replace(LAYOUT_HTML, "background: #2b59c3", "background: #1f8a4c")   # new button colour
    with demo_site(demo.path) as preview:
        rep, md = run_check(demo, preview)
    assert rep["verdict"] == "pass", md
    assert [r["status"] for r in rep["screens"]["results"]] == ["match"] * 3   # layout is shared by every screen
    assert "✅ **SpecGuard: no approved behaviour affected**" in md and "all 3 match spec" in md


def test_code_change_breaks_rule_and_screen_together(demo):
    with_screens(demo)
    demo.replace(USERS, '"pro": 50', '"pro": 500')
    with demo_site(demo.path) as preview:
        rep, md = run_check(demo, preview)
    assert rep["verdict"] == "fail" and {"violation", "screen_broken"} <= cats(rep)
    broken = [r for r in rep["screens"]["results"] if r["status"] == "broken"]
    assert [r["name"] for r in broken] == ["Pricing"] and "Text \"Up to 50 seats\" is missing" in broken[0]["problems"]
    assert "approved behaviour is broken" in md and "How to resolve:" in md


def test_build_leftovers_do_not_pick_screens(demo):
    with_screens(demo)
    demo.write("app/billing/node_modules/lib.js", "x = 1")    # untracked, not in .gitignore, but excluded
    with demo_site(demo.path) as preview:
        rep, _ = run_check(demo, preview)
    assert rep["screens"]["results"] == [] and rep["verdict"] == "pass"


def test_backend_only_change_checks_only_linked_screens(demo):
    with_screens(demo)
    demo.replace("app/billing/pricing.py", '"DE": 0.19', '"DE": 0.16')
    with demo_site(demo.path) as preview:
        rep, _ = run_check(demo, preview)
    res = {r["name"]: r for r in rep["screens"]["results"]}
    assert set(res) == {"Invoice"} and res["Invoice"]["problems"] == ["Text \"Total: $1,190.00\" is missing"]


def test_mode_all_and_none(demo):
    with_screens(demo)
    with demo_site(demo.path) as preview:
        rep, _ = run_check(demo, preview, mode="all")
        assert len(rep["screens"]["results"]) == 3 and rep["verdict"] == "pass"
        rep, md = run_check(demo, preview, mode="none")
        assert rep["screens"]["results"] == [] and rep["verdict"] == "pass"


def test_screens_but_no_preview_url_warns(demo):
    with_screens(demo)
    demo.replace(PRICING_HTML, "Upgrade to Pro", "Buy")
    rep, md = run_check(demo, None)
    assert rep["verdict"] == "pass" and "no preview URL was given" in md


def test_unreachable_preview_needs_review_but_does_not_block(demo):
    with_screens(demo)
    demo.replace(PRICING_HTML, "Upgrade to Pro", "Buy")
    rep, md = run_check(demo, "http://127.0.0.1:9")
    assert rep["verdict"] == "review" and cats(rep) == {"screen_error"}
    assert "screens could not be checked" in md
    rep, _ = run_check(demo, "http://127.0.0.1:9", unreachable_blocks=True)
    assert rep["verdict"] == "fail"


def test_screen_blocking_can_be_turned_off(demo):
    with_screens(demo)
    demo.replace(PRICING_HTML, "Upgrade to Pro", "Buy")
    with demo_site(demo.path) as preview:
        rep, _ = run_check(demo, preview, blocking=False)
    assert rep["verdict"] == "review" and cats(rep) == {"screen_broken"}


def test_screen_changed_in_pr_is_checked_and_flagged(demo):
    with_screens(demo)
    demo.replace(PRICING_HTML, "Upgrade to Pro", "Go Pro")
    sp = specmod.load(demo.path)
    for s in sp["screens"]:
        if s["name"] == "Pricing":
            s["expect"]["buttons"] = ["Go Pro"]
    sp["screens"].append({"name": "Not found", "path": "/nope", "expect": {"status": 404, "text": ["Page not found"]}})
    specmod.save(demo.path, sp)
    with demo_site(demo.path) as preview:
        rep, md = run_check(demo, preview)
    assert rep["screens"]["changes"] == {"added": ["Not found"], "removed": [], "changed": ["Pricing"]}
    assert all(r["status"] == "match" for r in rep["screens"]["results"])
    assert rep["verdict"] == "review" and "Screen expectations changed in this PR" in md


def test_invalid_screens_in_pr_block(demo):
    with_screens(demo)
    sp = specmod.load(demo.path)
    sp["screens"].append({"name": "Bad", "path": "nope", "expect": {}})
    specmod.save(demo.path, sp)
    rep, md = run_check(demo, "http://127.0.0.1:9")
    assert rep["verdict"] == "fail" and "spec_invalid" in cats(rep) and "Screens:" in md


def test_existing_checks_unchanged_without_screens(demo):
    demo.replace(USERS, '"pro": 50', '"pro": 500')
    rep = check(demo.path, "main", demo.cfg, run=False)
    assert rep["verdict"] == "fail" and rep["screens"]["results"] == [] and "Screens" not in to_markdown(rep)


# ------------------------------------------------------------------------------ CLI and config
def test_cli_screens_add_list_check_remove(tmp_path, capsys):
    repo = str(tmp_path)
    args = ["-C", repo, "screens", "add", "--name", "Cart", "--path", "/", "--text", "Tea", "--button", "Pay now",
            "--element", "#cart", "--file", "web/*.html"]
    cli_main(args)
    sp = specmod.load(repo)
    assert sp["screens"] == [{"name": "Cart", "path": "/", "files": ["web/*.html"],
                              "expect": {"text": ["Tea"], "buttons": ["Pay now"], "elements": ["#cart"]}}]
    cli_main(["-C", repo, "screens", "add", "--name", "Cart", "--path", "/", "--text", "Cake"])   # same name replaces
    assert specmod.load(repo)["screens"][0]["expect"]["text"] == ["Cake"]
    with pytest.raises(SystemExit):
        cli_main(["-C", repo, "screens", "add", "--name", "X", "--path", "nope", "--text", "a"])
    with serve_pages({"/": (200, PAGE)}) as url:
        cli_main(["-C", repo, "screens", "add", "--name", "Cart", "--path", "/", "--text", "Tea"])
        with pytest.raises(SystemExit) as e:
            cli_main(["-C", repo, "screens", "check", "--url", url, "--screen-driver", "http"])
        assert e.value.code == 0
        cli_main(["-C", repo, "screens", "add", "--name", "Cart", "--path", "/", "--text", "Coffee", "--text", "Tea"])
        with pytest.raises(SystemExit) as e:
            cli_main(["-C", repo, "screens", "check", "--url", url, "--screen-driver", "http"])
        assert e.value.code == 1
    out = capsys.readouterr().out
    assert "Text \"Coffee\" is missing" in out
    with pytest.raises(SystemExit) as e:
        cli_main(["-C", repo, "screens", "list"])
    assert e.value.code == 0
    cli_main(["-C", repo, "screens", "remove", "--name", "Cart"])
    assert specmod.load(repo)["screens"] == []


def test_cli_check_with_preview(demo, capsys, monkeypatch):
    with_screens(demo)
    demo.replace(PRICING_HTML, "Upgrade to Pro", "Buy")
    out = os.path.join(demo.path, "specguard.md")
    with demo_site(demo.path) as preview:
        monkeypatch.setenv("SPECGUARD_PREVIEW_URL", preview)
        monkeypatch.setenv("SPECGUARD_PREVIEW_HEADERS", "X-Test: 1")
        with pytest.raises(SystemExit) as e:
            cli_main(["-C", demo.path, "check", "--base", "main", "--no-tests", "--screen-driver", "http",
                      "--out", out])
    assert e.value.code == 1
    with open(out, encoding="utf-8") as f:
        assert "Button \"Upgrade to Pro\" is missing" in f.read()


def test_config_merges_screen_settings(tmp_path):
    os.makedirs(tmp_path / ".specguard")
    (tmp_path / ".specguard" / "config.json").write_text(json.dumps({"screens": {"mode": "all", "bogus": 1}}))
    cfg = load_config(str(tmp_path))
    assert cfg["screens"]["mode"] == "all" and cfg["screens"]["driver"] == "auto" and "bogus" not in cfg["screens"]


def test_export_lists_screens(tmp_path):
    sp = specmod.empty()
    sp["screens"] = demo_screens()
    md = specmod.to_markdown(sp)
    assert "## Screens" in md and "button \"Upgrade to Pro\"" in md and "`/pricing`" in md


# ------------------------------------------------------------------------------ real browser (when installed)
def _browser_ok():
    try:
        d = sm.PlaywrightDriver()
        d.__enter__()
        d.__exit__(None, None, None)
        return True
    except Exception:  # noqa: BLE001
        return False


@pytest.mark.skipif(not _browser_ok(), reason="Playwright + Chromium not installed")
def test_browser_sees_javascript_rendered_pages(tmp_path):
    js_page = """<html><head><title>App</title></head><body><div id="root"></div><script>
      setTimeout(() => { document.getElementById('root').innerHTML =
        '<h1>Dashboard</h1><button>Export CSV</button><p class="later">Loaded</p>'; }, 400);
    </script></body></html>"""
    screen = {"name": "Dash", "path": "/", "expect": {"text": ["Dashboard"], "buttons": ["Export CSV"],
                                                         "elements": ["#root .later"]}}
    with serve_pages({"/": (200, js_page)}) as url:
        http = sm.run([(screen, "x")], url, driver="http")
        browser = sm.run([(screen, "x")], url, driver="playwright", screenshots=str(tmp_path))
        broken = {**screen, "name": "Dash broken", "expect": {"buttons": ["Import CSV"]}}
        shot = sm.run([(broken, "x")], url, driver="playwright", screenshots=str(tmp_path))
    assert http["results"][0]["status"] == "broken"            # no JavaScript: the page looks empty
    assert browser["driver"] == "Chromium (Playwright)" and browser["results"][0]["status"] == "match"
    assert shot["results"][0]["status"] == "broken" and os.path.exists(shot["results"][0]["screenshot"])


def test_auto_driver_falls_back_to_html_with_a_warning(monkeypatch):
    class Boom(sm.PlaywrightDriver):
        def __enter__(self):
            raise ImportError("No module named 'playwright'")
    monkeypatch.setattr(sm, "PlaywrightDriver", Boom)
    d, warn = sm.make_driver("auto")
    assert isinstance(d, sm.HttpDriver) and "No browser available" in warn
    with pytest.raises(RuntimeError, match="playwright install chromium"):
        sm.make_driver("playwright")
