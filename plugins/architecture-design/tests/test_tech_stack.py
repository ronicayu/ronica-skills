"""The tech stack files hold together: the method names every file, and each file says when it was checked."""

import datetime
import glob
import os
import re
import unittest

REFERENCES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "skills", "architecture-design", "references")
LAYERS = sorted(glob.glob(os.path.join(REFERENCES, "tech-stack", "*.md")))


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


class TechStackTest(unittest.TestCase):
    def test_the_method_names_exactly_the_files_that_exist(self):
        named = set(re.findall(r"`tech-stack/([a-z-]+\.md)`", read(os.path.join(REFERENCES, "tech-stack.md"))))
        self.assertEqual(named, {os.path.basename(path) for path in LAYERS})

    def test_each_layer_with_facts_that_age_says_when_it_was_checked(self):
        for path in LAYERS:
            if os.path.basename(path) != "combinations.md":
                found = re.search(r"^Read .*Checked: (\d{4}-\d{2}-\d{2})\.", read(path), re.M)
                self.assertIsNotNone(found, path)
                datetime.date.fromisoformat(found.group(1))

    def test_the_rows_of_a_table_have_as_many_cells_as_its_head(self):
        for path in [*LAYERS, os.path.join(REFERENCES, "tech-stack.md")]:
            width = None
            for number, line in enumerate(read(path).splitlines(), 1):
                cells = line.count("|") if line.startswith("|") else None
                if cells and width:
                    self.assertEqual(cells, width, f"{path}:{number}")
                width = cells


if __name__ == "__main__":
    unittest.main()
