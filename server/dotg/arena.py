"""Arena: match join, the P2P handshake, loading and round control.

Handshake, as the client implements it (nway.network.P2PConnection):

    client                          server
    CA_Join (TCP)        ------->
                         <-------   AC_JoinOk(slot, result, sessionId, udpPort)
                         <-------   AC_InitUDP
    (client asks the STUN server for its public address)
    CA_InitUDP (UDP)     ------->   public/private ip:port, NAT behaviour
                         <-------   AC_InitP2P(targetIP, targetPort, type, role)
    (clients punch through to each other, send CC_InitP2P, measure ping)
    CA_InitP2P (TCP)     ------->   isSuccess, rtt
                         <-------   AC_NetworkSelection(type, inputDelay)
                         <-------   AC_StartLoading
    CA_UpdateLoadingProgress ...
                         <-------   AC_StartRound ...

If either client fails P2P, the server falls back to relaying (TCP_RELAY here; UDP_RELAY is TODO).
Everything below the join is written from reading the client and is untested.
"""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import secrets
from dataclasses import dataclass, field

from .config import Config
from .protocol import codec
from .protocol.framing import parse_udp, read_tcp_frame, tcp_frame, udp_frame

LOG = logging.getLogger("dotg.arena")

# ArenaProtocol enums (also in the generated schema's ENUMS).
TCP_RELAY, UDP_RELAY, P2P = 0, 1, 2
NORMAL_HOLE_PUNCHING = 1
HOLE_CREATOR, HOLE_FINDER = 0, 1  # PortPredictionRole; only used for port prediction
DEFAULT_INPUT_DELAY = 2           # frames; the client also adjusts from measured rtt (TODO: tune)


@dataclass
class Peer:
    pid: str
    slot: int
    session_id: int
    writer: asyncio.StreamWriter
    udp_addr: tuple[str, int] | None = None
    init_udp: dict | None = None
    p2p_result: dict | None = None
    loading: int = 0


@dataclass
class Match:
    match_id: str
    pids: list[str]  # by slot, from matchmaking
    peers: dict[int, Peer] = field(default_factory=dict)
    network_type: int | None = None

    def other(self, peer: Peer) -> Peer | None:
        return next((p for s, p in self.peers.items() if s != peer.slot), None)

    def send(self, peer: Peer, packet: str, **fields) -> None:
        command, payload = codec.encode(packet, **fields)
        peer.writer.write(tcp_frame(command, payload))

    def broadcast(self, packet: str, **fields) -> None:
        for peer in self.peers.values():
            self.send(peer, packet, **fields)


def pick_target(me: dict, other: dict, other_seen: tuple[str, int] | None) -> tuple[str, int]:
    """Which address `me` should punch towards.

    Private addresses win when both sides are on the same private network
    (LAN or Tailscale's 100.64.0.0/10); otherwise use what STUN reported,
    then what the server saw on the UDP socket.
    """
    def private(ip: str) -> bool:
        try:
            addr = ipaddress.ip_address(ip)
        except ValueError:
            return False
        return addr.is_private or addr in ipaddress.ip_network("100.64.0.0/10")

    if private(me.get("privateIP", "")) and private(other.get("privateIP", "")):
        return other["privateIP"], other["privatePort"]
    if other.get("publicIP"):
        return other["publicIP"], other["publicPort"]
    if other_seen:
        return other_seen
    return other.get("privateIP", ""), other.get("privatePort", 0)


