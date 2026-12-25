#!/usr/bin/env python3
"""Mechanical checks and bookkeeping for social posts. Standard library only.

posts.py check DRAFT...   check drafts; exit 1 if any fail
posts.py first DRAFT...   save the first version shown to the author (never overwrites)
posts.py edits DRAFT...   show what the author changed since the first version
posts.py list             unused notes, drafts by status, results by topic
"""
import difflib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
TOPICS = ("business growth", "AARRR", "product")
STAGES = ("acquisition", "activation", "retention", "referral", "revenue")
STATUSES = ("draft", "approved", "posted", "rejected")
MIN_CHARS, MAX_CHARS, MAX_FIRST_LINE = 400, 2000, 150  # LinkedIn's own limit is 3000
SAME_IDEA = 0.6
STOP = set("a an and are as at be but by for from how in is it its not of on or that the "
           "their they this to was what when who why with you your".split())


def read_draft(path):
    text = Path(path).read_text(encoding="utf-8")
    m = re.match(r"---\n(.*?)\n---\n(.*)", text, re.S)
    if not m:
        raise ValueError("must start with a block of fields between two --- lines")
    return read_fields(m[1]), m[2].strip()


def read_fields(block):
    fields = {}
    for line in block.splitlines():
        key, sep, value = line.partition(":")
        if sep:
            fields[key.strip()] = value.strip()
    return fields


def read_notes(root):
    path = root / "notes.md"
    if not path.exists():
        return {}
    notes = {}
    for part in re.split(r"^## (?=N\d+\s*$)", path.read_text(encoding="utf-8"), flags=re.M)[1:]:
        note_id, _, rest = part.partition("\n")
        head, _, body = rest.strip().partition("\n\n")
        notes[note_id.strip()] = {**read_fields(head), "text": body.strip()}
    return notes


def banned_words(root):
    section = (root / "rules.md").read_text(encoding="utf-8").partition("## Banned words")[2]
    section = re.split(r"^## ", section, flags=re.M)[0]
    return [w.strip() for w in re.findall(r"^- (.+)$", section, re.M)]


def contains(text, phrase):
    text, phrase = (s.lower().replace("\u2019", "'") for s in (text, phrase))
    left = r"(?<!\w)" if phrase[:1].isalnum() else ""
    right = r"(?!\w)" if phrase[-1:].isalnum() else ""
    return re.search(left + re.escape(phrase) + right, text) is not None


def numbers(text):
    return {n.replace(",", "") for n in re.findall(r"\d+(?:[.,]\d+)*", text)}


def words(text):
    return {w for w in re.findall(r"[a-z0-9']+", text.lower()) if w not in STOP}


def similarity(a, b):
    a, b = words(a), words(b)
    return len(a & b) / len(a | b) if a | b else 0


def all_drafts(root):
    return sorted((root / "drafts").glob("*.md"))


