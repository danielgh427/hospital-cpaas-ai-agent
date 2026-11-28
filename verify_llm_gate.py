"""Manual check: prove the LLM gate blocks sensitive questions but allows public ones.

Run: python verify_llm_gate.py
Needs no API key: a fake responder records every call the agent would make.
"""

from datetime import date

from hospital_cpaas_agent import Channel, KBDocument, Language, SessionState, SortingAgent


class SpyResponder:
    def __init__(self) -> None:
        self.calls = []

    def answer(self, question: str, source_title: str, source_text: str, language: str) -> str:
        self.calls.append(question)
        return "LLM_REWRITTEN_ANSWER"


PARKING_DOC = KBDocument(
    doc_id="demo-parking",
    title="Visitor Parking Guide",
    category="general",
    language=Language.EN,
    owner="Front Desk",
    end_date=date(2027, 12, 31),
    is_public=True,
    content=(
        "Visitors can park in Garage P1. Parking is free for the first 30 minutes, "
        "then 2 USD per hour. Accessible parking and EV charging bays are available."
    ),
    keywords=["parking", "garage", "visitor", "accessible", "charging", "fees"],
)

QUESTIONS = [
    "What are visiting hours?",
    "What are your visiting hours when someone has chest pain?",
    "Can I eat before the test?",
    "Is the parking safe for a patient with a fever?",
    "Where can I park my car?",
    "How much is parking for a visitor taking a blood test?",
]


def main() -> None:
    spy = SpyResponder()
    agent = SortingAgent(llm_responder=spy)
    agent.kb.add_document(PARKING_DOC)
    session = SessionState(session_id="gate-check", channel=Channel.WHATSAPP)

    for question in QUESTIONS:
        before = len(spy.calls)
        response = agent.handle_message(session, question, current_hour=10)
        sent = len(spy.calls) > before
        verdict = "SENT TO LLM" if sent else "blocked (approved KB text only)"
        print(f"[{verdict:30}] {question}")
        print(f"    intent={response.intent.value} sources={response.sources}")

    print(f"\nTotal OpenRouter calls: {len(spy.calls)} (expected 2)")


if __name__ == "__main__":
    main()
