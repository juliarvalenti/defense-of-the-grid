"""Run the server: python -m dotg --public-host <address players use>"""

from __future__ import annotations

import asyncio
import logging

from aiohttp import web

from . import __version__
from .arena import Arena
from .config import parse_args
from .db import Database
from .http_api import Frontend
from .protocol import codec


async def run() -> None:
    config = parse_args()
    if not codec.PACKETS:
        raise SystemExit("No packet schema. Run tools/gen_protocol.py first (see README).")
    db = Database(config.db_path)
    arena = Arena(config)
    frontend = Frontend(config, db)
    frontend.arena = arena

    runner = web.AppRunner(frontend.app())
    await runner.setup()
    await web.TCPSite(runner, config.bind, config.http_port).start()
    logging.info("Defense of the Grid %s: http on %s:%s, clients use %s",
                 __version__, config.bind, config.http_port, config.http_base)
    await arena.serve()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
