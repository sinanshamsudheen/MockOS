# Question Corpus & RAG

Owned by the `corpus` module. Storage: `corpus` schema in Postgres with **pgvector** ([DATABASE.md](DATABASE.md#35-corpus-schema-corpus)).

## 1. What RAG is used for

1. **Question selection** — at phase start and when a topic is exhausted, retrieve candidate questions filtered by company, branch, round type and difficulty; the speaking agent gets ≤ 3 as optional context.
2. **Reference notes** — each question can carry "what a good answer covers", given to the Silent Evaluator to ground `completeness` and `technical_accuracy`.
3. **Company profiles** — not RAG: structured `corpus.companies.profile` JSON (phase plan, difficulty, radar baseline, behavioral framework such as Amazon Leadership Principles).

RAG is **never** on the critical audio path. Retrieval happens at phase boundaries and is cached in `InterviewState` (`upcoming_questions`), refreshed asynchronously.

## 2. Sources and legality

| Source | Status | How |
|---|---|---|
| Team-curated questions (written/paraphrased by the team) | ✅ Primary bootstrap | YAML files in a **private** repo/bucket → ingestion script |
| Consented session data | ✅ | PII-scrubbed Q/A pairs from sessions with `corpus_eligible = true` |
| Community contributions | ✅ | Contribution flow with quality gate |
| Reddit (r/developersIndia etc.) | ⚠ Only via the official Reddit API within its terms, paraphrased, no usernames | Manual/curated, low volume |
| GeeksforGeeks interview experiences, AmbitionBox | ❌ Do **not** bulk-scrape | Their terms generally restrict scraping. Use for *manual research only*: read, then write your own paraphrased questions into the curated set with a `reference` note |

The PRD v5 "bootstrap from GFG/AmbitionBox" is reinterpreted as **manual curation informed by** those sites, not automated scraping. This protects the project (and the "proprietary corpus" claim — scraped data isn't yours to own).

## 3. Ingestion pipeline

```
curated YAML / contribution / session
      │
      ▼
normalise (company slug, round type, branch, difficulty)  ── PydanticAI contribution_gate for free text
      │
      ▼
PII scrub (PydanticAI pii_scrubber + regex for emails/phones)  ── sessions & contributions only
      │
      ▼
dedupe: embedding cosine similarity > 0.92 with existing question in same company/round → merge (bump frequency)
      │
      ▼
embed (EMBEDDING_MODEL, batch ≤ 100) → upsert corpus.questions
```

- Ingestion jobs run as background tasks (`corpus.application` ingestion functions) or the operator CLI at the composition root: `uv run python -m mockos.cli corpus seed` (companies + sample corpus) / `uv run python -m mockos.cli corpus ingest <path>`.
- Session-derived ingestion runs after report generation, only if `corpus_eligible`.
- Contributions: `contribution_gate` scores completeness and specificity (0–1). Both ≥ 0.6 → `accepted` + gift code; any < 0.4 → `rejected` with feedback; otherwise `needs_review` (admin queue).
- "Verified" flag: session-derived rows are marked `verified` only if the user had already reported `placed_company` (matching the session's company) **at ingestion time**. Because ingested rows are unlinkable (DATABASE.md §6), later placement reports cannot retro-verify old rows. This is an accepted trade-off for privacy. To get more verified data, run ingestion lazily (e.g. 30 days after the session) so placements reported in that window count.

## 4. Retrieval

```python
async def retrieve_questions(q: RetrievalQuery) -> list[QuestionCandidate]:
    # q: company_slug?, branch, round_type, difficulty_range, topic_hint?, exclude_ids, k=5
    # 1) Filter by structured fields (B-tree index)
    # 2) If topic_hint: embed hint, order by embedding <=> hint
    #    else: order by verified DESC, frequency DESC, random()
    # 3) Exclude questions already asked to this user in last 30 days
```

- Embedding the hint uses the same `EMBEDDING_MODEL`; cache hint embeddings in-process (LRU).
- Fallback: if a company has < `RAG_MIN_COMPANY_QUESTIONS` (20) questions for the round, widen to the company's track (e.g. all `mass_recruiter`), then to generic. As built, one scope is chosen by count (company → track → generic; generic keeps the company/track rows, so it is a superset) and counts are taken before per-user exclusions.
- Testing note: the OpenAI SDK (3.x) sends requests through `httpx2`, so respx does not intercept it; tests inject `httpx2.MockTransport` via `http_client`.

## 5. Resume personalisation

`resume_parser` produces `CandidateProfile` (skills, projects with tech stack, internships). The router passes a short summary to agents; the Technical Lead may ask about a listed project in INTRO/DSA phases; HR may use projects for STAR prompts. Resume text is wrapped as data (prompt-injection rule).

## 6. OSS boundary

- The **code** for ingestion, retrieval and gating is MIT and in the repo.
- The **data** (curated YAML, embeddings, session-derived rows, rubrics, company profiles beyond a small sample) is proprietary, stored outside the public repo. The repo ships `server/seeds/sample_corpus/` with ~30 generic questions so forks can run.
