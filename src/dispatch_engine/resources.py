"""Per-depot, versioned fleet and address directory."""

from datetime import datetime, timedelta
from math import floor
from fastapi import APIRouter, Depends, HTTPException
from pydantic import AwareDatetime, Field
from typing import Annotated
from sqlalchemy import JSON, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column
from . import depot, identity
from .delivery import Input
from .storage import Base
from .order_store import read_orders

router = APIRouter()


class Rules(Base):
    __tablename__ = "depot_rules"
    depot: Mapped[str] = mapped_column(ForeignKey("depots.id"), primary_key=True)
    settings: Mapped[dict] = mapped_column(JSON)


class Shift(Input):
    driver: str = Field(pattern=r"^driver-[1-9][0-9]*$")
    vehicle: str = Field(pattern=r"^[A-Z0-9][A-Z0-9-]{0,19}$")
    slots: int = Field(ge=1, le=20, strict=True)
    payload_kg: int = Field(ge=1, le=3500, strict=True)
    start: AwareDatetime
    end: AwareDatetime


class Address(Input):
    postcode: str = Field(pattern=r"^[0-9]{5}$")
    street: str = Field(min_length=4, max_length=120, pattern=r"[0-9]")
    lat: float = Field(ge=51.8, le=52.1)
    lon: float = Field(ge=7.4, le=7.9)


Rate = Annotated[int, Field(ge=0, le=10000, strict=True)]


class Billing(Input):
    issuer: str = Field(min_length=5, max_length=250)
    tax_id: str = Field(min_length=3, max_length=60)
    rates: dict[Annotated[str, Field(pattern=r"^[A-Z0-9_-]{1,32}$")], Rate] = Field(
        min_length=1, max_length=5000
    )
    deposit_rate: Rate


class Settings(Input):
    billing: Billing | None = None
    version: int = Field(ge=0)
    scheduled: bool
    strict: bool
    shifts: list[Shift] = Field(max_length=100)
    addresses: list[Address] = Field(max_length=5000)


def address_key(zipcode, street):
    return zipcode, " ".join(street.casefold().split())


def settings(s, d):
    row = s.get(Rules, d.id)
    return (
        row.settings
        if row
        else dict(version=0, scheduled=False, strict=False, shifts=[], addresses=[])
    )


def locate(s, d, body):
    cfg = settings(s, d)
    key = address_key(body.postcode, body.street)
    bill = cfg.get("billing")
    info = {}
    if bill:
        if any(i.sku not in bill["rates"] for i in body.items):
            raise HTTPException(409, "Steuersatz fehlt. Bitte Kundenservice kontaktieren.")
        info["billing"] = dict(bill, rates={i.sku: bill["rates"][i.sku] for i in body.items})
    for r in cfg["addresses"]:
        if key == address_key(r["postcode"], r["street"]):
            return dict(**info, point=[r["lat"], r["lon"]])
    if cfg["strict"]:
        raise HTTPException(422, "Adresse außerhalb des freigegebenen Liefergebiets")
    return info


@router.get("/v1/organisation/resources")
def get_resources(a=Depends(depot.user)):
    identity.manager(a)
    with depot.Session() as s:
        return settings(s, s.get(depot.Depot, a.depot))


@router.post("/v1/organisation/resources")
def save_resources(body: Settings, a=Depends(depot.user)):
    from .grocery import ZONES

    identity.manager(a)
    with depot.Session.begin() as s:
        d = s.get(depot.Depot, a.depot, with_for_update=True)
        old = settings(s, d)
        if old["version"] != body.version:
            raise HTTPException(409, "Settings changed. Reload first.")
        cfg = body.model_dump(mode="json")
        if (
            (cfg["shifts"], cfg["scheduled"]) != (old["shifts"], old["scheduled"])
            and read_orders(d, active=True)
            and not (
                old["scheduled"]
                and cfg["scheduled"]
                and all(x in cfg["shifts"] for x in old["shifts"])
            )
        ):
            raise HTTPException(409, "Only additional shifts can be booked during active orders")
        drivers = identity.active_drivers(s, d.id)
        for i, x in enumerate(body.shifts):
            if x.driver not in drivers or not timedelta(0) < x.end - x.start <= timedelta(hours=24):
                raise HTTPException(422, "Use an active driver and a shift of up to 24 hours")
            for y in body.shifts[:i]:
                if (
                    (x.driver == y.driver or x.vehicle == y.vehicle)
                    and x.start < y.end
                    and y.start < x.end
                ):
                    raise HTTPException(409, "Driver or vehicle double-booked")
        if any(x.postcode not in ZONES for x in body.addresses) or len(
            {address_key(x.postcode, x.street) for x in body.addresses}
        ) != len(body.addresses):
            raise HTTPException(422, "Duplicate address or unsupported postcode")
        cfg.update(version=body.version + 1)
        s.merge(Rules(depot=d.id, settings=cfg))
        return cfg


def available(s, d, orders, stamp):
    drivers = identity.active_drivers(s, d.id)
    from .settlement import outstanding

    pending = outstanding(s, d.id)
    busy = {x.get("driver") for x in orders} | {r[0] for r in pending}
    vehicles = {x.get("vehicle") for x in orders} | {r[1] for r in pending}
    cfg = settings(s, d)
    if not cfg["scheduled"]:
        return [
            dict(driver=name, slots=20, payload_kg=400, seconds=10800)
            for name in drivers
            if name not in busy
        ]
    result = []
    for shift in cfg["shifts"]:
        x = Shift.model_validate(shift)
        if (
            x.driver in drivers
            and x.driver not in busy
            and x.vehicle not in vehicles
            and x.start <= stamp < x.end
        ):
            result.append(dict(shift, seconds=floor((x.end - stamp).total_seconds())))
    return result


def within_shift(o, returned):
    return not o.get("shift_end") or returned <= datetime.fromisoformat(o["shift_end"])


def origin_for(s, d, driver, stamp, fallback):
    from .tracking import Position, FRESH_SECONDS

    p = s.get(Position, (d.id, driver))
    if (
        p
        and p.accuracy <= 100
        and 0 <= stamp.timestamp() - p.received <= FRESH_SECONDS
        and 51.8 <= p.lat <= 52.1
        and 7.4 <= p.lon <= 7.9
    ):
        return (p.lat, p.lon)
    return fallback
