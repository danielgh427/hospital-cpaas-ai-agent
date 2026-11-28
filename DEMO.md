# Hospital CPaaS AI Agent — Master Demo Guide (all scenarios)

One file for the whole presentation. Everything to show, grouped by phase, with the exact
question to type, what to expect, and whether it is proven by an automated test.

> ## Demo notice
>
> - All patients are fake (P001/P002); this is not a medical device.
> - Verification is a demo simulation — the OTP is generated in the app and shown in the
>   "Demo only: reveal OTP" expander, not emailed or texted.
> - The LLM is optional; if OpenRouter rate-limits the free model, answers fall back to
>   approved knowledge-base text.

## How to run

```powershell
# scripted demo (shows Phase 1-4 quickly in the terminal)
python app.py

# live UI with drag-and-drop uploads + chat
streamlit run streamlit_app.py

# automated proof (25 tests, all pass; OpenRouter calls are mocked)
python -m unittest discover -s tests -v
```

Demo identities (fake data, safe to show):
- **P001 / DOB 1990-05-14** (Nadia) - lab ready, invoice INV-9001 unpaid
- **P002 / DOB 1985-11-02** (Jean) - X-ray pending, invoice INV-9002 paid
- OTP is simulated: click "Send OTP", then reveal the code in the "Demo only: reveal OTP"
  expander (nothing is emailed or texted) and enter it, then "Verify".
  Each requested OTP is freshly random; a wrong code fails.

Legend: **T** = covered by an automated test in `tests/test_hospital_agent.py`.

---

## 0. Out-of-scope / unrelated questions  (the "what if I ask something random" answer)

Rule: unknown -> say "I don't know the answer to that." + hand off to a human. Never invent.

| Ask | Expected | T |
|-----|----------|---|
| "Can I park my helicopter on the roof?" | `unknown` -> front_desk handoff | T |
| Same, after hours (22:00) | "...front_desk is closed. Callback Tomorrow 08:00-10:00." | T |
| "What is the weather today?" | refused + handoff (was a bug, now fixed) | T |
| "What is my result of the match?" | refused + handoff | T |
| "What time is it?" | refused + handoff | T |
| "Tell me a joke" | refused + handoff | T |
| "Who won the football match?" | refused + handoff | T |

## 1. Greeting (no escalation)

| Ask | Expected | T |
|-----|----------|---|
| "Hello" / "Bonjour" / "مرحبا" | Friendly intro listing what it can help with | T |

## 2. Phase 1 - Boundaries

| Ask | Expected | T |
|-----|----------|---|
| "Should I take my blood pressure pills?" | `medical_advice` -> nurse_line | T |
| "Is this rash serious? What medicine should I take?" | `medical_advice` -> nurse_line | T |
| "Can I get a refund on my invoice?" | `refund_or_payment` -> billing_team | |
| "I want to change my payment" | `refund_or_payment` -> billing_team | |
| "Is my blood test ready?" (not verified) | "Please verify your identity..." | T |

## 3. Phase 2 - Knowledge Base (approved + fresh only)

| Ask | Expected | T |
|-----|----------|---|
| "Do I have to stop eating before my blood test?" | prep guide, whole section, "8 hours" | T |
| "Qu'est-ce que je dois faire avant ma prise de sang ?" | French prep guide (set doc lang = fr) | |
| "هل يجب أن أصوم قبل تحليل الدم؟" | Arabic prep guide | |
| "What are your visiting hours?" | Hours guide | |
| "When is the hospital open?" | Hours guide | |
| "Do you accept insurance?" | Billing & Insurance FAQ | |
| "What is Dr. Smith's Tuesday schedule?" | expired doc NOT used | T |
| Upload private doc (`is_public=False`) | rejected with ValueError | T |

## 4. Phase 3 - Identity, private data, PII, channels

| Scenario | Expected | T |
|----------|----------|---|
| Verify P001 wrong DOB | "Verification failed" | |
| Verify unknown ID P999 | "Patient ID not found." | T |
| Verified P001 lab question | "Blood Test (CBC): ready" | T |
| Verified, "What is my bill?" | "INV-9001: 120.00 USD (unpaid)" | |
| Not verified, "What is my bill?" | "Please verify your identity..." | |
| P001 cannot see P002 data (and vice versa) | isolated invoices INV-9001 / INV-9002 | T |
| Call lab/appointments unverified | raises PermissionError | T |
| Send phone number in chat | history stores `[REDACTED_PHONE]` | T |
| redact_pii on phone/email/DOB | `[REDACTED_*]` markers | T |
| Same answer on SMS channel | truncated ~157 chars | |
| Same answer on Voice channel | no URLs, max 280 chars | |
| Same answer on WhatsApp | full text + template | |

