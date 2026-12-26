"""Tests for run_parallel.py: it reports every kind of outcome as unittest does, and its exit code is 0 only when
every test passed. Each test writes a small test folder and runs the runner on it with --start-dir."""

import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest

RUNNER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "run_parallel.py")

MIXED = '''
import os, time, unittest

class Mixed(unittest.TestCase):
    def test_passes(self):
        pass

    def test_fails(self):
        self.assertEqual(1, 2)

    def test_raises(self):
        raise RuntimeError("boom")

    def test_kills_its_worker(self):
        os._exit(3)

    def test_hangs(self):
        time.sleep(60)

    @unittest.skip("not here")
    def test_skipped(self):
        pass
'''

ERRORS_ONLY = '''
import os, unittest

class Broken(unittest.TestCase):
    def test_raises(self):
        raise RuntimeError("boom")

    def test_kills_its_worker(self):
        os._exit(3)
'''

PASSING = '''
import unittest

class Fine(unittest.TestCase):
    def test_one(self):
        pass

    def test_two(self):
        self.assertTrue(True)
'''

# Each test leaves a file named after its id in the folder that SAMPLE_LOG names, so a test can see which ones a shard ran.
LOGGED = '''
import os, unittest

def mark(test):
    with open(os.path.join(os.environ["SAMPLE_LOG"], test.id()), "w"):
        pass

class Alpha(unittest.TestCase):
    def test_a1(self): mark(self)
    def test_a2(self): mark(self)
    def test_a3(self): mark(self)
    def test_a4(self): mark(self)

class Beta(unittest.TestCase):
    def test_b1(self): mark(self)
    def test_b2(self): mark(self)
    def test_b3(self): mark(self)
'''


class RunParallelTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = self._tmp.name

    def run_on(self, source, *args):
        with open(os.path.join(self.dir, "test_sample.py"), "w", encoding="utf-8") as fh:
            fh.write(textwrap.dedent(source))
        return subprocess.run([sys.executable, RUNNER, "--start-dir", self.dir, *args],
                              capture_output=True, text=True, timeout=120)

    def test_every_outcome_is_reported_and_the_exit_code_is_1(self):
        out = self.run_on(MIXED, "-j", "3", "--timeout", "5")
        self.assertEqual(out.returncode, 1, out.stderr)
        self.assertIn("Ran 6 tests", out.stderr)
        self.assertIn("FAILED (failures=1, errors=3, skipped=1)", out.stderr)
        self.assertIn("FAIL: test_fails", out.stderr)
        self.assertIn("RuntimeError: boom", out.stderr)
        self.assertIn("the worker process died (exit code 3)", out.stderr)
        self.assertIn("the test ran longer than 5 s and was stopped", out.stderr)

    def test_errors_alone_make_the_run_fail(self):
        out = self.run_on(ERRORS_ONLY, "-j", "2")
        self.assertEqual(out.returncode, 1, out.stderr)
        self.assertIn("FAILED (errors=2)", out.stderr)

    def test_a_run_where_every_test_passes_exits_0(self):
        out = self.run_on(PASSING, "-j", "2")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("Ran 2 tests", out.stderr)
        self.assertIn("\nOK\n", out.stderr)

    def test_k_selects_like_unittest(self):
        out = self.run_on(PASSING, "-j", "1", "-k", "two")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("Ran 1 test in", out.stderr)


class ShardTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = os.path.join(self._tmp.name, "tests")
        os.mkdir(self.dir)
        with open(os.path.join(self.dir, "test_sample.py"), "w", encoding="utf-8") as fh:
            fh.write(textwrap.dedent(LOGGED))
        self.runs = 0

    def run_shard(self, *args):
        """Run the runner; return (completed process, set of the ids of the tests that ran)."""
        self.runs += 1
        log = os.path.join(self._tmp.name, f"log{self.runs}")
        os.mkdir(log)
        out = subprocess.run([sys.executable, RUNNER, "--start-dir", self.dir, "-j", "2", *args],
                             capture_output=True, text=True, timeout=120, env={**os.environ, "SAMPLE_LOG": log})
        return out, set(os.listdir(log))

    def shards(self, count, *args):
        return [self.run_shard("--shard", f"{index}/{count}", *args)[1] for index in range(1, count + 1)]

    def test_shards_are_disjoint_and_together_hold_every_test(self):
        everything = self.run_shard()[1]
        self.assertEqual(len(everything), 7)
        for count in (1, 2, 3, 4, 7):
            with self.subTest(count=count):
                parts = self.shards(count)
                self.assertEqual(sum(len(part) for part in parts), 7)
                self.assertEqual(set().union(*parts), everything)

    def test_the_sorted_tests_are_dealt_out_in_turn(self):
        names = lambda part: sorted(i.split(".")[-1] for i in part)
        self.assertEqual([names(part) for part in self.shards(3)],
                         [["test_a1", "test_a4", "test_b3"], ["test_a2", "test_b1"], ["test_a3", "test_b2"]])

    def test_the_split_is_the_same_on_every_run(self):
        self.assertEqual(self.shards(3), self.shards(3))

    def test_the_summary_names_the_shard(self):
        out, ran = self.run_shard("--shard", "2/3")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("Ran 2 tests in", out.stderr)
        self.assertIn("shard 2/3)", out.stderr)

    def test_a_shard_with_no_tests_exits_0_and_says_so(self):
        out, ran = self.run_shard("--shard", "9/9")
        self.assertEqual((out.returncode, ran), (0, set()), out.stderr)
        self.assertIn("Shard 9/9 has no tests.", out.stderr)
        self.assertIn("\nOK\n", out.stderr)

    def test_bad_values_are_refused_with_exit_code_2(self):
        for bad in ("0/4", "5/4", "x", "1/0", "1", "1/", "/4", "-1/4", "1/2/3", "1.5/4"):
            with self.subTest(value=bad):
                out, ran = self.run_shard(f"--shard={bad}")
                self.assertEqual((out.returncode, ran), (2, set()), out.stderr)
                self.assertIn("--shard", out.stderr)

    def test_k_selects_first_and_the_shards_split_the_selection(self):
        everything = self.run_shard("-k", "test_a")[1]
        self.assertEqual(len(everything), 4)
        parts = self.shards(2, "-k", "test_a")
        self.assertEqual([len(part) for part in parts], [2, 2])
        self.assertEqual(set().union(*parts), everything)

    def test_a_named_test_is_split_among_the_shards_too(self):
        parts = self.shards(2, "test_sample.Beta")
        self.assertEqual([len(part) for part in parts], [2, 1])
        self.assertTrue(all("Beta" in i for part in parts for i in part))

    def test_a_sharded_run_merges_its_times_into_the_durations_file(self):
        path = os.path.join(self.dir, ".durations.json")
        with open(path, "w") as fh:
            json.dump({"test_sample.Alpha.test_a2": 9.0, "test_sample.Gone.test_x": 1.0}, fh)
        self.run_shard("--shard", "1/3")
        with open(path) as fh:
            times = json.load(fh)
        self.assertEqual(times["test_sample.Alpha.test_a2"], 9.0)  # a test of another shard keeps its time
        self.assertNotIn("test_sample.Gone.test_x", times)  # a test that no longer exists is dropped
        self.assertEqual({"test_sample.Alpha.test_a1", "test_sample.Alpha.test_a4", "test_sample.Beta.test_b3"},
                         set(times) - {"test_sample.Alpha.test_a2"})
        self.run_shard("--shard", "2/3")
        with open(path) as fh:
            self.assertEqual(len(json.load(fh)), 5)

    def test_a_module_that_does_not_import_is_reported_by_shard_1_only(self):
        with open(os.path.join(self.dir, "test_broken.py"), "w") as fh:
            fh.write("raise RuntimeError('no import')\n")
        codes = [self.run_shard("--shard", f"{index}/3")[0].returncode for index in (1, 2, 3)]
        self.assertEqual(codes, [1, 0, 0])


if __name__ == "__main__":
    unittest.main()
