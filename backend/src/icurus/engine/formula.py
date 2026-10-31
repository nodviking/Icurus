"""The formula language (ICU-VIS-001 §13.3). Expressions are parsed into a tree and evaluated on
arrays; they are never executed as code (R-13). Division by zero yields no data, not an error.

    expr    := term (("+" | "-") term)*
    term    := factor (("*" | "/") factor)*
    factor  := unary ("^" unary)?
    unary   := "-"? primary
    primary := number | name | call | "(" expr ")"
    call    := func "(" expr ("," expr)* ")"
    func    := where | clip | abs | sqrt | log | exp | min | max | mean | isnan
    compare := expr ("<" | "<=" | ">" | ">=" | "==" | "!=") expr   (only inside where)
"""

from __future__ import annotations

import difflib
from dataclasses import dataclass

import numpy as np
from lark import Lark, Token, Transformer, Tree
from lark.exceptions import UnexpectedCharacters, UnexpectedEOF, UnexpectedInput, UnexpectedToken

MAX_LENGTH = 500
MAX_DEPTH = 24
FUNCS = {"where": 3, "clip": 3, "abs": 1, "sqrt": 1, "log": 1, "exp": 1, "min": None, "max": None, "mean": None, "isnan": 1}

GRAMMAR = r"""
?start: expr
?expr: term (ADDOP term)*
?term: factor (MULOP factor)*
?factor: unary ("^" unary)?  -> power
?unary: "-" primary -> neg
      | primary
?primary: NUMBER -> number
        | CNAME -> name
        | CNAME "(" args ")" -> call
        | "(" expr ")"
args: arg ("," arg)*
?arg: expr | compare
compare: expr CMPOP expr
ADDOP: "+" | "-"
MULOP: "*" | "/"
CMPOP: "<=" | ">=" | "==" | "!=" | "<" | ">"
%import common.CNAME
%import common.NUMBER
%import common.WS
%ignore WS
"""
_parser = Lark(GRAMMAR, parser="lalr", propagate_positions=True)


@dataclass
class FormulaError(Exception):
    message: str
    position: int | None = None
    suggestion: str | None = None

    def to_dict(self) -> dict:
        return {"message": self.message, "position": self.position, "suggestion": self.suggestion}


def parse(expression: str, names: set[str]) -> Tree:
    """Parses and checks names, function arity and depth. Raises FormulaError with a position."""
    if len(expression) > MAX_LENGTH:
        raise FormulaError(f"The expression is longer than {MAX_LENGTH} characters.")
    try:
        tree = _parser.parse(expression)
    except UnexpectedCharacters as e:
        raise FormulaError(f"Unexpected character `{expression[e.pos_in_stream]}` at position {e.pos_in_stream + 1}.", e.pos_in_stream) from None
    except UnexpectedEOF:
        raise FormulaError("The expression ends too early. Is a bracket or a value missing?", len(expression)) from None
    except UnexpectedToken as e:
        pos = e.token.start_pos if isinstance(e.token, Token) and e.token.start_pos is not None else None
        if isinstance(e.token, Token) and e.token.type == "CMPOP":
            raise FormulaError("Comparisons are allowed only inside where(condition, if_true, if_false).", pos) from None
        raise FormulaError(f"Unexpected `{e.token}` at position {(pos or 0) + 1}.", pos) from None
    except UnexpectedInput as e:
        raise FormulaError("The expression could not be read.", getattr(e, "pos_in_stream", None)) from None
    _check(tree, names, 0)
    return tree


def _check(t: Tree | Token, names: set[str], depth: int) -> None:
    if depth > MAX_DEPTH:
        raise FormulaError(f"The expression is nested more than {MAX_DEPTH} levels deep.")
    if not isinstance(t, Tree):
        return
    if t.data == "name":
        n = str(t.children[0])
        if n not in names:
            close = difflib.get_close_matches(n, sorted(names), n=1)
            pos = t.meta.start_pos if not t.meta.empty else None
            raise FormulaError(f"Unknown name `{n}` at position {(pos or 0) + 1}." + (f" Did you mean `{close[0]}`?" if close else ""), pos, close[0] if close else None)
    if t.data == "call":
        f = str(t.children[0])
        args = t.children[1].children if len(t.children) > 1 else []
        pos = t.meta.start_pos if not t.meta.empty else None
        if f not in FUNCS:
            close = difflib.get_close_matches(f, list(FUNCS), n=1)
            raise FormulaError(f"Unknown function `{f}`." + (f" Did you mean `{close[0]}`?" if close else ""), pos, close[0] if close else None)
        want = FUNCS[f]
        if want is not None and len(args) != want:
            raise FormulaError(f"`{f}` takes {want} argument{'s' if want > 1 else ''}, not {len(args)}.", pos)
        for i, a in enumerate(args):
            is_cmp = isinstance(a, Tree) and a.data == "compare"
            if is_cmp and not (f == "where" and i == 0):
                raise FormulaError("Comparisons are allowed only as the first argument of where().", pos)
            if f == "where" and i == 0 and not is_cmp:
                raise FormulaError("The first argument of where() must be a comparison, for example where(nir > 0.3, 1, 0).", pos)
        for a in args:
            _check(a, names, depth + 1)
        return
    for c in t.children:
        _check(c, names, depth + 1)


