"""Признаки: tokenize без комментариев и служебных токенов, AST с нормализацией имён, шаблон."""

from __future__ import annotations

import pytest

from conftest import features_of
from school_intake.errors import InvalidCodeError
from school_intake.similarity.ast_repr import ast_units
from school_intake.similarity.features import count_lines, merge_lines, merge_spans
from school_intake.similarity.tokens import TemplateSignatures, token_units

CODE = (
    "from typing import Iterable\n\n"
    "def solve(values: Iterable[int]) -> int:\n"
    "    return sum(x * x for x in values if x >= 0)\n"
)
REFORMATTED = (
    "from typing import Iterable\n\n"
    "# Учебный комментарий\n"
    "def solve(values: Iterable[int]) -> int:\n"
    "    return sum( x*x for x in values if x>=0 )   # ещё комментарий\n"
)
RENAMED = (
    "from typing import Iterable\n\n"
    "def solve(items: Iterable[int]) -> int:\n"
    "    return sum(item * item for item in items if item >= 0)\n"
)


def texts(code: str) -> list[str]:
    return [unit.text for unit in token_units(code)]


# --- tokenize -------------------------------------------------------------------------


def test_tokens_exclude_comments_and_service_tokens() -> None:
    result = texts("x = 1  # комментарий\n\nif x:\n    y = 2\n")
    assert result == ["x", "=", "1", "if", "x", ":", "y", "=", "2"]


def test_formatting_and_comments_do_not_change_tokens() -> None:
    assert texts(CODE) == texts(REFORMATTED)


def test_renaming_changes_tokens() -> None:
    assert texts(CODE) != texts(RENAMED)


def test_token_lines_are_source_lines() -> None:
    units = token_units(REFORMATTED)
    assert {u.line for u in units if u.text == "def"} == {4}  # строка 3 — комментарий
    multiline = token_units('x = """a\nb\nc"""\ny = 1\n')
    string = next(u for u in multiline if u.text.startswith('"""'))
    assert (string.line, string.end_line) == (1, 3)


def test_crlf_line_numbers_match_splitlines() -> None:
    code = "x = 1\r\n\r\ny = 2\r\n"
    assert [u.line for u in token_units(code) if u.text == "y"] == [3]
    assert count_lines(code) == len(code.splitlines()) == 3


@pytest.mark.parametrize(
    ("code", "fragment"),
    [
        ('s = """abc\n', "строка 1"),
        ("if x:\n        a = 1\n    b = 2\n", "строка 3"),
        ("x = '\x00'\n", "tokenize"),
    ],
    ids=["unterminated", "indentation", "nul"],
)
def test_tokenize_errors_are_clear(code: str, fragment: str) -> None:
    with pytest.raises(InvalidCodeError) as info:
        token_units(code)
    assert info.value.code == "invalid_code" and fragment in info.value.message


def test_syntax_error_code_is_still_tokenized() -> None:
    assert texts("def solve(values)\n    return 0\n") == ["def", "solve", "(", "values", ")", "return", "0"]


# --- шаблон ---------------------------------------------------------------------------


def test_template_lines_match_tokens_not_whitespace() -> None:
    signatures = TemplateSignatures.from_templates(["import sys\ndef main():\n    pass\n"], min_tokens=2)
    units = token_units("import  sys   # c\n\ndef main( ):\n    return 1\n")
    # pass — короче min_tokens и шаблоном не считается; строка 4 не совпадает.
    assert signatures.template_lines(units) == frozenset({1, 3})


def test_broken_template_is_reported_not_fatal() -> None:
    signatures = TemplateSignatures.from_templates(['s = """\n', "import sys\n"], min_tokens=2)
    assert signatures.signatures == frozenset({("import", "sys")})
    assert len(signatures.warnings) == 1 and "Шаблон 1" in signatures.warnings[0]


def test_template_grams_are_separated() -> None:
    template = "import sys\n\ndef main():\n    print(sys.argv)\n"
    code = template + "\ndef solve(a, b):\n    return a + b\n"
    features = features_of(code, template=template)
    assert features.template_lines == ((1, 1), (3, 4))
    assert features.template_set and features.template_set <= features.gram_set
    assert not features.template_set & features.content_set
    assert all(flag for gram, flag in zip(features.grams, features.template_flags, strict=True)
               if gram in features.template_set)
    kept = features_of(code, template=template, exclude_template=False)
    assert kept.content_set == kept.gram_set


