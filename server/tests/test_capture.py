"""Capture proxy against a fake nWay: HTTP rewriting, arena relay, AC_JoinOk rewrite, redaction."""

import asyncio
import json
import socket
import struct
from argparse import Namespace

from aiohttp import ClientSession, web

from dotg import capture
from dotg.protocol import codec
from dotg.protocol.framing import read_tcp_frame, tcp_frame

JOIN_OK = {"key": 1602334926, "fields": [
    ("slot", "scalar", "i32"), ("result", "scalar", "i32"),
    ("sessionId", "scalar", "i32"), ("udpPort", "scalar", "i32")]}


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_redact():
    data = {"loginkey": "abc123", "pid": "p1", "ip": "8.8.8.8", "lan": "192.168.1.4",
            "nested": [{"session_token": "zzz"}], "note": "from 1.2.3.4"}
    assert capture.redact(data) == {"loginkey": "<redacted:6>", "pid": "p1", "ip": "x.x.x.x",
                                    "lan": "192.168.1.4", "nested": [{"session_token": "<redacted:3>"}],
                                    "note": "from x.x.x.x"}


def test_parse_body_expands_nested_json_and_forms():
    assert capture.parse_body('{"settings": "{\\"a\\": 1}"}') == {"settings": {"a": 1}}
    assert capture.parse_body("pid=p1&data=%7B%22x%22%3A2%7D") == {"pid": "p1", "data": {"x": 2}}


def test_end_to_end(tmp_path, monkeypatch):
    monkeypatch.setattr(codec, "PACKETS", {"AC_JoinOk": JOIN_OK})
    monkeypatch.setattr(codec, "STRUCTS", {})
    monkeypatch.setattr(codec, "PACKETS_BY_KEY", {JOIN_OK["key"]: "AC_JoinOk"})
    asyncio.run(_end_to_end(tmp_path))


async def _end_to_end(tmp_path):
    up_http, up_arena, proxy_http, relay_base = (free_port() for _ in range(4))
    upstream = f"http://127.0.0.1:{up_http}"
    seen_queries = []

    # Fake nWay HTTP.
    async def version(request):
        seen_queries.append(dict(request.query))
        settings = {"Connection": {"frontendServer": upstream, "nwayplayServer": upstream + "/np",
                                   "notificationServer": "", "spectatorServer": ""}}
        return web.json_response({"result": 0, "settings": json.dumps(settings)})

    async def poll(request):
        return web.json_response({"result": 0, "loginkey": "secret", "match": {
            "arena": {"tcp_host": "127.0.0.1", "tcp_port": up_arena, "udp_host": "127.0.0.1", "udp_port": 4444},
            "stun": {"ip": "203.0.113.5", "port": 3478}}})

    app = web.Application()
    app.router.add_get("/auth/version", version)
    app.router.add_post("/match/poll", poll)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", up_http).start()

    # Fake nWay arena: answers any frame with AC_JoinOk(udpPort=5555).
    async def arena(reader, writer):
        await read_tcp_frame(reader)
        writer.write(tcp_frame(*codec.encode("AC_JoinOk", slot=1, result=0, sessionId=9, udpPort=5555)))
        await writer.drain()

    arena_server = await asyncio.start_server(arena, "127.0.0.1", up_arena)

    cap = capture.Capture(Namespace(upstream=upstream, bind="127.0.0.1", public_host="127.0.0.1",
                                    http_port=proxy_http, relay_port=relay_base, out=tmp_path))
    await cap.start()
    base = f"http://127.0.0.1:{proxy_http}"
    try:
        async with ClientSession() as client:
            r = await client.get(base + "/auth/version?market=steam&version=1&dotg_build=abc&dotg_proto=1")
            settings = json.loads((await r.json())["settings"])
            # dotg_* parameters are not forwarded to nWay.
            assert seen_queries == [{"market": "steam", "version": "1"}]
            # Connection URLs point back at the proxy; the frontend shares the main port.
            assert settings["Connection"]["frontendServer"] == base
            assert settings["Connection"]["nwayplayServer"] == base + "/np"

            r = await client.post(base + "/match/poll", data="pid=p1")
            match = (await r.json())["match"]
            assert match["arena"]["tcp_host"] == "127.0.0.1" and match["arena"]["tcp_port"] != up_arena
            assert match["stun"]["ip"] == "203.0.113.5"  # STUN is not proxied

        # Arena through the relay: AC_JoinOk's udpPort is rewritten to a local relay port.
        reader, writer = await asyncio.open_connection("127.0.0.1", match["arena"]["tcp_port"])
        writer.write(tcp_frame(1, b""))
        command, payload = await asyncio.wait_for(read_tcp_frame(reader), 5)
        slot, result, session_id, udp_port = struct.unpack("<iiii", payload)
        assert (slot, session_id) == (1, 9) and udp_port != 5555 and udp_port >= relay_base
        writer.close()
        await asyncio.sleep(0.1)
    finally:
        await cap.session.close()
        arena_server.close()
        await runner.cleanup()

    run_dir = next(tmp_path.iterdir())
    records = sorted((run_dir / "http").glob("*.json"))
    assert [r.name for r in records] == ["0001_GET_auth_version.json", "0002_POST_match_poll.json"]
    poll_record = json.loads(records[1].read_text())
    assert poll_record["response"]["body"]["loginkey"] == "<redacted:6>"
    assert poll_record["response"]["body"]["match"]["stun"]["ip"] == "x.x.x.x"
    arena_log = (run_dir / "tcp" / "arena-001.jsonl").read_text().splitlines()
    join = json.loads(arena_log[-1])
    assert join["name"] == "AC_JoinOk" and join["fields"]["udpPort"] == 5555 and join["rewritten_udpPort"] == udp_port


