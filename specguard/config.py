"""Project configuration stored in .specguard/config.json (committed with the repo)."""
from __future__ import annotations

import json
import os

SPEC_DIR = ".specguard"
CONFIG_FILE = f"{SPEC_DIR}/config.json"
SPEC_FILE = f"{SPEC_DIR}/spec.json"

DEFAULTS = {
    # glob -> feature name overrides, e.g. {"billing": ["app/billing/**", "app/invoice*.py"]}
    "features": {},
    "exclude": ["**/node_modules/**", "**/.venv/**", "**/venv/**", "**/dist/**", "**/build/**",
                "**/migrations/**", "**/vendor/**", "**/*.min.js", "**/__pycache__/**"],
    "max_file_kb": 512,
    # {tests} is replaced by space-separated pytest node ids
    "python_test_command": "python -m pytest -q -p no:cacheprovider {tests}",
    # {files} is replaced by test files; set to e.g. "npx jest {files}" for JS projects
    "js_test_command": "",
    # which findings fail the check (exit code 1)
    "fail_on": ["violation", "removed", "test_failure", "self_approval"],
    "require_independent_approval": True,
    "impact_depth": 2,
    "llm_model": "claude-opus-5-5",
}


def load_config(repo: str) -> dict:
    cfg = json.loads(json.dumps(DEFAULTS))
    path = os.path.join(repo, CONFIG_FILE)
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as f:
                user = json.load(f)
        except json.JSONDecodeError as e:
            raise SystemExit(f"specguard: {CONFIG_FILE} is not valid JSON: {e}")
        cfg.update({k: v for k, v in user.items() if k in DEFAULTS})
    return cfg


def write_default_config(repo: str) -> str:
    path = os.path.join(repo, CONFIG_FILE)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if not os.path.exists(path):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(DEFAULTS, f, indent=2, sort_keys=True)
            f.write("\n")
    return path
