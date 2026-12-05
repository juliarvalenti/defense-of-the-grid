"""Client build checks.

tools/patch_game.py puts two query parameters in the game's version URL:
    dotg_build  SHA-256 of GameAssembly.dll + the unpatched global-metadata.dat
                (the game's compiled code; the same whichever server it points at)
    dotg_proto  the patch <-> server protocol version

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
        return BuildCheck(False, "This game is not patched for Defense of the Grid.")
    if proto != str(PROTOCOL_VERSION):
        return BuildCheck(False, f"Patch protocol {proto}, server protocol {PROTOCOL_VERSION}. Update the patcher or the server.")
    build = query.get("dotg_build", "").lower()
    if build in allowed or allow_unknown:
        return BuildCheck(True)
    return BuildCheck(False, f"Unknown game build {build[:12]}. Ask the server host to allow it.")
