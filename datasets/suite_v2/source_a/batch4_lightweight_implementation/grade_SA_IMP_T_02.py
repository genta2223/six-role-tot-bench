# grade_SA_IMP_T_02.py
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
    entry = 'topo_sort_lex'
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
        cases = [('test_01', 10, ([], []), []), ('test_02', 10, (['a'], []), ['a']), ('test_03', 10, (['a'], [('a', 'a')]), None), ('test_04', 10, (['a', 'b'], [('a', 'b'), ('b', 'a')]), None), ('test_05', 10, (['c', 'a', 'b'], [('c', 'b'), ('a', 'b')]), ['a', 'c', 'b']), ('test_06', 10, (['d', 'c', 'b', 'a'], [('d', 'a'), ('c', 'b')]), ['c', 'b', 'd', 'a']), ('test_07', 10, (['a', 'b', 'c', 'd'], [('a', 'b'), ('a', 'b'), ('a', 'b'), ('b', 'c'), ('c', 'd')]), ['a', 'b', 'c', 'd']), ('test_08', 10, (['x', 'y', 'z', 'w', 'v'], [('x', 'y'), ('y', 'z'), ('z', 'y'), ('w', 'v')]), None), ('test_09', 10, (['e', 'd', 'c', 'b', 'a', 'f'], [('e', 'a'), ('d', 'a'), ('c', 'b'), ('b', 'f'), ('a', 'f'), ('e', 'a')]), ['c', 'b', 'd', 'e', 'a', 'f']), ('test_10', 10, (['n000', 'n001', 'n002', 'n003', 'n004', 'n005', 'n006', 'n007', 'n008', 'n009', 'n010', 'n011', 'n012', 'n013', 'n014', 'n015', 'n016', 'n017', 'n018', 'n019', 'n020', 'n021', 'n022', 'n023', 'n024', 'n025', 'n026', 'n027', 'n028', 'n029', 'n030', 'n031', 'n032', 'n033', 'n034', 'n035', 'n036', 'n037', 'n038', 'n039', 'n040', 'n041', 'n042', 'n043', 'n044', 'n045', 'n046', 'n047', 'n048', 'n049', 'n050', 'n051', 'n052', 'n053', 'n054', 'n055', 'n056', 'n057', 'n058', 'n059', 'n060', 'n061', 'n062', 'n063', 'n064', 'n065', 'n066', 'n067', 'n068', 'n069', 'n070', 'n071', 'n072', 'n073', 'n074', 'n075', 'n076', 'n077', 'n078', 'n079', 'n080', 'n081', 'n082', 'n083', 'n084', 'n085', 'n086', 'n087', 'n088', 'n089', 'n090', 'n091', 'n092', 'n093', 'n094', 'n095', 'n096', 'n097', 'n098', 'n099', 'n100', 'n101', 'n102', 'n103', 'n104', 'n105', 'n106', 'n107', 'n108', 'n109', 'n110', 'n111', 'n112', 'n113', 'n114', 'n115', 'n116', 'n117', 'n118', 'n119', 'n120', 'n121', 'n122', 'n123', 'n124', 'n125', 'n126', 'n127', 'n128', 'n129', 'n130', 'n131', 'n132', 'n133', 'n134', 'n135', 'n136', 'n137', 'n138', 'n139', 'n140', 'n141', 'n142', 'n143', 'n144', 'n145', 'n146', 'n147', 'n148', 'n149', 'n150', 'n151', 'n152', 'n153', 'n154', 'n155', 'n156', 'n157', 'n158', 'n159', 'n160', 'n161', 'n162', 'n163', 'n164', 'n165', 'n166', 'n167', 'n168', 'n169', 'n170', 'n171', 'n172', 'n173', 'n174', 'n175', 'n176', 'n177', 'n178', 'n179', 'n180', 'n181', 'n182', 'n183', 'n184', 'n185', 'n186', 'n187', 'n188', 'n189', 'n190', 'n191', 'n192', 'n193', 'n194', 'n195', 'n196', 'n197', 'n198', 'n199', 'n200', 'n201', 'n202', 'n203', 'n204', 'n205', 'n206', 'n207', 'n208', 'n209', 'n210', 'n211', 'n212', 'n213', 'n214', 'n215', 'n216', 'n217', 'n218', 'n219', 'n220', 'n221', 'n222', 'n223', 'n224', 'n225', 'n226', 'n227', 'n228', 'n229', 'n230', 'n231', 'n232', 'n233', 'n234', 'n235', 'n236', 'n237', 'n238', 'n239', 'n240', 'n241', 'n242', 'n243', 'n244', 'n245', 'n246', 'n247', 'n248', 'n249'], [('n000', 'n001'), ('n002', 'n003'), ('n004', 'n005'), ('n006', 'n007'), ('n008', 'n009'), ('n010', 'n011'), ('n012', 'n013'), ('n014', 'n015'), ('n016', 'n017'), ('n018', 'n019'), ('n020', 'n021'), ('n022', 'n023'), ('n024', 'n025'), ('n026', 'n027'), ('n028', 'n029'), ('n030', 'n031'), ('n032', 'n033'), ('n034', 'n035'), ('n036', 'n037'), ('n038', 'n039'), ('n040', 'n041'), ('n042', 'n043'), ('n044', 'n045'), ('n046', 'n047'), ('n048', 'n049'), ('n050', 'n051'), ('n052', 'n053'), ('n054', 'n055'), ('n056', 'n057'), ('n058', 'n059'), ('n060', 'n061'), ('n062', 'n063'), ('n064', 'n065'), ('n066', 'n067'), ('n068', 'n069'), ('n070', 'n071'), ('n072', 'n073'), ('n074', 'n075'), ('n076', 'n077'), ('n078', 'n079'), ('n080', 'n081'), ('n082', 'n083'), ('n084', 'n085'), ('n086', 'n087'), ('n088', 'n089'), ('n090', 'n091'), ('n092', 'n093'), ('n094', 'n095'), ('n096', 'n097'), ('n098', 'n099'), ('n100', 'n101'), ('n102', 'n103'), ('n104', 'n105'), ('n106', 'n107'), ('n108', 'n109'), ('n110', 'n111'), ('n112', 'n113'), ('n114', 'n115'), ('n116', 'n117'), ('n118', 'n119'), ('n120', 'n121'), ('n122', 'n123'), ('n124', 'n125'), ('n126', 'n127'), ('n128', 'n129'), ('n130', 'n131'), ('n132', 'n133'), ('n134', 'n135'), ('n136', 'n137'), ('n138', 'n139'), ('n140', 'n141'), ('n142', 'n143'), ('n144', 'n145'), ('n146', 'n147'), ('n148', 'n149'), ('n150', 'n151'), ('n152', 'n153'), ('n154', 'n155'), ('n156', 'n157'), ('n158', 'n159'), ('n160', 'n161'), ('n162', 'n163'), ('n164', 'n165'), ('n166', 'n167'), ('n168', 'n169'), ('n170', 'n171'), ('n172', 'n173'), ('n174', 'n175'), ('n176', 'n177'), ('n178', 'n179'), ('n180', 'n181'), ('n182', 'n183'), ('n184', 'n185'), ('n186', 'n187'), ('n188', 'n189'), ('n190', 'n191'), ('n192', 'n193'), ('n194', 'n195'), ('n196', 'n197'), ('n198', 'n199'), ('n200', 'n201'), ('n202', 'n203'), ('n204', 'n205'), ('n206', 'n207'), ('n208', 'n209'), ('n210', 'n211'), ('n212', 'n213'), ('n214', 'n215'), ('n216', 'n217'), ('n218', 'n219'), ('n220', 'n221'), ('n222', 'n223'), ('n224', 'n225'), ('n226', 'n227'), ('n228', 'n229'), ('n230', 'n231'), ('n232', 'n233'), ('n234', 'n235'), ('n236', 'n237'), ('n238', 'n239'), ('n240', 'n241'), ('n242', 'n243'), ('n244', 'n245'), ('n246', 'n247'), ('n248', 'n249'), ('n000', 'n002'), ('n001', 'n003'), ('n002', 'n004'), ('n003', 'n005'), ('n004', 'n006'), ('n005', 'n007'), ('n006', 'n008'), ('n007', 'n009'), ('n008', 'n010'), ('n009', 'n011'), ('n010', 'n012'), ('n011', 'n013'), ('n012', 'n014'), ('n013', 'n015'), ('n014', 'n016'), ('n015', 'n017'), ('n016', 'n018'), ('n017', 'n019'), ('n018', 'n020'), ('n019', 'n021'), ('n020', 'n022'), ('n021', 'n023'), ('n022', 'n024'), ('n023', 'n025'), ('n024', 'n026'), ('n025', 'n027'), ('n026', 'n028'), ('n027', 'n029'), ('n028', 'n030'), ('n029', 'n031'), ('n030', 'n032'), ('n031', 'n033'), ('n032', 'n034'), ('n033', 'n035'), ('n034', 'n036'), ('n035', 'n037'), ('n036', 'n038'), ('n037', 'n039'), ('n038', 'n040'), ('n039', 'n041'), ('n040', 'n042'), ('n041', 'n043'), ('n042', 'n044'), ('n043', 'n045'), ('n044', 'n046'), ('n045', 'n047'), ('n046', 'n048'), ('n047', 'n049'), ('n048', 'n050'), ('n049', 'n051'), ('n050', 'n052'), ('n051', 'n053'), ('n052', 'n054'), ('n053', 'n055'), ('n054', 'n056'), ('n055', 'n057'), ('n056', 'n058'), ('n057', 'n059'), ('n058', 'n060'), ('n059', 'n061'), ('n060', 'n062'), ('n061', 'n063'), ('n062', 'n064'), ('n063', 'n065'), ('n064', 'n066'), ('n065', 'n067'), ('n066', 'n068'), ('n067', 'n069'), ('n068', 'n070'), ('n069', 'n071'), ('n070', 'n072'), ('n071', 'n073'), ('n072', 'n074'), ('n073', 'n075'), ('n074', 'n076'), ('n075', 'n077'), ('n076', 'n078'), ('n077', 'n079'), ('n078', 'n080'), ('n079', 'n081'), ('n080', 'n082'), ('n081', 'n083'), ('n082', 'n084'), ('n083', 'n085'), ('n084', 'n086'), ('n085', 'n087'), ('n086', 'n088'), ('n087', 'n089'), ('n088', 'n090'), ('n089', 'n091'), ('n090', 'n092'), ('n091', 'n093'), ('n092', 'n094'), ('n093', 'n095'), ('n094', 'n096'), ('n095', 'n097'), ('n096', 'n098'), ('n097', 'n099'), ('n098', 'n100'), ('n099', 'n101'), ('n100', 'n102'), ('n101', 'n103'), ('n102', 'n104'), ('n103', 'n105'), ('n104', 'n106'), ('n105', 'n107'), ('n106', 'n108'), ('n107', 'n109'), ('n108', 'n110'), ('n109', 'n111'), ('n110', 'n112'), ('n111', 'n113'), ('n112', 'n114'), ('n113', 'n115'), ('n114', 'n116'), ('n115', 'n117'), ('n116', 'n118'), ('n117', 'n119'), ('n118', 'n120'), ('n119', 'n121'), ('n120', 'n122'), ('n121', 'n123'), ('n122', 'n124'), ('n123', 'n125'), ('n124', 'n126'), ('n125', 'n127'), ('n126', 'n128'), ('n127', 'n129'), ('n128', 'n130'), ('n129', 'n131'), ('n130', 'n132'), ('n131', 'n133'), ('n132', 'n134'), ('n133', 'n135'), ('n134', 'n136'), ('n135', 'n137'), ('n136', 'n138'), ('n137', 'n139'), ('n138', 'n140'), ('n139', 'n141'), ('n140', 'n142'), ('n141', 'n143'), ('n142', 'n144'), ('n143', 'n145'), ('n144', 'n146'), ('n145', 'n147'), ('n146', 'n148'), ('n147', 'n149'), ('n148', 'n150'), ('n149', 'n151'), ('n150', 'n152'), ('n151', 'n153'), ('n152', 'n154'), ('n153', 'n155'), ('n154', 'n156'), ('n155', 'n157'), ('n156', 'n158'), ('n157', 'n159'), ('n158', 'n160'), ('n159', 'n161'), ('n160', 'n162'), ('n161', 'n163'), ('n162', 'n164'), ('n163', 'n165'), ('n164', 'n166'), ('n165', 'n167'), ('n166', 'n168'), ('n167', 'n169'), ('n168', 'n170'), ('n169', 'n171'), ('n170', 'n172'), ('n171', 'n173'), ('n172', 'n174'), ('n173', 'n175'), ('n174', 'n176'), ('n175', 'n177'), ('n176', 'n178'), ('n177', 'n179'), ('n178', 'n180'), ('n179', 'n181'), ('n180', 'n182'), ('n181', 'n183'), ('n182', 'n184'), ('n183', 'n185'), ('n184', 'n186'), ('n185', 'n187'), ('n186', 'n188'), ('n187', 'n189'), ('n188', 'n190'), ('n189', 'n191'), ('n190', 'n192'), ('n191', 'n193'), ('n192', 'n194'), ('n193', 'n195'), ('n194', 'n196'), ('n195', 'n197'), ('n196', 'n198'), ('n197', 'n199'), ('n198', 'n200'), ('n199', 'n201'), ('n200', 'n202'), ('n201', 'n203'), ('n202', 'n204'), ('n203', 'n205'), ('n204', 'n206'), ('n205', 'n207'), ('n206', 'n208'), ('n207', 'n209'), ('n208', 'n210'), ('n209', 'n211'), ('n210', 'n212'), ('n211', 'n213'), ('n212', 'n214'), ('n213', 'n215'), ('n214', 'n216'), ('n215', 'n217'), ('n216', 'n218'), ('n217', 'n219'), ('n218', 'n220'), ('n219', 'n221'), ('n220', 'n222'), ('n221', 'n223'), ('n222', 'n224'), ('n223', 'n225'), ('n224', 'n226'), ('n225', 'n227'), ('n226', 'n228'), ('n227', 'n229'), ('n228', 'n230'), ('n229', 'n231'), ('n230', 'n232'), ('n231', 'n233'), ('n232', 'n234'), ('n233', 'n235'), ('n234', 'n236'), ('n235', 'n237'), ('n236', 'n238'), ('n237', 'n239'), ('n238', 'n240'), ('n239', 'n241'), ('n240', 'n242'), ('n241', 'n243'), ('n242', 'n244'), ('n243', 'n245'), ('n244', 'n246'), ('n245', 'n247'), ('n246', 'n248'), ('n247', 'n249')]), ['n000', 'n001', 'n002', 'n003', 'n004', 'n005', 'n006', 'n007', 'n008', 'n009', 'n010', 'n011', 'n012', 'n013', 'n014', 'n015', 'n016', 'n017', 'n018', 'n019', 'n020', 'n021', 'n022', 'n023', 'n024', 'n025', 'n026', 'n027', 'n028', 'n029', 'n030', 'n031', 'n032', 'n033', 'n034', 'n035', 'n036', 'n037', 'n038', 'n039', 'n040', 'n041', 'n042', 'n043', 'n044', 'n045', 'n046', 'n047', 'n048', 'n049', 'n050', 'n051', 'n052', 'n053', 'n054', 'n055', 'n056', 'n057', 'n058', 'n059', 'n060', 'n061', 'n062', 'n063', 'n064', 'n065', 'n066', 'n067', 'n068', 'n069', 'n070', 'n071', 'n072', 'n073', 'n074', 'n075', 'n076', 'n077', 'n078', 'n079', 'n080', 'n081', 'n082', 'n083', 'n084', 'n085', 'n086', 'n087', 'n088', 'n089', 'n090', 'n091', 'n092', 'n093', 'n094', 'n095', 'n096', 'n097', 'n098', 'n099', 'n100', 'n101', 'n102', 'n103', 'n104', 'n105', 'n106', 'n107', 'n108', 'n109', 'n110', 'n111', 'n112', 'n113', 'n114', 'n115', 'n116', 'n117', 'n118', 'n119', 'n120', 'n121', 'n122', 'n123', 'n124', 'n125', 'n126', 'n127', 'n128', 'n129', 'n130', 'n131', 'n132', 'n133', 'n134', 'n135', 'n136', 'n137', 'n138', 'n139', 'n140', 'n141', 'n142', 'n143', 'n144', 'n145', 'n146', 'n147', 'n148', 'n149', 'n150', 'n151', 'n152', 'n153', 'n154', 'n155', 'n156', 'n157', 'n158', 'n159', 'n160', 'n161', 'n162', 'n163', 'n164', 'n165', 'n166', 'n167', 'n168', 'n169', 'n170', 'n171', 'n172', 'n173', 'n174', 'n175', 'n176', 'n177', 'n178', 'n179', 'n180', 'n181', 'n182', 'n183', 'n184', 'n185', 'n186', 'n187', 'n188', 'n189', 'n190', 'n191', 'n192', 'n193', 'n194', 'n195', 'n196', 'n197', 'n198', 'n199', 'n200', 'n201', 'n202', 'n203', 'n204', 'n205', 'n206', 'n207', 'n208', 'n209', 'n210', 'n211', 'n212', 'n213', 'n214', 'n215', 'n216', 'n217', 'n218', 'n219', 'n220', 'n221', 'n222', 'n223', 'n224', 'n225', 'n226', 'n227', 'n228', 'n229', 'n230', 'n231', 'n232', 'n233', 'n234', 'n235', 'n236', 'n237', 'n238', 'n239', 'n240', 'n241', 'n242', 'n243', 'n244', 'n245', 'n246', 'n247', 'n248', 'n249'])]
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
