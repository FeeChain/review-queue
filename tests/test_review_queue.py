# -*- coding: utf-8 -*-
"""Minimal tests: sync / approve / bounce / defer / versioning, in a temp git repo."""
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import review_queue as rq  # noqa: E402


def make_repo(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "-C", str(tmp_path), "config", "user.email", "t@t"], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "config", "user.name", "t"], check=True)
    (tmp_path / "a.md").write_text("version one\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(tmp_path), "add", "."], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "commit", "-qm", "init"], check=True)
    return tmp_path


def test_sync_enqueues_changed_files(tmp_path):
    repo = make_repo(tmp_path)
    (repo / "a.md").write_text("version two\n", encoding="utf-8")   # tracked, modified
    (repo / "b.md").write_text("new file\n", encoding="utf-8")      # untracked
    rq.cmd_sync(repo)
    data = rq.load_queue(repo)
    files = {it["file"]: it for it in data["items"]}
    assert set(files) == {"a.md", "b.md"}
    assert files["a.md"]["status"] == "pending"
    rq.cmd_sync(repo)  # idempotent while entries stay open
    assert len(rq.load_queue(repo)["items"]) == 2


def test_approve_records_diff_sha(tmp_path):
    repo = make_repo(tmp_path)
    (repo / "a.md").write_text("version two\n", encoding="utf-8")
    rq.cmd_add(repo, "a.md", "second version")
    rq.cmd_approve(repo, 1)
    it = rq.load_queue(repo)["items"][0]
    assert it["status"] == "approved"
    assert it["approved_diff_sha"] == rq.diff_sha(repo, "a.md")
    rq.cmd_sync(repo)  # unchanged file: no bounce
    assert rq.load_queue(repo)["items"][0]["status"] == "approved"


def test_sync_bounces_modified_after_approval(tmp_path):
    repo = make_repo(tmp_path)
    (repo / "a.md").write_text("version two\n", encoding="utf-8")
    rq.cmd_add(repo, "a.md", "second version")
    rq.cmd_approve(repo, 1)
    (repo / "a.md").write_text("sneaky edit after approval\n", encoding="utf-8")
    rq.cmd_sync(repo)
    it = rq.load_queue(repo)["items"][0]
    assert it["status"] == "pending"
    assert "bounced" in it["remark"]


def test_defer_moves_to_tail_and_next_picks_head(tmp_path):
    repo = make_repo(tmp_path)
    rq.cmd_add(repo, "x.md", "first")
    rq.cmd_add(repo, "y.md", "second")
    rq.cmd_defer(repo, 1, "waiting on upstream decision")
    data = rq.load_queue(repo)
    assert [it["file"] for it in data["items"]] == ["y.md", "x.md"]
    assert data["items"][-1]["status"] == "deferred"
    (repo / "y.md").write_text("content\n", encoding="utf-8")
    rq.cmd_next(repo)
    data = rq.load_queue(repo)
    assert data["items"][0]["file"] == "y.md"
    assert data["items"][0]["status"] == "reviewing"


def test_new_version_after_commit(tmp_path):
    repo = make_repo(tmp_path)
    (repo / "a.md").write_text("version two\n", encoding="utf-8")
    rq.cmd_add(repo, "a.md", "second version")
    rq.cmd_approve(repo, 1)
    rq.cmd_commit_done(repo, 1, "abc1234")
    (repo / "a.md").write_text("version three\n", encoding="utf-8")  # edited after commit
    rq.cmd_sync(repo)
    data = rq.load_queue(repo)
    assert len(data["items"]) == 2
    v2 = data["items"][-1]
    assert v2["file"] == "a.md" and v2["version"] == 2 and v2["status"] == "pending"
    with pytest.raises(SystemExit):     # open entry blocks a duplicate add
        rq.cmd_add(repo, "a.md", "yet another")
