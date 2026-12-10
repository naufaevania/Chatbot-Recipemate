> **Catatan:** laporan ini adalah audit versi Recipe-Mate-main *sebelum* digabung ke versi dengan gambar. Perilaku default (mode online-wajib, resep hasil Gemini) kini bersifat opsional; lihat README.

# RecipeMate Final Audit Report

Audit date: 2026-12-07

## Executive summary

RecipeMate is a substantial, working local application: the FastAPI backend, React frontend, SQLite memory, SVM intent model, recipe dataset, RAG/local fallback, Gemini integration, and conversational test suite are present. The frontend production build and TypeScript check pass. The baseline backend suite passes 36 tests and skips 2 opt-in live Gemini tests.

The main deployment blockers were public-host session restrictions, incomplete production environment support, missing container configuration, and a local `.env` file that contains a live-looking Gemini credential.

## Critical

- **Exposed credential file:** `backend/.env` contained a Gemini API key. It must be removed from the workspace and the key revoked/rotated. (The key has been blanked during remediation.)
- **Public deployment blocked:** chat and session routes were forcibly restricted to loopback clients, so a normal deployed frontend/backend could not use them.
- **SQLite path safety:** database startup did not create a missing parent directory for `RECIPEMATE_DB`.

## High priority

- No backend or frontend Docker/deployment configuration.
- Frontend API base URL support existed, but needed normalization and an explicit environment example/documentation.
- Numeric environment parsing could raise unhandled startup errors for invalid values.
- Error responses for unexpected backend exceptions were not explicitly standardized.
- Chat/session input length and ID constraints needed tightening.
- The README described local-only deployment and did not yet cover container or public-host deployment instructions.

## Medium priority

- Existing `node_modules`, virtual environments, build output, cache directories, and `.env` may be archived because ignore coverage was incomplete at repository-root level.
- `/api/gemini-test` returned a provider model response and safe code; it was already largely sanitized but should use the public sanitization path consistently.
- SQLite is suitable for a local/demo deployment, but persistent volumes are required and concurrent/high-volume hosting is out of scope.
- Live Gemini testing could not be performed from the baseline environment because the opt-in flag was not enabled.

## Optional

- Add UI retry actions for countries/history loading failures.
- Add user confirmation for deletion of conversations.
- Improve localization of some technical backend messages.

## Baseline validation

- Frontend `tsc --noEmit`: pass.
- Frontend `npm run build`: pass.
- Backend `pytest -q tests`: 36 passed, 2 skipped.
- Live Gemini tests: skipped because live credentials/opt-in flag were not authorized for a default run.
- The backend test environment initially loaded scikit-learn 1.9.1 against artifacts serialized with 1.6.1 and emitted `InconsistentVersionWarning`; the pinned requirements specify 1.6.1.

## Remediation status

- Added environment-safe parsing and remote-session opt-in configuration.
- Added SQLite parent-directory initialization.
- Added input limits for chat session IDs and recipe focus IDs.
- Added a sanitized global 500 response handler.
- Added backend and frontend Dockerfiles, Docker Compose, and frontend SPA nginx configuration.
- Added frontend API URL and backend proxy environment documentation.
- Blanked the committed/local Gemini credential and expanded secret/config ignore rules.
- Production `.env` and Gemini key handling are documented in the README.

## Post-change validation

- Backend: 37 passed, 2 live/integration tests skipped.
- Frontend TypeScript: pass.
- Frontend production build: pass.
- Live smoke test: `/api/health`, offline chat, and recipe search returned HTTP 200 successfully.
- Docker image/build validation: not executed because Docker is not installed in the current environment.
- Live Gemini verification: not executed because no valid credential was provided and opt-in live testing was not enabled.

## Credential security follow-up

- No real Gemini key remains in `backend/.env`; it is blank.
- `GEMINI_API_KEY` is read only from environment/process configuration in [backend/app/config.py](../backend/app/config.py).
- `.env`, `.env.*`, virtual environments, dependencies, build output, caches, SQLite files, and Docker build context exclusions are configured to prevent accidental source/deployment inclusion.
- `.env.example` contains placeholders and no credential value.
- Provider exceptions are redacted and diagnostics expose only sanitized error categories.
- Credential rotation is documented in [README.md](../README.md); rotation has not been claimed or performed by this audit.

## Anonymous session ownership follow-up

- New SQLite sessions have a random 128-bit owner token.
- The frontend stores the token locally and sends `X-RecipeMate-Owner`.
- The backend verifies ownership for chat follow-ups, regeneration, history listing, session restore, and deletion.
- Wrong or missing owner tokens return HTTP 403.
- Added tests for unauthorized restore, chat follow-up, and deletion.
- This mechanism protects against session-ID guessing and accidental cross-client access, but it is not real authentication. A token copied, exposed through XSS, or used on a shared browser can be abused.
- Sessions created before the owner-token migration may remain ownerless and intentionally require recreation rather than being claimed by an arbitrary client.

## Current test status

- Backend: **38 passed, 2 skipped** after the ownership implementation.
- Two skipped tests are opt-in live Gemini integrations.
- Frontend TypeScript: **pass**.
- Frontend production build: **pass**.
- Docker: **not build-verified** because Docker is unavailable in the current environment.
- Live Gemini: **not tested**; no credential or opt-in live configuration was provided.

## Container readiness follow-up

- Backend Dockerfile copies `app/` and `data/`, including recipes and model/data artifacts.
- Backend Dockerfile binds Uvicorn to `0.0.0.0` and uses `PORT` with a default of 8000.
- Backend Docker image should receive secrets only through environment variables or provider secret managers.
- Docker Compose persists SQLite in a named volume.
- Frontend Docker build accepts `VITE_API_URL` as a build argument and serves the Vite SPA through nginx.
- Docker remains unverified until a Docker-enabled host runs the exact commands in [README.md](../README.md).

## Deployment readiness

- **Local demo:** Ready, subject to normal local dependency setup.
- **Container deployment:** Prepared; build/image/database behavior remains unverified because Docker is unavailable.
- **Public production:** Not ready for real users until authentication/per-user authorization and credential rotation are configured. The anonymous owner-token mechanism is suitable for a public demo only.

## Manual steps still required

1. Revoke the previously exposed Gemini key from Google AI Studio and create a replacement key.
2. Configure the replacement key only through the backend environment or hosting secret manager.
3. Restart backend processes and verify `/api/gemini-test`.
4. Install Docker, then run `docker compose up --build -d`.
5. Configure exact public HTTPS origins in `CORS_ORIGINS` and `VITE_API_URL`.
6. Mount/preserve the SQLite volume or persistent disk.
7. For real-user production, add login and server-side per-user session authorization.
