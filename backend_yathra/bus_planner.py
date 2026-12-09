"""Direct and one-change timetable search with dated, directional stop visits."""

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from math import ceil

IST = timezone(timedelta(hours=5, minutes=30))
MINUTE = timedelta(minutes=1)
NO_SERVICE = "No direct or one-change bus journey is available within 24 hours of your selected time."


def load_runs(db, start, reports, fixes):
    stops = defaultdict(list)
    rows = db.execute(
        """SELECT v.*, s.label,t.bus,t.weekdays,t.source FROM bus_stop_times v
        JOIN bus_trips t ON t.id=v.trip JOIN bus_stops s ON s.id=v.stop ORDER BY v.trip,v.seq"""
    )
    for row in rows:
        stops[row["trip"]].append(row)
    runs = []
    midnight = start.replace(hour=0, minute=0, second=0, microsecond=0)
    for offset in (-2, -1, 0, 1):
        day = midnight + timedelta(days=offset)
        for key, visits in stops.items():
            if str(day.weekday()) not in visits[0]["weekdays"]:
                continue
            events = []
            delay = 0
            notes = []
            for v in visits:
                arrival = day + v["arrival"] * MINUTE
                departure = day + v["departure"] * MINUTE
                report = reports.get((key, day.date().isoformat(), v["seq"]))
                fix = fixes.get((key, day.date().isoformat(), v["seq"]))
                if fix:
                    delay = max(
                        fix["delay"],
                        ceil((events[-1]["dep"] - arrival) / MINUTE) if events else 0,
                    )
                    notes = notes + [fix]
                effective_arrival = arrival + delay * MINUTE
                closed = False
                segment_start = (departure + delay * MINUTE).timestamp()
                active = (
                    report and report["observed"] <= segment_start <= report["expires"]
                )
                if active:
                    # Report describes the outgoing segment. Boarding here is unaffected.
                    closed = bool(report["closed"])
                    notes = notes + [dict(report)]
                events.append(
                    dict(
                        v,
                        scheduled_arr=arrival,
                        scheduled_dep=departure,
                        arr=effective_arrival,
                        dep=departure + delay * MINUTE,
                        fix=fix,
                        closed=closed,
                        notes=tuple(notes),
                    )
                )
                if closed:
                    break
                if active:
                    delay += report["delay"]
            runs.append((f"{key}/{day.date()}", events))
    return runs


def leg(run, board, end, ready, profiles):
    key, visits = run
    a, b = visits[board], visits[end]
    reports = list(visits[end - 1]["notes"])
    if b["fix"]:
        reports.append(b["fix"])
    km = None if a["km"] is None or b["km"] is None else b["km"] - a["km"]
    profile = profiles.get(a["trip"])
    impact = None
    if profile and km is not None:
        litres = km / profile["km_per_l"]
        impact = dict(
            distance_km=km,
            km_per_l=profile["km_per_l"],
            litres=litres,
            passenger_co2_kg=litres * profile["kg_per_l"] / profile["passengers"],
            occupancy=profile["passengers"],
            source=profile["source"],
        )
    return dict(
        run_id=key,
        trip_id=a["trip"],
        bus=a["bus"],
        source=a["source"],
        from_stop=a["label"],
        to_stop=b["label"],
        from_stop_id=a["stop"],
        to_stop_id=b["stop"],
        board_sequence=a["seq"],
        alight_sequence=b["seq"],
        departure=a["dep"],
        arrival=b["arr"],
        scheduled_arrival=b["scheduled_arr"],
        scheduled_departure=a["scheduled_dep"],
        wait_mins=ceil((a["dep"] - ready) / MINUTE),
        ride_mins=int((b["arr"] - a["dep"]) / MINUTE),
        reports=reports,
        impact=impact,
        stops=[v["label"] for v in visits[board : end + 1]],
    )


