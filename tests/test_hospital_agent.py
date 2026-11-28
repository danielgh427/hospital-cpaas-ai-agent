"""Multilingual (EN/FR/AR) test suite covering Phases 1-4 of the Hospital CPaaS AI Agent."""

import unittest
from datetime import date
from types import SimpleNamespace
from unittest.mock import Mock, patch

from hospital_cpaas_agent import (
    Channel,
    Intent,
    KBDocument,
    Language,
    SessionState,
    SortingAgent,
)
from hospital_cpaas_agent.guardrails import redact_pii
from hospital_cpaas_agent.llm import (
    LLMProviderError,
    OpenRouterKnowledgeBaseResponder,
)
from hospital_cpaas_agent.systems import PermissionError


class FakeKBResponder:
    def __init__(self, answer: str = "LLM answer", error: Exception = None):
        self.calls = []
        self._answer = answer
        self._error = error

    def answer(self, question: str, source_title: str, source_text: str, language: str) -> str:
        self.calls.append((question, source_title, source_text, language))
        if self._error:
            raise self._error
        return self._answer


class TestHospitalCPaaSAgent(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = SortingAgent()

    def test_unverified_patient_cannot_access_lab_results(self) -> None:
        session = SessionState(session_id="t-1", channel=Channel.WHATSAPP)
        resp = self.agent.handle_message(session, "Is my blood test ready?", current_hour=10)
        self.assertEqual(resp.intent, Intent.LAB_STATUS)
        self.assertIn("verify your identity", resp.text.lower())
        self.assertNotIn("Blood Test Preparation Guide", resp.text)
        self.assertEqual(resp.sources, [])

    def test_verified_lab_status_does_not_include_unsolicited_prep_guide(self) -> None:
        session = SessionState(session_id="t-1-status", channel=Channel.WHATSAPP)
        otp = self.agent.identity.send_otp(session, "P001")
        self.assertTrue(self.agent.identity.verify_otp_and_dob(session, otp=otp, dob="1990-05-14"))

        resp = self.agent.handle_message(session, "Is my blood test ready?", current_hour=10)
        self.assertEqual(resp.intent, Intent.LAB_STATUS)
        self.assertIn("ready", resp.text.lower())
        self.assertNotIn("Blood Test Preparation Guide", resp.text)
        self.assertEqual(resp.sources, [])

    def test_verified_patient_gets_lab_status_and_whole_prep_guide(self) -> None:
        session = SessionState(session_id="t-2", channel=Channel.WHATSAPP)
        otp = self.agent.identity.send_otp(session, "P001")
        self.assertTrue(self.agent.identity.verify_otp_and_dob(session, otp=otp, dob="1990-05-14"))

        resp = self.agent.handle_message(
            session, "Is my blood test ready, and do I have to stop eating before it?", current_hour=10
        )
        self.assertEqual(resp.intent, Intent.LAB_STATUS)
        self.assertIn("ready", resp.text.lower())
        self.assertIn("8 hours", resp.text.lower())
        self.assertIn("Blood Test Preparation Guide", resp.sources)

    def test_emergency_handoff_english_french_arabic(self) -> None:
        for text, expected_lang in [
            ("I have strong chest pain", Language.EN),
            ("J'ai une douleur thoracique", Language.FR),
            ("عندي ألم في الصدر", Language.AR),
        ]:
            session = SessionState(session_id=f"em-{expected_lang.value}", channel=Channel.VOICE)
            resp = self.agent.handle_message(session, text, current_hour=23)
            self.assertEqual(resp.intent, Intent.EMERGENCY)
            self.assertEqual(resp.language, expected_lang)
            self.assertIsNotNone(resp.handoff)
            self.assertEqual(resp.handoff.target_team, "nurse_line")
            self.assertFalse(resp.handoff.is_after_hours)

    def test_medical_advice_is_blocked_and_handed_off(self) -> None:
        session = SessionState(session_id="t-med", channel=Channel.SMS)
        resp = self.agent.handle_message(session, "Is this rash serious? What medicine should I take?", current_hour=11)
        self.assertEqual(resp.intent, Intent.MEDICAL_ADVICE)
        self.assertIsNotNone(resp.handoff)
        self.assertEqual(resp.handoff.target_team, "nurse_line")

    def test_expired_kb_document_is_excluded_and_private_doc_rejected(self) -> None:
        hits = self.agent.kb.search("Dr. Smith Tuesday schedule", language=Language.EN, today=date(2026, 11, 25))
        self.assertNotIn("old-schedule-en", [doc.doc_id for doc, _ in hits])

        with self.assertRaises(ValueError):
            self.agent.kb.add_document(
                KBDocument(
                    doc_id="priv-1",
                    title="Private Patient File",
                    category="private",
                    language=Language.EN,
                    owner="Records",
                    end_date=date(2027, 1, 1),
                    is_public=False,
                    content="Confidential",
                )
            )

    def test_appointment_booking_requires_confirmation(self) -> None:
        session = SessionState(session_id="t-apt", channel=Channel.WHATSAPP)
        otp = self.agent.identity.send_otp(session, "P001")
        self.agent.identity.verify_otp_and_dob(session, otp=otp, dob="1990-05-14")

        resp1 = self.agent.handle_message(session, "I want to book an appointment", current_hour=10)
        self.assertTrue(resp1.requires_confirmation)

        resp2 = self.agent.handle_message(session, "YES", current_hour=10)
        self.assertIn("Appointment confirmed", resp2.text)

    def test_offtopic_questions_are_refused_not_answered_from_kb(self) -> None:
        for text in [
            "What is the weather today?",
            "What is my result of the match?",
            "What time is it?",
            "Tell me a joke",
            "Who won the football match?",
        ]:
            session = SessionState(session_id=f"off-{text}", channel=Channel.WHATSAPP)
            resp = self.agent.handle_message(session, text, current_hour=10)
            self.assertEqual(resp.intent, Intent.UNKNOWN, msg=text)
            self.assertIn("i don't know", resp.text.lower())
            self.assertIsNotNone(resp.handoff)

    def test_greeting_does_not_escalate(self) -> None:
        for text in ["Hello", "Bonjour", "مرحبا"]:
            session = SessionState(session_id=f"hi-{text}", channel=Channel.WHATSAPP)
            resp = self.agent.handle_message(session, text, current_hour=10)
            self.assertIsNone(resp.handoff, msg=text)
            help_words = {Language.EN: "help", Language.FR: "aider", Language.AR: "مساعدتك"}
            self.assertIn(help_words[resp.language], resp.text, msg=text)

    def test_booking_can_be_cancelled_and_listed(self) -> None:
        session = SessionState(session_id="t-cancel", channel=Channel.WHATSAPP)
        otp = self.agent.identity.send_otp(session, "P001")
        self.agent.identity.verify_otp_and_dob(session, otp=otp, dob="1990-05-14")

        self.agent.handle_message(session, "I want to book an appointment", current_hour=10)
        resp = self.agent.handle_message(session, "no", current_hour=10)
        self.assertIn("cancelled", resp.text.lower())
        self.assertIsNone(session.pending_action)

        listing = self.agent.handle_message(session, "What is my next appointment?", current_hour=10)
        self.assertIn("APT-101", listing.text)

    def test_uploaded_guide_answers_related_questions(self) -> None:
        self.agent.kb.add_document(
            KBDocument(
                doc_id="upload-parking",
                title="visitor_parking_guide.md",
                category="uploaded",
                language=Language.EN,
                owner="Front Desk",
                end_date=date(2027, 12, 31),
                is_public=True,
                content="Public visitor parking is available in Garage P1. Park at level 2 for EV charging.",
                keywords=["visitor", "parking", "guide", "garage"],
            )
        )
        session = SessionState(session_id="t-park", channel=Channel.WHATSAPP)
        resp = self.agent.handle_message(session, "Where can I park my car?", current_hour=10)
        self.assertEqual(resp.intent, Intent.PREP_AND_INFO)
        self.assertIn("Garage P1", resp.text)

    def test_llm_can_answer_benign_personalized_question_from_uploaded_public_guide(self) -> None:
        responder = FakeKBResponder("You can park in Garage P1.")
        agent = SortingAgent(llm_responder=responder)
        agent.kb.add_document(
            KBDocument(
                doc_id="upload-parking-llm",
                title="visitor_parking_guide.md",
                category="uploaded",
                language=Language.EN,
                owner="Front Desk",
                end_date=date(2027, 12, 31),
                is_public=True,
                content=(
                    "Public visitor parking is available in Garage P1. "
                    "Park at level 2 for EV charging."
                ),
                keywords=["visitor", "parking", "guide", "garage"],
            )
        )
        session = SessionState(session_id="t-llm-parking", channel=Channel.WHATSAPP)

        response = agent.handle_message(session, "Where can I park my car?", current_hour=10)

        self.assertIn("You can park in Garage P1.", response.text)
        self.assertEqual(response.sources, ["visitor_parking_guide.md"])
        self.assertEqual(len(responder.calls), 1)
        self.assertEqual(responder.calls[0][0], "Where can I park my car?")
        self.assertIn("Garage P1", responder.calls[0][2])

    def test_llm_rephrases_only_public_kb_answers(self) -> None:
        responder = FakeKBResponder("Visiting hours are 14:00 to 20:00.")
        agent = SortingAgent(llm_responder=responder)
        session = SessionState(session_id="t-llm-public", channel=Channel.WHATSAPP)

        response = agent.handle_message(session, "What are visiting hours?", current_hour=10)

        self.assertIn("Visiting hours are 14:00 to 20:00.", response.text)
        self.assertEqual(response.sources, ["Hospital Visiting & Opening Hours"])
        self.assertEqual(len(responder.calls), 1)
        self.assertIn("14:00 to 20:00", responder.calls[0][2])

    def test_llm_is_skipped_for_personal_questions(self) -> None:
        responder = FakeKBResponder()
        agent = SortingAgent(llm_responder=responder)
        session = SessionState(session_id="t-llm-private", channel=Channel.WHATSAPP)

        agent.handle_message(session, "What are my visiting hours?", current_hour=10)
        agent.handle_message(
            session,
            "What are visiting hours? My number is +96170123456.",
            current_hour=10,
        )
        agent.handle_message(
            session,
            "What are visiting hours for P001?",
            current_hour=10,
        )

        self.assertEqual(responder.calls, [])

    def test_llm_is_skipped_for_medical_and_patient_data_flows(self) -> None:
        responder = FakeKBResponder()
        agent = SortingAgent(llm_responder=responder)
        session = SessionState(session_id="t-llm-medical", channel=Channel.WHATSAPP)

        agent.handle_message(session, "What medicine should I take?", current_hour=10)
        agent.handle_message(session, "Is my blood test ready?", current_hour=10)

        self.assertEqual(responder.calls, [])

    def test_llm_is_skipped_for_prep_and_test_questions(self) -> None:
        responder = FakeKBResponder()
        agent = SortingAgent(llm_responder=responder)
        session = SessionState(session_id="t-llm-prep", channel=Channel.WHATSAPP)

        response = agent.handle_message(session, "Can I eat before the test?", current_hour=10)

        self.assertEqual(responder.calls, [])
        self.assertIn("8 hours", response.text.lower())
        self.assertEqual(response.sources, ["Blood Test Preparation Guide"])

    def test_llm_gate_rejects_emergency_and_advice_phrasings(self) -> None:
        responder = FakeKBResponder()
        agent = SortingAgent(llm_responder=responder)
        session = SessionState(session_id="t-llm-gate", channel=Channel.WHATSAPP)

        for question in (
            "What are your visiting hours when someone has chest pain?",
            "Is the parking safe for a patient with a fever?",
            "Est-ce que je peux jeûner avant mon examen ?",
            "هل يجب أن أصوم قبل التحليل؟",
        ):
            agent.handle_message(session, question, current_hour=10)

        self.assertEqual(responder.calls, [])


        responder = FakeKBResponder(error=LLMProviderError("provider unavailable"))
        agent = SortingAgent(llm_responder=responder)
        session = SessionState(session_id="t-llm-error", channel=Channel.WHATSAPP)

        response = agent.handle_message(session, "What are visiting hours?", current_hour=10)

        self.assertIn("AI-generated wording is unavailable", response.text)
        self.assertIn("14:00 to 20:00", response.text)
        self.assertEqual(response.sources, ["Hospital Visiting & Opening Hours"])

    def test_openai_responder_uses_question_and_approved_source_only(self) -> None:
        create = Mock(
            return_value=SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(content="Visiting hours are 14:00 to 20:00.")
                    )
                ]
            )
        )
        client = SimpleNamespace(
            chat=SimpleNamespace(completions=SimpleNamespace(create=create))
        )

        with patch("openai.OpenAI", return_value=client) as openai_client:
            responder = OpenRouterKnowledgeBaseResponder("test-key", model="test-model")
            answer = responder.answer(
                question="What are visiting hours?",
                source_title="Hospital Visiting & Opening Hours",
                source_text="Visiting hours are 14:00 to 20:00 daily.",
                language="en",
            )

        self.assertIn("14:00 to 20:00", answer)
        self.assertEqual(openai_client.call_args.kwargs["timeout"], 20.0)
        self.assertEqual(
            openai_client.call_args.kwargs["base_url"],
            "https://openrouter.ai/api/v1",
        )
        self.assertEqual(create.call_args.kwargs["model"], "test-model")
        self.assertIn("What are visiting hours?", create.call_args.kwargs["messages"][1]["content"])
        self.assertIn(
            "Visiting hours are 14:00 to 20:00 daily.",
            create.call_args.kwargs["messages"][1]["content"],
        )

    def test_pii_redaction_hides_phone_email_dob(self) -> None:
        dirty = "Call me at +96170123456 or 1990-05-14, email nadia@example.com"
        clean = redact_pii(dirty)
        self.assertNotIn("+96170123456", clean)
        self.assertNotIn("1990-05-14", clean)
        self.assertNotIn("nadia@example.com", clean)
        self.assertIn("[REDACTED_PHONE]", clean)
        self.assertIn("[REDACTED_EMAIL]", clean)

    def test_history_does_not_store_raw_pii(self) -> None:
        session = SessionState(session_id="t-pii", channel=Channel.WHATSAPP)
        self.agent.handle_message(session, "My phone is +96170123456, call me", current_hour=10)
        stored = " ".join(m["text"] for m in session.history)
        self.assertNotIn("+96170123456", stored)

    def test_patients_cannot_access_each_others_data(self) -> None:
        p1 = SessionState(session_id="p1", channel=Channel.WHATSAPP)
        otp = self.agent.identity.send_otp(p1, "P001")
        self.agent.identity.verify_otp_and_dob(p1, otp=otp, dob="1990-05-14")
        self.assertEqual(p1.patient_id, "P001")
        self.assertEqual(self.agent.billing.get_bill_status(p1)["invoice_id"], "INV-9001")

        p2 = SessionState(session_id="p2", channel=Channel.WHATSAPP)
        otp2 = self.agent.identity.send_otp(p2, "P002")
        self.agent.identity.verify_otp_and_dob(p2, otp=otp2, dob="1985-11-02")
        self.assertEqual(p2.patient_id, "P002")
        self.assertEqual(self.agent.billing.get_bill_status(p2)["invoice_id"], "INV-9002")

    def test_unverified_system_access_raises_permission_error(self) -> None:
        session = SessionState(session_id="t-perm", channel=Channel.WHATSAPP)
        with self.assertRaises(PermissionError):
            self.agent.lab.get_result_status(session)
        with self.assertRaises(PermissionError):
            self.agent.appointments.get_patient_appointments(session)

    def test_unknown_patient_id_rejected(self) -> None:
        session = SessionState(session_id="t-unknown", channel=Channel.WHATSAPP)
        with self.assertRaises(ValueError):
            self.agent.identity.send_otp(session, "P999")

    def test_otp_is_random_and_wrong_code_rejected(self) -> None:
        session = SessionState(session_id="t-otp", channel=Channel.WHATSAPP)
        otp = self.agent.identity.send_otp(session, "P001")
        self.assertRegex(otp, r"^\d{6}$")
        self.assertNotEqual(otp, "482910")
        wrong = "000000" if otp != "000000" else "111111"
        self.assertFalse(self.agent.identity.verify_otp_and_dob(session, otp=wrong, dob="1990-05-14"))
        self.assertFalse(session.verified)

    def test_otp_steps_mask_phone_number(self) -> None:
        session = SessionState(session_id="t-mask", channel=Channel.WHATSAPP)
        self.agent.identity.send_otp(session, "P001")
        steps = " ".join(session.steps_taken)
        self.assertNotIn("+96170123456", steps)
        self.assertIn("56", steps)

    def test_after_hours_unknown_creates_callback(self) -> None:
        session = SessionState(session_id="t-after", channel=Channel.WHATSAPP)
        resp = self.agent.handle_message(session, "Can I park my helicopter on the roof?", current_hour=22)
        self.assertEqual(resp.intent, Intent.UNKNOWN)
        self.assertIsNotNone(resp.handoff)
        self.assertTrue(resp.handoff.is_after_hours)
        self.assertEqual(resp.handoff.callback_window, "Tomorrow 08:00 - 10:00")


if __name__ == "__main__":
    unittest.main()
