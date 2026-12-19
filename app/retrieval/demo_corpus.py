from __future__ import annotations

from app.retrieval.metadata import normalize_document


DEMO_DOCUMENTS = [
    normalize_document(
        {
            "id": "doc_travel_policy_2026",
            "title": "差旅制度（2026版）",
            "source": "policy_center",
            "text": "2026版差旅制度规定：一线城市酒店报销上限为800元/晚，二线城市为600元/晚；国际出差须提前审批。",
            "authority": 5,
            "freshness_days": 30,
            "department": "finance",
            "doc_type": "policy",
            "access_level": "internal",
            "allowed_roles": ["employee", "manager"],
            "allowed_departments": ["finance", "sales", "operations"],
            "owner_team": "finance_ops",
            "version": "2026.1",
            "is_official": True,
            "metadata": {
                "topic": "travel",
                "subtopic": "hotel_reimbursement",
                "region": "cn-mainland",
                "entity_names": ["差旅制度", "酒店报销"],
                "summary": "2026年差旅报销正式制度。",
                "effective_date": "2026-01-01",
            },
        }
    ),
    normalize_document(
        {
            "id": "doc_travel_faq_2025",
            "title": "差旅FAQ（2025）",
            "source": "faq_portal",
            "text": "去年的FAQ写到一线城市酒店报销参考上限为700元/晚，具体以正式制度为准。",
            "authority": 2,
            "freshness_days": 380,
            "department": "finance",
            "doc_type": "faq",
            "access_level": "internal",
            "allowed_roles": ["employee", "manager"],
            "allowed_departments": ["finance", "sales", "operations"],
            "owner_team": "finance_service_desk",
            "version": "2025.1",
            "is_official": False,
            "metadata": {
                "topic": "travel",
                "subtopic": "hotel_reimbursement",
                "region": "cn-mainland",
                "entity_names": ["差旅FAQ", "酒店报销"],
                "summary": "上一年度的差旅 FAQ，需服从正式制度。",
            },
        }
    ),
    normalize_document(
        {
            "id": "doc_sec_whitepaper_2026",
            "title": "企业安全白皮书（2026）",
            "source": "security_hub",
            "text": "客户数据默认需驻留在指定区域，涉及跨区域处理必须经过安全评审与法务确认。",
            "authority": 5,
            "freshness_days": 20,
            "department": "security",
            "doc_type": "whitepaper",
            "access_level": "internal",
            "allowed_roles": ["employee", "manager"],
            "allowed_departments": ["security", "engineering", "legal"],
            "owner_team": "security_architecture",
            "version": "2026.1",
            "is_official": True,
            "metadata": {
                "topic": "security",
                "subtopic": "data_residency",
                "region": "global",
                "entity_names": ["客户数据", "安全评审"],
                "summary": "关于跨区域数据处理的安全要求。",
                "effective_date": "2026-01-10",
            },
        }
    ),
    normalize_document(
        {
            "id": "doc_customer_contract_acme",
            "title": "Acme 客户合同摘录",
            "source": "crm",
            "text": "Acme 合同约定：生产数据必须存储在新加坡区域，不得转移至未批准区域。",
            "authority": 4,
            "freshness_days": 90,
            "department": "sales",
            "doc_type": "contract",
            "access_level": "confidential",
            "allowed_roles": ["manager", "legal", "sales"],
            "allowed_departments": ["sales", "legal", "security"],
            "owner_team": "enterprise_sales",
            "version": "MSA-2025-ACME",
            "is_official": True,
            "metadata": {
                "topic": "customer_contract",
                "subtopic": "data_residency",
                "region": "ap-southeast-1",
                "entity_names": ["Acme", "生产数据"],
                "summary": "Acme 客户合同中的区域驻留条款。",
                "effective_date": "2025-11-01",
            },
        }
    ),
]
