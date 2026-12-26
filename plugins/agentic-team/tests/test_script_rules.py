"""What holds for every rules module and its tests: where a written phase comes from, and what the scripted `ops` of
rule_script.py knows about the acts of the Protocols.
Run: "$PY" plugins/agentic-team/tests/run_parallel.py (all tests, in parallel)"""

import ast
import unittest

import rule_boundaries
import rule_script

import adjust_rules  # noqa: E402
import cleanup_rules  # noqa: E402
import close_rules  # noqa: E402
import delivery_rules  # noqa: E402
import ending_rules  # noqa: E402
import launch_rules  # noqa: E402
import record_rules  # noqa: E402
import request_rules  # noqa: E402
import stage_rules  # noqa: E402
import verify_rules  # noqa: E402

PROTOCOLS = (adjust_rules.AdjustOps, ending_rules.AttemptOps, ending_rules.SweepOps, cleanup_rules.CleanupOps, close_rules.CloseOps,
             close_rules.PrMergeOps, delivery_rules.DeliveryOps, launch_rules.LaunchOps, record_rules.RecordOps, request_rules.RequestOps,
             stage_rules.StageOps, verify_rules.VerifyOps)


class PhaseWriteTest(unittest.TestCase):
    def test_every_phase_write_takes_its_value_from_the_table(self):
        trees = {module: rule_boundaries.tree(module) for module in ("run", *rule_boundaries.RULE_MODULES)}
        self.assertEqual(rule_boundaries.phase_writes_off_the_table(trees), [])

    def test_the_guard_finds_a_phase_that_is_not_from_the_table(self):
        source = """
def literal(ops):
    ops.write({"phase": "verifying"})

def keyword(run, task):
    run.write_meta(task, phase="running")

def passed(ops, phase):
    ops.write({"phase": phase})

def caller(ops):
    passed(ops, "merged")

def good(ops, task):
    phase = ops.next_phase("verify")
    passes(ops, phase)

def passes(ops, at):
    ops.write({"phase": at})

class Gate:
    phase: str

def built(ops):
    return Gate(ops.phase_after("launch"))

def read(ops, gate):
    ops.write({"phase": gate.phase})
"""
        self.assertEqual(rule_boundaries.phase_writes_off_the_table({"m": ast.parse(source)}),
                         ["m.keyword:6", "m.literal:3", "m.passed:9"])


class ScriptTest(rule_script.Case):
    def test_every_act_of_every_protocol_is_mirrored_or_listed_as_writing_nothing(self):
        acts = set().union(*(rule_script.acts(protocol) for protocol in PROTOCOLS))
        mirrored = {name for name in acts if hasattr(rule_script.Script, f"_wrote_{name}")}
        self.assertEqual(acts - mirrored - rule_script.NO_WRITE, set())
        methods = set().union(*(rule_script.methods(protocol) for protocol in PROTOCOLS))
        self.assertEqual(rule_script.NO_WRITE - methods, set())
        self.assertEqual(mirrored & rule_script.NO_WRITE, set())

    def test_a_phase_comes_from_the_table_and_a_refused_event_raises(self):
        task = {"id": 1, "status": "in_progress", "meta": {"phase": "merged"}}
        ops = rule_script.Script(task, verify_rules.VerifyOps)
        with self.assertRaises(rule_script.lifecycle.TransitionError):
            ops.next_phase("verify")
        with self.assertRaises(rule_script.lifecycle.TransitionError):
            ops.transition("revise")
        with self.assertRaises(AssertionError):
            ops.write({"phase": "verifying"})
        with self.assertRaises(AssertionError):
            rule_script.Script(task, verify_rules.VerifyOps, next_phase="x")

    def test_an_answer_that_no_call_asks_for_fails_the_case(self):
        rule_script.Script({"id": 1}, verify_rules.VerifyOps, rows=[])
        with self.assertRaisesRegex(AssertionError, "never asked for"):
            self.tearDown()
        rule_script.SCRIPTS_MADE.clear()


if __name__ == "__main__":
    unittest.main()
