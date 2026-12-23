#!/usr/bin/env python3
"""
Offline test of .github/actions/commit-data, the commit/push step shared by the data
workflows. Runs the action's real shell against a throwaway repo with a bare origin.

Usage: python scripts/test_commit_data_action.py
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_action(text):
    """(input defaults, step env, step shell). Read by hand: the CI test job has no pyyaml."""
    inputs = text.split("\ninputs:\n")[1].split("\noutputs:\n")[0]
    defaults = {name: default for name, default in
                re.findall(r"^  ([\w-]+):\n(?:    .*\n)*?    default: '?(.*?)'?$", inputs, re.M)}
    env, run = text.split("\n      env:\n")[1].split("\n      run: |\n")
    return defaults, dict(re.findall(r"^ +(\w+): (.*)$", env, re.M)), textwrap.dedent(run)


DEFAULTS, ENV, SHELL = load_action(
    (ROOT / ".github/actions/commit-data/action.yml").read_text(encoding="utf-8"))

failures = []


def check(name, ok, detail=""):
    print(f"  {'ok  ' if ok else 'FAIL'} {name}")
    if not ok:
        failures.append(name)
        if detail:
            print(detail)


class Sandbox:
    """A clone of a bare origin holding data.json, derived.json and ledger.json."""

    def __init__(self, tmp):
        self.tmp = Path(tmp)
        self.origin, self.work = self.tmp / "origin.git", self.tmp / "work"
        shims = self.tmp / "bin"
        shims.mkdir()
        # No waiting between retries, and `python` even where only python3 exists.
        for name, body in (("sleep", "exit 0"), ("python", f'exec "{sys.executable}" "$@"')):
            (shims / name).write_text(f"#!/bin/sh\n{body}\n")
            (shims / name).chmod(0o755)
        self.env = {**os.environ, "PATH": f"{shims}{os.pathsep}{os.environ['PATH']}",
                    "GIT_CONFIG_GLOBAL": os.devnull,
                    **{f"GIT_{who}_{k}": v for who in ("AUTHOR", "COMMITTER")
                       for k, v in (("NAME", "t"), ("EMAIL", "t@example.com"))}}
        self.git("init", "-q", "--bare", "-b", "main", str(self.origin), cwd=self.tmp)
        self.clone(self.work)
        for name in ("data", "derived", "ledger"):
            self.write(f"{name}.json", stamp=1, value=1)
        self.git("add", ".")
        self.git("commit", "-qm", "seed")
        self.git("push", "-q", "-u", "origin", "main")

    def clone(self, dest):
        self.git("clone", "-q", str(self.origin), str(dest), cwd=self.tmp)
        self.git("checkout", "-q", "-B", "main", cwd=dest)

    def git(self, *args, cwd=None):
        return subprocess.run(["git", *args], cwd=cwd or self.work, env=self.env, check=True,
                              capture_output=True, text=True).stdout.strip()

    def write(self, name, stamp, value, cwd=None):
        ((cwd or self.work) / name).write_text(json.dumps({"stamp": stamp, "value": value}) + "\n")

    def other_job_pushes(self, name, value):
        other = self.tmp / "other"
        self.clone(other)
        self.write(name, stamp=1, value=value, cwd=other)
        self.git("add", ".", cwd=other)
        self.git("commit", "-qm", "other job", cwd=other)
        self.git("push", "-q", "origin", "main", cwd=other)

    def run(self, **inputs):
        """Run the action; returns (exit code, `committed` output, log)."""
        values = {**DEFAULTS, **{k.replace("_", "-"): v for k, v in inputs.items()}}
        env = dict(self.env)
        for var, expr in ENV.items():
            for key, value in values.items():
                expr = expr.replace("${{ inputs.%s }}" % key, value)
            env[var] = expr.replace("${{ github.workspace }}", str(ROOT))
            assert "${{" not in env[var], f"unresolved expression in {var}: {env[var]}"
        out = self.tmp / "output"
        out.write_text("")
        env["GITHUB_OUTPUT"] = str(out)
        r = subprocess.run(["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", SHELL],
                           cwd=self.work, env=env, capture_output=True, text=True)
        outputs = dict(l.split("=", 1) for l in out.read_text().splitlines())
        return r.returncode, outputs.get("committed"), r.stdout + r.stderr

    def on_origin(self):
        return self.git("log", "--format=%s", "main", cwd=self.origin).splitlines()

    def clean(self):
        return self.git("status", "--porcelain") == ""


ALL = "data.json derived.json ledger.json"
GUARD = dict(paths=ALL, message="m", ignore_file="data.json", ignore_keys="stamp",
             strict_paths="ledger.json", push="true")


def case(name):
    def register(fn):
        print(name)
        with tempfile.TemporaryDirectory() as tmp:
            fn(Sandbox(tmp))
    return register


@case("no change")
def _(s):
    code, committed, log = s.run(paths=ALL, message="m", push="true")
    check("succeeds, commits nothing", (code, committed) == (0, "false"), log)
    check("origin untouched", s.on_origin() == ["seed"])


@case("real change")
def _(s):
    s.write("data.json", 2, 2)
    code, committed, log = s.run(**GUARD)
    check("commits", (code, committed) == (0, "true"), log)
    check("lands on origin", s.on_origin() == ["m", "seed"])


@case("only ignored keys changed")
def _(s):
    s.write("data.json", 2, 1)
    s.write("derived.json", 2, 1)
    code, committed, log = s.run(**GUARD)
    check("skips the commit", (code, committed) == (0, "false"), log)
    check("restores every path, so a later rebase can run", s.clean(), s.git("status", "--porcelain"))


@case("only ignored keys changed, but a strict path moved")
def _(s):
    s.write("data.json", 2, 1)
    s.write("ledger.json", 1, 2)
    code, committed, log = s.run(**GUARD)
    check("commits", (code, committed) == (0, "true"), log)


@case("optional paths")
def _(s):
    code, committed, log = s.run(optional_paths="absent.json year-*.json", message="m", push="true")
    check("absent files are not an error", (code, committed) == (0, "false"), log)
    s.write("year-2027.json", 1, 1)
    code, committed, log = s.run(optional_paths="absent.json year-*.json", message="m", push="true")
    check("a globbed file is committed", (code, committed) == (0, "true"), log)
    check("lands on origin", "year-2027.json" in s.git("ls-tree", "--name-only", "main", cwd=s.origin))


@case("two local commits, one push")
def _(s):
    s.write("data.json", 2, 2)
    s.run(paths="data.json", message="first")
    s.write("derived.json", 2, 2)
    s.run(paths="derived.json", message="second")
    check("nothing pushed yet", s.on_origin() == ["seed"])
    code, committed, log = s.run(push="true")
    check("push-only call reports no commit of its own", (code, committed) == (0, "false"), log)
    check("both land", s.on_origin() == ["second", "first", "seed"])


@case("another job pushed first")
def _(s):
    s.other_job_pushes("derived.json", 9)
    s.write("data.json", 2, 2)
    code, committed, log = s.run(paths="data.json", message="m", push="true")
    check("rebases and lands", code == 0 and s.on_origin() == ["m", "other job", "seed"], log)


@case("another job pushed a conflicting change")
def _(s):
    s.other_job_pushes("data.json", 9)
    s.write("data.json", 2, 2)
    code, committed, log = s.run(paths="data.json", message="m", push="true", failure_label="the thing")
    check("fails and names what was lost", code == 1 and "the thing was NOT committed" in log, log)
    check("no rebase left in progress", not (s.work / ".git/rebase-merge").exists())
    check("origin keeps the other job's commit", s.on_origin() == ["other job", "seed"])


if failures:
    print(f"\n{len(failures)} check(s) failed")
    sys.exit(1)
print("\nAll commit-data action checks passed")
