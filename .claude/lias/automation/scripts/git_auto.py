"""Risk-1: stage the given paths, commit them and, only when asked, push to origin. Self-contained.

JSON stdin -> JSON stdout; a refusal or git failure goes to stderr with exit code 1. No shell is used.
Input: {"paths": [...], "message": "...", "push": bool, "push_branch": "...", "expected_unpushed": int,
        "log": "short|long|none"}
push=false commits only. push=true also needs push_branch (the checked-out branch) and expected_unpushed
(how many commits origin will receive, the new one included). Everything is checked before committing.
"""
import json
import os
import subprocess
import sys

LOG_FORMATS = {"short": "%h %s", "long": "%H%n%an %ad%n%B", "none": None}
ROOT = os.environ.get("LIAS_PROJECT_ROOT", os.getcwd())


def fail(msg):
    sys.stderr.write(msg)
    sys.exit(1)


def git(*args, check=True):
    proc = subprocess.run(["git", "--literal-pathspecs", "-c", "core.quotepath=off", *args], cwd=ROOT,
                          capture_output=True, text=True, encoding="utf-8", errors="replace",
                          stdin=subprocess.DEVNULL, timeout=90, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    if check and proc.returncode != 0:
        fail("git %s failed: %s" % (args[0], (proc.stderr or proc.stdout).strip()[-400:]))
    return proc


def names(*args):
    return {n.strip("\n") for n in git(*args).stdout.split("\0") if n.strip("\n")}


def clean_paths(paths):
    if not isinstance(paths, list) or not paths:
        fail("paths must be a non-empty array")
    out = []
    for raw in paths:
        p = raw.replace("\\", "/").strip().rstrip("/") if isinstance(raw, str) else ""
        parts = p.split("/")
        if not p or p.startswith(("-", "/", ":")) or ":" in parts[0] or "*" in p or "?" in p \
                or any(x in ("", ".", "..") for x in parts) or parts[0].lower() == ".git":
            fail("invalid path %r: name root-relative files or folders (no '.', '-A', '*' or '..')" % (raw,))
        out.append(p)
    return out


def outside(files, paths):
    return sorted(f for f in files if not any(f == p or f.startswith(p + "/") for p in paths))


def unpushed(branch):
    rng = "refs/remotes/origin/%s..HEAD" % branch
    count = int(git("rev-list", "--count", rng).stdout)
    files = names("log", "--format=", "--name-only", "--no-renames", "--diff-merges=first-parent", "-z", rng)
    return count, files


def main():
    req = json.loads(sys.stdin.read() or "{}")
    paths = clean_paths(req.get("paths"))
    message = (req.get("message") or "").strip()
    push = req.get("push")
    log = req.get("log", "short")
    if not message:
        fail("message is required")
    if not isinstance(push, bool):
        fail("push is required and must be true or false")
    if log not in LOG_FORMATS:
        fail("log must be one of: short, long, none")

    branch = git("symbolic-ref", "--short", "HEAD").stdout.strip()
    stray = outside(names("diff", "--cached", "--name-only", "--no-renames", "-z"), paths)
    if stray:
        fail("files outside the named paths are already staged: %s" % ", ".join(stray[:10]))
    changed = git("status", "--porcelain", "--", *paths).stdout.strip() != ""

    expected = req.get("expected_unpushed")
    if push:
        if req.get("push_branch") != branch:
            fail("push_branch %r is not the checked-out branch %r" % (req.get("push_branch"), branch))
        if not isinstance(expected, int) or expected < 1:
            fail("expected_unpushed must be an integer >= 1")
        git("fetch", "origin", "+refs/heads/%s:refs/remotes/origin/%s" % (branch, branch))
        if git("merge-base", "--is-ancestor", "refs/remotes/origin/" + branch, "HEAD", check=False).returncode != 0:
            fail("origin/%s has commits this branch does not; pull first. Nothing was committed" % branch)
        count, files = unpushed(branch)
        if count + changed != expected:
            fail("expected %d commit(s) to push but there would be %d. Nothing was committed or pushed"
                 % (expected, count + changed))
        stray = outside(files, paths)
        if stray:
            fail("unpushed commits touch files outside the named paths: %s. Nothing was committed or pushed"
                 % ", ".join(stray[:10]))
    elif not changed:
        fail("nothing to commit in the named paths")

    committed = []
    if changed:
        git("add", "--", *paths)
        staged = names("diff", "--cached", "--name-only", "--no-renames", "-z")
        if not staged or outside(staged, paths):
            fail("staging did not produce exactly the named paths; nothing was committed")
        git("commit", "-m", message)
        committed = sorted(staged)
    head = git("rev-parse", "HEAD").stdout.strip()

    if push:
        count, files = unpushed(branch)
        if count != expected or outside(files, paths):
            fail("the commits to push changed while running; the local commit %s is kept, nothing was pushed" % head[:7])
        result = git("push", "origin", "%s:refs/heads/%s" % (head, branch), check=False)
        if result.returncode != 0:
            fail("push failed; the local commit %s is kept: %s" % (head[:7], result.stderr.strip()[-300:]))

    out = {"ok": True, "branch": branch, "commit": head, "files": committed, "pushed": push}
    if LOG_FORMATS[log]:
        out["log"] = git("log", "-1", "--format=" + LOG_FORMATS[log]).stdout.strip()
    print(json.dumps(out))


main()
