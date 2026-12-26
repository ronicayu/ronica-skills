"""No two functions of the scripts are the same code: a copy is one more place to forget at the next change."""

import ast
import collections
import glob
import os
import unittest

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts")
KEPT = [  # two questions of two Protocols that one call of Run answers: a shared home would tie the rules of both together
    ["adjust.add_dependency", "stages.make_wait"],
    ["answers.say", "stages.say"],
]
SMALLEST = 18  # nodes of a body; a shorter one is a forward that says less than an import would


def local_names(function):
    """The names that belong to the function: its parameters and what it assigns."""
    names = set()
    for node in ast.walk(function):
        if isinstance(node, ast.arg):
            names.add(node.arg)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            names.add(node.id)
    return names


def shape(function):
    """The body without its docstring, with each local name replaced by its place: the parameters first, then the order of
    first use; None below SMALLEST."""
    body = function.body[1:] if ast.get_docstring(function) else function.body
    if sum(1 for statement in body for _ in ast.walk(statement)) < SMALLEST:
        return None
    own, given = local_names(function), function.args
    order = {arg.arg: place for place, arg in enumerate([*given.posonlyargs, *given.args, *given.kwonlyargs])}

    def rename(node):
        if isinstance(node, ast.AST):
            fields = {name: rename(value) for name, value in ast.iter_fields(node) if name not in ("ctx", "type_comment")}
            for key in ("id", "arg"):
                if isinstance(fields.get(key), str) and isinstance(node, (ast.Name, ast.arg)) and fields[key] in own:
                    fields[key] = order.setdefault(fields[key], len(order))
            return (type(node).__name__, tuple(sorted(fields.items(), key=lambda item: item[0])))
        return tuple(rename(item) for item in node) if isinstance(node, list) else repr(node) if not isinstance(node, str) else node
    return repr([rename(statement) for statement in body])


def copies(sources):
    """The groups of `module.function` in `sources` ({module: text}) whose code is the same."""
    found = collections.defaultdict(list)
    for module, text in sources.items():
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and (code := shape(node)):
                found[code].append(f"{module}.{node.name}")
    return sorted(sorted(group) for group in found.values() if len(group) > 1)


class DuplicateTest(unittest.TestCase):
    def test_no_function_is_a_copy_of_another(self):
        sources = {}
        for file in glob.glob(os.path.join(SCRIPTS, "*.py")):
            with open(file, encoding="utf-8") as fh:
                sources[os.path.basename(file)[:-3]] = fh.read()
        self.assertEqual(copies(sources), KEPT, "keep one of them and call it from the other places")

    def test_a_copy_with_other_local_names_is_found_and_other_code_is_not(self):
        first = "def one(path):\n    '''Doc.'''\n    lines = open(path).read().split('x')\n    return [line.strip() for line in lines if line]\n"
        second = first.replace("one", "two").replace("path", "file").replace("lines", "rows").replace("'''Doc.'''", "")
        third = first.replace("one", "three").replace("strip", "rstrip")
        second = "\n".join(line for line in second.splitlines() if line.strip())
        self.assertEqual(copies({"a": first, "b": second, "c": third}), [["a.one", "b.two"]])

    def test_the_same_body_with_its_parameters_swapped_is_other_code(self):
        first = "def one(a, b):\n    return a.total - b.total if a.total > b.total and a.name else a.name\n"
        self.assertEqual(copies({"a": first, "b": first.replace("(a, b)", "(b, a)").replace("one", "two")}), [])
        self.assertEqual(copies({"a": first, "b": first.replace("one", "two")}), [["a.one", "b.two"]])


if __name__ == "__main__":
    unittest.main()
