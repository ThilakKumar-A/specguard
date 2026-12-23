"""Screen checks: what each page of the app must show, checked on a preview build.

Screens live next to the rules, in ``.specguard/spec.json`` under a top-level ``"screens"`` list::

    "screens": [
      {
        "name": "Pricing page",
        "path": "/pricing",
        "files": ["app/templates/pricing.html", "app/users/accounts.py"],
        "expect": {
          "title": "Pricing",
          "text": ["Pro", "$50 / month"],
          "buttons": ["Upgrade to Pro"],
          "links": ["Contact sales"],
          "elements": ["#plans", "form[action='/checkout']"],
          "absent_text": ["Something went wrong"],
          "status": 200
        },
        "wait_for": "#plans"
      }
    ]

* ``name`` (required, unique) and ``path`` (required, starts with ``/``, may include a query string).
* ``files``: globs of the source files that draw this screen. On a pull request a screen is checked when
  a changed file matches one of its globs. A screen with no ``files`` is checked on every pull request.
* ``expect``: every entry is optional.

  - ``title``: text the page title must contain.
  - ``text``: text that must be visible on the page.
  - ``buttons`` / ``links``: a visible button / link whose label contains this text.
  - ``elements``: CSS selectors; at least one matching element must be visible.
  - ``absent_text``: text that must NOT be visible.
  - ``status``: the HTTP status of the page (default: anything below 400).

  Text matching ignores upper/lower case and extra spaces.
* ``wait_for``: optional CSS selector to wait for before checking (for pages that load data).
"""
from __future__ import annotations

import fnmatch
import html.parser
import json
import os
import re
import time
import urllib.error
import urllib.request

EXPECT_KEYS = {"title": str, "text": list, "buttons": list, "links": list, "elements": list,
               "absent_text": list, "status": int}
SCREEN_KEYS = {"name", "path", "files", "expect", "wait_for", "note"}
MODES = ("changed", "all", "none")


class ScreenSpecError(ValueError):
    pass


# --------------------------------------------------------------------------- spec handling
def get(spec: dict) -> list[dict]:
    return list(spec.get("screens") or [])


def validate(screens) -> list[str]:
    """Return a list of human-readable problems (empty list = valid)."""
    errs: list[str] = []
    if screens is None:
        return errs
    if not isinstance(screens, list):
        return ["`screens` must be a list"]
    names = set()
    for i, s in enumerate(screens):
        where = f"screens[{i}]"
        if not isinstance(s, dict):
            errs.append(f"{where} must be an object")
            continue
        name = s.get("name")
        if not isinstance(name, str) or not name.strip():
            errs.append(f"{where}: `name` is required")
        else:
            where = f"screen '{name}'"
            if name in names:
                errs.append(f"{where}: duplicate name")
            names.add(name)
        path = s.get("path")
        if not isinstance(path, str) or not path.startswith("/"):
            errs.append(f"{where}: `path` is required and must start with '/'")
        for k in s:
            if k not in SCREEN_KEYS:
                errs.append(f"{where}: unknown key `{k}`")
        files = s.get("files", [])
        if not isinstance(files, list) or not all(isinstance(f, str) and f for f in files):
            errs.append(f"{where}: `files` must be a list of file globs")
        if "wait_for" in s and not isinstance(s["wait_for"], str):
            errs.append(f"{where}: `wait_for` must be a CSS selector string")
        exp = s.get("expect", {})
        if not isinstance(exp, dict):
            errs.append(f"{where}: `expect` must be an object")
            continue
        for k, v in exp.items():
            typ = EXPECT_KEYS.get(k)
            if typ is None:
                errs.append(f"{where}: unknown expectation `{k}` (use {', '.join(EXPECT_KEYS)})")
            elif typ is list and not (isinstance(v, list) and all(isinstance(x, str) and x.strip() for x in v)):
                errs.append(f"{where}: `expect.{k}` must be a list of non-empty strings")
            elif typ is str and not (isinstance(v, str) and v.strip()):
                errs.append(f"{where}: `expect.{k}` must be a non-empty string")
            elif typ is int and not (isinstance(v, int) and not isinstance(v, bool) and 100 <= v <= 599):
                errs.append(f"{where}: `expect.status` must be an HTTP status code")
        if not any(exp.get(k) for k in EXPECT_KEYS):
            errs.append(f"{where}: `expect` is empty, so nothing would be checked")
    return errs


