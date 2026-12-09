"""Local operator tools for dated segment reports and the acceptance demo."""

import argparse
import json
from pathlib import Path
from datetime import date, datetime, timedelta

from .bus_timetable import add_trip, timetable
from .bus_planner import IST


def demo(db, connection):
    # Only these reserved demo keys are updated on repeat runs.
    for key, bus, visits in [
        ("demo-direct", "Demo Direct", [("A", 550, 550, 0), ("D", 600, 600, 30)]),
        ("demo-feeder", "Demo Feeder", [("A", 545, 545, 0), ("B", 560, 560, 10)]),
        (
            "demo-link",
            "Demo Connector",
            [("B", connection, connection, 0), ("D", 590, 590, 12)],
        ),
    ]:
        if not db.execute("SELECT 1 FROM bus_trips WHERE id=?", (key,)).fetchone():
            add_trip(db, key, bus, visits, "Acceptance demo · daily")
        db.execute(
            "INSERT OR IGNORE INTO bus_fuel VALUES(?,4,2.68,20,'Demo assumptions: diesel, 20 passengers')",
            (key,),
        )
    db.execute(
        "UPDATE bus_stop_times SET arrival=?, departure=? WHERE trip='demo-link' AND seq=1",
        (connection, connection),
    )


def import_run(db, data):
    """An explicit run is the unit of import. Labels identify physical boarding places."""
    profile = data.get("fuel")
    visits = [
        (v["stop"], v["arrival"], v["departure"], v.get("km")) for v in data["visits"]
    ]
    add_trip(db, data["id"], data["bus"], visits, data["source"], data["weekdays"])
    if profile:
        db.execute(
            "INSERT INTO bus_fuel VALUES(?,?,?,?,?)",
            (
                data["id"],
                profile["km_per_l"],
                profile["kg_per_l"],
                profile["passengers"],
                profile["source"],
            ),
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    ingest = sub.add_parser(
        "import-run", help="Import a verified directed run and optional fuel profile"
    )
    ingest.add_argument("file", type=Path)
    example = sub.add_parser("demo")
    example.add_argument("--connection", choices=["09:30", "09:22"], default="09:30")
    report = sub.add_parser(
        "report", help="Replace the current assessment for one outgoing segment"
    )
    report.add_argument("trip")
    report.add_argument("service_date", type=date.fromisoformat)
    report.add_argument("sequence", type=int)
    report.add_argument("kind", choices=["driver", "road", "accident", "weather"])
    report.add_argument(
        "--delay", type=int, default=0, help="Additional minutes on this segment"
    )
    report.add_argument("--closed", action="store_true")
    report.add_argument("--valid-minutes", type=int, default=60)
    report.add_argument("--source", required=True)
    weather = sub.add_parser(
        "forecast", help="Use forecast rain at verified segment coordinates"
    )
    weather.add_argument("trip")
    weather.add_argument("service_date", type=date.fromisoformat)
    weather.add_argument("sequence", type=int)
    weather.add_argument("--lat", required=True, type=float)
    weather.add_argument("--lon", required=True, type=float)
    weather.add_argument("--threshold-mm", required=True, type=float)
    weather.add_argument("--rain-delay", required=True, type=int)
    weather.add_argument("--rule-source", required=True)
    args = parser.parse_args()
    with timetable() as db:
        if args.action == "forecast":
            from .bus_weather import refresh_forecast

            print(
                refresh_forecast(
                    db,
                    args.trip,
                    args.service_date,
                    args.sequence,
                    args.lat,
                    args.lon,
                    args.threshold_mm,
                    args.rain_delay,
                    args.rule_source,
                )
            )
            return
        if args.action == "import-run":
            import_run(db, json.loads(args.file.read_text(encoding="utf-8")))
            return
        if args.action == "demo":
            demo(db, 570 if args.connection == "09:30" else 562)
            return
        if not (
            0 <= args.delay <= 1440 and args.valid_minutes > 0 and args.source.strip()
        ):
            parser.error(
                "Supply a source, a positive validity period and delay between 0 and 1440"
            )
        if not db.execute(
            "SELECT 1 FROM bus_stop_times WHERE trip=? AND seq=?",
            (args.trip, args.sequence + 1),
        ).fetchone():
            parser.error("Select an outgoing visit on an existing trip")
        now = datetime.now(IST)
        db.execute(
            "INSERT OR REPLACE INTO bus_reports VALUES(?,?,?,?,?,?,?,?,?)",
            (
                args.trip,
                args.service_date.isoformat(),
                args.sequence,
                args.kind,
                args.delay,
                int(args.closed),
                int(now.timestamp()),
                int((now + timedelta(minutes=args.valid_minutes)).timestamp()),
                args.source,
            ),
        )


if __name__ == "__main__":
    main()
