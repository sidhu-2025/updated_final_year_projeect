"""Versioned bus runs for the passenger planner. Times are service-day minutes."""

import csv
import os
import sqlite3
from collections import defaultdict
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "Kannur_Iritty_Stop_By_Stop_Times.csv"
SCHEMA = """
CREATE TABLE IF NOT EXISTS bus_stops(
    id INTEGER PRIMARY KEY, label TEXT UNIQUE NOT NULL);
CREATE TABLE IF NOT EXISTS bus_trips(
    id TEXT PRIMARY KEY, bus TEXT NOT NULL, direction TEXT NOT NULL,
    weekdays TEXT NOT NULL, source TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS bus_stop_times(
    trip TEXT REFERENCES bus_trips, seq INTEGER NOT NULL,
    stop INTEGER NOT NULL REFERENCES bus_stops, arrival INTEGER NOT NULL,
    departure INTEGER NOT NULL, km REAL, PRIMARY KEY(trip,seq),
    CHECK(arrival >= 0 AND departure >= arrival AND departure < 2880));
CREATE TABLE IF NOT EXISTS bus_reports(
    trip TEXT NOT NULL, service_date TEXT NOT NULL, seq INTEGER NOT NULL,
    kind TEXT NOT NULL CHECK(kind IN ('driver','road','accident','weather')),
    delay INTEGER NOT NULL CHECK(delay BETWEEN 0 AND 1440),
    closed INTEGER NOT NULL CHECK(closed IN (0,1)),
    observed INTEGER NOT NULL, expires INTEGER NOT NULL CHECK(expires > observed),
    source TEXT NOT NULL, PRIMARY KEY(trip,service_date,seq),
    FOREIGN KEY(trip,seq) REFERENCES bus_stop_times(trip,seq));
CREATE TABLE IF NOT EXISTS bus_fuel(
    trip TEXT PRIMARY KEY REFERENCES bus_trips, km_per_l REAL NOT NULL CHECK(km_per_l>0),
    kg_per_l REAL NOT NULL CHECK(kg_per_l>0), passengers REAL NOT NULL CHECK(passengers>=1),
    source TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS bus_imports(version TEXT PRIMARY KEY);
"""


def add_trip(db, key, bus, visits, source, weekdays="0123456"):
    if not key.strip() or not bus.strip() or not source.strip():
        raise ValueError("A run needs an ID, bus label and timetable source")
    if not weekdays or not set(weekdays) <= set("0123456"):
        raise ValueError("Use weekday digits 0 (Monday) to 6 (Sunday)")
    if len(visits) < 2:
        raise ValueError("A run needs at least two visits")
    db.execute(
        "INSERT INTO bus_trips VALUES(?,?,?,?,?)",
        (key, bus, visits[-1][0], weekdays, source),
    )
    previous = -1
    last_km = 0
    for seq, (label, arr, dep, km) in enumerate(visits, 1):
        if not isinstance(arr, int) or not isinstance(dep, int):
            raise ValueError("Use integer minutes after service-day midnight")
        if (
            not label.strip()
            or arr < previous
            or dep < arr
            or (km is not None and km < last_km)
        ):
            raise ValueError(f"Invalid visit {seq} on {key}")
        previous = dep
        if km is not None:
            last_km = km
        db.execute("INSERT OR IGNORE INTO bus_stops(label) VALUES(?)", (label,))
        db.execute(
            """INSERT INTO bus_stop_times SELECT ?,?,id,?,?,?
                      FROM bus_stops WHERE label=?""",
            (key, seq, arr, dep, km, label),
        )


def clock_minutes(value):
    t = datetime.strptime(value, "%I:%M %p")
    return t.hour * 60 + t.minute


def import_csv(db):
    groups = defaultdict(list)
    with SOURCE.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            groups[row["Bus Details"]].append(row)
    for index, (label, rows) in enumerate(groups.items(), 1):
        visits = []
        for seq, r in enumerate(sorted(rows, key=lambda v: int(v["Stop Sequence"])), 1):
            if seq != int(r["Stop Sequence"]):
                raise ValueError(f"Missing or duplicate visit on {label}")
            visits.append(
                (
                    r["Stop Name"],
                    clock_minutes(r["Arrival Time"]),
                    clock_minutes(r["Departure Time"]),
                    None,
                )
            )
        add_trip(
            db,
            f"iritty-{index}",
            label,
            visits,
            "Generated Kannur–Iritty timetable · daily demo",
        )


