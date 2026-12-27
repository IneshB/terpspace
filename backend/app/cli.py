"""Command line entry point: python -m app.cli <command>."""

import argparse
import json
import logging
import sys
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app import closures, presence
from app.config import get_settings
from app.db import get_engine
from app.ingestion.bookings import clear_bookings, import_bookings
from app.ingestion.crosscheck import crosscheck
from app.ingestion.pipeline import last_run, run_ingestion, safe_message
from app.providers.fixture import FixtureProvider
from app.providers.jupiterp import JupiterpClient
from app.providers.live25 import Live25
from app.providers.umdio import UmdioProvider
from app.timeutils import CAMPUS_TZ


def is_recent(term_id: str, hours: int) -> bool:
    with Session(get_engine()) as session:
        run = last_run(session, term_id, is_demo=False)
        return run is not None and datetime.now(UTC) - run.finished_at < timedelta(hours=hours)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="terpspace")
    parser.add_argument("--term", default=get_settings().terpspace_term)
    commands = parser.add_subparsers(dest="command", required=True)
    ingest = commands.add_parser("ingest", help="refresh the schedule from umd.io")
    ingest.add_argument("--allow-shrink", action="store_true")
    ingest.add_argument(
        "--unless-newer-than", type=int, metavar="HOURS", help="do nothing after a recent refresh"
    )
    demo = commands.add_parser("seed-demo", help="load the bundled demo excerpt")
    demo.add_argument("--replace-live", action="store_true")
    commands.add_parser("crosscheck", help="compare stored meetings with Jupiterp")
    booked = commands.add_parser("bookings", help="refresh room bookings from 25Live")
    booked.add_argument("--clear", action="store_true", help="delete them instead")
    closed = commands.add_parser("close-day", help="mark a day as closed, such as a snow day")
    closed.add_argument("day", help="today, tomorrow or YYYY-MM-DD")
    closed.add_argument("--reason", default="", help="shown to visitors")
    opened = commands.add_parser("reopen-day", help="undo close-day")
    opened.add_argument("day", help="today, tomorrow or YYYY-MM-DD")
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
        elif args.command in ("close-day", "reopen-day"):
            day = closures.parse_day(args.day, datetime.now(CAMPUS_TZ).date())
            with Session(get_engine()) as session:
                if args.command == "close-day":
                    closures.close(session, args.term, day, args.reason)
                elif not closures.reopen(session, day):
                    raise closures.ClosureError(f"{day} wasn't marked as closed.")
                report = {"closed_days": closures.listed(session)}
        elif args.unless_newer_than and is_recent(args.term, args.unless_newer_than):
            report = {"skipped": "already refreshed"}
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