# --- AST ------------------------------------------------------------------------------


def labels(code: str) -> list[str]:
    return [unit.text for unit in ast_units(code)]


def test_ast_renaming_is_normalized_in_order_of_first_appearance() -> None:
    assert labels(CODE) == labels(RENAMED) == labels(REFORMATTED)
    result = labels("def f(a, b):\n    c = a + b\n    return c\n")
    assert result[:3] == ["FunctionDef:_0", "arguments", "arg:_1"]
    assert "Name:_3" in result  # c — четвёртое имя (f, a, b, c)


def test_ast_keeps_builtins_imports_and_attributes() -> None:
    result = labels("import collections as co\nfrom x import y\nz = co.Counter(len(y)).most_common\n")
    assert {"Name:co", "Name:y", "Name:len", "Attribute:most_common", "Attribute:Counter"} <= set(result)
    assert "Name:_0" in result  # z — пользовательское имя


def test_ast_keeps_constants_and_operators() -> None:
    assert labels("x = 1 + 2\n") != labels("x = 1 * 2\n")
    assert labels("x = 1\n") != labels("x = 2\n")


def test_ast_lines_point_to_source() -> None:
    code = "\n\n# комментарий\ndef f(a):\n    return a\n"
    units = ast_units(code)
    assert {u.line for u in units} == {4, 5}
    assert all(1 <= u.line <= count_lines(code) for u in units)


def test_ast_syntax_error_message_has_position() -> None:
    with pytest.raises(InvalidCodeError) as info:
        ast_units("def solve(values)\n    return 0\n")
    assert "SyntaxError" in info.value.message and "строка 1" in info.value.message


def test_ast_global_numbering_limitation() -> None:
    """Ограничение нормализации: перестановка функций сдвигает номера связанных имён."""
    first = "def helper(x):\n    return x + 1\n\ndef main(y):\n    return helper(y) * 2\n"
    swapped = "def main(y):\n    return helper(y) * 2\n\ndef helper(x):\n    return x + 1\n"
    assert sorted(labels(first)) != sorted(labels(swapped))  # helper: _0 в одном файле, _2 в другом
    left = features_of(first, method="ast")
    right = features_of(swapped, "sub-y", "student-y", method="ast")
    assert len(left.gram_set & right.gram_set) < len(left.gram_set)


# --- FeatureSet -----------------------------------------------------------------------


def test_comment_only_code_has_empty_features() -> None:
    features = features_of("# Только комментарий\n")
    assert features.status == "empty" and not features.gram_set


def test_short_code_has_no_trigrams() -> None:
    assert features_of("x\n").status == "empty"
    assert features_of("x = 1\n").status == "ok"


def test_ast_syntax_error_policy_error() -> None:
    features = features_of("def solve(values)\n    return 0\n", method="ast")
    assert features.status == "invalid_code" and features.error and "SyntaxError" in features.error
    assert not features.gram_set and not features.fallback


def test_ast_syntax_error_policy_token_fallback() -> None:
    features = features_of("def solve(values)\n    return 0\n", method="ast", on_syntax_error="token_fallback")
    assert features.status == "ok" and features.fallback and features.method == "token"
    assert features.error is not None and "SyntaxError" in features.error
    ok = features_of(CODE, method="ast", on_syntax_error="token_fallback")
    assert ok.method == "ast" and ok.token_view is not None and ok.token_view.method == "token"


def test_tokenize_failure_is_invalid_for_both_methods() -> None:
    for method in ("token", "ast"):
        features = features_of('s = """abc\n', method=method, on_syntax_error="token_fallback")
        assert features.status == "invalid_code" and features.error


def test_spans_are_existing_lines() -> None:
    for method in ("token", "ast"):
        features = features_of(REFORMATTED, method=method)
        assert features.spans
        assert all(1 <= a <= b <= features.line_count for a, b in features.spans)


def test_merge_helpers() -> None:
    assert merge_lines(frozenset({5, 1, 2, 3, 7})) == ((1, 3), (5, 5), (7, 7))
    assert merge_spans([(4, 6), (1, 2), (3, 3), (9, 10)]) == ((1, 6), (9, 10))
    assert merge_spans([]) == ()