def ensure_valid(screens) -> None:
    errs = validate(screens)
    if errs:
        raise ScreenSpecError("; ".join(errs))


def _norm_screen(s: dict) -> str:
    return json.dumps(s, sort_keys=True)


def spec_changes(base: list[dict], head: list[dict]) -> dict:
    """Screens added, removed or changed between the base spec and this PR's spec."""
    b = {s.get("name"): s for s in base if isinstance(s, dict)}
    h = {s.get("name"): s for s in head if isinstance(s, dict)}
    return {"added": sorted(n for n in h if n not in b),
            "removed": sorted(n for n in b if n not in h),
            "changed": sorted(n for n in h if n in b and _norm_screen(h[n]) != _norm_screen(b[n]))}


def _glob_match(path: str, glob: str) -> bool:
    glob = glob.lstrip("./") if glob.startswith("./") else glob.lstrip("/")
    if fnmatch.fnmatch(path, glob):
        return True
    if glob.endswith("/**") and path.startswith(glob[:-3] + "/"):
        return True
    return "**/" in glob and fnmatch.fnmatch(path, glob.replace("**/", ""))


def select(screens: list[dict], changed_paths, mode: str = "changed", spec_changed=()) -> list[tuple[dict, str]]:
    """Pick the screens to check and say why.

    * ``all``: every screen.
    * ``changed`` (default): a screen whose ``files`` match a changed file, a screen with no ``files``
      (it cannot be linked to code, so it is always checked), and a screen whose own entry changed in the PR.
    * ``none``: nothing.
    """
    if mode not in MODES:
        raise ValueError(f"unknown screens mode '{mode}' (use {', '.join(MODES)})")
    if mode == "none":
        return []
    out = []
    changed_paths = sorted(set(changed_paths))
    for s in screens:
        if mode == "all":
            out.append((s, "all screens checked"))
            continue
        if s["name"] in spec_changed:
            out.append((s, "screen spec changed in this PR"))
            continue
        files = s.get("files") or []
        if not files:
            out.append((s, "no files listed, checked on every PR"))
            continue
        hit = next((p for p in changed_paths if any(_glob_match(p, g) for g in files)), None)
        if hit:
            out.append((s, f"`{hit}` changed"))
    return out


def screen_url(base_url: str, path: str) -> str:
    return base_url.rstrip("/") + "/" + path.lstrip("/")


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "screen"


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip().casefold()


# --------------------------------------------------------------------------- evaluation
def evaluate(page, expect: dict) -> list[str]:
    """Compare a page snapshot with a screen's expectations. Returns what broke (empty = matches)."""
    problems = []
    want_status = expect.get("status")
    if want_status is not None and page["status"] != want_status:
        problems.append(f"Page returned HTTP {page['status']}, expected {want_status}")
    elif want_status is None and page["status"] is not None and page["status"] >= 400:
        problems.append(f"Page returned HTTP {page['status']}")
    text = _norm(page["text"])
    if expect.get("title") and _norm(expect["title"]) not in _norm(page["title"]):
        problems.append(f"Title should contain \"{expect['title']}\" but is \"{page['title']}\"")
    for t in expect.get("text", []):
        if _norm(t) not in text:
            problems.append(f"Text \"{t}\" is missing")
    for kind, key in (("Button", "buttons"), ("Link", "links")):
        names = [_norm(n) for n in page[key]]
        for b in expect.get(key, []):
            if not any(_norm(b) in n for n in names):
                problems.append(f"{kind} \"{b}\" is missing")
    for sel in expect.get("elements", []):
        res = page["elements"].get(sel)
        if res == "invalid":
            problems.append(f"Selector `{sel}` is not valid CSS")
        elif not res:
            problems.append(f"Element `{sel}` is missing or hidden")
    for t in expect.get("absent_text", []):
        if _norm(t) in text:
            problems.append(f"Text \"{t}\" should not be shown but is")
    return problems


# --------------------------------------------------------------------------- HTML driver (no browser)
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
INVISIBLE = {"script", "style", "template", "noscript", "head", "title", "meta", "link"}


