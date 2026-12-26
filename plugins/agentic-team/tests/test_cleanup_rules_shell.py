"""Contract tests of CleanupShell (scripts/cleanup.py): each method with git or file work of its own, on a small real
repository. The shape of what a method returns is the one that cleanup_rules' Protocol declares, which the cases of
test_cleanup_rules.py script. No test starts Taskgraph, a session, Docker or a code host.
Run: "$PY" plugins/agentic-team/tests/run_parallel.py (all tests, in parallel)"""

import json
import os
import subprocess
import time
import unittest
import unittest.mock

from test_request_shell import BRANCH, ShellCase  # first: it puts scripts/ on the path

import cleanup  # noqa: E402
import cleanup_rules as rules  # noqa: E402


class CleanupShellCase(ShellCase):
    def setUp(self):
        super().setUp()
        self.shell = cleanup.CleanupShell(self.run_, self.task)

    def file(self, *parts, text="x"):
        path = os.path.join(*parts)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            fh.write(text)
        return path


class CommitTest(CleanupShellCase):
    def test_a_commit_is_merged_as_an_ancestor_or_as_the_same_patch(self):
        work = self.on_branch(self.base, "a", "a\n")
        self.assertIs(self.shell.is_merged(self.base), True)
        self.assertIs(self.shell.is_merged(work), False)
        self.advance()
        self.git("cherry-pick", work)
        self.git("push", "-q", "origin", "main")
        self.assertIs(self.shell.is_merged(work), True)

    def test_the_merged_target_is_the_pushed_head_before_the_fetched_branch(self):
        self.assertEqual(self.shell.merged_target(), "refs/remotes/origin/main")
        self.task["meta"]["pushed"] = self.base
        self.assertEqual(self.shell.merged_target(), self.base)
        self.task["meta"].update(pushed="0" * 40, target="none")
        self.assertIsNone(self.shell.merged_target())

    def test_the_same_change_against_a_target(self):
        old = self.on_branch(self.base, "a", "a\n", "old")
        main = self.advance()
        new = self.on_branch(main, "a", "a\n", "new")
        other = self.on_branch(main, "a", "b\n", "another")
        self.assertIs(self.shell.same_change(old, new, "refs/heads/main"), True)
        self.assertIs(self.shell.same_change(old, other, "refs/heads/main"), False)

    def test_the_branches_that_hold_a_commit_and_the_delete_of_one(self):
        work = self.on_branch(self.base, "a", "a\n", "side")
        self.assertEqual(self.shell.branches_with(self.base), ["main", "side"])
        self.assertEqual(self.shell.branches_with(work), ["side"])
        self.assertEqual(self.shell.branches_with("0" * 40), [])
        self.assertEqual(self.shell.delete_branch("side").code, 0)
        self.assertEqual(self.shell.branches_with(self.base), ["main"])
        refused = self.shell.delete_branch("main")
        self.assertNotEqual(refused.code, 0)
        self.assertIn("main", refused.err)


