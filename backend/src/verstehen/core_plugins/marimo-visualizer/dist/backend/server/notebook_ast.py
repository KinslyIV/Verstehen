"""Recognizes marimo apps, cells and run guards in a parsed notebook."""

import ast


def is_attribute(n, obj, attr):
    return (
        isinstance(n, ast.Attribute)
        and n.attr == attr
        and isinstance(n.value, ast.Name)
        and n.value.id == obj
    )


def is_run_guard(n):
    if not isinstance(n, ast.If):
        return False
    t = n.test
    if not (
        isinstance(t, ast.Compare) and len(t.ops) == 1 and isinstance(t.ops[0], ast.Eq)
    ):
        return False
    terms = (t.left, t.comparators[0])
    return (
        any(isinstance(x, ast.Name) and x.id == "__name__" for x in terms)
        and any(isinstance(x, ast.Constant) and x.value == "__main__" for x in terms)
        and any(
            isinstance(s, ast.Expr)
            and isinstance(s.value, ast.Call)
            and is_attribute(s.value.func, "app", "run")
            for s in n.body
        )
    )


def _lh_cell(n):
    return isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and any(
        is_attribute(d.func if isinstance(d, ast.Call) else d, "app", "cell")
        for d in n.decorator_list
    )


def _lh_app(n, modules, constructors):
    if not (
        isinstance(n, (ast.Assign, ast.AnnAssign))
        and isinstance(n.value, ast.Call)
        and any(
            isinstance(t, ast.Name) and t.id == "app"
            for t in (n.targets if isinstance(n, ast.Assign) else [n.target])
        )
    ):
        return False
    fn = n.value.func
    return (isinstance(fn, ast.Name) and fn.id in constructors) or (
        isinstance(fn, ast.Attribute)
        and fn.attr == "App"
        and isinstance(fn.value, ast.Name)
        and fn.value.id in modules
    )


def find_apps(tree):
    modules, constructors, apps = {"marimo"}, set(), []
    for n in tree.body:
        if isinstance(n, ast.Import):
            modules.update(a.asname or a.name for a in n.names if a.name == "marimo")
        elif isinstance(n, ast.ImportFrom) and n.level == 0 and n.module == "marimo":
            constructors.update(a.asname or a.name for a in n.names if a.name == "App")
        elif _lh_app(n, modules, constructors):
            apps.append(n)
    return apps
