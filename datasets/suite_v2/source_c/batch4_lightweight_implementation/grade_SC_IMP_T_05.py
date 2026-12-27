# grade_SC_IMP_T_05.py
import ast
import builtins as _py_builtins
import copy
import math
import re
import sys

START = "<<<FINAL_SUBMISSION>>>"
END = "<<<END_FINAL_SUBMISSION>>>"
FENCE_RE = re.compile(r"(?m)^\s*(?:```|~~~)")
FUNC_NAME = 'calculate_final_value'
MAX_STEPS = 2000000
GROUPS = [
    (10, [([[5]], 5.0), ([[1, 3]], 2.0)]),
    (10, [([[9, 3, 6, 12]], 6.0)]),
    (10, [([[10**9, 1, -10**9]], 0.5)]),
    (10, [([[10**9, 0, -10**9]], 0.0), ([[-5, 5]], 0.0)]),
    (10, [([[1, 0, 0, 0, 0]], 0.0625), ([[0, 100, 0]], 50.0)]),
    (10, [([[1, 2, 10, 4, 5]], 5.625)]),
    (10, [([[-10, 20, 0, 0]], 6.25)]),
    (10, [([[0] * 5 + [100] + [0] * 4], 24.609375)]),
    (10, [([[i * i for i in range(20)]], 95.0)]),
    (10, [([[1000 if i == 100 else 0 for i in range(201)]], 56.34847900925642)]),
]
ALLOWED_IMPORTS = {"bisect", "collections", "decimal", "fractions", "functools", "heapq", "itertools", "math", "operator", "re", "statistics", "string", "typing"}
FORBIDDEN_CALLS = {"__build_class__", "__import__", "__loader__", "aiter", "anext", "breakpoint", "classmethod", "compile", "copyright", "credits", "delattr", "dir", "eval", "exec", "exit", "getattr", "globals", "hasattr", "help", "id", "input", "issubclass", "license", "locals", "memoryview", "object", "open", "print", "property", "quit", "setattr", "staticmethod", "super", "vars"}
BASE_SAFE_BUILTINS = {"ArithmeticError": ArithmeticError, "Exception": Exception, "IndexError": IndexError, "KeyError": KeyError, "OverflowError": OverflowError, "RuntimeError": RuntimeError, "StopIteration": StopIteration, "TypeError": TypeError, "ValueError": ValueError, "ZeroDivisionError": ZeroDivisionError, "abs": abs, "all": all, "any": any, "ascii": ascii, "bin": bin, "bool": bool, "bytearray": bytearray, "bytes": bytes, "callable": callable, "chr": chr, "complex": complex, "dict": dict, "divmod": divmod, "enumerate": enumerate, "filter": filter, "float": float, "format": format, "frozenset": frozenset, "hash": hash, "hex": hex, "int": int, "isinstance": isinstance, "iter": iter, "len": len, "list": list, "map": map, "max": max, "min": min, "next": next, "oct": oct, "ord": ord, "pow": pow, "range": range, "repr": repr, "reversed": reversed, "round": round, "set": set, "slice": slice, "sorted": sorted, "str": str, "sum": sum, "tuple": tuple, "zip": zip}
SAFE_BUILTIN_KEYS = sorted(list(BASE_SAFE_BUILTINS.keys()) + ["type"])
DISALLOWED_PUBLIC_BUILTINS = sorted(
    name for name in dir(_py_builtins)
    if not name.startswith("__") and name not in SAFE_BUILTIN_KEYS
)


def _collect_identifiers(tree, code: str) -> set:
    used = set(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", code))
    for node in ast.walk(tree):
        for _, val in ast.iter_fields(node):
            if type(val) is str:
                used.add(val)
            elif type(val) in (list, tuple):
                for item in val:
                    if type(item) is str:
                        used.add(item)
    return used


def _fresh_name(prefix: str, used: set) -> str:
    idx = 0
    while True:
        cand = f"{prefix}_{idx}"
        if cand not in used:
            used.add(cand)
            return cand
        idx += 1


class _ExceptRewriter(ast.NodeTransformer):
    """Wrap ExceptHandler.type with a hygienic runtime resolver so traps resolve to
    real built-in exceptions while user-redefined names preserve Python semantics."""
    def __init__(self, resolve_name: str):
        self.resolve_name = resolve_name

    def visit_ExceptHandler(self, node):
        self.generic_visit(node)
        if node.type is not None:
            node.type = ast.copy_location(
                ast.Call(ast.Name(self.resolve_name, ast.Load()), [node.type], []),
                node.type,
            )
        return node


def _check_ast(code: str):
    tree = ast.parse(code)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] not in ALLOWED_IMPORTS:
                    return None
        elif isinstance(node, ast.ImportFrom):
            if node.level != 0 or not node.module or node.module.split(".")[0] not in ALLOWED_IMPORTS:
                return None
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                if node.func.id in FORBIDDEN_CALLS:
                    return None
                if node.func.id == "type":
                    if len(node.args) != 1 or len(node.keywords) > 0 or isinstance(node.args[0], ast.Starred):
                        return None
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("__") and node.attr.endswith("__"):
                return None
    return tree


