"""HTTP frontend: the version bootstrap and the game's REST endpoints.

Boot flow (client side, from AuthManager.FetchSystemSettings):
1. GET <VersionUrl>  ->  {"result": 0, "settings": "<JSON string>"}
2. settings.Connection.frontendServer becomes the base URL for every other call.
3. settings.Connection.nwayplayServer is used for nWayPlay account login.

Every other endpoint the client knows about is listed in ENDPOINTS. Unimplemented
ones answer {"result": 0} and are logged, so the log shows what to build next.
"""

from __future__ import annotations

import json
import logging

from aiohttp import web

from . import builds
from .config import Config
from .db import Database

LOG = logging.getLogger("dotg.http")

# Every endpoint path found in the client. Grouped for the roadmap; keep in sync with docs/protocol.md.
ENDPOINTS = {
    "auth": ["auth/get_pid", "auth/login", "auth/link_channel", "auth/transfer_channel_link"],
    "boot": ["status/maintenance", "data/hero_level", "data/league", "data/message",
             "season/info", "season/start", "season/end", "analytics/add"],
    "user": ["user/get_user", "user/sync_client_data", "user/edit_profile", "user/inspect",
             "user/set_crossplay", "user/find", "user/presence/edit", "user/profile", "user/profile/edit"],
    "match": ["match/find", "match/poll", "match/cancel", "match/get_match_result",
              "match/finish_selection_match", "match/update_premade_match",
              "match/accept", "match/invite", "match/reject"],
    "lobby": ["lobby/create", "lobby/join", "lobby/leave", "lobby/list", "lobby/search", "lobby/kick",
              "lobby/message", "lobby/message/read", "lobby/set/host", "lobby/set/playerdata",
              "lobby/set/settings", "lobby/set/cqstatus", "lobby/get/cqchecker",
              "lobby/invitation/accept", "lobby/invitation/cancel", "lobby/invitation/invite",
              "lobby/invitation/list", "lobby/invitation/reject",
              "lobby/match/join", "lobby/match/leave", "lobby/match/finish",
              "lobby/match/set/ready", "lobby/match/cancel/ready", "lobby/match/set/spectate"],
    "social": ["friend/list", "friend/add", "friend/accept", "friend/reject", "friend/remove",
               "friend/get/invite", "message/check", "message/read"],
    "leaderboard": ["leaderboard/get_leaderboard"],
    "nwayplay": ["nwayplay/login_key", "nwayplay/linked", "nwayplay/link_channel",
                 "nwayplay/unlink_channel", "nwayplay/amount/text"],
}

SUCCESS = 0  # nway.network.HTTPResultCode.SUCCESS
FAIL = -1


def system_settings(config: Config, rejection: str = "") -> dict:
    """The settings document the client parses in SystemSettings.Deserialize."""
    return {
        "developmentMode": "False",
        # servercheck/servercheckmessage look like the client's maintenance notice;
        # used here to show build-mismatch errors. Untested.
        "servercheck": "True" if rejection else "False",
        "servercheckmessage": rejection,
        "GamePlay": {},
        "Connection": {
            "frontendServer": config.http_base,
            "nwayplayServer": config.http_base,  # nWayPlay login is served by the same app
            "notificationServer": "",
            "spectatorServer": "",
        },
    }


class Frontend:
    def __init__(self, config: Config, db: Database) -> None:
        self.config = config
        self.db = db
        self.allowed_builds = builds.load_allowed(config.builds_path)

    def app(self) -> web.Application:
        app = web.Application()
        app.router.add_get("/auth/version", self.version)
        app.router.add_route("*", "/{path:.*}", self.fallback)
        return app

    async def version(self, request: web.Request) -> web.Response:
        q = dict(request.query)
        result = builds.check(q, self.allowed_builds, self.config.allow_unknown_builds)
        LOG.info("version check from %s market=%s version=%s build=%s proto=%s -> %s",
                 request.remote, q.get("market"), q.get("version"),
                 q.get("dotg_build", "")[:12], q.get("dotg_proto"), "ok" if result.ok else result.reason)
        settings = system_settings(self.config, "" if result.ok else result.reason)
        return web.json_response({"result": SUCCESS, "settings": json.dumps(settings)})

    async def fallback(self, request: web.Request) -> web.Response:
        path = request.match_info["path"].strip("/")
        body = await request.text()
        known = any(path in group for group in ENDPOINTS.values())
        LOG.warning("%s endpoint %s %s body=%s", "unimplemented" if known else "UNKNOWN",
                    request.method, path, body[:300])
        return web.json_response({"result": SUCCESS if known else FAIL})
