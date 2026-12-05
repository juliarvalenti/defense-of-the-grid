# Defense of the Grid

Online play for **Power Rangers: Battle for the Grid** after nWay shuts down its servers on December 31, 2026.

Two parts:

- **`server/`**: a Python server that does what nWay's servers did: login, profiles, lobbies, matchmaking, and the arena that sets up matches.
- **`mod/`**: a MelonLoader mod that points the game at a server of your choice.

Matches use the game's own rollback netcode, peer to peer. The server only introduces the two players. If they can't reach each other directly, it relays their inputs.

> Status: early scaffold. Nothing here has run against the game yet.

## How it works

The game has one hardcoded server address, the "version URL". The server's reply to it tells the game where everything else is. The mod changes that one URL, so:

- no hosts-file edits
- no certificates (the game's Unity version allows plain `http://`)
- no changes to game files: MelonLoader patches the game in memory

The mod also sends a hash of the game's code. The server refuses builds it doesn't know, because rollback desyncs when two players run different game logic.

Details: [docs/protocol.md](docs/protocol.md).

## Playing

1. Someone runs the server (below). Players reach it over Tailscale, a LAN, or the internet.
2. Install [MelonLoader](https://melonloader.co) 0.6.x into the game folder, and put `DefenseOfTheGrid.dll` in `Mods/`.
3. Start the game once. Edit `UserData/DefenseOfTheGrid/servers.json` to add the server's address and select it.
4. Play online as usual.

Windows may ask to allow the game through the firewall the first time a match starts. Allow it.

## Running a server

Requires Python 3.11+.

```sh
cd server
pip install -e .[dev]
python -m dotg --public-host <address players use, e.g. your Tailscale IP>
```

Ports: HTTP 25000 (TCP), arena 26000 (TCP and UDP). Change them with `--http-port`, `--arena-tcp-port` and `--arena-udp-port`.

Allowed game builds go in `allowed_builds.txt`, one hash per line. The mod logs the hash at startup. `--allow-unknown-builds` skips the check during development.

## Development

### Packet schema

Arena packet layouts are generated from the game's own code, which you decompile from your own install:

1. Decompile `BattleForTheGrid_BackUpThisFolder_ButDontShipItWithYourGame/Managed/Assembly-CSharp.dll` (in the game folder) with [ILSpy](https://github.com/icsharpcode/ILSpy): `ilspycmd -p -o decompiled <that dll>`.
2. `python tools/gen_protocol.py decompiled` writes `server/dotg/protocol/schema.py`.

### Tests

```sh
cd server && pytest
```

### Building the mod

See the comment at the top of `mod/DefenseOfTheGrid/DefenseOfTheGrid.csproj`.

## What is not in this repo

No game files, assets or decompiled code, and nothing generated from them. Players need their own copy of the game.

## Roadmap

1. Boot to the main menu: `/auth/version`, login, profile and startup data.
2. Matchmaking and an arena match with TCP relay.
3. The P2P handshake, over Tailscale first.
4. Server picker screen (launcher first, in-game later).
5. Saved profiles, ranked, leaderboards.

## Not affiliated

Not affiliated with nWay, Hasbro or Saban. Power Rangers is a trademark of its owners.
