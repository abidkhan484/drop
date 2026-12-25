# How to use the social post harness

This folder turns what you are learning into LinkedIn drafts about business growth, AARRR and product. You share learnings, pick ideas, review drafts, and post them yourself. Nothing is posted for you, and no account is connected.

**Status:** the scripts are tested. The idea and review steps have not yet run on real learnings, so expect to adjust the rules after your first batch.

## Before you start

1. **Choose a voice.** Read the three samples in `voice-options/` and set `chosen:` in `voice.md` to `A`, `B` or `C`. Until you choose, drafts use C.
2. **Open Claude Code inside this `social-posts/` folder.** The `/write-posts` command is available from here.

## Daily use

### 1. Share your learnings

Paste them into the chat with `/write-posts`, or add them under the line in `inbox.md`. Use as many lines as you like, in any order.

Each separate learning becomes a note in `notes.md`, and the inbox is emptied once it is filed:

```
## N001
topic: AARRR
visibility: private
hide: Northwind, Rahim
added: 2026-12-25

At Northwind, Rahim cut onboarding from 7 steps to 3 and activation went from 18% to 31%.
```

- `topic`: `business growth`, `AARRR` or `product`. Pick it by the lesson, not the subject.
- `visibility`: `private` unless you say otherwise. Use `public` only when names and exact numbers may appear in posts.
- `hide`: people, clients and companies to keep out of posts, comma separated, or `none`.

`inbox.md` and `notes.md` stay on your machine. Git never commits them, so keep your own backup.

### 2. Pick three ideas

Ask for posts or ideas. The harness offers about six ideas, two per topic, each with its note or public case. Pick three, ideally one per topic.

A public case needs a source link. If the page does not support the idea, the idea is dropped.

### 3. Review the drafts

Each draft is saved in `drafts/` as `YYYY-MM-DD-short-name.md`:

```
---
status: draft
topic: AARRR
stage: retention
idea: One sentence.
example: own
source:
note: N001
views:
comments:
---

The post text.
```

- `stage`: needed only for AARRR. Use `acquisition`, `activation`, `retention`, `referral` or `revenue`.
- `example`: `own` (needs a `note`) or `public` (needs a `source` link).
- Only the text below the second `---` is posted.

Before you see a draft, the script checks it. Then a separate reviewer reads it against its note and source. A draft gets at most two rewrites. A draft that still fails is shown to you with the problem noted.

Approve, edit or reject each draft, then set `status:` to:

- `approved`: ready to post.
- `rejected`: not used. A rejected draft no longer blocks a similar idea.
- `posted`: you have published it on LinkedIn.

### 4. Post by hand

Copy the text into LinkedIn yourself. The harness never posts.

### 5. Record results

When a post has been live for a while, add its numbers as plain digits:

```
views: 1200
comments: 9
```

## Commands

Run these from `social-posts/`:

| Command | What it does |
| --- | --- |
| `python3 .claude/skills/write-posts/scripts/posts.py check drafts/*.md` | Checks drafts. Exits with 1 if any fail. |
| `python3 .claude/skills/write-posts/scripts/posts.py first drafts/NAME.md` | Saves the version you were first shown, for comparing edits. Never overwrites. |
| `python3 .claude/skills/write-posts/scripts/posts.py edits drafts/NAME.md` | Shows what you changed since that first version. |
| `python3 .claude/skills/write-posts/scripts/posts.py list` | Shows unused notes, drafts by status, and average views and comments by topic. |
| `python3 .claude/skills/write-posts/scripts/test_posts.py` | Runs the script's own tests. |

## What the checks enforce

- An idea, a valid topic and status, and a stage for AARRR drafts.
- Post text between 400 and 2000 characters. The first line (the text up to the first line break) must be 150 characters or fewer, so end your hook with a line break.
- No banned words. The list is in `rules.md` under "Banned words". Change it as you like.
- An own example points to a note that exists. A public example has a source link.
- Private notes: the post must not name anyone in `hide`, and must not repeat an exact number from an own-example note. Figures from a public case are left for the reviewer, since they may come from the source.
- The idea must not be too similar to any draft that is not rejected.

## What the checks do not do

- They cannot judge whether an idea is good or the post reads well. That is the reviewer's job, and yours.
- They cannot confirm a fact is true. The reviewer checks claims against the source, but read it yourself too.
- Repeated ideas are caught by shared words. Two drafts that make the same point in different words can pass.

## Common messages

- `private name in the post: X`: X is in the note's `hide` list. Remove it from the post.
- `exact number from a private note: N`: the number is in an own-example note. Write it as a relative figure ("about a third"), or make the note public.
- `note N is private but has no hide line`: add `hide: none`, or list the names to keep out.
- `idea repeats FILE`: another draft that is not rejected covers the same point. Reject one, or change the idea.
- `needs a stage`, `needs a note` or `needs a source link`: that field is missing for the example type you chose.

## Rules and learning

`rules.md` holds the writing rules, the banned words and the rules learned from your edits. The harness suggests a new rule only when the same kind of change appears in two or more drafts, or when you state a preference. It adds the rule only after you agree.

`voice.md` holds your chosen voice and notes on how you write.

## Files

| Path | Purpose |
| --- | --- |
| `HOW-TO-USE.md` | This guide |
| `inbox.md` | Learnings in bulk (private, not in git) |
| `notes.md` | One block per learning (private, not in git) |
| `voice.md`, `voice-options/` | Your voice choice and the three samples |
| `rules.md` | Writing rules, banned words, rules learned from edits |
| `drafts/` | One file per post |
| `drafts/first/` | The first version of each draft, for tracking edits |
| `GLOSSARY.md`, `DESIGN.md` | Terms and the agreed design |
| `.claude/skills/write-posts/` | The command, its steps and its scripts |
