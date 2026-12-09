"""Small CLI for migrations, seeding, demo round-trip and running the API."""

from __future__ import annotations

import argparse
import json
import sys

import uvicorn

from . import agents, bus, nightly
from .db import migrate, tx
from .seed import seed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="savesmi")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("migrate")
    sub.add_parser("seed")
    sub.add_parser("nightly")
    demo = sub.add_parser("demo-run")
    demo.add_argument("--sample", type=int, default=0)
    srv = sub.add_parser("serve")
    srv.add_argument("--host", default="0.0.0.0")
    srv.add_argument("--port", type=int, default=8080)

    args = parser.parse_args(argv)
    if args.cmd == "migrate":
        print(json.dumps({"applied": migrate()}))
    elif args.cmd == "seed":
        migrate()
        print(json.dumps(seed()))
    elif args.cmd == "nightly":
        migrate()
        seed()
        agents.register_all()
        print(json.dumps(nightly.run_nightly_pipeline(), default=str))
    elif args.cmd == "demo-run":
        migrate()
        seed()
        agents.register_all()
        with tx() as conn:
            info = agents.run_demo_round_trip(conn, index=args.sample)
        delivered = bus.drain_local()
        print(json.dumps({**info, "messages_delivered": delivered}))
    elif args.cmd == "serve":
        uvicorn.run("savesmi.api:app", host=args.host, port=args.port, reload=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
