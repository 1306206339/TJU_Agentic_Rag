import hashlib
import re
import secrets
import time
from pathlib import Path
from typing import Annotated, Literal, get_args

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pwdlib import PasswordHash
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased, defer

from app.agent.answering import build_answer
from app.core.config import get_settings
from app.core.database import get_db
from app.market.extract import extract
from app.market.models import (
    Hold,
    Login,
    Member,
    Pack,
    PackTopic,
    Purchase,
    Report,
    Review,
    Sample,
    Suspension,
)
from app.planner.market import plan_sources

DB = Annotated[Session, Depends(get_db)]
passwords = PasswordHash.recommended()


def no_cache(response: Response):
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(prefix="/market", tags=["market"], dependencies=[Depends(no_cache)])


@router.get("", response_class=HTMLResponse)
def page():
    return Path(__file__).with_name("market.html").read_text(encoding="utf-8")


@router.get("/workspace.js", include_in_schema=False)
def workspace_script():
    return FileResponse(Path(__file__).with_name("workspace.js"), media_type="text/javascript")


@router.get("/study.js", include_in_schema=False)
def study_script():
    return FileResponse(Path(__file__).with_name("study.js"), media_type="text/javascript")


ASSETS = Path(__file__).resolve().parents[2] / "data/market_model"
MODEL_FILES = {
    "transformers.min.js",
    "ort-wasm-simd-threaded.jsep.mjs",
    "ort-wasm-simd-threaded.jsep.wasm",
    "model/config.json",
    "model/tokenizer.json",
    "model/tokenizer_config.json",
    "model/onnx/model_quantized.onnx",
}


@router.get("/semantic/{filename:path}", include_in_schema=False)
def model_file(filename: str):
    if filename == "worker.js":
        return FileResponse(Path(__file__).with_name("worker.js"), media_type="text/javascript")
    if filename not in MODEL_FILES or not (ASSETS / filename).is_file():
        raise HTTPException(404, "本地语义模型未安装")
    return FileResponse(ASSETS / filename, headers={"Cache-Control": "public, max-age=86400"})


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
    if db.get(Suspension, member.id):
        raise HTTPException(403, "账号已停用")
    return new_login(db, member)


def session_digest(auth: Annotated[HTTPAuthorizationCredentials, Depends(HTTPBearer())]):
    return hashlib.sha256(auth.credentials.encode()).hexdigest()


Digest = Annotated[str, Depends(session_digest)]


def current_user(db: DB, digest: Digest):
    session = db.get(Login, digest)
    if not session or session.expires <= time.time():
        raise HTTPException(401, "登录已过期，请重新登录")
    if db.get(Suspension, session.member_id):
        raise HTTPException(403, "账号已停用")
    return session.member_id


User = Annotated[str, Depends(current_user)]


@router.post("/logout")
def logout(db: DB, digest: Digest):
    db.execute(delete(Login).where(Login.digest == digest))
    db.commit()
    return {"ok": True}


