"""Tests for the contention signal: hotspots.py (git history), its gaps in score.py and the report section.

Fixture git repositories are built in temporary directories with scripted, dated commits.

Run: python -m unittest discover -s plugins/repo-healthcheck/tests
"""

import datetime
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(os.path.dirname(HERE), "skills", "repo-healthcheck", "scripts")
sys.path.insert(0, SCRIPTS)


def load(name):
    spec = importlib.util.spec_from_file_location("contention_test_" + name, os.path.join(SCRIPTS, name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


detect = load("detect")
hotspots = load("hotspots")
score = load("score")
render = load("render")

NOW = datetime.date(2026, 11, 10)


def git_env(days_ago=0):
    when = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=days_ago)
    stamp = when.strftime("%Y-%m-%dT%H:%M:%S +0000")
    env = dict(os.environ)
    env.update({"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
                "GIT_AUTHOR_NAME": "T", "GIT_AUTHOR_EMAIL": "t@example.com",
                "GIT_COMMITTER_NAME": "T", "GIT_COMMITTER_EMAIL": "t@example.com",
                "GIT_AUTHOR_DATE": stamp, "GIT_COMMITTER_DATE": stamp})
    return env


class Repo(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="contention-")
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.git("init", "-q")
        self.commit({"seed.txt": "x\n"}, days_ago=300)       # the root commit is never a change

    def git(self, *args, **kwargs):
        cmd = ["git", "-c", "init.defaultBranch=main", "-c", "commit.gpgsign=false"] + list(args)
        return subprocess.run(cmd, cwd=self.root, env=git_env(kwargs.get("days_ago", 0)), check=True,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout.decode().strip()

    def write(self, rel, text):
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as handle:
            handle.write(text)

    def commit(self, files, days_ago=1):
        for rel, text in files.items():
            self.write(rel, text)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "c", days_ago=days_ago)

    def fillers(self, count, extra=None, days_ago=1):
        """count commits; commit i writes its own filler file and extra(i), a dict of path -> text or None."""
        for i in range(count):
            files = {"filler/f%d.txt" % i: "x\n"}
            files.update((extra(i) if extra else None) or {})
            self.commit(files, days_ago)

    def contention(self, days=90):
        return hotspots.analyse(self.root, contention_days=days)["contention"]

    def listed(self, days=90):
        return {f["path"]: f for f in self.contention(days)["files"]}


class Window(Repo):
    def test_fewer_than_20_changes_gives_no_files_and_a_note(self):
        self.fillers(19, lambda i: {"a.txt": "%d\n" % i})
        found = self.contention()
        self.assertEqual((found["changes"], found["files"], found["min_changes"]), (19, [], 20))
        self.assertIn("19 changes", found["note"])
        self.assertIn("20", found["note"])

    def test_20_changes_are_enough(self):
        self.fillers(20, lambda i: {"a.txt": "%d\n" % i})
        found = self.contention()
        self.assertEqual(found["changes"], 20)
        self.assertNotIn("note", found)
        self.assertEqual([(f["path"], f["changes"], f["share"]) for f in found["files"]], [("a.txt", 20, 1.0)])

    def test_the_share_boundary_of_a_tenth(self):
        self.fillers(20, lambda i: {"a.txt": "%d\n" % i} if i < 2 else {"b.txt": "%d\n" % i} if i < 3 else None)
        listed = self.listed()
        self.assertEqual(listed["a.txt"]["share"], 0.1)
        self.assertNotIn("b.txt", listed)

    def test_the_share_just_under_a_tenth_is_not_listed(self):
        self.fillers(21, lambda i: {"a.txt": "%d\n" % i} if i < 2 else None)
        self.assertNotIn("a.txt", self.listed())

    def test_commits_older_than_the_window_do_not_count(self):
        self.fillers(5, lambda i: {"a.txt": "old %d\n" % i}, days_ago=200)
        self.fillers(20, lambda i: {"a.txt": "new %d\n" % i}, days_ago=10)
        self.assertEqual(self.contention(90)["changes"], 20)
        self.assertEqual(self.contention(250)["changes"], 25)

    def test_the_window_ends_at_the_head_commit_not_at_the_clock(self):
        self.fillers(20, lambda i: {"a.txt": "%d\n" % i}, days_ago=400)
        self.assertEqual(self.contention(5)["changes"], 20)

    def test_a_bulk_commit_of_more_than_50_files_is_skipped(self):
        self.fillers(19, lambda i: {"a.txt": "%d\n" % i})
        self.commit({"bulk/f%d.txt" % n: "x\n" for n in range(51)})
        found = self.contention()
        self.assertEqual((found["changes"], found["files"]), (19, []))

    def test_a_commit_of_exactly_50_files_counts(self):
        self.fillers(19, lambda i: {"a.txt": "%d\n" % i})
        self.commit({"bulk/f%d.txt" % n: "x\n" for n in range(50)})
        self.assertEqual(self.contention()["changes"], 20)

    def test_a_bulk_commit_adds_nothing_to_a_files_count(self):
        self.fillers(20, lambda i: {"a.txt": "%d\n" % i})
        files = {"bulk/f%d.txt" % n: "x\n" for n in range(60)}
        files["a.txt"] = "bulk\n"
        self.commit(files)
        self.assertEqual(self.listed()["a.txt"]["changes"], 20)

    def test_only_tracked_files_are_listed(self):
        self.fillers(20, lambda i: {"gone.txt": "%d\n" % i} if i < 19 else {"a.txt": "x\n"})
        self.git("rm", "-q", "gone.txt")
        self.git("commit", "-q", "-m", "rm")
        self.assertNotIn("gone.txt", self.listed())

    def test_a_folder_that_is_not_a_repository_has_a_note(self):
        other = tempfile.mkdtemp(prefix="contention-plain-")
        self.addCleanup(shutil.rmtree, other, ignore_errors=True)
        found = hotspots.analyse(other)["contention"]
        self.assertEqual((found["changes"], found["files"], found["note"]), (0, [], "not a git repository"))

    def test_at_most_15_files_are_listed_most_changed_first_then_by_path(self):
        def extra(i):
            files = {"c%02d.txt" % n: "%d\n" % i for n in range(17)}
            files["a.txt"] = "%d\n" % i
            return files if i > 0 else dict(files, **{"z.txt": "0\n"})
        self.fillers(20, extra)
        paths = [f["path"] for f in self.contention()["files"]]
        self.assertEqual(len(paths), 15)
        self.assertEqual(paths, sorted(paths))
        self.fillers(1, lambda i: {"c05.txt": "again\n"})
        again = self.contention()["files"]
        self.assertEqual(again[0]["path"], "c05.txt")

    def test_a_folder_inside_a_repository_reports_paths_relative_to_it(self):
        self.fillers(20, lambda i: {"app/a.txt": "%d\n" % i, "other.txt": "%d\n" % i})
        found = hotspots.analyse(os.path.join(self.root, "app"), contention_days=90)["contention"]
        self.assertEqual([f["path"] for f in found["files"]], ["a.txt"])
        self.assertEqual(found["changes"], 20)

    def test_the_same_history_gives_the_same_bytes(self):
        self.fillers(22, lambda i: {"a.txt": "%d\n" % i, "CHANGELOG.md": "line\n" * (i + 1)})
        first = json.dumps(hotspots.analyse(self.root), sort_keys=True)
        self.assertEqual(first, json.dumps(hotspots.analyse(self.root), sort_keys=True))

    def test_the_command_line_takes_the_window(self):
        self.fillers(20, lambda i: {"a.txt": "%d\n" % i}, days_ago=30)
        script = os.path.join(SCRIPTS, "hotspots.py")
        for days, expected in ((90, 20), (10, 20)):
            out = subprocess.run([sys.executable, script, self.root, "--contention-days", str(days)],
                                 stdout=subprocess.PIPE, check=True).stdout
            self.assertEqual(json.loads(out)["contention"]["changes"], expected)


class MergeCommits(Repo):
    def test_a_merge_commit_is_one_change_and_shows_its_diff_against_the_first_parent(self):
        self.fillers(16, lambda i: {"a.txt": "%d\n" % i})
        for n in range(2):
            self.git("checkout", "-q", "-b", "feat%d" % n)
            for k in range(3):
                self.commit({"b.txt": "%d %d\n" % (n, k), "side%d_%d.txt" % (n, k): "x\n"})
            self.git("checkout", "-q", "main")
            self.commit({"main%d.txt" % n: "x\n"})
            self.git("merge", "--no-ff", "-q", "-m", "merge", "feat%d" % n)
        found = self.contention()
        self.assertEqual(found["changes"], 16 + 2 * 2)
        listed = {f["path"]: f["changes"] for f in found["files"]}
        self.assertEqual(listed["b.txt"], 2)
        self.assertNotIn("side0_0.txt", listed)


class Kinds(Repo):
    def kinds(self, days=90):
        return {path: f["kind"] for path, f in self.listed(days).items()}

    def lines(self, count, first="x = 0"):
        return first + "\n" + "".join("y%d = %d\n" % (n, n) for n in range(count - 1))

    def test_every_kind(self):
        def extra(i):
            return {
                "package.json": '{\n  "name": "x",\n  "version": "1.0.%d"\n}\n' % i,
                "CHANGELOG.md": "".join("- entry %d\n" % n for n in range(i + 1)),
                "package-lock.json": '{\n  "resolved": "https://x/%d"\n}\n' % i,
                "schema.txt": "@generated\ncounter %d\n" % i,
                "routes.py": "n = %d\n" % i,
                "settings.toml": "n = %d\n" % i,
                "big.py": self.lines(1000, "x = %d" % i),
                "almost.py": self.lines(999, "x = %d" % i),
                "guide.md": "text %d\n" % i,
                "notes.txt": "text %d\n" % i,
                "data.json": '{"n": %d}\n' % i,
            }
        self.fillers(22, extra)
        self.assertEqual(self.kinds(), {
            "package.json": "version", "CHANGELOG.md": "changelog", "package-lock.json": "lockfile",
            "schema.txt": "generated", "routes.py": "registry", "settings.toml": "registry",
            "big.py": "large_module", "almost.py": "other", "guide.md": "docs", "notes.txt": "other",
            "data.json": "registry"})

    def test_the_order_between_kinds(self):
        def extra(i):
            return {
                "CHANGES.json": '{\n  "version": "1.0.%d"\n}\n' % i,
                "CHANGELOG.json": '{"n": %d}\n' % i,
                "data.generated.json": '{"n": %d}\n' % i,
                "events.md": "text %d\n" % i,
                "index.ts": self.lines(1000, "x = %d" % i),
                "package-lock.json": '{\n  "version": "1.0.%d"\n}\n' % i,
                "uv.lock": "n = %d\n" % i,
                "mod.rs": "// %d\n" % i,
                "VERSION": "1.0.%d\n" % i,
            }
        self.fillers(22, extra)
        self.assertEqual(self.kinds(), {
            "CHANGES.json": "version",            # version beats changelog and registry
            "CHANGELOG.json": "changelog",        # changelog beats registry
            "data.generated.json": "generated",   # generated beats registry
            "events.md": "registry",              # registry beats docs
            "index.ts": "registry",               # registry beats large_module
            "package-lock.json": "version",       # version beats lockfile
            "uv.lock": "lockfile",
            "mod.rs": "registry",
            "VERSION": "version"})

    def test_a_linguist_generated_attribute_makes_a_file_generated(self):
        self.commit({".gitattributes": "dist/bundle.txt linguist-generated\n"})
        self.fillers(22, lambda i: {"dist/bundle.txt": "n %d\n" % i, "plain.txt": "n %d\n" % i})
        kinds = self.kinds()
        self.assertEqual((kinds["dist/bundle.txt"], kinds["plain.txt"]), ("generated", "other"))

    def test_a_test_file_of_1000_lines_is_a_large_module(self):
        self.fillers(22, lambda i: {"tests/test_big.py": self.lines(1000, "x = %d" % i),
                                    "tests/test_small.py": self.lines(999, "x = %d" % i)})
        kinds = self.kinds()
        self.assertEqual((kinds["tests/test_big.py"], kinds["tests/test_small.py"]), ("large_module", "other"))

    def test_ci_github_and_tool_config_files_are_other_not_registry(self):
        def extra(i):
            body = '{"n": %d}\n' % i
            return {".github/labeler.yml": "n: %d\n" % i, ".github/workflows/ci.yml": "n: %d\n" % i,
                    ".gitlab-ci.yml": "n: %d\n" % i, ".eslintrc.json": body, "tsconfig.json": body,
                    "vite.config.json": body, ".pre-commit-config.yaml": "n: %d\n" % i, "data.json": body}
        self.fillers(22, extra)
        kinds = self.kinds()
        self.assertEqual(kinds.pop("data.json"), "registry")
        self.assertEqual(set(kinds.values()), {"other"})
        self.assertEqual(len(kinds), 7)

    def test_a_dunder_version_needs_a_quoted_literal(self):
        self.fillers(22, lambda i: {"a.py": "__version__ = get_version(%d)\n" % i, "b.py": '__version__ = "1.%d"\n' % i})
        listed = self.listed()
        self.assertEqual((listed["a.py"]["version_only_share"], listed["b.py"]["version_only_share"]), (0.0, 1.0))

    def test_the_root_commit_is_not_a_change(self):
        self.fillers(19, lambda i: {"a.txt": "%d\n" % i})
        self.assertEqual(self.contention()["changes"], 19)

    def test_a_shallow_clone_with_little_history_says_so(self):
        self.fillers(12, lambda i: {"a.txt": "%d\n" % i})
        clone = tempfile.mkdtemp(prefix="contention-clone-")
        self.addCleanup(shutil.rmtree, clone, ignore_errors=True)
        subprocess.run(["git", "clone", "-q", "--depth", "5", "file://" + self.root, clone], check=True,
                       env=git_env(), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        note = hotspots.analyse(clone)["contention"]["note"]
        self.assertIn("shallow", note)
        self.assertNotIn("shallow", self.contention()["note"])

    def test_version_share_boundary_of_0_6(self):
        def extra(i):
            return {
                "a.toml": 'version = "1.0.%d"\nname = "n%d"\n' % (i, min(i, 7)),
                "b.toml": 'version = "1.0.%d"\nname = "n%d"\n' % (i, min(i, 8)),
            }
        self.fillers(20, extra)
        listed = self.listed()
        self.assertEqual((listed["a.toml"]["version_only_share"], listed["a.toml"]["kind"]), (0.6, "version"))
        self.assertEqual((listed["b.toml"]["version_only_share"], listed["b.toml"]["kind"]), (0.55, "registry"))

    def test_each_version_line_form(self):
        forms = {
            "a.json": '{\n  "version": "1.0.%d",\n  "n": 1\n}\n',
            "b.toml": 'version = "1.0.%d"\n',
            "c.py": '__version__ = "1.0.%d"\n',
            "d.xml": "<project>\n  <version>1.0.%d</version>\n</project>\n",
            "e.cfg": "x = 1\n",
        }
        def extra(i):
            return {name: (text % i if "%d" in text else text) for name, text in forms.items()}
        self.fillers(20, extra)
        listed = self.listed()
        for name in ("a.json", "b.toml", "c.py", "d.xml"):
            self.assertGreaterEqual(listed[name]["version_only_share"], 0.9, name)
        self.assertNotIn("e.cfg", listed)

    def test_additive_share_and_union_merge(self):
        self.commit({".gitattributes": "merged.txt merge=union\nglob_*.txt merge=union\nplain.txt merge=text\n"})
        def extra(i):
            changing = "".join("%d\n" % n for n in range(10)) + "last %d\n" % i
            appended = "".join("line %d\n" % n for n in range(i + 1))
            return {"data.txt": appended if i < 10 else changing, "merged.txt": appended, "glob_a.txt": appended,
                    "plain.txt": appended}
        self.fillers(20, extra)
        listed = self.listed()
        self.assertEqual(listed["data.txt"]["additive_share"], 0.5 + 0.0)
        self.assertEqual((listed["merged.txt"]["additive_share"], listed["merged.txt"]["union_merge"]), (1.0, True))
        self.assertTrue(listed["glob_a.txt"]["union_merge"])
        self.assertFalse(listed["plain.txt"]["union_merge"])
        self.assertFalse(listed["data.txt"]["union_merge"])


# --------------------------------------------------------------------------
# score.py: the gaps and the signal
# --------------------------------------------------------------------------

CATEGORIES = [c for c in detect.CATEGORIES if c != "hooks"]


def detect_json():
    sub = {"path": ".", "manifest": None, "manifests": [], "languages": ["python"],
           "stats": {"python": {"files": 3, "loc": 5000, "test_files": 1, "test_loc": 10}},
           "categories": {c: [] for c in CATEGORIES}, "dependencies": {"direct": 1, "dev": 0, "files": []},
           "workspace": None, "members": [], "publishable": None,
           "test_suites": [{"path": ".", "language": "python", "files": 1, "loc": 10}]}
    return {"repo": "/r", "commit": "abc", "default_branch": "main", "languages": {}, "subprojects": [sub],
            "shared": [], "precommit": {"tools": []}, "strictness": [], "coverage_thresholds": [],
            "suppressions": {}, "architecture_docs": [],
            "ci": {"files": [], "locked_installs": []},
            "setup": {"lockfiles": [], "toolchain_pins": [], "task_runners": [], "devcontainer": [],
                      "dockerfiles": [], "compose": [], "update_bots": [], "requirements_files": []},
            "docs": {"readme": "README.md", "headings": [], "commands": [], "install": {"found": True},
                     "run": {"found": True}, "test": {"found": True}, "contributing": None}}


def entry(path, changes, kind, total=100, additive=0.0, version=0.0, union=False):
    return {"path": path, "changes": changes, "share": round(changes / float(total), 3), "kind": kind,
            "additive_share": additive, "version_only_share": version, "union_merge": union}


def hot(files, total=100, cochange=None):
    return {"files": [], "active_authors_12m": 3, "cochange": cochange or [],
            "contention": {"window_days": 90, "changes": total, "min_changes": 20, "files": files}}


def build(files, total=100, **kw):
    return score.build(detect_json(), hot(files, total, **kw), None, None, now=NOW)


def contention_gaps(result):
    return {g["id"]: g for g in result["gaps"] if g["dimension"] == "contention"}


class Gaps(unittest.TestCase):
    def test_a_gap_needs_a_share_of_0_30(self):
        self.assertEqual(list(contention_gaps(build([entry("v.json", 30, "version")]))),
                         ["contention:.:version:v.json"])
        self.assertEqual(contention_gaps(build([entry("v.json", 29, "version")])), {})

    def test_the_share_is_compared_on_whole_numbers(self):
        # 2999 of 10000 rounds to 0.3 but is under it
        self.assertEqual(contention_gaps(build([entry("v.json", 2999, "version", 10000)], 10000)), {})
        self.assertEqual(len(contention_gaps(build([entry("v.json", 3000, "version", 10000)], 10000))), 1)

    def test_a_gap_needs_10_changes(self):
        self.assertEqual(len(contention_gaps(build([entry("v.json", 10, "version", 20)], 20))), 1)
        self.assertEqual(contention_gaps(build([entry("v.json", 9, "version", 20)], 20)), {})

    def test_the_weight_doubles_at_a_share_of_0_6(self):
        high = contention_gaps(build([entry("v.json", 60, "version")]))["contention:.:version:v.json"]
        low = contention_gaps(build([entry("v.json", 59, "version")]))["contention:.:version:v.json"]
        self.assertEqual((high["priority"], low["priority"]), (10.0, 5.0))
        self.assertTrue(high["layer"] == low["layer"] == 1)

    def test_the_effort_factors_by_kind(self):
        priorities = {}
        for kind in ("version", "changelog", "registry", "generated", "docs", "large_module"):
            gap = list(contention_gaps(build([entry("f.x", 40, kind)])).values())[0]
            priorities[kind] = (gap["priority"], gap["effort"])
        self.assertEqual(priorities, {"version": (5.0, "add"), "changelog": (5.0, "add"), "registry": (5.0, "add"),
                                      "generated": (5.0, "add"), "docs": (5.0, "add"), "large_module": (3.5, "large")})

    def test_a_lockfile_and_other_give_no_gap(self):
        self.assertEqual(contention_gaps(build([entry("uv.lock", 90, "lockfile"), entry("n.txt", 90, "other")])), {})

    def test_each_kind_gives_its_advice(self):
        said = {"version": "bump versions when releasing", "changelog": "one fragment file per change",
                "registry": "let the code find its entries", "generated": "generate the file in CI",
                "large_module": "split the file along its co-change clusters",
                "docs": "split the file per area"}
        for kind, words in said.items():
            gap = list(contention_gaps(build([entry("f.x", 40, kind)])).values())[0]
            self.assertIn(words, gap["what"], kind)
            self.assertIn("f.x", gap["what"])

    def test_a_large_module_names_its_co_change_pairs(self):
        pairs = [{"a": "big.py", "b": "util.py", "commits": 7, "ratio": 0.5},
                 {"a": "api.py", "b": "big.py", "commits": 9, "ratio": 0.6},
                 {"a": "x.py", "b": "y.py", "commits": 30, "ratio": 0.9}]
        gap = list(contention_gaps(build([entry("big.py", 40, "large_module")], cochange=pairs)).values())[0]
        self.assertIn("api.py: 9 commits, util.py: 7 commits", gap["what"])
        self.assertNotIn("x.py", gap["what"])

    def test_additive_files_get_the_union_advice_and_an_enforce_effort(self):
        gap = list(contention_gaps(build([entry("c.md", 40, "changelog", additive=0.8)])).values())[0]
        self.assertIn("`merge=union` in .gitattributes removes most conflicts until the file is split.", gap["what"])
        self.assertEqual((gap["effort"], gap["priority"]), ("enforce", 7.5))

    def test_structured_files_never_get_the_union_advice(self):
        for name in ("data.json", "x.yaml", "x.yml", "x.toml", "x.xml"):
            gap = list(contention_gaps(build([entry(name, 40, "registry", additive=1.0)])).values())[0]
            self.assertNotIn("merge=union", gap["what"], name)
            self.assertEqual(gap["effort"], "add", name)
        gap = list(contention_gaps(build([entry("notes.txt", 40, "docs", additive=1.0)])).values())[0]
        self.assertIn("merge=union", gap["what"])

    def test_a_large_test_file_gets_a_gap(self):
        gap = list(contention_gaps(build([entry("tests/test_big.py", 40, "large_module")])).values())[0]
        self.assertIn("tests/test_big.py", gap["what"])

    def test_the_union_advice_boundary_is_0_8(self):
        gap = list(contention_gaps(build([entry("c.md", 40, "changelog", additive=0.79)])).values())[0]
        self.assertNotIn("merge=union", gap["what"])
        self.assertEqual(gap["effort"], "add")

    def test_union_merge_already_set_stops_the_union_advice(self):
        gap = list(contention_gaps(build([entry("c.md", 40, "changelog", additive=1.0, union=True)])).values())[0]
        self.assertNotIn("merge=union", gap["what"])
        self.assertEqual(gap["effort"], "add")

    def test_a_generated_file_gets_no_union_advice(self):
        gap = list(contention_gaps(build([entry("g.txt", 40, "generated", additive=1.0)])).values())[0]
        self.assertNotIn("merge=union", gap["what"])
        self.assertEqual(gap["effort"], "add")

    def test_a_large_module_that_only_grows_gets_the_union_advice(self):
        gap = list(contention_gaps(build([entry("big.py", 40, "large_module", additive=0.9)])).values())[0]
        self.assertIn("merge=union", gap["what"])
        self.assertEqual(gap["effort"], "enforce")

    def test_a_long_path_ends_in_a_hash_in_the_gap_id(self):
        path = "a/" * 40 + "v.json"
        (gap_id,) = contention_gaps(build([entry(path, 40, "version")]))
        self.assertEqual(gap_id, "contention:.:version:" + score.target_slug(path))
        self.assertLessEqual(len(score.target_slug(path)), 60)

    def test_the_signal_is_copied_to_the_score(self):
        result = build([entry("v.json", 40, "version", version=0.9), entry("n.txt", 20, "other")])
        signal = result["contention"]
        self.assertEqual((signal["available"], signal["changes"], signal["window_days"], signal["layer"]),
                         (True, 100, 90, 1))
        self.assertEqual([(f["path"], f["share"], f["kind"], f["changes"]) for f in signal["files"]],
                         [("v.json", 0.4, "version", 40), ("n.txt", 0.2, "other", 20)])

    def test_a_hotspots_file_without_the_signal_gives_no_gap(self):
        result = score.build(detect_json(), {"files": [], "active_authors_12m": 3}, None, None, now=NOW)
        self.assertEqual(result["contention"]["available"], False)
        self.assertEqual(contention_gaps(result), {})

    def test_too_little_history_gives_a_signal_with_a_note_and_no_gap(self):
        data = hot([])
        data["contention"].update(changes=5, note="5 changes in the last 90 days; 20 are needed")
        result = score.build(detect_json(), data, None, None, now=NOW)
        self.assertEqual((result["contention"]["files"], contention_gaps(result)), ([], {}))
        self.assertIn("20 are needed", result["contention"]["note"])

    def test_the_same_inputs_give_the_same_bytes(self):
        files = [entry("v.json", 40, "version"), entry("big.py", 35, "large_module")]
        self.assertEqual(json.dumps(build(files), sort_keys=True), json.dumps(build(files), sort_keys=True))


# --------------------------------------------------------------------------
# render.py
# --------------------------------------------------------------------------

class Report(unittest.TestCase):
    def report(self, files, **kw):
        result = build(files, **kw)
        findings = {"schema": 2, "repo": "demo", "stamp": "2026-11-10T0930", "headline": "h", "score": "s.json",
                    "recommendations": [], "not_checked": []}
        return render.render(findings, result)

    def test_the_table_is_under_layer_1(self):
        report = self.report([entry("v.json", 40, "version", version=0.9)])
        layer1 = report.split("### Layer 1: Codebase shape")[1].split("### Layer 2")[0]
        self.assertIn("| `v.json` | version | 40 | 40% |", layer1)

    def test_at_most_8_rows(self):
        files = [entry("f%02d.txt" % n, 40 - n, "other") for n in range(12)]
        layer1 = self.report(files).split("### Layer 1: Codebase shape")[1].split("### Layer 2")[0]
        self.assertEqual(layer1.count("| `f"), 8)
        self.assertIn("f07.txt", layer1)
        self.assertNotIn("f08.txt", layer1)

    def test_no_files_no_section(self):
        self.assertNotIn("Layer 1", self.report([]))

    def test_too_little_history_prints_no_section(self):
        result = build([])
        result["contention"].update(changes=5, note="5 changes in the last 90 days; 20 are needed")
        findings = {"schema": 2, "repo": "demo", "stamp": "2026-11-10T0930", "headline": "h", "score": "s.json",
                    "recommendations": [], "not_checked": []}
        self.assertNotIn("Layer 1", render.render(findings, result))

    def test_the_section_shows_the_window_and_is_a_translatable_string(self):
        report = self.report([entry("v.json", 40, "version")])
        self.assertIn("Files that most changes edit (100 changes in the last 90 days; no level):", report)


if __name__ == "__main__":
    unittest.main()