def search(
    db, origin, destination, requested, observed_at=None, *, scheduled_only=False
):
    if requested.utcoffset() is None:
        raise ValueError("Departure needs a time-zone offset")
    if origin == destination:
        raise ValueError("Choose two different stops")
    names = dict(db.execute("SELECT id,label FROM bus_stops"))
    if origin not in names or destination not in names:
        raise ValueError("Unknown timetable stop")
    start = requested.astimezone(IST)
    until = start + timedelta(days=1)
    observed_at = observed_at or datetime.now(IST)
    reports = (
        {
            (r["trip"], r["service_date"], r["seq"]): r
            for r in db.execute(
                "SELECT * FROM bus_reports WHERE observed<=? AND expires>=?",
                (observed_at.timestamp(), observed_at.timestamp()),
            )
        }
        if not scheduled_only
        else {}
    )
    from .bus_observations import fresh_fixes

    fixes = {} if scheduled_only else fresh_fixes(observed_at)
    runs = load_runs(db, start, reports, fixes)
    profiles = {r["trip"]: r for r in db.execute("SELECT * FROM bus_fuel")}
    boardings = defaultdict(list)
    to_dest = defaultdict(list)
    for run in runs:
        visits = run[1]
        for i, v in enumerate(visits[:-1]):
            if start <= v["dep"] <= until:
                boardings[v["stop"]].append((run, i))
        for m, dest_v in enumerate(visits):
            if dest_v["stop"] == destination and start <= dest_v["arr"] <= until:
                for k in range(m):
                    if visits[k]["dep"] >= start + 5 * MINUTE:
                        if any(visits[x]["closed"] for x in range(k, m)):
                            continue
                        to_dest[visits[k]["stop"]].append((run, k, m))

    def rides(stop, ready, previous=None):
        for run, i in boardings[stop]:
            visits = run[1]
            if run[0] == previous or visits[i]["dep"] < ready:
                continue
            for j in range(i + 1, len(visits)):
                if visits[j - 1]["closed"] or visits[j]["arr"] > until:
                    break
                yield run, i, j

    candidates = []
    for run, i, j in rides(origin, start):
        first = leg(run, i, j, start, profiles)
        if first["to_stop_id"] == destination:
            candidates.append([first])
            continue
        ready = first["arrival"] + 5 * MINUTE
        for second, k, m in to_dest.get(first["to_stop_id"], ()):
            if second[0] == run[0] or second[1][k]["dep"] < ready:
                continue
            candidates.append(
                [first, leg(second, k, m, first["arrival"], profiles)]
            )

    candidates.sort(
        key=lambda legs: (
            legs[-1]["arrival"],
            len(legs),
            legs[0]["departure"],
            [(v["run_id"], v["board_sequence"], v["alight_sequence"]) for v in legs],
        )
    )
    routes = []
    direct = next((legs[0]["arrival"] for legs in candidates if len(legs) == 1), None)
    direct_picks = [c for c in candidates if len(c) == 1][:4]
    seen_transfers = set()
    transfer_picks = []
    for c in candidates:
        if len(c) == 1:
            continue
        sig = tuple((v["bus"], v["from_stop_id"], v["to_stop_id"]) for v in c)
        if sig in seen_transfers:
            continue
        seen_transfers.add(sig)
        transfer_picks.append(c)
        if len(direct_picks) + len(transfer_picks) >= 8:
            break
    selected = sorted(
        direct_picks + transfer_picks,
        key=lambda legs: (legs[-1]["arrival"], len(legs), legs[0]["departure"]),
    )
    for legs in selected:
        last = legs[-1]
        eta = last["arrival"]
        delay = int((eta - last["scheduled_arrival"]) / MINUTE)
        reason = "Earliest feasible arrival in the loaded timetable."
        if len(legs) == 2 and direct:
            reason = (
                f"Arrives {int((direct-eta)/MINUTE)} min before the direct bus."
                if eta < direct
                else "One change."
            )
        elif len(legs) == 1 and any(
            len(c) == 2 and c[-1]["arrival"] == eta for c in candidates
        ):
            reason = "Same arrival as a connecting journey, with fewer changes."
        has_report = any(v["reports"] for v in legs)
        routes.append(
            dict(
                id="|".join(
                    f"{v['run_id']}:{v['board_sequence']}-{v['alight_sequence']}"
                    for v in legs
                ),
                title=" → ".join(v["bus"] for v in legs),
                mode_type="BUS",
                legs=legs,
                transfers=len(legs) - 1,
                expected_departure=legs[0]["departure"].strftime("%d %b %H:%M"),
                expected_arrival=eta.strftime("%d %b %H:%M"),
                scheduled_arrival=last["scheduled_arrival"],
                adjusted_arrival=eta if has_report else None,
                delay_mins=delay if has_report else None,
                total_time_mins=ceil((eta - start) / MINUTE),
                departure_countdown_mins=legs[0]["wait_mins"],
                intermediate_stops=[s for v in legs for s in v["stops"]],
                total_fare="Fare unavailable",
                passenger_co2_kg=(
                    sum(v["impact"]["passenger_co2_kg"] for v in legs)
                    if all(v["impact"] for v in legs)
                    else None
                ),
                reason=reason if not routes else "Alternative in arrival order.",
            )
        )
    message = None if routes else NO_SERVICE
    if reports or fixes:
        scheduled = search(
            db, origin, destination, requested, observed_at, scheduled_only=True
        )["routes"]
        if scheduled and (not routes or scheduled[0]["id"] != routes[0]["id"]):
            former = scheduled[0]
            if routes:
                routes[0]["reason"] = (
                    f"Updated conditions changed the recommendation. The scheduled first choice "
                    f"was {former['title']}. This journey now arrives earliest."
                )
            else:
                message = "Updated delays or closures leave no feasible journey within 24 hours."
    return dict(
        source=names[origin],
        destination=names[destination],
        requested_departure=start,
        search_until=until,
        ranking_basis="Earliest feasible arrival, then fewer changes",
        routes=routes,
        message=message,
    )
