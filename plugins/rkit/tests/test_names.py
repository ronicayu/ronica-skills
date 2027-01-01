"""The names of rkit's files in a project: which layout a project has, and `run.py migrate`."""
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(os.path.dirname(HERE), "scripts")
sys.path.insert(0, SCRIPTS)

import config  # noqa: E402
import names  # noqa: E402

CONFIG = '[taskgraph]\nproject = "demo"\n[sessions]\ntimezone = "UTC"\n'


class NamesCase(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = os.path.realpath(self.temp.name)
        self.git("init", "-q")
        self.git("config", "user.email", "t@t")
        self.git("config", "user.name", "t")

    def git(self, *args):
        return subprocess.run(["git", "-C", self.root, *args], capture_output=True, text=True, check=True).stdout

    def at(self, *parts):
        return os.path.join(self.root, *parts)

    def write(self, name, text="x\n"):
        os.makedirs(os.path.dirname(self.at(name)), exist_ok=True)
        with open(self.at(name), "w") as fh:
            fh.write(text)

    def read(self, name):
        with open(self.at(name)) as fh:
            return fh.read()

    def old_project(self):
        self.write(".agentic-team.toml", CONFIG)
        self.write(".claude/agentic-team/pr-manager.md")
        self.write("verify.md", "use .agentic-team-scratch/\n")
        self.write(".gitignore", ".agentic-team.local.toml\n.agentic-team/\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "start")
        self.write(".agentic-team.local.toml", '[sessions]\ntimezone = "Asia/Shanghai"\n')
        self.write(".agentic-team/standing-orders.md")

    def migrate(self, *args):
        return subprocess.run([sys.executable, os.path.join(SCRIPTS, "run.py"), "--root", self.root, "migrate", *args],
                              capture_output=True, text=True)

    def untracked(self):
        return [line[3:] for line in self.git("status", "--porcelain").splitlines() if line.startswith("??")]


class LayoutTest(NamesCase):
    def test_the_tracked_file_decides_every_name(self):
        self.assertEqual(names.layout(self.root), names.NEW)  # neither file: a new project
        self.write(".agentic-team.toml", CONFIG)
        self.assertEqual(names.layout(self.root), names.OLD)
        # a new local file of an old project keeps the old name: its .gitignore knows no other
        self.assertEqual(names.path(self.root, "local"), self.at(".agentic-team.local.toml"))
        self.write(".rkit.toml", CONFIG)
        self.assertEqual(names.layout(self.root), names.NEW)

    def test_a_file_of_the_other_layout_is_a_problem_unless_it_is_a_link(self):
        self.write(".rkit.toml", CONFIG)
        self.write(".agentic-team.local.toml", "")
        self.assertIn(".agentic-team.local.toml is there beside", " ".join(config.problems(config.load(self.root))))
        os.remove(self.at(".agentic-team.local.toml"))
        os.symlink(".rkit.toml", self.at(".agentic-team.toml"))
        self.assertEqual(config.problems(config.load(self.root)), [])

    def test_an_old_project_refuses_a_new_state_folder(self):
        self.write(".agentic-team.toml", CONFIG)
        self.write(".rkit/standing-orders.md")
        found = " ".join(config.problems(config.load(self.root)))
        self.assertIn(".rkit is there beside the layout that uses .agentic-team", found)

    def test_an_old_worktree_folder_is_kept_for_its_attempt(self):
        self.assertEqual(names.state_folder(self.root), ".rkit")
        os.mkdir(self.at(".agentic-team"))
        self.assertEqual(names.state_folder(self.root), ".agentic-team")
        os.mkdir(self.at(".rkit"))
        self.assertEqual(names.state_folder(self.root), ".rkit")


class MigrateTest(NamesCase):
    def test_migrate_moves_the_files_and_links_only_the_state_folder(self):
        self.old_project()
        out = self.migrate()
        self.assertEqual(out.returncode, 0, out.stderr)
        for name in (".rkit.toml", ".rkit.local.toml", ".rkit/standing-orders.md", ".claude/rkit/pr-manager.md"):
            self.assertTrue(os.path.isfile(self.at(name)), name)
        for name in (".agentic-team.toml", ".agentic-team.local.toml", ".claude/agentic-team"):
            self.assertFalse(os.path.lexists(self.at(name)), name)
        self.assertTrue(os.path.islink(self.at(".agentic-team")))
        self.assertEqual(self.read(".agentic-team/standing-orders.md"), "x\n")
        self.assertEqual(self.untracked(), [])
        self.assertIn("still name .agentic-team, change them by hand: .gitignore, verify.md", out.stdout)
        self.assertIn(".rkit.local.toml", self.read(".gitignore").splitlines())
        self.assertEqual(config.problems(config.load(self.root)), [])
        self.assertEqual(config.load(self.root)["sessions"]["timezone"], "Asia/Shanghai")

    def test_migrate_with_links_keeps_the_old_names_readable(self):
        self.old_project()
        out = self.migrate("--links")
        self.assertEqual(out.returncode, 0, out.stderr)
        for old in (".agentic-team.toml", ".agentic-team.local.toml", ".claude/agentic-team", ".agentic-team"):
            self.assertTrue(os.path.islink(self.at(old)), old)
        self.assertEqual(self.read(".agentic-team.toml"), CONFIG)
        self.assertEqual(self.untracked(), [])  # the local and state links are ignored, the tracked ones are staged
        self.assertEqual(config.problems(config.load(self.root)), [])

    def test_migrate_twice_and_with_a_new_file_in_the_way(self):
        self.old_project()
        self.write(".rkit.local.toml", "")
        out = self.migrate()
        self.assertEqual(out.returncode, 2)
        self.assertIn(".rkit.local.toml is there already", out.stderr)
        self.assertTrue(os.path.isfile(self.at(".agentic-team.toml")))  # nothing moved
        os.remove(self.at(".rkit.local.toml"))
        self.assertEqual(self.migrate().returncode, 0)
        again = self.migrate()
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertIn("nothing to move", again.stdout)


if __name__ == "__main__":
    unittest.main()
