"""Codec and handshake tests. They use a small stand-in schema, so they run without a game install."""

import struct

import pytest

from dotg import arena
from dotg.protocol import codec
from dotg.protocol.framing import parse_udp, tcp_frame, udp_frame

FAKE_PACKETS = {
    "AC_JoinOk": {"key": 1602334926, "fields": [
        ("slot", "scalar", "i32"), ("result", "scalar", "i32"),
        ("sessionId", "scalar", "i32"), ("udpPort", "scalar", "i32")]},
    "CCA_Action": {"key": 310953207, "fields": [
        ("actionId", "scalar", "i16"), ("clientTimestamp", "scalar", "i64"),
        ("inputs", "list", {"count": "u16", "item": "i32"})]},
    "AC_InitP2P": {"key": 1627133838, "fields": [
        ("targetIP", "scalar", "str"), ("targetPort", "scalar", "i32"),
        ("type", "scalar", "i32"), ("role", "scalar", "i32")]},
}


@pytest.fixture(autouse=True)
def fake_schema(monkeypatch):
    monkeypatch.setattr(codec, "PACKETS", FAKE_PACKETS)
    monkeypatch.setattr(codec, "STRUCTS", {})
    monkeypatch.setattr(codec, "PACKETS_BY_KEY", {v["key"]: k for k, v in FAKE_PACKETS.items()})


def test_join_ok_matches_known_bytes():
    # Same layout the client decodes: four little-endian int32s.
    key, payload = codec.encode("AC_JoinOk", slot=1, result=0, sessionId=6, udpPort=26000)
    assert key == 1602334926
    assert payload == struct.pack("<iiii", 1, 0, 6, 26000)


def test_roundtrip_with_list_and_string():
    key, payload = codec.encode("CCA_Action", actionId=3, clientTimestamp=123456789, inputs=[1, -2, 3])
    assert codec.decode(key, payload) == ("CCA_Action", {"actionId": 3, "clientTimestamp": 123456789,
                                                         "inputs": [1, -2, 3]})
    key, payload = codec.encode("AC_InitP2P", targetIP="100.64.1.2", targetPort=5000, type=1, role=0)
    assert payload[:2] == struct.pack("<H", len("100.64.1.2"))
    assert codec.decode(key, payload)[1]["targetIP"] == "100.64.1.2"


def test_frames():
    frame = tcp_frame(42, b"abc")
    assert frame[:2] == struct.pack("<H", 11) and frame[-3:] == b"abc"
    assert parse_udp(udp_frame(42, b"xy", session_id=7)) == (7, 42, b"xy")


@pytest.mark.parametrize("me, other, expected", [
    # Both on Tailscale: punch straight to the peer's Tailscale address.
    ({"privateIP": "100.70.1.1"}, {"privateIP": "100.80.2.2", "privatePort": 4000,
                                   "publicIP": "203.0.113.9", "publicPort": 5000}, ("100.80.2.2", 4000)),
    # Different networks: use what STUN reported.
    ({"privateIP": "192.168.1.5"}, {"privateIP": "8.8.8.8", "privatePort": 4000,
                                    "publicIP": "203.0.113.9", "publicPort": 5000}, ("203.0.113.9", 5000)),
])
def test_pick_target(me, other, expected):
    assert arena.pick_target(me, other, None) == expected
