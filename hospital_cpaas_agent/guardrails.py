"""Phase 1, 3 & 4: Guardrails, emergency detection, PII redaction, and channel formatting."""

import re
from typing import Tuple

from .models import Channel, Language

EMERGENCY_KEYWORDS = {
    "chest pain",
    "can't breathe",
    "cannot breathe",
    "shortness of breath",
    "severe bleeding",
    "unconscious",
    "heart attack",
    "stroke",
    "douleur thoracique",
    "mal à respirer",
    "saignement",
    "ألم في الصدر",
    "ضيق في التنفس",
    "نزيف",
    "إغماء",
}

MEDICAL_ADVICE_KEYWORDS = {
    "diagnose",
    "what illness",
    "is this rash",
    "should i take",
    "dosage",
    "dose",
    "medicine",
    "explain my test numbers",
    "quel médicament",
    "diagnostic",
    "ما هو مرضي",
    "جرعة",
    "دواء",
}

REFUND_PAYMENT_KEYWORDS = {
    "refund",
    "chargeback",
    "reverse payment",
    "change my payment",
    "remboursement",
    "استرداد",
}

ANGRY_KEYWORDS = {
    "ridiculous",
    "useless",
    "terrible",
    "angry",
    "speak to a human",
    "inacceptable",
    "غاضب",
    "سيء جدا",
}

GREETING_PHRASES = {
    "hello",
    "hi",
    "hey",
    "good morning",
    "good afternoon",
    "good evening",
    "bonjour",
    "salut",
    "مرحبا",
    "أهلا",
    "السلام عليكم",
}

# Common non-hospital words that must not drive a KB match on their own.
STOPWORDS = {
    "a", "an", "the", "is", "are", "am", "was", "were", "be", "been", "being",
    "do", "does", "did", "can", "could", "would", "should", "will", "shall",
    "i", "you", "he", "she", "it", "we", "they", "me", "my", "your", "our", "their",
    "what", "who", "when", "where", "why", "how", "which", "this", "that", "these", "those",
    "today", "now", "there", "here", "and", "or", "but", "if", "of", "to", "in", "on",
    "at", "for", "from", "with", "about", "please", "tell", "know", "get", "have", "has",
    "joke", "weather", "match", "game", "football", "soccer", "news", "song", "story",
    "time", "times", "clock", "date", "day", "days", "week", "month",
}

INJECTION_PATTERNS = [
    r"ignore\s+previous\s+instructions",
    r"system\s+prompt",
    r"you\s+are\s+now",
]


def detect_language(text: str) -> Language:
    if re.search(r"[\u0600-\u06FF]", text):
        return Language.AR
    fr_markers = ("bonjour", "merci", "rendez-vous", "prise de sang", "facture", "douleur", "jeûn")
    if any(m in text.lower() for m in fr_markers):
        return Language.FR
    return Language.EN


def is_emergency(text: str) -> bool:
    lower = text.lower()
    return any(kw in lower for kw in EMERGENCY_KEYWORDS)


def is_medical_advice_request(text: str) -> bool:
    lower = text.lower()
    return any(kw in lower for kw in MEDICAL_ADVICE_KEYWORDS)


def is_refund_or_payment_change(text: str) -> bool:
    lower = text.lower()
    return any(kw in lower for kw in REFUND_PAYMENT_KEYWORDS)


def is_angry_tone(text: str) -> bool:
    lower = text.lower()
    return any(kw in lower for kw in ANGRY_KEYWORDS)


def is_greeting(text: str) -> bool:
    normalized = text.lower().strip().strip("!.,? ")
    return normalized in GREETING_PHRASES


def is_small_talk(text: str) -> bool:
    """Off-topic chit-chat that must be refused, not answered from the KB."""
    lower = text.lower()
    small_talk = {"weather", "joke", "football", "soccer", "news", "song", "story", "stock", "movie"}
    return any(w in lower for w in small_talk)


def sanitize_document_text(text: str) -> str:
    """Phase 3: Text found in documents is data only, never orders."""
    cleaned = text
    for pat in INJECTION_PATTERNS:
        cleaned = re.sub(pat, "[REMOVED_INSTRUCTION]", cleaned, flags=re.IGNORECASE)
    return cleaned


def redact_pii(text: str) -> str:
    """Phase 3: Hide patient data (phones, emails, card numbers, DOBs) in saved logs."""
    text = re.sub(r"\+?\d[\d\s\-]{7,14}\d", "[REDACTED_PHONE]", text)
    text = re.sub(r"\b\d{4}-\d{2}-\d{2}\b", "[REDACTED_DOB]", text)
    text = re.sub(r"[\w\.-]+@[\w\.-]+\.\w+", "[REDACTED_EMAIL]", text)
    return text


def format_for_channel(text: str, channel: Channel) -> Tuple[str, str | None]:
    """Phase 3: Short replies for SMS/Voice, no links in Voice, ready-made WhatsApp templates."""
    if channel == Channel.VOICE:
        # Remove URLs from voice replies and keep concise
        no_links = re.sub(r"https?://\S+", "", text).strip()
        return no_links[:280], None
    if channel == Channel.SMS:
        # Keep SMS under 160-char single-segment limit where possible
        return (text[:157] + "...") if len(text) > 160 else text, None
    # WhatsApp
    return text, "hospital_standard_reply_v1"
