# review-queue

A one-file review queue for changes that AI agents make in a git repo. Every changed file gets an entry, you approve them one by one, and an approval is withdrawn if the file changes again.

一个单文件的改动审查队列：AI 改了哪些文件、为什么改，逐条审批；批准后文件再变，会自动打回待审。

## Install

Python 3.8+, no dependencies:

```bash
curl -O https://raw.githubusercontent.com/FeeChain/review-queue/main/review_queue.py
```

Put it anywhere in a git repo. The queue is saved in `.review-queue.json` at the repo root.

## Use

```bash
python3 review_queue.py add docs/design.md -m "why it changed"     # register a change
python3 review_queue.py sync           # pick up changes nobody registered
python3 review_queue.py next           # show the next change and its diff
python3 review_queue.py approve 7      # approve what you just saw
python3 review_queue.py commit-done 7 $(git log --format=%h -1)     # after you commit
python3 review_queue.py list           # the whole queue
```

Rules for AI agents: [AGENTS.md](AGENTS.md). MIT license.
