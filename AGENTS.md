# Agent protocol

Instructions for an AI agent working in a repo that uses review-queue.
Paste this into your agent's system prompt / project instructions, or let
the agent read this file.

## The contract

The human is the single checkpoint. You (the agent) never decide what is
final — the queue does. Your job is to make every change **visible,
explained, and reviewable**.

## Rules

1. **Register before or immediately after editing.** For every file you
   modify, ensure an open queue entry exists with a meaningful note:
   `python3 review_queue.py add <file> -m "<what changed and why>"`.
   If an open entry already exists for the file, update its note instead:
   `python3 review_queue.py note <id> -m "..."`.
2. **Run `sync` after each batch of edits.** It will expose anything you
   forgot to register (the entry will say "unregistered change") — fill in
   the note right away. Treat an unregistered change surfaced by sync as a
   bug in your own process.
3. **Present, don't push.** Use `next` to pull the head entry and show the
   human its diff (or render the file for them). Wait for their verdict.
4. **Never self-approve.** Only run `approve` after the human explicitly
   approves that entry in conversation. Approval pins the diff sha —
   do not edit the file after approval; if you must, tell the human and
   expect the entry to bounce back on the next `sync`.
5. **Close the loop.** After committing an approved entry, run
   `commit-done <id> <commit-hash>` so the entry carries its commit.
6. **One open entry per file.** If you need to change an already-committed
   file again, just edit it and run `sync` — a new version (v2, v3, …)
   opens automatically. Don't fight the invariant.
7. **Defer honestly.** If an entry is blocked on a decision, use
   `defer <id> -m "<reason>"` instead of leaving it half-reviewed.

## Suggested loop (agent side)

```text
edit files
  -> add/note entries with real explanations
  -> sync                     (self-audit: anything unregistered?)
  -> next                     (present diff to human)
  -> [human verdict]
       approved  -> approve <id> -> git commit -> commit-done <id> <hash>
       changes   -> edit -> (entry diff is live; re-present)
       deferred  -> defer <id> -m "<reason>"
repeat
```

## Why this exists

Born in a real project where a human and an AI pair-rewrote an entire
design-document corpus: dozens of review→approve→commit cycles per day.
The failure modes it kills, observed live:

- the agent edits files the human never heard about (caught by `sync`);
- "approved" silently stops being true after later edits (caught by the
  pinned diff sha + bounce);
- neither party can reconstruct which version of a file a verdict applied
  to (solved by per-file versioned entries).
