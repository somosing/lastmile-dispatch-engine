import os
from datetime import datetime, timezone
from sqlalchemy import DateTime, Integer, String, JSON, Text, create_engine, Index
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

class Base(DeclarativeBase): pass

def now(): return datetime.now(timezone.utc)

class Batch(Base):
    __tablename__='dispatch_batches'
    id: Mapped[str]=mapped_column(String(36),primary_key=True)
    key: Mapped[str]=mapped_column(String(128),unique=True,nullable=False)
    fingerprint: Mapped[str]=mapped_column(String(64),nullable=False)
    correlation_id: Mapped[str]=mapped_column(String(64),nullable=False)
    traceparent: Mapped[str|None]=mapped_column(String(128),nullable=True)
    status: Mapped[str]=mapped_column(String(16),nullable=False,default='QUEUED')
    payload: Mapped[dict]=mapped_column(JSON,nullable=False)
    result: Mapped[dict|None]=mapped_column(JSON,nullable=True)
    error: Mapped[str|None]=mapped_column(Text,nullable=True)
    attempts: Mapped[int]=mapped_column(Integer,default=0,nullable=False)
    token: Mapped[str|None]=mapped_column(String(36),nullable=True)
    lease_until: Mapped[datetime|None]=mapped_column(DateTime(timezone=True),nullable=True)
    next_publish: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now,nullable=False)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now,nullable=False)
    updated_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now,onupdate=now,nullable=False)
    __table_args__=(Index('ix_dispatch_pending','status','next_publish'),)

engine=create_engine(os.getenv('DATABASE_URL','postgresql+psycopg://dispatch:dispatch@localhost:5432/dispatch'),pool_pre_ping=True)
Session=sessionmaker(engine,expire_on_commit=False)
