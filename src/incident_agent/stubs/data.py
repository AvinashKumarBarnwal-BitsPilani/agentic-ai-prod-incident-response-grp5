"""Loads the stand-in fixtures."""
from datetime import datetime
from functools import lru_cache
from pathlib import Path

import yaml


# Read the made-up data once and keep it in memory
@lru_cache
def fixtures() -> dict:
    return yaml.safe_load(Path(__file__).with_name("fixtures.yaml").read_text(encoding="utf-8"))


# Turn a time text into a datetime
def parse(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))
