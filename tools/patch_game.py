"""Point Power Rangers: Battle for the Grid at a Defense of the Grid server.

The game has one hardcoded server address, the "version URL", stored as a string
literal in BattleForTheGrid_Data/il2cpp_data/Metadata/global-metadata.dat. This
script appends a new literal to the end of that file and points the old literal's
entry at it. Nothing else in the game is changed, and the original is backed up.

    python tools/patch_game.py set 100.101.102.103          # port defaults to 25000
    python tools/patch_game.py set myserver.example.com:25000
    python tools/patch_game.py status
    python tools/patch_game.py restore

Run `set` again to switch servers. Steam's "Verify integrity of game files" also
undoes the patch.

No dependencies beyond the Python standard library.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import shutil
import struct
import sys
from pathlib import Path

PROTOCOL_VERSION = 1  # keep in step with server/dotg/__init__.py

SANITY = 0xFAB11BAF
SUPPORTED_VERSIONS = {24}  # Unity 2019.4's IL2CPP metadata format
ORIGINAL_HOST = b"https://prod.prcon.nwaygames.com:25000/auth/version"
METADATA = Path("BattleForTheGrid_Data/il2cpp_data/Metadata/global-metadata.dat")
BACKUP_SUFFIX = ".orig"
STEAM_SUBDIR = Path("steamapps/common/Power Rangers Battle for the Grid")


# --- Locating the game ----------------------------------------------------------

def steam_libraries() -> list[Path]:
    roots = [Path(r"C:\Program Files (x86)\Steam"), Path(r"C:\Program Files\Steam"),
             Path.home() / ".steam/steam", Path.home() / ".local/share/Steam"]
    libraries = []
    for root in roots:
        vdf = root / "steamapps/libraryfolders.vdf"
        if vdf.exists():
            for path in re.findall(r'"path"\s+"([^"]+)"', vdf.read_text(encoding="utf-8", errors="ignore")):
                libraries.append(Path(path.replace("\\\\", "\\")))
        libraries.append(root)
    return libraries


def find_game(explicit: Path | None) -> Path:
    candidates = [explicit] if explicit else [lib / STEAM_SUBDIR for lib in steam_libraries()]
    for game in candidates:
        if game and (game / METADATA).exists():
            return game
    raise SystemExit("Could not find the game. Pass --game <folder containing BattleForTheGrid.exe>.")


# --- Metadata -------------------------------------------------------------------

class Metadata:
    def __init__(self, data: bytes) -> None:
        sanity, version = struct.unpack_from("<Ii", data, 0)
        if sanity != SANITY:
            raise SystemExit("global-metadata.dat is not IL2CPP metadata (bad header).")
        if version not in SUPPORTED_VERSIONS:
            raise SystemExit(f"Unsupported metadata version {version}; this patcher knows {sorted(SUPPORTED_VERSIONS)}.")
        self.data = bytearray(data)
        self.table, self.table_size, self.strings, _ = struct.unpack_from("<4i", data, 8)

    def literals(self):
        for i in range(self.table_size // 8):
            entry = self.table + i * 8
            length, index = struct.unpack_from("<Ii", self.data, entry)
            start = self.strings + index
            yield i, entry, bytes(self.data[start:start + length])

    def find(self, needle: bytes) -> tuple[int, int, bytes]:
        hits = [hit for hit in self.literals() if needle in hit[2]]
        if len(hits) != 1:
            raise SystemExit(f"Expected one version URL literal, found {len(hits)}. Unknown game build?")
        return hits[0]

    def repoint(self, entry: int, text: bytes) -> None:
        """Append `text` and point the literal entry at it."""
        while len(self.data) % 4:
            self.data.append(0)
        index = len(self.data) - self.strings
        self.data += text
        struct.pack_into("<Ii", self.data, entry, len(text), index)


def build_hash(game: Path, original_metadata: bytes) -> str:
    """SHA-256 of GameAssembly.dll + the unpatched metadata: the game's compiled code."""
    sha = hashlib.sha256()
    sha.update((game / "GameAssembly.dll").read_bytes())
    sha.update(original_metadata)
    return sha.hexdigest()


def version_url(host: str, port: int, build: str) -> str:
    # {market} and {version} are filled in by the game itself.
    return (f"http://{host}:{port}/auth/version?market={{market}}&version={{version}}"
            f"&dotg_build={build}&dotg_proto={PROTOCOL_VERSION}")


# --- Commands -------------------------------------------------------------------

def original_bytes(path: Path) -> bytes:
    backup = path.with_name(path.name + BACKUP_SUFFIX)
    if backup.exists():
        return backup.read_bytes()
    data = path.read_bytes()
    if ORIGINAL_HOST not in data:
        raise SystemExit(f"{path} is already modified and there is no {backup.name} backup. "
                         "Verify the game files in Steam, then try again.")
    return data


def cmd_set(game: Path, target: str) -> None:
    host, _, port = target.rpartition(":") if ":" in target else (target, "", "25000")
    if not re.fullmatch(r"[A-Za-z0-9.\-]+", host or ""):
        raise SystemExit(f"Not a hostname or IPv4 address: {host!r}")
    path = game / METADATA
    original = original_bytes(path)
    backup = path.with_name(path.name + BACKUP_SUFFIX)
    if not backup.exists():
        shutil.copy2(path, backup)
        print(f"Backed up original to {backup.name}")

    meta = Metadata(original)
    index, entry, literal = meta.find(ORIGINAL_HOST)
    build = build_hash(game, original)
    url = version_url(host, int(port), build)
    new_literal = re.sub(rb'"VersionUrl":\s*"[^"]*"', b'"VersionUrl": "' + url.encode() + b'"', literal)
    meta.repoint(entry, new_literal)
    path.write_bytes(meta.data)
    print(f"Patched literal #{index}: game now connects to http://{host}:{port}")
    print(f"Build hash (give this to the server host): {build}")


def cmd_status(game: Path) -> None:
    path = game / METADATA
    meta = Metadata(path.read_bytes())
    for index, _, literal in meta.literals():
        if b'"VersionUrl"' in literal:
            print(f"Literal #{index}: {literal.decode(errors='replace')}")
    backup = path.with_name(path.name + BACKUP_SUFFIX)
    print("Backup:", backup.name if backup.exists() else "none (game is unpatched or was verified by Steam)")


def cmd_restore(game: Path) -> None:
    path = game / METADATA
    backup = path.with_name(path.name + BACKUP_SUFFIX)
    if not backup.exists():
        raise SystemExit("No backup found; nothing to restore. Steam's file verification also restores it.")
    shutil.copy2(backup, path)
    backup.unlink()
    print("Restored the original global-metadata.dat.")


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--game", type=Path, help="Game folder (found automatically in Steam libraries)")
    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("set", help="Point the game at a server")
    s.add_argument("server", help="host or host:port (port defaults to 25000)")
    sub.add_parser("status", help="Show which server the game points at")
    sub.add_parser("restore", help="Undo the patch")
    args = p.parse_args(argv)

    game = find_game(args.game)
    if args.command == "set":
        cmd_set(game, args.server)
    elif args.command == "status":
        cmd_status(game)
    else:
        cmd_restore(game)


if __name__ == "__main__":
    sys.exit(main())
