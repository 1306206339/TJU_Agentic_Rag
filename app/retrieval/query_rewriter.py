from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any

from app.core.config import get_settings
from app.retrieval.llm_intent import IntentAnalyzer, IntentResult, OpenAIIntentAnalyzer
from app.retrieval.llm_multi_query import MultiQueryGenerator, OpenAIMultiQueryGenerator


@dataclass(slots=True)
class QueryAnalysis:
    normalized_query: str
    retrieval_intent: str
    rule_retrieval_intent: str
    entities: list[str] = field(default_factory=list)
    llm_entities: list[str] = field(default_factory=list)
    rule_queries: list[str] = field(default_factory=list)
    llm_queries: list[str] = field(default_factory=list)
    expanded_queries: list[str] = field(default_factory=list)
    filters: dict[str, Any] = field(default_factory=dict)
    boost_terms: list[str] = field(default_factory=list)
    intent_source: str = "rule"
    intent_confidence: float | None = None
    second_stage_triggered: bool = False
    second_stage_reason: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


class QueryRewriter:
    """Rule-based query analysis tuned for the TJU Bot campus wiki corpus."""

    def __init__(
        self,
        multi_query_generator: MultiQueryGenerator | None = None,
        intent_analyzer: IntentAnalyzer | None = None,
    ) -> None:
        self.settings = get_settings()
        self.multi_query_generator = multi_query_generator or OpenAIMultiQueryGenerator()
        self.intent_analyzer = intent_analyzer or OpenAIIntentAnalyzer()

    ALIAS_GROUPS = {
        "自习室": ["空闲教室", "学习空间", "教室自习"],
        "选课系统": ["教育教学信息管理系统", "教务系统", "classes.tju.edu.cn"],
        "宿舍维修": ["宿舍报修", "设施报修", "维修服务"],
        "饮用水": ["桶装水", "直饮水", "热水器"],
        "校园卡": ["学生卡", "一卡通"],
        "图书馆": ["北洋园图书馆", "卫津路图书馆", "科学图书馆"],
        "奖学金": ["奖助学金", "资助", "评奖评优"],
        "推免": ["保研", "推荐免试"],
        "转专业": ["专业分流", "专业确认", "专业调整"],
        "新生报到": ["迎新", "入学报到", "报到流程"],
        "校医院": ["卫生所", "门诊部", "医院"],
        "健身房": ["体育馆健身房", "gym"],
    }

    CAMPUS_ALIASES = {
        "北洋园": ["北洋园校区", "peiyang"],
        "卫津路": ["卫津路校区", "weijin"],
        "六里台": ["六里台校区", "liulitai"],
    }

    ENTITY_HINTS = {
        "图书馆": {"topic": "campus_resources", "category": "library"},
        "自习室": {"topic": "campus_facilities", "category": "classrooms"},
        "选课": {"topic": "teaching_affairs", "category": "courses"},
        "课程": {"topic": "teaching_affairs", "category": "courses"},
        "宿舍": {"topic": "campus_life", "category": "dorm"},
        "洗衣机": {"topic": "campus_life", "category": "bathing-and-washing"},
        "洗浴": {"topic": "campus_life", "category": "bathing-and-washing"},
        "校园卡": {"topic": "student_services", "category": "cards"},
        "奖学金": {"topic": "student_services", "category": "scholarship"},
        "推免": {"topic": "graduate_affairs", "category": "postgraduate"},
        "转专业": {"topic": "undergraduate_affairs", "category": "major-changing"},
        "迎新": {"topic": "student_services", "category": "orientation"},
        "饮用水": {"topic": "campus_life", "category": "water"},
        "食堂": {"topic": "campus_life", "category": "canteen"},
        "超市": {"topic": "campus_life", "category": "campus-infrastructure"},
        "校车": {"topic": "campus_life", "category": "public-transit"},
        "校医院": {"topic": "student_services", "category": "hospital"},
        "健身房": {"topic": "campus_life", "category": "campus-infrastructure"},
    }

    CATEGORY_HINTS = {
        "选课": ["courses", "培养计划", "课表"],
        "课程": ["courses", "培养计划", "教学"],
        "宿舍": ["dorm", "住宿", "公寓"],
        "图书馆": ["library", "阅览", "借阅"],
        "自习室": ["classrooms", "教室", "学习空间"],
        "校园卡": ["cards", "一卡通", "学生卡"],
        "奖学金": ["scholarship", "资助", "评奖"],
        "推免": ["postgraduate", "保研", "推荐免试"],
        "转专业": ["major-changing", "专业分流", "专业确认"],
        "迎新": ["orientation", "新生", "报到"],
        "饮用水": ["water", "桶装水", "直饮水"],
        "食堂": ["canteen", "餐厅", "就餐"],
        "超市": ["campus-infrastructure", "商店", "便利店"],
        "洗衣机": ["bathing-and-washing", "洗衣房", "海乐生活"],
        "洗浴": ["bathing-and-washing", "淋浴", "澡堂"],
        "校车": ["public-transit", "班车", "公交"],
        "校医院": ["hospital", "门诊", "医生"],
        "健身房": ["campus-infrastructure", "体育馆", "健身"],
    }

    SERVICE_KEYWORDS = {
        "预约": ["预约系统", "预约入口", "服务入口"],
        "门禁": ["通行方式", "进馆方式", "入口"],
        "报修": ["报修入口", "服务热线", "服务电话"],
        "缴费": ["缴费入口", "线上缴费", "服务入口"],
        "登录": ["系统入口", "登录入口", "服务入口"],
        "联系": ["联系方式", "联系电话", "咨询方式"],
    }

    LOCATION_KEYWORDS = ("在哪", "哪里", "地点", "位置", "怎么去")
    HOW_KEYWORDS = ("怎么", "如何", "办理", "申请", "流程", "步骤")
    TIME_KEYWORDS = ("时间", "什么时候", "几点", "开放", "截止")
    CONTACT_KEYWORDS = ("电话", "联系方式", "联系谁", "联系", "咨询")
    POLICY_KEYWORDS = ("规定", "要求", "规则", "注意事项", "办法", "管理办法", "守则")
    LATEST_KEYWORDS = ("最新", "今年", "当前")
    COMPARE_KEYWORDS = ("比较", "差异", "区别", "对比")

    def normalize(self, query: str) -> str:
        return re.sub(r"\s+", " ", query).strip()

    def analyze(self, query: str, *, include_llm: bool = False, second_stage_reason: str | None = None) -> QueryAnalysis:
        normalized = self.normalize(query)
        retrieval_intent = self._infer_intent(normalized)
        rule_entities = self._extract_entities(normalized)
        llm_result = self._apply_llm_intent(
            normalized=normalized,
            rule_intent=retrieval_intent,
            rule_entities=rule_entities,
        )
        final_intent, intent_source, intent_confidence = self._resolve_final_intent(
            rule_intent=retrieval_intent,
            llm_result=llm_result,
        )
        entities = list(dict.fromkeys([*rule_entities, *llm_result.entities]))
        filters = self._infer_filters(entities)
        boost_terms = self._infer_boost_terms(normalized, final_intent, entities)
        rule_queries = self._build_rule_queries(
            normalized,
            final_intent,
            entities,
            boost_terms,
        )
        llm_queries: list[str] = []
        if include_llm:
            llm_queries = self.multi_query_generator.generate(
                normalized_query=normalized,
                retrieval_intent=final_intent,
                entities=entities,
                filters=filters,
                boost_terms=boost_terms,
            )
        expanded_queries = list(dict.fromkeys([*rule_queries, *llm_queries]))
        return QueryAnalysis(
            normalized_query=normalized,
            retrieval_intent=final_intent,
            rule_retrieval_intent=retrieval_intent,
            entities=entities,
            llm_entities=llm_result.entities,
            rule_queries=rule_queries,
            llm_queries=llm_queries,
            expanded_queries=expanded_queries,
            filters=filters,
            boost_terms=boost_terms,
            intent_source=intent_source,
            intent_confidence=intent_confidence,
            second_stage_triggered=include_llm and bool(llm_queries),
            second_stage_reason=second_stage_reason if include_llm else None,
        )

    def expand(self, query: str) -> list[str]:
        return self.analyze(query).expanded_queries

    def enrich_with_llm(self, analysis: QueryAnalysis, *, reason: str) -> QueryAnalysis:
        llm_queries = self.multi_query_generator.generate(
            normalized_query=analysis.normalized_query,
            retrieval_intent=analysis.retrieval_intent,
            entities=analysis.entities,
            filters=analysis.filters,
            boost_terms=analysis.boost_terms,
        )
        expanded_queries = list(dict.fromkeys([*analysis.rule_queries, *llm_queries]))
        return QueryAnalysis(
            normalized_query=analysis.normalized_query,
            retrieval_intent=analysis.retrieval_intent,
            rule_retrieval_intent=analysis.rule_retrieval_intent,
            entities=list(analysis.entities),
            llm_entities=list(analysis.llm_entities),
            rule_queries=list(analysis.rule_queries),
            llm_queries=llm_queries,
            expanded_queries=expanded_queries,
            filters=dict(analysis.filters),
            boost_terms=list(analysis.boost_terms),
            intent_source=analysis.intent_source,
            intent_confidence=analysis.intent_confidence,
            second_stage_triggered=bool(llm_queries),
            second_stage_reason=reason if llm_queries else None,
        )

    def _apply_llm_intent(
        self,
        *,
        normalized: str,
        rule_intent: str,
        rule_entities: list[str],
    ) -> IntentResult:
        if not self.settings.enable_llm_intent_recognition:
            return IntentResult()
        try:
            return self.intent_analyzer.analyze(
                normalized_query=normalized,
                rule_intent=rule_intent,
                rule_entities=rule_entities,
            )
        except Exception:
            return IntentResult()

    def _resolve_final_intent(
        self,
        *,
        rule_intent: str,
        llm_result: IntentResult,
    ) -> tuple[str, str, float | None]:
        if (
            llm_result.retrieval_intent
            and (llm_result.confidence or 0.0) >= self.settings.llm_intent_confidence_threshold
        ):
            return llm_result.retrieval_intent, "llm", llm_result.confidence
        return rule_intent, "rule", llm_result.confidence

    def _infer_intent(self, normalized: str) -> str:
        if any(keyword in normalized for keyword in self.COMPARE_KEYWORDS):
            return "compare"
        if any(keyword in normalized for keyword in self.POLICY_KEYWORDS):
            return "policy"
        if any(keyword in normalized for keyword in self.LOCATION_KEYWORDS):
            return "location"
        if any(keyword in normalized for keyword in self.CONTACT_KEYWORDS):
            return "contact"
        if any(keyword in normalized for keyword in self.HOW_KEYWORDS):
            return "process"
        if any(keyword in normalized for keyword in self.TIME_KEYWORDS):
            return "time"
        return "overview"

    def _extract_entities(self, normalized: str) -> list[str]:
        entities: list[str] = []
        for canonical, aliases in self.ALIAS_GROUPS.items():
            if canonical in normalized or any(alias in normalized for alias in aliases):
                entities.append(canonical)
        for campus, aliases in self.CAMPUS_ALIASES.items():
            if campus in normalized or any(alias in normalized for alias in aliases):
                entities.append(campus)
        for keyword in self.ENTITY_HINTS:
            if keyword in normalized and keyword not in entities:
                entities.append(keyword)
        for pattern in (
            r"([\u4e00-\u9fffA-Za-z0-9]{1,10}图书馆)",
            r"([\u4e00-\u9fffA-Za-z0-9]{1,10}餐厅)",
            r"([\u4e00-\u9fffA-Za-z0-9]{1,10}健身房)",
            r"([\u4e00-\u9fffA-Za-z0-9]{1,12}课表)",
            r"([\u4e00-\u9fffA-Za-z0-9]{1,12}选修课目录)",
        ):
            for match in re.findall(pattern, normalized):
                if match not in entities:
                    entities.append(match)
        return entities

    def _infer_filters(self, entities: list[str]) -> dict[str, Any]:
        filters: dict[str, Any] = {}
        campuses = [entity for entity in entities if entity in self.CAMPUS_ALIASES]
        if campuses:
            filters["campus"] = campuses[0]

        topic_hints: list[dict[str, str]] = []
        for entity in entities:
            hint = self.ENTITY_HINTS.get(entity)
            if hint is None:
                continue
            topic_hints.append(hint)

        if len({hint["topic"] for hint in topic_hints}) == 1 and topic_hints:
            filters["topic"] = topic_hints[0]["topic"]
        if len({hint["category"] for hint in topic_hints}) == 1 and topic_hints:
            filters["category"] = topic_hints[0]["category"]
        return filters

    def _infer_boost_terms(self, normalized: str, retrieval_intent: str, entities: list[str]) -> list[str]:
        boost_terms = list(entities)

        if retrieval_intent == "location":
            boost_terms.extend(["地点", "位置", "地图"])
        elif retrieval_intent == "process":
            boost_terms.extend(["流程", "步骤", "申请", "入口", "系统", "服务"])
        elif retrieval_intent == "time":
            boost_terms.extend(["时间", "开放时间", "截止时间"])
        elif retrieval_intent == "contact":
            boost_terms.extend(["电话", "联系方式", "咨询"])
        elif retrieval_intent == "compare":
            boost_terms.extend(["差异", "对比", "版本"])
        elif retrieval_intent == "policy":
            boost_terms.extend(["规定", "要求", "注意事项"])

        if any(keyword in normalized for keyword in self.LATEST_KEYWORDS):
            boost_terms.extend(["最新", "通知", "公告"])

        for keyword, expansions in self.SERVICE_KEYWORDS.items():
            if keyword in normalized:
                boost_terms.extend(expansions)

        return list(dict.fromkeys(boost_terms))

    def _build_rule_queries(
        self,
        normalized: str,
        retrieval_intent: str,
        entities: list[str],
        boost_terms: list[str],
    ) -> list[str]:
        expanded = [normalized]
        expanded.extend(self._expand_alias_queries(normalized))
        expanded.extend(self._expand_category_queries(normalized))
        expanded.extend(self._expand_intent_queries(normalized, retrieval_intent))

        if entities:
            expanded.append(" ".join([normalized, *entities]))
            if retrieval_intent == "compare" and len(entities) >= 2:
                for entity in entities[:3]:
                    expanded.append(f"{entity} 区别")
                    expanded.append(f"{entity} 对比")
            if retrieval_intent in {"contact", "location"}:
                for entity in entities[:3]:
                    expanded.append(f"{entity} {self._default_suffix_for_intent(retrieval_intent)}")

        if boost_terms:
            expanded.append(" ".join([normalized, *boost_terms[:3]]))

        return list(dict.fromkeys(item for item in expanded if item))

    def _expand_alias_queries(self, normalized: str) -> list[str]:
        expanded: list[str] = []

        for canonical, aliases in self.ALIAS_GROUPS.items():
            related_terms = [canonical, *aliases]
            if any(term in normalized for term in related_terms):
                for term in related_terms:
                    if term not in normalized:
                        expanded.append(f"{normalized} {term}")

        for campus, aliases in self.CAMPUS_ALIASES.items():
            related_terms = [campus, *aliases]
            if any(term in normalized for term in related_terms):
                for term in related_terms:
                    if term not in normalized:
                        expanded.append(f"{normalized} {term}")

        return expanded

    def _expand_category_queries(self, normalized: str) -> list[str]:
        expanded: list[str] = []
        for keyword, hints in self.CATEGORY_HINTS.items():
            if keyword in normalized:
                for hint in hints:
                    if hint not in normalized:
                        expanded.append(f"{normalized} {hint}")
        for keyword, hints in self.SERVICE_KEYWORDS.items():
            if keyword in normalized:
                for hint in hints:
                    if hint not in normalized:
                        expanded.append(f"{normalized} {hint}")
        return expanded

    def _expand_intent_queries(self, normalized: str, retrieval_intent: str) -> list[str]:
        suffixes = {
            "location": ["地点", "位置", "在哪", "怎么去"],
            "process": ["流程", "办理", "申请", "操作步骤", "服务入口", "系统入口"],
            "time": ["时间", "开放时间", "截止时间", "什么时候"],
            "contact": ["电话", "联系方式", "咨询方式"],
            "policy": ["规定", "要求", "注意事项"],
            "compare": ["版本 差异", "规则 对比"],
            "overview": ["介绍", "说明"],
        }
        expanded: list[str] = []
        for suffix in suffixes.get(retrieval_intent, []):
            if suffix not in normalized:
                expanded.append(f"{normalized} {suffix}")

        if any(keyword in normalized for keyword in self.LATEST_KEYWORDS):
            expanded.extend([f"{normalized} 通知", f"{normalized} 公告", f"{normalized} 安排"])
        return expanded

    def _default_suffix_for_intent(self, retrieval_intent: str) -> str:
        if retrieval_intent == "contact":
            return "联系方式"
        if retrieval_intent == "location":
            return "位置"
        return "说明"
