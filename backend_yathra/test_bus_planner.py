"""Run with python -m unittest backend_yathra.test_bus_planner."""

import os
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

from .bus_operations import demo, import_run
from .bus_planner import IST, search
from .bus_timetable import add_trip, timetable

START = datetime(2026, 12, 3, 9, tzinfo=IST)


class PlannerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "schedule.db"
        ctx = timetable(self.path)
        self.db = ctx.__enter__()
        self.addCleanup(ctx.__exit__, None, None, None)
        demo(self.db, 570)

    def result(self, a="A", b="D", start=START):
        ids = dict(self.db.execute("SELECT label,id FROM bus_stops"))
        return search(self.db, ids[a], ids[b], start, observed_at=start)["routes"]

    def test_earliest_arrival_and_impact(self):
        route = self.result()[0]
        self.assertEqual(
            [v["trip_id"] for v in route["legs"]], ["demo-feeder", "demo-link"]
        )
        self.assertEqual(
            [v[k] for v in route["legs"] for k in ("wait_mins", "ride_mins")],
            [5, 15, 10, 20],
        )
        self.assertEqual(route["total_time_mins"], 50)
        self.assertIn("10 min before", route["reason"])
        self.assertAlmostEqual(route["passenger_co2_kg"], (10 + 12) / 4 * 2.68 / 20)

    def test_short_transfer(self):
        demo(self.db, 562)
        route = self.result()[0]
        self.assertEqual((route["transfers"], route["total_time_mins"]), (0, 60))

    def test_equal_arrival(self):
        self.db.execute(
            "UPDATE bus_stop_times SET arrival=600,departure=600 WHERE trip='demo-link' AND seq=2"
        )
        self.assertEqual(self.result()[0]["legs"][0]["trip_id"], "demo-direct")
        self.assertIn("fewer changes", self.result()[0]["reason"])

    def test_no_service(self):
        self.assertEqual(self.result("D", "A"), [])
        self.db.execute("UPDATE bus_trips SET weekdays='0'")
        self.assertEqual(self.result(), [])

    def test_exact_boundaries(self):
        self.db.execute(
            "UPDATE bus_stop_times SET departure=565,arrival=565 WHERE trip='demo-link' AND seq=1"
        )
        self.assertEqual(
            self.result(start=START + timedelta(minutes=5))[0]["transfers"], 1
        )
        self.assertEqual(
            self.result(start=START + timedelta(minutes=5, seconds=1))[0]["transfers"],
            0,
        )

    def test_midnight_repeated_stop(self):
        add_trip(
            self.db,
            "loop",
            "Night bus",
            [
                ("X", 1430, 1430, None),
                ("Y", 1445, 1445, None),
                ("X", 1450, 1450, None),
                ("Z", 1460, 1460, None),
            ],
            "Test",
            "2",
        )
        journey = self.result("X", "Z", START.replace(hour=0, minute=6))[0]
        self.assertEqual(journey["legs"][0]["board_sequence"], 3)
        self.assertEqual(journey["total_time_mins"], 14)
        self.assertIsNone(journey["passenger_co2_kg"])

    def report(self, kind, delay, closed=0, expires=60):
        self.db.execute(
            "INSERT INTO bus_reports VALUES(?,?,?,?,?,?,?,?,?)",
            (
                "demo-feeder",
                START.date().isoformat(),
                1,
                kind,
                delay,
                closed,
                int((START - timedelta(hours=1)).timestamp()),
                int((START + timedelta(minutes=expires)).timestamp()),
                "Test operator",
            ),
        )

    def test_accident_delay_invalidates_connection(self):
        self.report("accident", 6)
        self.assertEqual(self.result()[0]["legs"][0]["trip_id"], "demo-direct")
        leg = self.result("A", "B")[0]
        self.assertEqual((leg["delay_mins"], leg["total_time_mins"]), (6, 26))
        self.assertEqual(leg["adjusted_arrival"].minute, 26)

    def test_road_closure(self):
        self.report("road", 0, closed=1)
        self.assertEqual(self.result()[0]["transfers"], 0)

    def test_weather_and_expiry(self):
        self.report("weather", 2)
        self.assertEqual(self.result()[0]["legs"][1]["wait_mins"], 8)
        self.db.execute(
            "UPDATE bus_reports SET expires=?", (int(START.timestamp()) - 1,)
        )
        self.assertIsNone(self.result()[0]["adjusted_arrival"])

    def test_idempotent_import(self):
        self.db.commit()
        with timetable(self.path) as db:
            self.assertEqual(
                db.execute(
                    "SELECT count(*) FROM bus_stop_times WHERE trip LIKE 'iritty-%'"
                ).fetchone()[0],
                62,
            )

    def test_demo_corridor(self):
        result = self.result("Kannur Bus Stand", "Iritty", START.replace(hour=7))[0]
        self.assertEqual(result["legs"][0]["trip_id"], "iritty-1")
        self.assertEqual(result["expected_arrival"], "03 Dec 08:35")
        self.assertAlmostEqual(result["passenger_co2_kg"], 41 / 4 * 2.68 / 20)

    def test_input_order_does_not_break_tie(self):
        self.db.execute(
            "UPDATE bus_stop_times SET arrival=600,departure=600 WHERE trip='demo-link' AND seq=2"
        )
        for mode in ("ON", "OFF"):
            self.db.execute("PRAGMA reverse_unordered_selects=" + mode)
            self.assertEqual(self.result()[0]["legs"][0]["trip_id"], "demo-direct")

    def test_incomplete_import_rolls_back(self):
        self.db.commit()
        with self.assertRaises(ValueError):
            with timetable(self.path) as db:
                import_run(
                    db,
                    dict(
                        id="bad",
                        bus="Bad data",
                        weekdays="01234",
                        source="Test",
                        visits=[
                            dict(stop="One", arrival=10, departure=11),
                            dict(stop="Two", arrival=9, departure=12),
                        ],
                    ),
                )
        self.assertIsNone(
            self.db.execute("SELECT 1 FROM bus_trips WHERE id='bad'").fetchone()
        )

    def test_forecast_integration(self):
        from .bus_weather import refresh_forecast

        response = Mock()
        response.json.return_value = {
            "hourly": {"time": ["2026-12-03T10:00"], "precipitation": [8]}
        }
        fetch = Mock(return_value=response)

        def refresh():
            return refresh_forecast(
                self.db,
                "demo-feeder",
                START.date(),
                1,
                11.87,
                75.37,
                5,
                6,
                "Test inputs",
                now=START,
                fetch=fetch,
            )

        self.assertEqual(refresh(), "Forecast applied")
        self.assertEqual(self.result()[0]["transfers"], 0)
        response.json.return_value["hourly"]["precipitation"] = [0]
        refresh()
        self.assertEqual(self.result()[0]["total_time_mins"], 50)
        self.db.execute("DELETE FROM bus_reports")
        self.report("accident", 6)
        self.assertEqual(refresh(), "Active operator assessment retained")
        self.assertEqual(self.result()[0]["transfers"], 0)

    def test_real_driver_fix_expires(self):
        from types import SimpleNamespace
        from .bus_observations import note_driver_fix

        now = START.replace(hour=7, minute=10)
        self.db.commit()
        fix = SimpleNamespace(
            vehicle_id="KL-13-F-4433", is_active=True, lat=11.87, lng=75.37
        )
        with patch.dict(os.environ, YATHRA_BUS_DB=str(self.path)):
            note_driver_fix(
                fix, {"Caltex": {"lat": 11.87, "lng": 75.37}}, lambda *args: 0, now
            )
        journey = self.result("Caltex", "Iritty", now)[0]
        self.assertEqual(journey["delay_mins"], 5)
        self.assertEqual(journey["expected_arrival"], "03 Dec 08:40")
        self.assertGreater(journey["passenger_co2_kg"], 0)
        self.assertIsNone(
            self.result("Caltex", "Iritty", now + timedelta(minutes=3))[0][
                "adjusted_arrival"
            ]
        )

    def test_http_contract(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from .bus_api import router

        app = FastAPI()
        app.include_router(router)
        self.db.commit()
        with patch.dict(os.environ, YATHRA_BUS_DB=str(self.path)), TestClient(
            app
        ) as client:
            ids = {v["label"]: v["id"] for v in client.get("/api/bus-stops").json()}
            params = dict(
                from_stop_id=ids["A"], to_stop_id=ids["D"], depart_at=START.isoformat()
            )

            def get():
                return client.get("/api/bus-journeys", params=params)

            self.assertEqual(get().json()["routes"][0]["total_time_mins"], 50)
            demo(self.db, 562)
            self.db.commit()
            self.assertEqual(get().json()["routes"][0]["transfers"], 0)
            demo(self.db, 570)
            self.db.execute(
                "UPDATE bus_stop_times SET arrival=600,departure=600 WHERE trip='demo-link' AND seq=2"
            )
            self.db.commit()
            self.assertIn("fewer changes", get().json()["routes"][0]["reason"])
            params.update(from_stop_id=ids["D"], to_stop_id=ids["A"])
            self.assertEqual(get().json()["routes"], [])
            params["depart_at"] = "2026-12-03T09:00"
            self.assertEqual(get().status_code, 422)
            params.update(depart_at=START.isoformat(), to_stop_id=-1)
            self.assertEqual(get().status_code, 422)