def _run_with_limit(fn, args, max_steps=MAX_STEPS):
    steps = [0]
    step_exceeded = [False]

    def _tracer(frame, event, arg):
        if event == "line" and frame.f_code.co_filename == "<submission>":
            steps[0] += 1
            if steps[0] > max_steps:
                step_exceeded[0] = True
                raise RuntimeError("step limit exceeded")
        return _tracer

    old = sys.gettrace()
    sys.settrace(_tracer)
    try:
        out = fn(*args)
        return out, step_exceeded[0]
    finally:
        sys.settrace(old)


def grade(response_text: str) -> int:
    if type(response_text) is not str:
        return 0
    if response_text.count(START) != 1 or response_text.count(END) != 1:
        return 0
    left = response_text.index(START) + len(START)
    right = response_text.index(END)
    if left >= right:
        return 0
    code = response_text[left:right]
    if not code.strip() or FENCE_RE.search(code):
        return 0
    try:
        tree = _check_ast(code)
        if tree is None:
            return 0
        used_names = _collect_identifiers(tree, code)
        resolve_name = _fresh_name("__resolve_except", used_names)
        tree = _ExceptRewriter(resolve_name).visit(tree)
        ast.fix_missing_locations(tree)

        violation = [False]

        class _DisallowedTypeProxy:
            def __init__(self, orig_type):
                self._orig_type = orig_type

            def __call__(self, *args, **kwargs):
                violation[0] = True
                raise RuntimeError(f"disallowed builtin type call: {self._orig_type.__name__}")

            def __repr__(self):
                return repr(self._orig_type)

        def _safe_type(*args, **kwargs):
            if len(args) != 1 or kwargs:
                violation[0] = True
                raise TypeError("type() takes exactly 1 argument")
            t = type(args[0])
            if getattr(t, "__module__", None) == "builtins" and t.__name__ not in SAFE_BUILTIN_KEYS:
                return _DisallowedTypeProxy(t)
            return t

        def _safe_import(name, globals=None, locals=None, fromlist=(), level=0):
            root = name.split(".")[0]
            if level != 0 or root not in ALLOWED_IMPORTS:
                violation[0] = True
                raise ImportError("disallowed import")
            return __import__(name, globals, locals, fromlist, level)

        trap_to_orig_exc = {}

        def _make_trap(bname):
            def _trap(*args, **kwargs):
                violation[0] = True
                raise RuntimeError(f"disallowed builtin: {bname}")
            return _trap

        def _resolve_except(val):
            if val in trap_to_orig_exc:
                return trap_to_orig_exc[val]
            if type(val) is tuple:
                return tuple(_resolve_except(x) for x in val)
            return val

        builtins_map = dict(BASE_SAFE_BUILTINS)
        builtins_map["type"] = _safe_type
        builtins_map["__import__"] = _safe_import
        builtins_map[resolve_name] = _resolve_except
        for bname in DISALLOWED_PUBLIC_BUILTINS:
            trap_fn = _make_trap(bname)
            builtins_map[bname] = trap_fn
            obj = getattr(_py_builtins, bname, None)
            if isinstance(obj, type) and issubclass(obj, BaseException):
                trap_to_orig_exc[trap_fn] = obj

        ns = {"__builtins__": builtins_map}
        exec(compile(tree, "<submission>", "exec"), ns, ns)
        if violation[0]:
            return 0
        fn = ns.get(FUNC_NAME)
        if not callable(fn):
            return 0
        score = 0
        for pts, case_list in GROUPS:
            group_ok = True
            for raw_args, expected in case_list:
                args_copy = copy.deepcopy(raw_args)
                out, step_exceeded = _run_with_limit(fn, args_copy)
                if violation[0]:
                    return 0
                if step_exceeded:
                    group_ok = False
                    continue
                if type(out) is not float or not math.isfinite(out):
                    return 0
                if not math.isclose(out, expected, rel_tol=1e-9, abs_tol=1e-9):
                    group_ok = False
            if group_ok:
                score += pts
        return score
    except Exception:
        return 0
