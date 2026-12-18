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


def test_identifiers_and_comments_are_not_scanned(tmp_path: Path) -> None:
    write(tmp_path, "app/ok.py", "normal = 1  # benign comment\ndef diagnose() -> None: ...\n")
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