Category = Literal["其他", "专业课程", "考试复习", "科研实践", "校园生活", "升学就业"]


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
    ratings = db.execute(
        select(Purchase.pack_id, func.count(Review.order_id), func.avg(Review.stars))
        .join(Review, Review.order_id == Purchase.id)
        .group_by(Purchase.pack_id)
    )
    scores = {
        pid: {"reviews": count, "rating": round(float(avg), 1)} for pid, count, avg in ratings
    }
    mine = {
        pid: {"stars": r.stars, "comment": r.comment}
        for pid, r in db.execute(
            select(Purchase.pack_id, Review)
            .join(Review, Review.order_id == Purchase.id)
            .where(Purchase.buyer == user)
        )
    }
    sold = dict(db.execute(select(Purchase.pack_id, func.count()).group_by(Purchase.pack_id)).all())
    held = set(db.scalars(select(Hold.pack_id)))
    rows = db.execute(
        select(Pack, Member.name, PackTopic.category, Sample.excerpt)
        .outerjoin(
            Sample,
            (Sample.pack_id == Pack.id) & (Sample.version == Pack.version) & Pack.listed.is_(True),
        )
        .outerjoin(PackTopic, PackTopic.pack_id == Pack.id)
        .options(defer(Pack.facts))
        .join(Member, Member.id == Pack.author)
        .where(or_(Pack.listed, Pack.author == user, Pack.id.in_(owned)))
        .order_by(Pack.created.desc())
    )
    return {
        "me": {
            "id": user,
            "name": me.name,
            "credits": me.credits,
            "admin": user == get_settings().market_admin_id,
        },
        "categories": get_args(Category),
        "ai_available": bool(get_settings().openai_api_key),
        "semantic_available": all((ASSETS / f).is_file() for f in MODEL_FILES),
        "packs": [
            {
                "id": p.id,
                "title": p.title,
                "description": p.description,
                "author": name,
                "mine": p.author == user,
                "sold": sold.get(p.id, 0),
                "held": p.id in held,
                "owned": p.id in owned,
                "price": p.price,
                "count": p.count,
                "listed": p.listed,
                "sample": excerpt,
                "version": p.version,
                "method": p.method,
                "category": category or "其他",
                "my_review": mine.get(p.id),
                **scores.get(p.id, {"reviews": 0, "rating": None}),
            }
            for p, name, category, excerpt in rows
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
    category: Annotated[Category, Form()] = "其他",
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
    db.flush()
    db.add(PackTopic(pack_id=pack.id, category=category))
    db.commit()
    return {"id": pack.id, "count": pack.count}


@router.get("/packs/{pack_id}")
def download(pack_id: str, db: DB, user: User):
    p = require_pack(db, pack_id, user)
    return {"id": p.id, "version": p.version, "facts": p.facts, "title": p.title}


@router.delete("/packs/{pack_id}")
def discard(pack_id: str, version: int, db: DB, user: User):
    require_pack(db, pack_id, user, author_only=True)
    for table in (Report, Hold):
        db.execute(delete(table).where(table.pack_id == pack_id))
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
    db.execute(delete(Sample).where(Sample.pack_id == pack_id))
    db.execute(delete(PackTopic).where(PackTopic.pack_id == pack_id))
    db.commit()
    return {"ok": True}


class ProductDetails(BaseModel):
    version: int
    title: str = Field(min_length=1, max_length=80)
    description: str = Field(min_length=1, max_length=400)
    price: int = Field(strict=True, ge=0, le=10000)
    category: Category


@router.put("/packs/{pack_id}/details")
def edit_details(pack_id: str, payload: ProductDetails, db: DB, user: User):
    require_pack(db, pack_id, user, author_only=True)
    title, description = payload.title.strip(), payload.description.strip()
    if not title or not description:
        raise HTTPException(422, "请填写商品名称和简介")
    result = db.execute(
        update(Pack)
        .where(
            Pack.id == pack_id,
            Pack.author == user,
            Pack.version == payload.version,
            Pack.listed.is_(False),
        )
        .values(title=title, description=description, price=payload.price)
    )
    if not result.rowcount:
        raise HTTPException(409, "请先下架并刷新商品信息")
    db.merge(PackTopic(pack_id=pack_id, category=payload.category))
    db.commit()
    return {"ok": True}


class Listing(BaseModel):
    listed: bool
    sample: str = Field(default="", max_length=120)
    version: int


@router.put("/packs/{pack_id}/listing")
def listing(pack_id: str, payload: Listing, db: DB, user: User):
    pack = require_pack(db, pack_id, user, author_only=True)
    sample = payload.sample.strip() if payload.listed else ""
    if sample:
        limit = sum(len(card["text"]) for card in pack.facts) // 2
        if len(sample) > limit or not any(sample in card["text"] for card in pack.facts):
            raise HTTPException(422, "试读须为单条记忆的连续原文，最多公开全部内容的一半")
    result = db.execute(
        update(Pack)
        .where(Pack.id == pack_id, Pack.version == payload.version)
        .values(listed=payload.listed)
    )
    if not result.rowcount:
        raise HTTPException(409, "版本已变化，请刷新后重试")
    if payload.listed and db.get(Hold, pack_id):
        db.rollback()
        raise HTTPException(409, "管理员已暂停此商品，请等待复核")
    db.execute(delete(Sample).where(Sample.pack_id == pack_id))
    if sample:
        db.add(Sample(pack_id=pack_id, version=payload.version, excerpt=sample))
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
    db.execute(delete(Sample).where(Sample.pack_id == pack_id))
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


class Feedback(BaseModel):
    stars: int = Field(ge=1, le=5, strict=True)
    comment: str = Field(default="", max_length=240)
    version: int


@router.put("/packs/{pack_id}/review")
def review(pack_id: str, payload: Feedback, db: DB, user: User):
    order_id = db.scalar(
        select(Purchase.id).where(Purchase.pack_id == pack_id, Purchase.buyer == user)
    )
    if not order_id:
        raise HTTPException(403, "只有买家可以评价")
    if db.get(Pack, pack_id).version != payload.version:
        raise HTTPException(409, "版本已变化，请刷新后重试")
    db.merge(
        Review(
            order_id=order_id,
            stars=payload.stars,
            comment=payload.comment.strip(),
            version=payload.version,
        )
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "评价已更新，请刷新后重试") from exc
    return {"ok": True}


@router.get("/packs/{pack_id}/reviews")
def reviews(pack_id: str, db: DB, user: User):
    pack = db.get(Pack, pack_id)
    if not pack or not pack.listed:
        require_pack(db, pack_id, user)
    rows = db.scalars(
        select(Review)
        .join(Purchase, Purchase.id == Review.order_id)
        .where(Purchase.pack_id == pack_id)
        .order_by(Purchase.created.desc())
        .limit(50)
    )
    return [{"stars": r.stars, "comment": r.comment, "version": r.version} for r in rows]


class Hit(BaseModel):
    pack_id: str = Field(pattern="^[a-f0-9]{32}$")
    version: int
    index: int = Field(ge=0)


class Question(BaseModel):
    query: str = Field(default="", max_length=1000)
    hits: list[Hit] = Field(default_factory=list, max_length=5)
    mode: Literal["memory", "campus", "both", "auto"] = "memory"
    ai: bool = False


@router.post("/ask")
def ask(payload: Question, db: DB, user: User):
    # Resolve client-selected references against licensed server content.
    # No snapshots, conversation history or audit payloads contain these facts.
    query = payload.query.strip()
    if (payload.ai or payload.mode != "memory") and not query:
        raise HTTPException(422, "请填写问题")
    evidence = []
    for hit in payload.hits if payload.mode != "campus" else []:
        p = require_pack(db, hit.pack_id, user)
        if hit.version != p.version or hit.index >= p.count:
            raise HTTPException(409, "记忆包已更新，请重新下载")
        card = p.facts[hit.index]
        evidence.append(
            {
                "doc_id": f"M{len(evidence) + 1}",
                "title": p.title,
                "kind": "private" if p.author == user else "purchased",
                "source": f"v{p.version} · 第 {card['section']} 段",
                "snippet": card["text"],
                "score": 1.0,
            }
        )
    db.commit()
    result = plan_sources(query, payload.mode, evidence)
    evidence = result["evidence"]
    if not evidence:
        return {**result, "answer": "所选来源中没有找到相关依据，请更换关键词或知识来源。"}
    if payload.ai and get_settings().openai_api_key:
        answer = build_answer(
            {
                "query": payload.query,
                "task_type": "memory",
                "evidence": evidence,
                "selected_evidence_ids": [e["doc_id"] for e in evidence],
            }
        )
        ids = {e["doc_id"] for e in evidence}
        cited = set(re.findall(r"\[([CM]\d+)\]", answer))
        if not cited.issubset(ids) or "参考证据：" not in answer:
            result["steps"].append("引用异常，改为原文")
            answer = "\n\n".join(f"[{e['doc_id']}] {e['snippet']}" for e in evidence)
        else:
            result["steps"].append("已检查引用编号范围")
    else:
        answer = "\n\n".join(f"[{e['doc_id']}] {e['snippet']}" for e in evidence)
    return {**result, "answer": answer}


class Complaint(BaseModel):
    reason: str = Field(min_length=1, max_length=240, pattern=r"\S")


@router.put("/packs/{pack_id}/report")
def flag(pack_id: str, payload: Complaint, db: DB, user: User):
    pack = db.get(Pack, pack_id)
    if not pack or not pack.listed or pack.author == user:
        raise HTTPException(403, "只能举报他人上架的商品")
    db.merge(Report(pack_id=pack_id, reporter=user, reason=payload.reason.strip()))
    db.commit()
    return {"ok": True}


def require_admin(user: User):
    if user != get_settings().market_admin_id:
        raise HTTPException(403, "需要管理员权限")
    return user


Admin = Annotated[str, Depends(require_admin)]


@router.get("/admin")
def overview(db: DB, admin: Admin):
    suspended = set(db.scalars(select(Suspension.member_id)))
    holds = set(db.scalars(select(Hold.pack_id)))
    flags = {}
    for r in db.scalars(select(Report)):
        flags.setdefault(r.pack_id, []).append(r.reason)
    orders, total = db.execute(select(func.count(Purchase.id), func.sum(Purchase.amount))).one()
    return {
        "orders": orders,
        "credits": total or 0,
        "members": [
            {"id": m.id, "name": m.name, "disabled": m.id in suspended}
            for m in db.execute(select(Member.id, Member.name))
        ],
        "packs": [
            {
                "id": p.id,
                "title": p.title,
                "description": p.description,
                "version": p.version,
                "listed": p.listed,
                "held": p.id in holds,
                "flags": flags.get(p.id, []),
                "author": name,
                "count": p.count,
            }
            for p, name in db.execute(
                select(Pack, Member.name)
                .join(Member, Pack.author == Member.id)
                .options(defer(Pack.facts))
            )
            if p.listed or p.id in holds or p.id in flags
        ],
    }


class Decision(BaseModel):
    blocked: bool


@router.put("/admin/members/{member_id}")
def moderate_member(member_id: str, decision: Decision, db: DB, admin: Admin):
    if member_id == admin or not db.get(Member, member_id):
        raise HTTPException(409, "账号不存在或为管理员本人")
    if decision.blocked:
        db.merge(Suspension(member_id=member_id))
        db.execute(delete(Login).where(Login.member_id == member_id))
    else:
        db.execute(delete(Suspension).where(Suspension.member_id == member_id))
    db.commit()
    return {"ok": True}


@router.put("/admin/packs/{pack_id}")
def moderate_pack(pack_id: str, version: int, decision: Decision, db: DB, admin: Admin):
    pack = db.scalar(
        select(Pack).where(Pack.id == pack_id, Pack.version == version).with_for_update()
    )
    if not pack or not (
        pack.listed
        or db.get(Hold, pack_id)
        or db.scalar(select(Report.reporter).where(Report.pack_id == pack_id))
    ):
        raise HTTPException(409, "商品状态已变化，请刷新")
    if decision.blocked:
        pack.listed = False
        db.merge(Hold(pack_id=pack_id))
        db.execute(delete(Sample).where(Sample.pack_id == pack_id))
    else:
        db.execute(delete(Hold).where(Hold.pack_id == pack_id))
        db.execute(delete(Report).where(Report.pack_id == pack_id))
    db.commit()
    return {"ok": True}
