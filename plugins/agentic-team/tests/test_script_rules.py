"""What holds for every rules module and its tests: where a written phase comes from, and what the scripted `ops` of
rule_script.py knows about the acts of the Protocols.
Run: "$PY" plugins/agentic-team/tests/run_parallel.py (all tests, in parallel)"""

import ast
import inspect
import unittest

import rule_boundaries
import rule_script

import adjust  # noqa: E402
import adjust_rules  # noqa: E402
import answers  # noqa: E402
import cleanup  # noqa: E402
import cleanup_rules  # noqa: E402
import close_rules  # noqa: E402
import closing  # noqa: E402
import delivery  # noqa: E402
import decision_rules  # noqa: E402
import decisions  # noqa: E402
import delivery_rules  # noqa: E402
import ending_rules  # noqa: E402
import holds  # noqa: E402
import launch_rules  # noqa: E402
import launching  # noqa: E402
import pulls  # noqa: E402
import record_rules  # noqa: E402
import recording  # noqa: E402
import report_rules  # noqa: E402
import reports  # noqa: E402
import request_rules  # noqa: E402
import stage_rules  # noqa: E402
import stages  # noqa: E402
import task_facts  # noqa: E402
import verify_rules  # noqa: E402
import verifying  # noqa: E402

SHELLS = (  # (shell, its protocol, the bases whose methods must be declared too)
    (adjust.AdjustShell, adjust_rules.AdjustOps, ()), (adjust.AttemptShell, ending_rules.AttemptOps, ()),
    (adjust.SweepShell, ending_rules.SweepOps, ()), (cleanup.CleanupShell, cleanup_rules.CleanupOps, ()),
    (answers.AnswerShell, decision_rules.AnswerOps, (answers.DueShell, decisions.DecisionShell)),
    (answers.DrainShell, decision_rules.DrainOps, (answers.DueShell,)), (decisions.DecisionShell, decision_rules.FinishOps, ()),
    (closing.CloseShell, close_rules.CloseOps, (holds.HoldShell, holds.RepoShell)),
    (closing.PrMergeShell, close_rules.PrMergeOps, (holds.RepoShell,)), (delivery.DeliveryShell, delivery_rules.DeliveryOps, ()),
    (launching.LaunchShell, launch_rules.LaunchOps, ()), (pulls.RequestShell, request_rules.RequestOps, ()),
    (recording.RecordShell, record_rules.RecordOps, (task_facts.SalvageShell,)), (reports.ReportShell, report_rules.ReportOps, ()),
    (stages.StageShell, stage_rules.StageOps, ()), (verifying.VerifyShell, verify_rules.VerifyOps, (task_facts.CheckShell,)),
)
PROTOCOLS = (adjust_rules.AdjustOps, ending_rules.AttemptOps, ending_rules.SweepOps, cleanup_rules.CleanupOps, close_rules.CloseOps,
             close_rules.PrMergeOps, decision_rules.AnswerOps, decision_rules.DrainOps, delivery_rules.DeliveryOps, launch_rules.LaunchOps, record_rules.RecordOps, request_rules.RequestOps,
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


class ModuleTest(unittest.TestCase):
    def test_a_rule_module_imports_nothing_that_reaches_outside_takes_no_run_and_is_not_long(self):
        for module in rule_boundaries.RULE_MODULES:
            tree = rule_boundaries.tree(module)
            banned = rule_boundaries.OUTSIDE | ({"workflows"} if module == "adjust_rules" else set())  # it asks its ops for the files
            for node in ast.walk(tree):
                names = ([alias.name for alias in node.names] if isinstance(node, ast.Import)
                         else [node.module or ""] if isinstance(node, ast.ImportFrom) else [])
                self.assertFalse({*names, *(name.split(".")[0] for name in names)} & banned, f"{module} imports {names}")
                if isinstance(node, ast.FunctionDef):
                    self.assertNotIn("run", [arg.arg for arg in node.args.args + node.args.kwonlyargs], f"{module}: {node.name} takes run")
            self.assertLessEqual(tree.body[-1].end_lineno, 900, module)


class ShellTest(unittest.TestCase):
    def test_every_shell_has_the_methods_of_its_protocol_with_their_signatures(self):
        def parameters(function):
            return [(p.name, p.kind, p.default) for p in inspect.signature(function).parameters.values()]
        for shell, protocol, bases in SHELLS:
            declared = rule_script.methods(protocol)
            own = {name for cls in (shell, *bases) for name in vars(cls) if not name.startswith("_")}
            self.assertEqual(own - set(declared), set(), f"{shell.__name__} has methods that {protocol.__name__} does not declare")
            for name, function in declared.items():
                with self.subTest(shell=shell.__name__, method=name):
                    self.assertEqual(parameters(getattr(shell, name)), parameters(function))


class ScriptTest(rule_script.Case):
    def test_the_script_accepts_exactly_the_methods_of_its_protocol(self):
        task = {"id": 1, "status": "open", "meta": {}}
        for protocol in PROTOCOLS:
            with self.subTest(protocol.__name__):
                declared = rule_script.methods(protocol)
                ops = rule_script.Script(task, protocol)
                self.assertTrue(all(callable(getattr(ops, name)) for name in declared))
                with self.assertRaises(AttributeError):
                    ops.fetch
                with self.assertRaises(AssertionError):
                    rule_script.Script(task, protocol, fetch=None)
                asked = next(name for name, value in declared.items()
                             if any(p.default is p.empty and p.name != "self" for p in inspect.signature(value).parameters.values()))
                with self.assertRaises(TypeError):
                    getattr(ops, asked)()
        rule_script.SCRIPTS_MADE.clear()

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
