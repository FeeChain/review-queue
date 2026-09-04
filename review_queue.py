#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""review-queue: a versioned, git-integrated file review queue for
human-in-the-loop collaboration with AI agents (or other humans).

Design:
- The human is the single checkpoint. Agents (or collaborators) register
  every file change into the queue; the human reviews and approves one
  entry at a time; approved entries get committed and marked done.
- Objectivity comes from git: `sync` scans the working tree and enqueues
  any modified file that nobody registered — unregistered changes cannot
  hide.
- Approval pins the exact diff (sha1). If a file changes after approval,
  `sync` bounces it back to pending: what you approved is what gets
  committed, or the review reopens.
- Versioned entries: each file may accumulate v1, v2, ... over time.
  At most one OPEN entry (not yet committed) per file at any moment;
  once an entry is committed, the next change to that file opens v+1.

State lives in `.review-queue.json` at the repo root (override with the
REVIEW_QUEUE_FILE environment variable). Commit it: the queue itself
then has version history.

Status flow: pending -> reviewing -> approved -> committed
             (any open entry may also be deferred to the tail)
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys
import unicodedata
from datetime import datetime
from pathlib import Path

QUEUE_NAME = os.environ.get("REVIEW_QUEUE_FILE", ".review-queue.json")
STATUSES = ("pending", "reviewing", "approved", "committed", "deferred")


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def git(root, *args, check=False):
    return subprocess.run(
        ["git", "-C", str(root)] + list(args),
        capture_output=True, text=True, check=check,
    )


def find_root(start=None):
    r = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        capture_output=True, text=True, cwd=str(start or Path.cwd()),
    )
    if r.returncode == 0 and r.stdout.strip():
        return Path(r.stdout.strip())
    print("error: not inside a git repository", file=sys.stderr)
    sys.exit(2)


def queue_path(root):
    return Path(root) / QUEUE_NAME


def load_queue(root):
    p = queue_path(root)
    if p.exists():
        data = json.loads(p.read_text(encoding="utf-8"))
        seen = {}
        for it in data["items"]:          # migrate legacy entries: fill versions in id order
            if "version" not in it:
                seen[it["file"]] = seen.get(it["file"], 0) + 1
                it["version"] = seen[it["file"]]
        return data
    return {"next_id": 1, "items": []}


def save_queue(root, data):
    queue_path(root).write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def latest_version(data, file):
    return max((it.get("version", 1) for it in data["items"] if it["file"] == file), default=0)


def open_entry(data, file):
    """The file's unfinished entry (status != committed), or None.
    Invariant: at most one open entry per file."""
    for it in data["items"]:
        if it["file"] == file and it["status"] != "committed":
            return it
    return None


def new_item(data, file, note, status="pending", remark=""):
    item = {
        "id": data["next_id"],
        "file": file,
        "version": latest_version(data, file) + 1,
        "note": note,
        "status": status,
        "approved_diff_sha": None,
        "commit": None,
        "remark": remark,
        "timestamps": {"created": now(), "updated": now()},
    }
    data["next_id"] += 1
    data["items"].append(item)
    return item


def touch(item):
    item["timestamps"]["updated"] = now()


def find_item(data, seq):
    for it in data["items"]:
        if it["id"] == seq:
            return it
    print("no entry with id %d" % seq)
    sys.exit(1)


def changed_files(root):
    """Parse `git status --porcelain -z`: modified/added/deleted files."""
    r = git(root, "status", "--porcelain", "-z")
    files, tokens, i = [], r.stdout.split("\0"), 0
    while i < len(tokens):
        entry = tokens[i]
        i += 1
        if len(entry) < 4:
            continue
        xy, path = entry[:2], entry[3:]
        files.append(path)
        if "R" in xy or "C" in xy:  # rename/copy carries the origin path next
            i += 1
    return files


def diff_text(root, file):
    """Full diff vs HEAD; untracked files return their content."""
    r = git(root, "diff", "HEAD", "--", file)
    if r.returncode == 0 and r.stdout:
        return r.stdout
    p = Path(root) / file
    if p.exists():
        return p.read_text(encoding="utf-8", errors="replace")
    return ""


def diff_sha(root, file):
    return hashlib.sha1(diff_text(root, file).encode("utf-8", "replace")).hexdigest()


# ---------- commands ----------

def cmd_sync(root):
    data = load_queue(root)
    added = 0
    for f in changed_files(root):
        if f == QUEUE_NAME:
            continue  # never enqueue the queue file itself
        if open_entry(data, f) is None:   # never queued, or last version committed
            it = new_item(data, f, "(unregistered change — add a note)")
            added += 1
            print("enqueued: %s v%d" % (f, it["version"]))
    bounced = 0
    for it in data["items"]:
        if it["status"] == "approved" and it.get("approved_diff_sha"):
            if diff_sha(root, it["file"]) != it["approved_diff_sha"]:
                it["status"] = "pending"
                it["remark"] = "modified after approval — bounced back"
                touch(it)
                bounced += 1
                print("bounced: [%d] %s (changed after approval)" % (it["id"], it["file"]))
    save_queue(root, data)
    print("sync done: %d enqueued, %d bounced." % (added, bounced))


