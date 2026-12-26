"""The modules behind run.py: which may import which, how long they are, and that each name has one home.
Run: "$PY" plugins/agentic-team/tests/run_parallel.py (all tests, in parallel)"""

import ast
import collections
import glob
import os
import unittest

import rule_boundaries
from rule_boundaries import LAYERS, SCRIPTS

# scripts that may import a layer: they run beside run.py, and no layer imports them at its top level
USERS = {"config": {"roles"}, "gen_reference": {"attempts", "closing", "run"}}


def imports(module):
    """The modules that a script imports, inside its functions too."""
    found = set()
    for node in ast.walk(rule_boundaries.tree(module)):
        if isinstance(node, ast.Import):
            found |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            found.add(node.module)
    return found


class LayersTest(unittest.TestCase):
    def test_a_layer_imports_only_the_layers_before_it(self):
        for place, module in enumerate(LAYERS):
            with self.subTest(module):
                self.assertEqual(imports(module) & set(LAYERS[place:]), set())

    def test_no_other_script_imports_a_layer(self):
        others = {os.path.basename(path)[:-3] for path in glob.glob(os.path.join(SCRIPTS, "*.py"))} - set(LAYERS)
        for module in sorted(others):
            with self.subTest(module):
                self.assertLessEqual(imports(module) & set(LAYERS), USERS.get(module, set()))

    def test_run_py_holds_the_command_line_only(self):
        found = [node.name for node in rule_boundaries.tree("run").body if isinstance(node, (ast.FunctionDef, ast.ClassDef))]
        self.assertEqual(found, ["build_parser", "execute", "main"])

    def test_no_layer_is_long(self):
        for module in LAYERS:
            with self.subTest(module), open(os.path.join(SCRIPTS, f"{module}.py")) as fh:
                self.assertLessEqual(sum(1 for _ in fh), 900)

    def test_a_function_rebinds_only_a_name_of_its_own_module(self):
        """`global X` in a module that imports X, or that does not hold it, changes a copy that no other module reads."""
        for module in LAYERS:
            body = rule_boundaries.tree(module).body
            held = {target.id for node in body if isinstance(node, ast.Assign) for target in node.targets if isinstance(target, ast.Name)}
            for node in ast.walk(rule_boundaries.tree(module)):
                if isinstance(node, ast.Global):
                    with self.subTest(module, names=node.names):
                        self.assertLessEqual(set(node.names), held)

    def test_no_layer_imports_a_name_that_its_module_rebinds(self):
        """`from effects import ACTIVE_BOARD` would keep the value of the moment of the import."""
        rebound = {name for module in LAYERS for node in ast.walk(rule_boundaries.tree(module)) if isinstance(node, ast.Global) for name in node.names}
        for module in LAYERS:
            names = {alias.name for node in ast.walk(rule_boundaries.tree(module)) if isinstance(node, ast.ImportFrom) for alias in node.names}
            with self.subTest(module):
                self.assertEqual(names & rebound, set())

    def test_each_function_and_class_has_one_home(self):
        homes = collections.defaultdict(list)
        for module in LAYERS:
            for node in rule_boundaries.tree(module).body:
                if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
                    homes[node.name].append(module)
        self.assertEqual({name: where for name, where in homes.items() if len(where) > 1}, {})


if __name__ == "__main__":
    unittest.main()
