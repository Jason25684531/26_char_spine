"""核心會由 Cython 3.3 編成 .pyd：把「邊界是算式的切片」直接解包成多個變數（a, b = x[i:i + 2]）會讓編譯器當掉
（preview.py、mesh.py 各中過一次）。固定邊界的切片（shape[:2]）沒有問題。先存成一個變數再解包。"""
import ast
from pathlib import Path

CORE = Path(__file__).parents[1] / "src" / "character_to_spine"


def _computed(bound):
    return bound is not None and not isinstance(bound, ast.Constant)


def test_core_never_unpacks_a_computed_slice_directly():
    bad = []
    for f in sorted(CORE.rglob("*.py")):
        for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if (isinstance(node, ast.Assign) and isinstance(node.targets[0], (ast.Tuple, ast.List))
                    and isinstance(node.value, ast.Subscript) and isinstance(node.value.slice, ast.Slice)
                    and (_computed(node.value.slice.lower) or _computed(node.value.slice.upper))):
                bad.append(f"{f.relative_to(CORE)}:{node.lineno}")
    assert not bad, "先存成一個變數再解包（Cython 3.3 編譯會當掉）：" + "、".join(bad)
