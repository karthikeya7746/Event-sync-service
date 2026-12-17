import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest


@pytest.fixture
def write_data(tmp_path: Path) -> Callable[..., Path]:
    """Write CRM/Calendar JSON files into a temp data dir and return the dir.
    Pass a string to write raw (possibly invalid) file content."""

    def _write(crm: Any = (), calendar: Any = ()) -> Path:
        data_dir = tmp_path / "data"
        data_dir.mkdir(exist_ok=True)
        for name, content in (("crm_events.json", crm), ("calendar_events.json", calendar)):
            text = content if isinstance(content, str) else json.dumps(list(content))
            (data_dir / name).write_text(text, encoding="utf-8")
        return data_dir

    return _write
