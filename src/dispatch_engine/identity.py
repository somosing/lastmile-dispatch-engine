"""Organisation accounts and revocable, time-limited bearer sessions."""

from hashlib import scrypt, sha256
from hmac import compare_digest
from secrets import token_bytes, token_urlsafe
from time import time
from uuid import uuid4
import re

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlalchemy import BigInteger, Boolean, ForeignKey, Integer, String, delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, mapped_column

from .storage import Base, Session
from .order_store import has_open_stops

router = APIRouter()
ROLES = ("dispatch", "warehouse", "care", "driver", "customer")
SESSION_SECONDS = 8 * 3600
IDLE_SECONDS = 30 * 60


class Organisation(Base):
    __tablename__ = "organisations"
    depot: Mapped[str] = mapped_column(ForeignKey("depots.id"), primary_key=True)
    name: Mapped[str] = mapped_column(String(100))


class Identity(Base):
    __tablename__ = "identities"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    depot: Mapped[str] = mapped_column(ForeignKey("organisations.depot"), index=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    name: Mapped[str] = mapped_column(String(32))
    role: Mapped[str] = mapped_column(String(16))
    admin: Mapped[bool] = mapped_column(Boolean, default=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    password_hash: Mapped[str] = mapped_column(String(200))
    failures: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[int] = mapped_column(BigInteger, default=0)


class LoginSession(Base):
    __tablename__ = "identity_sessions"
    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    identity: Mapped[str] = mapped_column(ForeignKey("identities.id"), index=True)
    expires: Mapped[int] = mapped_column(BigInteger)
    seen: Mapped[int] = mapped_column(BigInteger)


class IdentityEvent(Base):
    __tablename__ = "identity_events"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    depot: Mapped[str] = mapped_column(ForeignKey("organisations.depot"), index=True)
    actor: Mapped[str] = mapped_column(String(36))
    target: Mapped[str] = mapped_column(String(36))
    action: Mapped[str] = mapped_column(String(32))
    at: Mapped[int] = mapped_column(BigInteger)


def token_digest(value):
    return sha256(value.encode()).hexdigest()


def derive(password, salt):
    return scrypt(password.encode(), salt=salt, n=2**17, r=8, p=1, maxmem=256 * 1024**2)


def hash_password(password):
    if not 12 <= len(password) <= 128:
        raise ValueError("Password must contain 12–128 characters")
    salt = token_bytes(16)
    return salt.hex() + ":" + derive(password, salt).hex()


def verify(password, encoded):
    salt, expected = encoded.split(":")
    return compare_digest(derive(password, bytes.fromhex(salt)).hex(), expected)


def email_address(value):
    value = value.strip().lower()
    if len(value) > 254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
        raise ValueError("Enter a valid email address")
    return value


def audit(s, actor, target, action):
    s.add(
        IdentityEvent(
            id=str(uuid4()),
            depot=actor.depot,
            actor=actor.id,
            target=target.id,
            action=action,
            at=int(time()),
        )
    )


def create_organisation(name, email, password, stock=180):
    from .depot import Depot

    name = name.strip()
    if not 1 <= len(name) <= 100 or not 0 <= stock <= 100000:
        raise ValueError("Provide an organisation name and valid stock")
    email, password_hash = email_address(email), hash_password(password)
    try:
        with Session.begin() as s:
            d = Depot(id=str(uuid4()), stock=stock)
            s.add(d)
            s.flush()
            s.add(Organisation(depot=d.id, name=name))
            s.flush()
            a = Identity(
                id=str(uuid4()),
                depot=d.id,
                email=email,
                name="dispatch-1",
                role="dispatch",
                admin=True,
                active=True,
                password_hash=password_hash,
            )
            s.add(a)
            s.flush()
            audit(s, a, a, "organisation_created")
            return d.id
    except IntegrityError as exc:
        raise ValueError("Email already registered") from exc


def session_identity(s, token):
    row = s.get(LoginSession, token_digest(token))
    stamp = int(time())
    if not row or row.expires <= stamp or row.seen + IDLE_SECONDS <= stamp:
        return None
    a = s.get(Identity, row.identity)
    if not a or not a.active:
        return None
    # Limit writes during the dashboard's frequent refreshes.
    if stamp - row.seen >= 60:
        row.seen = stamp
    return a


def principal(auth=Depends(HTTPBearer())):
    from .depot import user

    return user(auth)


def manager(a):
    if not isinstance(a, Identity) or not a.admin:
        raise HTTPException(403, "Organisation administrator required")


def public(a):
    return dict(id=a.id, email=a.email, name=a.name, role=a.role, admin=a.admin, active=a.active)


class Login(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(min_length=1, max_length=128)


@router.post("/v1/auth/login")
def login(body: Login, response: Response):
    response.headers["Cache-Control"] = "no-store"
    try:
        email = email_address(body.email)
    except ValueError:
        email = ""
    result = None
    with Session.begin() as s:
        a = s.scalar(select(Identity).where(Identity.email == email).with_for_update())
        stamp = int(time())
        if a and a.active and a.locked_until <= stamp:
            if verify(body.password, a.password_hash):
                a.failures, a.locked_until = 0, 0
                token = "lm_" + token_urlsafe(32)
                s.add(
                    LoginSession(
                        digest=token_digest(token),
                        identity=a.id,
                        expires=stamp + SESSION_SECONDS,
                        seen=stamp,
                    )
                )
                result = dict(token=token, role=a.role, admin=a.admin, name=a.name)
            else:
                a.failures += 1
                if a.failures >= 5:
                    a.failures, a.locked_until = 0, stamp + 60
        elif not a:
            # Match the password hashing work for unknown addresses.
            derive(body.password, bytes(16))
    if result is None:
        raise HTTPException(401, "Invalid email or password")
    return result


@router.post("/v1/auth/logout", status_code=204)
def logout(auth: HTTPAuthorizationCredentials = Depends(HTTPBearer())):
    with Session.begin() as s:
        s.execute(delete(LoginSession).where(LoginSession.digest == token_digest(auth.credentials)))


@router.get("/v1/auth/me")
def me(a=Depends(principal)):
    info = dict(name=a.name, role=a.role, admin=isinstance(a, Identity) and a.admin)
    if a.role == "driver":
        info["queue_scope"] = token_digest(f"{a.depot}/{getattr(a, 'id', a.name)}")
    return info


@router.post("/v1/auth/logout-all", status_code=204)
def logout_all(a=Depends(principal)):
    if not isinstance(a, Identity):
        raise HTTPException(403, "Organisation account required")
    with Session.begin() as s:
        actor = s.get(Identity, a.id, with_for_update=True)
        s.execute(delete(LoginSession).where(LoginSession.identity == actor.id))
        audit(s, actor, actor, "logout_all")


@router.get("/v1/organisation/members")
def members(a=Depends(principal)):
    manager(a)
    with Session() as s:
        return [
            public(x)
            for x in s.scalars(
                select(Identity).where(Identity.depot == a.depot).order_by(Identity.name)
            )
        ]


class MemberCreate(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(min_length=12, max_length=128)
    role: str


@router.post("/v1/organisation/members", status_code=201)
def create_member(body: MemberCreate, a=Depends(principal)):
    from .depot import Depot, Account

    manager(a)
    if body.role not in ROLES:
        raise HTTPException(422, "Unknown role")
    try:
        email = email_address(body.email)
        password_hash = hash_password(body.password)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    try:
        with Session.begin() as s:
            s.get(Depot, a.depot, with_for_update=True)
            existing = s.scalars(
                select(Identity).where(Identity.depot == a.depot, Identity.role == body.role)
            ).all()
            legacy = s.scalars(
                select(Account).where(Account.depot == a.depot, Account.role == body.role)
            ).all()
            names = [x.name for x in [*existing, *legacy]]
            if body.role == "driver" and sum(x.active for x in existing) + len(legacy) >= 6:
                raise HTTPException(409, "This depot supports up to six active drivers")
            number = max((int(n.split("-")[-1]) for n in names), default=0) + 1
            member = Identity(
                id=str(uuid4()),
                depot=a.depot,
                email=email,
                name=f"{body.role}-{number}",
                role=body.role,
                admin=False,
                active=True,
                password_hash=password_hash,
            )
            s.add(member)
            s.flush()
            audit(s, a, member, "member_created")
            return public(member)
    except IntegrityError as exc:
        raise HTTPException(409, "Email already registered") from exc


class MemberStatus(BaseModel):
    active: bool


@router.post("/v1/organisation/members/{member_id}/status")
def set_status(member_id: str, body: MemberStatus, a=Depends(principal)):
    from .depot import Depot

    manager(a)
    with Session.begin() as s:
        d = s.get(Depot, a.depot, with_for_update=True)
        member = s.get(Identity, member_id, with_for_update=True)
        if not member or member.depot != a.depot:
            raise HTTPException(404, "Member unavailable")
        if member.id == a.id:
            raise HTTPException(409, "Cannot disable your own account")
        if not body.active and member.role == "driver" and has_open_stops(d, member.name):
            raise HTTPException(409, "Resolve the driver's open stops first")
        if body.active and not member.active and member.role == "driver":
            drivers = active_drivers(s, a.depot)
            if len(drivers) >= 6:
                raise HTTPException(409, "This depot supports up to six active drivers")
        member.active = body.active
        s.execute(delete(LoginSession).where(LoginSession.identity == member.id))
        audit(s, a, member, "member_enabled" if body.active else "member_disabled")
        return public(member)


class PasswordChange(BaseModel):
    password: str = Field(min_length=12, max_length=128)


@router.post("/v1/organisation/members/{member_id}/password", status_code=204)
def reset_password(member_id: str, body: PasswordChange, a=Depends(principal)):
    manager(a)
    if member_id == a.id:
        raise HTTPException(409, "Use the personal password change endpoint")
    encoded = hash_password(body.password)
    with Session.begin() as s:
        member = s.get(Identity, member_id, with_for_update=True)
        if not member or member.depot != a.depot:
            raise HTTPException(404, "Member unavailable")
        member.password_hash = encoded
        member.failures, member.locked_until = 0, 0
        s.execute(delete(LoginSession).where(LoginSession.identity == member.id))
        audit(s, a, member, "password_reset")


class OwnPassword(PasswordChange):
    current: str = Field(min_length=1, max_length=128)


@router.post("/v1/auth/password", status_code=204)
def change_password(body: OwnPassword, a=Depends(principal)):
    if not isinstance(a, Identity):
        raise HTTPException(403, "Individual account required")
    with Session.begin() as s:
        member = s.get(Identity, a.id, with_for_update=True)
        if not member.active or not verify(body.current, member.password_hash):
            raise HTTPException(401, "Current password is incorrect")
        member.password_hash = hash_password(body.password)
        s.execute(delete(LoginSession).where(LoginSession.identity == member.id))
        audit(s, member, member, "password_changed")


def active_drivers(s, depot_id):
    from .depot import Account

    legacy = s.scalars(
        select(Account.name).where(Account.depot == depot_id, Account.role == "driver")
    ).all()
    managed = s.scalars(
        select(Identity.name).where(
            Identity.depot == depot_id, Identity.role == "driver", Identity.active.is_(True)
        )
    ).all()
    return sorted([*legacy, *managed], key=lambda n: int(n.split("-")[-1]))
