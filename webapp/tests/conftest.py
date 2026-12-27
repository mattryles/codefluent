"""Shared fixtures for webapp tests."""

import json
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

# Add webapp/ to sys.path so `from extract_prompts import ...` works at import time
WEBAPP_DIR = Path(__file__).resolve().parent.parent
if str(WEBAPP_DIR) not in sys.path:
    sys.path.insert(0, str(WEBAPP_DIR))

import main  # noqa: E402

from starlette.testclient import TestClient


@pytest.fixture()
def client(tmp_path, monkeypatch):
    """TestClient with DATA_DIR pointed at a temp directory."""
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    monkeypatch.setattr(main, "DATA_DIR", data_dir)

    # Clear rate limiter between tests
    main._score_timestamps.clear()

    return TestClient(main.app)


@pytest.fixture()
def mock_claude(monkeypatch):
    """Replace main.ask_claude, so no test reaches the real CLI."""
    mock = MagicMock()
    monkeypatch.setattr(main, "ask_claude", mock)
    return mock


def _mock_project_encoded() -> str:
    """Return an encoded project path within the user's home directory for tests."""
    home = str(Path.home())  # e.g., /home/fdpearce
    return home.replace("/", "-") + "-testproject"  # e.g., -home-fdpearce-testproject


@pytest.fixture()
def mock_sessions_dir(tmp_path):
    """Create a temp directory with mock JSONL session files."""
    projects_dir = tmp_path / "projects"
    project_encoded = _mock_project_encoded()
    project = projects_dir / project_encoded
    project.mkdir(parents=True)

    home = str(Path.home())
    mock_cwd = f"{home}/testproject"

    session_id = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
    lines = [
        {
            "type": "user",
            "sessionId": session_id,
            "version": "2.1.44",
            "cwd": mock_cwd,
            "message": {"role": "user", "content": "Implement a hello world function"},
            "uuid": "msg-1",
            "timestamp": "2026-03-01T10:00:00.000Z",
        },
        {
            "type": "assistant",
            "message": {
                "model": "claude-sonnet-4-20250514",
                "role": "assistant",
                "content": [{"type": "text", "text": "Here is the implementation..."}],
                "usage": {"input_tokens": 100, "output_tokens": 50},
            },
            "timestamp": "2026-03-01T10:00:05.000Z",
        },
        {
            "type": "user",
            "sessionId": session_id,
            "cwd": mock_cwd,
            "message": {"role": "user", "content": "Add error handling to the function"},
            "uuid": "msg-2",
            "timestamp": "2026-03-01T10:01:00.000Z",
        },
    ]

    jsonl_file = project / f"{session_id}.jsonl"
    with open(jsonl_file, "w") as f:
        for line in lines:
            f.write(json.dumps(line) + "\n")

    return projects_dir
