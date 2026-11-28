"""Data models for the Hospital CPaaS AI Agent."""

from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional


class Channel(str, Enum):
    WHATSAPP = "whatsapp"
    SMS = "sms"
    VOICE = "voice"


class Language(str, Enum):
    EN = "en"
    FR = "fr"
    AR = "ar"


class Intent(str, Enum):
    APPOINTMENT = "appointment"
    LAB_STATUS = "lab_status"
    BILLING = "billing"
    PREP_AND_INFO = "prep_and_info"
    EMERGENCY = "emergency"
    MEDICAL_ADVICE = "medical_advice"
    REFUND_OR_PAYMENT = "refund_or_payment"
    UNKNOWN = "unknown"


@dataclass
class KBDocument:
    """Approved Knowledge Base document with owner, expiry, and whole-section content."""

    doc_id: str
    title: str
    category: str
    language: Language
    owner: str
    end_date: date
    is_public: bool
    content: str  # Kept as a whole section so prep steps are never cut in half
    keywords: List[str] = field(default_factory=list)

    def is_expired(self, today: Optional[date] = None) -> bool:
        ref_date = today or date.today()
        return self.end_date < ref_date


@dataclass
class SessionState:
    """Tracks live conversation state, identity verification, and handoff context."""

    session_id: str
    channel: Channel
    language: Language = Language.EN
    patient_id: Optional[str] = None
    phone_on_file: Optional[str] = None
    verified: bool = False
    pending_otp: Optional[str] = None
    pending_action: Optional[Dict[str, Any]] = None
    steps_taken: List[str] = field(default_factory=list)
    repeated_question_count: int = 0
    last_question: Optional[str] = None
    history: List[Dict[str, str]] = field(default_factory=list)


@dataclass
class HandoffPayload:
    """Summary that travels with the patient to a human team or helper agent."""

    session_id: str
    target_team: str  # e.g., "nurse_line", "front_desk", "billing_team"
    reason: str
    language: Language
    verified: bool
    intent: Intent
    summary: str
    steps_taken: List[str]
    is_after_hours: bool = False
    callback_window: Optional[str] = None
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


@dataclass
class AgentResponse:
    """Structured response returned by the SortingAgent."""

    text: str
    intent: Intent
    language: Language
    sources: List[str] = field(default_factory=list)
    handoff: Optional[HandoffPayload] = None
    whatsapp_template: Optional[str] = None
    requires_confirmation: bool = False
