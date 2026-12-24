"""Command line entry point: python -m app.cli <command>."""

import argparse
import json
import logging
import sys
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app import presence
from app.config import get_settings
from app.db import get_engine
from app.ingestion.bookings import clear_bookings, import_bookings
from app.ingestion.crosscheck import crosscheck
from app.ingestion.pipeline import run_ingestion, safe_message
from app.providers.fixture import FixtureProvider
from app.providers.jupiterp import JupiterpClient
from app.providers.live25 import Live25
from app.providers.umdio import UmdioProvider


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="terpspace")
    parser.add_argument("--term", default=get_settings().terpspace_term)
    commands = parser.add_subparsers(dest="command", required=True)
    ingest = commands.add_parser("ingest", help="refresh the schedule from umd.io")
    ingest.add_argument("--allow-shrink", action="store_true")
    demo = commands.add_parser("seed-demo", help="load the bundled demo excerpt")
    demo.add_argument("--replace-live", action="store_true")
    commands.add_parser("crosscheck", help="compare stored meetings with Jupiterp")
    booked = commands.add_parser("bookings", help="refresh room bookings from 25Live")
    booked.add_argument("--clear", action="store_true", help="delete them instead")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    try:
        if args.command == "crosscheck":
            with Session(get_engine()) as session:
                report = crosscheck(session, args.term, JupiterpClient().fetch_room_meetings())
        elif args.command == "bookings" and args.clear:
            clear_bookings(get_engine())
            report = {"cleared": True}
        elif args.command == "bookings":
            report = import_bookings(get_engine(), Live25(), args.term, datetime.now(UTC))
        elif args.command == "seed-demo":
            report = run_ingestion(
                get_engine(), FixtureProvider(), args.term, replace_live=args.replace_live
            ).stats
        else:
            report = run_ingestion(
                get_engine(), UmdioProvider(), args.term, allow_shrink=args.allow_shrink
            ).stats
            # Check-ins clean up after themselves. This covers days when nobody checks in.
            with Session(get_engine()) as session:
                presence.delete_expired(session, datetime.now(UTC))
    except Exception as exc:
        logging.getLogger("terpspace").error("%s failed: %s", args.command, safe_message(exc))
        return 1
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
