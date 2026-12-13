"""Thin wrapper around fhirpathpy: typed focus, strict syntax, JSON-ready results."""

from collections.abc import Callable
from decimal import Decimal
from functools import lru_cache
from typing import Any

from antlr4 import CommonTokenStream, InputStream
from antlr4.error.ErrorListener import ErrorListener
from fhirpathpy import compile as compile_expression
from fhirpathpy.engine.nodes import ResourceNode
from fhirpathpy.models import models
from fhirpathpy.parser.generated.FHIRPathLexer import FHIRPathLexer
from fhirpathpy.parser.generated.FHIRPathParser import FHIRPathParser

MODEL = models["r4"]


class FhirPathError(Exception):
    """An expression that cannot be parsed or evaluated."""

    def __init__(self, expression: str, reason: str):
        self.expression = expression
        self.reason = reason
        super().__init__(f"FHIRPath expression {expression!r}: {reason}")


class _RaiseOnError(ErrorListener):
    def syntaxError(self, recognizer, symbol, line, column, msg, e) -> None:  # noqa: N802 (antlr API)
        raise ValueError(f"syntax error at position {column}: {msg}")


@lru_cache(maxsize=4096)
def check_syntax(expression: str) -> None:
    """Raise FhirPathError if the expression is not valid FHIRPath.

    Needed because fhirpathpy itself ignores syntax errors: ``1 2`` gives 1, and everything after
    a surplus bracket is dropped.
    """
    listener = _RaiseOnError()
    lexer = FHIRPathLexer(InputStream(expression))
    parser = FHIRPathParser(CommonTokenStream(lexer))
    for recognizer in (lexer, parser):
        recognizer.removeErrorListeners()
        recognizer.addErrorListener(listener)
    try:
        parser.entireExpression()
    except ValueError as exc:
        raise FhirPathError(expression, str(exc)) from exc


@lru_cache(maxsize=4096)
def _compiled(expression: str, raw: bool) -> Callable[..., list[Any]]:
    check_syntax(expression)
    # The focus is always one value, so select(…) does not change the result. It defines $this,
    # which fhirpathpy does not know at the top level of an expression.
    return compile_expression(f"select({expression})", MODEL, {"returnRawData": raw})


def _evaluate(focus: Any, expression: str, env: dict[str, Any], raw: bool) -> list[Any]:
    try:
        return _compiled(expression, raw)(focus, env)
    except FhirPathError:
        raise
    except Exception as exc:  # fhirpathpy raises plain Exception, KeyError, ValueError, …
        raise FhirPathError(expression, str(exc) or type(exc).__name__) from exc


def _to_json(value: Any) -> Any:
    """fhirpathpy returns decimals as Decimal, also inside dicts; json cannot write those."""
    if isinstance(value, Decimal):
        return int(value) if value.as_tuple().exponent >= 0 else float(value)
    if isinstance(value, dict):
        return {k: _to_json(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_to_json(v) for v in value]
    return value


def item_focus(item: dict[str, Any]) -> ResourceNode:
    """A response item as focus. fhirpathpy needs its type to find ``valueString`` etc. as
    ``value``; without it, ``answer.value`` is silently empty."""
    return ResourceNode.create_node(item, "QuestionnaireResponse.item")


def context(focus: Any, expression: str, env: dict[str, Any]) -> list[Any]:
    """The results as focuses for further expressions (typed nodes)."""
    return _evaluate(focus, expression, env, raw=True)


def value(focus: Any, expression: str, env: dict[str, Any]) -> list[Any]:
    """The results as plain JSON values."""
    return [_to_json(v) for v in _evaluate(focus, expression, env, raw=False)]
