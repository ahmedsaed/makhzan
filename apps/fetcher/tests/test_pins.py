"""The fetcher sends with the worker's own HTTP stack: its pins are the ingestion lock's.

A shop's edge scores a client by its TLS and HTTP fingerprint, so a relayed
request must leave through the same httpx, httpcore, h11 and CA bundle as one
the worker sends itself. When apps/ingestion/poetry.lock moves, this fails
until requirements.txt follows.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def _pins() -> dict[str, str]:
    text = (ROOT / "apps/fetcher/requirements.txt").read_text()
    out = {}
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            name, _, version = line.partition("==")
            assert version, f"not pinned: {line}"
            out[name.lower()] = version
    return out


def _lock() -> dict[str, str]:
    data = tomllib.loads((ROOT / "apps/ingestion/poetry.lock").read_text())
    return {p["name"].lower(): p["version"] for p in data["package"]}


def test_every_pin_is_the_ingestion_locks_version():
    lock = _lock()
    for name, version in _pins().items():
        assert lock.get(name) == version, f"{name}: fetcher {version}, ingestion {lock.get(name)}"


def test_httpx_and_its_dependencies_are_all_pinned():
    pins = _pins()
    for name in ("httpx", "httpcore", "h11", "anyio", "certifi", "idna"):
        assert name in pins


def test_both_images_start_from_the_same_python():
    def base(path: str) -> str:
        match = re.search(r"^FROM (\S+)", (ROOT / path).read_text(), re.M)
        return match.group(1)

    assert base("apps/fetcher/Dockerfile") == base("apps/ingestion/Dockerfile")
