"""Phase 2: Knowledge Base with owner, end_date, public/private separation, and hybrid search."""

import math
import re
from collections import Counter
from datetime import date
from typing import List, Optional, Tuple

from .guardrails import STOPWORDS
from .models import KBDocument, Language


def _tokenize(text: str) -> List[str]:
    return re.findall(r"[\w\u0600-\u06FF]+", text.lower())


def _stem(token: str) -> str:
    """Lightweight stemmer so 'park'/'parking' and 'eat'/'eating' match."""
    for suffix in ("ing", "ies", "es", "ed", "s"):
        if len(token) - len(suffix) >= 3 and token.endswith(suffix):
            return token[: -len(suffix)]
    return token


def _meaningful_tokens(text: str) -> set:
    return {_stem(tok) for tok in _tokenize(text) if tok not in STOPWORDS and len(tok) > 2}


class KnowledgeBase:
    """Stores approved public hospital guides and performs hybrid (keyword + meaning) search."""

    def __init__(self, documents: Optional[List[KBDocument]] = None):
        self._documents: List[KBDocument] = []
        if documents:
            for doc in documents:
                self.add_document(doc)

    def add_document(self, doc: KBDocument) -> None:
        if not doc.is_public:
            # Phase 2 rule: Never store private patient/staff records in the public KB
            raise ValueError(f"Refusing to add non-public document '{doc.doc_id}' to public KB.")
        self._documents.append(doc)

    def search(
        self,
        query: str,
        language: Optional[Language] = None,
        today: Optional[date] = None,
        top_k: int = 3,
    ) -> List[Tuple[KBDocument, float]]:
        """Hybrid search combining exact keyword match and cosine similarity."""
        query_tokens = _tokenize(query)
        if not query_tokens:
            return []

        candidates = [
            doc
            for doc in self._documents
            if doc.is_public
            and not doc.is_expired(today)
            and (language is None or doc.language == language)
        ]
        if not candidates:
            return []

        q_counter = Counter(query_tokens)
        query_meaningful = _meaningful_tokens(query)
        results: List[Tuple[KBDocument, float]] = []

        for doc in candidates:
            doc_text = f"{doc.title} {doc.content} {' '.join(doc.keywords)}"
            doc_tokens = _tokenize(doc_text)
            d_counter = Counter(doc_tokens)

            # Guard: a query must share at least one meaningful (non-stopword) term
            # with the document, otherwise generic words like "today" or "time"
            # could pull the wrong guide for an off-topic question.
            shared_meaningful = query_meaningful & _meaningful_tokens(doc_text)
            if not shared_meaningful:
                continue

            # 1. Exact keyword / test-name match score
            kw_hits = sum(1 for kw in doc.keywords if kw.lower() in query.lower())
            kw_score = min(1.0, kw_hits * 0.5)

            # 2. Meaning/term overlap (cosine similarity)
            common = set(q_counter.keys()) & set(d_counter.keys())
            dot = sum(q_counter[t] * d_counter[t] for t in common)
            norm_q = math.sqrt(sum(v * v for v in q_counter.values()))
            norm_d = math.sqrt(sum(v * v for v in d_counter.values()))
            cos_score = dot / (norm_q * norm_d) if norm_q and norm_d else 0.0

            combined = 0.4 * kw_score + 0.6 * cos_score
            # A shared meaningful term makes even a short query a valid hit.
            if shared_meaningful:
                combined = max(combined, 0.4)
            if combined >= 0.35:
                results.append((doc, round(combined, 4)))

        results.sort(key=lambda x: x[1], reverse=True)
        return results[:top_k]


def build_default_kb() -> KnowledgeBase:
    """Creates an approved multilingual hospital Knowledge Base."""
    docs = [
        KBDocument(
            doc_id="prep-blood-en",
            title="Blood Test Preparation Guide",
            category="prep",
            language=Language.EN,
            owner="Lab Department",
            end_date=date(2027, 12, 31),
            is_public=True,
            keywords=["blood test", "fasting", "eat", "cbc", "glucose"],
            content=(
                "Blood Test Preparation: Please do not eat or drink anything except water "
                "for 8 hours before your blood test. Take your regular morning medication "
                "unless your doctor told you otherwise."
            ),
        ),
        KBDocument(
            doc_id="prep-blood-fr",
            title="Guide de préparation à la prise de sang",
            category="prep",
            language=Language.FR,
            owner="Laboratoire",
            end_date=date(2027, 12, 31),
            is_public=True,
            keywords=["prise de sang", "jeûn", "manger", "analyse"],
            content=(
                "Préparation prise de sang : Veuillez ne pas manger ni boire (sauf de l'eau) "
                "pendant 8 heures avant votre prise de sang."
            ),
        ),
        KBDocument(
            doc_id="prep-blood-ar",
            title="دليل التحضير لتحليل الدم",
            category="prep",
            language=Language.AR,
            owner="قسم المختبر",
            end_date=date(2027, 12, 31),
            is_public=True,
            keywords=["تحليل الدم", "صيام", "أكل", "فحص الدم"],
            content=(
                "التحضير لتحليل الدم: يرجى عدم الأكل أو الشرب باستثناء الماء لمدة 8 ساعات "
                "قبل موعد تحليل الدم."
            ),
        ),
        KBDocument(
            doc_id="hours-en",
            title="Hospital Visiting & Opening Hours",
            category="hours",
            language=Language.EN,
            owner="Front Desk",
            end_date=date(2027, 12, 31),
            is_public=True,
            keywords=["hours", "open", "visiting", "schedule", "time"],
            content=(
                "Outpatient clinics are open Monday to Saturday from 08:00 to 18:00. "
                "Visiting hours for inpatient wards are 14:00 to 20:00 daily. "
                "The Emergency Department is open 24/7."
            ),
        ),
        KBDocument(
            doc_id="billing-policy-en",
            title="Billing & Insurance FAQ",
            category="billing",
            language=Language.EN,
            owner="Billing Department",
            end_date=date(2027, 12, 31),
            is_public=True,
            keywords=["bill", "insurance", "pay", "invoice", "coverage"],
            content=(
                "Billing & Insurance: We accept major national and private insurance plans. "
                "Invoices can be paid at the front desk or via the hospital portal. "
                "For refunds or payment disputes, please speak with our billing team."
            ),
        ),
        # Expired document example (Phase 2: must be ignored by search)
        KBDocument(
            doc_id="old-schedule-en",
            title="2024 Doctor Schedule (Expired)",
            category="schedule",
            language=Language.EN,
            owner="Admin",
            end_date=date(2024, 12, 31),
            is_public=True,
            keywords=["doctor", "tuesday", "schedule"],
            content="Dr. Smith works on Tuesdays only.",
        ),
    ]
    return KnowledgeBase(docs)
