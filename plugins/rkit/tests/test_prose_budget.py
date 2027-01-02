"""The ratchet on the size of the agent prose (docs/design/structure-evidence-prose.md, section 7.3).

Each file may hold at most its word count at the merge of 0.38.0 plus 3% (25 words for a short file). A change that needs more words raises the cap in
the same diff, where the review sees it; a change that deletes words may lower it.
"""

import os
import unittest

PLUGIN = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

CAPS = {
    "agents/worker.md": 4544,  # 4366 words at merge; +30 for the two refusals that left the brief (0.61.1); +18 for disputing a finding (0.62.0)
    "agents/manager.md": 2742,  # 2884 words at merge; +12 for who writes a MERGE: line and how owner words are filed (0.53.0); +12 for projects that still use the .agentic-team names; principle table cut to triggers (0.61.1)
    "playbooks/run.md": 4817,  # 5082 words at merge; +42 for needs-refine (#200); +16 for the wait doorbell (0.51.0); +3 for held changes (0.53.0); +30 for what to do after a model change (0.54.0); +37 for revise --drop (0.62.0)
    "playbooks/plan.md": 891,  # 1281 words at merge; +71 for skeleton tasks (#200); +8 for meta slug; +5 for sizing tasks for agents; +8 for meta branch_type
    "playbooks/pr-queue.md": 198,  # moved out of run.md (0.61.1): read only with a pr-manager
    "playbooks/workflows.md": 926,  # moved out of plan.md, run.md and manager.md (0.61.1): read only with workflows on
    "playbooks/retro.md": 640,  # 604 words after the lessons table went
    "playbooks/pause.md": 295,  # 270 words at merge
    "playbooks/report.md": 376,  # 351 words at merge
    "templates/roles/architect.md": 627,  # 602 words at merge
    "templates/roles/product-manager.md": 488,  # 463 words at merge
    "templates/roles/rebase.md": 436,  # 411 words at merge
    "templates/roles/software-engineer.md": 626,  # 545 words at merge; +56 for the test level (0.55.1)
    "templates/roles/ux-designer.md": 515,  # 468 words at merge; +22 for WCAG 2.2 AA (0.55.2)
}


class ProseBudgetTest(unittest.TestCase):
    def test_no_file_is_over_its_cap(self):
        for name, cap in CAPS.items():
            with self.subTest(name):
                with open(os.path.join(PLUGIN, name), encoding="utf-8") as fh:
                    words = len(fh.read().split())
                self.assertLessEqual(words, cap, f"{name} has {words} words, over its cap of {cap} (CAPS in tests/test_prose_budget.py): delete text, or raise the cap in this diff")

    def test_every_audited_file_has_a_cap(self):
        audited = [os.path.join(folder, n) for folder in ("agents", "playbooks", os.path.join("templates", "roles"))
                   for n in sorted(os.listdir(os.path.join(PLUGIN, folder))) if n.endswith(".md")]
        listed = {os.path.join(*k.split("/")) for k in CAPS}
        capped_folders = {os.path.dirname(k) for k in listed}
        missing = [a for a in audited if os.path.dirname(a) in capped_folders and a not in listed
                   and os.path.basename(a) not in ("pr-manager.md", "dependency-check.md", "advisor.md")]
        self.assertEqual(missing, [])


if __name__ == "__main__":
    unittest.main()