class FolderTest(CleanupShellCase):
    def test_the_folders_of_the_task(self):
        self.assertEqual((self.shell.folder_names(), self.shell.folders(), self.shell.has_task_folder()), ([], [], False))
        self.worktree()
        wt_dir = os.path.dirname(self.wt)
        os.makedirs(os.path.join(wt_dir, "verify-1-1"))
        os.makedirs(os.path.join(wt_dir, "task-10"))
        self.file(wt_dir, "verify-1-2")
        self.assertEqual(self.shell.folder_names(), ["task-1", "verify-1-1", "verify-1-2"])
        self.assertEqual(self.shell.folders(), ["task-1", "verify-1-1"])
        self.assertIs(self.shell.has_task_folder(), True)
        self.assertEqual(self.shell.folder_path("task-1"), self.wt)

    def test_a_registered_worktree_with_its_head_its_state_and_its_lock(self):
        self.worktree()
        head = self.commit("a", "a\n", self.wt)
        self.assertIs(self.shell.is_registered(self.wt), True)
        self.assertIs(self.shell.is_registered(os.path.dirname(self.wt)), False)
        self.assertEqual((self.shell.folder_head(self.wt), self.shell.folder_state(self.wt)), (head, (None, [])))
        self.file(self.wt, "new")
        self.assertEqual(self.shell.folder_state(self.wt), ("uncommitted changes (?? new)", []))
        self.assertIsNone(self.shell.lock_of(self.wt))
        self.git("worktree", "lock", "--reason", "keep me", self.wt)
        self.assertEqual(self.shell.lock_of(self.wt), "keep me")
        self.git("worktree", "unlock", self.wt)
        self.git("worktree", "lock", self.wt)
        self.assertEqual(self.shell.lock_of(self.wt), "")

    def test_the_list_of_worktrees_is_read_again_after_forget_reads(self):
        self.assertIs(self.shell.is_registered(self.wt), False)
        self.worktree()
        self.assertIs(self.shell.is_registered(self.wt), False)
        self.run_._sessions = []
        self.shell.forget_reads()
        self.assertIs(self.shell.is_registered(self.wt), True)
        self.assertIsNone(self.run_._sessions)
        self.run_._sessions = []
        self.shell.forget_sessions()
        self.assertIsNone(self.run_._sessions)
        self.assertIsNotNone(self.run_._worktrees)

    def test_a_worktree_goes_unless_git_refuses(self):
        self.worktree()
        self.file(self.wt, "new")
        self.assertIn("git worktree remove said: ", self.shell.remove_worktree(self.wt))
        self.assertIs(self.shell.folder_exists(self.wt), True)
        os.remove(os.path.join(self.wt, "new"))
        self.assertIsNone(self.shell.remove_worktree(self.wt))
        self.assertIs(self.shell.folder_exists(self.wt), False)
        self.assertIn(BRANCH, self.git("branch"))

    def test_the_base_worktree_inside_a_folder_goes(self):
        self.worktree()
        base = os.path.join(self.wt, ".agentic-team-scratch", "base")
        self.git("worktree", "add", "-q", "--detach", base, self.base)
        self.assertIsNone(self.shell.drop_folder_base(self.wt))
        self.assertFalse(os.path.exists(base))
        self.assertNotIn(base, self.git("worktree", "list"))
        self.assertTrue(os.path.isdir(self.wt))

    def test_a_place_inside_a_folder(self):
        inner = os.path.dirname(self.file(self.root, "x", "y", "f"))
        folder = os.path.dirname(inner)
        link = os.path.join(self.root, "link")
        os.symlink(inner, link)
        for place, found in ((folder, True), (inner, True), (link, True), (folder + "2", False), (self.root, False), ("", False)):
            self.assertIs(self.shell.is_inside(place, folder), found, place)
        self.assertEqual([self.shell.place_in(p, folder) for p in (folder, inner, link)], [".", "y", "y"])


class ProgramTest(CleanupShellCase):
    def test_a_session_row_goes_with_claude_rm(self):
        said = subprocess.CompletedProcess([], 1, "out", "err")
        with unittest.mock.patch.object(self.run_, "claude", return_value=said) as claude:
            self.assertEqual(self.shell.remove_session("s1"), rules.Answer(1, "out", "err"))
            self.shell.remove_session("s1", discard="abc@wt")
        self.assertEqual(claude.call_args_list, [unittest.mock.call("rm", "s1", check=False),
                                                 unittest.mock.call("rm", "s1", "--discard-unpushed", "abc@wt", check=False)])

    def docker(self, *said):
        self.run_._docker = None
        with (unittest.mock.patch.object(cleanup.shutil, "which", return_value="docker"),
              unittest.mock.patch.object(cleanup, "docker_call", side_effect=said) as call):
            return self.shell.containers(), self.shell.containers(), [c.args for c in call.call_args_list]

    def test_docker_is_asked_once(self):
        ps, inspect = ("ps", "-a", "-q", "--no-trunc"), ("inspect", "c1", "c2")
        listed = subprocess.CompletedProcess([], 0, "c1\nc2\n", "")
        data = json.dumps([{"Name": "/pg", "State": {"Status": "running"}, "Mounts": [{"Source": "/a"}]}])
        places = [rules.Container("pg", "running", "/a", "mount")]
        self.assertEqual(self.docker(listed, subprocess.CompletedProcess([], 1, data, "gone")), (places, places, [ps, inspect]))
        self.assertEqual(self.docker(listed, "timed out"), ("timed out", "timed out", [ps, inspect]))
        self.assertEqual(self.docker("timed out"), ("timed out", "timed out", [ps]))
        self.assertEqual(self.docker(subprocess.CompletedProcess([], 1, "", "boom")), ("docker ps: boom", "docker ps: boom", [ps]))
        self.assertEqual(self.docker(subprocess.CompletedProcess([], 0, "", "")), ([], [], [ps]))

    def test_docker_is_asked_again_after_a_while(self):
        self.run_._docker = None
        with (unittest.mock.patch.object(cleanup, "docker_read", side_effect=["old", "new"]),
              unittest.mock.patch.object(cleanup.time, "monotonic", side_effect=[0, cleanup.DOCKER_FRESH, cleanup.DOCKER_FRESH + 1, 11])):
            self.assertEqual([self.shell.containers() for _ in range(3)], ["old", "old", "new"])

    def test_without_docker_there_is_no_answer(self):
        with unittest.mock.patch.object(cleanup.shutil, "which", return_value=None):
            self.assertIsNone(self.shell.containers())


