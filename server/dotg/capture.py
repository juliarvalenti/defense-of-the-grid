"""Capture proxy: sits between a patched client and nWay's live servers and records everything.

    python -m dotg.capture                      # proxy on 127.0.0.1:25000, writes captures/<timestamp>/
    python -m dotg.capture summarize <dir>      # group bodies by endpoint, for model generation
    python -m dotg.capture redact <dir>         # re-apply redaction to an existing capture

Patch the game to 127.0.0.1 (tools/patch_game.py set 127.0.0.1) and play. The proxy:
- forwards HTTP to nWay over HTTPS (the client speaks plain HTTP to us, so no certificates);
- rewrites every server address in replies to a local relay, so later traffic comes through too:
  Connection URLs in the version reply, `arena` objects (tcp/udp host+port), and `domainList`
  entries (lobby/message TCP services);
- relays arena TCP and UDP, decoding packets with the generated schema, and rewrites
  AC_JoinOk.udpPort so the client's UDP also goes through the relay;
- relays lobby/message TCP, logging raw frames (their packets are not in the schema yet).

STUN and direct P2P traffic between players are not proxied.

Captures hold your account: login keys, tokens and Steam tickets are replaced with
"<redacted>" and public IP addresses with "x.x.x.x" before anything is written, but
treat capture folders as private anyway. They are git-ignored.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import ipaddress
import itertools
import json
import logging
import re
import sys
import time
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import aiohttp
from aiohttp import web

from .protocol import codec
from .protocol.framing import HEADER_SIZE, TCP_HEADER, UDP_HEADER

LOG = logging.getLogger("dotg.capture")

DEFAULT_UPSTREAM = "https://prod.prcon.nwaygames.com:25000"
SECRET_KEY = re.compile(r"key|token|ticket|secret|passw|auth|session|cookie|sig|rsa_priv|email|credential", re.I)
IPV4 = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
HOP_HEADERS = {"host", "content-length", "content-encoding", "transfer-encoding", "connection"}


# --- Redaction ----------------------------------------------------------------

# Addresses that identify nobody: loopback, LAN and Tailscale. Everything else is redacted.
KEEP_NETWORKS = [ipaddress.ip_network(n) for n in
                 ("127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "0.0.0.0/32")]


def _redact_ip(match: re.Match) -> str:
    try:
        addr = ipaddress.ip_address(match.group(0))
    except ValueError:
        return match.group(0)
    return match.group(0) if any(addr in n for n in KEEP_NETWORKS) else "x.x.x.x"


# Fields that identify the player or their machine (names of ranks etc. are kept).
PERSONAL_KEY = re.compile(r"(device_?id|device_?model|platform_?tag|channel_?id|nick_?name|user_?name|"
                          r"display_?name|sender_?name|player_?name|steam_?id|platform_?id|persona(_?name)?)$", re.I)  # suffix: hostDisplayName too
STEAM_ID = re.compile(r"\b7656119\d{10}\b")


# .NET BinaryFormatter blobs, base64-encoded (e.g. lobby playerData). They hold display names and
# Steam IDs where no other rule can see them, so keep only the field names.
BINARY_FORMATTER_B64 = "AAEAAAD/////"


def _summarize_blob(value: str) -> dict:
    try:
        raw = base64.b64decode(value)
    except ValueError:
        return {"_redacted_blob": len(value)}
    fields = sorted({m.decode() for m in re.findall(rb"<(\w+)>k__BackingField", raw)})
    return {"_redacted_binaryformatter_bytes": len(raw), "fields": fields}


def redact(value, key: str = ""):
    """Copy of a JSON-like value with secrets, personal fields, Steam IDs and public IPs removed."""
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if PERSONAL_KEY.search(k) and isinstance(v, dict):
                # e.g. senderName: {"steam": ..., "ps4": ..., "crossplay": ...}: every string is a name
                v = {kk: f"<redacted:{len(vv)}>" if isinstance(vv, str) and vv else vv for kk, vv in v.items()}
                out[STEAM_ID.sub("<steamid>", k)] = v
            else:
                out[STEAM_ID.sub("<steamid>", k)] = redact(v, k)
        return out
    if isinstance(value, list):
        return [redact(v, key) for v in value]
    if isinstance(value, str):
        if value.startswith(BINARY_FORMATTER_B64):
            return _summarize_blob(value)
        if key and value and key.lower() != "key" and (SECRET_KEY.search(key) or PERSONAL_KEY.search(key)):
            return f"<redacted:{len(value)}>"
        return STEAM_ID.sub("<steamid>", IPV4.sub(_redact_ip, value))
    if isinstance(value, int) and not isinstance(value, bool) and STEAM_ID.fullmatch(str(value)):
        return "<steamid>"
    return value


def payload_entry(payload: bytes) -> dict:
    """lobby/message TCP payloads are JSON; keep them readable (and redactable) instead of hex."""
    try:
        return {"json": _expand(json.loads(payload.decode("utf-8")))}
    except (UnicodeDecodeError, ValueError):
        return {"hex": payload.hex()}


def parse_body(text: str):
    """Bodies are JSON or form-encoded; JSON strings nested inside are expanded too."""
    if not text:
        return None
    try:
        return _expand(json.loads(text))
    except ValueError:
        pass
    pairs = parse_qsl(text, keep_blank_values=True)
    if pairs:
        return {k: _expand_str(v) for k, v in pairs}
    return text


def _expand_str(value: str):
    if value[:1] in "{[":
        try:
            return _expand(json.loads(value))
        except ValueError:
            pass
    return value


def _expand(value):
    if isinstance(value, dict):
        return {k: _expand(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_expand(v) for v in value]
    if isinstance(value, str):
        return _expand_str(value)
    return value


# --- Recording ----------------------------------------------------------------

class Recorder:
    def __init__(self, root: Path) -> None:
        self.dir = root / time.strftime("%Y%m%d-%H%M%S")
        (self.dir / "http").mkdir(parents=True, exist_ok=True)
        (self.dir / "tcp").mkdir(exist_ok=True)
        self.counter = itertools.count(1)

    def http(self, method: str, path: str, record: dict) -> None:
        n = next(self.counter)
        name = re.sub(r"[^A-Za-z0-9]+", "_", path).strip("_") or "root"
        out = self.dir / "http" / f"{n:04d}_{method}_{name}.json"
        out.write_text(json.dumps(redact(record), indent=2, ensure_ascii=False), encoding="utf-8")

    def stream(self, name: str):
        return (self.dir / "tcp" / f"{name}.jsonl").open("a", encoding="utf-8")


# --- Relays -------------------------------------------------------------------

class Relays:
    """Allocates local ports that forward to upstream TCP/UDP endpoints."""

    def __init__(self, bind: str, public_host: str, first_port: int, recorder: Recorder) -> None:
        self.bind, self.public_host, self.recorder = bind, public_host, recorder
        self.next_port = first_port
        self.tcp: dict[tuple[str, int], int] = {}
        self.udp: dict[tuple[str, int], int] = {}
        self.conn_ids = itertools.count(1)
        self.arena_udp_for: dict[tuple[str, int], tuple[str, int]] = {}  # arena tcp upstream -> udp upstream

    def _port(self) -> int:
        port = self.next_port
        self.next_port += 1
        return port

    async def tcp_relay(self, host: str, port: int, kind: str) -> int:
        key = (host, port)
        if key not in self.tcp:
            local = self._port()
            handler = lambda r, w: self._tcp_session(r, w, host, port, kind)  # noqa: E731
            await asyncio.start_server(handler, self.bind, local)
            self.tcp[key] = local
            LOG.info("%s relay :%s -> %s:%s", kind, local, host, port)
        return self.tcp[key]

    async def udp_relay(self, host: str, port: int) -> int:
        key = (host, port)
        if key not in self.udp:
            local = self._port()
            loop = asyncio.get_running_loop()
            await loop.create_datagram_endpoint(lambda: UdpRelay(self, host, port),
                                                local_addr=(self.bind, local))
            self.udp[key] = local
            LOG.info("arena-udp relay :%s -> %s:%s", local, host, port)
        return self.udp[key]

    async def _tcp_session(self, c_reader, c_writer, host, port, kind) -> None:
        conn = f"{kind}-{next(self.conn_ids):03d}"
        try:
            u_reader, u_writer = await asyncio.open_connection(host, port)
        except OSError as e:
            LOG.warning("%s: upstream %s:%s unreachable: %s", conn, host, port, e)
            c_writer.close()
            return
        LOG.info("%s: connected to %s:%s", conn, host, port)
        with self.recorder.stream(conn) as log:
            await asyncio.gather(
                self._pump(c_reader, u_writer, log, "c2s", kind, host, port),
                self._pump(u_reader, c_writer, log, "s2c", kind, host, port),
                return_exceptions=True,
            )
        LOG.info("%s: closed", conn)

    async def _pump(self, reader, writer, log, direction, kind, host, port) -> None:
        try:
            while True:
                header = await reader.readexactly(HEADER_SIZE)
                size, flag, seq, command = TCP_HEADER.unpack(header)
                payload = await reader.readexactly(max(0, size - HEADER_SIZE))
                entry = {"t": round(time.time(), 3), "dir": direction, "command": command,
                         "flag": flag, "seq": seq, "size": size}
                name, fields = codec.decode(command, payload) if kind == "arena" else (None, {})
                if name:
                    entry.update(name=name, fields=fields)
                    if name == "AC_JoinOk" and direction == "s2c":
                        # The client switches its UDP to this port; send it through our relay.
                        upstream_udp = self.arena_udp_for.get((host, port), (host, fields["udpPort"]))
                        local = await self.udp_relay(upstream_udp[0], fields["udpPort"])
                        entry["rewritten_udpPort"] = local
                        command, payload = codec.encode("AC_JoinOk", **{**fields, "udpPort": local})
                        header = TCP_HEADER.pack(HEADER_SIZE + len(payload), flag, seq, command)
                else:
                    entry.update(payload_entry(payload))
                log.write(json.dumps(redact(entry)) + "\n")
                log.flush()
                writer.write(header + payload)
                await writer.drain()
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            writer.close()


class UdpRelay(asyncio.DatagramProtocol):
    """One local UDP port; one upstream socket per client address."""

    def __init__(self, relays: Relays, host: str, port: int) -> None:
        self.relays, self.upstream = relays, (host, port)
        self.transport = None
        self.clients: dict[tuple, asyncio.DatagramTransport] = {}
        self.log = relays.recorder.stream(f"arena-udp-{port}")

    def connection_made(self, transport) -> None:
        self.transport = transport

    def datagram_received(self, data: bytes, addr) -> None:
        self._record("c2s", data)
        if addr in self.clients:
            self.clients[addr].sendto(data)
            return
        asyncio.ensure_future(self._open(addr, data))

    async def _open(self, addr, first: bytes) -> None:
        loop = asyncio.get_running_loop()
        relay = self

        class Back(asyncio.DatagramProtocol):
            def datagram_received(self, data, _):
                relay._record("s2c", data)
                relay.transport.sendto(data, addr)

        transport, _ = await loop.create_datagram_endpoint(Back, remote_addr=self.upstream)
        self.clients[addr] = transport
        transport.sendto(first)

    def _record(self, direction: str, data: bytes) -> None:
        entry = {"t": round(time.time(), 3), "dir": direction, "size": len(data)}
        try:
            size, session, command = UDP_HEADER.unpack_from(data)
            name, fields = codec.decode(command, data[HEADER_SIZE:size])
            entry.update(command=command, session=session)
            entry.update({"name": name, "fields": fields} if name else {"hex": data.hex()})
        except Exception:
            entry["hex"] = data.hex()  # likely DTLS
        self.log.write(json.dumps(redact(entry)) + "\n")
        self.log.flush()


# --- HTTP ---------------------------------------------------------------------

class HttpProxy:
    """Forwards one local HTTP port to one upstream origin."""

    def __init__(self, capture: "Capture", upstream: str) -> None:
        self.capture, self.upstream = capture, upstream.rstrip("/")

    def app(self) -> web.Application:
        app = web.Application(client_max_size=64 * 1024 * 1024)
        app.router.add_route("*", "/{path:.*}", self.forward)
        return app

    async def forward(self, request: web.Request) -> web.Response:
        query = [(k, v) for k, v in request.query.items() if not k.startswith("dotg_")]
        body = await request.read()
        headers = {k: v for k, v in request.headers.items() if k.lower() not in HOP_HEADERS}
        url = self.upstream + request.path
        async with self.capture.session.request(request.method, url, params=query, data=body or None,
                                                headers=headers, allow_redirects=False) as resp:
            raw = await resp.read()
            status = resp.status
            resp_headers = {k: v for k, v in resp.headers.items() if k.lower() not in HOP_HEADERS}
        text = raw.decode("utf-8", errors="replace")
        out_text = await self.capture.rewrite_reply(request.path, text)
        self.capture.recorder.http(request.method, request.path, {
            "upstream": self.upstream,
            "request": {"method": request.method, "path": request.path, "query": dict(query),
                        "headers": headers, "body": parse_body(body.decode("utf-8", errors="replace"))},
            "response": {"status": status, "headers": resp_headers, "body": parse_body(text),
                         "rewritten": out_text != text},
        })
        LOG.info("%s %s -> %s (%d bytes)", request.method, request.path, status, len(raw))
        return web.Response(status=status, body=out_text.encode("utf-8"), headers=resp_headers)


class Capture:
    def __init__(self, args) -> None:
        self.args = args
        self.recorder = Recorder(args.out)
        self.relays = Relays(args.bind, args.public_host, args.relay_port, self.recorder)
        self.http_ports: dict[str, int] = {}
        self.next_http_port = args.http_port + 1
        self.session: aiohttp.ClientSession | None = None

    async def http_proxy_for(self, url: str) -> str:
        """Local URL that proxies to `url`'s origin (keeps any path)."""
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        if origin not in self.http_ports:
            port = self.next_http_port
            self.next_http_port += 1
            await self._serve(origin, port)
        local = f"http://{self.args.public_host}:{self.http_ports[origin]}"
        return local + parts.path.rstrip("/") if parts.path not in ("", "/") else local

    async def _serve(self, origin: str, port: int) -> None:
        runner = web.AppRunner(HttpProxy(self, origin).app())
        await runner.setup()
        await web.TCPSite(runner, self.args.bind, port).start()
        self.http_ports[origin] = port
        LOG.info("http relay :%s -> %s", port, origin)

    async def rewrite_reply(self, path: str, text: str) -> str:
        try:
            body = json.loads(text)
        except ValueError:
            return text
        changed = False
        if path.rstrip("/").endswith("auth/version") and isinstance(body.get("settings"), str):
            settings = json.loads(body["settings"])
            conn = settings.get("Connection", {})
            for key in ("frontendServer", "nwayplayServer", "notificationServer", "spectatorServer"):
                if conn.get(key):
                    conn[key] = await self.http_proxy_for(conn[key])
                    changed = True
            body["settings"] = json.dumps(settings)
        changed |= await self._rewrite_addresses(body)
        return json.dumps(body) if changed else text

    async def _rewrite_addresses(self, value) -> bool:
        changed = False
        if isinstance(value, dict):
            if "tcp_host" in value and value.get("tcp_port"):
                tcp = (value["tcp_host"], int(value["tcp_port"]))
                udp = (value.get("udp_host") or tcp[0], int(value.get("udp_port") or 0))
                self.relays.arena_udp_for[tcp] = udp
                value["tcp_host"] = self.args.public_host
                value["tcp_port"] = await self.relays.tcp_relay(*tcp, kind="arena")
                if udp[1]:
                    value["udp_host"] = self.args.public_host
                    value["udp_port"] = await self.relays.udp_relay(*udp)
                if value.get("ws_host"):
                    LOG.warning("arena websocket endpoint not proxied: %s:%s", value["ws_host"], value.get("ws_port"))
                changed = True
            elif {"name", "host", "port"} <= value.keys() and "tcp" in str(value["name"]).lower():
                kind = re.sub(r"[^a-z]+", "-", str(value["name"]).lower()).strip("-")
                value["port"] = await self.relays.tcp_relay(value["host"], int(value["port"]), kind=kind)
                value["host"] = self.args.public_host
                changed = True
            for v in value.values():
                changed |= await self._rewrite_addresses(v)
        elif isinstance(value, list):
            for v in value:
                changed |= await self._rewrite_addresses(v)
        return changed

    async def run(self) -> None:
        await self.start()
        LOG.info("capturing to %s; patch the game to %s:%s", self.recorder.dir, self.args.public_host, self.args.http_port)
        await asyncio.Event().wait()

    async def start(self) -> None:
        self.session = aiohttp.ClientSession(auto_decompress=True)
        parts = urlsplit(self.args.upstream)
        await self._serve(f"{parts.scheme}://{parts.netloc}", self.args.http_port)


