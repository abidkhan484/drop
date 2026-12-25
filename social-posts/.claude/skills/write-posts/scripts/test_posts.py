import tempfile
import unittest
from pathlib import Path

import posts

BODY = "A clear first line.\n\n" + "Plain words about one thing. " * 20


class Checks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "drafts").mkdir()
        (self.root / "rules.md").write_text("# Rules\n\n- keep me\n\n## Banned words\n\n- —\n- unlock\n")
        (self.root / "notes.md").write_text(
            "# Notes\n\n## N001\ntopic: AARRR\nvisibility: private\nhide: Acme\n\nAcme churn fell from 9% to 6%.\n\n"
            "## N002\ntopic: product\nvisibility: public\n\nWe shipped 12 features.\n\n"
            "## N003\ntopic: product\nvisibility: private\n\nNo hide line here.\n")

    def draft(self, name="a.md", body=BODY, **changes):
        f = dict(status="draft", topic="product", idea="Ask who would miss it",
                 example="public", source="https://example.com/x", note="")
        f.update(changes)
        p = self.root / "drafts" / name
        p.write_text("---\n" + "".join(f"{k}: {v}\n" for k, v in f.items()) + "---\n\n" + body)
        return p

    def problems(self, **kw):
        return "\n".join(posts.check(self.draft(**kw), self.root))

    def test_good_draft_passes(self):
        self.assertEqual(self.problems(), "")

    def test_length_and_first_line(self):
        self.assertIn("characters; keep it between", self.problems(body="Short."))
        self.assertIn("first line", self.problems(body="x" * 151 + "\n" + BODY))

    def test_banned_words_match_whole_words(self):
        self.assertIn("banned word: unlock", self.problems(body=BODY + "Unlock it."))
        self.assertIn("banned word: —", self.problems(body=BODY + "one — two"))
        self.assertIn("banned word: —", self.problems(body=BODY + "one—two"))
        self.assertEqual(self.problems(body=BODY + "He unlocked it."), "")

    def test_public_case_needs_link(self):
        self.assertIn("source link", self.problems(source=""))

    def test_own_example_needs_known_note(self):
        self.assertIn("needs a note", self.problems(example="own"))
        self.assertIn("N999 is not", self.problems(example="own", note="N999"))

    def test_private_note_hides_names_and_numbers(self):
        out = self.problems(example="own", note="N001", body=BODY + "acme went from 9% to a third less.")
        self.assertIn("private name in the post: Acme", out)
        self.assertIn("exact number from a private note: 9", out)
        self.assertEqual(self.problems(example="own", note="N001", body=BODY + "Churn fell by a third."), "")

    def test_private_note_without_hide_line_fails(self):
        self.assertIn("no hide line", self.problems(example="own", note="N003"))

    def test_public_note_may_show_numbers(self):
        self.assertEqual(self.problems(example="own", note="N002", body=BODY + "12 features."), "")

    def test_aarrr_needs_stage(self):
        self.assertIn("needs a stage", self.problems(topic="AARRR"))
        self.assertEqual(self.problems(topic="AARRR", stage="retention"), "")

    def test_repeated_idea_unless_rejected(self):
        self.draft(name="b.md", idea="Ask who would really miss it")
        self.assertIn("repeats b.md", self.problems())
        self.draft(name="b.md", idea="Ask who would really miss it", status="rejected")
        self.assertEqual(self.problems(), "")

    def test_first_version_is_kept_and_edits_shown(self):
        p = self.draft()
        self.assertTrue(posts.save_first(p, self.root))
        self.draft(body=BODY + "\nMy line.")
        self.assertFalse(posts.save_first(p, self.root))
        self.assertIn("+My line.", posts.edits(p, self.root))

    def test_summary(self):
        self.draft(note="N001", status="posted", views="100", comments="4")
        out = posts.summary(self.root)
        self.assertNotIn("N001", out)
        self.assertIn("N002 [product]", out)
        self.assertIn("product: 100 / 4.0 over 1 post(s)", out)


if __name__ == "__main__":
    unittest.main()