def test_redact_personal_fields_and_steam_ids():
    data = {"platformTag": "someone", "device_id": "abc", "channel_id": "76561190000000001",
            "friends": [76561190000000001, "76561190000000002"], "name": "Bronze III",
            "note": "id 76561190000000001 here"}
    assert capture.redact(data) == {"platformTag": "<redacted:7>", "device_id": "<redacted:3>",
                                    "channel_id": "<redacted:17>", "friends": ["<steamid>", "<steamid>"],
                                    "name": "Bronze III", "note": "id <steamid> here"}


def test_tcp_json_payload_is_redacted():
    entry = capture.payload_entry(b'{"pid":"p","accessToken":"eyJabc"}')
    assert capture.redact(entry) == {"json": {"pid": "p", "accessToken": "<redacted:6>"}}
    assert capture.payload_entry(b"\x00\x01") == {"hex": "0001"}


def test_redact_folder(tmp_path):
    (tmp_path / "http").mkdir()
    (tmp_path / "tcp").mkdir()
    (tmp_path / "http" / "0001_GET_x.json").write_text(json.dumps({"steam": 76561190000000001}))
    (tmp_path / "tcp" / "lobby.jsonl").write_text(json.dumps({"hex": b'{"accessToken":"secret"}'.hex()}) + "\n")
    capture.redact_folder(tmp_path)
    assert json.loads((tmp_path / "http" / "0001_GET_x.json").read_text()) == {"steam": "<steamid>"}
    assert json.loads((tmp_path / "tcp" / "lobby.jsonl").read_text()) == {"json": {"accessToken": "<redacted:6>"}}


def test_steam_ids_as_keys():
    assert capture.redact({"76561190000000001": "pid1"}) == {"<steamid>": "pid1"}


def test_keyvalue_names_are_kept():
    # ArenaProtocol.KeyValue stat pairs: the field called "key" holds a stat name, not a secret.
    assert capture.redact({"key": "TotalDamage", "value": 7, "login_key": "s"}) == \
        {"key": "TotalDamage", "value": 7, "login_key": "<redacted:1>"}


def test_prefixed_name_fields():
    assert capture.redact({"hostDisplayName": "someone", "owner_nickname": "x", "lobbyName": "Fun"}) == \
        {"hostDisplayName": "<redacted:7>", "owner_nickname": "<redacted:1>", "lobbyName": "Fun"}


def test_binaryformatter_blobs_are_summarized():
    import base64
    raw = b"\x00\x01\x00\x00\x00\xff\xff\xff\xff<DisplayName>k__BackingField<PlatformUserId>k__BackingField 76561190000000001"
    blob = base64.b64encode(raw).decode()
    assert blob.startswith(capture.BINARY_FORMATTER_B64)
    assert capture.redact({"playerData": blob}) == {"playerData": {
        "_redacted_binaryformatter_bytes": len(raw), "fields": ["DisplayName", "PlatformUserId"]}}


def test_sender_names_in_chat():
    msg = {"senderName": "someone", "metadata": {"senderName": {"ps4": None, "steam": "someone", "crossplay": "x"}}}
    assert capture.redact(msg) == {"senderName": "<redacted:7>", "metadata": {"senderName": {
        "ps4": None, "steam": "<redacted:7>", "crossplay": "<redacted:1>"}}}
