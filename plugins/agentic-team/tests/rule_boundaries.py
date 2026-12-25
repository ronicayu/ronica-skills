"""What the boundary tests of the rules modules share: which modules hold rules, and which functions of run.py print,
itself or through a rule."""
import ast
import functools
import glob
import os

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts")
RULE_MODULES = tuple(sorted({os.path.basename(path)[:-3] for path in glob.glob(os.path.join(SCRIPTS, "*_rules.py"))}
                            | {"launch_marks", "mailrows", "lifecycle", "briefs", "brief_reports"}))
OUTSIDE = {"run", "board", "subprocess", "os", "socket", "shutil", "mailbox", "config", "sqlite3"}


@functools.lru_cache(maxsize=None)
def tree(module):
    with open(os.path.join(SCRIPTS, f"{module}.py")) as fh:
        return ast.parse(fh.read())


def calls(node):
    return [call for call in ast.walk(node) if isinstance(call, ast.Call)]


def emits(node):
    return any(isinstance(call.func, ast.Attribute) and call.func.attr == "emit" for call in calls(node))


def functions(module):
    return {node.name: node for node in tree(module).body if isinstance(node, ast.FunctionDef)}


def _targets(module):
    """The names by which `module` reaches rules: (module aliases, names imported from a rule module)."""
    aliases, names = {}, {}
    for node in tree(module).body:
        if isinstance(node, ast.Import):
            aliases.update({a.asname or a.name: a.name for a in node.names if a.name in RULE_MODULES})
        elif isinstance(node, ast.ImportFrom) and node.module in RULE_MODULES:
            names.update({a.asname or a.name: (node.module, a.name) for a in node.names})
    return aliases, names


def _rules_called(module, node):
    """The (module, function) pairs of the rules that `node`, code of `module`, calls."""
    aliases, names = _targets(module)
    found = set()
    for call in calls(node):
        func = call.func
        if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) and func.value.id in aliases:
            found.add((aliases[func.value.id], func.attr))
        elif isinstance(func, ast.Name):
            found.add(names.get(func.id, (module, func.id)))
    return found


@functools.lru_cache(maxsize=None)
def printing_rules():
    """The (module, function) pairs of the rules that call `say`, themselves or through another rule."""
    every = {(module, name): node for module in RULE_MODULES for name, node in functions(module).items()}
    found = {key for key, node in every.items()
             if any(isinstance(c.func, ast.Attribute) and c.func.attr == "say" for c in calls(node))}
    while more := {key for key, node in every.items() if key not in found and _rules_called(key[0], node) & found}:
        found |= more
    return found


def _named(node):
    return {call.func.id for call in calls(node) if isinstance(call.func, ast.Name)}


@functools.lru_cache(maxsize=None)
def printing_functions():
    """The functions of run.py that print: with `emit`, through a rule, or through another such function."""
    every = functions("run")
    found = {name for name, node in every.items() if emits(node) or _rules_called("run", node) & printing_rules()}
    while more := {name for name, node in every.items() if name not in found and _named(node) & found}:
        found |= more
    return found


def printing_methods(methods):
    """The names of the shell methods that call a function or a rule that prints."""
    return {m.name for m in methods
            if _named(m) & printing_functions() or _rules_called("run", m) & printing_rules()}