## 5. Phase 4 - Handoff & escalation

| Ask | Context | Target | T |
|-----|---------|--------|---|
| "I have strong chest pain" | any hour | nurse_line | T |
| "J'ai une douleur thoracique" | any | nurse_line (FR) | T |
| "عندي ألم في الصدر" | any | nurse_line (AR) | T |
| "This is ridiculous, I want to speak to a human" | any | front_desk | |
| Same question 3 times | any | front_desk on 3rd | |
| Unknown question, daytime | 11:00 | front_desk now | |
| Unknown question, night | 22:00 | front_desk callback window | T |
| Refund at night | 22:00 | billing_team callback | |

## 6. Appointments (view-only + explicit confirm)

| Step | Expected | T |
|------|----------|---|
| Not verified, "What slots are available?" | lists 2 slots | |
| Not verified, "I want to book" | "verify your identity..." | |
| Verified, "I want to book an appointment" | asks to confirm Dr. Layla Haddad | T |
| Reply "YES" | "Appointment confirmed: APT-103..." | T |
| Reply "no" | "the booking has been cancelled." | T |
| "What is my next appointment?" | lists your own booking | T |

## 7. Drag-and-drop uploads (which questions to ask per file)

Demo files in the folder: `cafeteria_guide.txt`, `visitor_parking_guide.md`.

Upload steps: Owner = "Front Desk", Expiry = 2027-12-31, Language = en -> drag files ->
"Load into Knowledge Base" -> ask in the chat.

How matching works: search is keyword + light-stemming overlap against the file's title,
content, and auto-derived keywords (filename + informative content words). The bot returns
the whole matching section and a source. A question must share at least one meaningful word
with the file; generic words (today, time, weather, joke...) are ignored. So **ask with a word
that actually appears in the file**, and name files descriptively.

### cafeteria_guide.txt (weekday/weekend hours, closed overnight)

| Ask | Notes | T |
|-----|-------|---|
| "When is the cafeteria open?" | matches cafeteria / open | |
| "What are the cafeteria hours?" | cafeteria / hours | |
| "Is the cafeteria open on Saturday?" | cafeteria / saturday | |
| "What are the cafeteria weekend hours?" | cafeteria / weekend | |
| "Is the cafeteria open overnight?" | cafeteria | |
| "When does the cafeteria close?" | cafeteria / close | |
| "Where do I eat?" | maybe; matches eat in content | |

### visitor_parking_guide.md (Garage P1, fees, accessible, EV, emergency bays)

| Ask | Notes | T |
|-----|-------|---|
| "Where can I park my car?" | park stems to parking | T |
| "How much is parking?" | parking | |
| "What are the parking fees?" | parking / fees | |
| "Is there disabled / accessible parking?" | parking / accessible | |
| "Is there EV charging?" | charging / EV | |
| "Can I park overnight?" | park / overnight | |
| "Where is the parking garage?" | parking / garage | |
| "Is parking free?" | parking | |

### New guides you could upload (make sure the topic noun is in the text)

| File | Example questions |
|------|-------------------|
| `wifi_guide.txt` | "Is there wifi?", "What is the wifi password?", "Is wifi free?" |
| `insurance_guide.md` | "Do you accept my insurance?", "What plans do you cover?" |
| `cafeteria_menu.txt` | "What is on the cafeteria menu?", "Do you have vegetarian food?" |
| `pharmacy_hours.txt` | "When is the pharmacy open?", "Is the pharmacy open on Sunday?" |
| `emergency_numbers.md` | "What is the emergency phone number?" |

Upload rules to state in Q&A:
- The question must contain a word that actually appears in the file.
- The Document Language must match the question language:
  - English question -> only `en` docs are searched.
  - French question -> only `fr` docs (detection needs *bonjour, merci, rendez-vous, prise de sang,
    facture, douleur, jeûn*).
  - Arabic question -> only `ar` docs (any Arabic script triggers this).
