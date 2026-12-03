# Voice Pipeline

Cascaded pipeline: **Deepgram Flux (STT + turn detection) → OpenAI LLM → Cartesia TTS**, orchestrated by **Pipecat**, transported over **SmallWebRTC** (peer connection browser ↔ server) with **coturn** as relay fallback.

Why cascaded and not speech-to-speech: see [DECISIONS.md](DECISIONS.md) ADR-002.

## 1. Pipeline

One pipeline per interview session, built by `voice/application/pipeline_factory.py`.

```python
pipeline = Pipeline([
    transport.input(),                 # SmallWebRTC audio in
    flux_stt,                          # DeepgramFluxSTTService — emits transcripts + turn events
    rtvi,                              # RTVIProcessor — client messages/events
    interrupt_arbiter,                 # candidate barge-in always wins; defers agent interrupts
    speculative_turn,                  # pre-warms LLM on EagerEndOfTurn, commits on EndOfTurn
    context_aggregator.user(),         # adds final candidate turn to LLM context
    agent_switcher,                    # swaps system prompt + Cartesia voice per committed route
    llm,                               # Pipecat OpenAI LLM service (streaming)
    tts,                               # CartesiaTTSService (voice set per turn)
    transport.output(),                # SmallWebRTC audio out
    context_aggregator.assistant(),    # adds agent turn to context
])

task = PipelineTask(
    pipeline,
    params=PipelineParams(
        allow_interruptions=True,
        enable_metrics=True,
        enable_usage_metrics=True,
        audio_in_sample_rate=16000,
    ),
    observers=[RTVIObserver(rtvi), TurnLatencyObserver(...), TranscriptObserver(...)],
)
```

⚠ VERIFY: exact Pipecat class names, constructor params (Pipecat moved to `Settings(...)` objects for service config in recent versions), how Flux turn events surface (frames vs. event handlers), and the RTVI observer API. The pipeline *shape* above is the contract; adapt to the installed Pipecat version.

### 1.1 Custom processors (all in `voice/providers/pipecat/processors/`)

| Processor | Responsibility |
|---|---|
| `InterruptArbiter` | Handles candidate `StartOfTurn` (stop TTS immediately, set `barge_in_active`), gates Stress Tester interrupt requests, buffers deferred interrupts |
| `SpeculativeTurnProcessor` | On `EagerEndOfTurn`: asks interview router for the next speaker, starts a speculative LLM stream; on `TurnResumed`: cancels; on `EndOfTurn`: commits or restarts |
| `AgentSwitcher` | Applies the committed route: sets system prompt (from `agents.public`), sets Cartesia voice ID, emits `agent.state` RTVI message |
| `TurnLatencyObserver` | Records timestamps per turn for latency metrics |
| `TranscriptObserver` | Emits transcript segments (with word timestamps) to `interview.public.append_transcript` via fire-and-forget |

Pipecat processors are **adapters**. Business decisions (who speaks, whether an interrupt is allowed) are pure functions in `interview/domain/` called through `interview.public`.

## 2. Turn-taking with Deepgram Flux

Flux combines transcription and end-of-turn detection, so **no Silero VAD and no separate turn analyzer** are used.

| Flux event | Meaning | Action |
|---|---|---|
| `StartOfTurn` | Candidate started speaking | If an agent is speaking → **barge-in**: stop TTS + cancel LLM immediately, mark agent turn as interrupted in transcript, `barge_in_active = True`, emit `agent.state` (listening). |
| `EagerEndOfTurn` | Candidate *probably* finished | If `eager_confidence ≥ SPECULATION_MIN_CONFIDENCE` (default 0.7): route + start speculative LLM (no audio yet). |
| `TurnResumed` | Candidate kept talking | Cancel speculative LLM; discard buffered tokens. |
| `EndOfTurn` | Candidate finished | `barge_in_active = False`. Commit speculation if valid, else start LLM now. Fire async: transcript write, evaluator scoring, checkpoint. |

Config: `FLUX_EAGER_EOT_THRESHOLD` (e.g. 0.5–0.6), `FLUX_EOT_THRESHOLD` (default ~0.7), `FLUX_EOT_TIMEOUT_MS`. Tune in Phase 1 with recorded test conversations; Indian English accents and code-switching (Hinglish) MUST be in the test set. Consider Flux key-term prompting for DSA vocabulary (e.g. "memoization", "Dijkstra", "trie", company names).

