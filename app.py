"""Demo runner for the Hospital CPaaS AI Agent (Everyday vs. Emergency)."""

from hospital_cpaas_agent import Channel, SessionState, SortingAgent


def run_demo() -> None:
    agent = SortingAgent()

    print("=== 1. Everyday Question (Verified Patient) ===")
    s1 = SessionState(session_id="sess-001", channel=Channel.WHATSAPP)
    otp = agent.identity.send_otp(s1, "P001")
    agent.identity.verify_otp_and_dob(s1, otp=otp, dob="1990-05-14")

    resp1 = agent.handle_message(s1, "Is my blood test ready, and do I have to stop eating before it?", current_hour=10)
    print(f"Agent ({resp1.language.value}): {resp1.text}")
    print(f"Sources: {resp1.sources} | Template: {resp1.whatsapp_template}\n")

    print("=== 2. Emergency Question (Immediate Nurse Handoff) ===")
    s2 = SessionState(session_id="sess-002", channel=Channel.VOICE)
    resp2 = agent.handle_message(s2, "I have strong chest pain after my surgery.", current_hour=23)
    print(f"Agent ({resp2.language.value}): {resp2.text}")
    if resp2.handoff:
        print(f"Handoff -> Team: {resp2.handoff.target_team} | Reason: {resp2.handoff.reason}")
        print(f"Summary: {resp2.handoff.summary}\n")


if __name__ == "__main__":
    run_demo()
