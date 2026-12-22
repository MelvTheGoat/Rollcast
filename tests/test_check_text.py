from pathlib import Path

import pytest

from tools.check_text import main, problems, slug


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("A Robust tool", "hype word 'Robust'"),
        ("Done \U0001f680", "emoji"),
        ("[a](missing.md)", "link to missing file 'missing.md'"),
        ("# One\n[a](#two)", "link to missing heading '#two'"),
    ],
)
def test_each_problem_is_found(tmp_path: Path, text: str, expected: str) -> None:
    page = tmp_path / "page.md"
    page.write_text(text, encoding="utf-8")
    (found,) = problems(page)
    assert found.endswith(expected)


def test_good_text_passes(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "b.md").write_text("# IFRS 9: stage 1 (US)\n", encoding="utf-8")
    (tmp_path / "README.md").write_text(
        "# Home\n[b](docs/b.md#ifrs-9-stage-1-us) [w](https://example.com) [h](#home)\n",
        encoding="utf-8",
    )
    assert main(tmp_path) == 0


def test_a_problem_gives_exit_code_1(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text("A seamless tool", encoding="utf-8")
    assert main(tmp_path) == 1


def test_slug_matches_github() -> None:
    assert slug("Days past due (DPD)") == "days-past-due-dpd"
