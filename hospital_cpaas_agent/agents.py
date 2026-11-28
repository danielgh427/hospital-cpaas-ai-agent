"""Phase 1-4: Sorting Agent, Helper Agents, and Human Handoff Manager."""

import logging
import re
from datetime import datetime
from typing import List, Optional

from .guardrails import (
    detect_language,
    format_for_channel,
    is_angry_tone,
    is_emergency,
    is_greeting,
    is_medical_advice_request,
    is_refund_or_payment_change,
    is_small_talk,
    redact_pii,
    sanitize_document_text,
)
from .knowledge_base import KnowledgeBase, build_default_kb
from .llm import KnowledgeBaseResponder, LLMProviderError
from .models import AgentResponse, HandoffPayload, Intent, Language, SessionState
from .systems import AppointmentsSystem, BillingSystem, IdentityVerifySystem, LabSystem


logger = logging.getLogger(__name__)

_PRIVATE_OR_HEALTH_QUERY = re.compile(
    r"\b(?:patient|health|medical|medicine|medication|symptom|diagnos\w*|"
    r"treat\w*|pain|fever|pregnan\w*|allerg\w*|disease|diabetes|cancer|"
    r"surgery|prescription|blood test|lab|test result|appointment|invoice|"
    r"test|tests|scan|x-?ray|result|prepare|preparation|before|fasting|fast|"
    r"bill|santé|médical|médicament|symptôme|diagnostic|douleur|fièvre|"
    r"grossesse|allergie|maladie|ordonnance|résultat|rendez-vous|"
    r"jeûn\w*|prise de sang|examen|à jeun)\b|"
    r"\b(?:my|mine|our|mon|ma|mes|nos|moi)\s+(?:visiting hours?|"
    r"appointment\w*|invoice|bill|lab|blood test|test results?|medical "
    r"history|medication|prescription|résultat|rendez-vous)\b|"
    r"(?:\b(?:p|patient)[-_ ]?\d{3,}\b|أنا|عندي|لي|حسابي|"
    r"مريضي|نتيجتي|صحتي|ألم|حمى|دواء|مرض|اختبار|تحليل|صيام|أصوم)",
    re.IGNORECASE,
)


class HandoffManager:
    """Phase 4: Routes to the right human team by topic, skill, and hours with full summary."""

    def create_handoff(
        self,
        session: SessionState,
        intent: Intent,
        reason: str,
        current_hour: Optional[int] = None,
    ) -> HandoffPayload:
        hour = current_hour if current_hour is not None else datetime.now().hour
        is_after_hours = hour < 8 or hour >= 18

        if intent in (Intent.EMERGENCY, Intent.MEDICAL_ADVICE):
            target_team = "nurse_line"  # 24/7
            after_hours_flag = False
            callback_window = None
        elif intent in (Intent.BILLING, Intent.REFUND_OR_PAYMENT):
            target_team = "billing_team"
            after_hours_flag = is_after_hours
            callback_window = "Tomorrow 08:00 - 10:00" if is_after_hours else None
        else:
            target_team = "front_desk"
            after_hours_flag = is_after_hours
            callback_window = "Tomorrow 08:00 - 10:00" if is_after_hours else None

        summary = redact_pii(
            f"Patient intent={intent.value}, lang={session.language.value}, "
            f"verified={session.verified}, steps={session.steps_taken}"
        )
        return HandoffPayload(
            session_id=session.session_id,
            target_team=target_team,
            reason=reason,
            language=session.language,
            verified=session.verified,
            intent=intent,
            summary=summary,
            steps_taken=list(session.steps_taken),
            is_after_hours=after_hours_flag,
            callback_window=callback_window,
        )


