# Protocol notes

What the client expects, from reading its code. Facts are marked **verified** only once a real client has done them against this server.

## Boot

1. `LaunchContext.LoadPlayerLaunchContext()` returns the only hardcoded address:
   `{ "VersionUrl": "https://prod.prcon.nwaygames.com:25000/auth/version?market={market}&version={version}" }`.
   `tools/patch_game.py` repoints this literal in `global-metadata.dat`.
2. `AuthManager.FetchSystemSettings` GETs that URL. The reply is
   `{"result": 0, "settings": "<JSON string>"}`. `result` uses `HTTPResultCode` (SUCCESS = 0, FAIL = -1, TIMEOUT = -2, UNKNOWN = -3, EXCEPTION = -4).
3. `settings` is read by `SystemSettings.Deserialize`: `developmentMode`, a `GamePlay` object, and a `Connection` object with
   `frontendServer`, `nwayplayServer`, `notificationServer`, `spectatorServer`.
4. Every later REST call goes to `frontendServer`. nWayPlay account calls go to `nwayplayServer`.

The game runs Unity 2019.4.4, which allows plain `http://`, so no certificates are involved.

## REST endpoints

All 70 paths found in the client are listed in `server/dotg/http_api.py` (`ENDPOINTS`). Unimplemented ones are logged at runtime.

## Matchmaking reply → arena

`OnlineMatchManager.OnHandleMatchMaker` reads, from the `match/find` or `match/poll` reply:

- `match.create_type`, `match.pid_slots`, `match.profiles`
- `match.arena`: arena TCP/UDP host and port (`ArenaServer.CreateServer`; field names TODO)
- `match.stun`: STUN host and port (`Server.CreateServer`); falls back to `stun.prcon.nwaygames.com:3478`
- top-level `rsa_pub` / `rsa_priv`: DTLS key pair for the UDP channel

## Arena framing

- TCP header, 8 bytes: `u16 size, u8 flag1, u8 sequence, u32 command` (size includes the header).
- UDP header, 8 bytes: `u16 size, u16 sessionId, u32 command`.
- Little-endian. Strings are `u16 length` + one byte per char. Enums are `i32`. Lists are a count (usually `u16`) + items.
- Packet layouts are generated from `ArenaProtocol/*.cs` by `tools/gen_protocol.py`.

## Network selection

`ArenaProtocol.NetworkType`: `TCP_RELAY = 0`, `UDP_RELAY = 1`, `P2P = 2`.
`P2PType`: `RELAY_SERVER = 0`, `NORMAL_HOLE_PUNCHING = 1`, `PORT_PREDICTION = 2`, `XBOX_SDA = 3`.

The client allows P2P by default (`Console.limitNetworkType = P2P`). The handshake is in the docstring of `server/dotg/arena.py`.

## Open questions

- Field names in `match.arena` and `match.stun`.
- Whether P2P traffic between clients uses DTLS, and so whether the server must issue `rsa_pub`/`rsa_priv`.
- What the arena still does during a P2P match (round start/end, `AC_Time`, round reports).
- Whether `servercheck`/`servercheckmessage` shows a message to the player.
- The lobby and messaging TCP services and their protocol (`nWayPlayConnector`).
