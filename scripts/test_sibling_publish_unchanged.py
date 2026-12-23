#!/usr/bin/env python3
"""lib/sibling_publish lands each publish as one commit, and none when nothing changed.

One commit per file (the old Contents API upsert) left a sibling repo's JSON, CSV,
schema and manifest out of step when a run failed partway, and committed unchanged
files (about 10 empty commits per sibling repo a day). Offline: an in-memory fake
stands in for the GitHub Git Data API.

    python scripts/test_sibling_publish_unchanged.py
"""
import base64
import contextlib
import hashlib
import io
import json
import os
import sys
import urllib.error

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import sibling_publish as SP  # noqa: E402

failures = []


def check(label, got, want):
    ok = got == want
    print(("  ok   " if ok else "  FAIL ") + label + ("" if ok else f": got {got!r}, want {want!r}"))
    if not ok:
        failures.append(label)


def git_blob_sha(data):
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


class FakeGitHub:
    """Just enough of one repo: a branch head, commits, trees of {path: blob sha}."""

    def __init__(self, files):
        self.blobs, self.trees, self.commits = {}, {}, {}
        self.calls = []
        self.fail_on = None     # (method, url fragment): that call raises HTTP 500
        self.before_patch = []  # run once each, just before a ref update
        tree = self._tree({p: self._blob(d) for p, d in files.items()})
        self.head = self._commit(tree, None, "initial")
        self.first = self.head

    def _blob(self, data):
        sha = git_blob_sha(data)
        self.blobs[sha] = data
        return sha

    def _tree(self, entries):
        sha = hashlib.sha1(json.dumps(sorted(entries.items())).encode()).hexdigest()
        self.trees[sha] = dict(entries)
        return sha

    def _commit(self, tree, parent, message):
        sha = hashlib.sha1(f"{tree}{parent}{message}".encode()).hexdigest()
        self.commits[sha] = {"tree": tree, "parent": parent, "message": message}
        return sha

    def push(self, path, data):
        """Another publisher commits one file."""
        entries = dict(self.trees[self.commits[self.head]["tree"]])
        entries[path] = self._blob(data)
        self.head = self._commit(self._tree(entries), self.head, f"other {path}")

    def files(self):
        return {p: self.blobs[s] for p, s in self.trees[self.commits[self.head]["tree"]].items()}

    def history(self):
        out, sha = [], self.head
        while sha != self.first:
            out.append(self.commits[sha]["message"])
            sha = self.commits[sha]["parent"]
        return out

    def urlopen(self, req):
        method, url = req.get_method(), req.full_url
        path = url.split("/repos/Votega/x", 1)[1]
        body = json.loads(req.data) if req.data else None
        self.calls.append((method, path))
        if self.fail_on and method == self.fail_on[0] and self.fail_on[1] in path:
            raise urllib.error.HTTPError(url, 500, "boom", {}, io.BytesIO(b"boom"))
        if method == "GET" and path == "":
            res = {"default_branch": "main"}
        elif method == "GET" and path == "/git/ref/heads/main":
            res = {"object": {"sha": self.head}}
        elif method == "GET" and path.startswith("/git/commits/"):
            res = {"tree": {"sha": self.commits[path.rsplit("/", 1)[1]]["tree"]}}
        elif method == "GET" and path.startswith("/git/trees/"):
            entries = self.trees[path.split("/")[-1].split("?")[0]]
            res = {"tree": [{"path": p, "type": "blob", "sha": s, "mode": "100644"}
                            for p, s in entries.items()], "truncated": False}
        elif method == "POST" and path == "/git/blobs":
            res = {"sha": self._blob(base64.b64decode(body["content"]))}
        elif method == "POST" and path == "/git/trees":
            entries = dict(self.trees[body["base_tree"]])
            for e in body["tree"]:
                assert e["sha"] in self.blobs, "tree names a blob never uploaded"
                entries[e["path"]] = e["sha"]
            res = {"sha": self._tree(entries)}
        elif method == "POST" and path == "/git/commits":
            res = {"sha": self._commit(body["tree"], body["parents"][0], body["message"])}
        elif method == "PATCH" and path == "/git/refs/heads/main":
            assert body["force"] is False, "the ref must never be forced"
            if self.before_patch:
                self.before_patch.pop(0)()
            if self.commits[body["sha"]]["parent"] != self.head:
                raise urllib.error.HTTPError(url, 422, "not a fast forward", {}, io.BytesIO(b""))
            self.head = body["sha"]
            res = {}
        else:
            raise AssertionError(f"unexpected call {method} {path}")
        return json.dumps(res).encode()


def publish(gh, artifacts):
    SP._urlopen_retry = gh.urlopen
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        SP._publish("Votega/x", artifacts, "tok")
    return out.getvalue()


def posts(gh):
    return [p for m, p in gh.calls if m != "GET"]


SP.time.sleep = lambda s: None
old = {"data/a.json": b"[1]", "data/a.csv": b"1\n", "LICENSE": b"cc\n", "data/other.json": b"{}"}
new = {"data/a.json": b"[1, 2]", "data/a.csv": b"1\n2\n", "data/a.schema.json": b"{}", "LICENSE": b"cc\n"}

check("blob sha matches git", SP._blob_sha(b"hello\n"), "ce013625030ba8dba906f756967f9e9ca394464a")

gh = FakeGitHub(old)
log = publish(gh, new)
check("changed files: exactly one commit", len(gh.history()), 1)
check("changed files: all landed, other publisher's file kept", gh.files(), {**old, **new})
check("changed files: only changed blobs uploaded", posts(gh).count("/git/blobs"), 3)
check("changed files: unchanged one reported", "  unchanged LICENSE\n" in log, True)

gh.calls.clear()
publish(gh, new)
check("identical publish: nothing written", posts(gh), [])
check("identical publish: still one commit", len(gh.history()), 1)

for step in [("POST", "/git/blobs"), ("POST", "/git/trees"), ("POST", "/git/commits"), ("PATCH", "/git/refs")]:
    gh = FakeGitHub(old)
    gh.fail_on = step
    try:
        publish(gh, new)
        raised = False
    except urllib.error.HTTPError:
        raised = True
    check(f"failure at {step[0]} {step[1]}: raises", raised, True)
    check(f"failure at {step[0]} {step[1]}: repo untouched", gh.files(), old)

gh = FakeGitHub(old)
gh.before_patch = [lambda: gh.push("data/b.json", b"[9]")]
publish(gh, new)
check("branch moved: both commits kept", gh.files(), {**old, **new, "data/b.json": b"[9]"})
check("branch moved: one commit of ours", len(gh.history()), 2)
check("branch moved: blobs not re-uploaded", posts(gh).count("/git/blobs"), 3)

gh = FakeGitHub(old)
gh.before_patch = [lambda n=n: gh.push("data/b.json", b"%d" % n) for n in range(SP._MAX_ATTEMPTS)]
try:
    publish(gh, new)
    raised = False
except urllib.error.HTTPError:
    raised = True
check("branch never settles: gives up loudly", raised, True)

print()
if failures:
    print(f"{len(failures)} FAILED: {failures}")
    sys.exit(1)
print("all passed")
