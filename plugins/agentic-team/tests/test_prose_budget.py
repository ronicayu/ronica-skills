"""The ratchet on the size of the agent prose (docs/design/structure-evidence-prose.md, section 7.3).

Each file may hold at most its word count at the merge of 0.38.0 plus 3%. A change that needs more words raises the cap in
the same diff, where the review sees it; a change that deletes words may lower it.
"""

import os
import unittest

PLUGIN = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

CAPS = {
    "agents/worker.md": 4466,  # 4336 words at merge
    "agents/manager.md": 2967,  # 2881 words at merge
    "playbooks/run.md": 5230,  # 5078 words at merge
    "playbooks/plan.md": 1319,  # 1281 words at merge
    "playbooks/retro.md": 775,  # 753 words at merge
    "playbooks/pause.md": 275,  # 267 words at merge
    "playbooks/report.md": 361,  # 351 words at merge
    "templates/roles/architect.md": 620,  # 602 words at merge
    "templates/roles/product-manager.md": 472,  # 459 words at merge
    "templates/roles/rebase.md": 423,  # 411 words at merge
    "templates/roles/software-engineer.md": 561,  # 545 words at merge
    "templates/roles/ux-designer.md": 477,  # 464 words at merge
}


class ProseBudgetTest(unittest.TestCase):
    def test_no_file_is_over_its_cap(self):
        for name, cap in CAPS.items():
            with self.subTest(name):
                with open(os.path.join(PLUGIN, name), encoding="utf-8") as fh:
                    words = len(fh.read().split())
                self.assertLessEqual(words, cap, f"{name} has {words} words, over its cap of {cap}: delete text, or raise the cap in this diff")

    def test_every_audited_file_has_a_cap(self):
        audited = [os.path.join(folder, n) for folder in ("agents", "playbooks", os.path.join("templates", "roles"))
                   for n in sorted(os.listdir(os.path.join(PLUGIN, folder))) if n.endswith(".md")]
        listed = {os.path.join(*k.split("/")) for k in CAPS}
        capped_folders = {os.path.dirname(k) for k in listed}
        missing = [a for a in audited if os.path.dirname(a) in capped_folders and a not in listed
                   and os.path.basename(a) not in ("pr-manager.md", "dependency-check.md")]
        self.assertEqual(missing, [])


if __name__ == "__main__":
    unittest.main()
