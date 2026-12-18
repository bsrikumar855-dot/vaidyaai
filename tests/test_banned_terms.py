import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from scripts import check_banned_terms as bt

REPO_ROOT = Path(__file__).resolve().parent.parent
ALLOWLIST = Path("scripts/banned_terms_allowlist.toml")


def write(root: Path, rel: str, content: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def test_word_list_is_the_seven_agreed_terms() -> None:
    assert bt.BANNED_TERMS == (
        "normal",
        "abnormal",
        "benign",
        "diagnosis",
        "diagnose",
        "risk score",
        "interpretation",
    )


@pytest.mark.parametrize("term", bt.BANNED_TERMS)
def test_every_term_is_found_case_insensitively(term: str) -> None:
    assert bt.find_terms(f"Result is {term.upper()} today") == [term]


def test_multi_word_term_tolerates_extra_whitespace() -> None:
    assert bt.find_terms("high risk   score here") == ["risk score"]


@pytest.mark.parametrize("text", ["normalize the name", "abnormality", "diagnostics", "paranormal"])
def test_word_boundaries_prevent_partial_matches(text: str) -> None:
    assert bt.find_terms(text) == []


def test_clean_text_has_no_terms() -> None:
    assert bt.find_terms("Review due on 12 January") == []


def test_python_string_literal_is_flagged_with_line(tmp_path: Path) -> None:
    write(tmp_path, "app/msg.py", 'X = 1\nLABEL = "Result: Normal"\n')
    findings = bt.scan(tmp_path)
    assert [(f.path, f.line, f.term) for f in findings] == [("app/msg.py", 2, "normal")]


def test_docstring_is_flagged_because_openapi_publishes_it(tmp_path: Path) -> None:
    write(tmp_path, "app/api.py", 'def f() -> None:\n    """Gives a diagnosis."""\n')
    assert [f.term for f in bt.scan(tmp_path)] == ["diagnosis"]


def test_comments_are_not_scanned(tmp_path: Path) -> None:
    write(tmp_path, "app/ok.py", "x = 1  # benign comment about a normal day\n")
    assert bt.scan(tmp_path) == []


def test_fstring_literal_part_is_flagged(tmp_path: Path) -> None:
    write(tmp_path, "app/f.py", 'name = "x"\nm = f"{name} is benign"\n')
    assert [f.term for f in bt.scan(tmp_path)] == ["benign"]


def test_text_file_lines_are_scanned(tmp_path: Path) -> None:
    write(tmp_path, "contracts/schema.json", '{\n  "description": "Abnormal flag"\n}\n')
    write(tmp_path, "app/templates/sms.txt", "Hello\nplease note interpretation\n")
    found = {(f.path, f.line, f.term) for f in bt.scan(tmp_path)}
    assert found == {
        ("contracts/schema.json", 2, "abnormal"),
        ("app/templates/sms.txt", 2, "interpretation"),
    }


def test_files_outside_scope_are_ignored(tmp_path: Path) -> None:
    write(tmp_path, "tests/t.py", 'X = "normal"\n')
    write(tmp_path, "docs/a.md", "normal\n")
    write(tmp_path, "contracts/image.png", "normal")
    assert bt.scan(tmp_path) == []


def test_run_fails_on_finding_and_passes_when_clean(tmp_path: Path) -> None:
    write(tmp_path, "app/m.py", 'X = "benign"\n')
    assert bt.run(tmp_path, ALLOWLIST) == 1
    write(tmp_path, "app/m.py", 'X = "fine"\n')
    assert bt.run(tmp_path, ALLOWLIST) == 0


def test_allowlist_entry_with_reason_permits_the_hit(tmp_path: Path) -> None:
    write(tmp_path, "contracts/rec.json", '{"printed": "normal"}\n')
    write(
        tmp_path,
        ALLOWLIST.as_posix(),
        '[[allow]]\npath = "contracts/rec.json"\nterm = "normal"\n'
        'reason = "Recorded lab-printed text, not our own string."\n',
    )
    assert bt.run(tmp_path, ALLOWLIST) == 0


def test_allowlist_entry_only_covers_its_own_path_and_term(tmp_path: Path) -> None:
    write(tmp_path, "contracts/rec.json", '{"a": "normal", "b": "benign"}\n')
    write(
        tmp_path,
        ALLOWLIST.as_posix(),
        '[[allow]]\npath = "contracts/rec.json"\nterm = "normal"\n'
        'reason = "Recorded lab-printed text, not our own string."\n',
    )
    assert bt.run(tmp_path, ALLOWLIST) == 1


def test_allowlist_entry_without_enough_reason_is_rejected(tmp_path: Path) -> None:
    write(
        tmp_path,
        ALLOWLIST.as_posix(),
        '[[allow]]\npath = "contracts/rec.json"\nterm = "normal"\nreason = "needed"\n',
    )
    with pytest.raises(bt.AllowlistError):
        bt.load_allowlist(tmp_path / ALLOWLIST)
    assert bt.run(tmp_path, ALLOWLIST) == 1


def test_allowlist_entry_with_unknown_term_is_rejected(tmp_path: Path) -> None:
    write(
        tmp_path,
        ALLOWLIST.as_posix(),
        '[[allow]]\npath = "a.json"\nterm = "healthy"\n'
        'reason = "A long enough written reason here."\n',
    )
    with pytest.raises(bt.AllowlistError):
        bt.load_allowlist(tmp_path / ALLOWLIST)


def test_stale_allowlist_entry_fails_the_check(tmp_path: Path) -> None:
    write(tmp_path, "app/m.py", 'X = "fine"\n')
    write(
        tmp_path,
        ALLOWLIST.as_posix(),
        '[[allow]]\npath = "app/m.py"\nterm = "normal"\n'
        'reason = "Used to hold lab-printed text, now removed."\n',
    )
    assert bt.run(tmp_path, ALLOWLIST) == 1


def test_missing_allowlist_means_no_exceptions(tmp_path: Path) -> None:
    assert bt.load_allowlist(tmp_path / ALLOWLIST) == []


def test_this_repository_is_clean(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(REPO_ROOT)
    assert bt.main() == 0


# --- T0.1b: identifiers, API schema names, process exit code -------------------------------


@pytest.mark.parametrize(
    ("source", "term"),
    [
        ("abnormal_flag = 1\n", "abnormal"),
        ("isNormal = True\n", "normal"),
        ("risk_score = 0\n", "risk score"),
        ("class Diagnosis:\n    pass\n", "diagnosis"),
        ("def get_benign() -> None: ...\n", "benign"),
        ("async def diagnose_patient() -> None: ...\n", "diagnose"),
        ("def f(interpretation: int) -> None: ...\n", "interpretation"),
        ("def f(*, isNormal: int) -> None: ...\n", "normal"),
        ("x = obj.risk_score\n", "risk score"),
        ("f(abnormal_flag=1)\n", "abnormal"),
        ("from m import Benign\n", "benign"),
        ("import m as normal_m\n", "normal"),
        ("try:\n    pass\nexcept ValueError as diagnosisError:\n    pass\n", "diagnosis"),
    ],
)
def test_python_identifiers_are_flagged(tmp_path: Path, source: str, term: str) -> None:
    write(tmp_path, "app/ids.py", source)
    assert term in {f.term for f in bt.scan(tmp_path)}


@pytest.mark.parametrize(
    "source",
    ["normalize = 1\n", "isFormal = True\n", "class Diagnostics:\n    pass\n", "score = 1\n"],
)
def test_similar_but_clean_identifiers_pass(tmp_path: Path, source: str) -> None:
    write(tmp_path, "app/ids.py", source)
    assert bt.scan(tmp_path) == []


@pytest.mark.parametrize(
    ("text", "terms"),
    [
        ("abnormal_flag", ["abnormal"]),
        ("isNormal", ["normal"]),
        ("risk_score", ["risk score"]),
        ("riskScore", ["risk score"]),
        ("RiskScore", ["risk score"]),
        ("NORMAL_RANGE", ["normal"]),
        ("HTTPNormal", ["normal"]),
        ("normalize", []),
        ("risk_and_score", []),
    ],
)
def test_snake_and_camel_case_are_split_before_matching(text: str, terms: list[str]) -> None:
    assert bt.find_terms(text) == terms


def test_identifier_finding_reports_line_and_name(tmp_path: Path) -> None:
    write(tmp_path, "app/ids.py", "x = 1\nabnormal_flag = 2\n")
    assert [(f.line, f.term, f.snippet) for f in bt.scan(tmp_path)] == [
        (2, "abnormal", "abnormal_flag")
    ]


def test_identifier_hit_can_be_allow_listed_with_a_reason(tmp_path: Path) -> None:
    write(tmp_path, "app/ids.py", "from stats import NormalDist\n")
    write(
        tmp_path,
        ALLOWLIST.as_posix(),
        '[[allow]]\npath = "app/ids.py"\nterm = "normal"\n'
        'reason = "Third-party class name, not our own API."\n',
    )
    assert bt.run(tmp_path, ALLOWLIST) == 0


def test_openapi_schema_of_the_real_app_has_no_banned_terms() -> None:
    from app.main import app

    spec = json.dumps(app.openapi())
    assert bt.find_terms(spec) == []


def test_openapi_scan_catches_a_banned_field_name() -> None:
    from fastapi import FastAPI
    from pydantic import BaseModel

    class Result(BaseModel):
        abnormal_flag: bool

    demo = FastAPI()

    @demo.get("/r")
    def read() -> Result:
        return Result(abnormal_flag=False)

    assert bt.find_terms(json.dumps(demo.openapi())) == ["abnormal"]


def test_openapi_scan_catches_a_banned_term_in_a_description() -> None:
    from fastapi import FastAPI

    demo = FastAPI(description="Returns the risk score for a visit.")
    assert bt.find_terms(json.dumps(demo.openapi())) == ["risk score"]


def _run_script(cwd: Path) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "PYTHONPATH": str(REPO_ROOT)}
    return subprocess.run(
        [sys.executable, "-m", "scripts.check_banned_terms"],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_script_exits_nonzero_and_names_the_file_for_a_banned_string(tmp_path: Path) -> None:
    write(tmp_path, "app/_tmp.py", 'BAD = "Result: normal"\n')
    result = _run_script(tmp_path)
    assert result.returncode != 0
    assert "app/_tmp.py:1" in result.stderr
    assert "normal" in result.stderr


def test_script_exits_nonzero_for_a_banned_identifier(tmp_path: Path) -> None:
    write(tmp_path, "app/_tmp.py", "risk_score = 1\n")
    result = _run_script(tmp_path)
    assert result.returncode != 0
    assert "risk score" in result.stderr


def test_script_exits_zero_on_a_clean_tree(tmp_path: Path) -> None:
    write(tmp_path, "app/ok.py", 'GREETING = "hello"\n')
    result = _run_script(tmp_path)
    assert result.returncode == 0
    assert "ok" in result.stdout
