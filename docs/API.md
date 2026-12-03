# API Contracts

Base URL: `https://api.<domain>/api/v1`. All JSON. OpenAPI served at `/openapi.json` (consumed by Kubb). Interactive docs at `/docs` in local env only.

## 1. Conventions

- **Auth:** `Authorization: Bearer <supabase_access_token>` on every endpoint except those marked *public*. Verified via Supabase JWKS (`shared/auth.py`). `sub` → `user_id`.
- **Errors:** RFC 9457 problem details:
  ```json
  { "type": "https://mockos.dev/errors/capacity_full", "title": "All interview rooms are busy",
    "status": 503, "code": "capacity_full", "detail": "...", "retry_after_s": 60 }
  ```
  `code` is a stable machine-readable string; the client switches on it.
- **IDs:** UUID strings. **Times:** ISO-8601 UTC for wall-clock; integer `*_ms` for session-relative.
- **Pagination:** `?limit=20&cursor=<opaque>` → `{ items: [...], next_cursor: string | null }`.
- **Operation IDs:** `<module>_<verb>_<noun>` (e.g. `interview_create_session`) so Kubb hook names are stable.
- **Versioning:** path prefix `/api/v1`. Breaking changes → `/api/v2` router.

## 2. Endpoints

### identity
| Method | Path | Description |
|---|---|---|
| GET | `/me` | Profile + onboarding status + access window |
| PUT | `/me/profile` | Create/update profile (onboarding) |
| PUT | `/me/consent` | `{corpus_consent: bool}` |
| POST | `/me/resume` | multipart PDF ≤ 2 MB → `{resume_id, parse_status}` |
| GET | `/me/resume` | Latest parsed resume |
| DELETE | `/me/resume` | Delete resume file + parsed data |
| DELETE | `/me` | Delete account and all data (requires `{confirm: "DELETE"}`) |
| POST | `/gift-codes/redeem` | `{code}` → extends `access_until` |

### interview
| Method | Path | Description |
|---|---|---|
| GET | `/modes` | Available modes, companies, branches, durations (*public*) |
| POST | `/sessions` | `{mode, company_slug?, branch, focus_topic?}` → `{session_id, ice_servers, expires_at}`. Errors: `capacity_full` (503), `session_already_active` (409), `access_expired` (403) |
| POST | `/sessions/{id}/webrtc/offer` | SDP offer → SDP answer (starts pipeline) |
| PATCH | `/sessions/{id}/webrtc/offer` | ICE candidates (if used by Pipecat version) |
| POST | `/sessions/{id}/end` | End session gracefully → triggers report |
| POST | `/sessions/{id}/resume` | Resume an `interrupted` session from checkpoint |
| GET | `/sessions` | List own sessions (paginated) |
| GET | `/sessions/{id}` | Session detail (status, mode, timings) |
| GET | `/sessions/{id}/transcript` | Full transcript (post-session) |
| DELETE | `/sessions/{id}` | Delete session and derived data |

### code_exec
| Method | Path | Description |
|---|---|---|
| GET | `/sessions/{id}/problem` | Current problem (statement, starter code, visible samples) |
| POST | `/sessions/{id}/code/run` | `{language, source}` → visible samples result |
| POST | `/sessions/{id}/code/submit` | `{language, source}` → hidden tests result; also injected into interview |
| GET | `/languages` | Supported languages + versions (*public*) |

Both run/submit return immediately with `{submission_id, status: "queued"}` if execution exceeds 1.5 s; final result arrives via RTVI `code.result` and `GET /submissions/{id}`.

### evaluation
| Method | Path | Description |
|---|---|---|
| GET | `/reports/{session_id}` | `{status, metrics, radar, moment_of_loss, narrative, annotated_transcript}` |
| GET | `/reports/{session_id}/ghost` | `{transcript, thought_events}` for Ghost Mode |
| POST | `/reports/{session_id}/share` | Create share token → `{url}` |
| DELETE | `/reports/{session_id}/share` | Revoke share |
| GET | `/share/{token}` | Read-only report (*public*, rate-limited, no PII beyond first name) |

