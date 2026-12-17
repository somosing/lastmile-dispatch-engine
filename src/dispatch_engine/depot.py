"""Local role-based depot demo. Only synthetic stops, no personal data."""

from datetime import datetime, timedelta
from hashlib import sha256
from importlib.resources import files
from secrets import token_urlsafe
from typing import Literal
from uuid import uuid4, UUID
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.security import HTTPBearer
from sqlalchemy import ForeignKey, JSON, String
from sqlalchemy.orm import Mapped, mapped_column
from pydantic import Field
from .storage import Base, Session, now
from .delivery import Input
from .fleet import plan
from .day import replay

router = APIRouter()
STOPS = [(51.965, 7.636), (51.973, 7.65), (51.957, 7.666), (51.948, 7.619), (51.953, 7.64)]


class Depot(Base):
    __tablename__ = "depots"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    stock: Mapped[int]
    orders: Mapped[list] = mapped_column(JSON)


class Account(Base):
    __tablename__ = "depot_accounts"
    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    depot: Mapped[str] = mapped_column(ForeignKey("depots.id"))
    role: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(String(32))


def digest(key):
    return sha256(key.encode()).hexdigest()


def provision():
    keys = {}
    with Session.begin() as s:
        d = Depot(id=str(uuid4()), stock=180, orders=[])
        s.add(d)
        s.flush()
        for role, n in [
            ("dispatch", 1),
            ("warehouse", 1),
            ("care", 1),
            ("driver", 3),
            ("customer", 4),
        ]:
            for i in range(n):
                name = f"{role}-{i + 1}"
                key = keys[name] = token_urlsafe(32)
                s.add(Account(digest=digest(key), depot=d.id, role=role, name=name))
    return keys


def user(auth=Depends(HTTPBearer())):
    with Session() as s:
        a = s.get(Account, digest(auth.credentials))
        if not a:
            raise HTTPException(401, "Invalid depot key")
        return a


def require(a, role):
    if a.role != role:
        raise HTTPException(403, "Action unavailable for this role")


def visible(o, a):
    if a.role == "customer":
        return o["customer"] == a.name
    if a.role == "driver":
        return o.get("driver") == a.name
    return True


def record(o, state, a, stamp):
    o.update(state=state, version=o["version"] + 1)
    o["events"] = [*o["events"], dict(state=state, actor=a.name, at=stamp.isoformat())]


def view(d, a):
    orders = []
    for o in d.orders:
        if not visible(o, a):
            continue
        row = {k: v for k, v in o.items() if k not in ("key", "customer")}
        if a.role == "customer":
            row.pop("driver", None)
            row["events"] = [dict(state=e["state"], at=e["at"]) for e in o["events"]]
        orders.append(row)
    return dict(
        name=a.name,
        role=a.role,
        orders=orders,
        stock=d.stock if a.role in ("warehouse", "dispatch") else None,
    )


@router.get("/console", response_class=HTMLResponse)
def page():
    return files("dispatch_engine").joinpath("console.html").read_text()


@router.get("/v1/depot")
def board(a=Depends(user)):
    with Session() as s:
        return view(s.get(Depot, a.depot), a)


class Basket(Input):
    key: UUID
    crates: int = Field(ge=1, le=12)
    stop: int = Field(ge=1, le=5)


@router.post("/v1/depot/orders")
def order(body: Basket, a=Depends(user)):
    require(a, "customer")
    with Session.begin() as s:
        d = s.get(Depot, a.depot, with_for_update=True)
        for o in d.orders:
            if o["customer"] == a.name and o["key"] == str(body.key):
                if (o["crates"], o["stop"]) != (body.crates, body.stop):
                    raise HTTPException(409, "Order key reused")
                return view(d, a)
        if d.stock < body.crates:
            raise HTTPException(409, "Insufficient crates")
        stamp = now()
        o = dict(
            ref=f"MS-{len(d.orders) + 1001}",
            key=str(body.key),
            customer=a.name,
            stop=body.stop,
            crates=body.crates,
            due=(stamp + timedelta(hours=2)).isoformat(),
            version=0,
            events=[],
        )
        record(o, "accepted", a, stamp)
        d.orders = [*d.orders, o]
        d.stock -= body.crates
        return view(d, a)


class Change(Input):
    version: int
    action: Literal["pick", "pack", "deliver", "absent", "retry", "cancel"]


TRANSITIONS = {
    "pick": ("warehouse", "accepted", "picking"),
    "pack": ("warehouse", "picking", "packed"),
    "deliver": ("driver", "assigned", "delivered"),
    "absent": ("driver", "assigned", "absent"),
    "retry": ("care", "absent", "assigned"),
    "cancel": ("customer", "accepted", "cancelled"),
}


@router.post("/v1/depot/orders/{ref}")
def change(ref: str, body: Change, a=Depends(user)):
    role, expected, state = TRANSITIONS[body.action]
    require(a, role)
    with Session.begin() as s:
        d = s.get(Depot, a.depot, with_for_update=True)
        rows = [dict(o) for o in d.orders]
        o = next((x for x in rows if x["ref"] == ref and visible(x, a)), None)
        if not o:
            raise HTTPException(404, "Order unavailable")
        if o["version"] != body.version or o["state"] != expected:
            raise HTTPException(409, "Order changed. Refresh.")
        if state == "cancelled":
            d.stock += o["crates"]
        record(o, state, a, now())
        d.orders = rows
        return view(d, a)


@router.post("/v1/depot/dispatch")
def assign(a=Depends(user)):
    require(a, "dispatch")
    with Session.begin() as s:
        d = s.get(Depot, a.depot, with_for_update=True)
        stamp = now()
        rows = {o["ref"]: dict(o) for o in d.orders}
        jobs = []
        for o in rows.values():
            if o["state"] == "packed":
                lat, lon = STOPS[o["stop"] - 1]
                jobs.append(
                    dict(
                        ref=o["ref"],
                        lat=lat,
                        lon=lon,
                        crates=o["crates"],
                        decision="accepted",
                        pick=dict(end=0),
                        due=int((datetime.fromisoformat(o["due"]) - stamp).total_seconds()),
                    )
                )
        busy = {o["driver"] for o in rows.values() if o["state"] in ("assigned", "absent")}
        free = [f"driver-{i}" for i in range(1, 4) if f"driver-{i}" not in busy]
        if not free or not jobs:
            raise HTTPException(409, "Need a free driver and packed orders")
        config = dict(vans=len(free), bays=2, shift_end=10800, load_setup=60, load_rate=45)
        result = plan([j for j in jobs if j["due"] > 0][:30], 0, config, [])
        if not result["routes"]:
            raise HTTPException(409, "No feasible route. Check the original deadlines.")
        for route in result["routes"]:
            for i, stop in enumerate(route["stops"], 1):
                o = rows[stop["ref"]]
                o.update(
                    driver=free[route["van"]],
                    position=i,
                    eta=(stamp + timedelta(seconds=stop["arrival"])).isoformat(),
                )
                record(o, "assigned", a, stamp)
        d.orders = list(rows.values())
        return view(d, a)


@router.get("/v1/depot/day")
def day(seed: int = 42, vans: int = 3, a=Depends(user)):
    require(a, "dispatch")
    if not 1 <= vans <= 6:
        raise HTTPException(422, "Choose 1–6 vans")
    return [replay(seed, p, vans=vans) for p in ("sequential", "adaptive")]
