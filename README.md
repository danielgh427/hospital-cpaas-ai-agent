# Hospital CPaaS AI Agent

**Live demo:** https://hospital-cpaas-ai-agent-hc6ye74arondumjzbcgog7.streamlit.app

> ## Demo notice
>
> - All patients are fake (P001/P002); this is not a medical device.
> - Verification is a demo simulation — the OTP is generated in the app and shown in the
>   "Demo only: reveal OTP" expander, not emailed or texted.
> - The LLM is optional; if OpenRouter rate-limits the free model, answers fall back to
>   approved knowledge-base text.

Full Python implementation of the **Hospital CPaaS AI Agent** case study across all four phases:

1. **Phase 1 · Building** (`hospital_cpaas_agent/systems.py`, `hospital_cpaas_agent/guardrails.py`):
   - Strict allowed/disallowed boundaries (no medical diagnosis, no dose advice, no refunds).
   - Simple per-system connectors (`AppointmentsSystem`, `LabSystem`, `BillingSystem`) that are view-only by default; appointment booking requires explicit confirmation.
2. **Phase 2 · Knowledge Base** (`hospital_cpaas_agent/knowledge_base.py`):
   - Every document has an `owner`, `end_date`, and `is_public` flag; expired documents are automatically excluded.
   - Prep guides are stored as whole sections (never cut in half) and searched via hybrid keyword + meaning similarity.
3. **Phase 3 · Runtime** (`hospital_cpaas_agent/guardrails.py`, `hospital_cpaas_agent/systems.py`):
   - Identity verification (`OTP + DOB`) required before any private patient data is returned.
   - Prompt-injection sanitization, PII redaction in logs, and channel-specific formatting (WhatsApp, SMS, Voice).
4. **Phase 4 · Handoff** (`hospital_cpaas_agent/agents.py`):
   - Immediate escalation on emergency keywords, angry tone, 3x repeated questions, or unknown queries.
   - Carries a full `HandoffPayload` summary and routes by topic, skill, and hours (with after-hours callback scheduling).

## Quick Start

```powershell
pip install -r requirements.txt
python -m unittest discover -s tests -v
python app.py                       # scripted CLI demo
streamlit run streamlit_app.py      # interactive UI
```

To verify a demo patient in the UI: enter Patient ID `P001`, date of birth `1990-05-14`,
click **Send OTP**, copy the code from the "Demo only: reveal OTP" expander, then
click **Verify**. No email or SMS is sent.

In the interactive UI you can upload `.txt`, `.md`, `.json`, or `.pdf` guides to
the knowledge base. PDF guides require `pypdf`, which is included in
`requirements.txt`.

## Optional LLM answers in Streamlit

The Streamlit app can use OpenRouter to rephrase answers only when an approved public
Knowledge Base document matches the question. Without a key, it continues to
return the approved document text. Emergencies, medical advice, patient-specific
lookups, and questions containing detected personal information are not sent to
the LLM. If generation fails or the free model is rate-limited by the provider,
the app says so and shows the approved source text instead.

Install the app dependencies with `pip install -r requirements.txt`, then set
`OPENROUTER_API_KEY` as an environment variable or in `.streamlit/secrets.toml`:

```toml
OPENROUTER_API_KEY = "your-openrouter-key"
OPENROUTER_MODEL = "nvidia/nemotron-3.5-lightning:free"
```

Use a model ID available in your OpenRouter account; the example above is a
zero-cost `:free` default and can be changed with `OPENROUTER_MODEL`. Free models
are rate-limited, so swap in a paid model such as `openai/gpt-4o-mini` for a
production demo; the app falls back to approved guide text when the provider
fails.

Never commit a real API key. Only use an external LLM with hospital information
after confirming that your provider and deployment meet your organization's
privacy and compliance requirements.