def private_bus_estimates(db):
    """Fill demo distances from corridor totals, proportional to scheduled running minutes."""
    with (ROOT / "Kannur_Iritty_All_MicroStops.csv").open(
        encoding="utf-8-sig", newline=""
    ) as stream:
        for route in csv.DictReader(stream):
            key = route["Route ID"]
            if not key.startswith("Route "):
                break
            km = float(route["Total Distance"].strip("~ km"))
            labels = route["All Micro Stops in Order"].split(" -> ")
            for (trip,) in db.execute(
                "SELECT id FROM bus_trips WHERE id LIKE 'iritty-%' AND bus LIKE 'Private - %' AND bus LIKE ?",
                ("%[" + key + "]",),
            ):
                visits = db.execute(
                    """SELECT seq,label,arrival,departure,km FROM bus_stop_times
                    JOIN bus_stops ON stop=id WHERE trip=? ORDER BY seq""",
                    (trip,),
                ).fetchall()
                if [v["label"] for v in visits] != labels:
                    continue
                cumulative = [0]
                for a, b in zip(visits, visits[1:]):
                    cumulative.append(cumulative[-1] + b["arrival"] - a["departure"])
                if cumulative[-1] and all(v["km"] is None for v in visits):
                    db.executemany(
                        "UPDATE bus_stop_times SET km=? WHERE trip=? AND seq=?",
                        [
                            (km * d / cumulative[-1], trip, v["seq"])
                            for d, v in zip(cumulative, visits)
                        ],
                    )
                db.execute(
                    "INSERT OR IGNORE INTO bus_fuel VALUES(?,4,2.68,20,?)",
                    (
                        trip,
                        "Demo diesel assumptions: 4 km/L, 2.68 kg CO₂/L, 20 passengers. Leg distance estimated from corridor km and scheduled running time.",
                    ),
                )


def import_regional_endpoints(db):
    """Only the endpoints have clocks in these two source files."""
    with (ROOT / "backend_yathra/ksrtc_kannur.csv").open(
        encoding="utf-8-sig", newline=""
    ) as stream:
        for r in csv.DictReader(stream):

            def read_clock(value):
                h, m = value.lstrip("~").split()[0].split(":")
                return int(h) * 60 + int(m)

            dep = read_clock(r["Departure Time (Kannur)"])
            arr = read_clock(r["Estimated Arrival Time"])
            if "+1 day" in r["Estimated Arrival Time"] or arr < dep:
                arr += 1440
            add_trip(
                db,
                "kannur-ksrtc-" + r["Sl No."],
                "KSRTC " + r["Service Category"] + " · " + r["Destination"],
                [
                    ("Kannur", dep, dep, None),
                    (r["Destination"].strip(), arr, arr, None),
                ],
                "Kannur depot CSV · estimated terminal arrival · daily service assumed",
            )
    with (ROOT / "Kannur_100_Buses_MicroStops.csv").open(
        encoding="utf-8-sig", newline=""
    ) as stream:
        for r in csv.DictReader(stream):
            stops = [s.strip() for s in r["Route (Intermediate Stops)"].split(" -> ") if s.strip()]
            times = r["Time"].split(" -> ")
            dep, arr = map(clock_minutes, times)
            if arr < dep:
                arr += 1440
            private = r["Bus Name"].startswith("Private")
            # Invert the existing project bus duration model (2.2 min/km + 6 min).
            km = max(0, (arr - dep - 6) / 2.2) if private else None
            trip = "regional-demo-" + r["ID"]
            n_segs = max(1, len(stops) - 1)
            visits = []
            for idx, stop_name in enumerate(stops):
                t = dep + round((arr - dep) * idx / n_segs)
                stop_km = (km * idx / n_segs) if private else None
                visits.append((stop_name, t, t, stop_km))
            add_trip(
                db,
                trip,
                r["Bus Name"] + " (" + r["Bus No"] + ")",
                visits,
                "Generated regional fleet timetable · daily demo",
            )
            if private:
                db.execute(
                    "INSERT INTO bus_fuel VALUES(?,4,2.68,20,?)",
                    (
                        trip,
                        "Demo estimate: distance inferred from timetable duration (2.2 min/km + 6 min); diesel 4 km/L, 2.68 kg CO₂/L, 20 passengers.",
                    ),
                )


