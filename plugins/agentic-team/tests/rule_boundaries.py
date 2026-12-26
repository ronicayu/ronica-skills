"""What the boundary tests share: the modules behind run.py in the order in which they may import each other, the modules that
hold rules, and which functions print, themselves or through a rule."""
import ast
import functools
import glob
import os

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts")
RULE_MODULES = tuple(sorted({os.path.basename(path)[:-3] for path in glob.glob(os.path.join(SCRIPTS, "*_rules.py"))}
                            | {"launch_marks", "mailrows", "lifecycle", "briefs", "brief_reports"}))
# A module imports only modules to its left. A new module goes where its imports allow; a cycle means that a part belongs lower.
LAYERS = ("textutil", "effects", "notices", "runtime",
          "worktrees", "reports", "sessions", "roles", "mailfiles", "attempts", "task_facts", "decisions", "standing_orders", "briefing",
          "usage", "holds", "cleanup",
          "pulls", "delivery", "launching", "verifying", "closing", "rounds", "answers", "adding", "stages", "recording", "adjust",
          "advisor", "status", "session_view", "watching",
          "run")
OUTSIDE = {"run", "board", "subprocess", "os", "socket", "shutil", "mailbox", "config", "sqlite3", "tempfile", "time", "urllib.request", *LAYERS}


@functools.lru_cache(maxsize=None)
def tree(module):
    with open(os.path.join(SCRIPTS, f"{module}.py")) as fh:
        return ast.parse(fh.read())


def calls(node):
    return [call for call in ast.walk(node) if isinstance(call, ast.Call)]


def emits(node):
    return any(isinstance(call.func, ast.Attribute) and call.func.attr == "emit" for call in calls(node))


def functions(module):
    """The top-level functions of a module; "run" stands for run.py and every module behind it."""
    if module == "run":
        return {name: node for layer in LAYERS for name, node in _own_functions(layer).items()}
    return _own_functions(module)


def _own_functions(module):
    return {node.name: node for node in tree(module).body if isinstance(node, ast.FunctionDef)}


def shell(name):
    """The class of this name, from the module of LAYERS that holds it."""
    return next(node for layer in LAYERS for node in tree(layer).body if isinstance(node, ast.ClassDef) and node.name == name)


def shell_methods(name, inherited=True):
    """The public methods of a shell class, those of its bases included unless `inherited` is false."""
    node = shell(name)
    found = {}
    for base in reversed(node.bases if inherited else ()):
        found.update({m.name: m for m in shell_methods(base.id)})
    found.update({m.name: m for m in node.body if isinstance(m, ast.FunctionDef) and not m.name.startswith("_")})
    return list(found.values())


def members(cls):
    """{name: function} of the public methods of a loaded shell class, those of its bases included."""
    return {name: value for base in reversed(cls.__mro__) for name, value in vars(base).items()
            if callable(value) and not name.startswith("_")}


@functools.lru_cache(maxsize=None)
def _targets(module):
    """The names by which `module` reaches rules: (module aliases, names imported from a rule module)."""
    aliases, names = {}, {}
    for node in [node for name in (LAYERS if module == "run" else (module,)) for node in tree(name).body]:
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name in RULE_MODULES and aliases.setdefault(a.asname or a.name, a.name) != a.name:
                    raise AssertionError(f"the alias {a.asname} stands for {a.name} and for {aliases[a.asname]}")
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
    """The functions of run.py and the modules behind it that print: with `emit`, through a rule, or through another such function."""
    every = functions("run")
    found = {name for name, node in every.items() if emits(node) or _rules_called("run", node) & printing_rules()}
    while more := {name for name, node in every.items() if name not in found and _named(node) & found}:
        found |= more
    return found


def printing_methods(methods):
    """The names of the shell methods that call a function or a rule that prints."""
    return {m.name for m in methods
            if _named(m) & printing_functions() or _rules_called("run", m) & printing_rules()}


def _from_table(node):
    """A call that answers with a phase of lifecycle.TRANSITIONS."""
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    return (isinstance(func, ast.Name) and func.id == "next_phase"
            or isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) and func.value.id == "ops"
            and func.attr in ("next_phase", "phase_after"))


def _assigned(function):
    """The local names of `function` that hold an answer of the table."""
    names = set()
    for node in ast.walk(function):
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target, value = node.targets[0], node.value
            pairs = (zip(target.elts, value.elts) if isinstance(target, ast.Tuple) and isinstance(value, ast.Tuple)
                     else [(target, value)])
            names |= {t.id for t, v in pairs if isinstance(t, ast.Name) and _from_table(v)}
    return names


def _phase_values(function):
    """The expressions that `function` writes as a phase."""
    for node in ast.walk(function):
        if isinstance(node, ast.Call):
            yield from (k.value for k in node.keywords if k.arg == "phase")
            if (isinstance(node.func, ast.Name) and node.func.id == "meta_arg" and node.args
                    and isinstance(node.args[0], ast.Constant) and node.args[0].value == "phase"):
                yield node.args[1]
        elif isinstance(node, ast.Dict):
            yield from (v for k, v in zip(node.keys, node.values) if isinstance(k, ast.Constant) and k.value == "phase")
        elif isinstance(node, ast.Assign) and any(isinstance(t, ast.Subscript) and isinstance(t.slice, ast.Constant)
                                                  and t.slice.value == "phase" for t in node.targets):
            yield node.value


def phase_writes_off_the_table(trees):
    """`module.function:line` of each phase write in `trees` ({module: ast}) whose value does not come from the table. A
    value comes from it when it is a call of next_phase, a local name assigned from one, a parameter that every call of
    the function, in any of the modules, gives such a value, or the `phase` field of a class that is always built with
    such a value."""
    every = [(module, node) for module, parsed in trees.items() for node in ast.walk(parsed)
             if isinstance(node, ast.FunctionDef)]

    def allowed(function, value, seen):
        if _from_table(value):
            return True
        if isinstance(value, ast.Attribute) and value.attr == "phase":
            return field_allowed(seen)
        if not isinstance(value, ast.Name):
            return False
        if value.id in _assigned(function):
            return True
        params = [a.arg for a in function.args.args]
        if value.id not in params or (function.name, value.id) in seen:
            return False
        seen = seen | {(function.name, value.id)}
        index, passed = params.index(value.id), []
        for _, caller in every:
            for call in calls(caller):
                if getattr(call.func, "id", getattr(call.func, "attr", None)) != function.name:
                    continue
                given = [k.value for k in call.keywords if k.arg == value.id]
                given += call.args[index:index + 1]
                passed.append(bool(given) and allowed(caller, given[0], seen))
        return bool(passed) and all(passed)

    def field_allowed(seen):
        fields = {}  # class name -> the position of its `phase` field
        for parsed in trees.values():
            for node in ast.walk(parsed):
                if isinstance(node, ast.ClassDef):
                    names = [n.target.id for n in node.body if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name)]
                    if "phase" in names:
                        fields[node.name] = names.index("phase")
        built = []
        for _, caller in every:
            for call in calls(caller):
                if getattr(call.func, "id", None) in fields:
                    given = [k.value for k in call.keywords if k.arg == "phase"]
                    given += call.args[fields[call.func.id]:fields[call.func.id] + 1]
                    built.append(bool(given) and allowed(caller, given[0], seen))
        return bool(built) and all(built)

    return sorted({f"{module}.{function.name}:{value.lineno}" for module, function in every
                   for value in _phase_values(function) if not allowed(function, value, frozenset())})
