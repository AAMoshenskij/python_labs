"""AST-представление кода с нормализацией имён (второй метод).

Дерево ``ast.parse`` обходится в прямом порядке; дочерние узлы упорядочены по
позиции в исходнике, поэтому «порядок первого появления» совпадает с порядком
чтения кода. Каждый узел даёт метку вида ``Name:_0``, ``Call``, ``Constant:int:0``.

Нормализация имён: пользовательские идентификаторы (переменные, параметры,
функции, классы) заменяются на ``_0``, ``_1``, … в порядке первого появления;
согласованное переименование переменных поэтому не меняет представление.
Не нормализуются: встроенные имена (``sum``, ``len``), импортированные имена,
атрибуты (``.most_common``) и имена именованных аргументов — это обращения к API,
а не выбор студента. Константы и операторы сохраняются.

Ограничения (см. README):

* нумерация глобальная, поэтому перестановка функций или вставка нового имени
  в начало сдвигает номера всех последующих имён и снижает сходство;
* переименование, затрагивающее встроенное или импортированное имя, видно;
* эквивалентные конструкции (цикл и ``sum`` с генератором) дают разные деревья;
* комментарии и форматирование в AST не попадают — это намеренно.

Номер строки метки — ``lineno`` узла в исходном коде; узлы без позиции
(операторы, ``arguments``) получают строку ближайшего позиционированного узла.
Исходный код не изменяется, поэтому evidence указывает на исходные строки.
"""

from __future__ import annotations

import ast
import builtins
import sys
from collections.abc import Callable

from ..errors import InvalidCodeError
from .tokens import Unit

BUILTIN_NAMES = frozenset(dir(builtins))
_ROOTS = (ast.Module, ast.Interactive, ast.Expression)
_MAX_CONSTANT = 40


def parse_code(code: str) -> ast.Module:
    """``ast.parse`` с понятной ошибкой: InvalidCodeError с номером строки и столбца."""
    try:
        return ast.parse(code)
    except SyntaxError as exc:  # IndentationError, TabError
        where = f"строка {exc.lineno}, столбец {exc.offset}" if exc.lineno else "позиция неизвестна"
        raise InvalidCodeError(f"{type(exc).__name__}: {exc.msg} ({where})", field="code") from exc
    except (ValueError, RecursionError, MemoryError) as exc:  # NUL-байты, слишком глубокая вложенность
        raise InvalidCodeError(f"ast: {exc}", field="code") from exc


def imported_names(tree: ast.AST) -> frozenset[str]:
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.asname or alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            names.update(alias.asname or alias.name for alias in node.names if alias.name != "*")
    return frozenset(names)


class NameNormalizer:
    """Имя -> ``_N`` в порядке первого появления; имена из ``keep`` не меняются."""

    def __init__(self, keep: frozenset[str]) -> None:
        self.keep = keep
        self.mapping: dict[str, str] = {}

    def __call__(self, name: str) -> str:
        if name in self.keep:
            return name
        alias = self.mapping.get(name)
        if alias is None:
            alias = self.mapping[name] = f"_{len(self.mapping)}"
        return alias


def _constant(value: object) -> str:
    text = repr(value)
    if len(text) > _MAX_CONSTANT:
        text = text[:_MAX_CONSTANT] + "…"
    return f"{type(value).__name__}:{text}"


def node_label(node: ast.AST, norm: Callable[[str], str]) -> str:
    kind = type(node).__name__
    match node:
        case ast.FunctionDef() | ast.AsyncFunctionDef() | ast.ClassDef():
            return f"{kind}:{norm(node.name)}"
        case ast.Name():
            return f"Name:{norm(node.id)}"
        case ast.arg():
            return f"arg:{norm(node.arg)}"
        case ast.Attribute():
            return f"Attribute:{node.attr}"
        case ast.keyword():
            return f"keyword:{node.arg if node.arg is not None else '**'}"
        case ast.Constant():
            return f"Constant:{_constant(node.value)}"
        case ast.alias():
            return f"alias:{node.name}" + (f" as {node.asname}" if node.asname else "")
        case ast.ImportFrom():
            return f"ImportFrom:{'.' * node.level}{node.module or ''}"
        case ast.Global() | ast.Nonlocal():
            return f"{kind}:" + ",".join(norm(name) for name in node.names)
        case ast.ExceptHandler(name=str() as name):
            return f"ExceptHandler:{norm(name)}"
        case ast.MatchAs(name=str() as name) | ast.MatchStar(name=str() as name):
            return f"{kind}:{norm(name)}"
        case _:
            return kind


def _position(node: ast.AST) -> tuple[int, int] | None:
    """Позиция узла; для узлов без позиции — самая ранняя позиция потомков."""
    lineno = getattr(node, "lineno", None)
    if isinstance(lineno, int):
        return lineno, int(getattr(node, "col_offset", 0))
    positions = [
        (line, int(getattr(child, "col_offset", 0)))
        for child in ast.walk(node)
        if isinstance(line := getattr(child, "lineno", None), int)
    ]
    return min(positions) if positions else None


def _ordered_children(node: ast.AST, fallback: tuple[int, int]) -> list[tuple[ast.AST, tuple[int, int]]]:
    children = [
        (child, _position(child) or fallback)
        for child in ast.iter_child_nodes(node)
        if not isinstance(child, (ast.expr_context, ast.type_ignore))
    ]
    children.sort(key=lambda item: item[1])  # sort стабилен: при равенстве — порядок полей
    return children


def ast_units(code: str) -> list[Unit]:
    """Метки узлов в прямом порядке обхода с нормализованными именами."""
    tree = parse_code(code)
    norm = NameNormalizer(BUILTIN_NAMES | imported_names(tree))
    units: list[Unit] = []
    # Явный стек вместо рекурсии: глубина дерева не ограничена стеком Python.
    stack: list[tuple[ast.AST, tuple[int, int]]] = [(tree, (1, 0))]
    while stack:
        node, position = stack.pop()
        if not isinstance(node, _ROOTS):
            line = position[0]
            units.append(Unit(sys.intern(node_label(node, norm)), line, line))
        stack.extend(reversed(_ordered_children(node, position)))
    return units