### corpus
| Method | Path | Description |
|---|---|---|
| POST | `/contributions` | `{company_slug, round_type, raw_text}` → `{contribution_id, status, gift_code?}` |
| GET | `/contributions` | Own contributions |
| GET | `/admin/contributions?status=needs_review` | Admin |
| POST | `/admin/contributions/{id}/decision` | Admin: accept/reject |
| GET/PUT | `/admin/questions…` | Admin: question bank CRUD |

### ops
| Method | Path | Description |
|---|---|---|
| GET | `/healthz` | Liveness (*public*) |
| GET | `/readyz` | DB + Piston reachable (*public*, no details) |
| GET | `/admin/latency` | Aggregated latency stats (admin) |

## 3. Realtime messages (RTVI)

Sent over the WebRTC data channel using Pipecat RTVI. Custom messages use RTVI **server messages** with a `type` discriminator. Pydantic models in `voice/api/realtime_schemas.py` are the source of truth; a JSON Schema export (`server/schemas/realtime.json`) is generated in CI and turned into TS types for the client (`client/src/gen/realtime.ts`) — keep them in sync automatically, never by hand.

### Server → client

```ts
type ServerMessage =
  | { type: "agent.state"; agent: "technical" | "hr" | "stress"; pose: Pose; speaking: boolean; ts_ms: number }
  | { type: "phase.change"; phase: Phase; ends_at_ms: number; ts_ms: number }
  | { type: "metrics.update"; confidence: number; clarity: number; technical_accuracy: number; ts_ms: number }
  | { type: "code.open"; problem_id: string; ts_ms: number }
  | { type: "code.result"; submission_id: string; kind: "run" | "submit"; passed: number; total: number;
      failing: string[]; status: "ok" | "compile_error" | "runtime_error" | "timeout" | "execution_failed"; ts_ms: number }
  | { type: "session.notice"; level: "info" | "warning" | "error"; code: NoticeCode; message: string }
  | { type: "tts.fallback"; agent: AgentId; text: string }
  | { type: "session.ending"; reason: "time_limit" | "user" | "error"; in_ms: number };

type Pose = "idle" | "thinking" | "skeptical" | "impressed" | "aggressive" | "engaged" | "concerned";
type NoticeCode = "stt_unavailable" | "stt_reconnecting" | "tts_fallback" | "llm_unavailable"
                | "db_degraded" | "code_exec_slow" | "reconnecting";
```

### Client → server

```ts
type ClientMessage =
  | { type: "client.ready" }                        // scene + audio ready; server starts intro
  | { type: "editor.focus"; focused: boolean }      // suppresses stress interrupts while typing
  | { type: "candidate.request_repeat" }            // "could you repeat that?" button
  | { type: "candidate.end_session" };
```

Standard RTVI events used as-is: user/bot transcription (captions), bot started/stopped speaking (lip-sync gating), user started/stopped speaking.

## 4. Kubb setup (client)

```ts
// client/kubb.config.ts — verified against Kubb 5.29 (v5 replaced pluginOas with an adapter;
// `defineConfig` comes from the `kubb` package; plugins are versioned independently).
import { adapterOas } from "@kubb/adapter-oas";
import { pluginClient } from "@kubb/plugin-client";
import { pluginFaker } from "@kubb/plugin-faker";
import { pluginMsw } from "@kubb/plugin-msw";
import { pluginReactQuery } from "@kubb/plugin-react-query";
import { pluginTs } from "@kubb/plugin-ts";
import { pluginZod } from "@kubb/plugin-zod";
import { defineConfig } from "kubb/config";

export default defineConfig({
  input: process.env.OPENAPI_PATH ?? "../server/openapi.json",
  output: { path: "./src/gen/api", clean: true },
  adapter: adapterOas({ integerType: "number" }),
  plugins: [
    pluginTs(),
    pluginZod(),
    pluginClient({ importPath: "@/lib/http" }),   // our fetch client: Supabase bearer + problem+json → ApiError
    pluginReactQuery({ hooks: true }),
    pluginFaker({ seed: 42 }),                    // deterministic mock data
    pluginMsw({ handlers: true, parser: "faker" }), // MSW handlers for dev + tests
  ],
});
```
`src/lib/http.ts` implements Kubb's client contract (`client`, `Options`, `RequestResult`, `RequestConfig`, `ResponseErrorConfig`); `RequestResult.data` is typed from the operation's 2xx responses only. Realtime types: `pnpm gen:realtime` (json-schema-to-typescript) writes `src/gen/realtime.ts` from `server/schemas/realtime.json`; `pnpm generate` runs both.

