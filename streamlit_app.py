"""Streamlit UI with drag-and-drop hospital KB upload and live multilingual chat."""

from datetime import date
import json
import os
import re
import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError

from hospital_cpaas_agent import (
    Channel,
    KBDocument,
    Language,
    SessionState,
    SortingAgent,
)
from hospital_cpaas_agent.llm import OpenRouterKnowledgeBaseResponder

from hospital_cpaas_agent.guardrails import STOPWORDS
from hospital_cpaas_agent.systems import _mask_phone


def _setting(name: str, default: str = "") -> str:
    try:
        value = st.secrets.get(name)
    except StreamlitSecretNotFoundError:
        value = None
    return value or os.getenv(name, default)


def _derive_keywords(filename: str, text: str, limit: int = 15) -> list[str]:
    """Filename tokens plus the most informative content words, so uploads are searchable."""
    tokens = re.findall(r"[\w\u0600-\u06FF]+", f"{filename} {text}".lower())
    keywords: list[str] = []
    for tok in tokens:
        if len(tok) > 3 and tok not in STOPWORDS and tok not in keywords:
            keywords.append(tok)
    return keywords[:limit]


st.set_page_config(page_title="Hospital CPaaS AI Agent", page_icon="🏥", layout="wide")
st.title("🏥 Hospital CPaaS AI Agent")

if "agent" not in st.session_state:
    api_key = _setting("OPENROUTER_API_KEY")
    responder = (
        OpenRouterKnowledgeBaseResponder(
            api_key=api_key,
            model=_setting("OPENROUTER_MODEL", "openai/gpt-4o-mini"),
        )
        if api_key
        else None
    )
    st.session_state.agent = SortingAgent(llm_responder=responder)
if "chat_session" not in st.session_state:
    st.session_state.chat_session = SessionState(session_id="ui-001", channel=Channel.WHATSAPP)
if "messages" not in st.session_state:
    st.session_state.messages = []

agent: SortingAgent = st.session_state.agent
chat_session: SessionState = st.session_state.chat_session

with st.sidebar:
    st.header("Channel & Identity")
    st.caption(
        "Eligible public questions and approved guide text are sent to OpenRouter."
        if agent.llm_responder
        else "LLM disabled: answers use approved KB text."
    )
    st.caption("Patient-specific, detected-PII, and medical questions are not sent to the LLM.")
    channel_val = st.selectbox("Channel", [c.value for c in Channel], index=0)
    chat_session.channel = Channel(channel_val)

    st.subheader("Patient Verification")
    patient_id = st.text_input("Patient ID", value="P001")
    dob = st.text_input("Date of Birth (YYYY-MM-DD)", value="1990-05-14")
    if st.button("Send OTP"):
        try:
            otp = agent.identity.send_otp(chat_session, patient_id)
            st.session_state.pending_otp = otp
            st.info("OTP sent to the phone number on file.")
        except ValueError as exc:
            st.error(str(exc))

    otp_input = st.text_input("Enter OTP", value="", max_chars=6, type="password")
    if st.button("Verify"):
        pending = st.session_state.get("pending_otp")
        ok = pending is not None and agent.identity.verify_otp_and_dob(
            chat_session, otp=otp_input, dob=dob
        )
        if ok:
            st.success("Identity verified.")
            st.session_state.pending_otp = None
        else:
            st.error("Verification failed. Request a new OTP and check the code and DOB.")
    if chat_session.phone_on_file:
        st.caption(f"OTP delivered to: `{_mask_phone(chat_session.phone_on_file)}`")
    if st.session_state.get("pending_otp"):
        with st.expander("Demo only: reveal OTP"):
            st.code(st.session_state["pending_otp"])
    st.caption(f"Verified: **{chat_session.verified}**")

    st.divider()
    st.subheader("Upload Hospital Guides")
    owner = st.text_input("Document Owner", value="Hospital Admin")
    end_date = st.date_input("Expiry Date", value=date(2027, 12, 31))
    doc_lang = st.selectbox("Document Language", [l.value for l in Language], index=0)
    uploaded_files = st.file_uploader(
        "Drag and drop hospital files (.txt, .md, .json, .pdf)",
        type=["txt", "md", "json", "pdf"],
        accept_multiple_files=True,
    )

    if uploaded_files and st.button("Load into Knowledge Base"):
        for f in uploaded_files:
            text = ""
            if f.name.endswith(".pdf"):
                try:
                    from pypdf import PdfReader

                    reader = PdfReader(f)
                    text = "\n".join(page.extract_text() or "" for page in reader.pages)
                except ImportError:
                    st.error("Install `pypdf` to read PDF files: pip install pypdf")
                    continue
            elif f.name.endswith(".json"):
                data = json.load(f)
                text = json.dumps(data, ensure_ascii=False, indent=2)
            else:
                text = f.read().decode("utf-8", errors="ignore")

            doc = KBDocument(
                doc_id=f"upload-{f.name}",
                title=f.name,
                category="uploaded",
                language=Language(doc_lang),
                owner=owner,
                end_date=end_date,
                is_public=True,
                content=text.strip(),
                keywords=_derive_keywords(f.name, text),
            )
            agent.kb.add_document(doc)
        st.success(f"Loaded {len(uploaded_files)} file(s) into public Knowledge Base.")

for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])

if prompt := st.chat_input("Ask about appointments, lab results, bills, prep rules, or emergencies..."):
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    resp = agent.handle_message(chat_session, prompt)
    reply_md = resp.text
    if resp.sources:
        reply_md += f"\n\n*Sources: {', '.join(resp.sources)}*"
    if resp.handoff:
        reply_md += (
            f"\n\n> **Handoff to `{resp.handoff.target_team}`** — {resp.handoff.reason}"
        )

    st.session_state.messages.append({"role": "assistant", "content": reply_md})
    with st.chat_message("assistant"):
        st.markdown(reply_md)
