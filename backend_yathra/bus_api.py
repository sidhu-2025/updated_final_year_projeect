from datetime import datetime

from fastapi import APIRouter, HTTPException

from .bus_planner import search
from .bus_timetable import timetable

router = APIRouter(prefix="/api")


@router.get("/bus-stops")
def bus_stops():
    with timetable() as db:
        return [
            dict(row)
            for row in db.execute("SELECT id,label FROM bus_stops ORDER BY label")
        ]


@router.get("/bus-journeys")
def bus_journeys(from_stop_id: int, to_stop_id: int, depart_at: datetime):
    with timetable() as db:
        db.execute("BEGIN")
        try:
            return search(db, from_stop_id, to_stop_id, depart_at)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