class RunFilesTest(CleanupShellCase):
    def scratch(self, *parts):
        return os.path.join(self.run_.run_dir, "scratch", *parts)

    def test_the_scratch_folders_of_the_task_are_real_folders(self):
        self.assertEqual(self.shell.scratch_folders(), [])
        for name in ("verify-1-2", "verify-1-1", "verify-2-1", "other"):
            os.makedirs(self.scratch(name))
        self.file(self.scratch("verify-1-3"))
        os.symlink(self.scratch("other"), self.scratch("verify-1-4"))
        self.assertEqual(self.shell.scratch_folders(), ["verify-1-1", "verify-1-2"])
        self.assertEqual(cleanup.scratch_folders(self.run_), ["verify-1-1", "verify-1-2", "verify-2-1"])

    def test_a_scratch_folder_is_measured_archived_and_deleted(self):
        name = "verify-1-1"
        self.file(self.scratch(name, "a.log"), text="four")
        self.file(self.scratch(name, "sub", "base", "b.json"), text="{}")
        self.file(self.scratch(name, "c.bin"))
        self.file(self.scratch(name, "base", "d.log"))
        outside = self.file(self.root, "outside.log")
        os.symlink(outside, self.scratch(name, "link.log"))
        self.assertGreaterEqual(self.shell.scratch_size(name), 8)
        self.assertEqual(self.shell.archive_scratch(name), 2)
        archive = os.path.join(self.run_.run_dir, "archive", "scratch", name)
        found = sorted(os.path.relpath(os.path.join(d, f), archive) for d, _, files in os.walk(archive) for f in files)
        self.assertEqual(found, ["a.log", os.path.join("sub", "base", "b.json")])
        self.assertIsNone(self.shell.drop_scratch_base(name))
        self.assertFalse(os.path.exists(self.scratch(name, "base")))
        os.chmod(self.scratch(name, "sub"), 0o500)
        self.assertIsNone(self.shell.delete_scratch(name))
        self.assertFalse(os.path.exists(self.scratch(name)))
        self.assertTrue(os.path.exists(outside))
        with self.assertRaises(OSError):
            self.shell.scratch_size(name)

    def test_the_proof_folders_of_the_task(self):
        proof = os.path.join(self.run_.run_dir, "proof")
        self.assertEqual(self.shell.proof_folders(), [])
        for name in ("task-1-1", "task-1-2", "task-11-1"):
            self.file(proof, name, "a.png")
        os.symlink(os.path.join(proof, "task-11-1"), os.path.join(proof, "task-1-3"))
        self.assertEqual(self.shell.proof_folders(), ["task-1-1", "task-1-2"])
        self.assertIsNone(self.shell.remove_proof(["task-1-1", "gone", "task-1-2"]))
        self.assertEqual(sorted(os.listdir(proof)), ["task-1-3", "task-11-1"])

    def test_a_sweep_notes_its_time_unless_nothing_may_be_written(self):
        mark = os.path.join(self.run_.run_dir, cleanup.LAST_SWEEP)
        self.run_.dry_run = True
        self.assertIs(cleanup.sweep_due(self.run_), True)
        self.assertFalse(os.path.exists(mark))
        self.run_.dry_run = False
        self.assertIs(cleanup.sweep_due(self.run_), True)
        self.assertIs(cleanup.sweep_due(self.run_), False)
        old = time.time() - rules.SWEEP_SECONDS - 5
        os.utime(mark, (old, old))
        self.assertIs(cleanup.sweep_due(self.run_), True)
        self.assertGreater(os.stat(mark).st_mtime, old)


if __name__ == "__main__":
    unittest.main()
