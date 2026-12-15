"""A repository under review must not run code through the scripts, nor keep them busy.

The fixture repository has a commit with a `gpgsig` header, `log.showSignature=true`
and `gpg.program` pointing at a marker script. A plain `git log` runs that script;
the scripts must not.

The Markdown files of a repository are hostile input too: a line built to make a regular
expression backtrack must not stall detect.py (HostileMarkdown), and neither must the link
scan of a documents repository (HostileLinks).

Run: python -m unittest discover -s plugins/repo-healthcheck/tests
"""

import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(os.path.dirname(HERE), "skills", "repo-healthcheck", "scripts")
sys.path.insert(0, SCRIPTS)


def load(name):
    spec = importlib.util.spec_from_file_location("repo_healthcheck_safety_" + name, os.path.join(SCRIPTS, name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


detect = load("detect")
hotspots = load("hotspots")
ghfacts = load("ghfacts")


def git_env():
    env = dict(os.environ)
    env.update({"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
                "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.com",
                "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.com"})
    return env


def git(root, *args, **kwargs):
    cmd = ["git", "-c", "init.defaultBranch=main", "-c", "commit.gpgsign=false"] + list(args)
    return subprocess.run(cmd, cwd=root, env=git_env(), check=True, input=kwargs.get("input"),
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout.decode().strip()


class SignedCommitRepo(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="repo-healthcheck-safety-")
        self.outside = tempfile.mkdtemp(prefix="repo-healthcheck-safety-out-")
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.addCleanup(shutil.rmtree, self.outside, ignore_errors=True)
        self.marker = os.path.join(self.outside, "ran")
        program = os.path.join(self.outside, "gpg.sh")
        with open(program, "w") as handle:
            handle.write("#!/bin/sh\ntouch '%s'\nexit 1\n" % self.marker)
        os.chmod(program, 0o755)
        git(self.root, "init", "-q")
        with open(os.path.join(self.root, "a.py"), "w") as handle:
            handle.write("def f():\n    return 1\n")
        git(self.root, "add", "a.py")
        git(self.root, "commit", "-q", "-m", "init")
        tree = git(self.root, "rev-parse", "HEAD^{tree}")
        now = int(time.time())
        body = ("tree %s\nauthor T <t@example.com> %d +0000\ncommitter T <t@example.com> %d +0000\n"
                "gpgsig -----BEGIN PGP SIGNATURE-----\n \n iQEzBAABCAAdFiEE\n -----END PGP SIGNATURE-----\n\nsigned\n"
                % (tree, now, now))
        sha = git(self.root, "hash-object", "-t", "commit", "-w", "--stdin", input=body.encode())
        git(self.root, "update-ref", "refs/heads/main", sha)
        git(self.root, "config", "log.showSignature", "true")
        git(self.root, "config", "gpg.program", program)

    def test_the_fixture_is_dangerous_for_a_plain_git_log(self):
        subprocess.run(["git", "log", "-1"], cwd=self.root, env=git_env(),
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if not os.path.exists(self.marker):
            self.skipTest("this git does not run gpg.program for log.showSignature")
        os.remove(self.marker)

    def test_detect_does_not_run_gpg_program(self):
        detect.Detector(self.root, 10).run()
        self.assertFalse(os.path.exists(self.marker), "detect.py ran the repo's gpg.program")

    def test_hotspots_does_not_run_gpg_program(self):
        result = hotspots.analyse(self.root)
        self.assertTrue(result["history"]["available"])
        self.assertFalse(os.path.exists(self.marker), "hotspots.py ran the repo's gpg.program")

    def test_ghfacts_does_not_run_gpg_program(self):
        git(self.root, "remote", "add", "origin", "https://github.com/acme/widgets.git")
        with mock.patch.object(ghfacts.shutil, "which", return_value=None):   # never reach a real gh
            result = ghfacts.collect(self.root)
        self.assertIn("not installed", result["why"])
        self.assertFalse(os.path.exists(self.marker), "ghfacts.py ran the repo's gpg.program")


class Timed(object):
    """A repository in a temporary folder and a detect.py run with a time limit."""

    LIMIT = 2.0

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="repo-healthcheck-safety-md-")
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)

    def write(self, rel, text):
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as handle:
            handle.write(text)

    def timed(self):
        start = time.time()
        result = detect.Detector(self.root, 10).run()
        spent = time.time() - start
        self.assertLess(spent, self.LIMIT, "detect.py took %.1f s" % spent)
        return result


class HostileMarkdown(Timed, unittest.TestCase):
    """Each input took 24 s to 149 s before the scans were made linear. The limit leaves room for a slow machine."""

    def test_a_long_line_of_backticks(self):
        for name in ("AGENTS.md", "CLAUDE.md", "README.md"):
            self.write(name, "`" * 50000 + "x" * 50000 + "\n")
        self.write("docs/rules.md", ("`" * 999 + "x" * 1000 + "\n") * 500)      # every line under the length limit
        self.write(".claude/CLAUDE.md", "@../docs/rules.md\n" + "` " * 900 + "\n")
        self.assertEqual(len(self.timed()["agent_docs"]["files"]), 4)

    def test_a_heading_with_a_long_run_of_spaces(self):
        line = "# a" + " " * 3000 + "b\n"
        for name in ("AGENTS.md", "README.md"):
            self.write(name, line + ("## a" + " " * 1900 + "b #\n") * 200)
        result = self.timed()
        self.assertEqual(result["docs"]["readme"], "README.md")
        self.assertEqual(result["docs"]["headings"][1]["text"], "a" + " " * 1900 + "b")

    def test_many_distinct_pointers(self):
        self.write("adr/0001.md", "# 1\n")
        self.write("docs/notes.md", "x\n")
        self.write("AGENTS.md", "".join("`adr/a%d`\n" % i for i in range(40000)))
        self.write("CLAUDE.md", "".join("`docs/adr/a%d.md` adr/0001.md [x](adr/b%d.md)\n" % (i, i) for i in range(20000)))
        pointers = self.timed()["agent_docs"]["decisions"]["pointers"]
        self.assertEqual(len(pointers), 20)

    def test_one_megabyte_of_headings_comments_and_words(self):
        self.write("AGENTS.md", "# Tech\n" * 30000 + "<!-- a --> b <!-- c\n" * 20000 + "--> Go to a/b. " * 20000)
        self.assertEqual(self.timed()["agent_docs"]["files"][0]["path"], "AGENTS.md")


class HostileLinks(Timed, unittest.TestCase):
    """doc_links of a documents repository: the scan is one pass per line, and a target that does not
    exist costs one lookup however long its path is (it took 1.9 s for 1,200 deep paths before)."""

    MEGABYTE = 1024 * 1024

    def setUp(self):
        super().setUp()
        for number in range(5):
            self.write("notes/n%d.md" % number, "# Note\n")

    def links(self):
        links = self.timed()["doc_links"]
        self.assertEqual(links["files_scanned"], 6)
        return links

    def test_lines_of_link_openers(self):
        lines = ("](" * 999 + "\n") * 60 + ("](<" * 666 + "\n") * 60 + ("[x](" + "(" * 1990 + "\n") * 60 + \
                ("[" * 1999 + "\n") * 60
        lines += ("[" * 900 + "](x)" * 250 + "\n") * 60 + ("[a]" * 660 + "\n") * 60 + ("[a](b c)" * 240 + "\n") * 60
        self.write("a.md", lines)
        links = self.links()
        self.assertEqual((links["links_checked"], links["truncated"]), (60 * 250, True))      # 50 listed

    def test_indented_lines_and_list_markers(self):
        self.write("a.md", ("    [a](b)\n\n" * 20000) + ("- x\n\n    [a](b)\n" * 20000) + ("1" * 1900 + ". x\n") * 100)
        self.assertEqual(self.links()["links_checked"], 20000)

    def test_a_symlink_loop(self):
        """Two folders that are links to the repository itself: every a/b/a/... path is the same folder.
        5,000 such links took 30 s, and 500 with 20,000 files beside them ran out of memory, when
        each spelling of the folder was listed and kept."""
        os.symlink(".", os.path.join(self.root, "a"))
        os.symlink(".", os.path.join(self.root, "b"))
        for number in range(3000):
            self.write("x%d.txt" % number, "")
        loop = lambda n: "/".join("ab"[(n >> bit) & 1] for bit in range(40))
        self.write("a.md", "".join("[x](%s/z%d.md)\n" % (loop(n), n) for n in range(5000)) +
                   "".join("[x](%s/notes/n1.md)\n" % loop(n) for n in range(500)) +
                   "[x](%s/notes/n1.md)\n" % "/".join(["a"] * 80))
        subprocess.run(["git", "init", "-q", self.root], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       env=dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1"))
        detector = detect.Detector(self.root, 10)
        start = time.time()
        links = detector.run()["doc_links"]
        spent = time.time() - start
        self.assertLess(spent, self.LIMIT, "detect.py took %.1f s" % spent)
        self.assertEqual((links["links_checked"], links["broken_count"]), (5501, 5001))
        self.assertLessEqual(len(detector._fenced_listings), 2)         # the root and notes/, however they are spelled
        self.assertLessEqual(len(detector._link_steps), 4)

    def test_one_megabyte_of_short_lines_and_of_links(self):
        self.write("a.md", "a\n" * (self.MEGABYTE // 4) + "[a](b)\n" * (self.MEGABYTE // 14))
        links = self.links()
        self.assertEqual((links["links_checked"], links["broken_count"], links["truncated"]),
                         (self.MEGABYTE // 14, self.MEGABYTE // 14, True))

    def test_many_distinct_targets_that_do_not_exist(self):
        deep = "notes/" + "a/" * 900
        self.write("a.md", "".join("[x](no/such/%d.md)\n" % n for n in range(20000)) +
                   "".join("[x](%s%d.md)\n" % (deep, n) for n in range(200)) +
                   "".join("[r%d]: ../../../../etc/%d\n" % (n, n) for n in range(5000)))
        links = self.links()
        self.assertEqual((links["links_checked"], links["broken_count"]), (25200, 25200))

    def test_percent_escapes_and_comments(self):
        self.write("a.md", ("[x](" + "%41" * 600 + ")\n") * 300 + "<!-- a --> [b](c) <!-- c\n" * 15000)
        self.assertEqual(self.links()["links_checked"], 15300)                 # each comment closes on the next line


if __name__ == "__main__":
    unittest.main()