## 3. Speculative pre-warm (single path)

v5.0 pre-warmed two paths (Stress vs. Tech/HR). v6.0 pre-warms **one**:

- The route is decided from `InterviewState` **as of the last completed turn** (comfort history, phase, stress flags) plus cheap signals available at EagerEOT (phase timer, silence). The current answer's quality score is not yet known — it's computed asynchronously by the evaluator and affects the *next* routing decision. This one-turn lag is acceptable for the Stress Tester rule ("> 0.85 for ≥ 2 consecutive turns").
- Speculative call uses the same model as the committed call (`LLM_MODEL_SPOKEN`) so a commit can stream directly. If cost becomes an issue, gate on higher eager confidence rather than switching models.

### Commit rule at `EndOfTurn`
1. If the final transcript equals the eager transcript (normalized: lowercase, punctuation stripped) → **commit**: flush buffered tokens to TTS, keep streaming.
2. Else if final transcript only appends ≤ 3 filler words ("um", "yeah", "so") → commit.
3. Else → cancel speculation, start a fresh LLM call with the final transcript.

Track `speculation_hit_rate` per session. Target ≥ 60 %.

## 4. Interrupt Arbiter

Two kinds of interruption can collide:
- **Candidate barge-in** (hardware layer: Flux `StartOfTurn` while an agent speaks).
- **Agent interrupt** (software layer: Stress Tester cuts in on an overlong candidate answer).

**Candidate always wins.** One in-process lock, no distributed state.

```python
class InterruptArbiter(FrameProcessor):
    def __init__(self, interview: InterviewFacade):
        self._barge_in = asyncio.Event()
        self._deferred_stress: StressInterrupt | None = None

    async def on_candidate_start_of_turn(self) -> None:
        self._barge_in.set()
        await self.push_interruption()                 # Pipecat interruption: stops TTS + LLM downstream
        fire_and_forget(self._interview.record_barge_in(...))

    async def on_candidate_end_of_turn(self) -> Route | None:
        self._barge_in.clear()
        if self._deferred_stress:
            pending, self._deferred_stress = self._deferred_stress, None
            if self._interview.stress_still_warranted(pending):   # pure rule on current state
                return Route.stress(pending)
        return None                                    # fall through to normal routing

    async def request_stress_interrupt(self, req: StressInterrupt) -> Literal["execute", "deferred"]:
        if self._barge_in.is_set():
            self._deferred_stress = req                # buffer, don't discard
            fire_and_forget(self._interview.record_thought(deferred=req))
            return "deferred"
        return "execute"
```

### When may the Stress Tester interrupt the candidate mid-answer?
All must hold (pure function `can_stress_interrupt(state, now)` in `interview/domain/rules.py`):
- Candidate has been speaking > `STRESS_LONG_ANSWER_MS` (default 75 s) **or** comfort rule met,
- `comfort_level > 0.85` for ≥ 2 consecutive completed turns,
- `stress_applied == False` since the last non-stress agent turn,
- Not in coding phase with editor focused,
- Mode allows it (Full Panel, Blitz).

Agent-initiated interrupt mechanics: inject the Stress Tester turn while the candidate is talking; the client keeps capturing mic. If the candidate continues talking over the agent for > 1 s, it becomes a barge-in (candidate wins).

## 5. Agent switching

- One LLM service, one TTS service per session. Agent switching = per-turn context switching:
  - System prompt for the committed agent from `agents.public.build_system_prompt(agent, state_snapshot)`.
  - Shared full transcript as conversation history (each prior turn labelled with speaker role).
  - Cartesia voice ID updated before the first TTS chunk of the turn. ⚠ VERIFY the supported way to change voice per turn in the installed Pipecat version (settings update frame vs. service method).
- No parallel TTS streams. Only one agent speaks at a time.

## 6. Realtime messages to the client (RTVI)

