import tomllib
from pathlib import Path

import rollcast


def test_version_matches_the_project_file() -> None:
    project = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))
    assert rollcast.__version__ == project["project"]["version"]
