"""Language dispatch for scanners."""
from __future__ import annotations

from ..model import ScanResult
from .js_scanner import is_test_path as _js_test, scan_js
from .python_scanner import is_test_path as _py_test, scan_python

PY_EXT = (".py",)
JS_EXT = (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs")


def language_of(path: str) -> str | None:
    if path.endswith(PY_EXT):
        return "python"
    if path.endswith(JS_EXT) and not path.endswith((".min.js", ".d.ts")):
        return "js"
    return None


def is_test_file(path: str) -> bool:
    lang = language_of(path)
    return (lang == "python" and _py_test(path)) or (lang == "js" and _js_test(path))


def scan_file(path: str, text: str) -> ScanResult:
    lang = language_of(path)
    if lang == "python":
        return scan_python(path, text)
    if lang == "js":
        return scan_js(path, text)
    return ScanResult()
