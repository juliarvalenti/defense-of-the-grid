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

## Observed: nWay's live arena (casual match, 2026-12-05, client 2.9.2.23992)

**Verified** by capture. One casual match, one round (`roundSetFormat` 0), `roundTime` 12000.

nWay's arena did **not** attempt UDP or P2P: no `AC_InitUDP`, no `AC_InitP2P`, zero UDP packets. It chose `TCP_RELAY` with `inputDelay` 4.

| Time | Direction | Packet | Notes |
|---|---|---|---|
| 0.0 s | ⇄ | `CA_Time` / `AC_Time` ×5, ~200 ms apart | Clock sync. Client and server timestamps in µs; `AC_Time` echoes `clientTimestamp` |
| 0.9 s | → | `CA_Join` | `leagueId` 1, `market` 5 (Steam), `platform` 0 |
| 0.9 s | ← | `AC_JoinOk` | `sessionId` small (4), `udpPort` per match (30042) even though UDP went unused |
| +0.8 s | ⇄ | `AC_LatencyCheck` / `CA_LatencyCheck` | Then `CA_Ping` from the client about once a second |
| +0.2 s | ← | `AC_NetworkSelection(TCP_RELAY, 4)` then `AC_StartLoading` | |
| +3.3 s | → | `CA_UpdateLoadingProgress(100)` | Only one progress packet, at 100 |
| +4.5 s | ← | `AC_StartRound` | `randSeed` = Unix seconds; `serverTimestamp` in ms; `roundStartServerTimestamp` = `serverTimestamp` + 2000 |
| round | ← | `AC_Frame` every 200 ms | `serverTimestamp` ms since round start, `serverFrame` ≈ elapsed × 60. First one exactly at round start |
| round | ⇄ | `CCA_Action` | One input per packet; ~20/s sent, relayed to the opponent verbatim. `latestInputsFrame` is the frame number |
| round | → | `CA_Rollback` | `currentFrame`, `rollbackTargetFrame`, `jumpTargetFrame`: telemetry, not answered |
| round | → | `CA_GameStats` | Each side's warriors' health, roughly every 4 s: telemetry, not answered |
| end | → | `CA_RoundEnd` | Per-team health / health max, `KeyValue` stats, `frame` |
| end | ← | `AC_RoundEnd(isFinished, roundResult)` | `roundResult` = winning slot. Arena closes the connection ~1 s later |
| after | HTTP | `match/get_match_result`, `user/sync_client_data` | Results and rewards come over HTTP, not the arena |

## Observed: nWayPlay lobby and messaging TCP

**Verified** by capture. Same 8-byte header as the arena, `command` 0, payload is JSON.
Requests carry `path` and `counter`; replies echo both plus `result`, `error {num, text}` and `maintenance`.
Server pushes use `path: "cmd"` and a `code` (1020 after `/authenticate`).

Seen: `/authenticate`, `/ping`, `/lobby/get/cqchecker`, `/lobby/set/cqstatus` (repeats), `/lobby/invitation/list`,
`/friend/list`, `/friend/get/invite`, `/match`, `/block/list`.

Addresses come from nWayPlay `/login`'s `domainList`: `messageTcp` 8090, `lobbyTcp` 8190 (plus websocket variants the PC client doesn't use).

## Observed: lobby match, best of 3 (2026-12-09)

**Verified** by capture. Two Steam players in a lobby; this client was slot 1 and won 2–0.

Lobby (TCP, JSON):

1. `/lobby/create`, then `/lobby/invitation/invite` per invite → push **3100** (invite sent); **3102** when accepted, then **3000** (player joined).
2. Each player `/lobby/match/join {matchQueueNum, spectateMode}` → push **3050** (queues: `{queueNum: {side: [{pid, ready, spectateMode}]}}`).
3. `/lobby/match/set/ready` → push **3051** `{pid, ready}`. When both are ready → push **3052** `{matchId, matchPidList, matchQueueNum, arenaServerInfo: {}}`.
   `matchId` looks like `BFTG@0:<uuid>`. Players update `/lobby/set/playerdata` (push 3003) around state changes.
4. The client then uses **HTTP** matchmaking: `match/find` with `match_type: "LOBBY"`, `join_code: <matchId>`,
   `match_settings {format: 2, time: 18000}`; `match/poll` returns the arena once both have joined.
5. After the match: `/lobby/match/finish {pidToExclude}` → push **3053** `{matchQueueNum, matchPidList, matchData: null}`, and 3050 with the queues reset.

Arena differences from the casual match:

- `CA_Join`: `roundSetFormat` 2 (`BestOf3`), `roundTime` 18000, `matchType` 0 (`NORMAL`), even though it came from a lobby.
- **The server sent `AC_InitUDP`.** The client ran STUN and answered with `CA_InitUDP` over UDP:
  NAT `mapping` 2 (`ENDPOINT_INDEPENDENT`), `filtering` 4 (`ADDRESS_AND_PORT_DEPENDENT`), `isSuccess` true.
  Ports arrive **negative**: the client casts them to `short`, so read them as `port & 0xFFFF`.
  The server never answered over UDP. About 5 s later it chose `TCP_RELAY`, input delay 4 again.
  (Our proxy relays UDP from its own socket, which may have affected this; unknown.)
- Between rounds: `AC_RoundEnd(isFinished: false, roundResult)` → ~12 s → `CA_UpdateLoadingProgress(100)` → `AC_StartRound(roundId + 1)`.
  The match ended with `AC_RoundEnd(isFinished: true)` after round 1; no `AC_PostMatch` was sent.
- Volume over ~8.5 minutes: 9,111 `CCA_Action`, 2,451 `AC_Frame`, 1,664 `CA_Rollback`, 482 `CA_GameStats`, 518 `CA_Ping`.

## Open questions

- Whether P2P works at all, given production used TCP relay. Test over Tailscale.
- Whether P2P traffic between clients uses DTLS, and so whether the server must issue `rsa_pub`/`rsa_priv`.
- Rematch (`AC_PostMatch`, `match/find` with `rematch: true`): lobbies have none (players go back to the lobby and ready up again), so it is probably casual/ranked only. Not seen yet.
- Why nWay chose TCP relay after a successful `CA_InitUDP`: NAT policy, the opponent, or our UDP relay.
- Whether `servercheck`/`servercheckmessage` shows a message to the player.