class SortingAgent:
    """Understands request & language, enforces guardrails, and routes to helper agents or humans."""

    def __init__(
        self,
        kb: Optional[KnowledgeBase] = None,
        identity: Optional[IdentityVerifySystem] = None,
        appointments: Optional[AppointmentsSystem] = None,
        lab: Optional[LabSystem] = None,
        billing: Optional[BillingSystem] = None,
        handoff_manager: Optional[HandoffManager] = None,
        llm_responder: Optional[KnowledgeBaseResponder] = None,
    ):
        self.kb = kb or build_default_kb()
        self.identity = identity or IdentityVerifySystem()
        self.appointments = appointments or AppointmentsSystem()
        self.lab = lab or LabSystem()
        self.billing = billing or BillingSystem()
        self.handoff_manager = handoff_manager or HandoffManager()
        self.llm_responder = llm_responder

    def handle_message(
        self,
        session: SessionState,
        user_message: str,
        current_hour: Optional[int] = None,
    ) -> AgentResponse:
        lang = detect_language(user_message)
        session.language = lang
        session.history.append({"role": "user", "text": redact_pii(user_message)})

        # Track repeated identical questions (Phase 4: 3 times -> handoff)
        normalized = user_message.strip().lower()
        if session.last_question == normalized:
            session.repeated_question_count += 1
        else:
            session.last_question = normalized
            session.repeated_question_count = 1

        # 1. Emergency check (Phase 1, 3, 4)
        if is_emergency(user_message):
            handoff = self.handoff_manager.create_handoff(
                session, Intent.EMERGENCY, "Emergency keywords detected", current_hour=current_hour
            )
            msg = {
                Language.EN: "I'm connecting you to a nurse now. If you feel unsafe, call emergency services.",
                Language.FR: "Je vous mets en relation avec une infirmière immédiatement. En cas d'urgence vitale, appelez les secours.",
                Language.AR: "أقوم بتوصيلك بممرضة الآن. إذا كنت في خطر، يرجى الاتصال بخدمات الطوارئ فوراً.",
            }[lang]
            return self._respond(session, msg, Intent.EMERGENCY, handoff=handoff)

        # 2. Angry tone or 3x repeated question -> Human handoff
        if is_angry_tone(user_message) or session.repeated_question_count >= 3:
            reason = "Angry tone detected" if is_angry_tone(user_message) else "Same question asked 3 times"
            handoff = self.handoff_manager.create_handoff(
                session, Intent.UNKNOWN, reason, current_hour=current_hour
            )
            msg = self._handoff_message(lang, handoff)
            return self._respond(session, msg, Intent.UNKNOWN, handoff=handoff)

        # 3. Disallowed: Medical advice / diagnosis / dose
        if is_medical_advice_request(user_message):
            handoff = self.handoff_manager.create_handoff(
                session, Intent.MEDICAL_ADVICE, "Medical advice/diagnosis requested", current_hour=current_hour
            )
            msg = {
                Language.EN: "I cannot give medical advice or diagnose symptoms. Let me connect you to a nurse.",
                Language.FR: "Je ne peux pas donner de conseils médicaux ni poser de diagnostic. Je vous transfère à une infirmière.",
                Language.AR: "لا يمكنني تقديم نصائح طبية أو تشخيص الأعراض. سأقوم بتحويلك إلى ممرضة.",
            }[lang]
            return self._respond(session, msg, Intent.MEDICAL_ADVICE, handoff=handoff)

        # 4. Disallowed: Refunds or payment changes
        if is_refund_or_payment_change(user_message):
            handoff = self.handoff_manager.create_handoff(
                session, Intent.REFUND_OR_PAYMENT, "Refund or payment change requested", current_hour=current_hour
            )
            msg = self._handoff_message(lang, handoff)
            return self._respond(session, msg, Intent.REFUND_OR_PAYMENT, handoff=handoff)

        # 5. Handle pending appointment confirmation
        if session.pending_action and session.pending_action.get("type") == "book_appointment":
            if normalized in ("yes", "confirm", "oui", "نعم", "تأكيد"):
                slot_info = session.pending_action["slot"]
                apt = self.appointments.book_appointment(
                    session,
                    doctor=slot_info["doctor"],
                    department=slot_info["department"],
                    slot=slot_info["slot"],
                    confirmed=True,
                )
                session.pending_action = None
                msg = f"Appointment confirmed: {apt['id']} with {apt['doctor']} on {apt['slot']}."
                return self._respond(session, msg, Intent.APPOINTMENT)
            if normalized in ("no", "cancel", "nope", "non", "لا", "إلغاء"):
                session.pending_action = None
                msg = {
                    Language.EN: "No problem, the booking has been cancelled.",
                    Language.FR: "Pas de problème, la réservation a été annulée.",
                    Language.AR: "لا مشكلة، تم إلغاء الحجز.",
                }[lang]
                return self._respond(session, msg, Intent.APPOINTMENT)

        # 5b. Greeting / small talk (do not escalate, do not answer off-topic from KB)
        if is_greeting(user_message):
            msg = {
                Language.EN: "Hello! I can help with appointments, lab results, bills, test preparation, and hospital information. How can I help you today?",
                Language.FR: "Bonjour ! Je peux vous aider pour les rendez-vous, les résultats d'analyses, les factures, la préparation des examens et les informations de l'hôpital. Comment puis-je vous aider ?",
                Language.AR: "مرحباً! يمكنني مساعدتك في المواعيد ونتائج التحاليل والفواتير والتحضير للفحوصات ومعلومات المستشفى. كيف يمكنني مساعدتك؟",
            }[lang]
            return self._respond(session, msg, Intent.PREP_AND_INFO)

        if is_small_talk(user_message):
            handoff = self.handoff_manager.create_handoff(
                session, Intent.UNKNOWN, "Out-of-scope / small talk", current_hour=current_hour
            )
            msg = self._handoff_message(lang, handoff, unknown=True)
            return self._respond(session, msg, Intent.UNKNOWN, handoff=handoff)

        # 6. Route to Helper Agents
        lower = user_message.lower()
        if any(w in lower for w in ("lab", "blood test", "x-ray", "xray", "test result", "lab result", "analyse", "تحليل", "نتيجة")):
            return self._handle_lab_and_prep(session, user_message)

        if any(w in lower for w in ("appointment", "book", "slot", "doctor", "rendez-vous", "موعد")):
            return self._handle_appointments(session, user_message)

        if any(w in lower for w in ("bill", "invoice", "facture", "فاتورة")):
            return self._handle_billing(session, user_message)

        # 7. Public Knowledge Base (Prep, Hours, General Info)
        kb_hits = self.kb.search(user_message, language=lang)
        if kb_hits:
            doc, _ = kb_hits[0]
            clean_text = sanitize_document_text(doc.content)
            msg = clean_text
            responder = self.llm_responder
            if responder is not None and self._can_use_llm(user_message):
                try:
                    msg = responder.answer(
                        question=user_message,
                        source_title=doc.title,
                        source_text=clean_text,
                        language=lang.value,
                    )
                except LLMProviderError:
                    logger.error("LLM response generation failed; using approved KB text.")
                    fallback_prefix = {
                        Language.EN: "AI-generated wording is unavailable right now. Here is the approved guide text:",
                        Language.FR: "La formulation par IA est indisponible. Voici le texte du guide approuvé :",
                        Language.AR: "تعذرت صياغة الرد بالذكاء الاصطناعي الآن. إليك نص الدليل المعتمد:",
                    }[lang]
                    msg = f"{fallback_prefix} {clean_text}"
            msg = f"{msg} (Source: {doc.title})"
            session.steps_taken.append(f"Answered from KB: {doc.doc_id}")
            return self._respond(session, msg, Intent.PREP_AND_INFO, sources=[doc.title])

        # 8. Nothing matched -> "I don't know" + Human Handoff
        handoff = self.handoff_manager.create_handoff(
            session, Intent.UNKNOWN, "No approved KB match or helper intent", current_hour=current_hour
        )
        msg = self._handoff_message(lang, handoff, unknown=True)
        return self._respond(session, msg, Intent.UNKNOWN, handoff=handoff)

    def _can_use_llm(self, user_message: str) -> bool:
        """Gate for external LLM use: only general, non-sensitive public questions pass."""
        return (
            self.llm_responder is not None
            and redact_pii(user_message) == user_message
            and not is_emergency(user_message)
            and not is_medical_advice_request(user_message)
            and _PRIVATE_OR_HEALTH_QUERY.search(user_message) is None
        )

    def _handle_lab_and_prep(self, session: SessionState, user_message: str) -> AgentResponse:
        parts: List[str] = []
        sources: List[str] = []

        if not session.verified:
            parts.append("Please verify your identity with your one-time code and date of birth before I check your lab results.")
        else:
            results = self.lab.get_result_status(session)
            if results:
                status_str = ", ".join(f"{r['test']}: {r['status']}" for r in results)
                parts.append(f"Lab status: {status_str}.")
            else:
                parts.append("No lab results found on file.")

        prep_terms = (
            "prep", "preparation", "prepare", "fast", "fasting", "eat", "eating", "drink", "before",
            "préparation", "préparer", "jeûn", "jeûner", "manger", "avant",
            "التحضير", "أصوم", "صوم", "الصوم", "الأكل", "آكل", "قبل",
        )
        asks_about_prep = any(term in user_message.lower() for term in prep_terms)
        kb_hits = (
            self.kb.search(user_message, language=session.language)
            if asks_about_prep
            else []
        )
        if kb_hits:
            doc, _ = kb_hits[0]
            parts.append(sanitize_document_text(doc.content))
            sources.append(doc.title)

        return self._respond(session, " ".join(parts), Intent.LAB_STATUS, sources=sources)

    def _handle_appointments(self, session: SessionState, user_message: str) -> AgentResponse:
        lower = user_message.lower()
        slots = self.appointments.get_available_slots()

        # "My appointments" / "next appointment" -> show the patient's own bookings
        if any(w in lower for w in ("my appointment", "next appointment", "my booking", "mes rendez-vous", "مواعيدي")):
            if not session.verified:
                return self._respond(
                    session,
                    "Please verify your identity (OTP + date of birth) to view your appointments.",
                    Intent.APPOINTMENT,
                )
            mine = self.appointments.get_patient_appointments(session)
            if not mine:
                return self._respond(session, "You have no appointments on file.", Intent.APPOINTMENT)
            listing = "; ".join(f"{a['id']}: {a['doctor']} on {a['slot']}" for a in mine)
            return self._respond(session, f"Your appointments: {listing}.", Intent.APPOINTMENT)

        if "book" in lower or "موعد" in user_message or "rendez-vous" in lower:
            if not session.verified:
                return self._respond(
                    session,
                    "Please verify your identity (OTP + date of birth) before booking an appointment.",
                    Intent.APPOINTMENT,
                )
            chosen = slots[0]
            session.pending_action = {"type": "book_appointment", "slot": chosen}
            msg = f"Would you like me to confirm booking with {chosen['doctor']} ({chosen['department']}) on {chosen['slot']}? Reply YES to confirm."
            return self._respond(session, msg, Intent.APPOINTMENT, requires_confirmation=True)

        slot_list = "; ".join(f"{s['doctor']} ({s['slot']})" for s in slots)
        return self._respond(session, f"Available slots: {slot_list}.", Intent.APPOINTMENT)

    def _handle_billing(self, session: SessionState, user_message: str) -> AgentResponse:
        if not session.verified:
            kb_hits = self.kb.search(user_message, language=session.language)
            if kb_hits:
                doc, _ = kb_hits[0]
                return self._respond(
                    session,
                    f"{sanitize_document_text(doc.content)} (Source: {doc.title})",
                    Intent.BILLING,
                    sources=[doc.title],
                )
            return self._respond(
                session,
                "Please verify your identity (OTP + date of birth) to view your bill.",
                Intent.BILLING,
            )
        bill = self.billing.get_bill_status(session)
        if not bill:
            return self._respond(session, "No billing record found.", Intent.BILLING)
        return self._respond(
            session,
            f"Invoice {bill['invoice_id']}: {bill['amount_due']} ({bill['status']}).",
            Intent.BILLING,
        )

    def _handoff_message(self, lang: Language, handoff: HandoffPayload, unknown: bool = False) -> str:
        prefix = "I don't know the answer to that. " if unknown else ""
        if handoff.is_after_hours:
            return f"{prefix}Our {handoff.target_team} is currently closed. I created a callback request for {handoff.callback_window}."
        return f"{prefix}I'm connecting you to our {handoff.target_team} with a summary of your conversation."

    def _respond(
        self,
        session: SessionState,
        text: str,
        intent: Intent,
        sources: Optional[List[str]] = None,
        handoff: Optional[HandoffPayload] = None,
        requires_confirmation: bool = False,
    ) -> AgentResponse:
        formatted, template = format_for_channel(text, session.channel)
        session.history.append({"role": "agent", "text": redact_pii(formatted)})
        return AgentResponse(
            text=formatted,
            intent=intent,
            language=session.language,
            sources=sources or [],
            handoff=handoff,
            whatsapp_template=template,
            requires_confirmation=requires_confirmation,
        )
