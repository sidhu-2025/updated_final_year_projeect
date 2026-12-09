import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from .bus_planner import IST
from .main import app
from .transport_planner import operates


class TransportPlannerTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = patch.dict(
            "os.environ", YATHRA_BUS_DB=str(Path(folder.name) / "bus.sqlite")
        )
        env.start()
        self.addCleanup(env.stop)
        router = patch("backend_yathra.main.fetch_osrm_route", return_value=None)
        self.road_lookup = router.start()
        self.addCleanup(router.stop)
        self.client = TestClient(app)

    def routes(self, a, b):
        res = self.client.get(
            "/api/optimise-journey",
            params=dict(source=a, destination=b, depart_at="2026-12-03T07:00:00+05:30"),
        )
        self.assertEqual(res.status_code, 200)
        return res.json()["routes"]

    def test_statewide_and_northern_routes(self):
        for a, b in [("Thodupuzha", "Pathanamthitta"), ("Bekal", "Uppala")]:
            self.assertIn("Car", {r["mode"] for r in self.routes(a, b)})
        north = self.routes("Kannur", "Kasragod")
        self.assertIn("Bus", {r["mode"] for r in north})
        self.assertTrue(any("estimated terminal" in r["basis"] for r in north))
        night = self.routes("Kannur", "Thiruvananthapuram")
        self.assertTrue(any(r["mode"] == "Bus" for r in night))

    def test_corridor_roads_and_bus(self):
        rows = self.routes("Kannur Bus Stand", "Iritty")
        self.assertEqual(len([r for r in rows if r["mode"] == "Car"]), 4)
        self.assertIn("Bus", {r["mode"] for r in rows})
        self.assertEqual(
            [r["minutes"] for r in rows], sorted(r["minutes"] for r in rows)
        )
        self.road_lookup.assert_not_called()

    def test_multimodal_elapsed(self):
        rows = self.routes("Kannur", "Thalassery")
        self.assertTrue(
            {"Car", "Two-wheeler", "Train", "Walk", "Taxi", "Auto"}
            <= {r["mode"] for r in rows}
        )
        start = datetime(2026, 12, 3, 7, tzinfo=IST)
        for r in rows:
            self.assertEqual(
                r["minutes"],
                (datetime.fromisoformat(r["arrival"]) - start).total_seconds() / 60,
            )
        self.assertFalse(operates("Daily except Wed", start.replace(day=2)))

    def test_incident_changes_driving_order(self):
        from datetime import timedelta
        from .bus_timetable import timetable

        start = datetime.now(IST).replace(second=0, microsecond=0) + timedelta(
            minutes=1
        )
        with timetable() as db:
            # Kappad → Mundayad belongs to SH-30 only.
            db.execute(
                "INSERT INTO bus_reports VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    "iritty-1",
                    start.date().isoformat(),
                    4,
                    "accident",
                    15,
                    0,
                    int(start.timestamp()) - 120,
                    int(start.timestamp()) + 7200,
                    "Dispatcher",
                ),
            )
        params = dict(
            source="Kannur Bus Stand", destination="Iritty", depart_at=start.isoformat()
        )
        data = self.client.get("/api/optimise-journey", params=params).json()
        cars = [r for r in data["routes"] if r["mode"] == "Car"]
        self.assertIn("Southern", cars[0]["road"])
        altered = next(r for r in cars if "SH-30" in r["road"])
        self.assertEqual(altered["extra_minutes"], 15)
        self.assertGreater(altered["traffic_index"], 1)
        self.assertGreater(len(altered["corridor_points"]), 1)
        self.assertIsNone(cars[0]["traffic_index"])

    def test_road_choices(self):
        self.road_lookup.return_value = [
            dict(
                duration_mins=20 + i,
                distance_km=15 + i,
                steps=[{"name": name, "distance_m": 500}],
                coordinates=[[11, 75], [12, 76]],
            )
            for i, name in enumerate(["North Road", "South Road"])
        ]
        cars = [r for r in self.routes("Kannur", "Thalassery") if r["mode"] == "Car"]
        self.assertEqual(len(cars), 2)
        self.assertNotEqual(cars[0]["road"], cars[1]["road"])

    def test_saved_indices_and_missing_data(self):
        examples = self.client.get("/api/optimisation-places").json()["road_examples"]
        self.assertTrue(examples)
        self.assertEqual(
            set(next(iter(examples.values()))[0]["indices"]),
            {"road", "surface", "terrain"},
        )
        self.assertEqual(self.routes("Unknown point", "Iritty"), [])
