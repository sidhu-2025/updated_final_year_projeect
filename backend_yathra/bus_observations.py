"""Latest real driver fix near a unique timetabled visit, scoped to this server."""

import re
from datetime import timedelta
from threading import Lock

from .bus_timetable import timetable

_fixes = {}
_lock = Lock()


def note_driver_fix(update, places, distance, now):
    plate = re.sub(r"[-\s]", "", update.vehicle_id.upper())
    with _lock:
        _fixes.pop(plate, None)
    if not update.is_active:
        return
    nearby = {
        name.casefold()
        for name, coord in places.items()
        if distance(update.lat, update.lng, coord["lat"], coord["lng"]) <= 0.15
    }
    matches = []
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    with timetable() as db:
        for row in db.execute(
            """SELECT trip,seq,label,arrival,departure,bus,weekdays FROM bus_stop_times
                JOIN bus_stops ON stop=bus_stops.id JOIN bus_trips ON trip=bus_trips.id"""
        ):
            numbers = re.findall(
                r"\b[A-Z]{2}[- ]?\d{2}[- ]?[A-Z]{1,3}[- ]?\d{4}\b", row["bus"].upper()
            )
            if (
                plate not in [re.sub(r"[- ]", "", n) for n in numbers]
                or row["label"].casefold() not in nearby
            ):
                continue
            for day in (midnight - timedelta(days=1), midnight):
                if str(day.weekday()) not in row["weekdays"]:
                    continue
                lateness = (now - day).total_seconds() / 60 - row["departure"]
                if -2 <= lateness <= 60:
                    matches.append(
                        (
                            (row["trip"], day.date().isoformat(), row["seq"]),
                            max(0, round(lateness)),
                        )
                    )
    if len(matches) == 1:
        key, delay = matches[0]
        with _lock:
            _fixes[plate] = (
                key,
                dict(
                    delay=delay,
                    kind="driver GPS",
                    source="GPS within 150 m of timetable stop",
                    observed=int(now.timestamp()),
                    expires=int(now.timestamp()) + 120,
                ),
            )


def fresh_fixes(now):
    with _lock:
        return {
            key: report
            for key, report in _fixes.values()
            if report["observed"] <= now.timestamp() < report["expires"]
        }
