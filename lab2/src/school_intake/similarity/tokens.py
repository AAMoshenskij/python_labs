"""Токеновое представление кода через ``tokenize`` (baseline).

Исключаются комментарии и служебные токены (кодировка, переводы строк, отступы,
конец файла): изменение форматирования и комментариев не меняет признаки.
Остальные токены берутся как есть, поэтому переименование переменных их меняет —
это различие и проверяет второй метод (AST).

Номера строк — номера строк исходного поля ``code`` (с 1), как их считает
``tokenize``: разделитель строк ``\\n`` или ``\\r\\n``.
"""

from __future__ import annotations

import io
import sys
import tokenize
from collections.abc import Iterable
from dataclasses import dataclass

from ..errors import InvalidCodeError

SKIPPED_TOKEN_TYPES = frozenset({
    tokenize.COMMENT, tokenize.NL, tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT,
    tokenize.ENCODING, tokenize.ENDMARKER,
})
_TYPE_COMMENT = getattr(tokenize, "TYPE_COMMENT", None)
if _TYPE_COMMENT is not None:  # pragma: no branch
    SKIPPED_TOKEN_TYPES = SKIPPED_TOKEN_TYPES | {_TYPE_COMMENT}


@dataclass(frozen=True, slots=True)
class Unit:
    """Элемент представления: текст признака и строки исходника (начало и конец)."""

    text: str
    line: int
    end_line: int


def token_units(code: str) -> list[Unit]:
    """Значимые токены в порядке появления. Бросает InvalidCodeError с номером строки.

    Строки токенов интернируются: одинаковые идентификаторы разных работ хранятся
    одним объектом (меньше памяти индекса, быстрее сравнение кортежей).
    """
    units: list[Unit] = []
    try:
        for token in tokenize.generate_tokens(io.StringIO(code).readline):
            if token.type not in SKIPPED_TOKEN_TYPES:
                units.append(Unit(sys.intern(token.string), token.start[0], token.end[0]))
    except tokenize.TokenError as exc:
        message, position = exc.args if len(exc.args) == 2 else (str(exc), (0, 0))
        line = position[0] if isinstance(position, tuple) else 0
        raise InvalidCodeError(f"tokenize: {message} (строка {line})", field="code") from exc
    except SyntaxError as exc:  # IndentationError и TabError — подклассы SyntaxError
        raise InvalidCodeError(f"tokenize: {exc.msg} (строка {exc.lineno})", field="code") from exc
    return units


def line_signatures(units: Iterable[Unit]) -> dict[int, tuple[str, ...]]:
    """Строка -> кортеж её значимых токенов (без пробелов и комментариев)."""
    result: dict[int, list[str]] = {}
    for unit in units:
        result.setdefault(unit.line, []).append(unit.text)
    return {line: tuple(texts) for line, texts in result.items()}


@dataclass(frozen=True, slots=True)
class TemplateSignatures:
    """Строки разрешённых шаблонов задания в виде кортежей токенов.

    Строка работы считается строкой шаблона, если её токены совпадают с токенами
    какой-либо строки шаблона длиной не меньше ``min_tokens`` (короткие строки
    вроде ``pass`` или ``)`` встречаются в любом коде и шаблоном не считаются).
    """

    signatures: frozenset[tuple[str, ...]]
    warnings: tuple[str, ...] = ()

    @classmethod
    def from_templates(cls, templates: Iterable[str], min_tokens: int) -> TemplateSignatures:
        signatures: set[tuple[str, ...]] = set()
        warnings: list[str] = []
        for number, template in enumerate(templates, start=1):
            try:
                units = token_units(template)
            except InvalidCodeError as exc:
                warnings.append(f"Шаблон {number} не разобран tokenize и не учитывается: {exc.message}")
                continue
            signatures.update(
                signature for signature in line_signatures(units).values() if len(signature) >= min_tokens
            )
        return cls(frozenset(signatures), tuple(warnings))

    def template_lines(self, units: Iterable[Unit]) -> frozenset[int]:
        if not self.signatures:
            return frozenset()
        return frozenset(
            line for line, signature in line_signatures(units).items() if signature in self.signatures
        )
