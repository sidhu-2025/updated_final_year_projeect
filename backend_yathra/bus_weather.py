"""Attach an hourly forecast to one timed bus segment using a local delay rule."""

from datetime import datetime, time, timedelta
from math import isfinite

import requests

from .bus_planner import IST


def refresh_forecast(
    db,
    trip,
    service_date,
    sequence,
    lat,
    lon,
    threshold,
    rain_delay,
    rule_source,
    *,
    now=None,
    fetch=requests.get,
):
    now = now or datetime.now(IST)
    if not (
        -90 <= lat <= 90
        and -180 <= lon <= 180
        and isfinite(threshold)
        and threshold > 0
        and 0 < rain_delay <= 1440
        and rule_source.strip()
    ):
        raise ValueError(
            "Supply segment coordinates, a positive rain threshold, delay minutes and rule source"
        )
    visit = db.execute(
        """SELECT a.departure,t.weekdays FROM bus_stop_times a
        JOIN bus_stop_times b ON b.trip=a.trip AND b.seq=a.seq+1
        JOIN bus_trips t ON t.id=a.trip WHERE a.trip=? AND a.seq=?""",
        (trip, sequence),
    ).fetchone()
    if not visit or str(service_date.weekday()) not in visit["weekdays"]:
        raise ValueError("No outgoing scheduled service for that visit and day")
    departure = datetime.combine(service_date, time(), IST) + timedelta(
        minutes=visit["departure"]
    )
    if not now <= departure <= now + timedelta(hours=3):
        raise ValueError("Refresh within three hours before the segment departs")
    hour_end = departure.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    res = fetch(
        "https://api.open-meteo.com/v1/forecast",
        params={
            "latitude": lat,
            "longitude": lon,
            "hourly": "precipitation",
            "timezone": "Asia/Kolkata",
            "start_date": hour_end.date().isoformat(),
            "end_date": hour_end.date().isoformat(),
        },
        timeout=8,
    )
    res.raise_for_status()
    hourly = res.json()["hourly"]
    rain = hourly["precipitation"][
        hourly["time"].index(hour_end.strftime("%Y-%m-%dT%H:%M"))
    ]
    if not isinstance(rain, (float, int)) or not isfinite(rain) or rain < 0:
        raise ValueError("Hourly precipitation unavailable")
    delay = rain_delay if rain >= threshold else 0
    source = f"Open-Meteo forecast {rain:g} mm/h at {lat:g}, {lon:g}; delay rule ≥{threshold:g} mm/h: {rule_source}"
    # An active operator assessment always takes precedence over this forecast.
    update = db.execute(
        """INSERT INTO bus_reports VALUES(?,?,?,'weather',?,0,?,?,?)
        ON CONFLICT(trip,service_date,seq) DO UPDATE SET kind='weather', delay=excluded.delay,
        closed=0, observed=excluded.observed, expires=excluded.expires, source=excluded.source
        WHERE bus_reports.expires < excluded.observed OR
        (bus_reports.kind='weather' AND bus_reports.source LIKE 'Open-Meteo forecast %'
         AND bus_reports.observed<=excluded.observed)""",
        (
            trip,
            service_date.isoformat(),
            sequence,
            delay,
            int(now.timestamp()),
            int(hour_end.timestamp()),
            source,
        ),
    )
    return (
        "Forecast applied" if update.rowcount else "Active operator assessment retained"
    )
