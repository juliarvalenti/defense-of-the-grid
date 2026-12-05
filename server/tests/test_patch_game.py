"""The metadata patcher, on a synthetic global-metadata.dat."""

import importlib.util
import struct
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("patch_game", ROOT / "tools" / "patch_game.py")
patch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(patch)

ORIGINAL = (b'{ "VersionUrl": "https://prod.prcon.nwaygames.com:25000/auth/version'
            b'?market={market}&version={version}" }')


def make_game(tmp_path: Path) -> Path:
    """A game folder whose metadata has three literals, the URL in the middle, and trailing sections."""
    literals = [b"hello", ORIGINAL, b"world"]
    data, entries = b"", b""
    for lit in literals:
        entries += struct.pack("<Ii", len(lit), len(data))
        data += lit
    header_size = 8 + 4 * 4
    table = header_size
    strings = table + len(entries)
    blob = (struct.pack("<Ii", patch.SANITY, 24) + struct.pack("<4i", table, len(entries), strings, len(data))
            + entries + data + b"\x00" * 64)  # stand-in for the sections after the string data
    meta = tmp_path / patch.METADATA
    meta.parent.mkdir(parents=True)
    meta.write_bytes(blob)
    (tmp_path / "GameAssembly.dll").write_bytes(b"code")
    return tmp_path


def literals(game: Path) -> list[bytes]:
    return [lit for _, _, lit in patch.Metadata((game / patch.METADATA).read_bytes()).literals()]


def test_set_switch_restore(tmp_path):
    game = make_game(tmp_path)
    original = (game / patch.METADATA).read_bytes()

    patch.cmd_set(game, "some-long-host.tail1234.ts.net:25555")
    hello, url, world = literals(game)
    assert (hello, world) == (b"hello", b"world")
    assert url.startswith(b'{ "VersionUrl": "http://some-long-host.tail1234.ts.net:25555/auth/version'
                          b'?market={market}&version={version}&dotg_build=')
    assert url.endswith(b'&dotg_proto=1" }')

    patch.cmd_set(game, "127.0.0.1")
    patched = (game / patch.METADATA).read_bytes()
    assert b"http://127.0.0.1:25000/" in literals(game)[1]
    assert b"some-long-host" not in patched                  # switching rebuilds from the backup
    assert patched[:len(original)] != original               # only the literal entry changed...
    assert patched[len(original) // 2:len(original)] == original[len(original) // 2:]  # ...not the tail

    patch.cmd_restore(game)
    assert (game / patch.METADATA).read_bytes() == original
    assert not (game / patch.METADATA).with_name("global-metadata.dat.orig").exists()


def test_build_hash_ignores_target_server(tmp_path):
    game = make_game(tmp_path)
    original = (game / patch.METADATA).read_bytes()
    patch.cmd_set(game, "a.example")
    first = literals(game)[1].split(b"dotg_build=")[1][:64]
    patch.cmd_set(game, "b.example")
    assert literals(game)[1].split(b"dotg_build=")[1][:64] == first == patch.build_hash(game, original).encode()


def test_refuses_modified_file_without_backup(tmp_path):
    game = make_game(tmp_path)
    meta = game / patch.METADATA
    meta.write_bytes(meta.read_bytes().replace(b"nwaygames", b"elsewhere"))
    with pytest.raises(SystemExit, match="already modified"):
        patch.cmd_set(game, "127.0.0.1")


def test_rejects_bad_host(tmp_path):
    with pytest.raises(SystemExit, match="Not a hostname"):
        patch.cmd_set(make_game(tmp_path), "bad host/../x")
