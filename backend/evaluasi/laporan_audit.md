# RecipeMate final audit and evaluation

Evaluation run: 2026-12-04. Offline outputs are in `backend/output_tahap8/`; the manual scores are in `backend/output_tahap8/rubrik_penilaian_manual.csv`.

## Offline automated tests

- `python -m pytest -q tests`: **36 passed, 2 skipped** after adding the Gemini recipe-structure, pantry-status, allergy-filter, pantry-memory, and online-mode tests.
- The two skipped tests are opt-in live Gemini tests, not offline failures.
- The 87-item offline evaluation bank passed its built-in assertions: **87/87**. Its 35 recipe-level cuisine/diet/preference/exclusion filter checks all passed.
- This is a finite set of behavior checks, not a measure of general conversational or AI accuracy.
- The generated answer-grounding scan found **72/76** checked answers with no automatic grounding flag; four were flagged. The flags identify possible unsupported ingredient/substitution content and need review.

## Mock Gemini tests

Mock coverage ran as part of the offline pytest suite and passed:

- structured NLU parsing and multi-turn recipe reference;
- session context/history and allergy guardrails;
- retry recovery for transient provider errors and no-retry handling for 429 quota responses;
- online mode returns a user-visible error instead of a canned/template answer after Gemini failure;
- fallback after a provider error, with no error/key disclosure;
- local answer metadata remains `templat` when only Gemini NLU succeeded.

These tests verify integration behavior against controlled responses, not live model quality or availability.

The generated-recipe mock verifies the structured output schema, backend-owned availability flags (two owned ingredients green, an unmentioned ingredient red), ranking by owned ingredients, persistence through conversation restoration data, and rejection of an allergy-violating recipe. It does not claim that a live model will always produce recipes of this quality.

## Live Gemini tests

- A nonempty local `GEMINI_API_KEY` was detected without displaying or copying its value. The existing `backend/.env` was preserved. The configured `gemini-3.5-flash` model previously handled real provider requests.
- Following the online-mode/retry change, one fresh `/api/gemini-test` request returned sanitized HTTP 429 (`rate_limit`). `/api/health` then reported `gemini_enabled=true`, `online_mode_required=true`, `gemini_verified=false`, and a safe quota/rate-limit reason. No API key or raw provider exception was returned.
- Earlier real checks succeeded for structured NLU, structured pantry recipe generation, an end-to-end pantry chat, and a short contextual follow-up. Those earlier successes do not indicate that the quota is currently available.
- `test_live_gemini_multi_turn_connectivity`: **1 passed**. It verified a real pantry request followed by a contextual recipe follow-up.
- The requested full A/B/C live sequence was attempted before online mode was made mandatory but **did not complete**: the provider returned HTTP 429 on the second turn of Conversation A. At that time, the optional offline fallback was correctly attributed as `answer_by=templat`, `used_gemini=false`; Conversations B and C were not reached.
- The current API requires Gemini by default and surfaces provider failures as HTTP 503 with a safe, quota-specific detail instead of returning a local template.
- A 429 indicates a provider/account rate or usage limit, but the response does not identify which account quota (for example request rate or daily usage) was exceeded. That detail must be checked in Google AI Studio. No 100% accuracy or uninterrupted availability is claimed.

## Manual response-quality review

One reviewer scored 20 representative answers from the offline evaluation bank. Each score is 1–5. This convenience sample is not blinded or statistically representative.

| Dimension | Mean / 5 |
|---|---:|
| Relevance | 3.50 |
| Factual accuracy | 3.35 |
| Completeness | 3.20 |
| Language | 3.90 |

Sample IDs: T001, T002, T003, T011, T013, T021, T024, T030, T035, T039, T044, T050, T059, T065, T070, T078, T081, T082, T086, T087. Four of the 20 answers were marked with a hallucination/unsupported-claim concern in the rubric.

The review exposed meaningful limitations despite the automated pass: some “easy” or “soupy” recommendations are weak matches; several coconut-milk substitution lists include variants of the same ingredient; some recipe translations or measurements are malformed; and a few generated local steps mention ingredients not caught by the grounding scan. These are quality/data limitations, not evidence that the offline suite measures AI accuracy.

## Frontend verification

- TypeScript check (`tsc --noEmit`): passed.
- Production build (`npm run build`): passed.
- After the latest frontend change, the local app responded HTTP 200 on `http://127.0.0.1:5174/`; the status badge uses a quota-specific label when health reports `rate_limit`.
- Browser smoke checks: chat submit, quick replies, recipe cards/detail navigation, explore search/country filter, copy, regenerate, history restoration, new chat, delete chat, visible backend error, offline indicator, and a 390×844 mobile viewport were exercised.
- Browser checks ran in offline mode; they do not establish Gemini UI status with a live provider.
- The running UI's no-key state was manually checked: it displays “Gemini Perlu API Key” and shows the sanitized 503 message after chat submission. The generated recipe card's interactive ingredient toggles were verified by the backend mock and frontend build, not in a live Gemini browser session.

## Dependency/artifact compatibility

`requirements.txt` pins scikit-learn 1.6.1 to match the serialized TF-IDF and intent artifacts. The only installed Python available in the audit environment was 3.14 with scikit-learn 1.9.1, so tests ran against that mismatched environment and emitted `InconsistentVersionWarning` for the TF-IDF artifact. The local suite passed, but exact artifact loading under the pinned version was **not verified in this environment**. Use Python 3.12 and the pinned requirements for a matching runtime.

## Security and deployment scope

Gemini errors exposed by health/diagnostic APIs are reduced to safe categories; generated text is checked for API-key patterns. Chat and session endpoints reject non-loopback clients. There is no user authentication or per-user session ownership, so this remains a local/demo application and must not be published behind a reverse proxy or exposed to a network.