class Arena(asyncio.DatagramProtocol):
    def __init__(self, config: Config) -> None:
        self.config = config
        self.matches: dict[str, Match] = {}
        self.by_session: dict[int, tuple[Match, Peer]] = {}
        self.transport: asyncio.DatagramTransport | None = None

    # Matchmaking (http_api) calls this when it pairs two players.
    def create_match(self, pids: list[str]) -> str:
        match_id = secrets.token_hex(8)
        self.matches[match_id] = Match(match_id, pids)
        return match_id

    def join_info(self) -> dict:
        """The "arena" and "stun" objects for the match reply
        (client: ArenaServer.Create and Server.Create)."""
        stun_host, _, stun_port = self.config.stun.partition(":")
        return {
            "arena": {"tcp_host": self.config.public_host, "tcp_port": self.config.arena_tcp_port,
                      "udp_host": self.config.public_host, "udp_port": self.config.arena_udp_port,
                      "ws_host": "", "ws_port": 0},
            "stun": {"region": "NA", "ip": stun_host, "port": int(stun_port or 3478)} if stun_host else {},
        }

    async def serve(self) -> None:
        loop = asyncio.get_running_loop()
        await loop.create_datagram_endpoint(lambda: self, local_addr=(self.config.bind, self.config.arena_udp_port))
        server = await asyncio.start_server(self.handle_tcp, self.config.bind, self.config.arena_tcp_port)
        LOG.info("arena on tcp/udp %s:%s", self.config.bind, self.config.arena_tcp_port)
        async with server:
            await server.serve_forever()

    # --- TCP ---------------------------------------------------------------

    async def handle_tcp(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        match: Match | None = None
        peer: Peer | None = None
        try:
            while True:
                command, payload = await asyncio.wait_for(read_tcp_frame(reader), timeout=60)
                name, fields = codec.decode(command, payload)
                if name == "CA_Join":
                    match, peer = self.on_join(fields, writer)
                    if peer is None:
                        return
                elif match and peer:
                    self.on_packet(match, peer, name, fields, command, payload)
                await writer.drain()
        except (asyncio.IncompleteReadError, asyncio.TimeoutError, ConnectionError):
            pass
        finally:
            if match and peer:
                self.on_leave(match, peer)
            writer.close()

    def on_join(self, fields: dict, writer: asyncio.StreamWriter) -> tuple[Match | None, Peer | None]:
        match = self.matches.get(fields.get("matchId", ""))
        pid = fields.get("pid", "")
        if match is None or pid not in match.pids:
            LOG.warning("join rejected: match=%s pid=%s", fields.get("matchId"), pid)
            command, payload = codec.encode("AC_JoinFail", result=1)
            writer.write(tcp_frame(command, payload))
            return None, None
        slot = match.pids.index(pid)
        session_id = secrets.randbelow(0xFFFF) + 1
        peer = Peer(pid, slot, session_id, writer)
        match.peers[slot] = peer
        self.by_session[session_id] = (match, peer)
        match.send(peer, "AC_JoinOk", slot=slot, result=0, sessionId=session_id,
                   udpPort=self.config.arena_udp_port)
        LOG.info("match %s: %s joined as slot %s", match.match_id, pid, slot)
        if len(match.peers) == 2:
            match.broadcast("AC_InitUDP")
        return match, peer

    def on_packet(self, match: Match, peer: Peer, name: str | None, fields: dict,
                  command: int, payload: bytes) -> None:
        if name == "CA_InitUDP":          # sent over TCP when the client's UDP setup failed
            peer.init_udp = fields
            self.maybe_start_p2p(match)
        elif name == "CA_InitP2P":
            peer.p2p_result = fields
            self.maybe_select_network(match)
        elif name == "CA_UpdateLoadingProgress":
            peer.loading = fields.get("progress", 0)
            if all(p.loading >= 100 for p in match.peers.values()):
                pass  # TODO: AC_StartRound with a shared seed and server timestamps
        elif name == "CCA_Action" and match.network_type != P2P:
            other = match.other(peer)
            if other:
                other.writer.write(tcp_frame(command, payload))  # relay inputs verbatim
        else:
            LOG.info("match %s slot %s: %s %s", match.match_id, peer.slot, name or hex(command), fields)

    def on_leave(self, match: Match, peer: Peer) -> None:
        match.peers.pop(peer.slot, None)
        self.by_session.pop(peer.session_id, None)
        other = match.other(peer)
        if other:
            match.send(other, "AC_OpponentAborted")  # TODO: check required fields
        if not match.peers:
            self.matches.pop(match.match_id, None)

    # --- UDP ---------------------------------------------------------------

    def connection_made(self, transport) -> None:
        self.transport = transport

    def datagram_received(self, data: bytes, addr) -> None:
        try:
            session_id, command, payload = parse_udp(data)
        except Exception:
            return
        entry = self.by_session.get(session_id)
        if entry is None:
            return
        match, peer = entry
        peer.udp_addr = addr
        name, fields = codec.decode(command, payload)
        if name == "CA_InitUDP":
            peer.init_udp = fields
            self.maybe_start_p2p(match)
        # TODO: UDP relay (UDP_RELAY) forwards CCA_Action datagrams here.

    def send_udp(self, peer: Peer, packet: str, **fields) -> None:
        if self.transport and peer.udp_addr:
            command, payload = codec.encode(packet, **fields)
            self.transport.sendto(udp_frame(command, payload, peer.session_id), peer.udp_addr)

    # --- Handshake ---------------------------------------------------------

    def maybe_start_p2p(self, match: Match) -> None:
        peers = list(match.peers.values())
        if len(peers) != 2 or any(p.init_udp is None for p in peers):
            return
        if not all(p.init_udp.get("isSuccess") for p in peers):
            self.select_network(match, TCP_RELAY)
            return
        for me in peers:
            other = match.other(me)
            ip, port = pick_target(me.init_udp, other.init_udp, other.udp_addr)
            match.send(me, "AC_InitP2P", targetIP=ip, targetPort=port,
                       type=NORMAL_HOLE_PUNCHING, role=HOLE_CREATOR if me.slot == 0 else HOLE_FINDER)
            LOG.info("match %s: slot %s punches to %s:%s", match.match_id, me.slot, ip, port)

    def maybe_select_network(self, match: Match) -> None:
        peers = list(match.peers.values())
        if len(peers) != 2 or any(p.p2p_result is None for p in peers):
            return
        ok = all(p.p2p_result.get("isSuccess") for p in peers)
        self.select_network(match, P2P if ok else TCP_RELAY)

    def select_network(self, match: Match, network_type: int) -> None:
        match.network_type = network_type
        LOG.info("match %s: network %s", match.match_id, {0: "TCP_RELAY", 1: "UDP_RELAY", 2: "P2P"}[network_type])
        match.broadcast("AC_NetworkSelection", type=network_type, inputDelay=DEFAULT_INPUT_DELAY)
        match.broadcast("AC_StartLoading")