class _Node:
    __slots__ = ("tag", "attrs", "children", "parent", "text")

    def __init__(self, tag, attrs, parent):
        self.tag, self.attrs, self.parent, self.children, self.text = tag, attrs, parent, [], []

    def hidden(self):
        n = self
        while n is not None:
            if n.tag in INVISIBLE or "hidden" in n.attrs or n.attrs.get("aria-hidden") == "true" or (
                    n.tag == "input" and n.attrs.get("type", "").lower() == "hidden"):
                return True
            style = (n.attrs.get("style") or "").replace(" ", "").lower()
            if "display:none" in style or "visibility:hidden" in style:
                return True
            n = n.parent
        return False

    def inner_text(self):
        if self.tag in INVISIBLE or "hidden" in self.attrs:
            return ""
        style = (self.attrs.get("style") or "").replace(" ", "").lower()
        if "display:none" in style or "visibility:hidden" in style:
            return ""
        parts = []
        for c in self.children:
            parts.append(c if isinstance(c, str) else c.inner_text())
        if self.tag == "input" and self.attrs.get("type", "").lower() in ("submit", "button"):
            parts.append(self.attrs.get("value", ""))
        return " ".join(p for p in parts if p)

    def iter(self):
        for c in self.children:
            if not isinstance(c, str):
                yield c
                yield from c.iter()


