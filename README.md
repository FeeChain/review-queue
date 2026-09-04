# review-queue

A tiny, zero-dependency, git-integrated **file review queue** — built for
human-in-the-loop collaboration with AI agents.

When an AI agent (or several) edits files in your repo, two things go wrong
fast: you lose track of **what changed and why**, and approvals drift —
"I approved that file" quietly stops being true after the next edit.
This tool fixes both with one small state file and eight commands.

## Core ideas

1. **The human is the single checkpoint.** Every change gets a queue entry
   (file + note + status). The human reviews entries one at a time:
   `pending → reviewing → approved → committed`.
2. **Objectivity comes from git, not from anyone's memory.** `sync` scans
   the working tree; any modified file that nobody registered is enqueued
   as an *unregistered change*. Agents cannot quietly touch files.
3. **Approval pins the diff.** `approve` records the sha1 of the file's
   current diff. If the file changes afterwards, `sync` bounces the entry
   back to `pending` — what you approved is what gets committed, or the
   review reopens.
4. **Versioned entries.** A file may accumulate v1, v2, … over its life.
   At most one *open* entry per file at a time; once an entry is committed,
   the next change auto-opens v+1. Reviewers always know which version
   they are looking at.

## Install

It's one file, stdlib only (Python 3.8+):

```bash
curl -O https://raw.githubusercontent.com/FeeChain/review-queue/main/review_queue.py
chmod +x review_queue.py
```

Drop it anywhere inside a git repo (e.g. `scripts/`). State lives in
`.review-queue.json` at the repo root — commit it, and the queue itself
has version history. Override the location with `REVIEW_QUEUE_FILE`.

## Usage

```bash
python3 review_queue.py add docs/design.md -m "rewrote section 3 per decision X"
python3 review_queue.py sync           # catch unregistered changes; bounce post-approval edits
python3 review_queue.py list           # the whole queue, CJK-aligned table
python3 review_queue.py next           # pull head pending entry, print its full diff
python3 review_queue.py approve 7      # pin the diff you just reviewed
git commit -m "..."                    # commit however you like
python3 review_queue.py commit-done 7 $(git log --format=%h -1)
python3 review_queue.py defer 9 -m "waiting on upstream decision"
```

See [AGENTS.md](AGENTS.md) for the protocol an AI agent should follow.

## 中文速览

给"人类审批 + AI agent 干活"的协作场景做的带版本文件审查队列:

- **人是唯一核查点**:每处改动一个条目,逐条审批(待审→审中→已批→已提交);
- **客观性来自 git**:`sync` 扫描工作区,任何没登记的改动自动入队曝光——agent 改了什么瞒不住;
- **批准钉住 diff**:`approve` 记录当前 diff 的 sha1,批准后文件再变会被打回待审——你批的就是入库的;
- **按版本排队**:同一文件可积累 v1、v2……每文件同时至多一个开放条目,已提交后再改动自动开新版。

单文件、零依赖、纯标准库。诞生于一个「AI 结对重写设计文档」的真实项目,
在一天内管理了三十余次"改动→审批→提交"循环后提炼开源。

## License

MIT
