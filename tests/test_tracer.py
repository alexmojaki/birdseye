import ast
import sys
import unittest

from tests.utils import requires_python_version


class TestTreeTrace(unittest.TestCase):
    maxDiff = None

    @requires_python_version(3.5)
    def test_async_forbidden(self):
        from birdseye.tracer import TreeTracerBase
        tracer = TreeTracerBase()
        with self.assertRaises(ValueError):
            exec("""
@tracer
async def f(): pass""")

        if sys.version_info >= (3, 6):
            with self.assertRaises(ValueError):
                exec("""
@tracer
async def f(): yield 1""")

    @requires_python_version('3.10')
    def test_match_case_patterns(self):
        from birdseye.tracer import TreeTracerBase, ancestors

        class RecordingTracer(TreeTracerBase):
            def __init__(self):
                super(RecordingTracer, self).__init__()
                self.expr_records = []
                self.stmt_nodes = []

            def after_expr(self, node, frame, value, exc_value, exc_tb):
                self.expr_records.append((node, value, exc_value))

            def after_stmt(self, node, frame, exc_value, exc_traceback, exc_node):
                self.stmt_nodes.append(node)

        source = """
from enum import Enum

class Color(Enum):
    RED = 1
    BLUE = 2

class Outer:
    class Point:
        __match_args__ = ('x', 'y')
        def __init__(self, x, y):
            self.x = x
            self.y = y

class Point:
    __match_args__ = ('x', 'y')
    def __init__(self, x, y):
        self.x = x
        self.y = y

def classify(item, threshold=5):
    match item:
        case True | False | None:
            result = ('singleton', item)
        case 1 | -2 | 1 + 2j:
            result = ('literal_or', item)
        case 'BANANA':
            result = ('banana', item.lower())
        case Color.RED as color:
            result = ('enum_as', color.value)
        case [first, *middle, Color.BLUE]:
            result = ('seq_star', first, middle)
        case {'kind': kind, Color.RED: red_val, **rest}:
            result = ('mapping', kind, red_val, rest)
        case Point(Point(a, b), y=c):
            result = ('nested_class', a + b + c)
        case Point(0, y) | Point(y, 0):
            result = ('point_or', y)
        case Point(x, y=y) if x + y > threshold:
            result = ('point_guarded', x + y)
        case Outer.Point(x, y):
            match y:
                case 0:
                    result = ('nested_match_zero', x)
                case n if n > 0:
                    result = ('nested_match_pos', x + n)
                case _:
                    result = ('nested_match_other', x - y)
        case int():
            result = ('int_cls', item * 2)
        case str():
            result = ('str_cls', len(item))
        case [a, b] as pair:
            result = ('pair_as', pair, a + b)
        case _:
            result = ('wildcard', item)
    return result

results = [
    classify(1),
    classify(-2),
    classify(1 + 2j),
    classify('BANANA'),
    classify(True),
    classify(False),
    classify(None),
    classify(Color.RED),
    classify([10, 20, 30, Color.BLUE]),
    classify({'kind': 'fruit', Color.RED: 7, 'extra': 9}),
    classify(Point(3, 4), threshold=5),
    classify(Point(1, 2), threshold=5),
    classify(Point(Point(1, 2), 3)),
    classify(Point(0, 9)),
    classify(Point(8, 0)),
    classify(Outer.Point(4, 0)),
    classify(Outer.Point(4, 3)),
    classify(Outer.Point(4, -2)),
    classify(42),
    classify('hi'),
    classify([3, 4]),
    classify(object()),
]
"""
        tracer = RecordingTracer()
        traced_file = tracer.compile(source, '<test_match_case_patterns>')
        globs = tracer._trace_methods_dict(traced_file)
        exec(traced_file.code, globs)

        self.assertEqual(
            globs['results'][:-1],
            [
                ('literal_or', 1),
                ('literal_or', -2),
                ('literal_or', 1 + 2j),
                ('banana', 'banana'),
                ('singleton', True),
                ('singleton', False),
                ('singleton', None),
                ('enum_as', 1),
                ('seq_star', 10, [20, 30]),
                ('mapping', 'fruit', 7, {'extra': 9}),
                ('point_guarded', 7),
                ('wildcard', globs['results'][11][1]),
                ('nested_class', 6),
                ('point_or', 9),
                ('point_or', 8),
                ('nested_match_zero', 4),
                ('nested_match_pos', 7),
                ('nested_match_other', 6),
                ('int_cls', 84),
                ('str_cls', 2),
                ('pair_as', [3, 4], 7),
            ],
        )
        self.assertEqual(globs['results'][-1][0], 'wildcard')

        # Ensure no expression inside any ast.pattern subtree was traced
        for node, _, _ in tracer.expr_records:
            self.assertFalse(
                any(isinstance(a, ast.pattern) for a in ancestors(node)),
                'Pattern expression should not be traced: %s' % ast.dump(node),
            )

        # Ensure match subjects, case guards (both True and False), and case body
        # expressions were traced
        match_nodes = [n for n in traced_file.nodes if isinstance(n, ast.Match)]
        self.assertEqual(len(match_nodes), 2)
        subject_nodes = {m.subject for m in match_nodes}
        guard_nodes = {
            c.guard for m in match_nodes for c in m.cases if c.guard is not None
        }
        traced_expr_nodes = {node for node, _, _ in tracer.expr_records}
        self.assertTrue(subject_nodes.issubset(traced_expr_nodes))
        self.assertTrue(guard_nodes.issubset(traced_expr_nodes))

        guard_values = {}
        for node, value, _ in tracer.expr_records:
            if node in guard_nodes:
                guard_values.setdefault(node, []).append(value)
        for vals in guard_values.values():
            self.assertIn(True, vals)
            self.assertIn(False, vals)

        self.assertFalse(tracer.stack)
        self.assertFalse(tracer.main_to_secondary_frames)
        self.assertFalse(tracer.secondary_to_main_frames)