def upgrade_regional_microstops(db):
    db.execute("DELETE FROM bus_stop_times WHERE trip LIKE 'regional-demo-%'")
    db.execute("DELETE FROM bus_fuel WHERE trip LIKE 'regional-demo-%'")
    db.execute("DELETE FROM bus_trips WHERE id LIKE 'regional-demo-%'")
    with (ROOT / "Kannur_100_Buses_MicroStops.csv").open(
        encoding="utf-8-sig", newline=""
    ) as stream:
        for r in csv.DictReader(stream):
            stops = [s.strip() for s in r["Route (Intermediate Stops)"].split(" -> ") if s.strip()]
            times = r["Time"].split(" -> ")
            dep, arr = map(clock_minutes, times)
            if arr < dep:
                arr += 1440
            private = r["Bus Name"].startswith("Private")
            km = max(0, (arr - dep - 6) / 2.2) if private else None
            trip = "regional-demo-" + r["ID"]
            n_segs = max(1, len(stops) - 1)
            visits = []
            for idx, stop_name in enumerate(stops):
                t = dep + round((arr - dep) * idx / n_segs)
                stop_km = (km * idx / n_segs) if private else None
                visits.append((stop_name, t, t, stop_km))
            add_trip(
                db,
                trip,
                r["Bus Name"] + " (" + r["Bus No"] + ")",
                visits,
                "Generated regional fleet timetable · daily demo",
            )
            if private:
                db.execute(
                    "INSERT INTO bus_fuel VALUES(?,4,2.68,20,?)",
                    (
                        trip,
                        "Demo estimate: distance inferred from timetable duration (2.2 min/km + 6 min); diesel 4 km/L, 2.68 kg CO₂/L, 20 passengers.",
                    ),
                )


@contextmanager
def timetable(path=None):
    path = (
        path
        or os.getenv("YATHRA_BUS_DB")
        or ROOT / "backend_yathra/bus_schedule.sqlite3"
    )
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys=ON")
        if not db.execute(
            "SELECT 1 FROM sqlite_master WHERE name='bus_imports'"
        ).fetchone():
            db.executescript(SCHEMA)
        if not db.execute(
            "SELECT 1 FROM bus_imports WHERE version='iritty-v1'"
        ).fetchone():
            with db:
                db.execute("BEGIN IMMEDIATE")
                if not db.execute(
                    "SELECT 1 FROM bus_imports WHERE version='iritty-v1'"
                ).fetchone():
                    import_csv(db)
                    db.execute("INSERT INTO bus_imports VALUES('iritty-v1')")
        if not db.execute(
            "SELECT 1 FROM bus_imports WHERE version='private-impact-v1'"
        ).fetchone():
            with db:
                db.execute("BEGIN IMMEDIATE")
                if not db.execute(
                    "SELECT 1 FROM bus_imports WHERE version='private-impact-v1'"
                ).fetchone():
                    private_bus_estimates(db)
                    db.execute("INSERT INTO bus_imports VALUES('private-impact-v1')")
        if not db.execute(
            "SELECT 1 FROM bus_imports WHERE version='regional-endpoints-v1'"
        ).fetchone():
            with db:
                db.execute("BEGIN IMMEDIATE")
                if not db.execute(
                    "SELECT 1 FROM bus_imports WHERE version='regional-endpoints-v1'"
                ).fetchone():
                    import_regional_endpoints(db)
                    db.execute(
                        "INSERT INTO bus_imports VALUES('regional-endpoints-v1')"
                    )
        if not db.execute(
            "SELECT 1 FROM bus_imports WHERE version='regional-microstops-v2'"
        ).fetchone():
            with db:
                db.execute("BEGIN IMMEDIATE")
                if not db.execute(
                    "SELECT 1 FROM bus_imports WHERE version='regional-microstops-v2'"
                ).fetchone():
                    upgrade_regional_microstops(db)
                    db.execute(
                        "INSERT INTO bus_imports VALUES('regional-microstops-v2')"
                    )
        with db:
            yield db
    finally:
        db.close()