Custom server→client messages (sent via RTVI server messages over the WebRTC data channel). Full schema in [API.md](API.md#3-realtime-messages-rtvi).

- `agent.state` — `{agent, pose, speaking, ts_ms}` on every route commit, speaking start/stop, pose change.
- `phase.change` — `{phase, ts_ms}`.
- `metrics.update` — `{confidence, clarity, technical_accuracy, ts_ms}` after each evaluator result.
- `code.open` / `code.result` — open editor with problem; execution results.
- `session.notice` — degradation banners.
- `tts.fallback` — text to speak with browser TTS when Cartesia is down.

Built-in RTVI events (user/bot transcription, bot started/stopped speaking) drive captions and lip-sync timing.

## 7. Latency budget

Measured from Flux `EndOfTurn` to first audio byte leaving the server (`NFR-LAT-1`). Client playout adds network one-way + jitter buffer.

| Stage | Committed speculation | No speculation |
|---|---|---|
| Router decision (in-process) | < 5 ms (already done at EagerEOT) | < 5 ms |
| LLM time to first token | ~0 ms (already streaming) | 250–600 ms (model + region dependent) |
| TTS time to first byte | 40–150 ms (+ network) | 40–150 ms |
| Server → client | 20–150 ms (region dependent) | same |
| **Target** | **< 400 ms** | **< 800 ms** |

### Region decision (Phase 1 task)
Deepgram, OpenAI and Cartesia are mostly served from the US. Deploy the Phase 1 pipeline to EC2 in **`ap-south-1` (Mumbai)** and **`us-east-1`**, run the latency harness ([TESTING.md](TESTING.md#3-latency-benchmarks)) from a laptop in India, and choose the region with the lower **end-to-end** P50/P95 (candidate stops speaking → hears audio). Record the result in DECISIONS.md.

## 8. Transport & NAT traversal

- `SmallWebRTCTransport` server side; `@pipecat-ai/small-webrtc-transport` client side.
- Signaling: client POSTs SDP offer to `POST /api/v1/sessions/{id}/webrtc/offer`; server returns answer. ICE candidate trickling via the PATCH endpoint if the installed Pipecat version uses it. ⚠ VERIFY Pipecat's SmallWebRTC request handler API and mount it in `voice/api/router.py`.
- ICE servers returned by `POST /sessions`:
  - `stun:turn.<domain>:3478`
  - `turn:turn.<domain>:3478?transport=udp`
  - `turns:turn.<domain>:443?transport=tcp` (for restrictive campus networks)
- TURN credentials are **ephemeral** (coturn `use-auth-secret` / TURN REST scheme): `username = <expiry_unix>:<session_id>`, `credential = base64(HMAC-SHA1(TURN_SHARED_SECRET, username))`, TTL 2 h. The same ICE config is passed to the server-side peer connection.
- Audio: Opus, mono. Browser constraints: `echoCancellation`, `noiseSuppression`, `autoGainControl` all `true` (reduces false barge-ins from speaker echo). Recommend headphones in the UI mic-check step.

## 9. Silence handling

- `silence_duration_ms` tracked from `EndOfTurn` of the agent's question.
- At `SILENCE_NUDGE_MS` (default 8000): HR Manager breather ("Take your time — would it help to think out loud?"). Never the Stress Tester.
- At `SILENCE_SKIP_MS` (default 30000): current agent offers to move on.

## 10. Lip-sync data source

The client derives mouth amplitude from the **received bot audio track** using a Web Audio `AnalyserNode` (RMS per animation frame) and applies it to the currently speaking avatar. The server only sends *which* agent is speaking and its pose. No per-frame data goes over the data channel. See [FRONTEND.md](FRONTEND.md#6-lip-sync).

## 11. Verified against Pipecat 1.17.0 (resolves the ⚠ VERIFY items above)

Read from the installed source. Where this section and §1–§8 differ, **this section wins**.

**Imports** (service packages' `__init__` are empty — import full paths):
`pipecat.pipeline.pipeline.Pipeline`, `pipecat.pipeline.worker.{PipelineWorker, PipelineParams}` (`PipelineTask` is a deprecated alias), `pipecat.workers.runner.WorkerRunner` (construct with `handle_sigint=False` inside FastAPI), `pipecat.processors.frame_processor.{FrameProcessor, FrameDirection}`, `pipecat.services.deepgram.flux.stt.DeepgramFluxSTTService`, `pipecat.services.cartesia.tts.CartesiaTTSService`, `pipecat.services.openai.llm.OpenAILLMService`, `pipecat.processors.aggregators.llm_context.LLMContext`, `pipecat.processors.aggregators.llm_response_universal.{LLMContextAggregatorPair, LLMUserAggregatorParams}`, `pipecat.processors.frameworks.rtvi.{RTVIProcessor, RTVIObserver, RTVIServerMessageFrame, RTVIClientMessageFrame}`, `pipecat.transports.smallwebrtc.{connection.SmallWebRTCConnection, connection.IceServer, request_handler.SmallWebRTCRequestHandler, request_handler.SmallWebRTCRequest, request_handler.SmallWebRTCPatchRequest, request_handler.IceCandidate, transport.SmallWebRTCTransport}`, `pipecat.transports.base_transport.TransportParams`, test harness `pipecat.tests.utils.{run_test, SleepFrame}`.

**Differences from §1:**
- `PipelineParams` has **no `allow_interruptions`** (fields: `audio_in_sample_rate`, `audio_out_sample_rate`, `enable_metrics`, `enable_usage_metrics`, …). Interruptions come from user-turn strategies; Flux's `should_interrupt=True` (default) + its recommended `ExternalUserTurnStrategies` make the user aggregator `broadcast_interruption()` on `StartOfTurn`.
- Service config uses `Service.Settings(...)` dataclasses (`settings=`), not `model=`/`voice_id=`/`params=` (deprecated).
- `PipelineWorker` auto-adds `RTVIProcessor` + `RTVIObserver` (`enable_rtvi=None` → on) and answers `client-ready` with `bot-ready`. If you add RTVI yourself, add **both** the processor (in the pipeline) and the observer.
- No `StartInterruptionFrame`/`BotInterruptionFrame`: use `InterruptionFrame` or `FrameProcessor.broadcast_interruption()`.
- No `OpenAILLMContext`: use `LLMContext` + `LLMContextAggregatorPair`. System prompt per turn: `LLMUpdateSettingsFrame(delta=OpenAILLMService.Settings(system_instruction=...))` (a leading `system` message in the context is deprecated). Trigger a completion: `LLMRunFrame()` or `LLMMessagesAppendFrame(messages, run_llm=True)`.

**Deepgram Flux:** `DeepgramFluxSTTService(api_key=..., mip_opt_out=True, should_interrupt=True, enable_eager_end_of_turn=True, settings=DeepgramFluxSTTService.Settings(model=..., eager_eot_threshold=..., eot_threshold=..., eot_timeout_ms=..., keyterm=[...]))`. Turn events surface as **event handlers** `on_start_of_turn(service, transcript)`, `on_eager_end_of_turn(service, transcript)`, `on_turn_resumed(service)`, `on_end_of_turn(service, transcript)`, `on_update`, plus frames: `StartOfTurn` → `ProposedUserStartedSpeakingFrame` (→ `UserStartedSpeakingFrame` + interruption via aggregator); `EagerEndOfTurn` → `EagerTranscriptionFrame` (only with `enable_eager_end_of_turn=True`); `TurnResumed` → `UserTurnResponseCancelFrame`; `EndOfTurn` → `TranscriptionFrame(finalized=True)` then `ProposedUserStoppedSpeakingFrame`. Eager confidence and word timings are only in the raw Flux payload on `frame.result` (`result["words"][i]` has `word`/`confidence`; start/end presence must be confirmed on a live payload — the word-timing extraction must tolerate missing times). `enable_eager_end_of_turn` and `vad_force_turn_endpoint` are mutually exclusive.

**Cartesia:** `CartesiaTTSService(api_key=..., settings=CartesiaTTSService.Settings(model=..., voice=<voice_id>))`. Per-turn voice switch: push `TTSUpdateSettingsFrame(delta=CartesiaTTSService.Settings(voice=<voice_id>))` before the turn's text (ordered control frame; Cartesia flushes and opens a new context). Word timestamps are on by default (`TTSTextFrame` per word).

**SmallWebRTC signaling:** `SmallWebRTCRequestHandler(ice_servers=[IceServer(urls=..., username=..., credential=...)])`; `await handler.handle_web_request(SmallWebRTCRequest(sdp, type, pc_id, restart_pc, request_data), callback)` returns `{"sdp", "type", "pc_id"}` and calls `callback(connection)` only for a **new** `pc_id` (known `pc_id` → renegotiate; exceptions in the callback are logged and swallowed). `await handler.handle_patch_request(SmallWebRTCPatchRequest(pc_id, [IceCandidate(candidate, sdp_mid, sdp_mline_index)]))`. Transport: `SmallWebRTCTransport(webrtc_connection=conn, params=TransportParams(audio_in_enabled=True, audio_out_enabled=True))`; events `on_client_connected`, `on_client_disconnected`, `on_app_message` (the docstring's `on_client_message` name is wrong). Call `await handler.close()` on shutdown.

**RTVI:** custom server message = push `RTVIServerMessageFrame(data=<ServerMessage dict>)` (or `await rtvi.send_server_message(data)`); wire form `{"label":"rtvi-ai","type":"server-message","data":...}`. Client messages arrive via `@rtvi.event_handler("on_client_message")` with `RTVI.ClientMessage(msg_id, type, data)` where `type` = our `ClientMessage.type` and `data` = remaining fields (see API.md §4.1).

**Observers:** subclass `pipecat.observers.base_observer.BaseObserver`, implement `async def on_push_frame(self, data: FramePushed)` (`data.source/destination/frame/direction/timestamp/first_push`); handle each frame once via `data.first_push`.

### 11.1 Implementation notes (as built)

- **Pipeline shape (actual):** transport.input → Flux STT → RTVI → `InterruptArbiter` → speculation (Pipecat's `EagerUserTurnStopStrategy` with our `SpeculationMatchPolicy` = the §3 commit rule) → user aggregator → `AgentSwitcher` → LLM → `SpokenGuardrail` (markdown/handoff strip, word cap, stress deny-list via `agents.public.postprocess_spoken`) → TTS → transport.output → assistant aggregator, plus a `SilenceTimer`; observers: RTVI, `TurnLatencyObserver`, `TranscriptObserver`, `UsageObserver` (LLM tokens / TTS chars → `interview.add_usage`, NFR-COST-1). With `enable_eager_end_of_turn=True` Flux recommends the **eager** user-turn strategies (not `ExternalUserTurnStrategies`).
- **Ports, not facades, in providers:** Pipecat processors (providers layer) may not import other modules, so they talk to the interview through voice's own `TurnRouter` port (`application/turn_router.py` adapts `InterviewFacade`) and to agents through `SpokenPolicy`.
- **RTVI server messages** (`RTVIServerMessageFrame`) are queued **upstream** from our processors because `RTVIProcessor` sits upstream of them.
- **Flux payload (verified against pipecat 1.17 + deepgram-sdk 7):** `end_of_turn_confidence` is top-level; each `words[i]` has `word`, `confidence` and optional `start`/`end` in **seconds**, relative to the start of the Flux stream (the transcript observer converts to session ms; resume offsets are not yet applied). `audio_window_start/end` (s) and `trigger` are also present. Parsing lives only in `providers/pipecat/flux_payload.py`.
- **Degradation as built:** LLM retries 200/500/1200 ms honouring `Retry-After` (cap 60 s) then `llm_unavailable` + `thinking` pose; TTS first byte > `TTS_FIRST_BYTE_TIMEOUT_S` → interrupt + re-speak once → `tts.fallback` + `tts_fallback` notice (the timer currently starts at the first LLM token, so the budget includes LLM TTFT); STT errors → `stt_reconnecting`, unusable → `stt_unavailable`. **Deviation:** Pipecat's `WebsocketService` owns Flux reconnects (3 tries, backoff 1/2/2 s with current params) instead of ARCHITECTURE §6's 0.5/1/2 s, and the initial-connect 500 ms retry is not separately implemented (see OPEN_QUESTIONS OQ-4).
- **Deny-list** is checked on the accumulated reply after each streamed chunk; a hit interrupts, regenerates once with a stricter developer instruction, and drops a second hit silently. Text before the hit may already have been spoken.
