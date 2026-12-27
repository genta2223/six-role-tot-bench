# grade_SA_IMP_C_01.py
"""In-process functional grader. AST filtering is not a security sandbox.
Run untrusted code only in a separate resource-limited environment.
"""
import ast
import bisect
import collections
import decimal
import fractions
import functools
import heapq
import itertools
import math
import operator
import statistics
import typing
from copy import deepcopy
from types import SimpleNamespace, FunctionType


def grade(response_text: str) -> int:
    start, stop = "<<<FINAL_SUBMISSION>>>", "<<<END_FINAL_SUBMISSION>>>"
    entry = 'lex_min_lis'
    exports = {
        "bisect": "bisect bisect_left bisect_right insort insort_left insort_right",
        "collections": "deque defaultdict Counter OrderedDict namedtuple",
        "fractions": "Fraction",
        "decimal": "Decimal Context getcontext setcontext localcontext ROUND_HALF_EVEN ROUND_DOWN ROUND_UP ROUND_HALF_UP ROUND_FLOOR ROUND_CEILING",
        "functools": "reduce cache lru_cache partial cmp_to_key",
        "heapq": "heappush heappop heapify heappushpop heapreplace nlargest nsmallest merge",
        "itertools": "accumulate chain combinations groupby islice pairwise product repeat zip_longest",
        "math": "ceil floor trunc gcd lcm inf nan isfinite isclose prod sqrt fabs fsum copysign",
        "operator": "itemgetter add sub index",
        "statistics": "mean fmean variance pvariance stdev pstdev median",
        "typing": "Any List Tuple Union Dict Optional Set Sequence Mapping Iterable Iterator DefaultDict Deque Callable Literal TypeVar",
    }
    blocked = set("os sys subprocess shutil socket pathlib importlib builtins open eval exec compile input breakpoint globals locals vars dir getattr setattr delattr hasattr help exit quit memoryview id hash print".split())

    def safe_import(name, globals=None, locals=None, fromlist=(), level=0):
        if level or name not in exports:
            raise ImportError
        module = modules[name]
        return SimpleNamespace(**{k: getattr(module, k) for k in exports[name].split() if hasattr(module, k)})

    def check_result(value, target):
        if type(value) is not type(target):
            return False
        if type(target) in (tuple, list):
            return len(value) == len(target) and all(check_result(x, y) for x, y in zip(value, target))
        if type(target) is dict:
            return value.keys() == target.keys() and all(check_result(value[k], target[k]) for k in target)
        return value == target

    def multiply(x, y):
        for seq, n in ((x, y), (y, x)):
            if isinstance(seq, (str, list, tuple, bytes)) and isinstance(n, int) and len(seq) * n > 2000000:
                raise MemoryError
        return x * y

    class Guard(ast.NodeTransformer):
        def visit_BinOp(self, node):
            self.generic_visit(node)
            if isinstance(node.op, ast.Mult):
                return ast.copy_location(ast.Call(ast.Name("__mul_guard", ast.Load()), [node.left, node.right], []), node)
            return node

        def visit_For(self, node):
            self.generic_visit(node)
            node.iter = ast.Call(ast.Name("__iter_guard", ast.Load()), [node.iter], [])
            return node

        visit_comprehension = visit_For

        def visit_While(self, node):
            self.generic_visit(node)
            node.body.insert(0, ast.Expr(ast.Call(ast.Name("__tick", ast.Load()), [], [])))
            return node

    try:
        if type(response_text) is not str or response_text.count(start) != 1 or response_text.count(stop) != 1:
            return 0
        left, right = response_text.index(start) + len(start), response_text.index(stop)
        src = response_text[left:right].strip("\r\n")
        if left >= right or not src.strip() or "```" in src or "~~~" in src:
            return 0
        tree = ast.parse(src)
        if not any(isinstance(n, ast.FunctionDef) and n.name == entry for n in tree.body):
            return 0
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                if any(a.name not in exports for a in node.names):
                    return 0
            if isinstance(node, ast.ImportFrom):
                if node.level or node.module not in exports or any(a.name not in exports[node.module].split() for a in node.names):
                    return 0
            if isinstance(node, (ast.AsyncFunctionDef, ast.AsyncFor, ast.AsyncWith)):
                return 0
            if isinstance(node, ast.Attribute) and (node.attr.startswith("_") or node.attr in blocked or node.attr in ("format_map", "gi_frame", "gi_code", "send", "throw")):
                return 0
            if isinstance(node, ast.Name) and (node.id.startswith("__") or node.id in blocked):
                return 0
            if isinstance(node, ast.alias) and (node.asname or "").startswith("__"):
                return 0
        code = compile(ast.fix_missing_locations(Guard().visit(tree)), "<submission>", "exec", dont_inherit=True, optimize=0)
        modules = {k: globals()[k] for k in exports}
        import builtins
        names = "abs all any bool dict divmod enumerate filter float frozenset int isinstance iter len list map max min next ord chr pow range reversed round set slice sorted str sum tuple type zip Exception ArithmeticError IndexError KeyError RuntimeError StopIteration TypeError ValueError ZeroDivisionError object super"
        base = {k: getattr(builtins, k) for k in names.split()}
        base["__import__"] = safe_import
        cases = [('test_01', 10, ([],), {'length': 0, 'sequence': []}), ('test_02', 10, ([42],), {'length': 1, 'sequence': [42]}), ('test_03', 10, ([5, 4, 3, 2, 1],), {'length': 1, 'sequence': [1]}), ('test_04', 10, ([7, 7, 7, 7],), {'length': 1, 'sequence': [7]}), ('test_05', 10, ([2, 5, 1, 3, 4],), {'length': 3, 'sequence': [1, 3, 4]}), ('test_06', 10, ([1, 2, 1, 3],), {'length': 3, 'sequence': [1, 2, 3]}), ('test_07', 10, ([10, 9, 2, 5, 3, 7, 101, 18],), {'length': 4, 'sequence': [2, 3, 7, 18]}), ('test_08', 10, ([-5, -2, -6, -3, -1, -4, 0],), {'length': 4, 'sequence': [-6, -3, -1, 0]}), ('test_09', 10, ([3, 1, 4, 1, 5, 9, 2, 6, 5, 3, 5, 8],), {'length': 5, 'sequence': [1, 2, 3, 5, 8]}), ('test_10', 10, ([-37, 0, 37, -23, 14, -46, -9, 28, -32, 5, 42, -18, 19, -41, -4, 33, -27, 10, 47, -13, 24, -36, 1, 38, -22, 15, -45, -8, 29, -31, 6, 43, -17, 20, -40, -3, 34, -26, 11, 48, -12, 25, -35, 2, 39, -21, 16, -44, -7, 30, -30, 7, 44, -16, 21, -39, -2, 35, -25, 12, -48, -11, 26, -34, 3, 40, -20, 17, -43, -6, 31, -29, 8, 45, -15, 22, -38, -1, 36, -24, 13, -47, -10, 27, -33, 4, 41, -19, 18, -42, -5, 32, -28, 9, 46, -14, 23, -37, 0, 37, -23, 14, -46, -9, 28, -32, 5, 42, -18, 19, -41, -4, 33, -27, 10, 47, -13, 24, -36, 1, 38, -22, 15, -45, -8, 29, -31, 6, 43, -17, 20, -40, -3, 34, -26, 11, 48, -12, 25, -35, 2, 39, -21, 16, -44, -7, 30, -30, 7, 44, -16, 21, -39, -2, 35, -25, 12, -48, -11, 26, -34, 3, 40, -20, 17, -43, -6, 31, -29, 8, 45, -15, 22, -38, -1, 36, -24, 13, -47, -10],), {'length': 20, 'sequence': [-46, -45, -40, -35, -30, -25, -20, -15, -10, -5, 0, 5, 10, 15, 20, 25, 30, 35, 40, 45]})]
        score = 0
        for case_id, points, args, expected in cases:
            budget = 2000000

            def tick():
                nonlocal budget
                budget -= 1
                if budget < 0:
                    raise RuntimeError

            def bounded(items):
                if isinstance(items, range) and len(items) > 2000000:
                    raise MemoryError
                for item in items:
                    tick()
                    yield item

            env = {
                "__builtins__": base.copy(),
                "__name__": "submission",
                "__mul_guard": multiply,
                "__iter_guard": bounded,
                "__tick": tick,
            }
            try:
                with decimal.localcontext(decimal.Context(prec=28, rounding=decimal.ROUND_HALF_EVEN)):
                    exec(code, env)
                    fn = env.get(entry)
                    if type(fn) is not FunctionType or fn.__globals__ is not env:
                        return 0
                    result = fn(*deepcopy(args))
                    if check_result(result, expected):
                        score += points
            except BaseException:
                continue
        return score
    except BaseException:
        return 0
