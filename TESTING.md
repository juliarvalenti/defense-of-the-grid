# Test matrix

Everything that has to work before Defense of the Grid is usable. Nothing is checked yet.

**Status:** ⬜ not tested · ✅ works · ❌ broken · ➖ not applicable / dropped

Two parts:

- **[Core functionality](#core-functionality)**: what the game did with nWay's servers and must do with ours.
- **[Our functionality](#our-functionality)**: what Defense of the Grid adds: the patcher, the server picker, hosting, build checks, the capture proxy.

Unless a row says otherwise, test on Windows with the Steam version, the game patched to a local server.

---

## Core functionality

### C1. Boot and account

| ID | Check | Status | Notes |
|---|---|---|---|
| C1.1 | Game fetches the version URL and accepts the settings reply | ⬜ | `/auth/version` |
| C1.2 | Startup data loads: hero levels, leagues, messages | ⬜ | `data/hero_level`, `data/league`, `data/message` |
| C1.3 | Season info loads | ⬜ | `season/info` |
| C1.4 | Maintenance check passes | ⬜ | `status/maintenance` |
| C1.5 | Steam login creates an account on first launch | ⬜ | `auth/get_pid`, `auth/login` |
| C1.6 | Same Steam account gets the same profile on the next launch | ⬜ | |
| C1.7 | nWayPlay login and linking succeed or are skipped cleanly | ⬜ | `nwayplay/*` |
| C1.8 | Game reaches the main menu with no error dialogs | ⬜ | |
| C1.9 | Analytics calls are accepted and ignored | ⬜ | `analytics/add` |

### C2. Profile and progression

| ID | Check | Status | Notes |
|---|---|---|---|
| C2.1 | Profile screen shows name, level, stats | ⬜ | `user/get_user`, `user/profile` |
| C2.2 | Editing the profile saves and survives a restart | ⬜ | `user/edit_profile`, `user/profile/edit` |
| C2.3 | Client data sync saves and survives a server restart | ⬜ | `user/sync_client_data` |
| C2.4 | Hero levels go up after online matches | ⬜ | |
| C2.5 | Unlocks and cosmetics stay unlocked | ⬜ | |
| C2.6 | Owned DLC characters are selectable online | ⬜ | Ownership is probably checked by Steam on the client |
| C2.7 | Crossplay setting saves | ⬜ | `user/set_crossplay` |
| C2.8 | Inspecting another player shows their profile | ⬜ | `user/inspect`, `user/find` |

### C3. Matchmaking

| ID | Check | Status | Notes |
|---|---|---|---|
| C3.1 | Casual queue finds a match between two players | ⬜ | `match/find`, `match/poll` |
| C3.2 | Cancelling the queue works and the player can queue again | ⬜ | `match/cancel` |
| C3.3 | Queue with one player times out cleanly | ⬜ | |
| C3.4 | Ranked queue finds a match | ⬜ | |
| C3.5 | Ranked result changes league and rank | ⬜ | `match/get_match_result` |
| C3.6 | Direct match invite: send, accept, reject | ⬜ | `match/invite`, `match/accept`, `match/reject` |

### C4. Lobbies

| ID | Check | Status | Notes |
|---|---|---|---|
| C4.1 | Create a lobby | ⬜ | `lobby/create` |
| C4.2 | Lobby list and search show it | ⬜ | `lobby/list`, `lobby/search` |
| C4.3 | Join and leave | ⬜ | `lobby/join`, `lobby/leave` |
| C4.4 | Invite a friend: send, accept, reject, cancel | ⬜ | `lobby/invitation/*` |
| C4.5 | Lobby chat sends and receives | ⬜ | `lobby/message`, lobby/message TCP services |
| C4.6 | Change settings, transfer host, kick | ⬜ | `lobby/set/*`, `lobby/kick` |
| C4.7 | Ready up and start a match from the lobby | ⬜ | `lobby/match/*` |
| C4.8 | Spectate a lobby match | ⬜ | `lobby/match/set/spectate`, `spectatorServer` |
| C4.9 | Back to the lobby after a match | ⬜ | `lobby/match/finish` |

### C5. Match: connection

| ID | Check | Status | Notes |
|---|---|---|---|
| C5.1 | Both clients join the arena | ⬜ | `CA_Join` → `AC_JoinOk` |
| C5.2 | UDP setup and STUN discovery complete | ⬜ | `AC_InitUDP` → `CA_InitUDP` |
| C5.3 | P2P connects and the network selection is `P2P` | ⬜ | `AC_InitP2P` → `CA_InitP2P` → `AC_NetworkSelection` |
| C5.4 | When P2P fails, the match falls back to UDP relay | ⬜ | |
| C5.5 | When UDP fails, the match falls back to TCP relay | ⬜ | |
| C5.6 | Both clients load and the first round starts in sync | ⬜ | `CA_UpdateLoadingProgress`, `AC_StartRound` |

### C6. Match: gameplay

| ID | Check | Status | Notes |
|---|---|---|---|
| C6.1 | Team and assist select | ⬜ | `AC_StartSelect`, `AC_Select`, `CA_FinishSelect` |
| C6.2 | Inputs feel responsive; rollback hides normal latency | ⬜ | Compare to local versus |
| C6.3 | A full round plays to KO and to time-out | ⬜ | |
| C6.4 | Best-of sets (2 and 3 round wins) end correctly | ⬜ | `RoundSetFormat` |
| C6.5 | Round results agree on both clients | ⬜ | `CA_RoundEnd` |
| C6.6 | A desync is detected and ends as a draw, not a crash | ⬜ | `DESYNC_DRAW` |
| C6.7 | Post-match screen: rematch | ⬜ | `AC_PostMatch`, `CA_PostMatch`; casual/ranked only. Lobby matches go straight back to the lobby |
| C6.8 | Post-match screen: exit to menu | ⬜ | `AC_FinishPostMatch` |
| C6.9 | Match result is saved | ⬜ | |

### C7. Disconnects and errors

| ID | Check | Status | Notes |
|---|---|---|---|
| C7.1 | Opponent quits mid-match: the other player is told and returns to the menu | ⬜ | `AC_OpponentAborted` |
| C7.2 | Opponent loses network mid-match | ⬜ | |
| C7.3 | Leaving a match yourself | ⬜ | `CA_LeaveMatch` |
| C7.4 | Server restarts while players are in the menu | ⬜ | |
| C7.5 | Server is down at launch: clear error, offline modes still work | ⬜ | |

### C8. Social and leaderboards

| ID | Check | Status | Notes |
|---|---|---|---|
| C8.1 | Friends: list, add, accept, reject, remove | ⬜ | `friend/*` |
| C8.2 | Presence shows online, in menu, in match | ⬜ | `user/presence/edit` |
| C8.3 | Messages and notifications | ⬜ | `message/check`, `message/read`, `notificationServer` |
| C8.4 | Leaderboards show ranked players | ⬜ | `leaderboard/get_leaderboard` |

### C9. Offline modes (must be unaffected)

| ID | Check | Status | Notes |
|---|---|---|---|
| C9.1 | Arcade | ⬜ | |
| C9.2 | Story | ⬜ | |
| C9.3 | Training | ⬜ | |
| C9.4 | Local versus | ⬜ | |
| C9.5 | Offline progress kept after patching | ⬜ | |

### C10. Network setups

Run C5 and C6.2 in each.

| ID | Setup | Status | Notes |
|---|---|---|---|
| C10.1 | Both clients and the server on one machine | ⬜ | Two game instances, if Steam allows |
| C10.2 | Same LAN | ⬜ | |
| C10.3 | Tailscale, players in different places | ⬜ | Expect direct P2P over Tailscale IPs |
| C10.4 | Internet, server on a public host, both players behind ordinary home NAT | ⬜ | |
| C10.5 | Internet, one player behind strict or symmetric NAT (e.g. mobile hotspot) | ⬜ | Expect relay fallback |
| C10.6 | High latency (150 ms+) | ⬜ | |
| C10.7 | Packet loss | ⬜ | The game has a built-in `NetworkConditioner` that might help |

---

## Our functionality

### O1. Patcher (`tools/patch_game.py`)

| ID | Check | Status | Notes |
|---|---|---|---|
| O1.1 | Finds the game in the default Steam library | ⬜ | |
| O1.2 | Finds the game in another Steam library folder | ⬜ | |
| O1.3 | `--game` works for a custom path | ⬜ | |
| O1.4 | `set` backs up the original once and patches | ⬜ | |
| O1.5 | `set` again switches servers without stacking patches | ⬜ | Tested on a copy: works |
| O1.6 | `status` shows the current server | ⬜ | |
| O1.7 | `restore` gives back the byte-identical original | ⬜ | Tested on a copy: works |
| O1.8 | Patched game launches and connects (the literal redirect actually works) | ⬜ | The key unknown |
| O1.9 | IP address, hostname, Tailscale MagicDNS name and custom port all work | ⬜ | |
| O1.10 | Refuses an already-modified file with no backup, with a clear message | ⬜ | |
| O1.11 | Steam "Verify integrity" undoes the patch, and `set` works again after | ⬜ | |
| O1.12 | Works on Steam Deck / Linux (Proton) | ⬜ | |
| O1.13 | Works without a separate Python install (packaged exe) | ⬜ | Not built yet |

### O2. Server picker and player experience

| ID | Check | Status | Notes |
|---|---|---|---|
| O2.1 | Picker lists saved servers | ⬜ | Not built yet |
| O2.2 | Add, edit and remove a server | ⬜ | Not built yet |
| O2.3 | Choosing a server and pressing Play patches and launches the game | ⬜ | Not built yet |
| O2.4 | Picker shows whether each server is reachable before launch | ⬜ | Not built yet |
| O2.5 | Picker shows build mismatch before launch | ⬜ | Not built yet |
| O2.6 | First-time setup: from download to main menu in a few steps | ⬜ | |
| O2.7 | Uninstall: restore the game and remove our files | ⬜ | |
| O2.8 | Windows Firewall prompt appears once and "Allow" is enough | ⬜ | |
| O2.9 | Windows SmartScreen / Defender doesn't block our tools | ⬜ | |

### O3. Build and version checks

| ID | Check | Status | Notes |
|---|---|---|---|
| O3.1 | An allowed build connects | ⬜ | |
| O3.2 | An unknown build is refused with a message the player can read in game | ⬜ | Relies on `servercheckmessage`; unverified |
| O3.3 | An unpatched client hitting our server is refused clearly | ⬜ | |
| O3.4 | A protocol version mismatch is refused clearly | ⬜ | |
| O3.5 | `--allow-unknown-builds` lets everything in | ⬜ | |
| O3.6 | Two players with the same hash never desync from build differences | ⬜ | |

### O4. Server hosting

| ID | Check | Status | Notes |
|---|---|---|---|
| O4.1 | Fresh install and first run from the README | ⬜ | |
| O4.2 | Packet schema generation from a decompiled install | ⬜ | Done once: 42 packets, no warnings |
| O4.3 | `--public-host` with a Tailscale IP | ⬜ | |
| O4.4 | `--public-host` with a public IP or domain | ⬜ | |
| O4.5 | Custom ports | ⬜ | |
| O4.6 | Data survives a restart (accounts, profiles, matches) | ⬜ | |
| O4.7 | Logs show unimplemented endpoints clearly | ⬜ | Smoke-tested |
| O4.8 | Runs on Linux (VPS) | ⬜ | |
| O4.9 | Runs in Docker | ⬜ | Not built yet |
| O4.10 | Several matches at once | ⬜ | |

### O5. Capture proxy (`python -m dotg.capture`, before December 31)

| ID | Check | Status | Notes |
|---|---|---|---|
| O5.1 | Reaches nWay over HTTPS | ✅ | Live server answered |
| O5.2 | Patched game boots to the main menu through the proxy | ⬜ | |
| O5.3 | Every HTTP exchange is recorded | ⬜ | |
| O5.4 | Lobby and messaging TCP are relayed and recorded | ⬜ | |
| O5.5 | Arena TCP relayed, packets decoded | ⬜ | |
| O5.6 | Arena UDP relayed (`AC_JoinOk` rewrite) | ⬜ | |
| O5.7 | A full match plays through the proxy | ⬜ | |
| O5.8 | No secrets or public IPs in the capture files | ⬜ | Unit-tested; check real captures by hand |
| O5.9 | `summarize` groups replies per endpoint | ⬜ | |
| O5.10 | Captured: casual, ranked, private lobby, friends, leaderboard, profile edit | ⬜ | The capture checklist |

### O6. Automated tests

| ID | Check | Status | Notes |
|---|---|---|---|
| O6.1 | `pytest` passes | ✅ | 9 tests |
| O6.2 | CI runs the tests on every push | ⬜ | Not set up |