# --- Summaries ----------------------------------------------------------------

def redact_folder(folder: Path) -> None:
    """Re-apply redaction to an existing capture folder, in place (for captures made before a rule existed)."""
    count = 0
    for f in folder.rglob("http/*.json"):
        f.write_text(json.dumps(redact(json.loads(f.read_text(encoding="utf-8"))), indent=2, ensure_ascii=False),
                     encoding="utf-8")
        count += 1
    for f in folder.rglob("tcp/*.jsonl"):
        lines = []
        for line in f.read_text(encoding="utf-8").splitlines():
            entry = json.loads(line)
            if "hex" in entry and "name" not in entry:
                entry.update(payload_entry(bytes.fromhex(entry.pop("hex"))))
            lines.append(json.dumps(redact(entry)))
        f.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
        count += 1
    print(f"Redacted {count} files in {folder}")


def summarize(folder: Path) -> None:
    """Writes samples/<endpoint>.json: every response body seen for each endpoint."""
    files = sorted(folder.rglob("http/*.json"))
    groups: dict[str, list] = {}
    for f in files:
        rec = json.loads(f.read_text(encoding="utf-8"))
        path = rec["request"]["path"].strip("/") or "root"
        groups.setdefault(path, []).append(rec["response"]["body"])
    out = folder / "samples"
    out.mkdir(exist_ok=True)
    for path, bodies in sorted(groups.items()):
        (out / (path.replace("/", "__") + ".json")).write_text(json.dumps(bodies, indent=2), encoding="utf-8")
        print(f"{len(bodies):4d}  {path}")
    print(f"Wrote {len(groups)} endpoints to {out}")


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["summarize"]:
        summarize(Path(argv[1]))
        return
    if argv[:1] == ["redact"]:
        redact_folder(Path(argv[1]))
        return
    p = argparse.ArgumentParser(prog="python -m dotg.capture", description="Capture proxy for nWay's servers")
    p.add_argument("--upstream", default=DEFAULT_UPSTREAM)
    p.add_argument("--bind", default="127.0.0.1")
    p.add_argument("--public-host", default="127.0.0.1", help="Address the client uses to reach this proxy")
    p.add_argument("--http-port", type=int, default=25000)
    p.add_argument("--relay-port", type=int, default=27000, help="First port for TCP/UDP relays")
    p.add_argument("--out", type=Path, default=Path("captures"))
    args = p.parse_args(argv)
    if not codec.PACKETS:
        LOG.warning("No packet schema; arena packets will be logged as hex. Run tools/gen_protocol.py.")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    try:
        asyncio.run(Capture(args).run())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
