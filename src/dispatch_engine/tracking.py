"""Opt-in, latest-position-only tracking for active driver assignments."""

from time import time

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import BigInteger, Float, ForeignKey, String, delete, select
from sqlalchemy.orm import Mapped, mapped_column

from .depot import Depot, require, user
from .storage import Base, Session

router = APIRouter()
FRESH_SECONDS = 120
VISIBLE_SECONDS = 600
RETENTION_SECONDS = 3600


class Position(Base):
    __tablename__ = "driver_positions"
    depot: Mapped[str] = mapped_column(ForeignKey("depots.id"), primary_key=True)
    driver: Mapped[str] = mapped_column(String(32), primary_key=True)
    lat: Mapped[float] = mapped_column(Float)
    lon: Mapped[float] = mapped_column(Float)
    accuracy: Mapped[float] = mapped_column(Float)
    received: Mapped[int] = mapped_column(BigInteger)


class Location(BaseModel):
    lat: float = Field(ge=-90, le=90, allow_inf_nan=False)
    lon: float = Field(ge=-180, le=180, allow_inf_nan=False)
    accuracy: float = Field(ge=0, le=10000, allow_inf_nan=False)


def has_work(depot, name):
    return any(
        o.get("driver") == name and o["state"] in ("assigned", "absent", "returning")
        for o in depot.orders
    )


def purge(s, stamp):
    s.execute(delete(Position).where(Position.received < stamp - RETENTION_SECONDS))


@router.post("/v1/depot/location", status_code=204)
def report(body: Location, a=Depends(user)):
    require(a, "driver")
    stamp = int(time())
    with Session.begin() as s:
        depot = s.get(Depot, a.depot, with_for_update=True)
        if not has_work(depot, a.name):
            raise HTTPException(409, "No active delivery assignment")
        row = s.get(Position, (a.depot, a.name))
        if row and stamp - row.received < 5:
            return Response(status_code=204)
        if not row:
            row = Position(depot=a.depot, driver=a.name)
            s.add(row)
        row.lat, row.lon, row.accuracy, row.received = body.lat, body.lon, body.accuracy, stamp
        purge(s, stamp)
    return Response(status_code=204)


@router.delete("/v1/depot/location", status_code=204)
def stop(a=Depends(user)):
    require(a, "driver")
    with Session.begin() as s:
        s.get(Depot, a.depot, with_for_update=True)
        s.execute(delete(Position).where(Position.depot == a.depot, Position.driver == a.name))
    return Response(status_code=204)


def positions(s, depot_id):
    stamp = int(time())
    rows = s.scalars(
        select(Position).where(
            Position.depot == depot_id, Position.received >= stamp - VISIBLE_SECONDS
        )
    ).all()
    return [
        dict(
            driver=r.driver,
            lat=r.lat,
            lon=r.lon,
            accuracy=r.accuracy,
            received=r.received,
            stale=stamp - r.received > FRESH_SECONDS,
        )
        for r in rows
    ]


if __name__ == "__main__":
    with Session.begin() as s:
        purge(s, int(time()))
    print("Expired driver positions removed")
