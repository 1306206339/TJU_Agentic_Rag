import hashlib
import secrets
import time
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from fastapi.responses import HTMLResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pwdlib import PasswordHash
from pydantic import BaseModel, Field
from sqlalchemy import delete, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased, defer

from app.agent.answering import build_answer
from app.core.config import get_settings
from app.core.database import get_db
from app.market.extract import extract
from app.market.models import Login, Member, Pack, Purchase

DB = Annotated[Session, Depends(get_db)]
passwords = PasswordHash.recommended()


def no_cache(response: Response):
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(prefix="/market", tags=["market"], dependencies=[Depends(no_cache)])


@router.get("", response_class=HTMLResponse)
def page():
    return Path(__file__).with_name("market.html").read_text(encoding="utf-8")


class Credentials(BaseModel):
    name: str = Field(pattern=r"^[\w-]{2,32}$")
    password: str = Field(min_length=8, max_length=128)


def new_login(db: Session, member: Member):
    token = secrets.token_urlsafe(32)
    db.add(
        Login(
            digest=hashlib.sha256(token.encode()).hexdigest(),
            member_id=member.id,
            expires=int(time.time()) + 86400,
        )
    )
    db.commit()
    return {"token": token}


@router.post("/register", status_code=201)
def register(payload: Credentials, db: DB):
    member = Member(name=payload.name, password_hash=passwords.hash(payload.password))
    db.add(member)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "用户名已存在") from exc
    return new_login(db, member)


@router.post("/login")
def login(payload: Credentials, db: DB):
    member = db.scalar(select(Member).where(Member.name == payload.name))
    if not member or not passwords.verify(payload.password, member.password_hash):
        raise HTTPException(401, "用户名或密码错误")
    return new_login(db, member)


def session_digest(auth: Annotated[HTTPAuthorizationCredentials, Depends(HTTPBearer())]):
    return hashlib.sha256(auth.credentials.encode()).hexdigest()


Digest = Annotated[str, Depends(session_digest)]


def current_user(db: DB, digest: Digest):
    session = db.get(Login, digest)
    if not session or session.expires <= time.time():
        raise HTTPException(401, "登录已过期，请重新登录")
    return session.member_id


User = Annotated[str, Depends(current_user)]


@router.post("/logout")
def logout(db: DB, digest: Digest):
    db.execute(delete(Login).where(Login.digest == digest))
    db.commit()
    return {"ok": True}


@router.get("/catalog")
def catalog(db: DB, user: User):
    me = db.get(Member, user)
    buyer = aliased(Member)
    orders = db.execute(
        select(Purchase, Pack.title, buyer.name, Member.name)
        .join(Pack, Pack.id == Purchase.pack_id)
        .join(buyer, buyer.id == Purchase.buyer)
        .join(Member, Member.id == Pack.author)
        .where(or_(Purchase.buyer == user, Pack.author == user))
        .order_by(Purchase.created.desc())
    ).all()
    owned = {order.pack_id for order, *_ in orders if order.buyer == user}
    rows = db.execute(
        select(Pack, Member.name)
        .options(defer(Pack.facts))
        .join(Member, Member.id == Pack.author)
        .where(or_(Pack.listed, Pack.author == user, Pack.id.in_(owned)))
        .order_by(Pack.created.desc())
    )
    return {
        "me": {"id": user, "name": me.name, "credits": me.credits},
        "ai_available": bool(get_settings().openai_api_key),
        "packs": [
            {
                "id": p.id,
                "title": p.title,
                "description": p.description,
                "author": name,
                "mine": p.author == user,
                "owned": p.id in owned,
                "price": p.price,
                "count": p.count,
                "listed": p.listed,
                "version": p.version,
                "method": p.method,
            }
            for p, name in rows
        ],
        "orders": [
            {
                "id": order.id,
                "pack_id": order.pack_id,
                "title": title,
                "buyer": who,
                "seller": seller,
                "sale": order.buyer != user,
                "amount": order.amount,
                "created": order.created,
            }
            for order, title, who, seller in orders
        ],
    }


def require_pack(db: Session, pack_id: str, user: str, *, author_only=False) -> Pack:
    p = db.get(Pack, pack_id)
    if not p:
        raise HTTPException(404, "记忆包不存在")
    if p.author != user and (
        author_only
        or not db.scalar(
            select(Purchase.id).where(Purchase.buyer == user, Purchase.pack_id == pack_id)
        )
    ):
        raise HTTPException(403, "没有该记忆包的授权")
    return p


@router.post("/packs", status_code=201)
def upload(
    db: DB,
    user: User,
    file: Annotated[UploadFile, File()],
    title: str = Form(max_length=80),
    description: str = Form(max_length=400),
    price: int = Form(ge=0, le=10000),
    ai: bool = Form(False),
):
    if not title.strip() or not description.strip():
        raise HTTPException(422, "请填写商品名称和简介")
    db.commit()
    cards = extract(file, ai)
    pack = Pack(
        author=user,
        title=title.strip(),
        description=description.strip(),
        price=price,
        facts=cards,
        count=len(cards),
        method="ai" if ai else "text",
    )
    db.add(pack)
    db.commit()
    return {"id": pack.id, "count": pack.count}