def disp_width(s):
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in s)


def pad(s, w):
    return s + " " * max(0, w - disp_width(s))


def cmd_list(root):
    data = load_queue(root)
    if not data["items"]:
        print("queue is empty.")
        return
    rows = [("id", "file", "note", "status", "remark")]
    for it in data["items"]:
        st = it["status"]
        if st == "committed" and it.get("commit"):
            st = "committed(%s)" % it["commit"][:7]
        fname = it["file"] + (" v%d" % it["version"] if it.get("version", 1) > 1 else "")
        rows.append((str(it["id"]), fname, it["note"], st, it.get("remark") or ""))
    widths = [max(disp_width(r[c]) for r in rows) for c in range(5)]
    for r in rows:
        print(" | ".join(pad(r[c], widths[c]) for c in range(5)))


def cmd_next(root):
    data = load_queue(root)
    it = next((x for x in data["items"] if x["status"] == "pending"), None)
    if it is None:
        print("nothing pending.")
        return
    it["status"] = "reviewing"
    touch(it)
    save_queue(root, data)
    print("reviewing [%d] %s v%d" % (it["id"], it["file"], it["version"]))
    print("note: %s" % it["note"])
    print("-" * 60)
    text = diff_text(root, it["file"])
    print(text if text else "(no diff content)")


def cmd_add(root, file, note):
    data = load_queue(root)
    oe = open_entry(data, file)
    if oe is not None:
        print("file already has an open entry [%d] %s v%d (%s) — finish it first, "
              "or use `note` to update its description"
              % (oe["id"], file, oe.get("version", 1), oe["status"]))
        sys.exit(1)
    it = new_item(data, file, note)
    save_queue(root, data)
    print("enqueued [%d] %s v%d" % (it["id"], file, it["version"]))


def cmd_note(root, seq, note):
    data = load_queue(root)
    it = find_item(data, seq)
    it["note"] = note
    touch(it)
    save_queue(root, data)
    print("updated note of [%d] %s" % (seq, it["file"]))


def cmd_approve(root, seq):
    data = load_queue(root)
    it = find_item(data, seq)
    it["status"] = "approved"
    it["approved_diff_sha"] = diff_sha(root, it["file"])
    it["remark"] = ""
    touch(it)
    save_queue(root, data)
    print("approved [%d] %s (diff sha1: %s)" % (seq, it["file"], it["approved_diff_sha"][:12]))


def cmd_commit_done(root, seq, commit):
    data = load_queue(root)
    it = find_item(data, seq)
    it["status"] = "committed"
    it["commit"] = commit
    touch(it)
    save_queue(root, data)
    print("marked committed [%d] %s -> %s" % (seq, it["file"], commit[:7]))


def cmd_defer(root, seq, reason):
    data = load_queue(root)
    it = find_item(data, seq)
    it["status"] = "deferred"
    it["remark"] = reason
    touch(it)
    data["items"].remove(it)
    data["items"].append(it)  # move to tail
    save_queue(root, data)
    print("deferred [%d] %s: %s" % (seq, it["file"], reason))


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="versioned, git-integrated file review queue "
                    "(human checkpoint for agent-made changes)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("sync", help="scan git changes; enqueue unregistered files; bounce post-approval edits")
    sub.add_parser("list", help="print the queue table")
    sub.add_parser("next", help="pull the head pending entry, print its diff")
    p = sub.add_parser("add", help="register a change manually")
    p.add_argument("file")
    p.add_argument("-m", "--message", required=True, help="what changed and why")
    p = sub.add_parser("note", help="update an entry's note")
    p.add_argument("seq", type=int)
    p.add_argument("-m", "--message", required=True)
    p = sub.add_parser("approve", help="approve; pins the current diff sha1")
    p.add_argument("seq", type=int)
    p = sub.add_parser("commit-done", help="mark as committed")
    p.add_argument("seq", type=int)
    p.add_argument("commit")
    p = sub.add_parser("defer", help="defer to the tail with a reason")
    p.add_argument("seq", type=int)
    p.add_argument("-m", "--message", required=True, help="why deferred")
    args = ap.parse_args(argv)

    root = find_root()
    dispatch = {
        "sync": lambda: cmd_sync(root),
        "list": lambda: cmd_list(root),
        "next": lambda: cmd_next(root),
        "add": lambda: cmd_add(root, args.file, args.message),
        "note": lambda: cmd_note(root, args.seq, args.message),
        "approve": lambda: cmd_approve(root, args.seq),
        "commit-done": lambda: cmd_commit_done(root, args.seq, args.commit),
        "defer": lambda: cmd_defer(root, args.seq, args.message),
    }
    dispatch[args.cmd]()


if __name__ == "__main__":
    main()
