"""Fail when a banned word appears in our own user-facing strings (NFR-01).

Scope: in Python files under PY_ROOTS, string constants (docstrings included, because
FastAPI publishes them in the OpenAPI schema) and identifiers: variable and attribute
names, function, class and argument names, keyword names, import names and exception
aliases. Identifiers are split on snake_case and camelCase before matching, so
`abnormal_flag`, `isNormal` and `riskScore` are caught. Every line of the text files under
TEXT_ROOTS (templates, i18n catalogues, contract schemas) is scanned too. Comments are not
scanned. Not covered yet: pattern-match capture names, PEP 695 type parameters and
`global`/`nonlocal` names. Lab-printed and user-typed text never lives in these paths;
recorded lab responses that must contain such text need an allow-list entry with a
written reason.

The word list is fixed by AGENTS.md. Never edit it, or the allow-list, to pass a check.
"""

from __future__ import annotations

import ast
import re
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path

BANNED_TERMS: tuple[str, ...] = (
    "normal",
    "abnormal",
    "benign",
    "diagnosis",
    "diagnose",
    "risk score",
    "interpretation",
)

PY_ROOTS: tuple[str, ...] = ("app",)
TEXT_ROOTS: tuple[str, ...] = ("app/templates", "contracts", "web/messages")
TEXT_SUFFIXES: frozenset[str] = frozenset({".json", ".html", ".txt", ".md", ".yaml", ".yml", ".po"})

ALLOWLIST_PATH = Path("scripts/banned_terms_allowlist.toml")
MIN_REASON_LENGTH = 20


def _pattern(term: str) -> re.Pattern[str]:
    words = r"\s+".join(re.escape(word) for word in term.split())
    return re.compile(rf"\b{words}\b", re.IGNORECASE)


_PATTERNS: dict[str, re.Pattern[str]] = {term: _pattern(term) for term in BANNED_TERMS}
_TERM_WORDS: dict[str, tuple[str, ...]] = {term: tuple(term.split()) for term in BANNED_TERMS}
_CHUNK = re.compile(r"[A-Za-z0-9_]+")
_WORD = re.compile(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|[0-9]+")


@dataclass(frozen=True)
class Finding:
    path: str
    line: int
    term: str
    snippet: str


@dataclass(frozen=True)
class AllowEntry:
    path: str
    term: str
    reason: str


class AllowlistError(ValueError):
    """The allow-list file is malformed or contains an unjustified entry."""


def _has_word_run(words: list[str], target: tuple[str, ...]) -> bool:
    size = len(target)
    return any(tuple(words[i : i + size]) == target for i in range(len(words) - size + 1))


def _split_hit(text: str, term: str) -> bool:
    """True when term appears as whole words inside a snake_case or camelCase identifier."""
    target = _TERM_WORDS[term]
    for chunk in _CHUNK.findall(text):
        words = [word.lower() for word in _WORD.findall(chunk)]
        if _has_word_run(words, target):
            return True
    return False


def find_terms(text: str) -> list[str]:
    """Return the banned terms present in text, in word-list order.

    A term matches as whole words in prose, or as whole words inside a snake_case or
    camelCase identifier. `normalize` and `abnormality` are not hits.
    """
    return [
        term
        for term, pattern in _PATTERNS.items()
        if pattern.search(text) or _split_hit(text, term)
    ]


def _snippet(text: str) -> str:
    return " ".join(text.split())[:80]


def _identifiers(node: ast.AST) -> list[str]:
    """Names this node introduces or references, as written in the source."""
    match node:
        case ast.Name():
            return [node.id]
        case ast.Attribute():
            return [node.attr]
        case ast.arg():
            return [node.arg]
        case ast.keyword() if node.arg is not None:
            return [node.arg]
        case ast.ClassDef() | ast.FunctionDef() | ast.AsyncFunctionDef():
            return [node.name]
        case ast.alias():
            return [node.name] + ([node.asname] if node.asname else [])
        case ast.ExceptHandler() if node.name is not None:
            return [node.name]
        case _:
            return []


def _scan_python(path: Path, rel: str) -> list[Finding]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
    findings: list[Finding] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            findings += [
                Finding(rel, node.lineno, term, _snippet(node.value))
                for term in find_terms(node.value)
            ]
        for name in _identifiers(node):
            findings += [
                Finding(rel, getattr(node, "lineno", 0), term, name) for term in find_terms(name)
            ]
    return findings


def _scan_text(path: Path, rel: str) -> list[Finding]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [
        Finding(rel, number, term, _snippet(line))
        for number, line in enumerate(lines, start=1)
        for term in find_terms(line)
    ]


def scan(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    for py_root in PY_ROOTS:
        for path in sorted((root / py_root).rglob("*.py")):
            findings += _scan_python(path, path.relative_to(root).as_posix())
    for text_root in TEXT_ROOTS:
        for path in sorted((root / text_root).rglob("*")):
            if path.is_file() and path.suffix in TEXT_SUFFIXES:
                findings += _scan_text(path, path.relative_to(root).as_posix())
    return findings


def load_allowlist(path: Path) -> list[AllowEntry]:
    if not path.exists():
        return []
    raw = tomllib.loads(path.read_text(encoding="utf-8")).get("allow", [])
    entries: list[AllowEntry] = []
    for index, item in enumerate(raw, start=1):
        entry_path = str(item.get("path", "")).strip()
        term = str(item.get("term", "")).strip().lower()
        reason = str(item.get("reason", "")).strip()
        if not entry_path or term not in BANNED_TERMS:
            raise AllowlistError(f"allow entry {index}: needs a path and a term from the word list")
        if len(reason) < MIN_REASON_LENGTH:
            raise AllowlistError(
                f"allow entry {index} ({entry_path}, {term}): written reason "
                f"of at least {MIN_REASON_LENGTH} characters is required"
            )
        entries.append(AllowEntry(entry_path, term, reason))
    return entries


def run(root: Path, allowlist_path: Path) -> int:
    try:
        allowed = load_allowlist(root / allowlist_path)
    except AllowlistError as error:
        print(f"banned-terms: {error}", file=sys.stderr)
        return 1
    allowed_keys = {(entry.path, entry.term) for entry in allowed}
    findings = scan(root)
    hit_keys = {(finding.path, finding.term) for finding in findings}

    problems = [
        f"{finding.path}:{finding.line}: banned term '{finding.term}': {finding.snippet}"
        for finding in findings
        if (finding.path, finding.term) not in allowed_keys
    ]
    problems += [
        f"{entry.path}: stale allow-list entry for '{entry.term}' (no longer matches)"
        for entry in allowed
        if (entry.path, entry.term) not in hit_keys
    ]
    for problem in problems:
        print(problem, file=sys.stderr)
    if problems:
        return 1
    print(f"banned-terms: ok ({len(findings)} allow-listed hit(s), {len(allowed)} allow entries)")
    return 0


def main() -> int:
    return run(Path.cwd(), ALLOWLIST_PATH)


if __name__ == "__main__":
    sys.exit(main())
