from datetime import datetime
from uuid import uuid4

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def uid() -> str:
    return uuid4().hex


class Member(Base):
    __tablename__ = "market_members"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    name: Mapped[str] = mapped_column(String(32), unique=True)
    password_hash: Mapped[str] = mapped_column(String(256))
    credits: Mapped[int] = mapped_column(Integer, default=100)


class Login(Base):
    __tablename__ = "market_logins"

    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    member_id: Mapped[str] = mapped_column(ForeignKey(Member.id))
    expires: Mapped[int]


class Pack(Base):
    __tablename__ = "market_packs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    author: Mapped[str] = mapped_column(ForeignKey(Member.id), index=True)
    title: Mapped[str] = mapped_column(String(80))
    description: Mapped[str] = mapped_column(String(400))
    price: Mapped[int]
    facts: Mapped[list] = mapped_column(JSON)
    count: Mapped[int]
    method: Mapped[str] = mapped_column(String(12))
    version: Mapped[int] = mapped_column(default=1)
    listed: Mapped[bool] = mapped_column(Boolean, default=False)
    created: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class Purchase(Base):
    """A settled order is also the perpetual license, including future versions."""

    __tablename__ = "market_purchases"
    __table_args__ = (UniqueConstraint("buyer", "pack_id"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    buyer: Mapped[str] = mapped_column(ForeignKey(Member.id), index=True)
    pack_id: Mapped[str] = mapped_column(ForeignKey(Pack.id), index=True)
    amount: Mapped[int]
    created: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class PackTopic(Base):
    __tablename__ = "market_pack_topics"

    pack_id: Mapped[str] = mapped_column(ForeignKey(Pack.id, ondelete="CASCADE"), primary_key=True)
    category: Mapped[str] = mapped_column(String(24))


class Review(Base):
    __tablename__ = "market_reviews"

    order_id: Mapped[str] = mapped_column(ForeignKey(Purchase.id), primary_key=True)
    stars: Mapped[int]
    comment: Mapped[str] = mapped_column(String(240))
    version: Mapped[int]


class Sample(Base):
    """Only an excerpt explicitly approved by the author may be public."""

    __tablename__ = "market_samples"

    pack_id: Mapped[str] = mapped_column(ForeignKey(Pack.id, ondelete="CASCADE"), primary_key=True)
    version: Mapped[int]
    excerpt: Mapped[str] = mapped_column(String(120))


class Suspension(Base):
    __tablename__ = "market_suspensions"
    member_id: Mapped[str] = mapped_column(ForeignKey(Member.id), primary_key=True)


class Hold(Base):
    __tablename__ = "market_holds"
    pack_id: Mapped[str] = mapped_column(ForeignKey(Pack.id, ondelete="CASCADE"), primary_key=True)


class Report(Base):
    __tablename__ = "market_reports"
    pack_id: Mapped[str] = mapped_column(ForeignKey(Pack.id, ondelete="CASCADE"), primary_key=True)
    reporter: Mapped[str] = mapped_column(ForeignKey(Member.id), primary_key=True)
    reason: Mapped[str] = mapped_column(String(240))
