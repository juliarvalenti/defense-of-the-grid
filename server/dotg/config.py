"""Server configuration from the command line."""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Config:
    # Address the server listens on. 0.0.0.0 accepts LAN and Tailscale peers.
    bind: str = "0.0.0.0"
    # Address clients are told to use. Must be reachable by every player:
    # a Tailscale IP or MagicDNS name, a LAN IP, or a public hostname.
    public_host: str = "127.0.0.1"
    http_port: int = 25000
    arena_tcp_port: int = 26000
    arena_udp_port: int = 26000
    # STUN server handed to clients for NAT discovery ("host:port", empty = none).
    stun: str = "stun.l.google.com:19302"
    db_path: Path = Path("dotg.sqlite3")
    builds_path: Path = Path("allowed_builds.txt")
    # Accept clients whose build hash is not on the allow list (for development).
    allow_unknown_builds: bool = False
    extra: dict = field(default_factory=dict)

    @property
    def http_base(self) -> str:
        return f"http://{self.public_host}:{self.http_port}"


def parse_args(argv: list[str] | None = None) -> Config:
    p = argparse.ArgumentParser(prog="dotg", description="Defense of the Grid server")
    p.add_argument("--bind", default=Config.bind)
    p.add_argument("--public-host", default=Config.public_host,
                   help="Address players use to reach this server (e.g. your Tailscale IP)")
    p.add_argument("--http-port", type=int, default=Config.http_port)
    p.add_argument("--arena-tcp-port", type=int, default=Config.arena_tcp_port)
    p.add_argument("--arena-udp-port", type=int, default=Config.arena_udp_port)
    p.add_argument("--stun", default=Config.stun)
    p.add_argument("--db", type=Path, default=Config.db_path)
    p.add_argument("--builds", type=Path, default=Config.builds_path)
    p.add_argument("--allow-unknown-builds", action="store_true")
    a = p.parse_args(argv)
    return Config(
        bind=a.bind, public_host=a.public_host, http_port=a.http_port,
        arena_tcp_port=a.arena_tcp_port, arena_udp_port=a.arena_udp_port, stun=a.stun,
        db_path=a.db, builds_path=a.builds, allow_unknown_builds=a.allow_unknown_builds,
    )
