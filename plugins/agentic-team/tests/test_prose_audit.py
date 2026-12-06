"""Tests for scripts/prose_audit.py: the deterministic list of rule-like lines. Each test writes its own Markdown file."""

import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(os.path.dirname(HERE), "scripts", "prose_audit.py")
sys.path.insert(0, os.path.dirname(SCRIPT))

import prose_audit  # noqa: E402

SAMPLE = """---
name: demo
description: Always skip the front matter.
---

# Heading: never listed

You are a worker. Write only the paths in SCOPE. The brief names them.

- Run the tests. They are fast.
  Never skip one.
- The sky is blue.
- If the build fails, report `BLOCKED`.

```text
Never listed: this is inside a fence.
```

| Rule | Text |
|---|---|
| a | Do not guess. |
| b | A plain cell. |

After the merge the folder is gone. Keep nothing there.
"""


class ProseAuditTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = os.path.join(tmp.name, "demo.md")
        with open(self.path, "w") as fh:
            fh.write(SAMPLE)

    def test_rule_like_units_come_with_stable_ids(self):
        rows = prose_audit.audit([self.path])
        self.assertEqual(rows, [
            ("demo:8:1", "Write only the paths in SCOPE."),
            ("demo:10:1", "Run the tests."),
            ("demo:11:1", "Never skip one."),
            ("demo:13:1", "If the build fails, report `BLOCKED`."),
            ("demo:21:1", "| a | Do not guess. |"),
            ("demo:24:1", "Keep nothing there.")])

    def test_headings_fences_front_matter_and_plain_sentences_are_skipped(self):
        text = " ".join(t for _, t in prose_audit.audit([self.path]))
        for skipped in ("front matter", "never listed", "inside a fence", "sky is blue", "plain cell", "You are a worker"):
            self.assertNotIn(skipped, text)

    def test_two_runs_give_the_same_bytes_and_the_tsv_has_empty_columns_to_fill(self):
        first = prose_audit.render(prose_audit.audit([self.path]))
        self.assertEqual(first, prose_audit.render(prose_audit.audit([self.path])))
        lines = first.splitlines()
        self.assertEqual(lines[0], "id\ttext\tclass\tevidence\taction")
        self.assertTrue(all(line.count("\t") == 4 and line.endswith("\t\t\t") for line in lines[1:]))

    def test_a_second_unit_on_a_line_counts_up_and_the_command_writes_the_out_file(self):
        with open(self.path, "w") as fh:
            fh.write("Run it. Never skip it.\n")
        self.assertEqual([r[0] for r in prose_audit.audit([self.path])], ["demo:1:1", "demo:1:2"])
        out = os.path.join(os.path.dirname(self.path), "out.tsv")
        done = subprocess.run([sys.executable, SCRIPT, self.path, "--out", out], capture_output=True, text=True)
        self.assertEqual((done.returncode, done.stdout), (0, ""))
        with open(out) as fh:
            self.assertIn("demo:1:2\tNever skip it.", fh.read())


if __name__ == "__main__":
    unittest.main()