class _Eval(Transformer):
    def __init__(self, env: dict[str, np.ndarray | float]):
        super().__init__()
        self.env = env

    def number(self, c):
        return float(c[0])

    def name(self, c):
        return self.env[str(c[0])]

    def neg(self, c):
        return -c[0]

    def power(self, c):
        if len(c) == 1:
            return c[0]
        with np.errstate(all="ignore"):
            return np.power(c[0], c[1])

    def expr(self, c):
        out = c[0]
        for op, v in zip(c[1::2], c[2::2], strict=False):
            out = out + v if op == "+" else out - v
        return out

    def term(self, c):
        out = c[0]
        for op, v in zip(c[1::2], c[2::2], strict=False):
            if op == "*":
                out = out * v
            else:
                with np.errstate(divide="ignore", invalid="ignore"):
                    out = np.where(np.asarray(v) == 0, np.nan, np.divide(out, np.where(np.asarray(v) == 0, 1, v)))
        return out

    def compare(self, c):
        a, op, b = c
        return {"<": np.less, "<=": np.less_equal, ">": np.greater, ">=": np.greater_equal, "==": np.equal, "!=": np.not_equal}[str(op)](a, b)

    def args(self, c):
        return list(c)

    def call(self, c):
        f = str(c[0])
        a = c[1] if len(c) > 1 else []
        with np.errstate(all="ignore"):
            if f == "where":
                return np.where(a[0], a[1], a[2])
            if f == "clip":
                return np.clip(a[0], a[1], a[2])
            if f in ("abs", "sqrt", "log", "exp"):
                r = getattr(np, f)(a[0])
                return np.where(np.isfinite(r), r, np.nan)
            if f == "isnan":
                return np.isnan(a[0]).astype("float32")
            stack = np.stack(np.broadcast_arrays(*[np.asarray(x, dtype="float64") for x in a]))
            return {"min": np.nanmin, "max": np.nanmax, "mean": np.nanmean}[f](stack, axis=0)


def evaluate(expression: str, bands: dict[str, np.ndarray], constants: dict[str, float]) -> np.ndarray:
    names = set(bands) | set(constants)
    tree = parse(expression, names)
    env = {**{k: np.asarray(v, dtype="float64") for k, v in bands.items()}, **{k: float(v) for k, v in constants.items()}}
    out = _Eval(env).transform(tree)
    shape = next(iter(bands.values())).shape if bands else ()
    out = np.broadcast_to(np.asarray(out, dtype="float64"), shape).astype("float32")
    return np.where(np.isfinite(out), out, np.nan)


def names_used(expression: str) -> set[str]:
    try:
        tree = _parser.parse(expression)
    except UnexpectedInput:
        return set()
    return {str(t.children[0]) for t in tree.iter_subtrees() if t.data == "name"}


def output_range(expression: str, constants: dict[str, float], inputs: list[str], kind: str = "reflectance") -> tuple[float, float] | None:
    """An estimate of the output range from a grid of plausible input values (WS-10.b validation line)."""
    if not inputs:
        return None
    lo, hi = (0.0, 1.0) if kind == "reflectance" else (-1.0, 1.0)
    grid = np.linspace(lo, hi, 21)
    mesh = np.meshgrid(*([grid] * min(len(inputs), 3)), indexing="ij")
    bands = {name: mesh[i % len(mesh)].ravel() for i, name in enumerate(inputs)}
    try:
        v = evaluate(expression, bands, constants)
    except FormulaError:
        return None
    v = v[np.isfinite(v)]
    if not v.size:
        return None
    return float(np.percentile(v, 1)), float(np.percentile(v, 99))