def check(path, root=ROOT):
    path = Path(path).resolve()
    try:
        f, post = read_draft(path)
    except ValueError as e:
        return [str(e)]
    problems = []
    idea = f.get("idea", "")
    if not idea:
        problems.append("idea is missing")
    if f.get("topic") not in TOPICS:
        problems.append(f"topic must be one of: {', '.join(TOPICS)}")
    if f.get("topic") == "AARRR" and f.get("stage") not in STAGES:
        problems.append(f"an AARRR post needs a stage: {', '.join(STAGES)}")
    if f.get("status") not in STATUSES:
        problems.append(f"status must be one of: {', '.join(STATUSES)}")

    if not MIN_CHARS <= len(post) <= MAX_CHARS:
        problems.append(f"post is {len(post)} characters; keep it between {MIN_CHARS} and {MAX_CHARS}")
    first = post.split("\n", 1)[0]
    if len(first) > MAX_FIRST_LINE:
        problems.append(f"first line is {len(first)} characters; keep it under {MAX_FIRST_LINE}")
    for word in banned_words(root):
        if contains(post, word):
            problems.append(f"banned word: {word}")

    note_id, note = f.get("note", ""), None
    if note_id:
        note = read_notes(root).get(note_id)
        if note is None:
            problems.append(f"note {note_id} is not in notes.md")
    if f.get("example") == "public":
        if not re.match(r"https?://\S+$", f.get("source", "")):
            problems.append("a public case needs a source link")
    elif f.get("example") == "own":
        if not note_id:
            problems.append("an own example needs a note")
    else:
        problems.append("example must be own or public")

    if note and note.get("visibility") != "public":
        shown = path.stem + "\n" + idea + "\n" + post
        if "hide" not in note:
            problems.append(f"note {note_id} is private but has no hide line (names to leave out, or none)")
        else:
            for name in note["hide"].split(","):
                name = name.strip()
                if name and name.lower() != "none" and contains(shown.replace("-", " "), name.replace("-", " ")):
                    problems.append(f"private name in the post: {name}")
        # With a public case the figures may come from the source, so the reviewer judges them.
        if f.get("example") == "own":
            for n in sorted(numbers(note["text"]) & numbers(idea + "\n" + post)):
                problems.append(f"exact number from a private note: {n}")

    for other in all_drafts(root):
        if other.resolve() == path:
            continue
        try:
            g, _ = read_draft(other)
        except ValueError:
            continue
        if g.get("status") != "rejected" and similarity(idea, g.get("idea", "")) >= SAME_IDEA:
            problems.append(f"idea repeats {other.name}")
    return problems


def save_first(path, root=ROOT):
    path = Path(path)
    target = root / "drafts" / "first" / path.name
    if target.exists():
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    return True


def edits(path, root=ROOT):
    first = root / "drafts" / "first" / Path(path).name
    if not first.exists():
        return None
    before, after = read_draft(first)[1], read_draft(path)[1]
    return "\n".join(difflib.unified_diff(before.splitlines(), after.splitlines(),
                                          "first version", "now", lineterm=""))


def summary(root=ROOT):
    drafts, broken = [], []
    for p in all_drafts(root):
        try:
            drafts.append((p, read_draft(p)[0]))
        except ValueError:
            broken.append(p.name)
    used = {f.get("note") for _, f in drafts if f.get("status") != "rejected"}
    out = ["Unused notes:"]
    out += [f"  {i} [{n.get('topic', '?')}] {n['text'].splitlines()[0] if n['text'] else ''}"
            for i, n in read_notes(root).items() if i not in used] or ["  none"]
    for status in STATUSES:
        rows = [(p, f) for p, f in drafts if f.get("status") == status]
        out.append(f"{status.capitalize()}: {len(rows)}")
        out += [f"  {p.name} [{f.get('topic')}] {f.get('idea')}" for p, f in rows]
    out.append("Results (average views / comments):")
    for topic in TOPICS:
        rows = [f for _, f in drafts if f.get("topic") == topic
                and f.get("views", "").isdigit() and f.get("comments", "").isdigit()]
        if rows:
            v, c = (sum(int(f[k]) for f in rows) / len(rows) for k in ("views", "comments"))
            out.append(f"  {topic}: {v:.0f} / {c:.1f} over {len(rows)} post(s)")
        else:
            out.append(f"  {topic}: no results yet")
    out += [f"Unreadable draft: {name}" for name in broken]
    return "\n".join(out)


def main(argv):
    if argv == ["list"]:
        print(summary())
        return 0
    if len(argv) < 2 or argv[0] not in ("check", "first", "edits"):
        print(__doc__)
        return 2
    failed = False
    for path in argv[1:]:
        if argv[0] == "check":
            problems = check(path)
            failed |= bool(problems)
            print(f"{'FAIL' if problems else 'OK'} {path}", *[f"  - {p}" for p in problems], sep="\n")
        elif argv[0] == "first":
            print(f"{'saved' if save_first(path) else 'already saved'} {path}")
        else:
            diff = edits(path)
            print(f"== {path}\n{'no first version saved' if diff is None else diff or 'no edits'}")
    return int(failed)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
