"""Packet headers for arena traffic (from the client's Connector.Serialize).

TCP: u16 size, u8 flag1, u8 sequence, u32 command  (8 bytes; size includes the header)
UDP: u16 size, u16 session id, u32 command          (8 bytes)
"""

from __future__ import annotations

import asyncio
import struct

TCP_HEADER = struct.Struct("<HBBI")
UDP_HEADER = struct.Struct("<HHI")
HEADER_SIZE = 8
MAX_PACKET = 0xFFFF


def tcp_frame(command: int, payload: bytes) -> bytes:
    return TCP_HEADER.pack(HEADER_SIZE + len(payload), 0, 0, command) + payload


def udp_frame(command: int, payload: bytes, session_id: int) -> bytes:
    return UDP_HEADER.pack(HEADER_SIZE + len(payload), session_id, command) + payload


async def read_tcp_frame(reader: asyncio.StreamReader) -> tuple[int, bytes]:
    header = await reader.readexactly(HEADER_SIZE)
    size, _flag, _seq, command = TCP_HEADER.unpack(header)
    if size < HEADER_SIZE:
        raise ValueError(f"bad frame size {size}")
    return command, await reader.readexactly(size - HEADER_SIZE)


def parse_udp(datagram: bytes) -> tuple[int, int, bytes]:
    """Returns (session id, command, payload)."""
    size, session_id, command = UDP_HEADER.unpack_from(datagram)
    if not HEADER_SIZE <= size <= len(datagram):
        raise ValueError(f"bad datagram size {size}")
    return session_id, command, datagram[HEADER_SIZE:size]
