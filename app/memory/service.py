from __future__ import annotations

import json
import logging
import re
from collections import Counter
from datetime import datetime, UTC
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.models import ConversationTurn, MemoryFact, UserMemoryProfile


logger = logging.getLogger(__name__)


class MemoryService:
    def __init__(self) -> None:
        self.settings = get_settings()
        self._redis = self._build_redis_client()

    def load_context(self, *, db: Session, session_id: str, user_id: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        short_term = self.load_short_term(session_id=session_id, user_id=user_id)
        if not short_term:
            short_term = self.load_recent_long_term_turns(
                db=db,
                session_id=session_id,
                user_id=user_id,
                limit=self.settings.short_term_memory_window,
            )
        profile = self.load_user_profile(db=db, user_id=user_id)
        return short_term, profile

    def load_memory_bundle(
        self,
        *,
        db: Session,
        session_id: str,
        user_id: str,
        query: str,
    ) -> dict[str, Any]:
        conversation_history, user_memory_profile = self.load_context(db=db, session_id=session_id, user_id=user_id)
        semantic_memories = self.load_semantic_memories(db=db, user_id=user_id, limit=6)
        active_task_memory = self.load_active_task_memory(db=db, session_id=session_id, user_id=user_id)
        episodic_memories = self.load_relevant_episodic_memories(
            db=db,
            session_id=session_id,
            user_id=user_id,
            query=query,
            limit=4,
        )
        memory_context = self._compose_memory_context(
            user_memory_profile=user_memory_profile,
            semantic_memories=semantic_memories,
            active_task_memory=active_task_memory,
            episodic_memories=episodic_memories,
        )
        return {
            "conversation_history": conversation_history,
            "user_memory_profile": user_memory_profile,
            "semantic_memories": semantic_memories,
            "active_task_memory": active_task_memory,
            "episodic_memories": episodic_memories,
            "memory_context": memory_context,
        }

    def load_short_term(self, *, user_id: str, session_id: str) -> list[dict[str, Any]]:
        if self._redis is None:
            return []
        try:
            raw = self._redis.get(self._short_term_key(user_id, session_id))
            payload = json.loads(raw) if raw else []
        except Exception:
            logger.warning("Cannot read session cache, using SQL history", exc_info=True)
            return []
        return payload if isinstance(payload, list) and all(isinstance(t, dict) for t in payload) else []

    def save_short_term(self, *, user_id: str, session_id: str, history: list[dict[str, Any]]) -> None:
        if self._redis is None:
            return
        trimmed = history[-self.settings.short_term_memory_window :]
        try:
            self._redis.set(
                self._short_term_key(user_id, session_id),
                json.dumps(trimmed, ensure_ascii=False),
                ex=self.settings.redis_session_ttl_seconds,
            )
        except Exception:
            logger.warning("Cannot update session cache", exc_info=True)

    def load_recent_long_term_turns(
        self,
        *,
        db: Session,
        session_id: str,
        user_id: str,
        limit: int,
    ) -> list[dict[str, Any]]:
        rows = (
            db.execute(
                select(ConversationTurn)
                .where(ConversationTurn.session_id == session_id, ConversationTurn.user_id == user_id)
                .order_by(ConversationTurn.id.desc())
                .limit(limit)
            )
            .scalars()
            .all()
        )
        return [self._row_to_turn(row) for row in reversed(rows)]

    def load_user_profile(self, *, db: Session, user_id: str) -> dict[str, Any]:
        row = db.execute(select(UserMemoryProfile).where(UserMemoryProfile.user_id == user_id)).scalar_one_or_none()
        if row is None:
            return {}
        profile = row.memory_profile or {}
        if row.summary:
            profile = {**profile, "summary": row.summary}
        return profile

    def load_semantic_memories(self, *, db: Session, user_id: str, limit: int = 6) -> list[dict[str, Any]]:
        rows = (
            db.execute(
                select(MemoryFact)
                .where(
                    MemoryFact.user_id == user_id,
                    MemoryFact.memory_type == "semantic",
                    MemoryFact.active.is_(True),
                )
                .order_by(MemoryFact.updated_at.desc(), MemoryFact.id.desc())
                .limit(limit)
            )
            .scalars()
            .all()
        )
        return [self._memory_row_to_dict(row) for row in rows]

    def load_active_task_memory(self, *, db: Session, session_id: str, user_id: str) -> dict[str, Any]:
        row = (
            db.execute(
                select(MemoryFact)
                .where(
                    MemoryFact.user_id == user_id,
                    MemoryFact.session_id == session_id,
                    MemoryFact.memory_type == "task",
                    MemoryFact.memory_key == "active_task",
                    MemoryFact.active.is_(True),
                )
                .order_by(MemoryFact.updated_at.desc(), MemoryFact.id.desc())
                .limit(1)
            )
            .scalars()
            .first()
        )
        return self._memory_row_to_dict(row) if row is not None else {}

    def load_relevant_episodic_memories(
        self,
        *,
        db: Session,
        session_id: str,
        user_id: str,
        query: str,
        limit: int = 4,
    ) -> list[dict[str, Any]]:
        tokens = self._memory_tokens(query)
        rows = (
            db.execute(
                select(MemoryFact)
                .where(
                    MemoryFact.user_id == user_id,
                    or_(MemoryFact.session_id == session_id, MemoryFact.session_id.is_(None)),
                    MemoryFact.memory_type == "episodic",
                    MemoryFact.active.is_(True),
                )
                .order_by(MemoryFact.updated_at.desc(), MemoryFact.id.desc())
                .limit(self.settings.long_term_memory_window)
            )
            .scalars()
            .all()
        )
        scored: list[tuple[int, MemoryFact]] = []
        for row in rows:
            haystack = " ".join(
                [
                    row.summary or "",
                    json.dumps(row.value_json or {}, ensure_ascii=False),
                ]
            )
            score = len(tokens & self._memory_tokens(haystack))
            if score > 0:
                scored.append((score, row))
        scored.sort(key=lambda item: (item[0], item[1].updated_at, item[1].id), reverse=True)
        if scored:
            return [self._memory_row_to_dict(row) for _, row in scored[:limit]]
        fallback_rows = rows[:limit]
        return [self._memory_row_to_dict(row) for row in fallback_rows]

    def record_turn(self, *, db: Session, state: dict[str, Any], source: str = "query") -> None:
        turn = self._build_turn(state, source=source)
        row = ConversationTurn(
            session_id=state["session_id"],
            user_id=state["user_id"],
            turn_source=source,
            user_query=turn["user_query"],
            resolved_query=turn["resolved_query"],
            assistant_answer=turn["assistant_answer"],
            action=turn["action"],
            query_analysis=turn["query_analysis"],
            tool_name=turn.get("tool_name"),
            tool_arguments=turn.get("tool_arguments", {}),
            tool_result_summary=turn.get("tool_result_summary", ""),
        )
        db.add(row)
        db.commit()
        db.refresh(row)

        if self._redis is not None:
            history = self.load_recent_long_term_turns(
                db=db, session_id=state["session_id"], user_id=state["user_id"],
                limit=self.settings.short_term_memory_window,
            )
            self.save_short_term(session_id=state["session_id"], user_id=state["user_id"], history=history)
        self._update_user_profile(db=db, user_id=state["user_id"], turn=self._row_to_turn(row))
        self._update_memory_facts(db=db, state=state, turn_row=row)

    def _update_user_profile(self, *, db: Session, user_id: str, turn: dict[str, Any]) -> None:
        row = db.execute(select(UserMemoryProfile).where(UserMemoryProfile.user_id == user_id)).scalar_one_or_none()
        profile = dict(row.memory_profile or {}) if row is not None else {}

        entity_counts = Counter(profile.get("entity_counts", {}))
        tool_counts = Counter(profile.get("tool_counts", {}))
        campus_counts = Counter(profile.get("campus_counts", {}))

        analysis = turn.get("query_analysis", {})
        for entity in analysis.get("entities", []):
            if isinstance(entity, str):
                if entity in {"北洋园", "卫津路", "六里台"}:
                    campus_counts[entity] += 1
                else:
                    entity_counts[entity] += 1

        tool_name = turn.get("tool_name")
        if isinstance(tool_name, str) and tool_name:
            tool_counts[tool_name] += 1

        updated_profile = {
            "entity_counts": dict(entity_counts),
            "tool_counts": dict(tool_counts),
            "campus_counts": dict(campus_counts),
            "last_intent": analysis.get("retrieval_intent"),
            "last_resolved_query": turn.get("resolved_query", ""),
            "top_entities": [name for name, _ in entity_counts.most_common(5)],
            "top_tools": [name for name, _ in tool_counts.most_common(5)],
            "top_campuses": [name for name, _ in campus_counts.most_common(3)],
        }
        summary = self._profile_summary(updated_profile)

        if row is None:
            row = UserMemoryProfile(user_id=user_id, summary=summary, memory_profile=updated_profile)
            db.add(row)
        else:
            row.summary = summary
            row.memory_profile = updated_profile
            row.updated_at = datetime.now(UTC)
        db.commit()

    def _profile_summary(self, profile: dict[str, Any]) -> str:
        parts: list[str] = []
        if profile.get("top_campuses"):
            parts.append(f"常提到校区：{'、'.join(profile['top_campuses'][:2])}")
        if profile.get("top_entities"):
            parts.append(f"常见主题：{'、'.join(profile['top_entities'][:3])}")
        if profile.get("top_tools"):
            parts.append(f"常用能力：{'、'.join(profile['top_tools'][:3])}")
        return "；".join(parts)

    def _update_memory_facts(self, *, db: Session, state: dict[str, Any], turn_row: ConversationTurn) -> None:
        analysis = state.get("query_analysis", {}) or {}
        campuses = [entity for entity in analysis.get("entities", []) if entity in {"北洋园", "卫津路", "六里台"}]
        if campuses:
            campus = campuses[0]
            self._upsert_memory_fact(
                db=db,
                user_id=state["user_id"],
                session_id=state["session_id"],
                memory_type="semantic",
                memory_key="preferred_campus",
                summary=f"用户最近常在{campus}相关场景提问",
                value_json={"campus": campus},
                confidence=0.72,
                source_turn_id=turn_row.id,
            )

        user_query = state.get("original_query", "")
        year_match = json.dumps({"query": user_query}, ensure_ascii=False)
        if "本科" in user_query or "研究生" in user_query or "级" in user_query:
            self._upsert_memory_fact(
                db=db,
                user_id=state["user_id"],
                session_id=state["session_id"],
                memory_type="semantic",
                memory_key="user_identity_hint",
                summary=f"用户最近提到身份信息：{user_query[:40]}",
                value_json={"query": user_query},
                confidence=0.58,
                source_turn_id=turn_row.id,
            )

        active_task_summary = self._build_active_task_summary(state)
        if active_task_summary or self.load_active_task_memory(
            db=db, session_id=state["session_id"], user_id=state["user_id"]
        ):
            self._upsert_memory_fact(
                db=db,
                user_id=state["user_id"],
                session_id=state["session_id"],
                memory_type="task",
                memory_key="active_task",
                summary=active_task_summary,
                value_json={
                    "query": state.get("query", ""),
                    "entities": analysis.get("entities", []),
                    "campus": campuses[0] if campuses else "",
                    "tool_name": state.get("tool_name"),
                    "awaiting_confirmation": state.get("awaiting_confirmation", False),
                    "follow_up_query": state.get("follow_up_query"),
                    "next_action": state.get("next_action"),
                },
                confidence=0.82,
                source_turn_id=turn_row.id,
                active=bool(state.get("awaiting_confirmation") or state.get("next_action") == "retrieve_more"),
            )

        episodic_summary = self._build_episodic_summary(state)
        self._upsert_memory_fact(
            db=db,
            user_id=state["user_id"],
            session_id=state["session_id"],
            memory_type="episodic",
            memory_key=f"turn:{turn_row.id}",
            summary=episodic_summary,
            value_json={
                "query": state.get("query", ""),
                "entities": analysis.get("entities", []),
                "retrieval_intent": analysis.get("retrieval_intent"),
                "action": state.get("next_action"),
                "tool_name": state.get("tool_name"),
                "answer": state.get("final_answer", "")[:160],
            },
            confidence=0.66,
            source_turn_id=turn_row.id,
        )

    def _build_active_task_summary(self, state: dict[str, Any]) -> str:
        action = state.get("next_action")
        query = state.get("query", "")
        tool_name = state.get("tool_name")
        if state.get("awaiting_confirmation"):
            return f"当前待确认动作：{tool_name or action}，问题为“{query[:48]}”"
        if action in {"execute_tool", "retrieve_more"}:
            return f"当前进行中的任务：{action}，问题为“{query[:48]}”"
        return ""

    def _build_episodic_summary(self, state: dict[str, Any]) -> str:
        action = state.get("next_action", "answer")
        query = state.get("original_query", state.get("query", ""))
        answer = state.get("final_answer", "")
        return f"{action}: {query[:48]} -> {answer[:80]}"

    def _upsert_memory_fact(
        self,
        *,
        db: Session,
        user_id: str,
        session_id: str | None,
        memory_type: str,
        memory_key: str,
        summary: str,
        value_json: dict[str, Any],
        confidence: float,
        source_turn_id: int | None,
        active: bool = True,
    ) -> None:
        row = (
            db.execute(
                select(MemoryFact)
                .where(
                    MemoryFact.user_id == user_id,
                    MemoryFact.session_id == session_id,
                    MemoryFact.memory_type == memory_type,
                    MemoryFact.memory_key == memory_key,
                )
                .order_by(MemoryFact.updated_at.desc(), MemoryFact.id.desc())
                .limit(1)
            )
            .scalars()
            .first()
        )
        if row is None:
            row = MemoryFact(
                user_id=user_id,
                session_id=session_id,
                memory_type=memory_type,
                memory_key=memory_key,
                summary=summary,
                value_json=value_json,
                confidence=confidence,
                active=active,
                source_turn_id=source_turn_id,
            )
            db.add(row)
        else:
            row.summary = summary
            row.value_json = value_json
            row.confidence = confidence
            row.active = active
            row.source_turn_id = source_turn_id
            row.updated_at = datetime.now(UTC)
        db.commit()

    def _compose_memory_context(
        self,
        *,
        user_memory_profile: dict[str, Any],
        semantic_memories: list[dict[str, Any]],
        active_task_memory: dict[str, Any],
        episodic_memories: list[dict[str, Any]],
    ) -> dict[str, Any]:
        preferred_campus = ""
        for memory in semantic_memories:
            campus = memory.get("value_json", {}).get("campus")
            if isinstance(campus, str) and campus:
                preferred_campus = campus
                break
        if not preferred_campus:
            campuses = user_memory_profile.get("top_campuses", [])
            preferred_campus = campuses[0] if isinstance(campuses, list) and campuses else ""

        return {
            "preferred_campus": preferred_campus,
            "summary": user_memory_profile.get("summary", ""),
            "active_task_summary": active_task_memory.get("summary", ""),
            "episodic_summaries": [memory.get("summary", "") for memory in episodic_memories[:3]],
        }

    def _build_turn(self, state: dict[str, Any], *, source: str) -> dict[str, Any]:
        tool_result_summary = ""
        tool_result = state.get("tool_result")
        if isinstance(tool_result, dict):
            tool_result_summary = (
                tool_result.get("summary")
                or tool_result.get("message")
                or tool_result.get("title")
                or ""
            )
        return {
            "user_query": state.get("original_query", state.get("query", "")),
            "resolved_query": state.get("resolved_query", state.get("query", "")),
            "assistant_answer": state.get("final_answer", ""),
            "action": state.get("next_action", "answer"),
            "query_analysis": state.get("query_analysis", {}),
            "tool_name": state.get("tool_name"),
            "tool_arguments": state.get("tool_arguments", {}),
            "tool_result_summary": tool_result_summary,
            "turn_source": source,
            "timestamp": datetime.now(UTC).isoformat(),
        }

    def _row_to_turn(self, row: ConversationTurn) -> dict[str, Any]:
        return {
            "user_query": row.user_query,
            "resolved_query": row.resolved_query,
            "assistant_answer": row.assistant_answer,
            "action": row.action,
            "query_analysis": row.query_analysis or {},
            "tool_name": row.tool_name,
            "tool_arguments": row.tool_arguments or {},
            "tool_result_summary": row.tool_result_summary,
            "turn_source": row.turn_source,
            "timestamp": row.created_at.isoformat() if row.created_at else "",
        }

    def _memory_row_to_dict(self, row: MemoryFact | None) -> dict[str, Any]:
        if row is None:
            return {}
        return {
            "id": row.id,
            "memory_type": row.memory_type,
            "memory_key": row.memory_key,
            "summary": row.summary,
            "value_json": row.value_json or {},
            "confidence": row.confidence,
            "active": row.active,
            "updated_at": row.updated_at.isoformat() if row.updated_at else "",
        }

    def _build_redis_client(self):
        if not self.settings.redis_url:
            return None
        try:
            import redis
        except ImportError:
            return None
        try:
            return redis.Redis.from_url(self.settings.redis_url, decode_responses=True, socket_timeout=1, socket_connect_timeout=1)
        except Exception:
            return None

    @staticmethod
    def _short_term_key(user_id: str, session_id: str) -> str:
        return f"session:{len(user_id)}:{user_id}:{session_id}:history"

    @staticmethod
    def _memory_tokens(text: str) -> set[str]:
        normalized = text if isinstance(text, str) else json.dumps(text, ensure_ascii=False)
        return {
            token.strip().lower()
            for token in re.findall(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]{1,8}", normalized)
            if token.strip()
        }
