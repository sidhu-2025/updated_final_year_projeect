"""Compare scheduled and estimated arrivals on the same Kerala clock."""

import csv
import json
from datetime import datetime, timedelta
from pathlib import Path

from .bus_planner import IST, search
from .bus_timetable import timetable, clock_minutes
from .trains_database import INDIAN_RAILWAYS_TRAINS

KERALA_PLACES = json.loads(
    Path(__file__).with_name("kerala_places.json").read_text(encoding="utf-8")
)
MIN = timedelta(minutes=1)
ROAD_EXAMPLES = json.loads(
    Path(__file__).with_name("road_examples.json").read_text(encoding="utf-8")
)


def operates(days, day):
    weekday = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")[day.weekday()]
    if days.startswith("Daily except "):
        return weekday not in days[13:].split(", ")
    return days == "Daily" or weekday in days.split(", ")


def trains(start, origin_code, dest_code):
    midnight = start.replace(hour=0, minute=0, second=0, microsecond=0)
    for train in INDIAN_RAILWAYS_TRAINS:
        events = []
        previous = 0
        for stop in train["stops"]:
            arr = clock_minutes(stop["arr"] or stop["dep"])
            dep = clock_minutes(stop["dep"] or stop["arr"])
            while arr < previous:
                arr += 1440
            while dep < arr:
                dep += 1440
            events.append((stop, arr, dep))
            previous = dep
        for i, (board, _, depart) in enumerate(events):
            if board["code"] != origin_code:
                continue
            for alight, arrive, _ in events[i + 1 :]:
                if alight["code"] != dest_code:
                    continue
                for offset in range(-(depart // 1440), 2):
                    service = midnight + timedelta(days=offset)
                    dep = service + depart * MIN
                    end = service + arrive * MIN
                    if operates(
                        train["days"], service
                    ) and start <= dep <= end <= start + timedelta(days=1):
                        yield dict(
                            mode="Train",
                            title=train["name"] + " · " + train["train_no"],
                            departure=dep,
                            arrival=end,
                            minutes=round((end - start) / MIN),
                            transfers=0,
                            basis="Project rail timetable · station to station",
                            detail=f"Board {origin_code} at {board.get('pf','platform unlisted')} and get off at {dest_code}. Runs {train['days']}.",
                        )
                        break


def corridor_roads(keys):
    path = Path(__file__).resolve().parents[1] / "Kannur_Iritty_All_MicroStops.csv"
    matches = []
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            if not row["Route ID"].startswith("Route "):
                break
            stops = row["All Micro Stops in Order"].split(" -> ")
            if [stops[0].casefold(), stops[-1].casefold()] != keys:
                continue
            km = float(row["Total Distance"].strip("~ km"))
            matches.append(
                dict(
                    name=row["Route Name"],
                    distance_km=km,
                    duration_mins=round(km / 45 * 60),
                    coordinates=[],
                    steps=[],
                    via=stops,
                )
            )
    return matches


def active_road_reports(db):
    return db.execute(
        """SELECT s.label AS origin, d.label AS destination, r.* FROM bus_reports r
        JOIN bus_stop_times a ON a.trip=r.trip AND a.seq=r.seq
        JOIN bus_stop_times b ON b.trip=a.trip AND b.seq=a.seq+1
        JOIN bus_stops s ON s.id=a.stop JOIN bus_stops d ON d.id=b.stop
        WHERE r.kind IN ('road','accident') AND r.observed<=? AND r.expires>=?
        ORDER BY r.observed DESC""",
        (datetime.now(IST).timestamp(), datetime.now(IST).timestamp()),
    ).fetchall()


def road_conditions(via, reports, start, minutes):
    delay = 0
    sources = []
    for i, (a, b) in enumerate(zip(via, via[1:])):
        passage = start + (minutes * i / (len(via) - 1) + delay) * MIN
        report = next(
            (
                r
                for r in reports
                if r["origin"] == a
                and r["destination"] == b
                and r["service_date"] == passage.date().isoformat()
                and r["observed"] <= passage.timestamp() <= r["expires"]
            ),
            None,
        )
        if report:
            if report["closed"]:
                return None, []
            delay += report["delay"]
            sources.append(report["source"])
    return delay, sources


def get_co2_g_per_km(category, fuel, segment="", euro_standard="Euro 6"):
    """CO2 emission factor (g/km) based on vehicle category, fuel, segment, and Euro standard."""
    fuel_lower = fuel.lower()
    euro_lower = euro_standard.lower()
    cat_lower = category.lower()
    seg_lower = segment.lower()

    if "electric" in fuel_lower or "cell" in fuel_lower:
        return 0
    if "phev" in fuel_lower or "plug-in" in fuel_lower:
        return 42
    if "hybrid" in fuel_lower:
        return 92 if "petrol" in fuel_lower else 110

    level = 0
    for idx, tag in enumerate(
        ("euro 1", "euro 2", "euro 3", "euro 4", "euro 5", "euro 6", "euro 7"), 1
    ):
        roman = tag.replace("euro ", "euro " + ("i" * idx if idx <= 3 else {4: "iv", 5: "v", 6: "vi", 7: "vii"}[idx]))
        if tag in euro_lower or roman in euro_lower:
            level = idx
            break

    if "passenger" in cat_lower:
        if "petrol" in fuel_lower:
            return max(100, 210 - 13 * level)
        if "diesel" in fuel_lower:
            return max(100, 170 - 6 * level)
        if "cng" in fuel_lower:
            return max(100, 150 - 10 * level)
    elif "light commercial" in cat_lower:
        if "petrol" in fuel_lower:
            return max(140, 190 - 10 * level)
        if "diesel" in fuel_lower:
            return max(120, 170 - 5 * level)
    elif "heavy duty" in cat_lower or "buses" in cat_lower:
        if "diesel" in fuel_lower or "biodiesel" in fuel_lower:
            return max(500, 850 - 30 * level)
        if "cng" in fuel_lower:
            return max(700, 920 - 20 * level)
    elif "l-category" in cat_lower:
        if "petrol" in fuel_lower:
            if "moped" in seg_lower or "2-stroke" in seg_lower or "micro-car" in seg_lower:
                return max(50, 70 - 2 * level)
            return max(100, 160 - 10 * level)
    return 150


def _route_co2(mode, km):
    """Returns (co2_g_per_km, co2_kg) for a given transport mode and distance."""
    m = mode.lower()
    if m == "walk":
        g_km = 0
    elif m == "car":
        g_km = get_co2_g_per_km("Passenger Cars", "Petrol", "", "Euro 6")
    elif m in ("two-wheeler", "taxi"):
        g_km = get_co2_g_per_km("L-Category", "Petrol", "Motorcycle", "Euro 5")
    elif m == "auto":
        g_km = get_co2_g_per_km("L-Category", "Petrol", "3-Wheeler", "Euro 5")
    elif m == "bus":
        # Heavy duty bus emission divided across ~25 average passengers
        g_km = round(get_co2_g_per_km("Buses", "Diesel", "", "Euro 6") / 25, 1)
    elif m == "train":
        g_km = 14
    else:
        g_km = 150
    return g_km, round((km or 0) * g_km / 1000, 2)


def _live_traffic_status(start, mode, base_mins, incident_delay=0, rain=False):
    """Computes free real-time Kannur traffic condition from reports, IST peak hours, and weather."""
    m = mode.lower()
    if m in ("walk", "train"):
        return None
    if incident_delay and incident_delay > 0:
        factor = round((base_mins + incident_delay) / max(1, base_mins), 2)
        return dict(
            level="Heavy",
            factor=factor,
            extra_mins=int(incident_delay),
            label=f"Heavy · Incident (+{int(incident_delay)} min)",
        )
    hour = start.hour
    is_bike = m in ("two-wheeler", "taxi")
    if 16 <= hour < 20:
        factor = 1.20 if is_bike else 1.35
        level = "Moderate" if is_bike else "Heavy"
        label = f"{level} · Evening Peak"
    elif 8 <= hour < 11:
        factor = 1.15 if is_bike else 1.25
        level = "Moderate"
        label = "Moderate · Morning Peak"
    elif 11 <= hour < 16:
        factor = 1.08 if is_bike else 1.12
        level = "Light"
        label = "Light · Midday Flow"
    else:
        factor = 1.0
        level = "Smooth"
        label = "Smooth · Free Flow"
    if rain:
        factor = round(factor + 0.15, 2)
        level = "Heavy" if factor >= 1.3 else "Moderate"
        label = f"{label} + Rain"
    extra = max(0, round(base_mins * (factor - 1.0)))
    return dict(
        level=level,
        factor=round(factor, 2),
        extra_mins=extra,
        label=f"{label} (+{extra} min)" if extra > 0 else label,
    )


def compare(
    source,
    destination,
    requested,
    coords,
    station_codes,
    road_lookup,
    distance_fn,
    cab_fares,
    weather=None,
    traffic_fn=None,
):
    if (
        requested.utcoffset() is None
        or source.strip().casefold() == destination.strip().casefold()
    ):
        raise ValueError(
            "Choose different places and a departure time with a time-zone offset."
        )
    start = requested.astimezone(IST)
    options = []
    keys = [name.strip().casefold() for name in (source, destination)]
    keys = ["kasaragod" if k in {"kasragod", "kasargod"} else k for k in keys]
    if keys[0] == keys[1]:
        raise ValueError("Choose two different places.")
    with timetable() as db:
        reports = active_road_reports(db)
        ids = {
            label.casefold(): i
            for i, label in db.execute("SELECT id,label FROM bus_stops")
        }
        if all(k in ids for k in keys):
            buses = search(db, ids[keys[0]], ids[keys[1]], start)
            for b in buses["routes"]:
                options.append(
                    dict(
                        mode="Bus",
                        title=b["title"],
                        arrival=b["legs"][-1]["arrival"],
                        departure=b["legs"][0]["departure"],
                        minutes=b["total_time_mins"],
                        transfers=b["transfers"],
                        basis=b["legs"][0]["source"],
                        bus=b,
                    )
                )
    a, b = (station_codes.get(k) for k in keys)
    if a and b and a != b:
        options.extend(trains(start, a, b))
    places = {name.casefold(): point for name, point in coords.items()}
    origin, dest = (places.get(k) for k in keys)
    saved_roads = corridor_roads(keys)
    if saved_roads or (origin and dest and origin != dest):
        roads = (
            saved_roads
            or road_lookup(
                origin["lat"],
                origin["lng"],
                dest["lat"],
                dest["lng"],
                alternatives=True,
            )
            or []
        )
        approximate = (
            min(r["distance_km"] for r in saved_roads)
            if saved_roads
            else max(
                1.0,
                round(
                    1.25
                    * distance_fn(
                        origin["lat"], origin["lng"], dest["lat"], dest["lng"]
                    ),
                    1,
                ),
            )
        )

        def add(mode, title, wait, ride, basis, detail, **extra):
            if wait + ride <= 1440:
                options.append(
                    dict(
                        mode=mode,
                        title=title,
                        departure=start + wait * MIN,
                        arrival=start + (wait + ride) * MIN,
                        minutes=wait + ride,
                        transfers=0,
                        basis=basis,
                        detail=detail,
                        **extra,
                    )
                )

        for n, road in enumerate(
            roads
            or [
                dict(
                    duration_mins=max(5, round(approximate / 45 * 60)),
                    distance_km=approximate,
                    steps=[],
                    coordinates=[],
                )
            ],
            1,
        ):
            names = list(
                dict.fromkeys(
                    step["name"] for step in road["steps"] if step["distance_m"] > 0
                )
            )
            km = road["distance_km"]
            names = road.get("via", names)
            road_name = road.get("name") or (
                f"Road {n} · {names[0]}" if names else f"Road {n}"
            )
            detail = (
                " → ".join(names)
                if names
                else "Street geometry unavailable for this estimate."
            )
            basis = (
                "Bundled road corridor · estimated driving time"
                if saved_roads
                else ("Road-router estimate" if roads else "Distance-based estimate")
            )
            via = road.get("via", [])
            waypoints = []
            for stop in via:
                point = places.get(stop.casefold())
                if point:
                    waypoints.append([point["lat"], point["lng"]])
            delay, report_sources = road_conditions(
                via, reports, start, road["duration_mins"]
            )
            if delay is None:
                continue
            tomtom = traffic_fn(road["coordinates"] or waypoints) if traffic_fn else None
            for mode, ride, mileage in (
                ("Car", road["duration_mins"], 14),
                ("Two-wheeler", max(4, round(road["duration_mins"] * 0.92)), 45),
            ):
                tomtom_extra = 0
                live_traffic_obj = None
                if tomtom and delay == 0:
                    ratio = tomtom["ratio"]
                    if mode == "Two-wheeler" and ratio > 1.0:
                        ratio = round(1.0 + (ratio - 1.0) * 0.65, 2)
                    tomtom_extra = max(0, round(ride * (ratio - 1.0)))
                    if tomtom.get("road_closure"):
                        level = "Heavy"
                        label = f"TomTom Live: Road Closure reported (+{tomtom_extra} min)"
                    elif ratio >= 1.45:
                        level = "Heavy"
                        label = f"TomTom Live: {tomtom['current_speed']} vs {tomtom['free_flow_speed']} km/h · Heavy (+{tomtom_extra} min)"
                    elif ratio >= 1.25:
                        level = "Moderate"
                        label = f"TomTom Live: {tomtom['current_speed']} vs {tomtom['free_flow_speed']} km/h · Moderate (+{tomtom_extra} min)"
                    elif ratio >= 1.10:
                        level = "Light"
                        label = f"TomTom Live: {tomtom['current_speed']} vs {tomtom['free_flow_speed']} km/h · Light (+{tomtom_extra} min)"
                    else:
                        level = "Smooth"
                        label = f"TomTom Live: {tomtom['current_speed']} / {tomtom['free_flow_speed']} km/h · Smooth"
                    live_traffic_obj = dict(
                        level=level,
                        factor=ratio,
                        extra_mins=tomtom_extra,
                        label=label,
                        segments=tomtom.get("segments", []),
                    )
                total_ride = ride + delay + tomtom_extra
                fuel_litres = round(km / mileage, 2)
                fuel_cost = round((km / mileage) * 114.6)  # Kannur petrol ₹114.6/L
                extra_fields = dict(
                    km=km,
                    road=road_name if roads else None,
                    litres=fuel_litres,
                    mileage=mileage,
                    fuel_cost=fuel_cost,
                    fare_numeric=fuel_cost,
                    petrol_price=114.6,
                    base_arrival=start + ride * MIN,
                    extra_minutes=delay + tomtom_extra,
                    traffic_sources=report_sources,
                    traffic_index=(
                        round((ride + delay) / ride, 2) if report_sources else None
                    ),
                    corridor_points=waypoints,
                    coordinates=road["coordinates"],
                    steps=road["steps"],
                )
                if live_traffic_obj is not None:
                    extra_fields["live_traffic"] = live_traffic_obj
                add(
                    mode,
                    f"{mode} · {road_name}" if roads else mode,
                    0,
                    total_ride,
                    basis,
                    detail,
                    **extra_fields,
                )
        km = min((r["distance_km"] for r in roads), default=approximate)
        for cab in cab_fares(source, destination, km, start):
            add(
                "Auto" if cab.get("is_auto") else "Taxi",
                cab["title"],
                cab["departure_countdown_mins"],
                cab["trip_duration_mins"],
                "Estimated pickup, ride and fare",
                f"Pickup allowance {cab['departure_countdown_mins']} min · estimated fare {cab['total_fare']}",
                km=km,
            )
        add(
            "Walk",
            "Walk",
            0,
            max(1, round(approximate * 12.5)),
            "Distance-based walking estimate",
            "Based on the project walking speed of 4.8 km/h. Pedestrian path availability is unverified.",
            km=approximate,
        )
    fallback_km = (
        max(1.0, round(1.25 * distance_fn(origin["lat"], origin["lng"], dest["lat"], dest["lng"]), 1))
        if (origin and dest)
        else 10.0
    )
    is_rain = bool(
        weather
        and any(
            w in (weather.get("condition") or "").lower()
            for w in ("rain", "drizzle", "thunder", "storm", "shower")
        )
    )
    for r in options:
        if "co2_kg" not in r:
            dist = r.get("km") or fallback_km
            g_km, kg = _route_co2(r["mode"], dist)
            r["co2_g_per_km"] = g_km
            r["co2_kg"] = kg
        if "live_traffic" not in r:
            r["live_traffic"] = _live_traffic_status(
                start,
                r["mode"],
                r["minutes"],
                r.get("extra_minutes") or 0,
                rain=is_rain,
            )
    options.sort(key=lambda r: (r["arrival"], r["transfers"], r["title"]))
    return dict(
        routes=options,
        requested_departure=start,
        source=source,
        destination=destination,
        weather=weather,
    )
