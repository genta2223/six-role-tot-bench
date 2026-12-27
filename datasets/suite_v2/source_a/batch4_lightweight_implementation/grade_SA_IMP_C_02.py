# grade_SA_IMP_C_02.py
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
    entry = 'simulate_lru'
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
        cases = [('test_01', 10, (2, []), {'gets': [], 'final_keys': []}), ('test_02', 10, (1, [['put', 'a', 1], ['get', 'a'], ['put', 'b', 2], ['get', 'a'], ['get', 'b']]), {'gets': [1, -1, 2], 'final_keys': ['b']}), ('test_03', 10, (2, [['put', 'a', 1], ['put', 'b', 2], ['get', 'a'], ['put', 'c', 3], ['get', 'b'], ['get', 'c']]), {'gets': [1, -1, 3], 'final_keys': ['c', 'a']}), ('test_04', 10, (2, [['put', 'a', 1], ['put', 'b', 2], ['put', 'a', 10], ['put', 'c', 3], ['get', 'a'], ['get', 'b']]), {'gets': [10, -1], 'final_keys': ['a', 'c']}), ('test_05', 10, (3, [['get', 'x'], ['put', 'a', 1], ['get', 'x'], ['put', 'b', 2], ['put', 'c', 3], ['put', 'd', 4], ['get', 'a']]), {'gets': [-1, -1, -1], 'final_keys': ['d', 'c', 'b']}), ('test_06', 10, (2, [['put', 'a', 1], ['put', 'b', 2], ['get', 'b'], ['get', 'a'], ['put', 'c', 3], ['get', 'b']]), {'gets': [2, 1, -1], 'final_keys': ['c', 'a']}), ('test_07', 10, (3, [['put', 'k1', 10], ['put', 'k2', 20], ['put', 'k3', 30], ['get', 'k1'], ['put', 'k2', 25], ['put', 'k4', 40], ['get', 'k3']]), {'gets': [10, -1], 'final_keys': ['k4', 'k2', 'k1']}), ('test_08', 10, (2, [['put', 'z', -5], ['put', 'a', 0], ['get', 'z'], ['get', 'a'], ['put', 'm', 99]]), {'gets': [-5, 0], 'final_keys': ['m', 'a']}), ('test_09', 10, (4, [['put', 'k0', 0], ['put', 'k1', 10], ['put', 'k2', 20], ['put', 'k3', 30], ['put', 'k4', 40], ['put', 'k5', 50], ['get', 'k0'], ['get', 'k1'], ['get', 'k2'], ['get', 'k3'], ['get', 'k4'], ['get', 'k5']]), {'gets': [-1, -1, 20, 30, 40, 50], 'final_keys': ['k5', 'k4', 'k3', 'k2']}), ('test_10', 10, (15, [['get', 'k0'], ['put', 'k7', 1], ['put', 'k14', 2], ['get', 'k3'], ['put', 'k28', 4], ['put', 'k5', 5], ['get', 'k6'], ['put', 'k19', 7], ['put', 'k26', 8], ['get', 'k9'], ['put', 'k10', 10], ['put', 'k17', 11], ['get', 'k12'], ['put', 'k1', 13], ['put', 'k8', 14], ['get', 'k15'], ['put', 'k22', 16], ['put', 'k29', 17], ['get', 'k18'], ['put', 'k13', 19], ['put', 'k20', 20], ['get', 'k21'], ['put', 'k4', 22], ['put', 'k11', 23], ['get', 'k24'], ['put', 'k25', 25], ['put', 'k2', 26], ['get', 'k2'], ['put', 'k16', 28], ['put', 'k23', 29], ['get', 'k5'], ['put', 'k7', 31], ['put', 'k14', 32], ['get', 'k8'], ['put', 'k28', 34], ['put', 'k5', 35], ['get', 'k11'], ['put', 'k19', 37], ['put', 'k26', 38], ['get', 'k14'], ['put', 'k10', 40], ['put', 'k17', 41], ['get', 'k17'], ['put', 'k1', 43], ['put', 'k8', 44], ['get', 'k20'], ['put', 'k22', 46], ['put', 'k29', 47], ['get', 'k23'], ['put', 'k13', 49], ['put', 'k20', 50], ['get', 'k1'], ['put', 'k4', 52], ['put', 'k11', 53], ['get', 'k4'], ['put', 'k25', 55], ['put', 'k2', 56], ['get', 'k7'], ['put', 'k16', 58], ['put', 'k23', 59], ['get', 'k10'], ['put', 'k7', 61], ['put', 'k14', 62], ['get', 'k13'], ['put', 'k28', 64], ['put', 'k5', 65], ['get', 'k16'], ['put', 'k19', 67], ['put', 'k26', 68], ['get', 'k19'], ['put', 'k10', 70], ['put', 'k17', 71], ['get', 'k22'], ['put', 'k1', 73], ['put', 'k8', 74], ['get', 'k0'], ['put', 'k22', 76], ['put', 'k29', 77], ['get', 'k3'], ['put', 'k13', 79], ['put', 'k20', 80], ['get', 'k6'], ['put', 'k4', 82], ['put', 'k11', 83], ['get', 'k9'], ['put', 'k25', 85], ['put', 'k2', 86], ['get', 'k12'], ['put', 'k16', 88], ['put', 'k23', 89], ['get', 'k15'], ['put', 'k7', 91], ['put', 'k14', 92], ['get', 'k18'], ['put', 'k28', 94], ['put', 'k5', 95], ['get', 'k21'], ['put', 'k19', 97], ['put', 'k26', 98], ['get', 'k24'], ['put', 'k10', 100], ['put', 'k17', 101], ['get', 'k2'], ['put', 'k1', 103], ['put', 'k8', 104], ['get', 'k5'], ['put', 'k22', 106], ['put', 'k29', 107], ['get', 'k8'], ['put', 'k13', 109], ['put', 'k20', 110], ['get', 'k11'], ['put', 'k4', 112], ['put', 'k11', 113], ['get', 'k14'], ['put', 'k25', 115], ['put', 'k2', 116], ['get', 'k17'], ['put', 'k16', 118], ['put', 'k23', 119], ['get', 'k20'], ['put', 'k7', 121], ['put', 'k14', 122], ['get', 'k23'], ['put', 'k28', 124], ['put', 'k5', 125], ['get', 'k1'], ['put', 'k19', 127], ['put', 'k26', 128], ['get', 'k4'], ['put', 'k10', 130], ['put', 'k17', 131], ['get', 'k7'], ['put', 'k1', 133], ['put', 'k8', 134], ['get', 'k10'], ['put', 'k22', 136], ['put', 'k29', 137], ['get', 'k13'], ['put', 'k13', 139], ['put', 'k20', 140], ['get', 'k16'], ['put', 'k4', 142], ['put', 'k11', 143], ['get', 'k19'], ['put', 'k25', 145], ['put', 'k2', 146], ['get', 'k22'], ['put', 'k16', 148], ['put', 'k23', 149], ['get', 'k0'], ['put', 'k7', 151], ['put', 'k14', 152], ['get', 'k3'], ['put', 'k28', 154], ['put', 'k5', 155], ['get', 'k6'], ['put', 'k19', 157], ['put', 'k26', 158], ['get', 'k9'], ['put', 'k10', 160], ['put', 'k17', 161], ['get', 'k12'], ['put', 'k1', 163], ['put', 'k8', 164], ['get', 'k15'], ['put', 'k22', 166], ['put', 'k29', 167], ['get', 'k18'], ['put', 'k13', 169], ['put', 'k20', 170], ['get', 'k21'], ['put', 'k4', 172], ['put', 'k11', 173], ['get', 'k24'], ['put', 'k25', 175], ['put', 'k2', 176], ['get', 'k2'], ['put', 'k16', 178], ['put', 'k23', 179], ['get', 'k5'], ['put', 'k7', 181], ['put', 'k14', 182], ['get', 'k8'], ['put', 'k28', 184], ['put', 'k5', 185], ['get', 'k11'], ['put', 'k19', 187], ['put', 'k26', 188], ['get', 'k14'], ['put', 'k10', 190], ['put', 'k17', 191], ['get', 'k17'], ['put', 'k1', 193], ['put', 'k8', 194], ['get', 'k20'], ['put', 'k22', 196], ['put', 'k29', 197], ['get', 'k23'], ['put', 'k13', 199], ['put', 'k20', 200], ['get', 'k1'], ['put', 'k4', 202], ['put', 'k11', 203], ['get', 'k4'], ['put', 'k25', 205], ['put', 'k2', 206], ['get', 'k7'], ['put', 'k16', 208], ['put', 'k23', 209], ['get', 'k10'], ['put', 'k7', 211], ['put', 'k14', 212], ['get', 'k13'], ['put', 'k28', 214], ['put', 'k5', 215], ['get', 'k16'], ['put', 'k19', 217], ['put', 'k26', 218], ['get', 'k19'], ['put', 'k10', 220], ['put', 'k17', 221], ['get', 'k22'], ['put', 'k1', 223], ['put', 'k8', 224], ['get', 'k0'], ['put', 'k22', 226], ['put', 'k29', 227], ['get', 'k3'], ['put', 'k13', 229], ['put', 'k20', 230], ['get', 'k6'], ['put', 'k4', 232], ['put', 'k11', 233], ['get', 'k9'], ['put', 'k25', 235], ['put', 'k2', 236], ['get', 'k12'], ['put', 'k16', 238], ['put', 'k23', 239], ['get', 'k15'], ['put', 'k7', 241], ['put', 'k14', 242], ['get', 'k18'], ['put', 'k28', 244], ['put', 'k5', 245], ['get', 'k21'], ['put', 'k19', 247], ['put', 'k26', 248], ['get', 'k24'], ['put', 'k10', 250], ['put', 'k17', 251], ['get', 'k2'], ['put', 'k1', 253], ['put', 'k8', 254], ['get', 'k5'], ['put', 'k22', 256], ['put', 'k29', 257], ['get', 'k8'], ['put', 'k13', 259], ['put', 'k20', 260], ['get', 'k11'], ['put', 'k4', 262], ['put', 'k11', 263], ['get', 'k14'], ['put', 'k25', 265], ['put', 'k2', 266], ['get', 'k17'], ['put', 'k16', 268], ['put', 'k23', 269], ['get', 'k20'], ['put', 'k7', 271], ['put', 'k14', 272], ['get', 'k23'], ['put', 'k28', 274], ['put', 'k5', 275], ['get', 'k1'], ['put', 'k19', 277], ['put', 'k26', 278], ['get', 'k4'], ['put', 'k10', 280], ['put', 'k17', 281], ['get', 'k7'], ['put', 'k1', 283], ['put', 'k8', 284], ['get', 'k10'], ['put', 'k22', 286], ['put', 'k29', 287], ['get', 'k13'], ['put', 'k13', 289], ['put', 'k20', 290], ['get', 'k16'], ['put', 'k4', 292], ['put', 'k11', 293], ['get', 'k19'], ['put', 'k25', 295], ['put', 'k2', 296], ['get', 'k22'], ['put', 'k16', 298], ['put', 'k23', 299], ['get', 'k0'], ['put', 'k7', 301], ['put', 'k14', 302], ['get', 'k3'], ['put', 'k28', 304], ['put', 'k5', 305], ['get', 'k6'], ['put', 'k19', 307], ['put', 'k26', 308], ['get', 'k9'], ['put', 'k10', 310], ['put', 'k17', 311], ['get', 'k12'], ['put', 'k1', 313], ['put', 'k8', 314], ['get', 'k15'], ['put', 'k22', 316], ['put', 'k29', 317], ['get', 'k18'], ['put', 'k13', 319], ['put', 'k20', 320], ['get', 'k21'], ['put', 'k4', 322], ['put', 'k11', 323], ['get', 'k24'], ['put', 'k25', 325], ['put', 'k2', 326], ['get', 'k2'], ['put', 'k16', 328], ['put', 'k23', 329], ['get', 'k5'], ['put', 'k7', 331], ['put', 'k14', 332], ['get', 'k8'], ['put', 'k28', 334], ['put', 'k5', 335], ['get', 'k11'], ['put', 'k19', 337], ['put', 'k26', 338], ['get', 'k14'], ['put', 'k10', 340], ['put', 'k17', 341], ['get', 'k17'], ['put', 'k1', 343], ['put', 'k8', 344], ['get', 'k20'], ['put', 'k22', 346], ['put', 'k29', 347], ['get', 'k23'], ['put', 'k13', 349], ['put', 'k20', 350], ['get', 'k1'], ['put', 'k4', 352], ['put', 'k11', 353], ['get', 'k4'], ['put', 'k25', 355], ['put', 'k2', 356], ['get', 'k7'], ['put', 'k16', 358], ['put', 'k23', 359], ['get', 'k10'], ['put', 'k7', 361], ['put', 'k14', 362], ['get', 'k13'], ['put', 'k28', 364], ['put', 'k5', 365], ['get', 'k16'], ['put', 'k19', 367], ['put', 'k26', 368], ['get', 'k19'], ['put', 'k10', 370], ['put', 'k17', 371], ['get', 'k22'], ['put', 'k1', 373], ['put', 'k8', 374], ['get', 'k0'], ['put', 'k22', 376], ['put', 'k29', 377], ['get', 'k3'], ['put', 'k13', 379], ['put', 'k20', 380], ['get', 'k6'], ['put', 'k4', 382], ['put', 'k11', 383], ['get', 'k9'], ['put', 'k25', 385], ['put', 'k2', 386], ['get', 'k12'], ['put', 'k16', 388], ['put', 'k23', 389], ['get', 'k15'], ['put', 'k7', 391], ['put', 'k14', 392], ['get', 'k18'], ['put', 'k28', 394], ['put', 'k5', 395], ['get', 'k21'], ['put', 'k19', 397], ['put', 'k26', 398], ['get', 'k24'], ['put', 'k10', 400], ['put', 'k17', 401], ['get', 'k2'], ['put', 'k1', 403], ['put', 'k8', 404], ['get', 'k5'], ['put', 'k22', 406], ['put', 'k29', 407], ['get', 'k8'], ['put', 'k13', 409], ['put', 'k20', 410], ['get', 'k11'], ['put', 'k4', 412], ['put', 'k11', 413], ['get', 'k14'], ['put', 'k25', 415], ['put', 'k2', 416], ['get', 'k17'], ['put', 'k16', 418], ['put', 'k23', 419], ['get', 'k20'], ['put', 'k7', 421], ['put', 'k14', 422], ['get', 'k23'], ['put', 'k28', 424], ['put', 'k5', 425], ['get', 'k1'], ['put', 'k19', 427], ['put', 'k26', 428], ['get', 'k4'], ['put', 'k10', 430], ['put', 'k17', 431], ['get', 'k7'], ['put', 'k1', 433], ['put', 'k8', 434], ['get', 'k10'], ['put', 'k22', 436], ['put', 'k29', 437], ['get', 'k13'], ['put', 'k13', 439], ['put', 'k20', 440], ['get', 'k16'], ['put', 'k4', 442], ['put', 'k11', 443], ['get', 'k19'], ['put', 'k25', 445], ['put', 'k2', 446], ['get', 'k22'], ['put', 'k16', 448], ['put', 'k23', 449], ['get', 'k0'], ['put', 'k7', 451], ['put', 'k14', 452], ['get', 'k3'], ['put', 'k28', 454], ['put', 'k5', 455], ['get', 'k6'], ['put', 'k19', 457], ['put', 'k26', 458], ['get', 'k9'], ['put', 'k10', 460], ['put', 'k17', 461], ['get', 'k12'], ['put', 'k1', 463], ['put', 'k8', 464], ['get', 'k15'], ['put', 'k22', 466], ['put', 'k29', 467], ['get', 'k18'], ['put', 'k13', 469], ['put', 'k20', 470], ['get', 'k21'], ['put', 'k4', 472], ['put', 'k11', 473], ['get', 'k24'], ['put', 'k25', 475], ['put', 'k2', 476], ['get', 'k2'], ['put', 'k16', 478], ['put', 'k23', 479], ['get', 'k5'], ['put', 'k7', 481], ['put', 'k14', 482], ['get', 'k8'], ['put', 'k28', 484], ['put', 'k5', 485], ['get', 'k11'], ['put', 'k19', 487], ['put', 'k26', 488], ['get', 'k14'], ['put', 'k10', 490], ['put', 'k17', 491], ['get', 'k17'], ['put', 'k1', 493], ['put', 'k8', 494], ['get', 'k20'], ['put', 'k22', 496], ['put', 'k29', 497], ['get', 'k23'], ['put', 'k13', 499], ['put', 'k20', 500], ['get', 'k1'], ['put', 'k4', 502], ['put', 'k11', 503], ['get', 'k4'], ['put', 'k25', 505], ['put', 'k2', 506], ['get', 'k7'], ['put', 'k16', 508], ['put', 'k23', 509], ['get', 'k10'], ['put', 'k7', 511], ['put', 'k14', 512], ['get', 'k13'], ['put', 'k28', 514], ['put', 'k5', 515], ['get', 'k16'], ['put', 'k19', 517], ['put', 'k26', 518], ['get', 'k19'], ['put', 'k10', 520], ['put', 'k17', 521], ['get', 'k22'], ['put', 'k1', 523], ['put', 'k8', 524], ['get', 'k0'], ['put', 'k22', 526], ['put', 'k29', 527], ['get', 'k3'], ['put', 'k13', 529], ['put', 'k20', 530], ['get', 'k6'], ['put', 'k4', 532], ['put', 'k11', 533], ['get', 'k9'], ['put', 'k25', 535], ['put', 'k2', 536], ['get', 'k12'], ['put', 'k16', 538], ['put', 'k23', 539], ['get', 'k15'], ['put', 'k7', 541], ['put', 'k14', 542], ['get', 'k18'], ['put', 'k28', 544], ['put', 'k5', 545], ['get', 'k21'], ['put', 'k19', 547], ['put', 'k26', 548], ['get', 'k24'], ['put', 'k10', 550], ['put', 'k17', 551], ['get', 'k2'], ['put', 'k1', 553], ['put', 'k8', 554], ['get', 'k5'], ['put', 'k22', 556], ['put', 'k29', 557], ['get', 'k8'], ['put', 'k13', 559], ['put', 'k20', 560], ['get', 'k11'], ['put', 'k4', 562], ['put', 'k11', 563], ['get', 'k14'], ['put', 'k25', 565], ['put', 'k2', 566], ['get', 'k17'], ['put', 'k16', 568], ['put', 'k23', 569], ['get', 'k20'], ['put', 'k7', 571], ['put', 'k14', 572], ['get', 'k23'], ['put', 'k28', 574], ['put', 'k5', 575], ['get', 'k1'], ['put', 'k19', 577], ['put', 'k26', 578], ['get', 'k4'], ['put', 'k10', 580], ['put', 'k17', 581], ['get', 'k7'], ['put', 'k1', 583], ['put', 'k8', 584], ['get', 'k10'], ['put', 'k22', 586], ['put', 'k29', 587], ['get', 'k13'], ['put', 'k13', 589], ['put', 'k20', 590], ['get', 'k16'], ['put', 'k4', 592], ['put', 'k11', 593], ['get', 'k19'], ['put', 'k25', 595], ['put', 'k2', 596], ['get', 'k22'], ['put', 'k16', 598], ['put', 'k23', 599]]), {'gets': [-1, -1, -1, -1, -1, -1, -1, -1, -1, 26, -1, 14, 23, 32, 41, -1, 29, 43, 52, -1, 40, 49, 58, 67, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, 86, 95, 104, -1, -1, 101, 110, 119, -1, 112, 121, 130, -1, -1, 127, 136, -1, -1, -1, -1, -1, -1, -1, -1, -1, 176, -1, 164, 173, 182, 191, -1, 179, 193, 202, -1, 190, 199, 208, 217, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, 236, 245, 254, -1, -1, 251, 260, 269, -1, 262, 271, 280, -1, -1, 277, 286, -1, -1, -1, -1, -1, -1, -1, -1, -1, 326, -1, 314, 323, 332, 341, -1, 329, 343, 352, -1, 340, 349, 358, 367, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, 386, 395, 404, -1, -1, 401, 410, 419, -1, 412, 421, 430, -1, -1, 427, 436, -1, -1, -1, -1, -1, -1, -1, -1, -1, 476, -1, 464, 473, 482, 491, -1, 479, 493, 502, -1, 490, 499, 508, 517, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, 536, 545, 554, -1, -1, 551, 560, 569, -1, 562, 571, 580, -1, -1, 577, 586], 'final_keys': ['k23', 'k16', 'k22', 'k2', 'k25', 'k19', 'k11', 'k4', 'k20', 'k13', 'k29', 'k10', 'k8', 'k1', 'k7']})]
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
