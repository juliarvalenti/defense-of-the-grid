# Defense of the Grid

Online play for **Power Rangers: Battle for the Grid** after nWay shuts down its servers on December 31, 2026.

Two parts:

- **`server/`**: a Python server that does what nWay's servers did: login, profiles, lobbies, matchmaking, and the arena that sets up matches.
- **`tools/patch_game.py`**: points your copy of the game at a server of your choice.

Matches use the game's own rollback netcode, peer to peer. The server only introduces the two players. If they can't reach each other directly, it relays their inputs.

> Status: early. See [TESTING.md](TESTING.md) for everything that still has to be checked.

## How it works

The game has one hardcoded server address, the "version URL". The server's reply to it tells the game where everything else is. The patcher changes that one URL, so:

- no hosts-file edits
- no certificates (the game's Unity version allows plain `http://`)
- one file changed, `global-metadata.dat`, with a backup kept next to it

The patched URL also carries a hash of the game's code. The server refuses builds it doesn't know, because rollback desyncs when two players run different game logic.

Details: [docs/protocol.md](docs/protocol.md).

## Playing

1. Someone runs a server (below). Players reach it over Tailscale, a LAN, or the internet.
2. Point your game at it:

   ```sh
   python tools/patch_game.py set <server address>        # e.g. 100.101.102.103 or host:port
   ```

   It prints your build hash: send it to the server host.
3. Start the game from Steam and play online as usual.

`python tools/patch_game.py status` shows the current server; `restore` undoes the patch. Steam's "Verify integrity of game files" also undoes it.

Windows may ask to allow the game through the firewall the first time a match starts. Allow it.

## Running a server

Requires Python 3.11+.

```sh
cd server
python -m venv .venv
.venv/Scripts/pip install -e .[dev]          # Linux/macOS: .venv/bin/pip
.venv/Scripts/python -m dotg --public-host <address players use, e.g. your Tailscale IP>
```

Ports: HTTP 25000 (TCP), arena 26000 (TCP and UDP). Change them with `--http-port`, `--arena-tcp-port` and `--arena-udp-port`.

Allowed game builds go in `allowed_builds.txt`, one hash per line. `--allow-unknown-builds` skips the check during development.

## Development

### Packet schema

Arena packet layouts are generated from the game's own code, which you decompile from your own install:

1. Decompile `BattleForTheGrid_BackUpThisFolder_ButDontShipItWithYourGame/Managed/Assembly-CSharp.dll` (in the game folder) with [ILSpy](https://github.com/icsharpcode/ILSpy): `ilspycmd -p -o decompiled <that dll>`.
2. `python tools/gen_protocol.py decompiled` writes `server/dotg/protocol/schema.py`.

### Capturing nWay's servers (until December 31)

`python -m dotg.capture` is a proxy between a patched game and nWay's live servers. It records every HTTP exchange and the arena, lobby and messaging traffic, so our server can match what the game expects.

```sh
python tools/patch_game.py set 127.0.0.1
cd server && .venv/Scripts/python -m dotg.capture        # writes captures/<timestamp>/
```

Captures contain your account. Login keys, tokens and public IPs are redacted, but keep capture folders private; they are git-ignored.

### Tests

```sh
cd server && .venv/Scripts/python -m pytest
```

## What is not in this repo

No game files, assets or decompiled code, and nothing generated from them. Players need their own copy of the game.

## Roadmap

1. Capture nWay's servers before they close.
2. Boot to the main menu: `/auth/version`, login, profile and startup data.
3. Matchmaking and an arena match with TCP relay.
4. The P2P handshake, over Tailscale first.
5. Server picker: a small launcher that runs the patcher and starts the game.
6. Saved profiles, ranked, leaderboards.

## Not affiliated

Not affiliated with nWay, Hasbro or Saban. Power Rangers is a trademark of its owners.