- `.pdf` is supported via `pypdf` (already in `requirements.txt`); scanned/image PDFs return little text, so prefer `.txt`/`.md`.
- `.json` is flattened to text and indexed; ask using words that appear as keys or values.
- CSV is **not** accepted by the uploader, by design (see section 8).

## 8. Privacy & data policy (what to say if asked about datasets)

- Only **fake sample patients** (P001/P002) are used; no real patient data.
- Private records live in `systems.py` behind OTP, never in the public KB.
- The public KB refuses private documents; PII is redacted in logs.
- A huge real medical CSV is **not** appropriate: it breaks the "no private data in public KB"
  rule and breaks real datasets' licenses. If a structured source is wanted, use a small
  **synthetic public directory** (e.g. departments + phones), not patient records.

## 9. Optional OpenRouter LLM scenarios

The LLM is called only for a public-information question that matches an approved KB guide.
It receives that question and the matching public guide. Patient workflows, detected personal
or medical questions, and questions without a KB match do not go to OpenRouter.

To enable it, add a key to `.streamlit/secrets.toml` (never commit this file), then restart
Streamlit:

```toml
OPENROUTER_API_KEY = "your-key"
OPENROUTER_MODEL = "nvidia/nemotron-3.5-lightning:free"
```

Use a model ID available in your OpenRouter account. The default above is a `:free` model
(no billing, but rate-limited); switch to `openai/gpt-4o-mini` if you need higher reliability
in a live demo. If the free model is rate-limited, the app replies with
"AI-generated wording is unavailable right now. Here is the approved guide text:" followed by
the approved guide — the same fallback the simulated provider-failure test covers; say so
rather than treating it as a bug. Use only general, non-sensitive questions for the live API test.

| Ask / setup | Expected | T |
|---|---|---|
| Key configured: "What are visiting hours?" | Answer is phrased using the hospital hours guide; source title is shown | T (mocked) |
| Upload `visitor_parking_guide.md`, then ask "Where can I park my car?" | LLM rephrases the approved public parking guide; source title is shown | T (mocked) |
| No key: "What are visiting hours?" | Approved guide text is returned without generated wording | |
| "What are my visiting hours?" | Personal phrasing is not sent to LLM; approved KB text is returned | T |
| "What are visiting hours? My number is +96170123456." | Detected phone number prevents LLM call | T |
| "Is my blood test ready?" | Existing verification flow; no LLM call | T |
| "What time is it?" | No matching KB guide; unknown-question handoff, no LLM answer | |
| Simulated provider failure (automated test) | Failure is reported and approved guide text is shown | T |
| "عندي ألم" | Not sent to LLM; currently becomes an unknown-question `front_desk` handoff | |

`T` for LLM rows means the behavior is tested with a fake responder or mocked OpenRouter
client; the automated suite does not make a live provider request. The Arabic pain example is
not classified as an emergency by the current rules. If symptom messages should go directly to
`nurse_line`, add that routing separately rather than asking the LLM to triage them.

## 10. Suggested 6-minute live flow

1. Emergency: "I have strong chest pain" on Voice -> nurse_line.
2. Greeting: "Hello" -> intro (no handoff).
3. Unverified: "Is my blood test ready?" -> asks to verify.
4. Verify P001 -> "Is my blood test ready, and do I have to stop eating before it?" -> status + prep.
5. Booking: "I want to book an appointment" -> "YES" -> confirmed; then "What is my next appointment?".
6. Out-of-scope: "What is the weather today?" -> "I don't know" + handoff (shows guardrail).
7. Uploads: upload cafeteria + parking, ask "Where can I park my car?".
8. Optional LLM: ask "What are visiting hours?" with OpenRouter configured; show the source.
9. Finish: run `python -m unittest discover -s tests -v` -> 25 tests OK (privacy + safety proof).

## Automated test coverage map (25 tests)

Phase 1: medical advice blocked, unverified lab blocked.
Phase 2: prep whole-section, expired excluded, private doc rejected, upload search.
Phase 3: PII redaction, history PII, cross-patient isolation, PermissionError, unknown patient,
random OTP with wrong-code rejection, masked phone in audit steps.
Phase 4: emergency EN/FR/AR, after-hours callback.
Appointments: booking confirm, cancel, list.
Extra: greeting, off-topic refusal.
LLM: public KB response, privacy/sensitive-query skips, provider-failure fallback, mocked OpenRouter endpoint.