class _Parser(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = _Node("#root", {}, None)
        self.cur = self.root
        self.title = ""
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        node = _Node(tag, {k: (v if v is not None else "") for k, v in attrs}, self.cur)
        self.cur.children.append(node)
        if tag == "title":
            self._in_title = True
        if tag not in VOID:
            self.cur = node

    def handle_startendtag(self, tag, attrs):
        self.cur.children.append(_Node(tag, {k: (v if v is not None else "") for k, v in attrs}, self.cur))

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        n = self.cur
        while n is not None and n.tag != tag:
            n = n.parent
        if n is not None and n.parent is not None:
            self.cur = n.parent

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        self.cur.children.append(data)


_SEL_TOKEN = re.compile(r"""
    (?P<tag>^[a-zA-Z][a-zA-Z0-9-]*|^\*)
  | \#(?P<id>[\w-]+)
  | \.(?P<cls>[\w-]+)
  | \[\s*(?P<attr>[\w:-]+)\s*(?:(?P<op>[~|^$*]?=)\s*(?:"(?P<v1>[^"]*)"|'(?P<v2>[^']*)'|(?P<v3>[^\]\s]+)))?\s*\]
""", re.X)


def _parse_compound(s: str):
    preds, pos = [], 0
    while pos < len(s):
        m = _SEL_TOKEN.match(s, pos) if pos == 0 else _SEL_TOKEN.match(s[pos:])
        if not m or m.end() == 0:
            raise ValueError(s)
        if pos == 0 and m.group("tag"):
            preds.append(("tag", m.group("tag").lower()))
        elif m.group("tag"):
            raise ValueError(s)
        elif m.group("id"):
            preds.append(("attr", "id", "=", m.group("id")))
        elif m.group("cls"):
            preds.append(("attr", "class", "~=", m.group("cls")))
        else:
            val = next((v for v in (m.group("v1"), m.group("v2"), m.group("v3")) if v is not None), None)
            preds.append(("attr", m.group("attr").lower(), m.group("op"), val))
        pos += m.end()
    return preds


def _match_compound(node, preds) -> bool:
    for p in preds:
        if p[0] == "tag":
            if p[1] != "*" and node.tag != p[1]:
                return False
            continue
        _, name, op, val = p
        if name not in node.attrs:
            return False
        have = node.attrs[name]
        if op is None:
            continue
        if op == "=" and have != val:
            return False
        if op == "~=" and val not in have.split():
            return False
        if op == "*=" and val not in have:
            return False
        if op == "^=" and not have.startswith(val):
            return False
        if op == "$=" and not have.endswith(val):
            return False
        if op == "|=" and not (have == val or have.startswith(val + "-")):
            return False
    return True


def css_select(root, selector: str) -> list:
    """A small CSS subset: tag, #id, .class, [attr], [attr=v] (=, ~=, ^=, $=, *=, |=),
    descendant (space) and child (>) combinators, and comma-separated groups."""
    found = []
    for group in selector.split(","):
        group = group.strip()
        if not group:
            raise ValueError(selector)
        toks = re.findall(r"""(?:\[[^\]]*\]|[^\s>])+|>""", group)
        steps, comb = [], " "
        for t in toks:
            if t == ">":
                comb = ">"
                continue
            steps.append((comb, _parse_compound(t)))
            comb = " "
        if not steps:
            raise ValueError(selector)
        for node in root.iter():
            if not _match_compound(node, steps[-1][1]):
                continue
            if _match_ancestors(node, steps, len(steps) - 1) and node not in found:
                found.append(node)
    return found


def _match_ancestors(node, steps, i) -> bool:
    if i == 0:
        return True
    comb = steps[i][0]
    preds = steps[i - 1][1]
    p = node.parent
    while p is not None and p.tag != "#root":
        if _match_compound(p, preds):
            if _match_ancestors(p, steps, i - 1):
                return True
        if comb == ">":
            return False
        p = p.parent
    return False


def _accessible_name(n) -> str:
    return n.attrs.get("aria-label") or n.inner_text() or n.attrs.get("value") or n.attrs.get("title") or ""


def snapshot_html(body: str, status, selectors) -> dict:
    p = _Parser()
    p.feed(body)
    p.close()
    root = p.root
    buttons, links = [], []
    for n in root.iter():
        if n.hidden():
            continue
        role = n.attrs.get("role", "")
        if n.tag == "button" or role == "button" or (
                n.tag == "input" and n.attrs.get("type", "").lower() in ("submit", "button", "reset")):
            buttons.append(_accessible_name(n))
        elif (n.tag == "a" and "href" in n.attrs) or role == "link":
            links.append(_accessible_name(n))
    elements = {}
    for sel in selectors:
        try:
            elements[sel] = any(not n.hidden() for n in css_select(root, sel))
        except ValueError:
            elements[sel] = "invalid"
    return {"status": status, "title": re.sub(r"\s+", " ", p.title).strip(), "text": root.inner_text(),
            "buttons": buttons, "links": links, "elements": elements}


class HttpDriver:
    """Fetches the page and reads its HTML. No JavaScript runs, so pages drawn in the browser look empty."""

    name = "HTML only (no browser)"
    runs_js = False

    def __init__(self, headers=None, timeout=30, screenshots=None):
        self.headers = {"User-Agent": "SpecGuard screen check", **(headers or {})}
        self.timeout = timeout

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def check(self, url: str, screen: dict) -> dict:
        req = urllib.request.Request(url, headers=self.headers)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                status, body = r.status, r.read().decode(r.headers.get_content_charset() or "utf-8", "replace")
        except urllib.error.HTTPError as e:
            status, body = e.code, e.read().decode("utf-8", "replace")
        except (urllib.error.URLError, OSError, ValueError) as e:
            return {"status": "error", "problems": [f"Could not open the page: {_reason(e)}"]}
        exp = screen.get("expect", {})
        snap = snapshot_html(body, status, exp.get("elements", []))
        if screen.get("wait_for"):
            try:
                if not any(not n.hidden() for n in css_select(_parsed_root(body), screen["wait_for"])):
                    return {"status": "broken", "problems": [f"Element `{screen['wait_for']}` (wait_for) never appeared"]}
            except ValueError:
                return {"status": "broken", "problems": [f"Selector `{screen['wait_for']}` is not valid CSS"]}
        problems = evaluate(snap, exp)
        return {"status": "broken" if problems else "match", "problems": problems}


def _parsed_root(body):
    p = _Parser()
    p.feed(body)
    p.close()
    return p.root


def _reason(e) -> str:
    r = getattr(e, "reason", None) or e
    return str(r)[:200]


# --------------------------------------------------------------------------- browser driver
_JS_SNAPSHOT = """(sels) => {
  const vis = (el) => { if (!el) return false; const s = getComputedStyle(el);
    if (s.visibility === 'hidden' || s.display === 'none') return false;
    const r = el.getBoundingClientRect(); return r.width > 0 || r.height > 0; };
  const name = (el) => (el.getAttribute('aria-label') || el.innerText || el.value || el.getAttribute('title') || '').trim();
  const pick = (q) => Array.from(document.querySelectorAll(q)).filter(vis).map(name);
  const elements = {};
  for (const s of sels) { try { elements[s] = Array.from(document.querySelectorAll(s)).some(vis); }
                          catch (e) { elements[s] = 'invalid'; } }
  return { title: document.title || '', text: document.body ? document.body.innerText : '',
    buttons: pick('button, [role=button], input[type=submit], input[type=button], input[type=reset]'),
    links: pick('a[href], [role=link]'), elements };
}"""


class PlaywrightDriver:
    """Opens each page in headless Chromium, waits for it to settle, then reads what a user would see."""

    name = "Chromium (Playwright)"
    runs_js = True

    def __init__(self, headers=None, timeout=30, screenshots=None, settle=3.0):
        self.headers, self.timeout, self.screenshots, self.settle = headers or {}, timeout, screenshots, settle

    def __enter__(self):
        from playwright.sync_api import sync_playwright
        self._pw = sync_playwright().start()
        try:
            self._browser = self._pw.chromium.launch()
        except Exception:
            self._pw.stop()
            raise
        self._ctx = self._browser.new_context(viewport={"width": 1280, "height": 900},
                                              extra_http_headers=self.headers or None)
        return self

    def __exit__(self, *exc):
        try:
            self._ctx.close()
            self._browser.close()
        finally:
            self._pw.stop()
        return False

    def check(self, url: str, screen: dict) -> dict:
        exp = screen.get("expect", {})
        page = self._ctx.new_page()
        try:
            try:
                resp = page.goto(url, wait_until="load", timeout=self.timeout * 1000)
            except Exception as e:  # noqa: BLE001 - network / DNS / timeout
                return {"status": "error", "problems": [f"Could not open the page: {str(e).splitlines()[0][:200]}"]}
            try:
                page.wait_for_load_state("networkidle", timeout=5000)
            except Exception:  # noqa: BLE001 - long-polling pages never go idle; that is fine
                pass
            if screen.get("wait_for"):
                try:
                    page.wait_for_selector(screen["wait_for"], state="visible", timeout=self.timeout * 1000)
                except Exception:  # noqa: BLE001
                    return self._done(page, screen, ["Element `%s` (wait_for) never appeared" % screen["wait_for"]])
            status = resp.status if resp is not None else None
            deadline = time.monotonic() + self.settle
            while True:   # give late-rendering pages a moment before calling something missing
                snap = page.evaluate(_JS_SNAPSHOT, exp.get("elements", []))
                snap["status"] = status
                problems = evaluate(snap, exp)
                if not problems or time.monotonic() >= deadline:
                    break
                page.wait_for_timeout(300)
            return self._done(page, screen, problems)
        finally:
            page.close()

    def _done(self, page, screen, problems):
        res = {"status": "broken" if problems else "match", "problems": problems}
        if self.screenshots and problems:
            os.makedirs(self.screenshots, exist_ok=True)
            path = os.path.join(self.screenshots, slug(screen["name"]) + ".png")
            try:
                page.screenshot(path=path, full_page=True)
                res["screenshot"] = path
            except Exception:  # noqa: BLE001
                pass
        return res


def make_driver(kind: str, headers=None, timeout=30, screenshots=None):
    """Return (driver, warning). ``auto`` uses the browser when it can start, else the HTML driver."""
    if kind == "http":
        return HttpDriver(headers, timeout), None
    if kind not in ("auto", "playwright"):
        raise ValueError(f"unknown screen driver '{kind}' (use auto, playwright or http)")
    try:
        d = PlaywrightDriver(headers, timeout, screenshots)
        d.__enter__()
        return d, None
    except Exception as e:  # noqa: BLE001 - not installed, or no browser binary
        if kind == "playwright":
            raise RuntimeError(f"cannot start the browser: {str(e).splitlines()[0][:300]}. Run "
                               "`pip install 'specguard[screens]'` and `playwright install chromium`.") from e
        return HttpDriver(headers, timeout), (
            "No browser available, so screens were checked from their HTML only (JavaScript did not run). "
            "For full checks: `pip install 'specguard[screens]' && playwright install chromium`.")


def wait_until_up(base_url: str, wait_s: float, headers=None) -> str | None:
    """Poll the preview until it answers (deploys take a while). Returns an error text, or None when up."""
    deadline = time.monotonic() + max(0.0, wait_s)
    last = "no answer"
    while True:
        try:
            req = urllib.request.Request(base_url, headers={"User-Agent": "SpecGuard screen check", **(headers or {})})
            with urllib.request.urlopen(req, timeout=15) as r:
                if r.status < 500:
                    return None
                last = f"HTTP {r.status}"
        except urllib.error.HTTPError as e:
            if e.code < 500:
                return None
            last = f"HTTP {e.code}"
        except (urllib.error.URLError, OSError, ValueError) as e:
            last = _reason(e)
        if time.monotonic() >= deadline:
            return last
        time.sleep(min(5.0, max(0.5, deadline - time.monotonic())))


def run(screens_sel: list[tuple[dict, str]], base_url: str, driver: str = "auto", headers=None, timeout=30,
        wait_s: float = 0, screenshots=None) -> dict:
    """Check the selected screens against the preview. Returns {"driver", "results", "warnings"}."""
    out = {"driver": None, "results": [], "warnings": [], "preview_url": base_url}
    if not screens_sel:
        return out
    err = wait_until_up(base_url, wait_s, headers)
    if err:
        out["warnings"].append(f"The preview build at {base_url} did not answer ({err}); screens were not checked.")
        for s, why in screens_sel:
            out["results"].append({"name": s["name"], "path": s["path"], "url": screen_url(base_url, s["path"]),
                                   "reason": why, "status": "error", "problems": [f"Preview not reachable: {err}"]})
        return out
    drv, warn = make_driver(driver, headers, timeout, screenshots)
    out["driver"] = drv.name
    if warn:
        out["warnings"].append(warn)
    try:
        for s, why in screens_sel:
            url = screen_url(base_url, s["path"])
            res = drv.check(url, s)
            out["results"].append({"name": s["name"], "path": s["path"], "url": url, "reason": why, **res})
    finally:
        drv.__exit__(None, None, None)
    return out


# --------------------------------------------------------------------------- rendering
def _esc(s) -> str:
    return re.sub(r"([|`])", r"\\\1", str(s or "")).replace("\n", " ")


def to_markdown(sc: dict) -> list[str]:
    """Lines for the PR comment's screens section."""
    res = sc.get("results", [])
    skipped = sc.get("skipped", [])
    if not res and not skipped and not sc.get("warnings"):
        return []
    broken = [r for r in res if r["status"] == "broken"]
    errors = [r for r in res if r["status"] == "error"]
    ok = [r for r in res if r["status"] == "match"]
    def n_match(n):
        return f"{n} matches spec" if n == 1 else f"{n} match spec"
    if broken:
        title = f"🔴 Screens on the preview build: {len(broken)} broken" + (f", {n_match(len(ok))}" if ok else "")
    elif errors:
        title = f"🟠 Screens on the preview build: {len(errors)} could not be checked" + (
            f", {n_match(len(ok))}" if ok else "")
    elif ok:
        title = "🟢 Screens on the preview build: " + ("the 1 checked screen matches spec" if len(ok) == 1
                                                       else f"all {len(ok)} match spec")
    else:
        title = "🖥️ Screens"
    lines = ["", f"### {title}", ""]
    meta = []
    if sc.get("preview_url"):
        meta.append(f"Preview: {sc['preview_url']}")
    if sc.get("driver"):
        meta.append(f"checked with: {sc['driver']}")
    if meta:
        lines += [" · ".join(meta), ""]
    for w in sc.get("warnings", []):
        lines += [f"> ⚠️ {w}", ""]
    if res:
        lines += ["| Screen | Page | Result | What broke | Why checked |", "|---|---|---|---|---|"]
        icon = {"match": "✅ matches spec", "broken": "🔴 broke", "error": "🟠 not checked"}
        for r in broken + errors + ok:
            what = "<br>".join(_esc(p) for p in r.get("problems", [])) or ""
            lines.append(f"| {_esc(r['name'])} | [`{_esc(r['path'])}`]({r['url']}) | {icon[r['status']]} | "
                         f"{what} | {str(r.get('reason') or '').replace('|', '&#124;')} |")
    if skipped:
        lines += ["", f"<sub>Not checked (no changed file linked to them): {', '.join(_esc(n) for n in skipped)}</sub>"]
    if broken:
        lines += ["", "**How to resolve a broken screen:** fix the page so it shows what the spec expects, or, if the "
                      "change is intended, update the screen in `.specguard/spec.json` in this PR "
                      "(`specguard screens add ...`) and have a spec owner review it."]
    return lines


def changes_markdown(ch: dict) -> list[str]:
    if not any(ch.values()):
        return []
    lines = ["", "### 🔵 Screen expectations changed in this PR", ""]
    for k, label in (("added", "Added"), ("changed", "Changed"), ("removed", "Removed (no longer checked)")):
        if ch[k]:
            lines.append(f"- {label}: {', '.join(_esc(n) for n in ch[k])}")
    lines.append("")
    lines.append("<sub>Screens are checked against this PR's version of the spec. A spec owner should review "
                 "these changes (protect `.specguard/` with CODEOWNERS).</sub>")
    return lines
