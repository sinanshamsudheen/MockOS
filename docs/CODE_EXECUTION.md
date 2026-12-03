# Code Execution

Ground-truth evaluation of candidate code using a **self-hosted Piston** sandbox. Owned by the `code_exec` module.

## 1. Deployment

- Piston runs as a container in the same Docker Compose project on EC2. Piston requires `privileged: true` (it uses isolate/cgroups internally).
- **Network:** Piston is on an internal Docker network only (`internal: true`), reachable by `mockos-server` at `http://piston:2000`. No published ports. No outbound internet from the network.
- Languages installed at build/first boot via Piston's package manager: Python, Java, C++ (gcc), C (gcc), JavaScript (Node), Go. Versions pinned in `infrastructure/compose/piston-packages.txt` and installed by an init script.
- Resource limits (Piston config / env): run timeout 3 s, compile timeout 10 s, memory 256 MB, max processes 64, output size 64 KB. Container-level: `cpus: 1.5`, `mem_limit: 2g`.
- `restart: unless-stopped`. Health checked by `/readyz`.

## 2. Problem format

**stdin/stdout problems only.** Each test case provides `stdin` and an `expected` stdout. This avoids per-language function-call harnesses.

- Starter code per language reads input and calls a `solve(...)` function the candidate fills in; the reading/printing scaffold is provided so candidates focus on logic.
- Output comparison: trim trailing whitespace per line; optional per-problem checker type: `exact` | `tokens` | `float(1e-6)` | `unordered_lines`.

Problem authoring lives in `server/seeds/problems/<slug>/`:
```
problem.yaml            # title, difficulty, tags, companies, limits, expected_complexity, checker
statement.md
starter/{python,java,cpp,c,javascript,go}.*
tests/visible/*.in|*.out
tests/hidden/*.in|*.out # names become test names (e.g. empty_array.in)
tests/scale/n1e3.in …   # optional size classes for complexity profiling
```
A seed loader validates and upserts problems. Reference solutions (`solutions/`) are run in CI against all tests to verify the tests themselves.

## 3. Execution flow

1. `POST /sessions/{id}/code/submit {language, source}` (source ≤ 64 KB).
2. Validate session active + phase is CODING + rate limit (≤ 1 run/submit per 2 s per session).
3. Insert `code_submissions` (status pending), return quickly.
4. Execute: one Piston `/api/v2/execute` call per test case, concurrency ≤ 4, using `httpx.AsyncClient` with tenacity retries on connection errors only (never retry on a timeout verdict).
5. Aggregate per-test verdicts: `pass | wrong_answer | runtime_error | timeout | compile_error`.
6. Persist result; send RTVI `code.result`; call `interview.public.inject_code_result(session_id, summary)`.
7. Router prioritises the Technical Lead on the next turn (see AI_AGENTS.md §4).

If total execution exceeds 1.5 s, the Technical Lead says a short holding line ("Running your tests now…") and continues verbally; the result is injected when ready.

## 4. LLM injection format

```
<code_result>
CODE_RESULT: 8/12 hidden tests passed.
FAILING: empty_array (wrong_answer), all_negatives (wrong_answer), single_element (runtime_error: IndexError), duplicates (wrong_answer).
STUDENT_CLAIMED_COMPLEXITY: O(n log n)
OBSERVED_SCALING: roughly quadratic (n=1e3: 4 ms, n=1e4: 380 ms, n=1e5: timeout)
COMPILE_OR_RUNTIME_ERRORS: none
</code_result>
```
- Failing test **names** are shared with the agent; hidden inputs/outputs are **not** shared with the agent or the candidate.
- `STUDENT_CLAIMED_COMPLEXITY` comes from the evaluator's extracted `claims` (AI_AGENTS.md §6.1).
- `OBSERVED_SCALING` only when the problem has scale tests. Computed by fitting log(time) vs log(n) slope: < 1.3 → "linear-ish", 1.3–1.7 → "n log n-ish", > 1.7 → "quadratic or worse". Present as *observed*, never as proof. This is best-effort (timing noise) — run scale tests 3× and take the median.

Grounding requirement (FR-CODE-4): the Technical Lead's next turn must reference at least one failing test or the scaling observation. Checked by an eval (TESTING.md).

## 5. Security

- Candidate code is untrusted. It never runs in the API container.
- Piston has no internet egress and no access to secrets or the Docker socket.
- Stdout/stderr returned to the client are truncated (4 KB) and HTML-escaped by the UI.
- Source is wrapped in `<code>` delimiters when shown to any LLM, with the data-not-instructions rule.
