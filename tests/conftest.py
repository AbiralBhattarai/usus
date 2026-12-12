from __future__ import annotations

import pytest

from usus.config import Config
from usus.store import Store


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("USUS_HOME", str(tmp_path))
    return tmp_path


@pytest.fixture
def cfg(home) -> Config:
    return Config.load(home)


@pytest.fixture
def store(home) -> Store:
    return Store(home)


@pytest.fixture
def sample_workflow() -> dict:
    return {
        "name": "youtube_post",
        "description": "Upload a video to YouTube with captions",
        "triggers": ["post to youtube"],
        "params": {"video_path": "path", "title": "str"},
        "preferences": {"privacy": "unlisted", "channel": "My Dev Channel"},
        "steps": [
            {"tool": "mcp__ffmpeg__add_captions", "args": {"input": "{{video_path}}"}},
            {"tool": "mcp__playwright__browser_navigate",
             "args": {"url": "https://studio.youtube.com"}},
            {"note": "Set title and privacy, click Publish", "confirm": True},
        ],
        "pitfalls": ["Dismiss the 'verify account' modal first"],
    }
