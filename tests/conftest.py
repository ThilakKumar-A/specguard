import os
import shutil
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
DEMO = os.path.join(ROOT, "examples", "acme_billing")

from specguard import spec as specmod  # noqa: E402
from specguard.config import load_config, write_default_config  # noqa: E402
from specguard.graph import build_index  # noqa: E402

ENV = {**os.environ, "GIT_AUTHOR_NAME": "Dev", "GIT_AUTHOR_EMAIL": "dev@x", "GIT_COMMITTER_NAME": "Dev",
       "GIT_COMMITTER_EMAIL": "dev@x"}


class Repo:
    def __init__(self, path):
        self.path = str(path)

    def git(self, *args):
        p = subprocess.run(["git", "-C", self.path, *args], capture_output=True, text=True, env=ENV)
        assert p.returncode == 0, p.stderr
        return p.stdout

    def write(self, rel, text):
        full = os.path.join(self.path, rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as f:
            f.write(text)

    def read(self, rel):
        with open(os.path.join(self.path, rel), encoding="utf-8") as f:
            return f.read()

    def replace(self, rel, old, new):
        text = self.read(rel)
        assert old in text, f"{old!r} not in {rel}"
        self.write(rel, text.replace(old, new, 1))

    def commit(self, msg="c"):
        self.git("add", "-A")
        self.git("commit", "-qm", msg, "--allow-empty")

    @property
    def cfg(self):
        return load_config(self.path)

    def index(self):
        return build_index(self.path, self.cfg)

    def init_spec(self, approve=True, reviewer="Spec Owner"):
        write_default_config(self.path)
        sp = specmod.load(self.path)
        specmod.merge_scan(sp, self.index())
        if approve:
            specmod.approve(sp, list(sp["rules"]), reviewer)
        specmod.save(self.path, sp)
        return sp


def make_repo(path, files=None, demo=False):
    if demo:
        shutil.copytree(DEMO, path, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", ".specguard"))
    r = Repo(path)
    for k, v in (files or {}).items():
        r.write(k, v)
    subprocess.run(["git", "init", "-q", "-b", "main", r.path], check=True, env=ENV)
    r.commit("init")
    return r


@pytest.fixture
def demo(tmp_path):
    """The demo billing app with an approved spec committed on main, and a PR branch checked out."""
    r = make_repo(tmp_path / "demo", demo=True)
    r.init_spec()
    r.commit("approved spec")
    r.git("checkout", "-qb", "pr")
    return r
