"""Client build checks.

The mod appends three query parameters to the game's version URL:
    dotg_build  SHA-256 of GameAssembly.dll + global-metadata.dat (the game's compiled code)
    dotg_mod    the mod's version
    dotg_proto  the mod <-> server protocol version

Rollback needs identical game logic on both machines, so the server refuses
builds it does not know instead of letting matches desync.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from . import PROTOCOL_VERSION


@dataclass
class BuildCheck:
    ok: bool
    reason: str = ""


def load_allowed(path: Path) -> set[str]:
    """One hash per line; text after # is a comment."""
    if not path.exists():
        return set()
    hashes = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        value = line.split("#", 1)[0].strip().lower()
        if value:
            hashes.add(value)
    return hashes


def check(query: dict[str, str], allowed: set[str], allow_unknown: bool) -> BuildCheck:
    proto = query.get("dotg_proto")
    if proto is None:
        return BuildCheck(False, "Client is not running the Defense of the Grid mod.")
    if proto != str(PROTOCOL_VERSION):
        return BuildCheck(False, f"Mod protocol {proto}, server protocol {PROTOCOL_VERSION}. Update the mod or the server.")
    build = query.get("dotg_build", "").lower()
    if build in allowed or allow_unknown:
        return BuildCheck(True)
    return BuildCheck(False, f"Unknown game build {build[:12]}. Ask the server host to allow it.")