@router.get("/packs/{pack_id}")
def download(pack_id: str, db: DB, user: User):
    p = require_pack(db, pack_id, user)
    return {"id": p.id, "version": p.version, "facts": p.facts, "title": p.title}


@router.delete("/packs/{pack_id}")
def discard(pack_id: str, version: int, db: DB, user: User):
    require_pack(db, pack_id, user, author_only=True)
    result = db.execute(
        delete(Pack)
        .where(
            Pack.id == pack_id,
            Pack.version == version,
            Pack.listed.is_(False),
            ~select(Purchase.id).where(Purchase.pack_id == pack_id).exists(),
        )
        .execution_options(synchronize_session=False)
    )
    if not result.rowcount:
        raise HTTPException(409, "仅能删除未售出且已下架的当前版本")
    db.commit()
    return {"ok": True}


class Listing(BaseModel):
    listed: bool
    version: int


@router.put("/packs/{pack_id}/listing")
def listing(pack_id: str, payload: Listing, db: DB, user: User):
    require_pack(db, pack_id, user, author_only=True)
    result = db.execute(
        update(Pack)
        .where(Pack.id == pack_id, Pack.version == payload.version)
        .values(listed=payload.listed)
    )
    if not result.rowcount:
        raise HTTPException(409, "版本已变化，请刷新后重试")
    db.commit()
    return {"ok": True}


@router.put("/packs/{pack_id}")
def replace(
    pack_id: str,
    db: DB,
    user: User,
    file: Annotated[UploadFile, File()],
    version: int = Form(),
    ai: bool = Form(False),
):
    require_pack(db, pack_id, user, author_only=True)
    db.commit()
    cards = extract(file, ai)
    result = db.execute(
        update(Pack)
        .where(Pack.id == pack_id, Pack.version == version)
        .values(
            facts=cards,
            count=len(cards),
            version=version + 1,
            method="ai" if ai else "text",
            listed=False,
        )
    )
    if not result.rowcount:
        raise HTTPException(409, "版本已变化，请刷新后重试")
    db.commit()
    return {"ok": True}


class Buy(BaseModel):
    version: int
    price: int


@router.post("/packs/{pack_id}/buy")
def buy(pack_id: str, payload: Buy, db: DB, user: User):
    # Lock the listing until the license and both balances have committed.
    product = db.execute(
        update(Pack)
        .where(
            Pack.id == pack_id,
            Pack.listed.is_(True),
            Pack.author != user,
            Pack.price == payload.price,
            Pack.version == payload.version,
        )
        .values(listed=True)
        .returning(Pack.author, Pack.price)
    ).first()
    if not product:
        db.rollback()
        raise HTTPException(409, "不可购买自己的商品，或商品信息已变化")
    order = Purchase(buyer=user, pack_id=pack_id, amount=product.price)
    db.add(order)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "已拥有该记忆包，请直接下载") from exc
    for member_id in sorted([user, product.author]):
        stmt = update(Member).where(Member.id == member_id)
        delta = product.price
        if member_id == user:
            stmt = stmt.where(Member.credits >= product.price)
            delta = -delta
        if not db.execute(stmt.values(credits=Member.credits + delta)).rowcount:
            db.rollback()
            raise HTTPException(409, "积分不足")
    db.commit()
    return {"order_id": order.id}


class Hit(BaseModel):
    pack_id: str = Field(pattern="^[a-f0-9]{32}$")
    version: int
    index: int = Field(ge=0)


class Question(BaseModel):
    query: str = Field(default="", max_length=1000)
    hits: list[Hit] = Field(max_length=5)
    ai: bool = False


@router.post("/ask")
def ask(payload: Question, db: DB, user: User):
    # Resolve client-selected references against licensed server content.
    # No snapshots, conversation history or audit payloads contain these facts.
    evidence = []
    for hit in payload.hits:
        p = require_pack(db, hit.pack_id, user)
        if hit.version != p.version or hit.index >= p.count:
            raise HTTPException(409, "记忆包已更新，请重新下载")
        card = p.facts[hit.index]
        evidence.append(
            {
                "doc_id": f"M{len(evidence) + 1}",
                "title": p.title,
                "source": f"v{p.version} · 第 {card['section']} 段",
                "snippet": card["text"],
                "score": 1.0,
            }
        )
    db.commit()
    if not evidence:
        return {"answer": "已启用的记忆包中没有找到相关依据。", "evidence": []}
    if payload.ai and not payload.query.strip():
        raise HTTPException(422, "请填写问题")
    if payload.ai and get_settings().openai_api_key:
        answer = build_answer(
            {
                "query": payload.query,
                "task_type": "memory",
                "evidence": evidence,
                "selected_evidence_ids": [e["doc_id"] for e in evidence],
            }
        )
    else:
        answer = "\n\n".join(f"[{e['doc_id']}] {e['snippet']}" for e in evidence[:3])
    return {"answer": answer, "evidence": evidence}