**The contract files are committed** (since `feat(contract): api v1`):

- `server/openapi.json` — FastAPI OpenAPI (operation IDs = handler names, `<module>_<verb>_<noun>`; errors documented as `application/problem+json` with the `Problem` schema).
- `server/schemas/realtime.json` — JSON Schema (draft 2020-12) whose `$defs.ServerMessage` / `$defs.ClientMessage` are the discriminated (`type`) RTVI unions.

Both are produced by `cd server && uv run python scripts/export_contracts.py` (no env vars or network needed). `server-ci` re-exports and fails on any diff (and `tests/unit/contract` asserts the committed files equal a fresh export), so every API change MUST re-export in the same commit. After v1, change them **additively only**; a breaking change needs `/api/v2`. `client-ci` regenerates `src/gen` (`pnpm generate`) from the committed `server/openapi.json` + `server/schemas/realtime.json` and fails if that produces a diff.

### 4.1 Realtime wire format (Pipecat 1.17 RTVI)

- Server → client: `{"label": "rtvi-ai", "type": "server-message", "data": <ServerMessage>}`.
- Client → server: `{"label": "rtvi-ai", "type": "client-message", "id": "<id>", "data": {"t": "<ClientMessage.type>", "d": {<remaining fields>}}}` — i.e. `client.sendClientMessage("editor.focus", {focused: true})`.

### 4.2 Contract notes (v1)

- Report scales (as consumed by the client): `confidence`, `clarity`, radar scores and live `metrics.update` values are 0–1; `technical_accuracy_pct` is 0–100; `MomentOfLoss.drop` is rendered as a magnitude; `filler_spans` are character offsets into the turn `text` (end exclusive). The share URL is returned only by `POST /reports/{id}/share`; the report carries `shared: boolean`.

- WebRTC signaling routes live in the `voice` module (`voice_create_webrtc_offer`, `voice_add_ice_candidates`); bodies mirror Pipecat's `SmallWebRTCRequest` / `SmallWebRTCPatchRequest` (snake_case `pc_id`, `restart_pc`, `request_data`, `sdp_mid`, `sdp_mline_index`).
- `code/run` and `code/submit` always return `200` with a `SubmissionResponse`; `status` is `queued`/`running` when execution exceeds 1.5 s.
- `POST /sessions` may also return `429 daily_limit_reached` (SECURITY.md §3) and `503 maintenance` when `MAINTENANCE_MODE` is on.
- Admin question bank CRUD: `GET/POST /admin/questions`, `GET/PUT/DELETE /admin/questions/{id}`.
- Ops: `GET /admin/sessions/active-count` (deploy guard, INFRASTRUCTURE.md §4).
- Error codes added during implementation: `gift_code_redeemed` / `gift_code_expired` (409 on redeem), `profile_required` / 422 for consent or sessions before onboarding, `session_not_live` (409 ending a session whose pipeline never started), `wrong_phase` / `session_not_active` (409 on code run/submit outside the CODING phase), `daily_limit_reached` (429), `maintenance` (503).
- "Active session" for `session_already_active` / capacity means an attached live pipeline; a `created` session without a WebRTC connection does not count (daily limit still applies).
- `GET /share/{token}` returns metrics, radar, Moment of Loss and narrative but **never** the transcript (`annotated_transcript: null`), because spoken text can contain PII.
