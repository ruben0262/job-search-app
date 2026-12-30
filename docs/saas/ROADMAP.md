# Roadmap — simple version shipped fast, then improved

**Status:** design, 2026-07-26. The brief: plan a simple version, implement, test, get it to users
ASAP, improve later. This orders the work so that each phase ends with something usable and nothing
is built before the thing it depends on.

---

## Phase 0 — decided 2026-07-26 ✅

- **D1 Postgres for everything.** One datastore; FK cascade; JSONB for config.
- **D2 Both Claude credential types**, user chooses. API first and preselected; OAuth is a second
  adapter behind the same interface, built after — not alongside.
- **D3 (revised) Every user brings their own proxy, strictly per-user, never pooled.** The LinkedIn
  tier runs per-user on their own credential; everything proxy-free stays shared
  (`HARVESTER_PLAN.md` §5).

- **D4 (revised) Everything on the existing $20 Contabo VPS, self-managed Postgres.** Backups, PITR,
  and restore drills stay yours — `OPERATIONS_PLAN.md` §7 is full scope. Needs the capacity check in
  `PLATFORM_ARCHITECTURE.md` §11 before Phase 1 locks the layout.
- **D8 EU data residency**, explicitly — Postgres and backups both.
- **D9 Generated documents stay ephemeral** (G8 closed): built, delivered, discarded.
- **D5 Invite-only at launch.** Legal review becomes a milestone, not a blocker, and the near-zero
  abuse surface is what makes the v1 quota design sufficient.
- **D6 Parallel copies, decommission only when proven.** Single-tenant stacks keep running; the owner and
  Andras *also* get platform accounts, so the two can be compared on the same person.
- **D7 Cloudflare Pages + a subdomain of the owner's domain**, API via a Cloudflare Tunnel so the VPS
  needs no open inbound ports.

One follow-up, not blocking Phase 1: verify Anthropic's terms on subscription credentials in a hosted
service (gates offering OAuth beyond the invited cohort).

Also fold in from `GAPS_REVIEW.md` — cheap now, expensive later:
- **G5 Alembic migrations** from the first table.
- **G7 `users.timezone`** (IANA) and `TIMESTAMPTZ` everywhere; per-day counters reset at the user's
  local midnight.

## Phase 1 — the shared core (largest, least visible)

The unglamorous half. Nothing user-facing ships here, and skipping ahead of it means building the
product twice.

0a. ✅ **Done 2026-07-26.** Repo laid out per `CODE_STRUCTURE.md`, `import-linter` wired into CI on
   the first commit, `embedder/` → `services/embedder/` as its own commit with 15 passed / 9
   skipped identical either side. Boundaries are trivial to establish now and painful to retrofit
   once eight services import each other, which is why this went first.
0b. ✅ **Done 2026-07-26 — D4 confirmed, verdict comfortable** (`PLATFORM_ARCHITECTURE.md` §11):
   23 GiB RAM with 22 GiB available, 8 vCPU, 382 GB free disk, ~337 MiB currently resident. Roughly
   3× headroom. **But the headroom is partly an artifact of what is *not* on the box:** neither
   single-tenant stack nor the deployed embedder runs there, so the D6 parallel-run arithmetic that
   made §11 tight has not actually been paid yet. Three follow-ups fall out of it and belong in
   this phase — stand the embedder up on the target box, note that there is no swap (a spike
   OOM-kills rather than degrades, and `docgen` runs Chrome), and install Postgres with its backup
   and restore drill before any schema.
0c. ✅ **Done 2026-07-27.** Platform Postgres 17 deployed (`deploy/compose.yml`) and the platform's
   own embedder brought up on the same box — gates 1, 2, 4, 5 green (23 passed / 1 skipped, 832 MiB
   against the 2 GB budget). The legacy embedder on the other machine is untouched, per D6.
1. ✅ **Done 2026-07-27. Postgres schema**: `users`, `user_config`, `user_secrets`, `corpus`,
   `user_job_state`, `user_labels`, `jobs` (queue), `models`. Alembic from the first table (G5),
   `TIMESTAMPTZ` throughout (G7), applied and drift-checked against the live database.
2. ✅ **Done 2026-07-27. T2 dedup regression suite**, written against today's behaviour before
   anything was touched. 66 tests: golden cases whose expected values were produced by *executing*
   the reference (not by reading its rules), the same rules restated as intent, and a differential
   fuzz of 40,000 seeded random inputs with **0 divergences**.
3. ✅ **Done 2026-07-27. Ported `pipeline/lib/store.py` → Postgres corpus repository.** The task was
   flagged here as the critical path — 578 lines, dedup semantics load-bearing — and splitting it in
   two is what made it tractable: the dedup **key functions** (pure, pinned by T2 in step 2) and the
   **storage layer** (`libs/corpus/repository.py`, 14 behaviour tests). T2 stayed green throughout,
   which was the entire point of writing it first.

   The port surfaced a schema error in step 1's migration: `corpus.canonical_url` had been made
   unique and `NOT NULL`. The reference keys `all_links` on **`url`** and leaves both derived keys
   *indexed but not unique and nullable* — dedup is a query performed **before** insert, not a
   constraint, and the key functions return `None` for input they cannot use. Corrected in migration
   `fe23e709fd46`.
3b. ✅ **Done 2026-07-27. Ported the other stores** — `ats_tokens`, `ats_etags` (**file lock
   replaced by row-level upsert**), `applied`, `labels`, `feedback`. `feedback` turned out not to be
   a separate store at all: it is a label with `source='feedback'` and weight 5, so the train-time
   row-duplication blend becomes a query.

   Reading the reference for this step also exposed a **dedup layer missing from step 3**: the
   resolved Apply URL (`processed.app_canonical`). Without it a LinkedIn posting and the Greenhouse
   row its Apply button resolves to are two rows in every feed. Added as a fourth layer, checked in
   both directions. Migration `fccd4d3a84ff`.
4a. ✅ **Done 2026-07-27.** **The harvester's governor, before the harvester.** Bounded config schema
   (`libs/contracts/config.py`), query-set folding, fan-out budget with round-robin selection
   (`services/harvester/query_set.py`), `proxy_credentials`, the LinkedIn visibility gate, and the
   tier's global controls (`services/harvester/governor.py`). Built before the scraper deliberately:
   the budget is what stops an unbounded harvest.

   Execution of the per-user LinkedIn loop is **not** wired - it is an ordinary queue job and
   `libs/queue` is Phase 2. Nothing half-built runs.
4b. ✅ **Done 2026-07-27. The fetch layer.** `services/harvester/fetch.py` makes D3 structural: one
   client factory, per-user leases, LinkedIn-only routing, `trust_env=False`, metered bytes, and
   quarantine on consecutive failures. T13 is closed by it. `make_client()` is the only HTTP-client
   factory, which is what keeps "this user's credential, for this user's fetch only" auditable rather
   than hopeful.
4c. ✅ **Done 2026-07-27. Lifted `pipeline/sources/*`** as a scripted transformation
   (`services/harvester/sources/port_from_reference.py`, committed alongside the output). Not a pure
   lift: all 17 `httpx.Client` constructions became `make_shared_client`, XML parsing moved to
   `defusedxml`, and `gather_linkedin` now requires a `ProxyLease` rather than reading a proxy from
   a config dict. The registry records each source's tier so the shared loop cannot be handed the
   proxied one.

   Two bugs found in the doing: the transformation silently dropped RemoteOK's custom User-Agent
   (the header that exists because RemoteOK blocks the generic one), and LinkedIn's proxy had no
   verified owner. Both are covered by tests now.
5. ✅ **Done 2026-07-27. Embedding vectors persist on corpus rows**, routed through `/embed/bulk`.
   T8 closed: one posting is embedded once regardless of how many users want it, asserted through a
   counting stub rather than assumed. Found and fixed a schema bug that would have failed on the
   first real embed - `embedding_version` was `String(32)` and the live version string is 36
   characters.
6. ✅ **Done 2026-07-27. T1 tenant isolation** — landed with 3b's per-user repository rather than
   later, per its own "as soon as the first per-user table exists" instruction. Two users,
   overlapping jobs, every read path returns only the caller's rows: applied log, labels, scores.
   Release blocker, now green.

**Exit status — complete 2026-07-28.** The shared harvester fills a Postgres corpus with
embeddings on a 15-minute systemd timer, and both migrated accounts run on it. First proven at
193 links / 185 new / 179 embedded with 0 failures, and idempotent on a second run (193
duplicates, 0 new); the corpus now stands at **3,896 rows, 3,892 embedded** after the reference
instances' labelled history was imported alongside live harvesting. T1 and T2 green.

Every exit condition is met: the schedule is installed and firing, and the owner's account runs on
the platform **alongside** his single-tenant stack rather than replacing it (D6) — with Andras's
beside it, which the criteria did not ask for and which is what made the fairness split
observable.

**Exit criteria:** the shared harvester fills a Postgres corpus with embeddings, on a schedule, with
T1 + T2 green, and the owner's account runs on it **alongside** their single-tenant stack (decision D6 —
parallel, not cutover). Compare the two feeds on the same person; decommission nothing yet. **Do not
onboard anyone else until this is true** — being your own first user is the cheapest bug-finding
available.

## Phase 2 — the per-user tail

Now it becomes a product.

**Reordered 2026-07-27: the secrets module moved from step 6 to step 0.** As written, this list had
profile capture first — but `PROFILE_CAPTURE_PLAN.md` §4.1 says capture runs on the user's own
Claude credential, and `TENANT_SAFETY.md` §5's onboarding order is `credentials → capture`. Building
capture before the envelope would mean holding a stranger's live API key with nothing behind it,
which is the exact thing §2 exists to prevent. It also unblocks the proxy credential, which the
LinkedIn loop already needs and currently has nowhere real to live.

0. ✅ **Done 2026-07-27. Secrets module** + T4, same commit. `libs/secrets`: AES-256-GCM envelope
   (KEK from the environment → per-user DEK → sealed credential), owner and kind bound in as
   associated data so a ciphertext cannot be moved between rows, KEK id recorded so rotation is a
   config change rather than a data migration, and a `Secret` type that will not stringify backed
   by a logging filter for the paths we do not own. **Open seam:** save-time validation exists as
   `mark_validated()`; the callers that make the real minimal API call arrive with capture (Claude)
   and the notifier (Telegram).
1. ✅ **Done 2026-07-27. Profile capture** (`PROFILE_CAPTURE_PLAN.md`) — `services/capture`: one
   eight-method `CaptureClient` protocol with the beta SDK confined to a single adapter,
   deny-by-default toolset and egress, approval-gated writes, turn and event caps, schema-validated
   file output. Manual entry landed in the same commit. `users.profile` refuses an unconfirmed
   profile, so the confirmation click is enforced at the write rather than by convention.
   **Outstanding:** the confirmation *form* itself is Phase 3 (no web layer yet).
2. ✅ **Done 2026-07-27. Per-user rubric rendering** + `profile_version`, **and the per-user feature
   extractor** — one workstream, as the plan insisted. `libs/prompts/label_template.md` is SACRED and
   platform-owned (calibration examples phrased relative to the candidate, so rendering stays
   deterministic); `libs/scoring/rubric.py` renders and hashes; `libs/scoring/features.py` builds the
   core / NOT-list / region-lock token sets per user with `FEATURE_NAMES` order global and
   append-only. `save_profile` renders the rubric in the same write that bumps `profile_generation`,
   so a profile without a matching rubric cannot exist.
3. ✅ **Done 2026-07-27. Multi-tenant scorer** — `services/scorer`: LRU of per-user models,
   reloaded when `users.model_version` moves rather than by restarting a container, and four
   fail-closed refusals (missing artifact row, `profile_generation` mismatch, feature-schema
   mismatch, corpus vector from a different embedder). Scores from the corpus vector, never
   re-embedding.
4. ✅ **Done 2026-07-27. Scheduler** — `libs/queue`: `SKIP LOCKED` claim, per-lane visibility
   timeouts, dead letters, round-robin fairness on `train`/`label`, and a dispatcher that advances
   `next_run_at` at enqueue so a failed delivery cannot stall a feed. T5/T6/T7 in the same commit.
   Plus `libs/queue/worker.py` and the per-lane entrypoints, so the lanes actually run.
5. ✅ **Done 2026-07-27. Trainer** — generation-scoped training set, one embedder version per fit,
   atomic artifact write, and `models` row + `model_version` bump in one transaction. BLAS thread
   caps set before numpy imports; queue concurrency of 1 alone does not fence the CPU.
6. ✅ **Done 2026-07-27. Notifier** — per-user bot token decrypted for the length of one call,
   per-user intervals, delivery dedup in the committing transaction, revoked bot terminal not
   retried, daily cap defers rather than drops.

**Exit status — complete 2026-07-27.** Every component is built, tested, and wired to a worker,
and **two real accounts run side by side on one stack**: the owner's and Andras's, migrated verbatim
from their single-tenant instances and folded into one shared harvest with the fan-out budget
split 30/30 by round-robin — fairness working in production, where FIFO would have given the
first account all 60 queries.

Both instances' labelled history was imported into the shared corpus — **only each reference's
newest rubric**, since a label written under an older one answers a different question — and both
accounts were **retrained on platform features** rather than importing artifacts fit against the
old hardcoded token lists. Those artifacts could not have been imported: their weights are
attached to a different token list, which is exactly the mismatch the scorer refuses.

```
                    Owner              Andras
labels @ gen 1      2,529              945
model               v1, servable       v1, servable
scored              3,892              3,892
high band           345                64
overlap of top-100 feeds: 0
```

Zero overlap on the same corpus is the proof the shared design works: one posting stored,
deduplicated and embedded once, ranked disjointly by two per-user models.

**Three silent bugs surfaced by doing it on real profiles**, all fixed: a hyphenated skill never
matched its spaced spelling (`full-stack` matched nothing in "Full Stack Developer", and the
feature simply read 0); splitting a compound produced fragments that fire on unrelated text
(`Spring Boot` yielded `boot`, matching *bootstrap*); and `remote_policy: any` dropped the
location gate entirely, which would have shown a candidate roles requiring relocation anywhere
on earth.

**Phase 2 is complete.** What remains for these two accounts is credentials — a login password and a
Telegram bot token each — which only their owners can supply. Everything those gate is built.

**Exit criteria:** two accounts (the owner + Andras) run side by side on one stack, each with their own
model, feed, and schedule. This is the real proof, and it replaces the two separate deployments that
prompted this whole design.

## Phase 3 — self-service

In onboarding order, which is also dependency order.

**Backend first; the web layer is step 12, last** (decided 2026-07-28). Every step below is built
as API endpoints with tests, and the React that drives them comes at the end in one piece. Two
reasons: a form is cheap to write against a settled API and expensive to rewrite against a moving
one, and an endpoint with a test proves a rule holds — a form only proves it holds when somebody
clicks in the expected order. Where a step below says "form", read "the endpoints a form will
call, and the validation behind them".

It stays *inside* Phase 3 rather than becoming a later phase, because this phase's exit criterion
is a non-technical person signing up unaided — which is not testable without it — and Phase 4
onboards a cohort who would have nothing to use.

**Reordered 2026-07-28 — see `ONBOARDING_AND_PROCESSING.md`.** Onboarding no longer calls an LLM at
all: it collects identity, documents, history, credentials and config, and nothing else. Capture
becomes a *dashboard action*. That makes onboarding immune to a provider outage, free to the user,
and finishable in one sitting.

1a. ✅ **Done 2026-07-27. Auth primitives** — `libs/auth`: argon2id at FlowSolutions' production
   parameters, email tokens stored as hashes only, refresh sessions hashed and rotated with family
   revocation on replay. Password minimum raised 8 → 12 per `AUTH_REUSE.md` §4, then lowered to 9 on
   2026-07-31 (owner's decision; see that section).
1b. ✅ **Done 2026-07-27. The `api` service** — signup, email confirmation, login, refresh, logout,
   the §3 cookie policy (refresh cookie scoped to its own path), no account-existence oracle in
   either the response or the timing, and a process-local rate limiter carrying §4.1's caveat
   intact. **Transactional email** is Gmail SMTP with an app password, capped at 400/24h against
   Gmail's ~500 — fine for an invited cohort, revisit before self-serve.
2. ✅ **Done 2026-07-28. `plans` table with the single `free` row**; quotas resolved from it rather
   than from code constants, with a per-user override for support grants. The seam Stripe attaches
   to later — adding a paid tier is an INSERT.
3. ✅ **Done 2026-07-28. Credential entry, validated at save.** Both Claude kinds satisfy the
   requirement (D2); the **Telegram chat id is captured automatically** rather than asked for; an
   unreachable provider stores the credential unvalidated rather than blocking onboarding.
4. ✅ **Done 2026-07-28. Config schema v2 — sections.** Per-platform search sections with an `all`
   default, replacing the flat keyword list. The keyword cap spans sections so five sections cannot
   buy five times the fan-out budget. Stored v1 rows still read correctly.
5. ✅ **Done 2026-07-28. Document upload + server-side text extraction.** What "process data"
   consumes. **Extracted text is stored; the original file never touches disk** — nothing downstream
   reads a PDF, so keeping strangers' records would be a liability with no consumer.
6. ✅ **Done 2026-07-28. Onboarding flow** — the seven pages of `ONBOARDING_AND_PROCESSING.md` §2,
   all required, no LLM. **Completion is derived from the rows each page writes, never stored**, so
   revoking a credential later reopens that page rather than leaving an account marked finished and
   unable to deliver. `/complete` deliberately does not set `users.active`: a notify loop with no
   trained model to rank with fails every cycle identically. The config form carries a **live match
   count** — approximate, and it says so, but it catches the misspelled keyword that would
   otherwise surface as an empty feed a day later.
7. ✅ **Done 2026-07-28. Process data** — one plain Messages call on the user's own credential, in
   its own `process` queue lane. Not a Managed Agents session: text is extracted server-side at
   upload, so there was nothing left to mount — and dropping the sandbox is what made **OAuth
   viable**, since Managed Agents is API-key-only and would have silently required every user to buy
   credit, contradicting D2. The output is a **draft** on `users.profile_draft`; confirming it is
   the only path to a live profile, because every `not_list` entry becomes a hard gate. The warning
   names the number of labels it will invalidate rather than asking "are you sure?".
8. ✅ **Done 2026-07-28. The relabeller** — the `label` lane worker. Without it a re-process leaves
   zero usable labels at the new generation and training cannot run at all, so the account degrades
   to *no model* rather than to a stale one. **One queue job is one batch of 50**, because the
   worker commits the handler's effect and the job's completion together — so the queue job's size
   is the unit of work a crash can destroy, and at 50 that is one Haiku call rather than four. The
   worker re-enqueues while stale labels remain, which lets round-robin interleave two users'
   relabels instead of running one to completion. Confirming a profile queues the first batch
   rather than leaving it to a second button. The most expensive step on the platform, which is
   why process→retrain is enforced and retrain→process deliberately is not.
9. ✅ **Done 2026-07-28. Cold-start pipeline**: pool selection → labelling → first train
   (`COLD_START_PLAN.md`). **Stage 0 is a rules-only score** from the config alone
   (`libs/scoring/rules.py`) — free, instant, and crude, but it turns a 30-minute cold start into a
   30-second first impression, and an empty page is what people close. **Stage 1 is deliberately
   not built**: a bootstrap model on other users' labels is a consent question, and one on the
   operator's labels alone is a separate artifact to version for a gap stage 0 already covers.
   The pool is banded 40/40/20 by that same rules score and drawn by **striding**, because taking
   the head of the ranking buys 120 near-identical jobs — a lot of money for one job's worth of
   information. **The `label` lane has one job kind and decides for itself** whether the account
   needs a relabel or a cold start, then queues the train: a rule that has to hold everywhere is
   safer in one function than re-derived by every caller. A partial cold start still trains at 100
   labels — 280 labels and no model because 20 calls failed is the worst outcome available.
10. ✅ **Done 2026-07-28 (backend). Dashboard** — **state-driven**: `GET /dashboard` reads the
   counters and says whether data needs processing, jobs need relabelling, or the model needs
   training, rather than offering buttons and hoping they are pressed in the right order. Plus feed
   stats, model status, quota usage, and the **health banners** from `OPERATIONS_PLAN.md` §4b.
   `GET /feed` is **stage-aware** and says so: keyword-ranked until a servable model exists, and a
   feed that silently changed how it ranked would be one nobody could reason about. The one design
   correction found by testing: it branches on the stored `onboarding_completed_at`, **not** on
   live completeness — a revoked credential must surface as a banner, not send a working account
   back to the signup wizard where nothing explains what broke.
11. ✅ **Done 2026-07-28. The GDPR obligations the cleared legal review depends on.** All three are
   behaviour now, not claims in a document:
   - **`GET /legal/privacy` names each processor** — Anthropic, Telegram, the proxy provider, with
     what each receives and whose credential pays. Public, so signup can link it. Served from
     `libs/legal` so it cannot drift from the consent screen; a test asserts they are one object.
   - **Consent before document text reaches Anthropic**, at *process data* rather than at upload —
     files no longer leave this server, so that is the moment it is owed. `/process` returns 403
     without it. **Version-compared**, so naming a new processor re-asks everybody by construction
     rather than by anyone remembering.
   - **Deletion that reaches everything, proved rather than asserted.** The test enumerates every
     table in the metadata carrying a `user_id` and asserts none survives — so adding an eleventh
     table and forgetting its cascade fails there instead of leaving a stranger's rows behind. The
     DEK is crypto-shredded in the same request, because a backup restore that resurrected a
     deleted user's Claude key is the worst outcome a delete request could have.

12. ✅ **Done 2026-07-28. The web layer** — React + TypeScript on Vite, ready for Cloudflare Pages
   behind the Tunnel (D7). The seven onboarding pages, the dashboard, the feed, the profile
   confirmation, settings and the public privacy page. **`openapi.json` and the generated types are
   committed and CI diffs them**, so changing a response shape without regenerating fails the build
   rather than surfacing as a runtime `undefined` weeks later. Two runtime dependencies and a 69 kB
   gzipped bundle: no router (a wizard plus four screens does not need one) and no component
   library. **Nothing in it re-derives a server rule** — which onboarding page you are on and what
   your account needs next both come from the API, because a second copy of those rules is the one
   that goes stale.

**Phase 3 complete 2026-07-28** — all twelve steps. What remains before the first invited
user is Phase 4's operations work, not more product.

**Exit criteria:** a non-technical person signs up unaided and gets a working feed. Test this with
a real person who has not seen the product, and watch without helping.


## Phase 4 — first cohort (invite-only, decision D5)

- ✅ **The `score` lane — added 2026-07-28**, closing a gap that would have frozen every feed.
  Nothing turned a harvested row into a score; the harvest cycle now enqueues one job per active
  account and `services/scorer` drains it. A lane rather than a call from the notifier because the
  scorer's fail-closed checks belong in the deployable that owns them. A missing model ends the job
  quietly — that is the normal state of a new signup, not a failure.
- ✅ **Monitoring, alerts and the admin view — done 2026-07-28.** `libs/ops` turns the platform
  into numbers and decides which need a person; `GET /admin/health` serves them and
  `deploy/scripts/check_health.py` runs on a 15-minute timer. **The exit code is the interface** —
  0/1/2 — so a broken mail configuration cannot make the monitoring itself silent, which is the
  failure this whole section exists to prevent. Admin is `ADMIN_EMAILS`, not a column: granting it
  is a deploy, and a boolean would be one UPDATE away from privilege escalation audited in the
  database it grants access to. Non-admins get **404, not 403**.
- ✅ **Backup with a completed restore drill — done 2026-07-28.** Nightly `pg_dump`, verified as it
  is written, 30-day retention, **and the KEK deliberately outside it** — `backup.service` cannot
  even read the key, which is the surest way to keep a dump and its key apart.
  `restore_drill.py` **passed against a real 20 MB backup**: every row count matched, a stored
  credential decrypted with the separately-held KEK, and both models came back servable. It found a
  bug doing it, which is the argument for having a drill at all.
- ✅ **Transactional email — live 2026-07-28.** Sending as `no-reply@flow-solutions.xyz` through
  Zoho's **EU** host, the same mailbox the other FlowSolutions services use, so SPF and DKIM for the
  domain are already correct. Verified by sending a real message, not by configuration alone.

  The hour this could have cost, written down: `smtp.zoho.com` answers `535 Authentication Failed`
  for this account because it is on the EU region — an error indistinguishable from a wrong
  password. `smtp.zoho.eu` authenticates immediately.

**Exit status 2026-07-28.** Operations is done and proven rather than asserted: monitoring and
alerts (`libs/ops`), a read-only admin view, and nightly backups whose **restore drill has passed
twice** — the second time including that the artifact files behind the model rows actually resolve,
a check added because the first version would have blessed a restore that could not score.

Every service is containerised and the API is **live at `mahoraga-app.…`** through the
tunnel, with port 22 the only thing listening publicly on the box. The `score` lane closed a gap
that had frozen both feeds silently.

~~**Not done, and both deliberate:** transactional email and the first invited cohort.~~
**Superseded 2026-07-31.** Email is live and proven by real sends. `notifier` and `trainer` are
started — the notifier has delivered **153 digests** and the trainer has produced models for both
accounts. Phase 4 is closed; the first *external* invited cohort is a business decision, not an
engineering one.

## Phase 5 — the generation and feedback half (added 2026-07-28)

Everything so far *finds and ranks* jobs. Neither half of what a user does with one exists: they
cannot act on a match in a way the platform learns from, and they cannot produce the document the
match is for. The `docgen` lane has existed since Phase 1 with **no worker behind it** — the same
shape of gap the `score` lane turned out to be.

### 5a — the feedback loop ✅ **done 2026-07-28**

**This is the half that makes the product get better, and without it the model is frozen at whatever
Haiku thought.** `user_labels.source = 'feedback'` at weight 5 already exists in the schema and
nothing writes it.

- **Buttons on the digest.** Apply / Skip / Build CV, as inline keyboard callbacks.
- **A webhook, not polling.** The API is publicly reachable through the tunnel now, so Telegram can
  post to it — one request per tap instead of a process asking "anything yet?" forever.
- **Two secrets, because one is not enough.** A per-user path secret so a tap is attributable to an
  account without trusting the body, and Telegram's own `secret_token` header so a guessed path is
  still refused. Neither alone is sufficient: the path leaks in logs, and the header does not say
  *which* user.
- **Only the account owner's taps count.** A channel has other members; a stranger tapping Apply
  must not teach somebody else's model. Carried from the reference instance, which learned this.
- **Debounced retrain**, per `SCHEDULER_PLAN.md` §5: a burst of twenty taps is one retrain, ten
  minutes after the last.

**Live.** Both accounts' bots are registered against `mahoraga-app.…`, Telegram reports
no pending updates and no delivery error, and a request to the endpoint with a wrong secret gets a
404 from the public internet. The digest changed shape to carry the buttons — see the changelog for
why that reversed an earlier decision.

### 5b — docgen

The CV and cover-letter builder, ported from `pipeline/cv_builder.py` (~993 lines, Chrome for PDF).
**The only image with Chrome** (`CODE_STRUCTURE.md` §5), slow (~90–130 s), which is exactly why it
has its own lane and its own container.

Generated documents stay **ephemeral** (D9): built, delivered, discarded. The applied-log is the
durable record. That is not only tidiness — it is what keeps strangers' CVs off this disk and the
GDPR surface small.

**Started 2026-07-28.** `tailor_cv.md` and `tailor_cover.md` are ported byte-identical into
`libs/prompts` — they are SACRED, and generalising during a copy would make the diff against the
original unreviewable. **Neither is usable yet:** between them they name the reference instance's
owner 28 times, exactly as `label_template.md` did before Phase 2 gave it `<<NAME>>`, `<<WHO>>` and
`<<HARD_GATES>>`. A test refuses to let either be wired into docgen until the same is done, because
the alternative is a user receiving a CV written about somebody else.

**Built 2026-07-28, not yet deployed.** One template, `libs/templates/base_cv.html`, filled from
`ProfileSchema` by `libs/templates/cv.py` (§6.5 — buy, do not generate); both prompts generalised;
`services/docgen` is the worker — one Claude call, Chrome for the PDF, a Telegram upload, and a
scratch directory removed in a `finally`.

The mechanical guarantees are in the changelog; the one worth repeating here is that **a CV with
hidden content is not delivered at all.** Invisible keyword stuffing looks perfect and gets the
person filtered out by the system it was aimed at.

~~**What remains:** build the image on the box, start it under the `full` profile, and watch one
real tap through.~~ **Deployed and exercised 2026-07-31:** `docgen` is running under the `full`
profile and **three CVs have been built end to end**. `libs/templates/cv.py` was deleted the same
day — a real build reads the user's own `base_cv.html`, which the schema renderer could never have
produced.

Cover letters are still deliberately not wired — `tailor_cover.md` is generalised and ready, and
nothing yet says *when* a posting wants one.

**Exit criteria, honestly scored:**

- *"A user taps Build CV and receives a tailored PDF"* — ✅ **met.** Three docgen jobs done.
- *"A user taps Apply, their model learns from it, and a retrain uses it"* — ❌ **not met.**
  Production holds 3,499 `llm` labels and **zero `feedback` labels**. The path exists
  (`libs/feedback/actions.record` → `user_labels` at weight 5, called by the Telegram webhook) and
  is tested; it has simply never fired. The 98 `applied_at` rows on the founder account were
  imported from the reference instance and never went through it.

## Phase 6 — make the loop turn (added 2026-07-31)

Phases 1–5 built a platform that finds, ranks, delivers and writes. What it does **not** yet do is
learn from what the user does with a job — and that is the whole premise. This phase is short and
ordered by what blocks what.

### 6a — finish the re-embed, then retrain ✅ **done 2026-07-31**

The corpus moved from embedding `description` alone to `title_desc`, invalidating every existing
vector by design. **All 6,601 rows re-embedded**, both accounts retrained on the new space, and the
first delivery through it verified end to end (*Backend Engineer (Python/AWS)*, score 90, posted
12:47 UTC and sent 13:47).

The owner's model: **svc**, 2,554 labels, CV-AP 0.663, cutoff **38 at 65% recall** — near the
reference instance's 44, replacing a Ridge head reading a cutoff of 60 that was never tuned.

Six bugs stood between the two, each hidden by the one in front of it: an hour-long embed
transaction that committed nothing, a deadlock against the harvest cycle that discarded it, a raw
`httpx` timeout escaping past every `EmbedderError` handler, contention mistaken for a broken
gateway, a retrain guard that only counted labels and had no concept of the vector space moving,
and a cutoff sweep that fell back to the label threshold. All fixed and changelogged.

**Still open from this thread:** Andras's model kept the conservative best-F1 fallback cutoff (60 at
37% recall) — his next natural retrain picks up the corrected logic. And the harvest timers cannot
be paused for a rebuild without a sudo password, which is why the rebuild was made contention-proof
instead.

### 6f — the account surface, page by page (added 2026-07-31)

Walked with the owner. Ticked off: **Jobs**, **Your details**, **Settings**, **Status**,
**Notifications**, and the auth flows.

- **Notifications** ✅ — per-item dismiss, mark-all-read (eye) and delete-all (bin), with a real
  `DELETE`-shaped endpoint rather than a hidden flag.
- **Status** ✅ — and it gained the check it was missing. The page was **all green through the
  six-hour delivery outage on 2026-07-31**: collection fine, scoring fine, bot and channel fine,
  notifier completing its jobs and sending nothing. A `delivery` component now reports the
  conjunction that actually means "stalled" — matches waiting *and* nothing sent — because either
  fact alone is normal.
- **Your details** ✅ — the Telegram **channel is now required**, in onboarding as well as settings,
  and the chat and channel IDs are displayed. They are addresses, not secrets, and hiding them only
  stopped a user confirming where their jobs go.
- **Settings** ✅ — delivery pause verified working end to end: the toggle writes `user.active` and
  `dispatch_due_notifications` filters on it, so a pause stops jobs being enqueued at source rather
  than dropping them later. On/off state is shown in the card and as a dashboard banner.
- **Auth** ✅ — signup, login, change password and email verification are all covered and passing
  (`test_api_auth.py`, `test_auth.py`, `test_gdpr.py`), verified against a real Postgres:
  **1,034 passed, 11 skipped**.

**Remaining pages: Profile, Model, Platform.** The most concrete gap found while walking these:
**the Model page reports no results at all** — it shows "version N, live" and nothing else, while
the training run measures CV average precision, test AP, AUC, the tuned cutoff, out-of-fold
precision/recall/F1 and every losing candidate's score. All of it is already stored in
`models.metrics`. Surfacing it is a read-only page, and it is what makes "did this retrain help"
answerable by the person paying for it.

**Model version history (decided 2026-07-31).** Not just the live model: every version, with its
metrics, as a history the user scrolls. `models` already keeps superseded rows — `is_active` flips
rather than deleting — so the data is there and the page is a read. What it buys is the only honest
answer to "is this getting better": v2 was Ridge with an untuned cutoff of 60 and v3 is svc at 38
with CV-AP 0.663, and a user should be able to see that happen rather than be told it did.

**Admin (added to the phase-4 admin surface, not built yet).** The same history, per user, for an
operator looking into an account — plus the setup-file completeness the training gate now computes.
The two questions an operator actually has are "why is this person's feed bad" and "did their setup
finish", and both are one page. Deliberately read-only: an operator reading a user's metrics is
support, an operator editing them is a different product with a different consent story.

### 6h — prove the setup chat, end to end ✅ **done 2026-08-03**

Walked on a fresh second account: signup → onboarding → the setup chat with its prompts and commands
→ training → a delivered job. **The owner's call was right, and the cost of not having done it
earlier was fourteen defects, none of which any test could have found.** The platform passed its
whole suite throughout and could not get a second person from signup to a delivered job.

Not one of them was an exception. Every failure was a component doing something reasonable with a
value nobody had written, or reading a different column from the one that had been. Three families,
recorded in full in `CHANGELOG.md` (2026-08-03):

1. **Two definitions of the same thing, disagreeing** — "profile ready", "is admin", "is a run in
   progress", "is this account due". In every case one copy was the one enforced and the other was
   the one the user could see, so the account looked finished and refused to work.
2. **Written here, read there** — the conversation writes profile *files*; four consumers still read
   columns only the superseded capture flow populated. The rubric was the expensive one: a complete
   13,809-character rubric, and a labeller answering `confirm_profile` forever.
3. **Nothing arms the first value** — delivery slots, and the rubric column before them. A field
   only ever *advanced* by the thing that consumes it, with nothing anywhere setting it the first
   time.

**The lesson worth keeping: the founder's account cannot prove anything.** Every one of these was
invisible on it, because a migration script filled its columns before the rebuild. A second fresh
account is the only instrument that finds this class, and it found a class that no amount of unit
testing was going to.

Three of the four sub-goals below shipped as designed; the third is what did the finding.

1. ✅ **`/setup` as the entry point.** Start submits `/setup` for the user, and the director runs the
   whole sequence from that one button.
2. ✅ **An overseer, not a free-running agent** — and the run found the reason it could never have
   held on prompt wording alone. **Only a message opening with a slash command named an agent**, so a
   chat started as the director ran the director exactly once and handled every reply afterwards with
   `/setup`, a prompt told (correctly for itself) to send the user to a new chat for anything it
   cannot do. That is why the handoff always landed at a step boundary. A conversation is now one
   command from end to end, which was the assumption the whole design rested on and the one thing not
   enforced.
3. ✅ **Watched on a fresh account.** The prompts were the last thing judged, and they were mostly
   not the problem: one real prompt defect (the environment block's handoff paragraph contradicting
   the director's body, last word winning) against thirteen defects in the plumbing around them.

### 6i — training is gated on a finished profile ✅ **done 2026-07-31**

`train_user` refuses unless every file the setup agent owns is present and filled. A model fitted on
a half-written profile is fitted against a rubric answering a different question, and nothing
downstream reveals it — the labels look like labels and the metrics look reasonable. Six existing
tests were training without a profile and now say so.

Also: `filled` is derived data in a column and had drifted from its content on a live account —
four files of real, marker-free text flagged empty. `grounding()` and `missing_setup()` read the
content and are immune; `listing()` reports the column, so the *agent* was told its own finished
files were still scaffolds. `repair_filled_flags()` recomputes from content; both accounts have been
repaired.

### 6j — the chat should look like a conversation ✅ **done 2026-08-02**

Owner's design note, deliberately kept small: each message in its own container, the user's on the
right and the model's on the left, with a rail of dots down the side showing what the agent is
doing — the shape Claude Code uses for tool calls. **Identical whether the account is on OAuth or an
API key**: the transport is not a thing a user should be able to infer from the layout. Not a
redesign, just the containers, the sides, and the activity rail.

### 6k — the chat surface, after the setup flow works ✅ **done 2026-08-03**

Deliberately queued *behind* 6h, and it stayed there: polishing a flow that cannot complete is the
wrong order, so this shipped only once a fresh account had been through one.

1. ✅ **Per-step containers with a dot rail** — one container per step of the reply, dots down a
   vertical line, the shape a coding agent uses.
2. ✅ **A processing indicator**, and the send button *becomes* the stop while a turn runs. Two
   controls with one of them dead, at the moment there is exactly one thing a person wants to do,
   was the version that shipped first and was wrong.
3. ✅ **Stop** — a state flip the worker checks between tool steps, not a killed request. The
   training Stop needed the same treatment and did not get it until 2026-08-03: cancelling queued
   rows could never end a loop that re-enqueues itself, so it kept spending the user's credential
   while the page said it had stopped.
4. ✅ **Model version history**, on the Model page and per user in the admin panel — every version
   with its head, CV-AP, test-AP, tuned cutoff and out-of-fold precision/recall, which used to
   require SQL by hand.

### 6l — one fetch per job, one cadence for everyone ✅ **done 2026-08-03**

**The premise: this app streams the newest postings.** Everything below follows from taking that
literally rather than making it configurable.

**1. LinkedIn fetches the whole posting on first sight** ✅. The link pass used to store a *snippet*,
the row was embedded and scored on that, and an hourly `linkedin-describe` replaced it with the real
JD — invalidating the vector and triggering a rescore. That self-heal was not a safety net: it was a
wrong score that existed for up to an hour, and a job that may have been silently rejected on a
preview nobody re-examined.

**links → dedup → fetch the full JD only for the rows that are new → store complete → embed →
score**, all on the same lease in the same pass (`services/harvester/linkedin.py`). The objection to
inline fetching was that one posting would be fetched once per interested user; deduping *before*
the fetch removes it, because a job already in the corpus is never fetched again by anyone. One
proxy hit per new job — not per user, and not per user per hour. Measured on the live box: **4,989
of 5,111 LinkedIn rows from the last seven days carry a description.**

Asking jobspy for descriptions directly (`linkedin_fetch_description: True`) is **not** the way to
do it — it would fetch every result including the ones already held, which is the cost the dedup
exists to avoid.

`linkedin-describe.timer` and its service are deleted, and **so is the entry that kept asking for
them**: the timer was disabled on the box while `check_health.py` and `install-units.sh` both still
listed it as required, so every health run told an operator to re-enable the pass this item exists
to remove. A required-timer list naming a timer the design deliberately deleted is worse than not
checking — it trains the reader to ignore the one alarm there that has caught a real outage.
`--describe-linkedin` survives as a manual backfill for the rows a pass could not reach (122 of
them today); what is gone is the schedule. **Deleted too, 2026-11-02** (owner's decision): no timer
ever ran it, and each LinkedIn pass now describes every posting still waiting, four pages at a time,
so it has nothing left to do.

**2. Freshness becomes admin-set, per source** ✅ **done 2026-08-04** — and it was ticked a day early
on 2026-08-03, which was wrong and is worth recording. The setting existed, the admin panel rendered
it, and **`freshness_hours` was called by exactly one caller: the admin route that renders it.** The
harvest computed its own window from user configs, so an operator moving this number moved a number
on a page. Ticking "done" off the existence of a setting rather than off a consumer reading it is
the same mistake as the label budget and the rubric column, made while documenting those two. Wired
and measured in 6s.

**3. One delivery cadence: 15 minutes, for everyone** ✅ **done 2026-08-03.** `delivery_interval_min`
is operator-owned and `users.notify_interval_min` is no longer read anywhere. The only things a user
tunes now are their keywords and locations.

**4. Latency is a requirement, not a side effect** ✅ **done 2026-08-03, and it needed a new column.**
Measured per zone rather than end to end, which is 6p — the end-to-end number cannot say which of six
handoffs ate the time. The middle of the pipeline turned out to have no clock at all: `corpus` went
from `description_fetched_at` straight to having a vector, so two of the six handoffs were
unmeasurable and both hid inside one found → scored number. `corpus.embedded_at` fixes that, and is
deliberately not backfilled.

**Still open, and now quantified:** what happens to a row whose JD fetch fails permanently — never
scored, or scored on what little there is after N attempts. **122 rows are sitting in that state**
(2.4% of seven days of LinkedIn), currently invisible to every user because an unembedded row is
never a candidate. Small enough not to be urgent, large enough that "it self-heals" is not the
answer. Not yet decided.

### 6m — a monitor that survives the thing it monitors (added 2026-08-01)

**Owner's observation, and it is the right one: a status page hosted on the box it reports about
tells you nothing at the only moment you need it.** If the VPS is down, Netdata is down, the admin
panel is down, and the site is down — so the reader sees a connection error and cannot tell a dead
host from a dead network from a dead browser tab.

What that implies, in order of cost:

1. **An external check that is not on the VPS.** A third-party pinger (Better Stack, Healthchecks,
   UptimeRobot) hitting `/health` from outside, alerting by email or Telegram. Cheapest possible
   fix and it covers the actual question — is the box reachable.
2. **A dead-man's switch**, which catches the failure a pinger cannot: the platform *appearing* up
   while the pipeline has stopped. The dispatcher checks in on every pass; a missed check-in is an
   alert. The inverse of a ping, and it catches a stuck worker on a healthy host.
3. **Metrics that outlive the host.** Pushing latency and queue depth somewhere off-box so the last
   known state is readable when the box is not. Only worth doing once 1 and 2 exist — an operator
   who knows the machine is down does not usually need its metrics from ten minutes ago.

Deliberately not built yet. Netdata is deferred with it: per-second host metrics are useful and
neither of them answers "is it up" from outside.

### 6b — close the feedback loop

`record()` writes a `feedback` label at weight 5 and the webhook calls it, and production has
**zero of them** against 3,499 `llm` labels. Two decisions:

1. ✅ **Done.** **The 98 imported applications — decided 2026-07-31: do it.** Real applications the founder made,
   sitting as `applied_at` timestamps that never became training data. 98 true positives at 5×
   weight against a pool of 3,498 LLM guesses is the single largest quality win available. The
   argument against was that they predate the current profile generation; the owner's answer is that
   an application is the strongest signal the platform will ever get about what he actually wants,
   and a rubric edit does not make it untrue. **A person applying to a job is ground truth; an LLM
   scoring it is an estimate.** Backfill writes `source="feedback"` at `FEEDBACK_WEIGHT`, stamped at
   the current generation, and the next retrain consumes them.
2. **Prove one live tap**, end to end: tap Build CV in Telegram → a `feedback` label appears →
   a retrain consumes it. Until that has happened once, the flywheel is untested in production.

   **Still open, and now measurable.** Production holds exactly **98 `feedback` labels against 2,788
   `llm`** — 98 is the backfill count, so not one has come from a tap. The second account started
   receiving jobs on 2026-08-03, which is the first time anyone but the founder has had a card to
   tap, so this is finally testable rather than blocked.

### 6c — the two sweeps that never run ✅ **done 2026-08-11**

`mark_dormant` and `prune_model_artifacts` were implemented, tested, and called by nothing.

Resolved as part of **6bd**, and not by giving both a caller as this entry assumed:
`prune_model_artifacts` got one (at the end of `train_user`, with the caller unlinking the files it
only ever returned), and **`mark_dormant` was deleted** — an operator reads `last_active_at` in the
accounts list and deletes the account. See 6bd for the incomplete-reactivation bug that removal took
out with it.

### 6d — the cheap operational debts

- **Security headers and `allowed_hosts`** (`AUTH_REUSE.md` §5). ~~No CSP, HSTS, `X-Frame-Options`~~ **Done
  2026-11-20** (`services/api/guard.py`: HSTS, `nosniff`, `X-Frame-Options`, and a content policy that allows
  no inline script; CHANGELOG that day, twice). `TrustedHostMiddleware` looked at 2026-11-21 and left: every
  link the site sends is made from `PUBLIC_URL`, never from the request's `Host` (CHANGELOG that day).
- **The 2026-11-21 review, closed** (CHANGELOG that day, twice). Done: Admin's response models, a total and
  a way to the rest for more bookmarks than a page, the fonts asked for from the page. The owner's no
  (2026-11-21): CVs on ChatGPT keep Codex's tools (`--codex-lean` not run), and the Jobs page is not split
  into a page and its counts ("Any time" stays near 520 ms). Measured and left: remembered job cards, the
  phone bar's blur, a ceiling on kept reads, `TrustedHostMiddleware`.
- **Runbooks** (`OPERATIONS_PLAN.md` §9), still unwritten.
- **Five dead-lettered jobs** on the box — 3 `train`, 1 `label`, 1 `process` — nobody has read.
- **Cover letters have no trigger.** The prompt is ready; nothing says when a posting wants one.

### 6e — the unclaimed 2x

Batch API (−50%) and prompt caching are both available per user under BYOK and neither is used;
cold-start labelling is exactly the offline workload the batch path is for. Measure the rubric
against Haiku's 4096-token cache floor before assuming caching buys anything.

### 6g — duplicate postings reach Telegram (added 2026-07-31)

Of 14 cards delivered in the first hour after the retrain, **8 were repeats** — the same Golang role
six times at six scores, one per Polish city. Corpus-wide: **589 redundant rows in 7 days** across
296 groups, one at 22 copies.

**Dedup is not broken.** It runs before insert and narrows url → canonical_url → apply_url →
content_key. The copies survive because `content_key` is `company|title|location` *by design*, and a
posting listed in 22 cities is 22 distinct keys.

The differing scores are not a country preference: `job_features` takes only title and description,
and the model has no location input. Each city's page carries its own wording, so the embedding
reads different text — all six descriptions hit the 4,000-character ceiling and five of six differ.
The 39–45 spread is noise on one job.

**Decision taken:** keep the rows, collapse at delivery. Multi-location postings are legitimately
distinct URLs a user may want, and rewriting the ingest key would discard genuinely separate city
listings. One card per `(company, title)` group, highest score, is the smaller and more reversible
change — and it is the user-facing problem.

**Exit criteria for Phase 6:** the corpus is on one embedding version, both models are trained on
it, a tap in Telegram has produced a label that a retrain consumed, and no user receives the same
role twice in one digest.

**Measured 2026-08-03 — two of four.**

| Criterion | State |
|---|---|
| Corpus on one embedding version | ✅ `select count(distinct embedding_version)` = **1** |
| Both models trained on it | ✅ owner v4, second account v1 |
| A tap produced a label a retrain consumed | ❌ 98 `feedback` labels, all from the backfill (6b.2) |
| No user gets the same role twice in a digest | ❌ not built — 6g's collapse-at-delivery is a decision, not code |

The two outstanding are both in 6g/6b and both now *testable* rather than blocked: until 2026-08-03
only one account received cards at all, so neither duplicate delivery nor a live tap could be
observed on anybody but the founder.

### 6n — the corpus an operator can see and seed (added 2026-08-03)

**Why.** A new user's training data is whatever the shared corpus already holds for their field, and
the corpus only holds what previous users searched for. The second account on the platform found 240
matching postings against 14,359 rows, labelled ten of them, and stalled — not through any bug, but
because the corpus had accumulated for weeks against one software search and hours against a
mechanical engineering one. Every user after the first inherits that shape.

Four pieces, in this order. The first two are additive and safe; the fourth can silently cost people
jobs and must not be built before it can be measured.

**1. A corpus browser in the admin panel** ✅ **done 2026-08-03.** Search across every posting,
without scores — scores are per user and this is the shared table. Source and date facets, so "what
is actually in here" is a question an operator can answer without SQL.

**2. Operator keywords** ✅ **done 2026-08-03.** Terms an operator injects into the query set to fill
the corpus ahead of the users who will need it. **Stored separately from user keywords and visibly
distinguished**: an operator may delete their own and must not be able to delete somebody's real
search term, which is theirs and is the thing their feed depends on — so there is no control for it
and no route behind it. Both lists are searchable and paged; twenty-odd terms in an unordered grid
read as a wall.

**3. Latency thresholds in the admin panel** ✅ **done 2026-08-03**, and then extended into a
per-zone drill-down (6p) because a judged end-to-end number still cannot say *where*. Green/amber/red
on the **p90**, not the median — half the jobs arriving promptly is not the claim this product makes.
Thresholds come from the cadences the pipeline actually runs on, and a test pins them to
`DELIVERY_INTERVAL_MIN` rather than to literals, so changing the cadence fails the build instead of
quietly making amber meaningless. Below 20 samples the verdict is "not enough data" rather than a
colour: a percentile over three rows is arithmetic, not evidence.

**4. A prefilter before scoring — and not on keywords.** Every user currently scores every embedded
corpus row: `score_lane` filters on `embedding IS NOT NULL` and the model version, and nothing else.
Seed the corpus to 100k and each account does 100k scorings. **The obvious fix is one this project
already measured as harmful**: only 239 of 376 jobs scoring ≥60 had a keyword in the title, so a
keyword prefilter would have discarded a third of the good matches — the unusually worded ones, which
are often the interesting ones. The lever is the embedding already on every row: cosine similarity
against the user's profile vector, cheap in pgvector, and it keeps the job titled "Vehicle Dynamics
Specialist" that no keyword list would catch. **Ship with a before/after count of how many ≥60 jobs
the filter would have dropped**, or it is not shippable.

**Also worth doing, unmeasured.** The query set is `keyword × location` and is naive about
redundancy: `european_union`, `europe` and `budapest` are three stems returning largely the same
postings, and a source like NoFluffJobs filters by city only, so a region-level stem is meaningless
there. Collapsing subsumed locations per source would buy budget back. Nobody has measured how much.

### 6o — the harvest's own inefficiencies, measured before touched (added 2026-08-03)

Three known-suboptimal things in how demand becomes queries. **None has been measured**, which is
why they are one entry rather than three tasks: the first job in each case is to find out how much
it actually costs, because the obvious fix to the first one was already measured as harmful.

**1. Scoring has no prefilter.** `score_lane` selects every embedded corpus row the user's current
model has not seen -- `embedding IS NOT NULL` and a version comparison, nothing else. A 100k corpus
means 100k scorings per account. Free in money, not free in VPS. The keyword version of this filter
would have dropped a third of the jobs scoring ≥60 (239 of 376 had a keyword in the title), so the
lever is the embedding already on every row. **Not shippable without a before/after count of good
matches lost** -- this is the change that can quietly cost somebody a job.

**2. `select_within_budget` is fair but blunt.** Round-robin across users with carry-over, which is
right, and it says nothing about whether a query is worth running. A stem that returned nothing but
duplicates for ten cycles still gets its turn ahead of a fresh one. Something like a per-stem yield
history would spend the same 60 queries better. Unmeasured: nobody knows the current hit rate per
stem, and that number has to exist before the policy changes.

**Now the live constraint, since item 3 connected the budget to real requests.** 318 queries at 60
per cycle is **six cycles, ~90 minutes, to serve every query once** — against a product whose whole
claim is a 15-minute stream. Two things to settle, in this order:

- **Is 60 still the right number?** It was sized for JobSpy ban risk and bandwidth on a proxied
  scraper. The eight sources it now governs are cheap unproxied REST calls, and the cycle spends
  most of its time in embed (78 s) and describe (39 s) rather than in gather (22 s). The budget may
  simply be too tight for the tier it ended up governing.
- **Nothing records which query found which row.** That is the instrumentation the yield history
  needs and it does not exist; `corpus` has a `source` and no query. Until it does, "this stem
  returns nothing but duplicates" is not a claim anybody can check.

**3. Stems are redundant across locations** ✅ **measured and largely fixed 2026-08-03.**

Measuring it first found something bigger than the redundancy: **the query set was wired to nothing
at all.** `cycle.py` built the fold for `("indeed", "google")` — neither enabled, and not even the
registry's keys for them (`jobspy_indeed`, `jobspy_google`) — so every planned query carried a source
name `_gather` could never match. The whole apparatus, the fold, the round-robin, the carry-over,
governed **zero requests**. Meanwhile `union_keywords` and `union_locations` read the top level of a
config, where nothing has ever put them, so the nine boards that *do* read `cfg["queries"]` each got
one empty search and fetched their unfiltered recent feed. And the query they got was
`{"search": term}` — a shape only two of the nine read.

Three defects, one symptom: a corpus filled by whichever board answers broadest.

With that fixed, the redundancy is real and now quantified against the live configs:

| | queries |
|---|---|
| Before — built for two sources that are not enabled | 234 (issuing nothing) |
| Naively pointed at the eight real sources, every axis crossed | 936 |
| **With each source's unusable axes collapsed** | **318** |

**66% of the naive query set was byte-identical requests.** Most boards take a search term and
nothing else, so crossing their keywords with six location slugs produces six identical HTTP calls,
six times the budget, and one set of results. Each source now declares what it can filter on
(`QUERY_SHAPES`), and the fold collapses the axes it cannot use. Per source: HiringCafe 117 (the one
free-tier board with a real location model), Arbeitnow 33 (no geography, but a remote flag it does
honour), everyone else 28 — one per keyword.

Collapsing an axis is **not** a narrowing: the user still asked for those locations, and the source
was never going to apply them.

**What remains is exactly what the entry above predicts, now isolated to one source.** HiringCafe
carries 117 of the 318 because `europe`, `european_union` and `budapest` are nested and it accepts
all three. Subsumption is still deliberately unimplemented (result caps make a broader query a
*truncated* superset), so this wants a per-source subsumption table rather than a general rule.

### 6p — the latency drill-down: one row per zone ✅ **done 2026-08-03**

**The end-to-end number is the one worth publishing and the one least useful for fixing anything.**
"A posting took 36 minutes" does not say which of six handoffs ate them, and each of those is
repaired somewhere different — a stuck describe worker, an embedder behind a flood, a score lane
with no free worker, and a delivery cadence are four unrelated problems wearing the same number.
6n item 3 gave the number a verdict; this gives it an address.

A posting arrives as a **link** and leaves as a **card in Telegram**. Between those it crosses five
boundaries, and each one is a place work is picked up, done, and handed on. Those boundaries are
the rows:

| Row | From → to | Whose work |
|---|---|---|
| Posted → found | the site published it → the harvest saw the link | harvester, 15-min cadence |
| Found → described | link → the JD text is stored | describe pass (+ proxy for LinkedIn) |
| Described → embedded | text → a vector | embedder gateway |
| Embedded → scored | vector → this user's score | `score` lane, per account |
| Scored → delivered | score → the card sends | `notify` lane, 15-min cadence |
| **Found → delivered** | the whole thing | what the user actually waited |

**Columns are the stats; the row expands to the diagnosis.** Collapsed, a row is median / p90 / p99
/ worst / volume / verdict — enough to see *which* zone is the problem and nothing more. Expanded,
it answers *why that zone*, and the four things that answer it are different in kind from
percentiles, which is exactly why they belong behind a disclosure rather than in twelve more
columns nobody reads:

1. **Waiting versus running**, from the queue's own timestamps, wherever a lane does the work.
   `created → claimed` is waiting and means too few workers; `claimed → finished` is running and
   means the work itself got slower. One "how long did it take" hides which, and they are fixed in
   completely different places.
2. **The backlog right now** — how many rows are sitting at this zone's door, and how old the
   oldest one is. A percentile describes what already got through; a queue of 4,000 describes what
   has not, and only the second one predicts tomorrow.
3. **An hourly series for that stage.** A snapshot cannot show a spike, and the spike is the thing
   worth chasing: a p90 of 36 minutes over a day hides the hour it was four times that.
4. **Why the threshold is where it is**, in words, next to the number it judges. A colour whose
   reasoning lives in a Python constant is a colour an operator learns to ignore.

**Two honesty constraints, both of which cost something.**

*Embed had no timestamp at all.* `corpus` records `description_fetched_at` and then jumps straight
to `embedding_version` — there was no way to ask when a vector was written, so described → embedded
and embedded → scored were unmeasurable and the gap was hidden inside "found → scored". Adding
`corpus.embedded_at` is the change that makes the middle of the pipeline visible. Historical rows
are NULL and stay NULL: **backfilling it from `first_seen_at` would invent a measurement**, so
those two rows read "not measured yet" until the column fills, and the expanded row says so rather
than showing a zero.

*Posted → found is reported and not judged.* Sources round `posted_at` — LinkedIn says "2 days
ago" — so the number is real but its precision is a source's, not ours. It gets no threshold and no
colour, because a red pill produced by rounding is the exact failure 6n warned about. It is on the
page because harvest lag is genuinely part of what a user waits, and leaving it out would make the
other five rows look like the whole story.

**Done when** an operator can open Latency, see which of six zones is amber, expand it, and come
away knowing whether to add a worker, chase a source, or leave it alone — without an SSH session.
✅ Shipped. Two rows read "not measured yet" until the corpus turns over on the new column, which is
the honest state rather than a backfilled number.

### 6q — document building still reads the profile the capture flow wrote (added 2026-08-03)

**Blocking, and it sits directly between a trained account and a finished CV.**

Two sites in `services/docgen/run.py`: **line 92** calls
`ProfileSchema.model_validate(user.profile)`, and **line 245** is the same "no confirmed profile"
gate the trainer had, which refuses before the build even starts. Fixing one without the other moves
the failure rather than removing it. That JSON was
written by the document-capture step the setup conversation replaced, and nothing sets it any more,
so an account built the current way has `user.profile = None` and this raises. The first CV that
account tries to build will dead-letter with a pydantic error in a queue row, which is exactly how
the previous five instances of this presented: no error on any page, and a lane quietly failing.

**Not fixable the way the scorer was.** Scoring could fall back to an empty feature spec because the
embedding carries the signal and the keyword terms are an addition. A document cannot: it needs the
person's name, their experience, their skills. Falling back to an empty schema would produce a CV
about nobody, which is worse than a refusal.

So docgen has to read the **profile files** — `01-candidate-profile.md`, `context.md`,
`05-cv-templates.md`, `base_cv.html` — which is where that information now lives, and which is what
`tailor_cv.md` and `tailor_cover.md` were written to consume. The prompts already assume those
files; it is the code around them that still assumes the schema.

Worth checking whether `ProfileSchema` is needed at all downstream or only as an accessor, because
the answer decides whether this is a rewrite or an adapter.

**This is the sixth and last known instance of one assumption**: setup writes one place, a consumer
reads another. The others were the Model page gate, the process action, `users.rubric_md`, the
trainer's gate, and the scorer's feature spec. Each was found by something failing in production
rather than by a test, which is the argument for grepping the remaining callers of `user.profile`
before the next user signs up rather than after. The survey as of 2026-08-03: `process_routes.py`
lines 82/86/101 read it and are already correct — they treat a finished set of files as a profile —
and `trainer/train.py` 77/109 are fixed. `docgen/run.py` 92 and 245 are what remain.

### 6r — the budget belongs to a source, not to the platform (added 2026-08-04)

**The owner's question, and it dissolves the problem: why is there a global limit at all?**

`HARVEST_MAX_QUERIES_PER_CYCLE = 60` comes from `HARVESTER_PLAN.md` §3, and it was sized for the
JobSpy tier — proxied, ban-prone, bandwidth-billed, one residential IP. After 6o.3 connected the
query set to the sources that actually read one, that number governs **eight free unproxied REST
boards**, where none of its reasoning applies. 318 queries at 60 a cycle is six cycles, ninety
minutes, for one full round, against a product whose entire claim is a fifteen-minute stream.

**Users are not the constraint, and it is worth being precise about why.** The corpus is shared, so
a query is `(source, keyword, location)` — it is never *for* anybody. The user set on a
`PlannedQuery` exists for attribution and quota accounting only. So the query set grows with
*distinct* keyword-location pairs and saturates as users overlap; the tenth user asking for "python
developer" costs nothing. What scales badly with user count is only the round-robin **ordering**,
not the work.

Sources already run concurrently (`ThreadPoolExecutor`, eight wide), and queries within one source
run serially, which is right — serial is what respects a rate limit. So the real wall clock is the
slowest single source, not the sum. Twenty-eight keywords at one request a second is thirty
seconds, in parallel with everything else. It fits in a cycle with room to spare, and the ninety
minutes is an artefact of the cap rather than a fact about the work.

**The actual constraints, measured:**

| Constraint | Reality |
|---|---|
| Result cap per query | ~100 rows (Remotive, Himalayas, NoFluffJobs, Consider), 120 HiringCafe, 40 Getro. **Per query, so more queries reach deeper** — this is also why subsumption is unsafe: a broader query returns a *truncated* superset |
| Rate limit per source | Real and per source. Arbeitnow answered 13 of 33 burst queries with non-JSON; RemoteOK needs 2 s between requests |
| Wall clock | ~22 s gather against a 15-minute cycle, with embed (78 s) and describe (39 s) dominating |
| Bandwidth | Only the proxied LinkedIn tier, which is metered per user and already governed separately |
| Corpus size | Not a constraint. 15k rows against a 400k projection |

**The redesign, in order:**

1. **Per-source budgets, replacing the global one.** Each source gets a ceiling matched to its own
   rate limit, with the global number kept only as a safety ceiling far above the sum. Remotive
   being starved has nothing to do with HiringCafe being expensive, and a single cap makes them
   compete for a resource they do not share.
2. **Round-robin over distinct keywords within a source, not over users.** The fold has already
   deduplicated across users by this point, so keyword-level fairness *is* user fairness the moment
   demand overlaps — and adding a user with terms somebody already asked for then costs nothing at
   all. This is the change that removes user count from the constraint.
3. **Two live defects in the current implementation**, both visible in a six-cycle simulation of the
   real config:
   - Sources are drained one at a time. `_stable` sorts by `QueryKey`, whose first field is
     `source`, so each user's queue is grouped by source and one board is finished before the next
     is touched. **Remotive is not queried until cycle 5** — seventy-five minutes — and every source
     is silent for an hour at a stretch.
   - `if key in taken: continue` costs a user their whole turn when a query is shared, rather than
     advancing them to their next unserved one. Latent at two accounts with zero overlap; it bites
     exactly as overlap grows, and it systematically serves users with popular terms last.
4. **HiringCafe is then the only long pole** — 117 of the 318, because it is the one free-tier board
   with a real location model and `europe`, `european_union` and `budapest` are nested. That is a
   per-source subsumption table, not a general rule, and it stays behind the result-cap argument.

**Not part of this:** a per-stem yield history (6o.2) still cannot be built, because nothing records
which query found which row. `corpus` has a `source` and no query.

### 6s — every source needs a keyword and a time filter (added 2026-08-04)

**The owner's rule, and it is the right split: keyword and time are primary, location is not.**
Location, remoteness and contract type can all be recovered from a posting we already hold, so they
are per-user filters applied at scoring and delivery. Freshness and subject cannot be recovered —
a job we never fetched is a job nobody can score.

Audited 2026-08-04, and the picture is uneven:

| | keyword | location | time |
|---|---|---|---|
| Remotive, Himalayas, NoFluffJobs ×2, Consider, Getro | server-side term | none | client-side |
| Arbeitnow | server-side term | none (remote flag only) | client-side |
| HiringCafe | server-side term | real region model | **server-side** |
| Jooble | server-side | server-side | client-side |
| ATS family ×9, RemoteOK, WeWorkRemotely, WorkingNomads, Jobicy, TheMuse, Profession, DreamJobs, JustJoinIt | **none** | none | client-side |

**Time is now real** ✅ **2026-08-04.** `freshness_hours` was rendered in the admin panel and read
by exactly one caller — the admin route that renders it — while the harvest computed its own window
from user configs. It is passed into `build_source_configs` now, per source, and reaches
`posted_within_hours` as well as `max_age_hours`, because the ATS family's `JobFilter` prefers the
former and a flat platform constant of 72 was outranking everything.

The defaults are set from three days of measured ingestion rather than taste. A uniform six-hour
window would have kept 99.9% of Arbeitnow, 41% of Greenhouse, **4% of Recruitee and 2% of Workday**:
a company board is reached when our harvested token list gets to it, which has nothing to do with
when the job was posted. One number is not a simplification here, it is a 96% loss on two sources.
And a stored override map is now merged over those defaults rather than replacing them — the live
setting names three sources, so replacement silently dropped every other source to six hours.

**Keyword is the open half.** Eight sources have no search parameter upstream at all: RemoteOK
serves a full dump, WeWorkRemotely is an RSS feed per category, WorkingNomads returns everything.
For those the only possible keyword filter is client-side, and **that is the one this project has
measured as harmful** — 239 of 376 jobs scoring ≥60 had a keyword in the title, and turning it on
took eleven sources to zero ingestion for six hours on 2026-08-03. So the answer for a feed-shaped
source is to fetch it, apply the time window, keep everything, and let per-user scoring decide,
which is what "harvest broadly, match per user" has always said. Worth checking per source whether
an unused upstream parameter exists — Jobicy takes a `tag`, TheMuse takes categories — since a
server-side filter is a different mechanism from discarding what already arrived.

### 6bd — what grows and nothing drains (added 2026-08-10)

**Audited on the owner's instruction: "make sure there are no backfills or secret sink states where
jobs just stack and queue up for no reason."** Four found. Three are unbounded growth with no
mechanism at all; one is a mechanism that exists, is tested, and has never been called.

The corpus was named as the exception — "the corpus doesn't count because we take jobs from there
to score and deliver and also after 30d archive those jobs". **That archive does not exist.**

| what | measured 2026-08-10 | what drains it |
|---|---|---|
| `user_job_state` | 88,041 rows / 26 MB | nothing |
| `corpus` | 46,005 rows / **386 MB**, 0 ever trimmed | `trim_cold` — **no caller** |
| `jobs` (the queue) | 3,865 rows, all `done`, back to 2026-07-28 | nothing |
| model artifacts on disk | 34 MB, `v1`–`v4` for one account | `prune_model_artifacts` — **no caller** |

Both dead drains have tests, which is what makes them dangerous: `tests/test_corpus_repository.py`
asserts `trim_cold()` trims, so the suite is green and the feature is absent. That is the §5
defect — a mechanism with a friendly face and no consumer — and it is why the platform is 386 MB
at fourteen days old with nothing removed.

`user_job_state` is the one that grows fastest, because it gains a row per *(user × corpus job)*
considered: it scales with corpus size **times** account count. 88,041 rows for two accounts in
two weeks.

**Not sinks, checked and cleared:**

- The 30,442 rows with `score IS NULL` are deliberate. `score_lane.skip()` writes a tombstone for
  a row the filter excluded or the centroid rejected, and removing them makes the scorer re-read
  those rows every cycle forever. They are the fix for a backlog, not a backlog.
- `retire_stale_matches` is wired and running (`libs/queue/queue.py:140`).
- No dead-letter build-up, no expired sessions, no lane pauses.
- The `label` lane's six-day stall was a real sink and was fixed on 2026-08-10 (`2137ad0`).

**What has to be decided before anything is built**, because all of it deletes user data:

1. **Retention window.** `CORPUS_HOT_DAYS = 90` in code; the owner has twice said 30. Which.
2. **Archive, not delete.** The stated requirement is "stored away somewhere else in a file, don't
   perma delete them". Nothing in the tree writes an archive. Where does it go, and who reads it?
3. **`user_job_state` is the harder half.** Trimming corpus rows does not shrink it, and a user's
   scored history is what stops re-scoring. Deleting a row means that job can come back as new.
   `pinned` protects applied jobs; nothing protects the rest.
4. **Completed queue rows and old model artifacts** are the easy two: nobody needs a `done` job
   from July, and `KEEP_MODEL_VERSIONS = 2` already states the intent for artifacts. One artifact
   on the box belongs to a **deleted user** — 24 MB for an account that no longer exists.

**Sequencing note:** the two easy drains can ship without answering 1–3, and should, because they
are the ones with an existing stated intent to enforce.

✅ **Closed 2026-08-11, and two of the three "drains" turned out to be the wrong mechanism.**

The owner's decisions: **retention is 30 days**; a row **leaves whole and is archived**, never nulled
in place; `mark_dormant` is **deleted**, not wired, and replaced by a last-active column an operator
reads; re-ingestion of an archived posting is **accepted**.

| what | resolution |
|---|---|
| `corpus` | `libs/corpus/archive.py` — write to a gzipped JSONL archive, then delete. Runs on the harvest tick, 1,000 rows a pass, no new timer |
| model artifacts | pruned at the end of `train_user`, with the **caller unlinking the files** — the repository only ever returned the paths |
| the orphaned 24 MB | `deploy/scripts/prune_orphaned_artifacts.py`, dry-run by default. Unreachable by the pruner because the account's rows were CASCADE-deleted |
| dormancy | deleted entirely; `last_active_at` reported in the accounts list beside the delete control |
| `user_job_state` | drained by the same pass, one rule: a row survives while its posting does, or because it records what that account's own user *did* |

**`user_job_state` needed a second half, and it is the interesting one.** Deleting a posting takes its
state rows with it, which handles most of the table. But a posting one account labelled stays forever —
correctly — and every *other* account's score row against it stayed too, with nothing that would ever
remove it. That is growth in **accounts × kept postings**, not in the retention window, and it is why
88,041 rows existed for two accounts. `forget_stale_state` removes those; a score is reproducible from
the posting and the model, so unlike a posting there is nothing to archive. The test asserts the
invariant rather than a count: after a pass, no row is both past the window and recording nothing.

**Measured, per rule 4**: retention's "does any account have a label on this posting" is a lookup by
`job_id` alone, and `job_id` is the second column of `user_labels`' primary key, so the PK cannot serve
it. On a scratch database at 50,000 postings / 100,000 state rows / 2,000 labels, adding
`ix_user_labels_job` took the candidate query from **21.2 ms to 10.6 ms** and turned a sequential scan
of every label into an index-only scan.

**Two findings worth keeping, because both were invisible and neither would have raised:**

1. **`trim_cold` was silently destroying training sets.** The trainer joins `user_labels` to the
   corpus and requires `embedding IS NOT NULL`. Nulling the embedding therefore removed that label
   from every future retrain while leaving the label row in place — a smaller training set and a
   worse model, with nothing to see. Only harmless because it had never run.
2. **`pinned` did not mean what it said.** It was supposed to mean "labelled or acted on", and two of
   the three label writers never set it — including the bulk labeller that produces most of every
   training set. The replacement asks `user_labels` and `user_job_state` with `NOT EXISTS`, so the
   answer is derived rather than copied. **This is §5's defect in its purest form**: the flag and the
   thing it described disagreed, nothing errored, and the enforced copy was not the visible one.

**And the bug deleting `mark_dormant` removed**: it set `status='dormant', active=False`, while the
login path restored only `status`. `active_configs()` requires both, so a returning user would have
looked active and harvested nothing, forever. Unreachable only because the sweep had no caller.

### 6az — the ATS backfill doubled the cycle time (added 2026-08-10)

`f8da2a1` taught the harvester to read company boards out of posting URLs it already stores, and a
one-off backfill over all 45,902 corpus URLs enrolled **304 new boards, taking the live token list
from 337 to 641**. That is the fix for the closed loop in **6ay** and it worked.

It also roughly doubled what the ATS tier polls each cycle, and **the cycle went from 30.7 seconds
to over four minutes on the first run afterwards** — still running when this was written.

The budget is `HARVEST_CYCLE_BUDGET_SECONDS = 11 * 60`, below `harvester.service`'s
`TimeoutStartSec`, and a cycle that overruns is killed **with the stages behind it silently
skipped** — which is exactly the failure `test_schedules.py` was written for. Gather was already
the slowest stage at 23 seconds of a 30-second cycle.

**Resolved the same afternoon: it fits, and the cost is not where it looked.**

| cycle | duration | links | new jobs | slowest stage |
|---|---|---|---|---|
| 13:02, before | 30.7 s | 285 | 2 | gather 23 s |
| 13:22 | **8.4 min** | 1,553 | **1,084** | embed 385 s |
| 13:35 | 5.6 min | 1,252 | 115 | embed 216 s |

Peak was 8.4 minutes against an 11-minute budget — it held, with 2.6 minutes of margin, and fell
again as the one-off backlog from 304 newly-polled boards was absorbed. Gather was 39 seconds:
**polling twice the boards is not what costs the time, embedding what they return is.** The
discovery step itself measured 172-329 ms.

`empty_sources` fell from 10 to 4, and 1,335 jobs arrived in forty minutes against roughly two a
cycle before.

**What it did for the account it was built for**: 39 of those 1,335 were mechanical or automotive.
The *rate* barely moved — 2.9%, the same share as before — but the volume did, which is the whole
point. The corpus was never going to become a mechanical-engineering board; it needed to be large
enough that 2.9% is a real feed rather than nothing.

**Left open**: the margin is thinner than it looks. A future backfill, a second proxy account, or a
slower embedder would put a cycle over 11 minutes, and the failure is silent — stages behind the
overrun are skipped, not retried. Worth a warning when a cycle exceeds some fraction of its budget,
rather than discovering it from a corpus that stopped growing.

✅ **Closed 2026-08-11.** `HARVEST_CYCLE_WARN_FRACTION = 0.75` in `libs.settings`, read by
`run_cycle`, which now times *itself* and not only the embedder it was already handing the deadline
to. Set from the three cycles above: 8.4 min (76%) warns, 5.6 min (51%) and 30.7 s (5%) do not. A
fraction of the existing budget rather than a duration of its own, so it cannot drift from it (§6).
Still open by design: the budget remains a module constant with no operator control, on the grounds
that nothing has yet needed to change it on a live box.

### 6ay — the ATS company list was a closed loop ✅ **done 2026-08-10** (`f8da2a1`)

Tokens came from one place, hiring.cafe's `board_token` field, and hiring.cafe is queried with our
users' keywords — so the boards polled were the boards our existing users had already surfaced. All
336 live tokens were software startups on a platform where nine of seventeen sources are ATS boards
polling that list. A mechanical engineer had 2.9% of the corpus.

Fixed by reading the token out of any posting URL, from any source. Kept here because the *shape*
recurs: a discovery mechanism fed only by its own output cannot widen, and nothing errors while it
fails to.

### 6be — what scales with user count, measured before anything is changed (added 2026-08-11)

**Audited on the owner's instruction: find the implementations that lean on user count and will cost
latency.** Five, and they are all the same shape — a loop over every account with platform-wide work
inside it. Measured on the live box, 2026-08-11: 53,383 corpus rows, **100,583 `user_job_state`**,
480 MB, **two** active accounts.

**The cliff, and it is in the thing that watches for cliffs.** `EXPLAIN ANALYZE` of `pending_matches`
against production, for one account:

```
Parallel Seq Scan on user_job_state  (actual rows=0)
Execution Time: 25.051 ms
```

A **full sequential scan of all 100,583 rows to return zero**, once per account, every fifteen
minutes. `ix_user_job_state_pending` exists and the planner declines it, because each account owns
half the table — an index is no cheaper than the scan when the predicate selects half of everything.

That is ~50,000 state rows per account, and the scan is over the *whole table* for *each* account. At
fifty accounts the table is ~2.5M rows and one health check is order **thirty seconds**, against
`health.service`'s `TimeoutStartSec=60`. **The monitor is the first thing that breaks**, and a
monitor whose own failure is silent is what `OPERATIONS_PLAN.md` §1 exists to warn about.

| where | per account | when |
|---|---|---|
| `libs/ops/health.py:138` `user_health` | ~6 queries, incl. the seq scan above | every 15 min |
| `libs/queue/queue.py:134` `dispatch_due_notifications` | `cutoff_for` + `filters_for` + retire (UPDATE with a join) + a probe | every notifier tick |
| `libs/ops/pipeline.py:177` | `filters_for` + `cutoff_for` | every admin page load |
| `services/harvester/cycle.py` `_enqueue_scoring` | one enqueue each | **inside the 11-minute harvest budget** |
| `services/harvester/describe.py` proxied pass | proxy lease + secret decrypt + fetches | same budget |

**The cheapest fix first, and it is not an index.** `filters_for` calls
`settings.get(session, "job_max_age_hours")` and `settings.source_min_ages(session)` — **two
platform-wide values, re-queried once per account**, identical every time. Hoisting them out of the
loop removes 2N queries and changes no behaviour. `cutoff_for` re-reads the `User` row it was handed.

**What to do, in order** — and nothing here ships without the number it was justified by (rule 4):

1. Hoist the platform-wide reads out of the per-user loops. No behaviour change, 2N queries removed.
2. Re-measure `pending_matches`. A covering index on `(user_id, score) WHERE notified_at IS NULL AND
   retired_at IS NULL` may still lose to the scan; if it does, the answer is to stop asking per
   account and compute every account's count in **one grouped query**.
3. `_enqueue_scoring` and the describe pass are inside the cycle budget. The budget warning shipped
   2026-08-11 will fire from user growth alone, which is the correct place for it to surface.

✅ **Done 2026-08-11, and the drill was run first.** A scratch database at **50 accounts, 53,000
corpus rows and 2.65M `user_job_state` rows** — the production ratio, and its distribution: 93% of
live state rows satisfy `notified_at IS NULL AND retired_at IS NULL`, so the fixture is not
optimistic.

| | before | after |
|---|---|---|
| `user_health`, 50 accounts | **18.83 s** | **1.00 s** |
| queries | 351 | 156 |
| queries per extra account | 5.0 | 3.0 |

**18.8× faster, and the extrapolation that motivated this was wrong in the honest direction** — the
earlier "order thirty seconds" was a guess, the measured baseline was 18.8. The cliff was real; the
number was not.

Three changes, in the order they were measured:

1. **`PlatformWindows`, read once per pass.** `job_max_age_hours` and the source floors are operator
   settings, identical for every account, and `filters_for` read both from the database *per
   account*. Passing them down removed 2N queries and changed no behaviour. Not a cache: nothing is
   stored and nothing expires, so there is no second copy to go stale (§1).
2. **The platform-wide questions asked once.** Last delivery and proxy status were a query each per
   account; both are now one grouped query for everybody.
3. **`ix_ujs_owed`, and it is the whole of the 9.5 → 1.0 second step.** `ix_user_job_state_pending`
   could not serve "has this account anything owed": 95,203 of 101,903 live rows satisfy its
   predicate, so it selects 93% of the table and the planner correctly ignores it. `score` is the
   selective column — 30,442 of those are `score_lane.skip()` tombstones with no score at all — so
   `(user_id, score) WHERE … AND score IS NOT NULL` turns the common answer, *nothing owed*, into a
   seek that reads no corpus rows.

**One behaviour change, stated because it is one**: `pending_matches` stops counting at
`PENDING_MATCH_CEILING = 200`. Its only consumers are a `> 0` test and the number in the
`silent_feed` message — nothing in the panel reads it — and nobody acts differently on 400 than on
4,000. The point is that the cost was otherwise **proportional to how badly delivery was broken**: an
outage leaves thousands owed per account, and the monitor that should report it would be the thing
that timed out. The alert now renders `200+` rather than `200`, because a number that is really a
floor and does not say so is what an operator plans against.

**The guard is a relationship, not a stopwatch.** `test_the_health_check_does_not_ask_the_platform_a
_question_per_account` counts queries at two account counts and fails if the per-account cost grows;
timing would be flaky and would not say what broke. It fails at 5.0 queries per account against the
previous code and passes at 3.0.

**Still open, and deliberately**: the three remaining per-account queries are per-account by nature
(this account's config, its own cutoff, its own owed count). `_enqueue_scoring` and the describe pass
inside the harvest budget are untouched — they are enqueues rather than scans, and the cycle's own
budget warning will report them if they ever matter.

### 6bf — every source reports when a posting went up, and the filter can trust it (added 2026-08-11)

**The owner's question, and the measurement says yes.** Asked whether sources carry the posting's own
date, so that a 24-hour harvest sweep every fifteen minutes can tell a genuinely new posting from an
old one rather than judging everything by one global window. Measured over seven days of live corpus:

**`posted_at` coverage is effectively total** — 36,000+ of ~36,300 rows across twenty sources. And
most sources hand us a posting within about two hours of it going up:

| source | rows/7d | avg hours old when found | date-only stamps |
|---|---|---|---|
| linkedin | 26,852 | 1.9 | 0 |
| smartrecruiters | 3,775 | 1.3 | 0 |
| ashby | 1,118 | 0.9 | 0 |
| greenhouse | 385 | 1.6 | 0 |
| justjoinit | 185 | 0.1 | 0 |
| adzuna | 1,561 | **14.9** | 0 |
| hiringcafe | 545 | 14.8 | 212 of 545 |
| workday | 145 | 13.6 | **145 of 145** |
| workable | 8 | 12.2 | **8 of 8** |

**The three slow ones are two different problems, and conflating them is what the per-source floors
do.**

- **workday, workable, and 39% of hiringcafe stamp a date, not a time.** Read as a time, a midnight
  stamp makes a posting look ~12 hours old on average — and 13.6, 12.2 and 14.8 are all ≈ half a day,
  which is the arithmetic artifact rather than a statement about the job. `_fresh_enough` already
  detects this (`date_trunc('day', posted_at) = posted_at`) and judges those rows on `first_seen_at`.
  **Their 168-hour floors are therefore belt-and-braces on a problem already solved**, and are worth
  re-measuring rather than trusted.
- **adzuna is genuinely 14.9 hours behind, with zero date-only stamps.** That is *our* lag, not the
  posting's age: the free tier allows ~250 calls a day against ninety-six cycles, so each (country,
  keyword) pair is asked roughly once every twenty-four hours. A floor is the right answer here, and
  48 hours is defensible.

**So `job_max_age_hours = 6` was never what was throwing jobs away**, and the floors exist precisely
to stop it doing so. The defect was the retirement sweep ignoring them — fixed 2026-08-11, see
`CHANGELOG.md`.

**What this opens, and it is worth doing**: the floors currently answer two questions at once — "how
stale is this board's clock" and "how far behind are we on this board". Now that `posted_at` is known
to be near-universal and its date-only cases are detectable, a floor only needs to cover *our* lag.
Recommended next: re-measure each floor against `avg_h_old_when_found` per source and cut the ones
that are covering for the date-only rule instead. Every number above is reproducible from one query
over `corpus`.

### 6bg — the keyword features are worth keeping, measured (added 2026-08-12)

**Asked because they looked like extras.** `job_features` glues nine numbers onto a 768-dimension
embedding, and only three of them read the account's profile at all — `core_stack_count`,
`offstack_count` and `region_lock_flag`, built by `feature_spec` from `skills.*`,
`experience[].stack`, `projects[].stack`, `not_list` and `identity.work_eligibility`. The other six
are regexes over the posting's own text and need no profile. Three numbers out of 777 is a plausible
thing to delete, and 6q had already written that the keyword terms were "an addition" because "the
embedding carries the signal".

**They are not extras. Measured against both live accounts' real training sets, 2026-08-12:**

| account | comparison | paired delta (avg precision) | t | folds won |
|---|---|---|---|---|
| owner (2,647 labels) | all 9 vs the 6 needing no profile | **+0.0075** | **+5.18** | **18/20** |
| owner | all 9 vs embedding alone | +0.0119 | +7.69 | **20/20** |
| second account (340 labels) | all 9 vs the 6 needing no profile | +0.0074 | +1.85 | 12/20 |
| second account | all 9 vs embedding alone | +0.0146 | +2.74 | 15/20 |

Same estimator, same repeated stratified folds (5x4), scored as average precision — the measure the
trainer's own bake-off already records.

**The analysis is the point, and the first version of it was wrong.** Comparing the three variants'
mean scores with their independent spreads, the effect disappeared: +0.0075 inside a fold spread of
0.029 to 0.059, which reads as unmeasurable. Paired on identical folds — where the spread that
matters is the spread of the *difference* — the same data gives t=+5.18 and 18 of 20 folds. An
unpaired comparison of cross-validated means will hide any small consistent effect, and this one
would have been deleted on the strength of it.

**Effect size, stated plainly**: about 2% relative improvement in average precision. Real,
significant on the account with enough labels, and reproduced at the same magnitude on an unrelated
career. Not transformative. Worth keeping, and worth knowing it is worth about that much rather than
assuming either way.

**What this means for the schema work**: `ProfileSchema` cannot shrink to nothing. After the CV path
stops reading it (6q), the fields `feature_spec` needs are the ones that stay — five paths, not
fifty.

### 6bi — the CV bench, and the third-person draft measured (added 2026-09-12)

**Where to pick this up.** The tailoring half is measured and answered; the setup half is not
started. Nothing is blocked on code — it is blocked on the account's Claude rate limit and on a
decision.

**What was built.** `scripts/cvlab/` — the CV equivalent of `coverlab`, and the first runner
`libs/prompts/eval_cv.md` has ever had. `run.py` writes CVs through the production call
(`services.docgen.build.tailor`, `CV_MODEL`), scores them with `cvchecks.py` (first person, colon
bullets, em-dashes, cliches, profile words, entries, estimated pages), judges them with `eval_cv.md`
on Sonnet, and compares variants **paired by posting with the spread and standard error reported**.
`live` is read from `libs/scaffolds/tailor_cv.md` at run time, so the baseline cannot drift from
what a new account is seeded with, and no live prompt was edited (§3a).

Not in git, deliberately: `scripts/cvlab/candidates/` (two real people's profile files, pulled from
production — the `Candidate` docstring carries the query to re-pull them) and `scripts/cvlab/out/`
(the generated CVs and their cached verdicts).

**The measurement, 72 cells, 12 paired posting groups, 3 samples each.** `d-both` is the two drafts
together — third person in `MOST COMMON FAILURES` and the profile-paragraph rule, plus the
"when there is not enough directly relevant experience" fallback block.

| measure | d-both minus live | +/- SE | reading |
|---|---|---|---|
| first person per CV | -1.25 | 0.38 | moved. Andras 2.5 -> 0.0, six groups down, none up |
| profile words | -6.64 | 1.48 | moved |
| colon bullets | -0.50 | 0.13 | moved |
| em-dash violations | 0.00 | 0.00 | zero in both arms |
| **overall /100** | **-1.06** | **1.03** | **did not move** |
| six_second_pull | -0.11 | 0.13 | did not move |
| role_angle_fit | -0.03 | 0.19 | did not move |
| relevance_coverage | -0.19 | 0.12 | did not move |
| achievement_quality | +0.03 | 0.15 | did not move |
| human_voice | +0.06 | 0.15 | did not move |
| defensibility | +0.19 | 0.26 | did not move |
| keyword_integration | -0.22 | 0.23 | did not move |

**So the drafts do exactly what they claim mechanically and do not make a better CV by the judge's
reading.** Per §4 that does not justify shipping them, and none of them has been applied.

Worth keeping beside the number, because the judge cannot see it: on the same Cadillac F1 posting,
live opens *"...materials knowledge. I develop mechanical assemblies... I prioritise..."* and the
draft opens *"...specializing in parametric CAD governance... Rebuilt a 500-component engine
assembly into a configuration-controlled model..."*. Capability claim in the first person versus a
concrete achievement in the third. That is the change asked for; the judge scored it the same.

**What is unfinished.**

1. **The decomposition** — `d-person` and `d-fallback` as separate arms, to tell whether the
   third-person half is neutral-good while the fallback half is the drag. Andras reached 32 of 36
   cells and **none of them were judged**: every verdict call was rate limited, so there is no
   quality data. The owner's arm never started. Mechanically, from what did land: `d-person` removes
   2.67 first-person references and cuts 13 profile words; `d-fallback` adds bullets (+0.42) and
   pages (+0.15), which is the opposite of the earlier worry that it was shortening CVs.
   Two paired postings is not a result — it needs re-running.
2. **The setup-side drafts**, never started: `setup.md` section 7 (write the base CV in the third
   person) and the fallback angle in the `08-role-angles.md` scaffold. These change what the setup
   agent writes at onboarding, so their effect on a CV is indirect and they need a fictional
   candidate and a setup-agent harness rather than this bench. The owner also asked to look at
   `setup-director` itself, which carries every step's instructions inline and is what actually
   decides what a new user's CV is made of.
3. **`coverlab` is broken** and has been for a while: it calls
   `build.tailor_cover(client, profile, base_cv, context, ...)` and that signature lost its
   `profile` argument when `ProfileSchema` came out of docgen. It fails on the first call.

**To resume**, with a clear rate limit and a credential at `certificates/anthropic.key`:

```
python scripts/cvlab/run.py --candidates andras,owner   --variants d-person,d-fallback --samples 3 --judge --concurrency 2   --only <the same 6 slugs per candidate as the d-both grid>   --key-file certificates/anthropic.key --out scripts/cvlab/out/split
```

Concurrency 2, not 6: six tripped the account's rate limit twice and the backoff then ate whole
runs. Finished cells and their verdicts are reused, so a re-run only buys what is missing.

### 6bh — an LLM-written term list is worse than the field concatenation (added 2026-08-12)

**Tested before the prompt was written, and it is why the prompt was not written.** The plan was to
replace `feature_spec`'s schema reads with a per-user file the setup agent writes — the last thing
`ProfileSchema` is needed for on the scoring side, and so the last obstacle to removing it. The
argument for it was that today's `core` list is a mechanical concatenation of `skills.*`,
`experience[].stack` and `projects[].stack`, in which a technology named once in a 2019 internship
weighs the same as the one they use daily, and that a model reading the whole profile would judge
better.

**It does not.** Both lists through the same `_terms` normaliser and the same nine features, so the
only difference is which phrases went in. Paired on identical folds, average precision:

| account | schema | llm | paired delta | t | folds won by llm |
|---|---|---|---|---|---|
| second (340 labels) | 0.5812 | 0.5811 | −0.0002 | −0.05 | 8/20 |
| owner (2,647 labels) | 0.5967 | 0.5918 | **−0.0050** | **−4.75** | **2/20** |

A tie on the smaller account and a significant loss on the one with enough labels to be sure.

**Why, and it is the opposite of the hypothesis.** The model *broadened* rather than tightened: 108
core terms for the owner against the schema's 55. `core_stack_count` saturates at 8 hits and is
normalised by 8, so a longer list makes more postings look equally core and the feature stops
discriminating. The concatenation is narrower by accident and better targeted for it.

**What this closes and what it does not.** `feature_spec` keeps reading `ProfileSchema` —
`skills.*`, `experience[].stack`, `projects[].stack`, `not_list`, `identity.work_eligibility`, five
field paths. The schema does not fully go away, and the end state is a small shape at two boundaries:
the model's reply at capture, and those five paths at scoring. `docprompt.py` is unaffected and can
still go; that is the CV path, measured separately.

**Corrected 2026-08-12, and the correction matters more than the result.** Both A/Bs above were
scored on plain stratified folds, and ~10% of each training set is the *same* (company, title)
appearing more than once — the multi-city postings of 6g, where one role listed in 22 cities is 22
rows with 22 distinct `content_key`s, so the dedup key cannot see them. Plain k-fold splits those
copies across train and test, and the model is scored on a job it memorised.

Re-run with `StratifiedGroupKFold`, every copy of a job held in one fold:

| | plain folds | grouped folds |
|---|---|---|
| second account, all 9 features | 0.5812 | **0.5455** |
| owner, all 9 features | 0.5966 | 0.5911 |
| second, 3 profile features | −0.0074, t=−1.85 | **−0.0052, t=−2.67** |
| owner, 3 profile features | −0.0075, t=−5.16 | **−0.0054, t=−2.36** |
| owner, all 9 vs embedding | −0.0118, t=−7.60 | **−0.0113, t=−4.74** |

**Absolute average precision was overstated by up to 0.036** on the smaller account — the numbers in
6bg's table are optimistic and should be read as grouped. **The conclusion survives**: the features
still earn their place on both accounts, at an effect nearer −0.005 than −0.0075, and the second
account's significance *improved* under the stricter test.

6bh was not re-run grouped. Its conclusion was "change nothing", so a taint there costs an
opportunity rather than a regression — but the −0.0050 it measured is the same order as the taint, so
that one should be treated as unproven rather than settled.

**The honest limit of this result**: one prompt wording was tested, not the idea. A prompt that capped
the list — "at most fifteen, most central first" — might beat the concatenation, because the failure
here is length rather than judgement. Cheap to retest with the same two scripts if it is ever worth
it; the harness is `extract_terms.py` plus `score_termlist.py`, split because no image carries both
SECRETS_KEK and sklearn.

## Phase 7 — the pipeline, in the order it has to be right (added 2026-08-04)

**The owner's sequencing, and it is the correction to how this work was being picked up.** The
entries below were being treated as a menu; they are a chain, and doing a later one first means
building on something unverified.

> **Stage 1 — the queries are right.** ✅ **Done 2026-08-04.** Every source is asked in the shape it
> reads, with the keywords a user actually typed and the time window an operator set, and each one
> returns results we can see. Nothing downstream is worth building while a source is being asked a
> question it ignores. → **6t**, **6v**, and the verification below.
>
> **Stage 2 — the corpus stores a record, not a blob.** Jobs arrive as structured rows: title,
> description, country, field, and the rest. Extraction happens once at ingest, for everyone. →
> **6w**, **6z**.
>
> **Stage 3 — filtering is fast and happens before scoring.** Only the jobs a user could plausibly
> want reach their model. → **6u**, **6x**.

Stage 1 is not "the code is written". It is: for **every enabled source**, we have seen that the
keyword reaches it, the window reaches it, and rows come back — **and every control in the admin
panel that governs stage 1 has been shown to reach the thing it names.** Done 2026-08-04; six of the
ten limits in the catalogue turned out to govern nothing, and a test now fails if a seventh is ever
added without a consumer.

**Each stage adds its own row to the latency drill-down**, and those rows are much of why the stages
are worth doing. 6p measures six handoffs today; stages 2 and 3 add two more, and both are places
work can quietly pile up:

- **Stage 2 — "found → structured".** ❌ **Not built, and the reason is the interesting part.** The
  plan assumed extraction would be a pass of its own, with a queue behind it that could back up.
  It is not: `read_country` runs inside the same `INSERT` that sets `first_seen_at`
  (`libs/corpus/repository.py`), so the span is zero by construction and there is no backlog column
  to count. **A latency row for it would be a permanent green measuring nothing** — which is worse
  than no row, because a reader would take it as evidence the stage is healthy. If structuring ever
  moves off the insert path it needs this row on the same day; while it is inline, it does not.
- **Stage 3 — "structured → filtered".** ✅ **done 2026-08-06.** Built as `filter_effect` in
  `libs/ops/latency.py`, and deliberately **not as a duration**: the filter costs about four
  microseconds a row, so timing it would report scheduler noise, while what it *removed* is the
  before/after count 6o.1 demands. Per account rather than per platform — one user whose filter
  rejects everything is invisible in a total, and a feed silenced by a tight filter looks exactly
  like a feed with nothing new.

  Judged at one end only. **Everything removed** is a feed that has been turned off whatever the
  tuning intended, so it is red; **nothing removed** is cold start, where `centroid.keep` fails open
  on purpose, so it is not. There is no defensible amber between them, and a threshold picked to
  look reasonable is a colour an operator learns to ignore.

  No new column: `skip()` already writes a null score with `scored_at` set, and nothing else on the
  platform produces that combination.

The drill-down takes a new row by adding one entry to `STAGES`; forgetting to add it is how a stage
ends up invisible.

**Stage 1 closed 2026-08-04**, with what it cost written down because the pattern is the point:

| Found | |
|---|---|
| The query set was wired to two sources that were not enabled | the fold, the budget and the carry-over governed **zero requests** |
| `union_keywords` read the wrong level of a config | every board fetched its unfiltered feed |
| Eight sources fed a query shape only two of them read | silently, since a mis-shaped query looks like a broad one |
| Seven sources ignored the keyword entirely | ~35% of intake, removed |
| The fold key was typed into search boxes | `engineer stress`, and every Hungarian term truncated |
| Two sources ignored the operator's freshness window | 81-hour postings into a 48-hour window |
| Six of ten operator limits governed nothing | including the one the owner reported |
| LinkedIn searched 3 of an account's 23 keywords | on the source producing 337 of 348 matches |

**Not one of these raised an error**, and the suite was green throughout every one of them. What
now fails instead of shipping: a limit without a consumer, a window that misses a key an adapter
reads, a filter that rejects an ordinary posting, a keyword-filtered source given a second thing to
judge on, and a fold key emitted as a search term.

**Deliberately left for after beta**, so the phase can close: the four LinkedIn scaling limits above
(concurrency, no cross-user dedup), Arbeitnow and RemoteOK as pure feeds (6t), Consider and Getro's
board lists, and JobSpy's Indeed and Google adapters. None of them blocks a working beta; all of
them are volume rather than correctness.

### 6t — sources, and the seven taken out (decided 2026-08-04)

**Every source was pinged from the production box** with a real keyword, an unrelated keyword and
nonsense, and asked whether the answer changed. Seven answered identically to all three. A source
that cannot be asked for anything is not part of a targeted harvest — it is a feed we re-ingest and
filter afterwards, which is a different design and a post-beta decision.

| Source | Why it went | Cost |
|---|---|---|
| **arbeitnow** | identical 175 results for `engineer` / `nurse` / `zzqqxwv` / empty | 4,236 rows in 7 days, the largest single contributor — and all 33 of our queries a cycle refetched one page |
| **remotive** | identical 31 results for the same four | 2 rows |
| **remoteok** | `/api` is a full dump, no search parameter exists | 233 rows |
| **dreamjobs** | 1 result, unchanged by any term | 0 rows |
| **consider** | iterates `cfg["boards"]`, which nothing sets | **0 rows, ever** |
| **getro** | the same | **0 rows, ever** |
| **nofluffjobs_hu** | identical config to `nofluffjobs`, so the identical request | 0 rows — every one deduplicated away |

Roughly 35% of intake, almost all of it Arbeitnow. **Accepted deliberately**: the owner's call is
that sources and queries have to be correct before volume is worth anything, and a feed we cannot
target is volume rather than coverage.

**What remains, and how each is asked:**

| | keyword | measured |
|---|---|---|
| himalayas, nofluffjobs, hiringcafe | server-side, via `cfg["queries"]` | 6/0, 123/0, 40/0 |
| profession | server-side, one request per keyword | 15/0 |
| justjoinit, jobicy, themuse, workingnomads, weworkremotely | client-side over **title + description + tags** | 4→1, 17→13, 24→21, 28→5, 18→9, all 0 on nonsense |
| ATS ×9 | none — a company board has no search API | filtered only by time |
| linkedin | JobSpy, a real keyword search | per-user, own proxy |

**Post-beta, in this order.** 1. Arbeitnow and RemoteOK back as *pure feeds* — one unqueried fetch
per cycle each, targeted by the corpus filter in 6u rather than by a query. That is 4,469 rows for
two requests (*done 2026-11-22, Phase 8 item 56: Arbeitnow now three pages a run*). 2. Consider and Getro
need board lists before they can return anything. 3. JobSpy
already reaches **Indeed and Google** through the same adapter as LinkedIn, which is the cheapest
real coverage increase available and needs only enabling and measuring.

**Two rules now settled for the query set:** keyword and time are the only axes. Time comes from the
operator's per-source setting in the admin panel and nothing else. Location is gone from queries
entirely — one board has a location model worth the name, every location a user picks multiplies
that board's query count, and a posting's country is on the posting.

### 6u — the corpus knows what a job is, so the scorer stops reading all of it (added 2026-08-04)

**Owner's design, and it replaces the prefilter argument in 6n.4 / 6o.1 with something safe.**

Today `score_lane` selects **every embedded corpus row** the user's current model has not seen —
`embedding IS NOT NULL` and a version comparison, nothing else. Every account scores the whole
corpus. At 15k rows that is merely wasteful; at the 400k projection it is the platform's largest
recurring cost, and it is paid per user.

The rejected fix was a keyword prefilter, and it was rejected on measurement: 239 of 376 jobs
scoring ≥60 had a keyword in the title, so it discards a third of the good matches — the unusually
worded ones, which are often the interesting ones. **The owner's version avoids that entirely,
because it filters on facts rather than on wording.**

**At ingest, strip and store what a job factually is.** Country, region and city; salary and its
currency and period; contract type; seniority where the posting states it. These are already in the
text and are thrown away today — `corpus` keeps a free-text `location` string and nothing
structured. Stored as columns beside the link, title and description, they make the cheap questions
cheap:

- **Country.** The largest and safest cut. A user searching Hungary and the EU has no use for a
  Texas posting, and no amount of good wording changes that — unlike a job title, a country is not
  a matter of phrasing.
- **Job field**, from the user's own profile rather than their keyword list, so it stays the
  embedding-based judgement 6o.1 argued for rather than a term match.

Then scoring reads a filtered set: **only the rows a user could plausibly want**, which is also what
makes the per-user cost stop scaling with the whole corpus.

**Same shipping condition as 6o.1, and it is not negotiable:** ship with a before/after count of how
many ≥60 jobs the filter would have dropped. A country filter is much easier to defend than a
keyword one — a posting's country is a fact, and the failure mode is a mis-parsed location rather
than an unusual phrasing — but "easier to defend" is not "measured".

**This also gives the location axis a home.** It came out of the queries in 6t precisely because
this is where it belongs: asked once against the corpus, per user, on a parsed field — rather than
multiplied into every board's query set to be applied by boards that mostly cannot apply it.

**Country is a hard filter, and the trick is what "EU" means** (decided 2026-08-04).

- **Hard, not a weighting.** A user who did not choose the UK must not receive UK jobs, and no
  amount of a good title should override that. Today nothing enforces it anywhere: `_location_points`
  awards *full marks* to any posting when the user picked a region, with the comment "no posting
  spells `european_union` in its location field… the region is treated as satisfied". So selecting
  the EU currently excludes nothing at all, and a London job scores exactly like a Berlin one.
- **An unknown country passes.** Plenty of postings name no place, and a remote role frequently
  names none on purpose. Rejecting those would throw away the most portable jobs on the board, so
  absence of evidence stays what it already is elsewhere in this codebase: not evidence of absence.
  That is also what keeps the filter cheap — one indexed comparison and a NULL check.
- **The EU is a list, and the UK is not on it.** `european_union` expands to the 27 member states;
  `europe` expands to those plus the UK, Switzerland, Norway and the rest of the continent. A user
  selecting Germany gets Germany. A city implies its country — `budapest` admits Hungary — because
  somebody who named a city has certainly not excluded the country around it.
- **`remote_worldwide` disables the filter** rather than expanding to every country, since the point
  of that selection is that place does not matter.

**Fully tested is a requirement of this entry, not a nicety.** The failure is invisible: a filter
that is too tight silently costs somebody a job they would have taken, and nothing in the product
reports a job that was never scored. The tests have to cover the expansion of every location slug,
the UK-is-not-EU case in both directions, the unknown-country pass, and a job whose location string
is a city with no country in it.

Salary and contract type are deliberately **not** in this first cut. Country and job field are what
make the scorer's cost stop scaling; the rest is a later addition once this one is proven.

### 6w — a corpus row is a record, not a blob (added 2026-08-04)

**The owner's design, and it reframes three separate problems as one.** A corpus row today is a
link, a title, a free-text location and a wall of description. Everything anybody wants to know
about a job — where it is, what field it is in, what it pays, whether it is a contract — is in that
wall, and the only tool for reading it is a language model at scoring time. So the wall is read
once per user per job, which is the cost that scales worst on this platform.

**Extract at ingest, once, for everyone.** Country (6u) is the first field; `job_field` is the
second and the more valuable. Then a row carries what it *is* beside what it says, and three things
fall out of the same change:

1. **Prefiltering costs a millisecond.** `country IN (...) AND job_field = ...` is an indexed
   comparison. The alternative that was rejected — matching keywords against a title — cost a third
   of the good matches (6o.1). A field and a country are facts; wording is not.
2. **Training gets cleaner inputs.** The embedding is built from title + description
   (`libs.corpus.embedtext`). Once the country lives in its own column it can be *stripped* from the
   text rather than left in it, so the model stops seeing geography at all — which is what
   `embedtext` already says it wants and cannot currently guarantee.
3. **Reading the corpus becomes possible for a human.** The admin Corpus tab shows title, company,
   a location string and a `usable` flag, because that is all a row holds.

**`job_field` is its own piece of work — see 6z.** It belongs to Stage 2 with the rest of the
extraction, and it is large enough and interesting enough to have its own entry rather than a
paragraph here.

#### 6w.1 — LinkedIn already hands us most of these fields, and we throw them away

**The owner's instruction, 2026-08-05: read them and store them like every other job.** Verified
against `JobPost.model_fields` while measuring 6ac — JobSpy returns seven fields the adapter drops
on the floor:

| JobSpy field | Becomes | 6x priority |
|---|---|---|
| `job_type` | contract type — full-time, contract, internship | 4 |
| `job_level` | seniority | 6 |
| `company_industry` | industry | new |
| `job_function` | corroborates `job_field` | 3 |
| `skills` | skills list | new |
| `compensation` | structured salary, no parsing needed | 5 |
| `work_from_home_type` | remote / hybrid / on-site | 2 |

**This is most of 6x's inventory, already fetched and already paid for.** The proxy bandwidth, the
request, the rate-limit budget — all spent; the fields are discarded on the way into the row. So
the first slice of 6w is not extraction at all, it is *stopping the discard*: columns, an adapter
that reads them, and a migration.

Three things follow, and they are the point of putting this here rather than in a LinkedIn entry:

1. **LinkedIn rows get no special path.** They are structured at ingest and pre-filtered before
   scoring exactly like everything else. The query-side location filter on LinkedIn is a *bandwidth*
   optimisation — it stops us paying for Texas postings on the user's own proxy — and the
   corpus-side filter is the *correctness* guarantee. LinkedIn needs both because a board's geo
   search is approximate; every other source needs the second because it cannot filter at all.
2. **A field present on one source and absent on another must not filter.** By 6w's governing rule,
   unknown passes. Otherwise turning on a contract-type filter would silently delete every source
   that does not report one, which is most of them — and it would look like the filter working.
3. **These are a floor to build the extractor against, not a substitute for it.** Where LinkedIn
   states `job_type` and the extractor also reads it from the description, we get free agreement
   data: a labelled set for measuring the extractor on the rows nobody labelled.

**The rule that makes a mistake survivable, and it governs every field in this entry: no label means
no filtering.** A wrong country is recoverable, because the posting stays in the corpus and a user
who widens their selection sees it. A wrong `job_field` hides a job from the only user who wanted
it, permanently, with no symptom. So a row whose field is unknown or low-confidence is **passed
through to scoring**, exactly as an unreadable country is. The filter only ever removes rows it is
confident about, and every version ships with the before/after count of ≥60 matches lost.

**Also open: recycling.** The owner's concern is that a job filtered out for a user keeps being
re-examined every cycle for ever. **The answer is that there is nothing to remember**, and it is
worth writing down why. `score_lane` selects rows where `scored_model_version` is null or stale; a
filter is a `WHERE` clause in that same statement, so a row that fails it is never scored and never
written to `user_job_state`. Re-testing it next cycle is an indexed comparison, not a model call —
microseconds against the thing that actually costs, which is scoring. Recording rejections would
mean a row per user per rejected job (400k × every account), to save a cost that does not exist, and
would then need invalidating every time somebody edited their countries. **Not remembering is
strictly better**: a user who widens their search sees the previously-excluded jobs immediately,
with no backfill and no stale exclusion to clear.

### 6x — the filters a job can be judged on (added 2026-08-04)

Extracted at ingest as 6w describes, then available as cheap pre-score filters. In priority order:

1. **Country** — 6u, in progress.
2. **Working arrangement** — remote / hybrid / on-site. **Already separate and staying that way.**
   The location vocabulary used to carry `remote_eu`, `remote_uk`, `remote_us` and
   `remote_worldwide`, which made "where" and "how" one question whose answers could contradict each
   other, and duplicated the `remote_policy` field the config already had. Removed 2026-08-04;
   `libs.corpus.workfilter` owns this.
3. **Job field** — the classifier in 6w.
4. **Contract type** — full-time, part-time, contract, internship, temporary. Stated in most
   postings and currently discarded. A user wanting permanent work has no way to say so.
5. **Salary** — already parsed by `libs.corpus.salary` for the feed card and not stored as a
   filterable field. Deferred by the owner until country is proven.
6. **Seniority** — junior / mid / senior / lead. The most frequently mis-stated field in any
   posting, so the last one to trust and the one most likely to need a confidence floor.

### 6ax — the pipeline radar (added 2026-08-06) ✅ **done 2026-08-06**

**The owner's idea, and it is the right next thing.** One page in the admin panel showing the whole
pipeline as it moves: every stage as a node, the count of jobs currently in each, bars that change
as work flows, and a stage that is backing up marked red.

The argument for it is not decoration. Every outage in this project's short history was a stage
quietly stopping while everything around it looked fine — six hours of ingestion lost, LinkedIn dead
for five hours, a notify lane nothing fed, a labeller that never started. In each case the numbers
existed and nobody was looking at the right one, because reading them meant knowing which query to
run. **A shape you can glance at turns "is anything stuck" from a query into a look.**

The stages, which are the seven real state changes and nothing invented:

```
gather → dedup → store → describe → embed → score → deliver
```

Each shows: how many entered in the window, how many are waiting, and how long the wait is. The
counts already exist — `CycleReport.timings`, the corpus timestamp columns, `lane_timings`, and the
per-batch `score.timing` line. What is missing is one endpoint that assembles them and a page that
draws it.

**What it replaces**: the latency drill-down answers "how long did each handoff take" and this
answers "where are the jobs right now". They are different questions and both are worth having, but
the radar is the one somebody opens first.

**Worth deciding when it is built**: whether it polls or streams. A poll every few seconds is a
handful of counts and needs nothing new; a stream is a websocket and a second delivery mechanism.
The owner's instinct is a stream, and the honest answer is that polling is enough for counts that
change every fifteen minutes — the stream earns its keep only if the page is meant to feel live at
the second, which is a product decision rather than a technical one.

### 6aw — a dead letter about a state only the user can fix ✅ **done 2026-08-06**

Two docgen jobs on the operator's health page: *"this account has no confirmed profile — finish
onboarding first"*. The account had tapped **Build my CV** — which works now that the webhook is
registered — and been told *"it will arrive shortly"*, and then heard nothing.

Every piece behaved as written. `run_build` raised `NotBuildable`, the worker turned it into
`Terminal`, and `Terminal` dead-letters. But an account that has not finished setup is not a
failure, it is a state only that account can change, and the person who needs to know is the one who
pressed the button.

- **Refused at the tap**, beside the quota check and for the same reason (`TENANT_SAFETY.md` §3):
  the popup now says "Finish your setup chat first", and nothing is queued that could only fail.
- **In the worker it is a decision**, for the race where setup changed in between: the user gets a
  `document.not_ready` notification and the job completes.
- **`LlmError` stays terminal**, and also notifies. A credential that stopped working looks
  identical to one that was never right, and a run of those is worth an operator noticing.

**And the proxy alert is removed** (owner's call). LinkedIn is opt-in, so an account without a proxy
is a configuration rather than a fault — and an alert that fires for a deliberate choice trains its
reader to ignore the next one. The status stays on the account page, where somebody deciding
whether to add one can see it.

### 6at — the dead-code sweep, and what the method got wrong first (done 2026-08-06)

**Trimming, on the owner's instruction, with the scans that produced it.**

**Round 1 — functions and classes.** Walked the AST and counted references across `libs`,
`services`, `tests`, `deploy` and `web/src`. Eight defined and referenced nowhere at all:
`posted_caption`, `fetch_apply_url`, `seen_url`, `mark_notified`, `facts_version`,
`remember_capture_agent`, `_now_plus_column`, `_gather_rss`. All deleted; a re-run found **zero**
cascade.

`users.capture_agent_id` went with them, and how it was found matters: **its only writer was inside
one of those dead functions**, so the column-producer check found an assignment and passed. The
assignment was unreachable. Deleting dead code is what surfaces dead columns, and that ordering is a
real limitation of the crude check.

**Round 2 — constants.** Ten defined and used nowhere, including `DEFAULT_KEEP` — whose own comment
read *"the number should not be invented separately in two services"* — and
`HARVEST_INTERVAL_MIN = 15`, a **third** copy of the platform tick.

Then the same name in more than one module, which is the defect this project ships most often. Five
were genuine duplicates with a `libs` home already and now import it: `FEEDBACK_WEIGHT`,
`POOL_SIZE`, `DESC_CHARS`, `DEFAULT_QUERIES_PER_CYCLE`, `DEFAULT_MAX_AGE_HOURS`.

**One was worse than a duplicate.** `DEFAULT_MAX_AGE_HOURS` was 24 in `libs.ops.health` and
`services.notifier.eligibility` — how old a posting may be and still be *sent* — and **72** in
`services.harvester.source_config`, which is how far back to *ask a source*. Two meanings, one name,
three definitions. The harvester's is renamed `DEFAULT_HARVEST_WINDOW_HOURS`.

**Round 3 — modules.** `libs/corpus/timefilter.py` and `libs/corpus/filters/timefilter.py` held the
same four functions, differing only in `timezone.utc` versus `UTC`. Both were live: three modules
imported one, three the other, and `parse_date` was defined twice. The flat copy is deleted and its
importers point at `libs.corpus.filters`, which is the documented home.

**What the method got wrong, recorded because the wrong number is the actionable-looking one.** The
first scan asked "which public names are referenced only in their own file" and returned **299**.
Almost all noise: FastAPI routes are referenced by their decorator, pydantic models by annotation,
module constants by their own module. Acting on it would have deleted the working API. Narrowing to
*"referenced nowhere, definition excluded"* gave eight, all real. An earlier module scan reported
`libs/scaffolds` unused when it is loaded as data files rather than imported.

**Guards, so this does not regrow**: `test_columns_have_producers.py` now also fails when one
constant is defined in two modules, with `KNOWN_COLLISIONS` naming the legitimate ones — a per-call
token ceiling is not a duplicate of another per-call token ceiling.

**Round 4 — everything else, and most of it was already clean.**

- **`__all__` exports** nothing imports: none.
- **Dataclass fields never read**: two, both on `UserHealth` — `labels_stale` and `proxy_mb_today`.
  Computed on every health probe and discarded, and `labels_stale` cost a `COUNT` query per account
  to do it. Both removed with the query behind them.
- **API routes nothing calls**: the scan reported five and **all five were false positives** — the
  paths are built with template literals in TypeScript, which a literal match cannot see. Verified
  each by hand; every route is live.
- **Unused arguments**: mostly framework idiom (`admin: User = Depends(require_admin)` is used for
  auth, not read). One real: `score_job(location=…)` and `_score_section(location=…)`, accepted and
  ignored since location left the score. Removed, and the test that proved location did not matter
  by passing four of them now asserts the parameter does not exist — which the signature enforces
  and a test cannot.
- **Commented-out code**: one hit, a false positive on prose containing `company|title|location`.

**The seven duplicates are done**, not listed: `CLAUDE_KINDS`, `CLAUDE_OAUTH_BETA`,
`TOKEN_PURPOSES`, `WRITEABLE`, `HU_SOURCES` now have one home each and are imported.
`_UA` and the workplace regexes turned out **not** to be duplicates — the user-agent strings differ
per adapter deliberately, and `workfilter`'s regexes match weak title signals where `features`
matches description-strength phrases. Both are recorded as intentional collisions with the reason.

**`libs/scoring/cveval.py` deleted** (543 lines), with `deploy/scripts/ab_prompts.py` and
`calibrate_judge.py`, on the owner's instruction. Its only consumer was the A/B script; the judge
half was never wired.

**And `install-units.sh` only ever added.** The retired timers kept firing after a `sudo` run
because the removal was written as a comment rather than as code. It now prunes a `RETIRED` list
before installing — an installer that cannot remove is how a box drifts from the tree.

### 6aq — every column has a producer, and four of them did not (added 2026-08-05)

**A crude test, and it found four real things on its first run.** A nullable column nothing writes
reads as NULL forever; NULL is legal, so nothing raises and the feature that depends on it is simply
absent. `tests/test_columns_have_producers.py` greps for an assignment per declared column.

| column | state | what it costs |
|---|---|---|
| `users.profile_context` | **no reader and no writer** | dead in both directions since 2026-07-29 |
| `users.quota_overrides` | read, never written | per-user quota overrides are implemented and impossible to set |
| `users.linkedin_interval_min` | read by nothing live | second source of truth: column defaults to 240, the `libs.limits` entry of the same name to 15 |
| `proxy_credentials.daily_cap_mb` | deliberate fallback | documented at the reader; on the list so it cannot quietly become a second answer |

**Recommendations**: drop `profile_context` (nothing reads it); either write `quota_overrides` from
the admin panel or delete the merge in `quotas_for` that reads it; drop `linkedin_interval_min` from
`users` now that `libs.limits` owns it. All three are the owner's call, which is why they are listed
rather than done.

### 6ap — thirteen clocks, one of them longer than its own tick ✅ **done 2026-08-05**

**The owner's question — why does this keep breaking — answered by counting.** Sixteen defects in a
week, and only two were wrong code. The rest were relationships:

| cause | count |
|---|---|
| one value defined in two places | 5 |
| a row or column with no producer or consumer | 4 |
| a step with no bound against somebody else's clock | 4 |
| deploy or environment drift | 2 |

The third row is a single structural cause: **thirteen independent time bounds** across five systemd
timers, seven queue lanes and Python constants, with nothing relating them. And the worst of them
was `linkedin.service` at `TimeoutStartSec=30min` against `OnUnitActiveSec=15min` — `Type=oneshot`
means systemd will not start a run while one is active, so a timeout longer than the interval does
not delay the next tick, **it cancels it**. That is how LinkedIn ingest stopped for five hours.

Fixed:

- `libs.settings.PLATFORM_TICK_MIN` is the one schedule number; `LINKEDIN_TICK_MINUTES` — which I
  had hand-copied from the timer file two commits earlier — is gone and the describe budget derives
  from the tick.
- `linkedin.service` now times out at 13min, inside its own 15min tick.
- `tests/test_schedules.py` parses `deploy/*.timer` and `deploy/*.service` as data and asserts the
  invariants: every one-shot finishes inside its own tick, every timer has a service and vice versa,
  the Python tick matches the unit files, and the notify refresh plus send fit inside the notify
  claim. Verified against the real defect — restoring `30min` fails it.

**The lesson, now CLAUDE.md §6.** The suite could not catch any of these because every component was
individually correct and the fault was *between* components. The tests that have paid for themselves
here assert relationships — `test_schedules.py`, `test_limits_are_wired.py`,
`test_columns_have_producers.py` — not that a function returns what it returns.

**Still open: one dispatcher.** Five timers could be one process that decides what is due, which
would remove four more schedules and their four timeouts. Larger than this entry and worth doing
next; recorded so it is not lost.

### 6ao — an account whose LinkedIn tier had never run once ✅ **done 2026-08-05**

**Chasing "Andras stopped receiving jobs" to the bottom, and it was not the delivery path at all.**

`user_secrets` for that account holds `claude_oauth` and `telegram_bot`. **No `proxy`.** LinkedIn is
the only proxied source and 43% of the corpus, so every LinkedIn pass since the account was created
did this and returned:

```python
with store.use(user.id, "proxy") as secret:
    if secret is None:
        report.skipped_no_lease += 1
        return False
```

Silently. Four different skip reasons — no credential, daily cap reached, quarantined lease, no
lease — all incremented one counter named `skipped_no_lease`, and the cycle summary printed the
number with no user and no reason. Three of those four clear on their own; **this one is permanent
until somebody saves a credential**, and it costs the user every LinkedIn job there is.

**And the panel said the credential was healthy.** `_ensure_proxy_credential` writes a
`proxy_credentials` row the first time a user saves anything at all, with a default status of
`healthy`. The row existed, the secret behind it never did, and nothing compared the two —
`proxy_credentials.status` is a fact about a row, not about a credential. Live state: `status
healthy, mb_used_today 0.000, last_used_at NULL`. Three columns each telling the truth and together
describing an account that was working.

Fixed on both sides:

- `user_health` reads whether the secret **exists** — one indexed count, never a decryption — and
  reports `no_secret` where the row would have claimed its own status. A missing row still reports
  `None`, because an account with no LinkedIn tier is a configuration and not a fault.
- A `proxy_missing` warning naming the account, saying what it costs and what to do.
- The harvester logs each skip reason separately, at WARNING, with the user id. A cap that resets
  tonight and a credential that will never arrive are not the same event and should not have been
  the same counter.

**The general lesson is the one this project keeps relearning**: a row created as a placeholder is a
promise, and nothing was checking that anything fulfilled it. Same shape as
`telegram_webhook_secret` in 6af — a column with no producer — and found the same way, by following
a user-visible symptom rather than by reading code.

### 6ap — the second account, and why a new user gets almost nothing (added 2026-08-09)

**The platform has two accounts. One works and one barely does, and the difference is not talent —
it is that every gap in the new-user path is invisible.** The working account was migrated from the
single-user reference instance with its files already written; the second went through onboarding
as designed. So the second account *is* the new-user experience, and everything below is what a
new user currently gets.

| | new account | migrated account |
|---|---|---|
| labels | 243 | 2,647 |
| feedback labels | 2 | 100 |
| model version | 1 | 4 |
| feature spec: core terms | **0** | 55 |
| feature spec: off-stack terms | **0** | 24 |
| score p50 / p90 / p99 | 11 / **18** / 33 | 5 / **65** / 97 |
| above own cutoff | **1.5%** | 17.4% |
| `tailor_cover.md` | byte-identical to the shipped scaffold | written for them |

The score distribution is the symptom worth staring at. The migrated account's model is bimodal —
it *decides*. The new account's is a lump between 11 and 33: it cannot separate a good job from a
bad one, so almost nothing clears even its lower cutoff.

**Five faults, and each one alone would have been survivable.**

1. **`users.profile` is NULL, so two of nine model features are hard-zero.** `spec_for` falls back
   to an empty profile, and `core_stack_count` / `offstack_count` carry no signal at training time
   *or* serving time. The schema is only ever written by the document-capture flow, which a user
   who completed setup by conversation never runs.
2. **~~Cold-start labelling stopped at 243.~~ Not a fault — corrected by the owner 2026-08-09.**
   243 was every job in the corpus worth labelling for that account at the time: the corpus held
   almost nothing in their field, so the pool was bounded by supply rather than by a bug. Training
   on 243 was a deliberate choice over having no model at all. It is still *a reason the model is
   flat*, but the fix is fault 5 — more of the right jobs — not the labelling pipeline. Recording
   it as a defect would have sent somebody hunting for one that does not exist.
3. **`tailor_cover.md` was never personalised.** `setup-prompts` is a real command with real
   instructions that was absent from `STARTABLE` and owned no files, so nothing ran it. Wired on
   2026-08-09.
4. **Nothing could see any of it.** `filled` is True for a writing prompt from the moment it is
   seeded, because it ships usable. `missing_setup` was clean. The status page was green.
5. **The shared sources are tech boards.** With LinkedIn correctly excluded for an account with no
   proxy, what remains — himalayas, nofluffjobs, jooble, hiringcafe, and the Greenhouse/Lever/
   Ashby/Workday tier — is overwhelmingly software. A mechanical engineer is searching a corpus
   assembled for developers, and no model fixes that.

**The rule for this work: fix the mechanism, never the account.** Hand-writing a profile row would
make the symptom disappear and leave the next user in exactly the same place. Every step below is
verified by an account going through the real path, not by a repaired row.

#### The order, and why it is this order

Ordered so each step changes as little as possible for the ones after it. The corpus is the
denominator for every scoring measurement, so anything that changes *what* is harvested comes last.

**Step 0 — measure, change nothing.** Retrain the new account with a populated feature spec derived
from its own `label.md`, and compare score distributions against its current model on the same
labels. This is the number that decides whether the schema is worth replacing or deleting, and it
is worthless once the corpus or the label count moves. Also: find why labelling stopped at 243 —
read-only, no fix yet.

**Step 1 — the setup gate.** `personalised` (built 2026-08-09) makes "carrying the shipped
scaffold" visible; the director needs a writing-prompts step with that as its success criterion.
Touches only the onboarding path, so it cannot disturb Step 0's measurement. Verified by the new
account's `tailor_cover.md` ceasing to be byte-identical to the default.

**Step 2 — one deterministic source for the five identity values.** Name and links are already
columns; work eligibility, home location and languages are not. Fills the `<<NAME>>` family at
build time from data that always exists. Deletes `users.profile`'s docgen role. Does not touch
scoring, so Step 0's measurement stands.

**Step 3 — the feature spec's source**, decided by Step 0's number. Either derive the term lists
from `label.md` (what the reference instance does by hand) or delete both features. This is the
step that changes scores, so it comes after everything that could confound reading them, and needs
a before/after on the same corpus.

**Step 4 — the label pipeline**, once Step 0 has said why it stalled. Changes the training set, so
it must not run while Step 3 is being measured.

**Step 5 — sources.** The only fix for a mechanical engineer searching software boards, and the
one that changes the corpus for every account at once. Last, deliberately: it moves the denominator
under every measurement above.

#### What "done" looks like

A new account, created through the normal path, that: finishes setup with every file written for
them; trains a model whose scores separate; and receives jobs from its own industry. Verified on
the account that currently fails all three, without that account being touched by hand.

### 6ao — a support ticket the user can actually send (added 2026-08-08)

**Not started. Owner's request, 2026-08-08.** There is no way for a user to tell us anything. When
something breaks they have the Telegram bot, which answers with job cards, and a status page that
reports symptoms rather than collecting reports. The account that could not build a CV for three
days had no route to say so — the owner found it by looking.

**Shape**: a Support entry in Settings opens a modal; submitting emails FlowSolutions. Adapted from
`d:/Projects/filip_project/flowsolutions-ai/web/react/src/pages/app/support/ContactModal.tsx`,
whose form is the right one: name, email, category, priority, subject, a description whose
placeholder *tells the user what to include* (what they tried, what happened instead, exact error
text, when, whether it affects one thing or many), optional attachments, and a response preference.

**What changes for this project** is the context block. Theirs collects workflow ID and browser.
Ours should collect what our failures actually need, and should prefill rather than ask:

- The account email, from the session. Never typed.
- Category, from what this platform can break: jobs not arriving, wrong jobs arriving, CV or cover
  letter, Telegram, setup chat, billing, account.
- The job URL, when the ticket is about one posting. It is the primary key of most complaints.
- Which document, when the ticket is about a build: CV or cover letter.
- **A diagnostic block attached automatically**, because a user cannot know what we would ask for
  and will not paste it accurately: `profile` present, profile files complete, `model_version`,
  telegram status and whether a chat and a channel are attached, proxy present, last docgen
  outcome, and the last few queue rows for that account. Every one of those was something the
  owner had to query by hand while debugging the account that could not build.

**Why it is worth doing properly rather than a `mailto:`**: a support address with no context
produces a second round trip for facts the platform already knows. The whole value is that the
ticket arrives already answering "which account, in what state, doing what".

**Open questions**: where the mail goes (`libs/mail` already sends, so this is a template and a
route, not new infrastructure); whether tickets are stored or only emailed — storing them means a
table, an admin view and a retention decision, and emailing only means the record lives in a
mailbox; and whether an unauthenticated route is needed for people who cannot sign in, which is a
different and more abusable surface.

### 6an — the pre-score filter, measured before it was written (added 2026-08-05)

**The centroid chosen in 6z.1, built and measured against the live corpus.** The library is in
`libs/scoring/centroid.py`; wiring it into the trainer and the score lane is the next step.

**What it does.** A user's accepted jobs have a direction in the embedding space. The centroid of
those vectors is that direction, and the threshold is the similarity of the *least* similar job they
have already said yes to, less a margin. Anything below it is not worth running the model on.

**The threshold cannot be a platform constant, and measuring is what showed it.** At 0.66 the same
number cut 51% of one live account's pool and 20% of the other's — a user with broad interests has a
broader spread, so the number has to come from their own labels.

Measured with the shipped library over 23,621 scored rows per account:

| account | positives | threshold | pool cut | matches lost |
|---|---|---|---|---|
| second account | 67 | 0.689 | **72%** (16,950 rows) | **0 of 280** |
| owner | 878 | 0.586 | 4% (890 rows) | **0 of 3,574** |

The asymmetry is the design working. An account whose accepted jobs span a wide space legitimately
cannot be filtered much, and it is not filtered much — the filter never buys its saving with a job
somebody wanted.

**The margin is measured, not chosen.** At the floor exactly, the narrow account lost 16 of 280
matches: the floor is the minimum of a sample, so it sits on the edge of the distribution and any
new job slightly beyond it is cut. Stepping back 0.05 took that to zero while still cutting 72%.

**Two fail-open rules, both of which would empty a feed if inverted.** Under 25 positive labels there
is no centroid and nothing is filtered — a centroid of a handful of vectors points at wherever those
few happened to be. And a caller holding no centroid scores everything rather than nothing.

**Throughput: 4 microseconds a row**, measured over 20,000. The first version was 235 — a
plain-Python dot product over 768 floats, 5.5 seconds for one account's corpus and this runs per
user. Passing lists to numpy was still 25, because building the array dominates. Reading the packed
bytes straight into one array with `frombuffer` is 4, and `corpus.embedding` is already those bytes,
so nothing is unpacked in order to be re-packed. A test fails if it returns to per-row arithmetic.

**Still to do**: the trainer computes and stores the centroid beside the model it fitted, and
`score_lane` reads it. Both are behaviour changes to what reaches a user's model, so they ship with
the before/after count of matches lost — which the table above is the prediction of.

### 6am — LinkedIn stops for hours at a time, and why ✅ **done 2026-08-05**

**The owner's report: LinkedIn jobs stop arriving, repeatedly, and previous fixes did not hold.**
Measured rather than guessed this time. At 13:23 every other source had rows from 13:13; LinkedIn's
newest was **08:18, five hours earlier**. `systemctl` explained it:

```
linkedin.timer   next: -    last: 20min ago
linkedin.service Active: activating (start) since ... ; 20min ago
```

`Type=oneshot` on a fifteen-minute timer: **while a pass is still running, the next one cannot
start.** So one slow pass does not delay LinkedIn, it stops it until that pass ends. Two causes,
both in the same log:

**1. A 200 was being retried six times.** `_fetch_linkedin` returned only when the guest fragment
carried ≥100 characters of description; anything shorter counted as `li_empty` and went round again,
on the reasoning that LinkedIn answers a throttled fetch with 200 and an empty body. The log
disproves it — the same posting returned 200 with the same short body **six consecutive times**,
each on a different residential IP. It is a fragment served without
`show-more-less-html__markup`, and the retry bought a byte-identical page six times on the user's
own paid bandwidth. Everything else on it — applicants, workplace, posted time — was already parsed
and kept from the first response.

**2. A 404 was being retried six times.** A deleted posting does not come back on a fresh IP.

At ~2.4 seconds a request, sixty describes at six requests each is fourteen minutes of pure waste,
which is how a fifteen-minute tick was missed. Now: 400/404/410 stop immediately, a 200 that
answered stops immediately, and 429 and 5xx keep every attempt — those are exactly what the IP
rotation exists for.

**3. And the pass now bounds itself.** Removing the waste makes the overrun unlikely; a budget makes
it impossible. `DESCRIBE_BUDGET_SECONDS` is two thirds of the tick, derived from it rather than
chosen, so the run always ends before the timer wants to start another. Whatever is not described
stays thin and is first in line next pass — the same fail-forward as the notify send budget, and
the third place this pattern has now been needed.

### 6al — every CI run failed for four days, and the local gate said green ✅ **done 2026-08-05**

**Two failures, and the second is mine.**

`requirements-dev.txt` pinned `alembic>=1.13`. CI resolved **1.19.0**; the development machine held
**1.18.5**. Alembic 1.19 double-applies the `ck_%(table_name)s_` naming convention when comparing
check constraints, and its autogenerate output is self-contradictory — it drops
`ck_corpus_ck_corpus_workplace_valid` to create `ck_corpus_corpus_workplace_valid`, then drops that
to recreate the first. Twenty such operations. The drift gate read them as real drift and failed.

Reproduced deliberately before fixing: 20 `op.` lines on 1.19.0, **zero** on 1.18.5, same database
image, same models. Capped at `<1.19`.

**The second failure is that nobody looked.** Twelve consecutive red runs, and each push was
reported as "gates green" on the strength of the local run. A local gate is a *prediction* of CI,
and a prediction is worth checking against the outcome — `gh run list` takes a second. Written into
CLAUDE.md §6 along with the pinning rule.

**And the bill.** 90% of the month's Actions allowance was gone by the 5th, because every commit —
including documentation-only ones, which are a large share here — started eleven jobs including a
Postgres service container and a nine-way matrix. Three changes:

- `paths-ignore` for `**/*.md` and `docs/**`, so a roadmap entry costs nothing;
- a `concurrency` group with `cancel-in-progress`, so a superseded run stops instead of finishing;
- the nine-way `service-deps` matrix consolidated into one job with a fresh virtualenv per service.
  The isolation is the entire point of that check and is preserved — each service still installs
  only its own requirements into an empty environment — but nine runners cost nine billed minutes
  before a package is downloaded, and GitHub rounds every job up to the minute.

### 6z.1 — the plan reviewed against live numbers, before writing any of it (added 2026-08-05)

**The owner asked for faults to be found first. Five, and the first one is fatal to the design as
written.**

**Fault 1 — dedup eats the evidence, so the co-occurrence matrix would be empty by construction.**
The whole design rests on one posting being found by two keywords. Measured from three consecutive
harvests:

```
harvest: 84 queries, 1253 links, 1235 duplicates, 18 new
harvest: 84 queries, 1282 links, 1261 duplicates, 21 new
harvest: 84 queries, 1059 links, 1038 duplicates, 21 new
```

**98.5% of every harvest is a row we already hold**, and the upsert loop's duplicate branch does
`touch_last_seen` and `continue` — the keyword that found it a second time is discarded. Step 1 says
"one join table written at ingest". Written at *insert*, it would capture 18 observations of 1,253:
every row would carry exactly one keyword, no two keywords would ever co-occur, and the clustering
would produce nothing. **It would not raise.** It would produce empty groups and a filter that
labels nothing, which is this project's signature failure.

The fix is one line of placement, and it has to be stated now or it will be got wrong: **the keyword
is recorded on the duplicate path too.** That is where 98.5% of the evidence is.

**Fault 2 — 39% of rows can never carry a keyword.** Of 18,160 rows in the last seven days, **7,136
came from sources that take no query at all** (ATS boards, arbeitnow, feed-shaped aggregators). Step
4 lists this as open; it is not a tail, it is two fifths of the corpus and the single largest block.

**Fault 3 — degenerate at current scale.** The label space is the platform's 28 distinct keywords
across two accounts. Clustering 28 terms yields perhaps three groups, and step 3 — "match a user to
their nearest cluster" — is vacuous when every user is already in every cluster. The design needs
tens of accounts before it describes anything.

**Fault 4 — circular, and it fails hardest exactly where it is needed.** `job_field` derived from
user keywords can only name fields users already search. A posting in an unsearched field gets no
cluster, stays unlabelled and — correctly, by the rule in 6w — passes unfiltered. So the jobs the
filter cannot label are precisely the jobs it was meant to stop scoring, and the CPU saving is not
realised for them. Combined with fault 2, the filter might cover well under half the corpus.

**Fault 5 — cluster identity drifts.** "Each group gets a stable label", but groups recomputed as
new keywords arrive will move. A posting labelled `backend` today can be `data` next week, and a
user's filter set against a cluster id silently changes what they receive.

#### The alternative this comparison suggests

**Every row already has a vector — 100% of 22,992 — and every user already has a trained model
fitted on their own labels.** A pre-score filter can be a cosine distance from the posting's
embedding to the centroid of that user's positive labels, thresholded. One dot product per row.

Against the five faults: it needs no keyword, so faults 1 and 2 do not arise; it needs no taxonomy,
so 3 and 5 do not arise; and it is not circular, because the centroid moves with what the user
actually labelled rather than with what they typed. It works on ATS rows on day one.

It is also strictly simpler — no join table, no clustering job, no cluster registry, no cold-start
seeding — which is rule 1. The cost is that it is per user rather than shared: a centroid per
account, and a dot product per candidate row rather than an indexed equality. At 768 dimensions
that is microseconds, against the model call it replaces.

**What `job_field` still buys that the centroid does not**: a label a human can read, put in the
admin panel, and reason about — "this account is being shown 400 data-engineering jobs a day".
That is a real product benefit and it is not nothing. But it is a *reporting* benefit, and the
filter can be the centroid while the label, if wanted later, is computed separately and owes nothing
to it.

**Recommendation: build the centroid filter, and defer the taxonomy.** Not because 6z is wrong in
principle — the co-occurrence idea is sound and the observation behind it is correct — but because
it needs a scale the platform does not have yet, and the thing it is needed for can be had now with
less machinery. **The owner decides; this entry exists so the decision is available rather than
discovered after the join table is built.**

#### ✅ Decided 2026-08-05: the centroid now, 6z later

**The owner's call, and the reasoning is the platform's size.** Two accounts and 28 keywords cannot
produce a taxonomy; a per-user centroid needs neither. So the pre-score filter is the centroid, and
**6z stays on the roadmap with its five faults recorded above as the work required to revive it**.

The trigger for revisiting is scale, and it is worth naming so it is not missed: **the centroid is
per user, so its cost is O(users × candidate rows)** — one dot product each, trivial at two accounts
and a real number at five hundred. `job_field` is computed once and shared, which is exactly the
property that makes it worth the machinery at that point. When the centroid pass starts showing up
in the latency drill-down, that is the signal.

The five faults are the price of admission when that day comes, and fault 1 is the one that must be
fixed first: **the keyword is recorded on the duplicate path, not at insert**, or the co-occurrence
matrix is empty and nothing says so.

#### The two measurements that will say when that day has arrived

**Both exist now, so the trigger is a number somebody reads rather than a feeling somebody has.**
They are recorded here rather than beside the code because they are about *when to change the
software*, which is a roadmap question.

- **The filter row** (`filter_effect`, Admin → Latency) reports what the pre-score filter removed per
  account. Two things move it as the platform grows. It is currently `O(users × candidate rows)`, so
  the *cost* rises linearly with accounts while the *benefit* is per user — and when the removal rate
  across accounts converges on a similar number, that is the signal the accounts are asking similar
  questions and a computed-once `job_field` (6z) starts paying for the machinery it needs. Measured
  2026-08-06 at 4.7% and 50.8% for the two live accounts: nowhere near convergence, and nowhere near
  a cost worth optimising.
- **The delivery row** (Admin → Pipeline) reports postings matched and expired unsent. That number
  is the one that says an account's cap is below its own match rate, and it will rise with *every*
  new account whose model is well trained. At 576 in 48 hours for one account it is already the
  platform's largest single loss of work, and it is a settings decision rather than a code change —
  until the number is common across accounts, at which point `items_per_run`'s default is wrong and
  that is a code change.

**And one row that is deliberately absent**: stage 2's "found → structured". Country extraction runs
inside the same `INSERT` that sets `first_seen_at`, so the span is zero by construction and a row for
it would be a permanent green measuring nothing. **If structuring ever moves off the insert path —
which is exactly what a heavier extractor at scale would require — it needs that row on the same
day**, because the moment it becomes a pass of its own it becomes a pass that can back up.

### 6ba — delivery had a ceiling nobody meant to keep ✅ **done 2026-08-06**

**Symptom the owner reported:** LinkedIn postings arriving three hours old, against a source window
of one hour.

**It was not the filter.** LinkedIn rows are fetched at **0.6 hours old on average**, and 25 of
5,626 in a day carry no `posted_at` at all. The postings arriving stale had spent **191–207 minutes
in the delivery queue** — fresh when we found them, stale when we sent them.

Two causes, one of which was mine from earlier the same day:

1. **A run that hit its send budget left the rest until the next cadence.** A run stops at its
   two-minute claim so a second worker cannot start the same digest — that is the fix for the
   flood-then-silence incident (6ai) and it stays. What was wrong is what happened next: a backlog
   drained at one run's worth every fifteen minutes while its tail aged past the freshness window and
   was never sent at all. **576 matched postings expired unsent in 48 hours**, against 931 delivered.
   A run now re-arms `next_run_at` and the dispatcher already inside the worker picks it straight
   back up — no second mechanism and no new clock. Measured: **~18 every fifteen minutes became ~18
   every fifty-five seconds**, about 24×.
2. **The re-arm then read the wrong number.** `sent >= limit` treats a run that fetched nineteen and
   sent seventeen — two having closed in between — as one that had emptied the queue. **What is
   capped is the fetch.** Caught by measuring an hour after deploying, not by a test: the two
   versions differ only when the pre-send refresh finds a posting closed, which needs the account's
   own proxy client, so nothing in the suite can reach it. A test was written, it passed against the
   old code, and it was deleted rather than shipped (CLAUDE.md §2).

`items_per_run` is Unlimited by default now. **It was not what capped these two accounts** — both had
it explicitly `null` already — but 10 a cycle is 960 a day, below what an account matches, and a new
signup should not inherit a ceiling that guarantees its tail expires. `UNLIMITED_ITEMS = 200` is
gone; what a run may fetch is derived from its budget divided by Telegram's send gap.

**What still paces delivery, and should:** `send_gap_seconds`, which is Telegram's rule rather than
ours, and the claim timeout. Both are real.

---

### 6bb — one filter, once, before scoring ✅ **done 2026-08-06**

**The owner's instruction — "we do the filtering and the scoring beforehand, there should literally
be nothing in the way of a job from being sent to Telegram" — and it turned out to name a defect.**

The applicant ceiling, workplace mode, language and the freshness window ran **at send time**, in
`services.notifier.eligibility`. The pre-score filter knew only about countries, freshness and
excluded words. So a posting an account could never receive was still embedded against their model,
scored, counted as *waiting* by the health page and by the radar — and then dropped in the last
second before sending, by a filter neither of those pages knew about.

One question with two answers, which is 6ah again. It produced three symptoms that looked unrelated:

| Symptom | What it actually was |
|---|---|
| `1 matching job(s) waiting and last delivery was 2h ago`, permanently | `dropped {'workplace': 1}` → `notified with 0 item(s)`, every cycle |
| A delivery queue of 395 that would not drain | mostly postings that were never going to be sent |
| Model calls on postings already ruled out | the filter ran after the model, not before it |

All four now live in `libs.tenant.filters.UserFilters.unwanted` and run in the score lane. Delivery
keeps exactly one check — `closed`, learned from the posting's own page seconds before sending, which
is the only thing no earlier filter could have known. `Eligibility`, `too_old` and the preference half
of `is_eligible` went in the same commit (§3), and the tests moved to the layer the behaviour moved
to rather than being deleted — the age window's are against a real database now, because it is a SQL
condition.

**`scripts/rejudge_scored_rows.py`** re-applies the filter to rows scored under the old arrangement:
**7,108 cleared for one account, 2,946 for the other.** Without it the score lane would never revisit
them — it skips anything already carrying the current `model_version` — so the alert would have
outlived the fix.

**Caught by the suite before it shipped:** `from_config` read `applicant_cap=None` as "not supplied"
and substituted the catalogue default, turning an operator's deliberate *Unlimited* back into 200.
`tests/test_limits_are_wired.py` exists for that exact pattern.

**Open, for the owner:** the pre-send liveness refresh costs **13–24 s of every ~80 s run**. It is
not a freshness check — it asks whether the posting is still open, the live applicant count and
whether it is a repost — but it is a quarter of the send budget, and the closed check is the only one
of its four answers that changes a decision.

---

### 6bc — GitHub Actions is unavailable (added 2026-08-06)

**Every job on every run fails at setup** with `Failed to resolve action download info: Service
Unavailable`, including jobs that do nothing but check import boundaries, and runs queue for
quarter-hours first. Not a signal about the code.

**CLAUDE.md §7 has been rewritten accordingly**: the local gates are no longer a prediction of the
check, they *are* the check, and the three that were CI's alone — the OpenAPI contract diff and the
web build — are now written out as commands to run by hand. A gate nobody runs is a gate that does
not exist, and the contract one caught a real break the day it was added.

**To revisit when Actions returns:** restore "read the CI result, do not assume it" to §7. Keep the
six local commands regardless; they were always the ones that mattered and only two were ever run
out of habit.

---

### 6z — job fields, discovered from what actually found the job (added 2026-08-04)

**The owner's design, and it is better than the classifier 6w first proposed.** Stage 2.

We already search every board with a set of keywords. A posting that turns up under *both* "python
developer" and "backend engineer" has told us those two terms describe the same kind of work — not
because a model guessed, but because a board returned the same row for both. Do that across
thousands of postings and the terms group themselves. **The clusters are discovered from evidence
rather than invented in advance**, which is the argument that killed the title-keyword filter:
observed behaviour beats a list somebody wrote down.

**1. Record which query found which row.** Nothing does today — `corpus` carries a `source` and no
query. One join table (`job_id`, `keyword`) written at ingest. **This is the enabling change, it is
small, and it is worth doing on its own**: it is also the missing input for the per-keyword yield
history in 6o.2, which cannot be built without it.

**2. Group the keywords that keep landing on the same postings.** Terms that co-occur across many
rows belong together; each group gets a stable label. A job's `job_field` is the group its keywords
fall in. A job found by one keyword still gets that keyword's group.

**3. Match a user to their nearest cluster, not to their literal terms.** The owner's point, and it
is what makes this a filter rather than a keyword match by another name: a user's field is the
cluster their keywords sit closest to, so somebody searching "backend developer" is matched to the
whole software cluster and receives the "Vehicle Dynamics Specialist"-shaped jobs their own wording
would never have found. That is the property 6o.1 demanded and a keyword prefilter could not give.

**4. The jobs no query found — open, and the real gap.** ATS boards and feed-shaped sources return
postings nobody searched for: **1,720 rows in the last seven days from the ATS family alone**, and
they arrive with no keyword attached, so steps 1–3 give them nothing. Today they are simply scored
by every user's model like everything else, which is exactly the cost this work exists to remove.
Three candidate answers, none yet chosen:

- **Nearest neighbours in the embedding.** Every row already has a vector. A posting sitting among a
  hundred rows labelled *engineering* is engineering, with a distance threshold below which it stays
  unlabelled. Cheapest, uses only what exists, and inherits whatever the labelled rows got right.
- **Label the ATS company, not the job.** An ATS token belongs to one employer, and employers are
  usually in one or two fields. Once a company's queried jobs are labelled, its unqueried ones
  inherit. Cheap and probably accurate for small companies, wrong for conglomerates.
- **Ask the model once per row.** Accurate, and the only option that costs money per posting. It is
  a one-off per job rather than per user, which is not nothing, but it reintroduces the per-row LLM
  cost this whole phase is trying to delete.

**The cold-start limit is real and worth stating.** The label space is shaped by the terms our users
actually search, so a field nobody has signed up for produces no cluster. By the rule in 6w that
means those jobs are unfiltered rather than hidden, so the failure is a cost rather than a loss.
Operator keywords (6n.2) are the lever that seeds a field ahead of the first person who needs it,
and this is a second reason they matter.

### 6y — the corpus grows forever, because the sweep that stops it is never called (added 2026-08-04)

`trim_cold` drops the description and vector from unpinned rows older than `CORPUS_HOT_DAYS` and
keeps the ~258-byte row so dedup still works. It is implemented, tested, and **called by nothing** —
a third dead sweep beside the two in 6c, and the one with a disk bill attached.

Measured on the live box: **17,089 rows, 0 ever trimmed, 136 MB.** Descriptions are essentially all
of that, at roughly 8 KB a row. `PLATFORM_ARCHITECTURE.md` §4 projects 400k rows at 0.87 GB steady
state, and that projection *assumes trimming*. Without it the same 400k rows is nearer 3 GB, and it
never stops.

`user_job_state` is the other growth term and it is per user: 34,036 rows for two accounts, one per
job each has been scored. At fifty accounts that is a row per account per corpus row. **The country
and field filters in 6u and 6w cut this directly**, because a row that is never scored is never
written — which is a second reason they are worth having beyond the CPU.

**Archived, not deleted** (owner's call, 2026-08-04). `trim_cold` as written *destroys* the
description and the vector. That is the wrong trade now: the text is the only record of what a job
actually said, and every future idea in this phase — a better field classifier, a salary parser, a
retrained embedding, an A/B against old postings — wants a corpus of historical text to work
against. Deleting it makes those experiments impossible rather than expensive.

So the sweep becomes a **move**: description and vector leave the hot table after
`CORPUS_HOT_DAYS`, the ~258-byte row stays so dedup still works, and the text goes somewhere cold
and cheap. Open, and to decide when it is built: a second Postgres table on the same box is the
simplest thing that works and does not solve the disk problem; object storage off the box does, and
adds a dependency this platform has so far avoided. The cost difference at 3 GB is small enough
that "simplest" probably wins for now and the interface should make the other swap-in-able.

Wants a caller on a schedule, like 6c. Not urgent at 136 MB; not something to discover at 30 GB.

✅ **Closed 2026-08-11 as part of 6bd — and the owner overruled the design above in one respect.**

This entry proposed keeping the ~258-byte row so dedup still works and moving only the text. The
owner's instruction was simpler: **take the row out entirely and archive it.** "Losing data once we
have it is illogical" applies to the row as much as the text, and half a row in the hot table is
still a second representation of the same posting.

So the re-ingestion this entry was protecting against is **accepted** rather than prevented: an
archived posting rediscovered later re-enters as new and is embedded again. At a 30-day window no
source's freshness setting reaches back that far, so it is unlikely rather than impossible, and the
cost when it happens is one embed.

The cold-storage question is answered the cheapest way that loses nothing: **a gzipped JSONL file per
day** on the same box, appended to, under `ARCHIVE_DIR`. No second table, no object storage, no new
dependency — and every future experiment this entry lists (a better field classifier, a salary
parser, an A/B against old postings) can read it with `gzip.open`. `libs/corpus/archive.py` exposes
`read_archive` for exactly that, and a test asserts what was written comes back.

### 6ac — LinkedIn's card signals, measured against live pages (added 2026-08-04)

**Probed eight live postings through the owner's proxy rather than reasoning about regexes.** Three
findings, and only one of them is a parser being wrong.

**1. `applicants` parses correctly and means something else.** The captions read *"Be among the
first 25 applicants"* and *"Over 200 applicants"*, and `parse_applicants` returns 25 and 200 —
exactly right. But "be among the first 25" means **fewer than 25 have applied**, and "over 200" is a
ceiling LinkedIn stops counting at. The card renders both as a bare `👥25` / `👥200`, which reads as
a count. The owner's "the numbers are wrong most of the time" is correct and the fix is not in the
parse: the **caption is the datum** and we throw it away. Store it, render `<25` and `200+`.

**2. `reposted` is not on the page we read.** The word "repost" appears **nowhere** in the guest
fragment on any of the eight samples, so `parse_reposted` returning False every time across 2,584
rows is a true answer to the wrong question. The marker lives on the full `/jobs/view` page, like
Easy Apply — which is the same 96 KB fetch, so the two should be read in one pass or not at all.

**3. `posted_at` drifts forward every time we re-read it** ✅ **fixed.** LinkedIn reports age
relatively and the describe pass reads the caption minutes or hours after ingest, so the absolute
time is anchored to *now* rather than to when the job was found. Measured: `first_seen_at -
posted_at` was negative for nearly every LinkedIn row, by up to 162 minutes. That column feeds the
freshness filter, the feed's recency ordering and the `posted → fetched` latency row — and the
latency query discards a negative span as a clock change, which is part of why that row read zero.
`posted_at` is now clamped to never exceed `first_seen_at`: a posting cannot have been published
after we already had it.

**Closed 2026-08-05, and the answer to 2 was "it cannot be done from here".**

The owner supplied the decisive evidence: the same posting, guest page against a signed-in browser.
Logged out it reads *"5 hours ago · 86 applicants"*. Logged in it reads *"**Reposted** 5 hours ago ·
**98** applicants"*, with an **Easy Apply** button and a "Promoted by hirer" line. Probed
independently against four postings, comparing the guest fragment with the full 250 KB
`/jobs/view`: **neither carries `apply-link-onsite`, "easy apply", "repost" or "promoted by"**.
Six times the bytes for the same nothing.

And JobSpy cannot supply them either — `JobPost` has no field for applicants, repost or easy-apply.

So:

- **`fetch_easy_apply` is deleted.** It streamed up to 96 KB of a user's paid residential proxy per
  posting to read a boolean that is not on the page. `parse_easy_apply` stays: pure, tested, and
  correct the day a logged-in session exists.
- **`reposted` returns `None` rather than `False`.** A caption without the word is no evidence
  either way, and returning False told 2,584 rows they were not reposts on the strength of a page
  that never mentions reposts. The card renders unknown as nothing, which is right.
- **The applicant count is a floor and is documented as one** — 86 where the truth was 98. Kept,
  because a floor is still the difference between "be among the first 25" and "over 200".

**What would actually fix this is a logged-in session**, which is a different product decision: a
credential to store, a ToS position to take, and a ban surface on somebody's own account. Not a
parser change, and not worth doing quietly.

**A better find while looking.** JobSpy already returns seven fields the platform discards, and they
are most of 6x's filter inventory, free and already fetched: `job_type` (contract type),
`job_level` (seniority), `company_industry`, `job_function`, `skills`, `compensation` (salary) and
`work_from_home_type`. Stage 2 should read them before inventing anything. **Written up as 6w.1**,
where the work belongs, on the owner's instruction.

### 6ad — the health panel's two notify alerts, and what each turned out to be ✅ **done 2026-08-05**

**Both alerts were real and neither meant what it said.** The owner's point stands and is worth
recording: having them on the admin panel at all is what made this findable in minutes rather than
by an account going quiet for a week.

**1. "2 job(s) dead-lettered in the notify lane" — a Telegram outage, permanently lost.** ✅

Both rows: `RuntimeError: Bad Gateway`, five attempts, 22:41 and 22:57 on 2026-08-04. `send` retried
only 429; every other `>= 400` raised on the first response, so the queue burned all five attempts
inside five and a half minutes and dead-lettered while Telegram was still unwell. Every component
worked as written — the retries, the attempt counter, the dead-letter — they were together sampling
an outage at a resolution far finer than the outage.

Fixed: 5xx is retried inside `send` with a backoff, before it costs the job an attempt; 4xx other
than 429 still fails immediately, because a malformed payload or a revoked bot does not improve by
asking again. **Two separate budgets, counted separately** — a burst of flood waits must not consume
the allowance an outage needs. The failure message now names which one ran out; "Telegram kept rate
limiting this bot" sent somebody looking at bot limits during an upstream failure.
`tests/test_telegram_send.py`, five tests, no database so CI actually runs them.

**2. "71 matching job(s) waiting and last delivery was 5h ago" — the notifier was right and the
alert was wrong.** ✅

Measured before changing anything. All 71 of those rows were **older than the 24 hours that account
had asked for**, so `pending_feed` excluded every one of them in SQL and correctly sent nothing. The
lane was healthy: 657 notify jobs done, the newest minutes old, the account's own log line reading
`dropped {'applicant_glut': 1, 'workplace': 1, 'too_old': 11}` over a deliverable pool of exactly 13
— which matched the database to the row.

`user_health` counted `score >= 60` and nothing else. Wrong three ways at once:

- **60 is not a cutoff anybody delivers at.** `cutoff_for` reads the operating point each user's own
  training run tuned. The two live accounts are at **29 and 42**. The constant counted a pool
  neither of them uses, and missed jobs genuinely waiting below 60.
- **A closed posting is not waiting.** There is nothing to apply for.
- **A posting past the user's freshness window is not waiting.** It can never be sent, so counting it
  restates "the corpus contains old jobs" — always true, never actionable.

Together that produced **a page that could never be cleared**: permanently red, pointing at "check
the notifier", about a notifier doing its job. `pending_matches` now draws the same pool
`pending_feed` does — per-user tuned cutoff, open, within that user's own window — and the account
reads 0. Still a deliberate upper bound: eligibility and the dating pass run over descriptions, not
in SQL. Over-counting is a false alarm somebody investigates; under-counting is silence.

**The general lesson, and it is the one worth keeping: an alert that defines its trigger differently
from the code it watches is not an alert, it is a second implementation.** Same class of defect as
the three that already cost this project real time — a value written in one place and read in
another. `libs/ops/health.py` now says so where the number is computed.

**Also fixed while here: the logs that should have shown this.** The notifier's output was roughly
one line in ten ours; the rest was `httpx` announcing every re-dating request that had *succeeded*.
Third-party loggers are raised to WARNING (`libs.obs.logs.NOISY_LIBRARIES`) and cleared again under
`LOG_LEVEL=DEBUG`. See CLAUDE.md §7, written the same day.

### 6ah — the recurring defect, named ✅ **done 2026-08-05**

**The owner asked whether this is a recurring problem. It is, it is the same one every time, and it
is worth writing down as a rule rather than as a seventh incident.**

> **Two places answer the same question, and only one of them is enforced.**

Every significant defect on this platform in the last week is an instance:

| What was asked twice | The two answers | What the user saw |
|---|---|---|
| "is the profile ready" | a column and a computed check | account looked finished, refused to work |
| "how many jobs a day" | user config 20, a mirror at 100, `libs.limits` unlimited | *"at most 20 messages a day"* on a day it sent 908 |
| "which jobs are waiting" | health counted `score >= 60`, the notifier used a tuned 29 | a page that could never be cleared |
| "how many applicants is too many" | a constant, and a config field nothing wrote | 87 of 90 fresh matches dropped, invisibly |
| "how deep does this source page" | a constant in the adapter, nothing in the panel | HiringCafe capped at 120 rows a cycle |
| **"are there enough new labels"** | **the API's count, and `should_retrain`'s delta** | **"1 job(s) dead-lettered in the train lane"** |

**This entry's instance.** `telegram_routes.TRAIN_MIN_NEW_LABELS = 5` gated on *"has this account
produced five feedback labels at the current profile generation"* — an absolute count. The trainer's
`should_retrain` asks *"are there five more labels than the active model was fitted on"* — a delta.
Same name, same number, different question. So once an account passed five feedback labels the gate
was **permanently true**: every later tap enqueued a retrain, the trainer correctly declined each
one, and each decline dead-lettered onto the health page.

Two fixes, and both matter:

1. **Declining to retrain is not a failure.** `handle` raised `Terminal`, which dead-letters. A dead
   letter should mean work was lost; this was the trainer working correctly. It now logs at INFO and
   returns — the job asked a question, got "no", and is complete.
2. **One authority.** The API-side gate is deleted, along with `FeedbackResult.labels_since_train`,
   which had no other consumer. A tap *asks* for a retrain; `should_retrain` decides. Nothing is
   lost — the ten-minute debounce and the `retrain` dedup key already collapse a burst into one job,
   which is all the gate contributed when it happened to be right.

**Why this keeps happening, and the only defence that has worked.** `services` may not import
`services`, so a value both an API route and a worker need cannot simply be shared — and the
tempting fix is a constant on each side plus a test asserting they are equal. That test passes while
both are wrong, because equality is not agreement: the two `= 5`s in this entry were identical and
still asked different questions.

The defence that works is `libs`: one definition, imported by both, with no copy to drift.
`libs.limits`, `libs.settings` and `libs.scoring.thresholds` exist for exactly this, and every fix
above ended by moving the answer into one of them. **When a value is needed on both sides of a
service boundary, it goes in `libs` — never two constants and a test.**

### 6af — the button that did nothing, and three more numbers nobody enforced ✅ **done 2026-08-05**

Started from the owner's report that the CV and cover-letter buttons in Telegram do nothing on the
second account, with the instruction that mattered: **investigate the general user setup, because a
fix that only repairs one account is not a fix.** That was the right instinct — it was general.

**1. `telegram_webhook_secret` was a column with no producer.** ✅

Declared on the model, created by a migration on 2026-07-28, read by `_authenticate` — and written
by **nothing anywhere in the tree**. The one account whose buttons worked had its row filled in by
hand. Measured live: both bots had a webhook registered with Telegram, and only one had the matching
secret on its user row. So every tap on the other account arrived, matched no user, and 404'd.

Both halves are now written where a bot is connected: the secret on the row, and `setWebhook` on
that user's own bot pointing at `PUBLIC_URL/telegram/webhook/<secret>` with the same value as
Telegram's `secret_token` header. Idempotent, so pressing Connect again repairs any account created
before this existed — which is every account. Best-effort by design: a Telegram outage must not
strand somebody mid-onboarding, and the secret is stored either way.

**And the 404 was silent**, which is why a dead feature stayed dead for weeks. A tap matching no
account now logs at WARNING naming the webhook prefix, because that log line is the only symptom
the platform ever gets.

**2. Four definitions of "jobs per day", and the home page showed the wrong one.** ✅

| Where | Value | Enforced? |
|---|---|---|
| `libs/contracts/config.py` → `max_notifications_per_day` | 20 | no |
| `services/api/status_routes.py` → `DEFAULT_NOTIFICATIONS_PER_DAY` | 100 | no |
| `services/notifier/deliver.py` → `MAX_NOTIFICATIONS_PER_DAY` | 100 | **no — a parameter nothing read** |
| `libs/tenant/quotas.py` → `FREE_LIMITS` | 100 | not for this |
| `libs/limits` → `notifications_per_day` | `None` (unlimited) | **yes** |

The dashboard read the first and said *"At most 20 messages a day"* on a day the account received
**908**. The status page read the second and stood ready to announce that the allowance was spent at
100. The notifier read the fifth. Three of the five were being kept honest by a test that asserted
two fictions were equal to each other.

One reader now: `daily_cap()` returns `limits.resolve(user, "notifications_per_day")`, `None` and
all — and `None` travels out as `None` rather than becoming a number that understates the platform.
The dashboard renders "No daily limit on messages"; the status page only claims a spent allowance
when a cap exists. `MAX_NOTIFICATIONS_PER_DAY`, its unused `daily_cap` parameter and
`DEFAULT_NOTIFICATIONS_PER_DAY` are deleted.

**3. A dead letter could be read but never retired.** ✅

`DELETE /admin/queue/dead?lane=<lane>` and an `×` on the dead-letter banner. **The alert goes because
its cause is gone, not because a banner was hidden** — deliberately not a general dismiss, which
would let a real outage be silenced in one click and stay silenced. Each discarded row is logged at
WARNING with its lane, owner and final error *before* deletion: the row goes, the evidence does not.
It does not retry — a dead letter has had its attempts, and re-running one is a decision belonging to
whoever fixed the cause.

**4. The per-source table's columns did not line up.** ✅

Each row was its own CSS grid with `auto` columns, so every row sized its columns from its own
contents — `168h` set a wider column than `2h`, and nothing aligned down the list. `auto` cannot
align across siblings. One shared grid with fixed control columns, rows as `display: contents`.

**5. The usage meter the owner remembered is `GAPS_REVIEW.md` G9, and it was never built.** Still
open there: *"Nothing meters spend. `libs/llm` does not read `usage` from a response, and no ledger
exists."* The `Quotas` mechanism (`libs/tenant/quotas.py`) enforces `cv_builds_per_day` at the
Telegram admission point and nothing reads the other seven for display. There is no `/usage`
endpoint and no panel. Not built here — it is a Phase 3 item with its own gap entry — but recorded
so the answer is not "we are not sure".

### 6ae — the latency panel's two red rows (added 2026-08-05)

Checked on the owner's hunch that these might share a cause with the notify alerts. **They do not,
and one of them is not a defect at all.**

**1. `Posted → fetched` p99 27h, worst 54h43m — it is entirely HiringCafe.** Measured per source
over 24 hours:

| source | rows | p90 | max |
|---|---|---|---|
| linkedin | 2,333 | 1.0h | 2.9h |
| **hiringcafe** | **105** | **30.5h** | **54.7h** |
| workday | 7 | 21.1h | 22.4h |
| everything else | ~290 | < 1h | < 36h |

The wiring is correct — `build_source_configs` converts the operator's window to
`posted_within_days = ceil(hours / 24)` and HiringCafe is being asked for **1 day**. It returns rows
up to 54 hours old anyway. **Its filter granularity is days and its day boundary is loose**, so a
one-day request is in practice "today and yesterday, generously". Nothing here can be tightened from
our side; this is why the row is `reported, not judged`.

Consequence, and it belongs to Stage 2: this is **wasted intake**, not wrong delivery. The
corpus-side freshness filter catches every one of these rows at delivery (`too_old`), having already
paid to fetch, describe and embed them. A pre-score filter (6u/6x) is where it stops costing.

**2. `Described → embedded` p90 2h18m — already over.** The backlog is **zero rows** and the current
p90 is **0.8 minutes**; hourly, it was 8–10 min through the evening, spiked to 21–28 min around
00:00–01:00 and has been under a minute since 02:00. The 24-hour window is showing a catch-up burst
that has since drained.

**No code change. The finding is about the panel**: a 24-hour p90 stays red long after recovery,
which is what the 6-hour window selector is for — and the row does not say that. Worth one line in
the drill-down explaining that a red verdict over a long window may be a resolved incident, and that
the shorter windows are how you tell. Small, deferred with the rest of the panel work.

### 6ab — split "posted → found" into their lag and ours ✅ **done 2026-08-04**

**The owner's observation, and it is correct: that row measures two different things and neither is
readable.** `posted_at → first_seen_at` currently contains, added together:

1. **Their lag** — how long a board took to publish, and how coarsely it reports when. LinkedIn says
   "2 days ago". Nothing we do changes it, and it is why the row carries no verdict.
2. **The harvest tick** — up to fifteen minutes waiting for the next cycle, which is a schedule
   rather than a delay.
3. **Our fetch** — how long the cycle took once it started asking. **This is the only actionable
   part, and it is currently invisible**, buried under a p90 of thirteen hours that belongs to (1).

Two rows instead of one:

| Row | From → to | Judged? |
|---|---|---|
| **Posted → available** | the board published it → it was there to be found | No. Their clock, their rounding — unchanged from today's reasoning |
| **Fetch → stored** | the cycle issued the query → the row was in the corpus | **Yes**, and tightly. This is our code and nothing else's |

**What has to exist first: `corpus.fetched_at`, or something equivalent.** Today a row records
`first_seen_at` and nothing about *when the request that found it went out*, so the second row
cannot be computed from what is stored — the same gap `embedded_at` had, and the reason
`described → embedded` was unmeasurable until 6p added a column. The cycle already knows: it is the
timestamp at the top of the gather stage, and every link a cycle produces shares it.

**A threshold worth having.** Gather takes ~22 s against a 15-minute cycle, so `fetch → stored`
should be seconds. Anything in minutes means a source is hanging or the ingest is contended, and
either is something a person can act on this afternoon — which is the whole test of whether a
latency row is worth its space.

Do this **after** 6aa, since that investigation may show the same thing: a row measuring the cycle's
shape rather than a stage's speed. If both turn out that way, the fix is one idea applied twice
rather than two separate changes.

### 6aa — why does embedding take nine to thirteen minutes? ✅ **answered 2026-08-04**

**A latency investigation, not a fix, because nobody knows the answer yet.**

`Described → embedded` reads **median 9m, p90 13m** over 24 hours, against a threshold of 15/45.
Green, and it should not be: the embedder answers in milliseconds and the drill-down's own threshold
note says so — "there is no cadence to wait for here, so minutes mean a queue". Nine minutes is a
queue nobody has looked at.

Three candidates, in order of how cheap they are to rule out:

1. **It is the cycle, not the embedder.** Embedding runs as a stage inside the 15-minute harvest, so
   a row described early in a cycle waits for that cycle's embed step. If so the median is *the
   cycle's own shape* and the honest fix is to say so in the row rather than to speed anything up.
2. **Batching.** `EMBED_BATCH_SIZE = 200` with a single-threaded encoder: 200 texts is a real wait,
   and a row at the back of a batch inherits all of it.
3. **Contention.** The gateway is single-threaded and the re-embed path shares it. `stage.timed`
   already logs the embed stage per cycle, so this is readable from the logs before anything is
   changed.

**It was none of the three.** The measurement — the gap broken down by hour — came back **negative**
for most rows: −0.7 to −1.3 minutes, an embed finishing before the description it was computed from
arrived.

Two clock defects, stacked:

1. **`embedded_at` was `now()`**, which in Postgres is the *transaction* start. Every row a cycle
   embedded carried a timestamp taken before that cycle had done any work — including before the
   describe pass inside the same transaction. The queue had this exact defect in `finished_at`.
2. **`description_fetched_at` read Python's clock** while its neighbour read Postgres'. One row
   carried two machines' idea of the time, and the span between them measured their disagreement as
   much as the pipeline.

The latency query discards a negative span as a clock change, so those rows were silently dropped —
and the nine minutes came from the few that straddled two transactions, which is a cycle gap rather
than the embedder. **The number was never measuring what its label claimed.**

Every corpus timestamp is `clock_timestamp()` now, `first_seen_at` and `last_seen_at` included, and
a test asserts a single row's stamps are readable in order. Whether embedding is *actually* slow is
now a question that can be asked for the first time.

### 6v — every limit an operator can see and change ✅ **done 2026-08-04**

**The rule: a number that governs how hard we hit a source belongs beside the other one that does.**
The per-source freshness window is already an operator setting with a control in the admin panel;
these are the same kind of number and are currently constants, so tuning one means a deploy.
Documentation and rate limits change over time, and the person who notices is the operator.

Moving into platform settings, per source, rendered next to the freshness column:

1. ✅ **Queries per cycle, per source** — replaced `HARVEST_MAX_QUERIES_PER_CYCLE = 60`. That number
   was sized for the JobSpy tier's ban risk and now governs unproxied REST boards, where it means
   nothing (6r). Per source, it means what it says: this is how many times a cycle we are willing
   to ask this board. JobSpy/LinkedIn keeps a tight one for the reason the global number existed.
2. ✅ **Results per query, per source** — was a scatter of adapter constants: `limit: 100` for
   Remotive and Himalayas, `pageSize: 100` for NoFluffJobs, three pages of 40 for HiringCafe,
   `count: 50` for Jobicy. Each is a real ceiling on how deep one query reaches, and each was
   invisible. `RESULT_KEYS` maps a source to the key its adapter reads, the way `QUERY_SHAPES` does
   for queries — every adapter spells "how many" differently and a value under the wrong key is
   silent. Sources with no such key (Working Nomads returns its whole list, TheMuse counts pages)
   show no control rather than a lever attached to nothing.
3. ✅ **ATS companies per cycle**, with **the total we hold shown beside it.** `max_companies: 400` is
   a constant, and the token list grows on its own from harvested apply-URLs — so an operator
   choosing that number needs to know whether it is 400 out of 500 or 400 out of 12,000. The count is now
   reported beside the control, and it was a query nobody ran.

**Deleted rather than moved: `request_delay_s`.** It exists on two adapters, was applied by one, and
the owner's call is that pacing is not something we should be doing by hand. If a board refuses a
burst, that is a per-source query ceiling to lower, which is item 1, and it is visible where the
delay never was.

Keywords per user and locations per user stay where they are — they bound what one person can ask
for rather than what we do to a source, and the config form already shows both.

**Four more on the LinkedIn tier, found while raising its ceiling on 2026-08-04.** Each is a real
limit, none is visible, and the first two are the ones that decide whether this tier scales:

1. **`LINKEDIN_MIN_INTERVAL_MIN = 60`.** A user's LinkedIn is fetched **once an hour**, not every
   fifteen minutes — the shared timer ticks four times per user run. Live: the two accounts are next
   due at 13:05 and 14:16. **This is the single largest gap between the product's claim and its
   behaviour**: LinkedIn produced 337 of 348 jobs above cutoff for the founder, and a posting found
   there can be up to an hour old before the pipeline has seen it at all, before any of the
   handoffs the latency drill-down measures. The floor exists because the tier spends a user's
   bandwidth and carries ban risk, and both arguments are weaker than they were: the cap is 200 MB a
   day and measured usage is **0.0**. Lowering it to the delivery cadence is the obvious move and it
   is a **ban-risk decision**, so it wants a deliberate choice rather than a quiet edit.
2. **`LINKEDIN_MAX_CONCURRENT_USERS = 4`.** Four users per pass. Harmless at two accounts; at fifty,
   with a fifteen-minute timer, one full rotation takes over three hours regardless of what the
   per-user interval says.
3. **`daily_cap_mb = 200` per user.** A hard stop — a user at their cap fetches nothing until
   midnight, and the only symptom is an empty feed. ✅ The operator's `proxy_mb_per_day` limit is the
   authority as of 2026-08-04; the column is now vestigial and should be dropped.

   **Two things the *user* should get from this** (owner, 2026-08-04, and both are small):
   a **bar in their settings showing today's LinkedIn proxy usage** against their allowance, and a
   **notification when they reach it**. Today an account at its cap simply stops receiving LinkedIn
   jobs with no explanation anywhere — the single most confusing possible symptom, because
   everything else about the account looks healthy. The number is already metered
   (`proxy_credentials.mb_used_today`) and rolls at the user's local midnight, so this is a read and
   a progress element rather than new machinery.
4. **No cross-user dedup on this tier** (`HARVESTER_PLAN.md` §5.3), by design: two users searching
   "python developer" both fetch it, because the alternative is spending one person's credential on
   another's query. It is the reason this tier's cost scales with **users × keywords** while the
   shared cycle's scales with distinct keywords alone. Worth stating because it is the term that
   grows, and no ceiling here changes it.

## Phase 8 — simple enough for anyone (added 2026-10-28)

**Why.** CLAUDE.md §0. A new user needed ~19 steps, four outside services (two paid) and one to two
hours of chat before one job reached Telegram, and the 2026-10-27 browser audit found four bugs that
broke the core loop for exactly that user (dead Telegram buttons, empty location picker, no way to
resend a verification email, the setup chat skipping consent).

**Decisions (owner, 2026-10-28)**

- **No learned model.** Jobs are filtered and ranked by rules: green words pick (title 75, text 25),
  red words veto (title or company), plus language, country, remote policy and freshness.
  *2026-11-02, owner:* no points — the more of their words a job has, the higher it is, a title
  breaking a tie, and the whole description is read; countries and cities are picked apart, a city
  admitting its own jobs only.
  `libs.matching` is the one definition, behind the jobs page and the alerts. The model is switched
  off, not deleted (CLAUDE.md §3 exception, the `switched-off model` contract).
- **Uploads are read by rules, not AI**: CVs, cover letters and a context file the person can edit,
  processed on save, with green and red word suggestions recomputed then.
- **Onboarding is three screens**: upload → confirm what we found (words, places, languages, remote)
  → done. Telegram, notifications and a proxy are optional settings.
- **Alerts**: one-tap Telegram (one platform bot, a deep link) and browser notifications (Web Push).
  Everything else, CV and cover downloads included, happens on the site.
- **Proxy optional**: no proxy, no LinkedIn jobs — D3 as it was always meant.
- **AI writes documents and answers the support chat, nothing else.** Free for everyone: an instant
  CV and cover letter built by code from the person's own documents. AI-written versions on the
  user's own key (Claude, Gemini, OpenAI) or Claude subscription — unlimited — and, for everyone else,
  a platform allowance: one paid key, 20 AI requests a day per person across the support chat and AI
  documents (`ai_platform_requests_per_day`; owner, 2026-10-28 — roughly a tenth of a cent a chat
  message on a cheap model). Rejected, with the reason: the Gemini free tier, because unpaid services
  may not be offered to users in the EEA, Switzerland or the UK and personal data must not be sent to
  them (Gemini API Additional Terms, effective 2026-03-23); and one Google project per user to
  multiply free quota, which is circumvention under the Google APIs Terms §2(d).
- **Prompts**: the CV and cover prompts written for the setup chat stay unchanged as the reference.
  New shared prompts are written beside them and adopted only after a measured comparison (§3a).
- **Support chat** stays, its backend ported from project-planner's portal: streamed replies with
  steps, a guard on every tool call, a run journal, ask-and-wait, a scripted runner for tests.

**Workstreams** — one branch each, merged into `simplify`:

1. **Foundation ✅** — CLAUDE.md §0 and the §3 exception, the fence contract, `libs.matching`, and the
   "hungary,budapest" on-site default removed (it dropped every other on-site job for every user).
2. **Feed ✅** — jobs page and dashboard on `libs.matching`; ML stats gone; the harvester stops
   embedding; compose `ml` profile.
3. **Profile ✅** — rule-based reading of uploads and suggestions; the three onboarding screens;
   the instant CV and cover letter.
4. **Alerts ✅** — Telegram platform bot, Web Push, the notifier on `libs.matching`, proxy optional,
   and the audit's verification-resend fix.
5. **Documents ✅** — provider layer (own keys, allowance), instant documents wired into docgen,
   faster rendering, and consent checked wherever text leaves for a provider.
6. **Frontend ✅** — the three screens, jobs with word chips and suggestions, downloads, settings, phones.

**The owner's review of 2026-11-02 ✅** — every LinkedIn posting described in the pass that finds it,
four at a time, with its paragraphs and lists kept and up to 12,000 characters; matching over the whole
description; most of your words first, and filters by which words and how many; Skip and I applied
take a job away for good, kept in the browser until the server has them; the whole job in a window
over the page; new jobs counted at the top, shown on a tap; Telegram folded in Settings; no word
suggestions on the jobs page. `CHANGELOG.md` has the numbers.

**Waiting on the owner (2026-11-02)**

1. ~~**The help chat's prompt says "Hide".**~~ Approved and changed the same day.
2. ~~**The jobs page is over its 300 ms budget.**~~ Words are stored on postings and looked up by index:
   101–132 ms against 439–482 ms (`libs/corpus/terms.py`).
3. ~~**No Fluff Jobs' text is its page's menus.**~~ Read from its posting API.
4. ~~**`/suggestions/accept` and `/suggestions/dismiss` have no caller on the site.**~~ Deleted on the
   owner's word the same night. The help chat's "add a word" holds the logic it used.
5. ~~**LinkedIn's limit is a budget per address, and a refused page spends it faster.**~~ Decided and
   done the same night: every LinkedIn request is a new connection, so another address, and the pass
   stops after a whole round of readers is refused. A live pass read 221 pages and gave up none.
   Measured after the change: 8 readers read 2.87–2.94 pages a second against 4 readers' 2.68–2.91,
   with a third more requests, so 4 stays. Re-measure on the new proxy link when it is in the env.
6. ~~**A skipped job is kept forever.**~~ Decided and done the same day: retention keeps applied and
   cover-built postings, and a skip lasts as long as its posting (`MARKED`).
7. ~~**Archive files are never deleted.**~~ The owner's decision: they stay, and the disk is the archive.
8. **The countries are a list in code** (`libs.corpus.geo.COUNTRIES`). Adding one to My search is a
   deploy. Reading a posting's country is not limited to it: any town in the world is read
   (`places.tsv.gz`). Recommendation: leave it until somebody asks for a missing country.
9. **A city in someone's search is searched as its country.** The cities left My search, and a city
   stored before reads as its country, as it always filtered. LinkedIn is asked for "Germany" rather
   than "Berlin" for that person, so its first results are spread over the country. Recommendation:
   none needed unless someone asks for city-first results back.

10. ~~**Workable refuses a burst, and the harvest would send one.**~~ Done (owner's yes): 2 at a time.
    This computer was still refused hours later; probe it from the server with `seed_ats.py --ats workable`.
11. ~~**Lever's largest boards outlast the 15-second read limit.**~~ Done (owner's yes), differently: Lever is
    slow on its first read whatever the size, so paging would not help; it has a 60-second limit of its own.
12. **The seed list runs on the server only when the owner runs it** (`deploy/README.md` §5). It stored
    285 boards in the dev database; production has none until then. Its first pass brings in about
    740 jobs, and the board describe pass reads 200 a pass (`describe_per_cycle`, in Admin), so the
    first wave is described over about an hour. Raise the setting for that hour if it should be sooner.

13. ~~**LinkedIn searches are per person, not shared.**~~ Pooled on 2026-11-03 (owner): each distinct search
    once a pass, however many people share it.
14. **Working Nomads gives nothing.** Its feed's newest job was 4 days old on 2026-11-02, 4.7 days on
    2026-11-03 (35 jobs), and 5.3 days that evening. Recommendation: move it to `DEFERRED_SOURCES` if it is still stale on 2026-11-09.
    *2026-11-06:* 33 jobs, the newest 1.1 days old, 2 in the week. Owner: defer it if it gives no jobs later;
    checked again on 2026-11-09.
15. **Hiring Cafe answers 403** (a bot wall). Getting past it by imitating a browser is circumventing the
    site's refusal, and was not attempted. Recommendation: ask hiring.cafe for API access, or leave it off;
    the company boards it pointed at are polled directly.
    *2026-11-03:* the scraper the owner linked (`umur957/hiring-cafe-job-scraper`) is the same thing. It
    sends headers forged to look like Chrome to the site's internal `/api/search-jobs`. It is not an API
    the site offers, so nothing changes here.
    *2026-11-06, looked into again (owner):* every page but `robots.txt` answers a Cloudflare challenge
    (`cf-mitigated: challenge`), the sitemaps `robots.txt` names for crawlers included, so a plain client
    reads nothing. `robots.txt` disallows `/*?searchState=*` and `/*?page=*`, the very URLs the adapter asked
    for. No API, partner programme or feed was found, only third-party scrapers of its internal endpoints.
    Its jobs are companies' own boards (46 ATSs, by one scraper's listing), which is what the company-board
    sources read directly; discovering boards from apply links as well (2026-11-06) widens that list.
    Owner: remove it, since nothing was found. Removing it removes item 23's query machinery with it.
    **Done 2026-11-06** (owner: "scrap it and remove it all"), with item 23.
16. **Outcomes need people to say them.** Admin › Outcomes is empty until applications are marked.
    Recommendation: none yet; once there are a few hundred, read interview rate by CV kind and by the ATS
    verdict before changing the CV prompts.
17. ~~**A job written in by hand is shown to everyone it suits.**~~ Decided and done the same evening
    (owner): a typed job is the person's alone, and stands in for no real posting (`add_typed`).
18. **The text stored before 2026-11-02 is laid out when it is shown, not read again.** That is 530 dev
    postings, and on the server everything it found before the 2026-11-02 deploy. They are shown in
    paragraphs of sentences. Their headings stay run into the text, and The Muse's stay cut at 4,000
    characters. Recommendation: leave it; they age out within 30 days. Re-reading LinkedIn's would spend
    the proxy for text that is already readable.
19. **Old No Fluff Jobs text is the site's menus, and Profession's is its highlights only.** The first
    ages out (read from the API since 2026-11-02). The second is all Profession's feed gives, and its pages
    have no JSON-LD. Recommendation: leave Profession unless its jobs matter to someone; reading its pages
    would store their menus.

20. **Prompt files that may have no reader** (found 2026-11-03, sorting what runs from what does not).
    `libs/profiles` seeds every new account with `label.md`, `score.md`, `interview.md`, `outreach.md`
    and `build_cvs.md`. No CV or cover letter reads them: `GENERATION_FILES` names four others. And
    `libs/prompts` names `label_template.md` in `LABEL_TEMPLATE`, which nothing reads. Moving them to
    `retired/` is a prompt change (CLAUDE.md §3a), so they stay until you say. Recommendation: retire
    `label.md`, `score.md` and `label_template.md`, which are the model's. Keep the other three if
    interview prep, outreach or a CV pack are coming back. *Owner, 2026-11-06: they stay for now.*

**Reading every source whole, words matched here (owner, 2026-11-03 and 2026-11-04; CHANGELOG has the
numbers)**

21. **Done 2026-11-04: LinkedIn is read country by country, every job stored and described.** No word is
    asked of LinkedIn and no title is filtered: every country an active person picked is swept each run,
    and every job's text is read in the same pass. Words are matched on the stored jobs, title and text.
22. **Done 2026-11-05: Mahoraga runs on server_db** (`~/projects/server_db`, the `db` LXC), so the
    branch can be deployed once server_db's step 13 (speed at full size, on the server) passes. Every board's
    whole window is kept now. LinkedIn alone, for the EU and the UK, listed 750–1,500 jobs per 15 minutes
    (09:50 and 11:00, 2026-11-04): 40,000–70,000 a day at ~5 KB each, 0.2–0.4 GB a day. Atlas's 512 MB
    fills in a day or two, and a full Atlas refuses every write, logins included. Recommendation: move to
    `~/projects/server_db` first, then merge and deploy.
23. **Per-word board searches now serve one board, and it is blocked.** Hiring Cafe can only be asked for
    words and answers 403 (item 15); Jooble is off. The query set, per-board ceilings and carry-over in
    the shared cycle serve nothing that works. Recommendation: move Hiring Cafe to `DEFERRED_SOURCES`
    and delete the query machinery with it.
    *2026-11-06:* the owner agreed to remove Hiring Cafe (item 15). What goes with it, 18 files: the query
    set and its budgets and carry-over, Jooble's and JobSpy's adapters (search-shaped, off, and barred by
    the 2026-11-04 rule that no word goes to a source), and Admin's "Search terms" (operator terms that only
    feed the query set). Adzuna keeps its own "two countries a run". **Done 2026-11-06**, Admin's section
    included (CHANGELOG).
24. **The Muse serves 2,000 of its 6,174 remote jobs.** It answers no page past the 100th, whatever it
    says it has. All 100 are read every run. Reaching the rest would mean splitting its list by category,
    one more request per category. It lists ~38 new jobs a day, mostly in the US. Recommendation: leave
    it as it is, or drop it.
25. **Adzuna's free tier cannot read a country whole.** About 250 calls a day: two countries a run, the
    newest 50 jobs each. Unmeasured, with no key here. Recommendation: keep it as a sample, or pay for
    a tier that reads a country's day.
26. *2026-11-06:* two of the six answered 503 to every connection on 2026-11-05 (Admin → Settings → Proxy
    addresses was set to the four that worked); the owner fixed them on 2026-11-06, so it is six again.
    **Six proxy exits since 2026-11-05** (the owner: no more to be had), ~240 pages a minute: the whole EU
    and the UK at their busiest hour (~6,000 jobs) use about 70% of them. What follows was measured on four.
    **Four proxy exits carry the whole EU and the UK at peak, with nothing to spare.** Measured
    2026-11-04: ~150 LinkedIn pages a minute answered whole, 240 asked got ~180 through, 360 almost none,
    recovered a minute after. At 11:00 the EU and the UK listed ~1,500 jobs per 15 minutes; a pass read
    501 list pages and described 1,427 of 1,801 new jobs in its 11 minutes. A backlog drains only off
    peak, and production shares the exits. Each exit adds ~40 pages a minute. Recommendation: four more
    exits before the whole EU is anybody's search; a few countries need none. ~13 KB a description,
    ~1–2 GB a day for the EU and the UK.

    **How many, by the chart** (exits counted 2026-11-04: exactly 4, in strict turn, 30 requests each of
    120; a connection kept open stays on one). An exit reads ~40 pages a minute, ~440 in a pass, and a
    new job costs ~1.2 pages: its text, and its share of the list pages. Kept at half use, for the
    backlog after downtime and production's own traffic, **one exit per ~700 jobs in the busiest hour**
    of "Jobs found by country". The EU and the UK at 11:00 were ~6,000 an hour: 8–9 exits. The UK alone
    ~1,500: 2–3. Germany alone ~860: 1–2. The pacing in item 33 would stretch each a little further.

**Putting it live, in order (owner, 2026-11-04)**

27. **`main`: the search minimums and the account page** go live with item 30's deploy, if not before.
28. **Done 2026-11-05: Mahoraga runs on server_db** (the `db` LXC), and its backups and the archive
    folder's are running (owner; `~/projects/server_db/ROADMAP.md`, Phase 2).
29. **Done 2026-11-05: six exits**, the most there will be (item 26). Whether they keep up is item 31.
30. **Deployed 2026-11-05.** **Merged 2026-11-05, after server_db's step 13 measured full size on the server** (CHANGELOG,
    "Full size, measured on the server"). **Next: deploy.** The first pass reaches 4 hours back in each
    country, ~8,000 jobs for the EU and the UK, and its describing catches up in an hour or two.
31. **Watch the chart.** A waiting count that grows run after run is a pass that cannot keep up: more
    exits, or fewer countries.

**More from the same four exits** (to measure before building; the owner asked whether asynchronous
work, or opening and closing sessions faster, would help):

32. **Faster asking does not raise the limit.** Every LinkedIn request already opens a new connection,
    which leaves from the proxy's next exit. The limit is LinkedIn's rate per exit, ~40 pages a minute
    each, and a pass reaches it with four readers: the 11:06 pass had 492 tries refused. Asked faster,
    pages are refused sooner. The boards take 152–169 s of an 11-minute budget, so nothing to gain there.
33. **What could, each measured as pages read and tries refused per pass, before and after:**
    - **Pace to the limit instead of past it.** A refused try costs a retry, a back-off and part of the
      exit's allowance. One shared pace of ~150 a minute for all readers.
    - **A shorter sweep overlap.** Re-reading the previous 15 minutes costs ~150 list pages a pass, ~10%
      of the allowance. Measure how late LinkedIn lists a job, and overlap by that.
    - **One harvester per proxy.** The dev loop on the laptop (`scripts/dev.sh`) shares the exits with
      the server: `HARVEST_LINKEDIN_DISABLED=1` in `certificates/dev.env`.
    - **Bigger list pages**, if LinkedIn's list answers more than ten jobs a page.

    Expected together: 10–30% more pages read. More exits are what scale past that.

**At full size (measured 2026-11-04 on 1.5 million jobs; CHANGELOG, "Matching at full size")**

34. **The Jobs page is ~450 ms at a month of the EU and the UK, against its 300 ms target** (on the
    server, 2026-11-05: 461 ms, 539 ms the first look; a person's page while their new word waits,
    2.8–3.5 s). A match reads whole jobs, ~4.7 KB each and mostly description, where it needs the
    title, company, place and words.
    Proposed: the descriptions in a collection of their own, read only for the page's 20 jobs, a job
    being opened, a CV, and the words search. What a match reads would be ~8× smaller. To measure first
    with `scripts/scale_probe.py` before building: it touches every reader of a description.
    *2026-11-06:* a job's words are now found as its text is stored, so the page no longer reads the jobs
    read since the last run with a regex (84 ms with none waiting against 171 with 2,000, on the laptop).
    The baseline above is unchanged.
    *2026-11-15 (owner: "incredibly fast" with "30K plus" jobs; searching, filtering, "maybe paging"):*
    measured on the laptop, the owner's account, a month of jobs: 726 ms to 380 (a week 258 to 171, a day
    87 to 74), the same list in the same order. What a person does not want (red words, language, way of
    working, applicant cap) is now asked of the database: 6,418 of the 11,218 postings a month held were
    being read to be dropped. And 375 postings with a text and no words were still read with a regex.
    **The proposal above is withdrawn, measured**: the same 15,921 rows from a copy without the text come
    in 385 ms against 403. The text is not what costs.
    **Still open, and the owner's choice.** The cost grows with the list, and a search or a second page
    costs the whole list: 15,554 jobs (seven broad words, no filters) take 1,025 ms. The steps, each
    measured at 16,000 rows: (a) the page and the counts made by the database, one `$facet`, 276 ms (145
    at 4,800): needs a posting's salary stored as a figure, so a minimum salary is a condition, and the
    page's filters written as conditions; (b) on top, the counts beside the filters asked only when the
    time shown changes, so a search, a filter and a page read only what they show; (c) a list kept per
    person, the only way to make 30,000 jobs cost what 30 do, which is the score lane removed on
    2026-10-28 and comes back only on the owner's word. A shorter shelf life helps in proportion (a week
    is 171 ms where a month is 380). Recommended: (a), then (b).
    *2026-11-16, the owner's question: which is efficient, fast, accurate and "doesn't scale with users"?*
    **(a) with (b): the page and its counts made by the database, from the words already stored on each
    posting.** Nothing is kept per person, so a thousand accounts store what one does and a request costs
    the same whoever else is on the site; it reads the jobs as they are, so it is never out of date; and
    it is 145 ms at 4,800 jobs and 276 at 16,000 where today is 380 and 1,025. (c), a list kept per person,
    is the one that grows with users: every new job written once for every account it fits, every changed
    word a rebuild. To build (a) and (b): a posting's salary stored as a figure when its text is; the
    page's own filters as conditions; the 60-second "new jobs" poll as a count over the index, not a read
    of the list; then the counts beside the filters asked once a time window. Not started.
35. **server_db's VM: 8 GB of memory, 3.5 GB of it MongoDB's cache.** The jobs a match reads, the last 8
    days, are ~1.9 GB: in a 1.5 GB cache they are read from disk every time (median ~550 ms against
    ~450). `~/projects/server_db/DESIGN.md`, "Speed".

**Done 2026-11-06** (CHANGELOG has the numbers)

36. **A job is shown once its text is read**, and "new" counts from then (owner).
37. **LinkedIn's posting time from the list card**, the earliest of LinkedIn's readings kept. LinkedIn gives no
    exact time anywhere.
38. **LinkedIn answered a recently asked list from a saved copy**, and runs 15 minutes apart all asked ~r1800.
    Every window is now one not asked lately. Asked fresh, a country's one list held 54 of 55 jobs its
    cities' lists showed. `deploy/scripts/check_linkedin_coverage.py` measures it against what is stored:
    the owner runs it on the server before and after deploying.
39. **A job's words are found as its text is stored**; "Words found" is no longer a step.
40. **The Jobs page says how long a job stays**, from Admin's job shelf life.
41. **Company boards are discovered from apply links too**, and LinkedIn's linkless postings no longer fill
    the discovery's row cap: 29 boards on the laptop's corpus, a tenth more than were polled.

**Open, from 2026-11-06**

42. **Shorter sweep overlap** (item 33). Asked fresh, LinkedIn's list held a job within ~1–8 minutes of its
    posting; each sweep re-reads 15 minutes. Measure before shortening: it is proxy capacity for texts.

**How a CV and a cover letter look (owner, 2026-11-07; CHANGELOG has the research and the numbers)**

43. **Done: eight looks, picked in My documents** (`libs/templates`). One for CVs and one for letters per
    account. Most popular first, then 14 sectors; single column only. Every build uses the pick: instant,
    AI CV and AI letter.

**Open, from 2026-11-07**

44. **An AI letter is not told the letter frame's class names, or its header.** `tailor_cover.md` gets the
    look's `<head>` as `<HEAD_BLOCK>`, and the look's style is put back over the reply. But the prompt never
    names `cv-header`, `letter-to` or `letter-subject`, so the model lays out its own header, address and
    subject, which the look then styles only by element. Its date line is taken out in code
    (`build._undated`, 2026-11-08). Recommendation: in the CV and letter prompt work the owner has
    scheduled next, hand the model the frame's skeleton, its header with the person's links filled in,
    and say the letter is not dated. That is a prompt change: approval, an A/B and a CHANGELOG line (§3a).
45. **AI documents in the new looks are unmeasured.** An AI CV's text is unchanged by a look, but its
    length on the page is not. Ledger and Tabula fit fewer lines than Meridian, so the two-page revision
    may run more often. Recommendation: before the prompt work, count `revised` per look in `docgen.built`
    on the server.
46. **A person's own `base_cv.html` no longer decides how their AI CV looks**: the pick does, by the
    owner's rule that generation uses only the picked look. The file still decides what the CV says. The
    accounts measured in 2026-08 carried the scaffold's style, which is Meridian, the default. An account
    whose setup wrote it a style of its own now gets Meridian until it picks. Recommendation: none, unless
    such an account turns up.
47. **Done in all but the build: the docgen image's fonts give every look its own face** (2026-11-08). The
    image is Debian 13 (`python:3.12-slim`'s own history says trixie). Its five font packages and DejaVu,
    from Debian's archive, pass the Dockerfile's `fc-list` checks, and with only them every look's CV and
    letter, a stress one in accented letters, "Ł" and "€" too, embeds the same faces as on the laptop: 28 of 28,
    none in a fallback. Chrome honours the font list: given only DejaVu, all 28 came out in it. Left: the
    image itself, never built here. Docker is installed, but this account is not in the `docker` group
    (`sudo usermod -aG docker $USER`, then a new login). Then `docker build -f
    deploy/docker/Dockerfile.docgen .` must pass its own `fc-list` checks.
48. **A job's date at the right of its title line is read apart from it by two of five PDF readers**
    (2026-11-08, `libs/templates/README.md`, "What is measured"). Seven CV looks do this, Meridian among
    them, as most CVs do. poppler reads the date after the job's bullets, still within the job; pdfminer
    gathers up to 5 of 15 at the end of a section. pypdf, MuPDF and `pdftotext -layout` keep every one by
    its title. Measured on Kestrel, Ledger and Meridian: the date straight after the title, or on a line
    of its own under it, kept all of them by their titles for all five (38 apart before, 0 after).
    **Decided (owner, 2026-11-08): dates at the right**, in every look, Tabula's moved there too; where a
    job has none, none is shown. Closed.

49. **Every document written by AI, for everyone** (owner, 2026-11-08). Making documents is paused on the
    site and the instant ones are removed until this lands. The base is the CVs a person uploaded and
    switched on, with "About you" weighted heavily when they wrote it; one prompt organises them, and
    `tailor_cv` and `tailor_cover` write each document from it, the letter with some research on the
    company. One prompt for every model. Each account has its own free allowance on the platform's
    key and can add its own Claude, Gemini or OpenAI key beyond it; with neither, it is told so.
    Agreement to sending their documents to an AI is a required tickbox at sign-up.
    **2026-11-09, decided and built: each person's own AI account.** No platform-paid writing: a CV or
    letter is made only with an account they linked in Settings, a sign-in to Claude, ChatGPT or Gemini
    or an API key, one in use (`libs.llm.accounts`). 2026-11-10: the Make buttons show for everyone, and
    a CV needs their own CV uploaded, a cover letter their own cover letter (`libs.documents.needs`).
    **2026-11-10, decided (owner): two routes, one prompt each**, in place of an organise prompt feeding
    the old tailoring ones. 2026-11-11, built: `libs/prompts/write_cv.md` and `write_cover.md` each carry
    the job and everything the person switched on, then what to do, then a final check
    (`services/docgen/build.py`); code writes the header and the letter's company block, cleans the answer
    to the markup, and says back once a document over its pages or with a number not in their documents.
    The setup agents' profile files are no longer read. Same day, after the owner's review: the wording
    reworked for Haiku 5.5 from Anthropic's guidance and the owner's old rule files (kept, not deleted),
    judged in the chat; what a reviewer would send back checked by code (`services/docgen/checks.py`);
    one effort, `medium`, for an API key and a Claude sign-in alike; the ATS check reads the CV's own
    headings in any language. The owner approved both prompts' wording the same day, with the
    measurements (CHANGELOG 2026-11-11). Still to do: a CV takes ~42 s against the 20 s target (letters
    ~20 s); the same prompts measured on the GPT and Gemini models; a judge prompt for cover letters; the
    sign-up tickbox. **2026-11-14 (owner): the speed and the GPT and Gemini measurement are parked**, Claude only
    for now; the prompts are judged by checkers that are not ours (item 50).

50. **Prompts judged by checkers that are not ours** (owner, 2026-11-14). The platforms gave their permission to
    script them, and Hiring Cafe too. Built (CHANGELOG 2026-11-14): `scripts/cvlab/checkers.py` and the bench's
    `--checkers` and `--kind cover`. ResyMatch reads CVs and ATS Verification's cover letter checker reads letters,
    and their numbers are paired by posting beside ours. First finding, fixed: five CV looks and the default letter
    look had no character between the contact line's parts, and ResyMatch read a phone and an email as one address.
    Open:
    - **Jobscan** answers a script with a Cloudflare challenge. The owner deals with it (2026-11-14). When a login
      or a key is in `certificates/`, a `jobscan` checker for CVs and letters.
    - **A parser ATSs use: done for Affinda** (2026-11-14, evening; the owner gave the key). `--checkers affinda`
      reads each CV with Affinda's resume parser and compares what it read with what the CV says. Over 44 CVs
      written for the panel below: the name 44 of 44, the email 44 of 44, 85% of jobs and qualifications with
      their title and employer, 97% of those with the right dates. It read no phone number after a place (4 of
      4), so the header is now written phone, email, place. A job with no dates is not read as a job of its own.
      It ran no two words together at a line's end (0 of 44). ResyMatch's reader did, and counted a
      posting's word the CV has as missing, so every look now keeps a real space at each block's start and
      each wrapped line's end (2026-11-15: 2,538 words run together over 18 CVs in eight looks before, 74
      after; ResyMatch's ATS mark for the same nine CVs 78.0 to 82.9). About 165 of the trial's reads are
      used. Open: Textkernel's trial (500 credits, a score against the posting); a pass rate for the site
      needs real people's CVs and more than one parser.
    - **Hiring Cafe comes back as a job source** (owner, 2026-11-14), read by country rather than by word (it was
      removed with the per-word searches, f924318): one pass per country reaching 7 days back, so what was missed
      lands in the corpus, then the shortest window (a day), with a marker per country as LinkedIn's sweep keeps,
      read to the last page, the 7 days a named setting, and a test per country that jobs arrive. **Blocked:**
      `hiringcafe.com` answered 403 `cf-mitigated: challenge` on every address but `robots.txt`, twice that day
      (last at 15:40). With their permission the way in is theirs to open: a token their wall lets through, our
      addresses allowlisted, or a key. Nothing is built on a page nobody here could read.
    - **The owner's own CVs** went to ResyMatch on their say (2026-11-14): their two-page CV and 12 written by the
      live prompt, over 4 postings, paired by posting. Ours against theirs: ATS practice 92.7 against 91.8 (did
      not move), the contact details read right in 12 of 12, match rate 40.5 against 48.2 (−7.7 ± 1.8), hard skills
      34.2 against 40.5 (−6.2 ± 1.5), skills left out 8.1 against 6.5 (did not move). The match rate counts words:
      its reader counted 747 in the owner's CV and 315 to 404 in ours, its "sales" mark is 50 from 400 words and 25
      under (40 answers), and it found no "measurable terms" in any CV, the owner's included ("10k+", "AUC 0.82").
      Kept for what it reads (contact, dates, headings, skills found, skills that are not theirs), never as a
      target.
    - **A fault in the live CV prompt, found by reading the 12** (not blind): 3 wrote a job the person still holds
      in the third person ("Leads", "Manages": 24 of 102 bullets). Two bench wordings of the one sentence (rule 3,
      Bullets), 12 CVs each on claude-haiku-5-5 at medium over the same 4 postings: third person in 0 of 24 CVs
      (Fisher p = 0.03). Not shown either way: present tense in an ended job in 2 of 24 against 0 of 12
      (p = 0.54), past tense in a held job in 1 of 24 against 0 of 12. Did not move: words, bullets, entries,
      invented numbers, first drafts sent back, and every ResyMatch mark for the second wording (match −0.6 ± 0.9,
      hard −1.4 ± 1.2; the first was not scanned). **Proposed, not applied (§3a)**, the second wording: `Each
      bullet reads as the person describing their own work with the "I" left off: past tense for finished work
      ("Managed the stockroom"), present tense in every bullet of a job they still hold ("Manage the stockroom",
      never "Manages the stockroom").` in place of `Past tense for finished work; present tense in every bullet of
      a job they still hold.` The first wording kept that sentence and added `, written as they would say it of
      their own work with the "I" left off ("Manage the stockroom", never "Manages the stockroom")`. The CHANGELOG
      entry goes with the owner's answer, whichever it is.
    - **A few lines on a second page: taken up by the look, done** (owner, 2026-11-14, evening). `pdf.fitted`
      draws the page at 98%, 96% or 94% and keeps the first that ends a page sooner. All 19 spills in Meridian,
      Kestrel and Ledger were taken up, and 111 of 177 over the eight looks, each read by pypdf and pdfminer as
      before. What is left is said back as it was.
    - **The reviewer prompt: replaced** (owner, 2026-11-14, evening: "good to go"), after 48 reads on
      claude-sonnet-5-5: 12 CVs, old and new prompt, twice each. A skill and a duty planted in four CVs cost
      0.50 ± 0.20 of the old one's honesty mark and 4.62 ± 0.55 of the new one's, which listed all 16. Two reads
      of one CV differ by 3.4 points in 100 with the new one (2.6 with the old one's seven marks averaged), so
      a CV is read twice before two wordings are compared on it. The old prompt is in `libs/scaffolds/history/`.
    - The bench spends the owner's plan. 2026-11-14: 32 CVs and 1 letter in the day; in the evening 44 CVs, 4
      second calls and 16 letters on claude-haiku-5-5, 48 reads on claude-sonnet-5-5, and 48 Affinda reads.
      2026-11-15, night and morning: 200 CVs on claude-haiku-5-5 (72 for the look's page number, 18 at low
      effort, 110 for seven wordings), after which the plan stood at 33% of its 5-hour window and 30% of its
      week; 45 Affinda reads; about 50 ResyMatch scans, after which its scanner page slowed to over 30
      seconds and scanning stopped. The reads of the CVs were by Claude in the session (154), not on the plan.

    **The panel: eleven made-up people who are not in IT** (owner, 2026-11-14: "a wide variety of different CVs
    from different industries"). `scripts/cvlab/panel` (its README lists them): a warehouse operative, a nurse,
    a sales assistant, a school leaver, a Hungarian bookkeeper, a German electrician, a chef, a teacher changing
    field, a lorry driver, an office manager of 26 years and a marketer with two CVs; documents of low, medium
    and good quality; two real postings each. First run, live prompts, claude-haiku-5-5 (CHANGELOG 2026-11-14,
    second entry). Fixed that day: a quoted line taken for the whole CV, "since March 23" read as a job that
    ended, "dynamic remarketing" as filler, a German CV headed in English, an employer as the person's place,
    and a named term found in neither their documents nor the posting ("ROAS bidding") now said back as an
    invented number is. Open, each the owner's to decide:
    - **"Describes a task" is no longer said back** (owner, 2026-11-14, night). The bench counts such bullets.
    - **The local Claude sign-in: mended** (the owner signed in again that night). What broke it: a probe for
      the plan limits ran the Claude tool on the stored sign-in and did not save the session it renewed. The
      limits are read over HTTP since, and the bench writes one document at a time on a linked account.
    - **English CVs first, other languages after** (owner, 2026-11-14). For English the CV reader now finds the
      town in 8 of the panel's 9 (a town written with its postcode) and reads a CV typed in lower case. Still to
      do, in order: German and Hungarian headings and addresses in the reader; bullets in those languages, which
      come out as conjugated verbs ("Führt … durch", "Vezetem") where their CVs use noun phrases.
    - **The look's own page in the prompt: measured, not adopted** (2026-11-15). Halcyon and Quill, the same
      18 people and postings: told the look's number a CV was 6.9 ± 4.5 words shorter over 36 pairs (no
      move), and 6 of 36 ran to a second page against 8. The model does not count words as it writes.
      `write_cv.md` still says 400; `templates.PAGE_WORDS` and the `{{page_words}}` slot stay.
    - **`write_cv.md`: a wording that reads better, proposed and not applied** (2026-11-15; the owner asked
      for a loop that measures every iteration). Wordings v5 to v8 each wrote the same 18 CVs (nine English
      speakers, two postings) and v9 and v10 ten, each measured by our checks, Affinda, ResyMatch and a read
      against the person's documents (CHANGELOG 2026-11-15 has every number). `scripts/cvlab/variants/v8.md`
      against the live wording, read twice, the second time crossed so that no reviewer's own level favours
      either: **+2.5 ± 0.8 of 100** with both reads averaged (75.6 against 73.1). The crossed read alone:
      +2.3 ± 0.9; voice +1.06 ± 0.25; said that is not theirs 0.67 a CV against 1.61; evidence left out 2.61
      against 3.44. The profile is in the person's own voice in 17 of 18 where it was 8. Did not move: the profile's mark, the angle for the job, coverage, what came of the work,
      keywords, "would this reader reply", and every outside checker (Affinda jobs read 91% against 88%;
      ResyMatch ATS 85.3 against 82.9, +2.4 ± 2.4, the one CV that rose being the chef's, whose dates are now
      in a form it reads). Worse: about 4 s and 1,000 tokens out
      more a CV, and 4 of 18 sent back by our own check against 2, each for an abbreviation of the model's
      ("AGMs", "KPIs", "CRM"). **The owner's to decide:** v8 as `write_cv.md`, yes or no.
      **The loop stopped at v8.** v11 (v8 and four more sentences on the profile, long careers and tool
      lists) read crossed against it: +0.00 ± 1.32, nothing moved. A crossed read of 18 pairs shows a wording
      about 2.5 points better and nothing finer, and costs about 720,000 tokens of the session that reads.
      **Taken up again that afternoon** (owner: "v8 looks good", iterate from it one measured point at a
      time, steer by what does not depend on the person, keep what was won, do not over-optimise). v12
      names the job by the posting's title: ATS checks 89.6 to 99.3 of 100, nothing else moved (item 51,
      CHANGELOG 2026-11-15 afternoon). v13 (nothing said twice in the same words) did that and cost
      length, proof in the profile and the reviewer's score: not adopted. v14 (Skills carries every
      posting term their documents show) moved no keyword count and doubled what the reviewer found
      that is not theirs: not adopted. The two failures say the writer's own measures are about where
      wording can put them. **v12 is live** (owner, 2026-11-15, evening: `write_cv.md` version
      `6fcbbabfca70`; the prompt it replaced and every draft are in `libs/scaffolds/history/`).
      Next, as the owner asked that evening: less time and fewer tokens where the measures hold (the
      live wording at low effort is being measured), and the same wording on GPT and Gemini.
      Open after it:
      - **A key's ceiling: raised to 32,000** (owner, 2026-11-15, afternoon). v8's largest CV took 15,457
        tokens out, thinking included, and 11 of 164 bench CVs more than 16,000, none more than 22,275. A
        sign-in's tool sets its own ceiling, so only a key would have been cut off, and none was tried on
        a key.
      - **Abbreviations are allowed** (owner, 2026-11-15, afternoon): capitals alone pass the name check,
        which had sent 12 of 108 panel CVs back over "AGM", "KPIs" or "CRM". **The check itself is kept
        and out of play** (owner, that evening: `build.NAMES_SAID_BACK = False`).
      - **A Gemini sign-in cannot write** (found 2026-11-15, evening): Google answers the Gemini CLI
        "This client is no longer supported for Gemini Code Assist for individuals… migrate to the
        Antigravity suite". The person is now told to link an API key. To decide: take the Gemini
        sign-in off Settings, or find what replaces it. Measuring the wording on Gemini needs a Gemini
        API key in the local account.
      - **A ChatGPT sign-in writes with `gpt-6.1-sol`**, the model Codex takes for a Plus plan, at no
        reasoning effort (2026-11-15). The live wording on it, 18 CVs against Haiku's: the ATS checks,
        the voice, the send-backs and the reviewer's score the same; 28 s a CV against 42; said that is
        not theirs 1.11 a CV against 0.56 and "what came of the work" half a mark lower. Open: whether a
        sentence or two for GPT closes those two without touching the rest.
      - **Low effort on the live wording: 25 s against 42, and not adopted** (2026-11-15, evening): 5 of
        18 sent back by our own checks (four say "I" or "my"), the voice mark −0.56. **Without its
        final self-check** (12% of the wording): no time or tokens saved, and 3 of 18 sent back. On
        Haiku 5.5 a CV is about 42 s and about 0.6 of a cent at API prices; wording and effort do not
        make it cheaper without cost. What might: telling a ChatGPT sign-in how hard to think (Codex
        runs `gpt-6.1-sol` at no reasoning effort and is already 14 s quicker), the owner's to ask for.
      - **People with a lot to say** still lose about three relevant things a CV to the page (3.1 left out
        for the five with fuller documents, 1.4 for the four with thin ones). More bullets on one page (v10)
        and a second page for a long career (v9) were
        tried on them and neither is shown better: v10 needs a crossed read, v9 wrote one two-page CV of
        ten, with a few lines on page two.
      - **People with little to say**: "what came of the work" is marked 5.2 to 5.8 of 10 under every
        wording, because their documents hold duties and no results. The way up is asking the person, not
        the wording: one question at upload ("what are you proud of at this job?") is a product change.
    - **Speed: measured, medium stays** (2026-11-15). The live wording at `low`: 22.1 s and 5.3k tokens out
      against about 37 s and 9.1k, and 3.4 things a CV that are not theirs against 2.2 (+1.28 ± 0.39),
      honesty −0.72 ± 0.25. Most of a CV's time is thinking, and the thinking is what keeps it honest.
    - **A plan's limits in Settings: Claude's seen on a real account** (2026-11-15: "5-hour limit 18%, Weekly
      limit 15%"; nothing once the token has run out, as designed). **ChatGPT's built 2026-11-19**, read as
      Codex's own /status reads them (`chatgpt.com/backend-api/wham/usage`) with the stored access token and no
      tool run, so nothing is renewed: the owner's Plus plan answered 5-hour 99%, weekly 17%, in 1.1 to 4.4 s.
      Both are read when the site opens and again as each document is ready, and the ready notice says them.
      **Gemini's cannot be**: Google has served no Gemini CLI sign-in since 2026-06-18, and nothing lets another
      site read what is left on an API key. A document made with a key says the tokens it used instead.
    - **Tokens are kept on each document** (`BuiltDocument.tokens`, 2026-11-19), as `docgen.built` logs them:
      what the ready notice tells somebody on an API key, and what a count by wording in Admin's Outcomes would
      read.
    - **Later (owner, 2026-11-14): small models of our own** for parts of writing or checking, to use less AI.
      They need data first. Each document now keeps the prompt's version and the model that wrote it
      (`BuiltDocument.prompt_version`, `model`), and Admin's Outcomes counts interviews by wording: that, the
      checks' own verdicts and the reviewer's lists are what such a model would learn from.
    - GPT and Gemini come after Claude's prompting is settled (owner, 2026-11-14, night); the local account
      has both sign-ins linked. **Begun 2026-11-15, evening**, on the owner's word once v12 was live.

51. **ATS checks passed perfectly, a figure for the site, and a check people can run** (owner, 2026-11-15,
    afternoon: "passing ATS checks perfectly at least, so the CV can be seen by a real person"; "a
    confirmation of 90% for ATS checks so we can add that to our site, ideally 95%"; "a manual ATS check
    on our site that any number of users can use instantly", perhaps a member's perk).
    - **What an ATS check is, here** (built in the bench, `scripts/cvlab/run.py::ats_checks`): eight yes-or-no
      checks that do not depend on the person. Every word read whole by two readers; the name first; the
      headings in order; Experience and Education sections; email and phone read as written; job dates in
      one form; the posting's job title in the CV; one or two pages, nothing stranded. The live wording
      passes 86.8 of 100 and 2 of 18 CVs pass all eight; v8 89.6 and 3; v12 99.3 and 17 (CHANGELOG
      2026-11-15, afternoon).
    - **Confirmed from outside, so far.** Affinda over 170 CVs in all eight looks: name 100%, email and
      phone 97.6%, dated jobs with title and employer 91.5%, their dates 99.0%. ResyMatch's ATS mark on
      nine CVs: 82.9 live, 85.3 v8, 90.2 v12; it cannot pass 89 for somebody with no LinkedIn link (7 of
      the panel's 9), so 95 there means asking people for theirs.
    - **The figure for the site: the owner's to settle, when the wording is done.** Proposed: "CVs written
      here pass N% of our ATS checks", N the mean of the eight over a fixed set (the nine English panel
      people, two postings, eight looks: 144 CVs), with the list of checks a click away; and beside it
      what an outside parser read back, with its n and date. Not "passes ATS": no one list is every
      employer's system. Still needed: the 144 measured on the final wording; about 30 Affinda reads, which
      is more than the trial may have left (178 used; its limit is not shown to us), so a paid month or
      Textkernel's trial; and a second parser, since one is one.
    - **A check people can run: proposed, not built.** Rules only, so it costs nothing a use and answers at
      once (CLAUDE.md §0). For a CV we wrote or one they upload, against a job from their list or pasted:
      the eight checks, each with what to change; the posting's own words found and missing in the CV;
      a score. It needs the checks moved from the bench into `libs` (one mechanism for the worker, the
      bench and the site), a reader for uploaded PDFs that tells a scan from text (`libs/documents/read.py`
      reads the text already), one route, one page, and for members only, a line in `libs/membership`.
      Honest limit to say on the page: it is our list, not the employer's system.
    - **2026-11-15, night: measured on the final wording, all eight looks** (owner: on the site if "above
      95.3%"). 36 CVs (nine people, two postings; 18 by Claude Haiku 5.5, 18 by GPT) drawn in each look, 288
      in all: **99.0 of 100 of the eight checks passed; 265 of 288 CVs (92.0%) pass all eight**, 34 of 36
      in the look each was written for. What fails: the posting's title for "Bank Staff Nurse/ODP" in all
      its CVs (16; they say "Staff Nurse – Ward"), the name not first for pdfminer in Ledger for the one
      person with a long line of links (4), a line stranded on a second page (3, in Ledger and Halcyon).
      **Not on the site yet.** "99%" is true of checks and would be read as 99 CVs in 100; that figure is
      92. Proposed sentence: "In our tests, CVs made here passed 99% of the checks an applicant tracking
      system makes when it reads a CV", with "8 checks, 36 CVs in 8 looks, November 2026" under it. The
      owner's to say yes to, or to wait until the three failures are fixed and the second figure is over
      95.3 too.
    - **2026-11-16: the three fixed, and the figure on the site** (owner: "fix the 3 failures… push them on
      the landing page"). 99.9 of 100 checks, **285 of 288 CVs (99.0%) pass all eight**; 288 of 288 with
      each look drawing the CV written for it. Ledger's name-first was a defect in the look; the title was
      the check's; the stranded lines the measurement's (CHANGELOG 2026-11-16). The landing page says "99%
      passed all 8 ATS checks. 288 CVs in 8 looks, our own tests, November 2026", from `/stats`, only
      while the live CV prompt is the one measured. Still to do when wanted: an outside parser's reading
      of the same CVs beside it, and the check people can run.

52. **A match score on every job, by rules** (owner, 2026-11-15, night: how well a job suits the person,
    from their details, CV, cover letter and About, worked out again when any of them changes, "realistic
    and a bit generous", shown on the job and a filter on the Jobs page; "fast, and not an ai prompt call").
    Not the learned model (tag `model-on-postgres`): a direct comparison of a person's documents with a
    posting's text.
    - **Tried offline** (CHANGELOG 2026-11-15, night): the panel's 11 people against 42 postings. The share
      of a posting's words the person's documents have, rarer words counting more: AUC 0.92, their own
      postings in their top two for 18 of 22. Their 120 most telling words found in the posting: 0.95 and
      19. Both: 0.98. Job titles held and Skills entries are weak (0.61, 0.55) because the reader finds no
      title for 6 of 11 CVs and no skills for 8.
    - **Not shown by that**: ranking inside one trade (a senior role against a fitting one), since the
      other postings are mostly other trades. Needs a second set: several postings of one trade a person,
      marked by hand as fitting or not.
    - **Decisions that are the owner's.** (1) *On the card only*, worked out for the 25 jobs shown from
      their text: nothing stored, nothing to go stale, a day's work; or *on the whole list*, to filter and
      sort by: every posting holds which of everyone's telling words it has, as it holds their green words
      (`libs.corpus.terms`), about 120 words a person in the vocabulary, searched for in every posting as
      a green word is. One rule for both, so a card and a filter never disagree: the score is a function
      of the words found. (2) *The scale*: where "a bit generous" puts a fitting job (proposed: a person's
      own kind of job reads 75 to 95, another trade under 30), set on the second set above. (3) *What it
      is called on the card* ("Match 82%").
    - **A producer on every profile change** (CLAUDE.md §6): a person's telling words are worked out where
      their suggestions are (`libs.suggestions.refresh`: an upload, a document used or deleted, About you,
      a saved search), and `put_identity` joins them. A test that a new CV changes a job's score.
    - **2026-11-16, the owner: later, and what it must be.** From everything an account holds (CVs, cover
      letters, About you, its details), the more of it the better the score. **Deterministic. So fast that
      a changed profile rescoring every job is no wait**, newest jobs and the page being shown first, in the
      background if there is any work at all; the filter by score must not go down meanwhile. Accurate, and
      validated. Synonyms and what is implied should count ("done a lot of projects" is competent), with
      experience in years and seniority. A small model run by us is acceptable (an embedder that compares
      two texts, or one trained here) if it is extremely fast; never an AI prompt call. And it must not
      grow with the number of users.
    - **The shape that meets that, to be measured before it is built.**
      (1) *Worked out when a list is read, never stored per person.* A posting holds which telling words
      it has (shared, written once when its text is read, as `terms` is); a person holds their weighted
      words (one small list, rewritten when their profile changes). The score is those two put together
      in the same database read that makes the page (item 34), so a changed profile changes every score
      on the next request and **there is nothing to rescore**, no queue, and no time the filter is down.
      (2) *Meaning, if words alone fall short inside one trade:* one vector a posting from a small
      sentence-embedding model on our own server, made once when the text is read (the embedding step
      under the tag `model-on-postgres` is the place to start, ported with its tests, CLAUDE.md §3), one
      vector a person, and their closeness added to (1). 30,000 postings against one person is one matrix
      product, a few milliseconds. Synonyms come from this, not from a word list kept by hand.
      (3) *Years and seniority by rules:* the years a posting asks ("5+ years") against the years the
      reader finds, and the level in its title against the titles held. The reader must first find a
      title in more than 5 of 11 CVs.
      (4) *Validated before anybody sees a number:* postings of one trade a person, marked fitting or not
      by hand, since yesterday's set only shows it tells a nurse's job from a driver's.
    - **2026-11-16, evening: an evaluation built first, a score measured on it, kept off the site** (CHANGELOG
      2026-11-16, evening). 39 made-up people of every trade (four in IT), each with real postings drawn from the
      list their own search gives on the site, read twice by blind readers to a written rubric: 706 pairs, the two
      readings within one point 99% of the time (`scripts/cvlab/fit`). The score (`libs/fit`): the job's title
      against the words of their roles, the job's text against all they wrote as rarity-weighted vectors in each
      language, a level above them, a language they lack; weights and steps to 1-10 fitted on 27 people. On 12
      fresh people nothing was tuned on, it orders a list better than the Jobs page's order for 10 of 12 (pairs
      83.2% against 67.1%; its top five 6.66 against 5.73, best possible 7.30); its number is 1.66 from the
      readers' on average, within one point half the time, and squeezed (a 9 or 10 shows as 6 or 7). Measured and
      not taken: three embedders (no gain over the words), Snowball stemmers, corpus enrichment, word pairs,
      letter triples, ESCO occupations. Read-time scoring of a whole list costs 0.8 to 2.5 s per 15,000 jobs in
      the database, a page of 25 11 ms.
    - **The owner, 2026-11-16: accuracy first; how a filter is built decided after.** Not on users' screens.
    - **What would move it, measured as where the error is**: the squeezed scale (45% of the squared error is
      labels 1-2 scored too high and 9-10 too low); requirements a person lacks (a registration, a licence, a
      qualification: about a fifth, over-scored by 1.2); more labelled pairs for a model with interactions. Each is
      built on the 27 people seen and judged on the fresh 12, paired, once. Then the filter: a lean read-time
      score (about 250 ms on a 5,000-job list) or scores stored per person and job, kept up to date in the
      background.
    - **2026-11-16, late evening: on the site for Starter and Member** (owner: "ship the score to them now";
      then a filter over the whole list, kept up to date quickly when their documents change, but not for a new
      name or link; a number out of 10, red to green). CHANGELOG 2026-11-16, late evening. "Match 8/10" on each
      card, worked out with the page; "Match 5+" to "9+" as a filter, read from scores kept per person and job
      (`fit_scores`, keyed by a hash of the profile) with any job not kept worked out in the same query, so a new
      CV is the answer on the very next page and a kept score only makes it quicker. Filtered day 146 ms (83 with
      no score); kept after the answer, 2.4 s a 5,000-job list.
    - **Still open**: the score on Bookmarks, Add a job and the alerts; an order by match; what would move the
      accuracy (above). No latency figure is kept for it (owner, 2026-11-16: "latency doesn't necessarily need to
      be tracked"). Kept scores go with their job, on its archive day; nothing about keeping them can be left
      stuck (CHANGELOG 2026-11-16, night).
    - **2026-11-16, night, the owner: more measurement for accuracy**, "other criteria ... from the jobs or the
      users", "similar to reverse engineering ATS", evaluation first. Under way: requirements (licences,
      registrations), years asked against years had, education, seniority both ways, the main role's title,
      must-have skills, calibration; built on the seen 27, the fresh 12 read once at the end, a new fresh set if
      that is not enough.
    - **2026-11-16, night: version 2 shipped** (owner: "lets go with your recommendation"; CHANGELOG): roles
      from the lines that name a job, and at most 4 for a job they cannot take. On 24 held out, mean error 1.84
      to 1.72, the order unchanged. Nothing tried moved the order. A third held-out set, weighted to licensed
      and registered trades, read once: over all 36 held out, mean error 1.81 to 1.66 and a 7+ right 67.2% of
      the time against 57.6%; the order unchanged; the cap never wrong on it.
    - **2026-11-17: version 3** (owner: "lets do the missing credential checks"; CHANGELOG): the credentials the
      third set found missing, but an Ausbildung's trade and a register named by no name. 11 of 1,138 pairs newly
      capped, all labelled 2 to 4. A fourth held-out set would read it fairly; for the order, more labels than
      the word-level signals have had.
    - **2026-12-16: measured against a complaint, nothing live changed** (owner: jobs in another country
      "score really low", and jobs a person's About you, CV or letter fit get "a poor score"; CHANGELOG). The
      score reads words, so a posting in a language the documents are not in loses both things it reads: a
      person's translated twin sees 20 of 113 good fits at 7+ where the person sees 50. Measured on the 63,
      on twins and once on a fourth held-out set of 12: an occupation signal through ESCO (the EU's
      occupations, named in 28 languages; a table, no model) takes the twin from 26 to 47 and costs nothing
      measured in a person's own language; word tables counted again, a capitals fix and My search's
      languages change next to nothing; ESCO's skills found in the text make it worse. A letter and About
      you are read today and add +0.022 to rank agreement.
      **Waiting for the owner.** (1) *Ship the occupation signal?* One version of `libs/fit` (every posting
      read again, about 2.1 million in production): a posting keeps the occupations its title names, a
      person those their documents name with the ones near each, and the score reads both where the page is
      read, as it reads the title today; the ESCO table (24 MB as fetched, a few MB cut to what is read)
      goes in `libs/fit` with its source named; with the capitals fix and My search's languages, refitted
      on all 75 people and the twins, with tests. (2) *An embedder beside it?* Measured the same day
      (`intfloat/multilingual-e5-small`, run here): it orders a person's jobs better than anything else
      tried (the 63: +0.03 rank agreement; the fourth set: 0.612 to 0.689), by the title against their role
      lines; it does not help across languages, and takes back part of the occupation signal's gain there.
      It costs a model in memory where texts are read, a vector a posting (0.8 to 3.2 GB), and a way to
      compare vectors where the page is read that MongoDB as we run it may not have. A second step, if at
      all: the owner's. (3) *The command
      that counts the word tables* reads text where it no longer is: fix it or delete it. (4) *Production's
      count of postings with no score*: `db.corpus.countDocuments({described_at: {$ne: null}, fit_version:
      {$ne: 4}})`.
    - **2026-12-16, evening: the simple way, measured** (owner: "simple even to deliver and for us to host
      and deploy"; CHANGELOG). Nothing about a posting changes, nothing is hosted: only what a person's
      profile holds. Most misses in one language are the same job under another name (66 of 100), so the two
      complaints are one. **Rules only** (the words they typed in My search, its languages, and ESCO's names
      for their occupations in the languages their documents are not in): a translated twin from 20 of 113
      to 66, the person 50 to 67; the held-out 12 from 0.612 to 0.674. **A list written for them once** (the
      jobs to search for on their behalf, in each language, and the words those adverts use), read into the
      same profile: the 63 from 0.642 to 0.688 and the average miss 1.62 to 1.40; twin and person 74 and 79
      of 113; the held-out 12 to 0.684, miss 1.87 to 1.67. This replaces the afternoon's (1) and (2).
      **Waiting for the owner.** (5) *Build the rules-only reading?* `libs.fit.person` given My search's
      words and languages and the ESCO names; `VERSION` told apart for profiles so no posting is read again;
      weights fitted again; tests. (6) *The written list is an AI call*, one a person when their documents
      or My search change, on their own account, where §0 says AI only writes documents and item 52 says
      never a prompt call: the owner's yes or no. On a yes it is a prompt (§3a, §3c): several runs, both
      writers, the gates that apply, and people with no account linked keep (5). (7) What is left after
      either is in the posting (a requirement, a level, other work under the same title): the next reading
      there, in one version.
    - **2026-12-16, night: a second reading of the top** (owner: "can we make this more accurate?";
      CHANGELOG). What is left after the list is how good a matching job is (its level, how near the work),
      and rules for it measured nothing. What the large boards do measured a great deal: the cheap score
      ranks, then a small model reads the person against each of the top postings with a short rubric, one
      call for about 18. On the held-out 12 the miss falls from 1.87 (1.67 with the list) to 0.62, three or
      more points off from 48 pairs to 1, rank agreement 0.61 to 0.92; read only where the list shows 4 or
      more: 0.87 and 0.86. About 9,900 tokens in and 950 out a call.
      **Waiting for the owner.** (8) *Allow it?* One or two calls a person a day on their own account,
      against §0 and this item's "never a prompt call"; people with no account keep the list's score. On a
      yes: which jobs are read (a cut, a number a day), whether the one-line reason is shown, and the
      wording worked as a prompt (§3a, §3c: both writers, several runs, a person reading a sample of them
      beside the models).
    - **2026-12-16, late night: without any AI** (owner: "lets not run to AI straight away ... there must
      be a deterministic process"; CHANGELOG). No method without a model was found, in research or on the
      bench, that reads as the second reading does; the boards that have a reader's accuracy with no
      language model at the moment of showing taught a small fixed model from one offline (LinkedIn, Malt).
      What was found is that the score reads every language by English rules: rank agreement 0.73 for
      people writing in English, 0.51 for the rest. One rule for every word (today's ending cut, then its
      first five letters) takes the rest to 0.60 and all 63 from 0.652 to 0.689; held-out 0.61 to 0.70,
      the miss 1.87 to 1.56, with no AI anywhere. Title alternatives, level words and a level ceiling:
      nothing.
      **Waiting for the owner.** (9) *Build the no-AI score?* The evening's rules-only profile (5) and the
      five-letter reading together: `libs.fit.text.words`, `common.json` counted again under it (`python -m
      libs.fit common` must work first), one `VERSION` bump (every posting read again, about 2.1M), weights
      fitted again, a test of what it does. (10) *The CV reader reads English CVs only*
      (`libs.documents.read`: no job, years or skill found for any of the 22 people writing in another
      language), and it also feeds suggestions, onboarding and what a CV is built from: teach it the
      headings, months and "present" of the site's languages? It changes what the CV writer is given, so
      it goes through §3b. (11) *A small model taught offline* is the one known way to a reader's accuracy
      with no AI call when a job is shown: tens of thousands of pairs read once by a model on made-up
      people, a model file of some tens of megabytes run on the server, two packages. Not measured here;
      wanted, or is 0.70 with rules enough for now? (8) stays answered no for now.
    - **2026-12-16, later still: a small model of our own** (owner: "is there a way to train a local modal
      or to host one ... small and accurate for us, otherwise we need another idea"; CHANGELOG). Hosting one
      is cheap and none measured is accurate. A ready-made sentence model beside the rules: 0.70 to 0.73
      held-out (the afternoon's). A ready-made model that reads the two texts together, taught nothing:
      +0.006 [−0.010, +0.021], 0.52 alone, 8.6 pairs a second on the laptop. A small model taught from the
      bench's own marks on top of the sentence model (Malt's recipe, 1,440 pairs): 0.67 to 0.71 against
      0.73. The six numbers weighed plainly learn all they can from 16 people; the larger learners climb
      toward them, not past. The other idea, a person's own taps (three saved, three skipped): +0.039
      [+0.012, +0.067] on what they have not tapped.
      **Waiting for the owner.** (11) is answered by the bench: not at this size, and (9) stays the thing
      to build. (12) *The model itself taught* (PyTorch to install; marks by the ten thousand, each read
      once by an AI) and (13) *a small language model on our own machine* reading a person's top jobs in
      the background (a program and a 1 to 3 GB file to install; many seconds a pair without a graphics
      card): neither measured, both need the owner's yes to install. Wanted measured, or left? (14) *Taps
      in the score*: what a person saved and applied for pulls like jobs up, +0.01 to +0.04 here; a new
      moving part, so later or never?
    - **2026-12-16, night's end: models to download and host** (owner: "lets build the plan that is almost
      as good as with ai, but before lets find models ... we can download it and host it ... very fast";
      CHANGELOG). Nine found on the model hub, seven measured, none installed as a package. One earns its
      place: a sentence model for job titles (JobBERT-v3, MIT, 1.1 GB, 64 titles a second), which with the
      rules takes the 63 from 0.689 to 0.719 and the held-out 12 from 0.698 to 0.749 reading only titles.
      Small rerankers reading each pair add on the held-out 12 (0.81 with two) and nothing on the 63
      (0.73); Qwen3-Reranker told what a match is: no better, 5.6 s a pair; a 0.8-billion language model
      with the rubric: worse than the rules. Nothing reaches the second reading (0.86 to 0.92).
      **Waiting for the owner.** (15) *Build to which step?* (a) the rules of (9); (b) the rules and the
      title model: `onnxruntime` and `tokenizers` to install where postings are stored and profiles made,
      a title's vector kept, every title read once, the signal worked into `fit.expression` and timed;
      (c) rerankers reading each person's top jobs in the background as well: a worker more, for a gain
      the 63 do not show. (16) (12) still stands: these same small models taught on read pairs is the one
      road left toward the second reading, and it needs PyTorch.
    - **2026-12-17, morning: larger models, and the title model made simpler** (owner: "getting a better
      model ... perhaps its a bit more space in terms of model but it might be much better for us, just
      need to test it"; CHANGELOG). Size is what moves it: a 4-billion language model on the laptop, given
      the rubric, ranks the held-out 12 at 0.868 alone (the rules and the title model 0.754; an AI's second
      reading 0.86 to 0.92), off by 1.01 against 1.36, at 34 s a pair and 3.8 GB of memory. Not read on the
      seen people, where every reader so far ranks 0.05 to 0.19 lower. Smaller things did not move: two
      larger rerankers (+0.001), Qwen3-Reranker on 20 seen people (+0.019 [−0.022, +0.064]), a larger
      sentence model (about the title model alone), a list written for each person (+0.008), the posting's
      lines (+0.01). The title model's likeness taken as it is, not against each person's usual: the same
      order, marks truer (off by 1.41 to 1.31; another language 1.60 to 1.32), twins 61 and 65 to 72 and 77
      of 113, and no per-person statistics to keep; one number a posting (its nearest of 16,384 reference
      titles) holds all of it. Against the site today, the rules with it: the 63 0.636 to 0.709, another
      language 0.504 to 0.629, the held-out 12 0.612 to 0.754, off by 1.58 to 1.31 and 1.87 to 1.37.
      **Waiting for the owner.** (15) stands, and (b) is now simpler than written there: likeness as it
      is, one number a posting, the model only where postings are stored and profiles made. (17) *Read
      the 4B model on 20 seen people?* 367 pairs, 3.5 hours of the laptop on mains: the run that says
      whether 0.87 holds. (18) *If it holds, is a reader of our own wanted?* It is an AI given a prompt,
      half a minute a pair, 4 GB on the server, for each person's highest jobs in the background: outside
      this item's rule as it stands ("extremely fast; never an AI prompt call"), so the rule is the
      owner's to keep or change, and its wording would go through §3a.
    - **2026-12-17, the owner's scale** ("about 2mill - 2.5mill jobs in corpus at all times ... users are
      only going to be increasing ... 150k jobs per day on worse case scenario ... scored against each user
      fast, as the jobs come in and appear, latest jobs first ... a simple light solution in terms of
      computing"; of the 4B reader: "I dont know if running the 4B model will help for now if its slow").
      This is the requirement from now: nothing that reads a person and a posting together, since its work
      is postings times people. So (17) and (18) are answered: the 4B reader is not a part of the site and
      its confirming run is not wanted for that. The title model as one number a posting meets it, timed
      on the laptop: 150,000 postings a day are 39 minutes of the title model and 4 of finding each one's
      reference title, whatever the number of people; a person's table 6 ms when their profile changes;
      the lookup under a microsecond a posting in the query (CHANGELOG, the same entry).
      **Waiting for the owner.** (15)(b) is the thing to build and still needs the yes: `onnxruntime` and
      `tokenizers` where postings are stored and profiles made. (19) *More accuracy in the same light
      shape* is a small model taught on marked pairs (the research's road; nothing to download does it):
      PyTorch on the laptop only, and pairs by the ten thousand to mark. Wanted tried, or left?
    - **2026-12-17, midday: by language** (the owner, before a yes to (15)(b): "I'd be happy with this if
      we would be able to solve the language barrier across jobs ... for all languages in europe"). Measured
      (CHANGELOG, the same day). *Documents in one language and jobs in another* the plan carries: a
      translated twin has 77 of 113 good fits shown as one, the person 72, with no bridge 32; the English CV
      searching in Hungary 0.37 to 0.80. *Jobs in the person's own language* it does not serve evenly:
      Hungarian, Italian, Spanish, Polish, Croatian and Portuguese postings show 82% of good fits as one
      (English 75%), German, Dutch and Swedish 46%, a point too low, in the right order. The title model on
      ESCO's names in 26 languages: within ten points of English in most, weak in the Nordic languages,
      Polish and Estonian, nothing in Icelandic, Irish and Maltese. Giving the title model ESCO's names
      added nothing on the bench and is not adopted. A defect in the bench's reading of ESCO's names
      (a seventh of the Croatian, Slovak and Slovenian ones cut at a slash) is fixed.
      (20) *The level in German, Dutch and Swedish*: answered in the second part, below.
    - **2026-12-17, second part: every European language, on made-up pairs** (the owner, on mains: "as
      many languages working crossed as possible ... icelandic, irish, maltese ... at least if jobs are in
      those languages we should get a high match ... working properly between at least those difficult
      languages and english"). Measured (CHANGELOG, the same day; `scripts/cvlab/fit/research/tongues.py`):
      26 languages, 120 of ESCO's occupations each as a person and a posting, three ways round.
      *Across a language, 22 languages*: the site today shows a person their own job first of 120 for 8%,
      as 1.3 of 10; the plan for 92% from English and 90% into English, as 8.0 and 7.5.
      **(15)(b), if it is built, holds four rules more**, each measured, none a model or a call:
      (i) *Icelandic, Irish and Maltese told by their letters and words*: the language reader has none of
      the three (0 of 150 texts each); the rule 144 to 149 of 150, and none of 7,089 other texts taken for
      one. (ii) *A word table for every language*, from ESCO's descriptions where the corpus has too few
      postings: the wrong jobs shown 7+ in a person's own language, Bulgarian 6.7% to 1.7%, Greek 7.6% to
      1.9%, Maltese 38% to 7%. (iii) *A CV line that is word for word a job name of ESCO's is a role line*:
      the reader's job nouns are of eight languages, so a Bulgarian, Finnish or Swedish CV gives none; a
      Bulgarian CV against English postings 5.9 to 7.7, Swedish 7.0 to 8.2; on real CVs it adds one line to
      90 people in the eight languages and a role line to both people who had none. (iv) *For the three
      only, the title model reads a title as the English name of the job it names* (it was never taught
      them): a crossed pair first for 78 to 97%, shown 7.5 to 9.0, from 47 to 90% and 4.3 to 6.7.
      *Not adopted*: (iv) for every language, worse on real postings (a twin's good fits 77 to 72 of 113).
      *(20), the level in German, Dutch and Swedish*: neither way without marks puts it right (a compound
      as its parts 22 to 27 of 48 and it costs the twins; each signal against the language's usual rights
      Dutch, not German or Swedish, and costs six other languages 55 to 41 of 67). On the made-up pairs the
      three are shown as English is, so it is not how they are read. Over half of the gap is who the eight
      people are: a third of their good fits are jobs under another title than theirs (12% in English),
      and those are shown about 4 in every language.
      *Limits*: a made-up pair is ESCO's wording on both sides. No real Icelandic, Irish or Maltese posting
      has been through any of it (the local copy has under ten of each). For the sixteen languages with no
      made-up person this says what works and what breaks, not how accurate the score is.
      **Waiting for the owner.** (15)(b) still needs the yes, now with (i) to (iv) in it. (21) *People in
      the languages the bench has none of*: fourteen EU languages have no figure from a real posting.
      French and Czech can be done from the local copy (1,084 and 737 postings); the other twelve have
      under fifty each and need about two hundred a language read from production (read-only). Each
      language needs two or three made-up people and their pairs marked by agents on the owner's plan.
      Wanted before the build, after it, or for the largest countries only? And more German, Dutch and
      Swedish people (the local copy has 6,357, 256 and 3,220 postings of them) are what would tell the
      language from the eight people there. (22) *A job under another title than theirs*, the second
      complaint this item began with ("jobs that he has a knack for ... he has been given a poor score"):
      of the readers' good fits whose title holds little of the person's words, 4 of 25 are shown 7+ in
      English, 2 of 16 in German, Dutch and Swedish, none of 5 in the other six languages. The plan does
      not reach it, and no earlier candidate was read by this split. The next thing to research, in the
      light shape (nothing that reads a person and a posting together): wanted before the build, or after?
    - **2026-12-17, third part: a job under another title, and more languages, before the build** (the
      owner: "research jobs under another title first, testing of more languages, before the build ...
      maybe russian, ukrainian and so on ... also belarus ... we are not pulling jobs from there yet, but
      we will and we need scoring to be very accurate there as well"). Calls (22) and (21) answered that
      way; measured the same day (CHANGELOG, "third part"). Nothing built.
      *(22), a job under another title*: 53 of the readers' 359 good fits (637 of the 1,341 marked pairs
      have a title that holds little of the person's words). The site shows 8 of the 53 as 7 or more, the
      plan 11. Every signal measured so far puts these good fits above the poor ones (0.84 for the text
      or the title model, 0.92 together with five more) and none tells them from the middling ones (0.64
      to 0.67, a small reading model included), so they come above what does not fit and are shown 4 to 5.
      A second set of weights for them shows 22 of 53 and 24 middling and 6 poor ones with them, and the
      order of the rest gets worse; every part of a title read (17 of the 53 hold the person's own trade
      behind a comma, a dash or in brackets) gives 14 of 53 with 5 middling and 2 poor; neither is adopted.
      A person's saved jobs as titles of theirs help a little there and the miss everywhere (call 14).
      **Nothing light shows these as fits without showing as many that are not**: what tells them apart
      reads the posting against the person's record, which is call (19) and not a part of the plan.
      *(21), Ukrainian, Russian and Belarusian on made-up pairs.* ESCO 1.2.1 has Ukrainian: an English CV
      finds its own job's Ukrainian posting first of 120 for 82%, shown as 6.9 (the site today 1%, 1.0),
      where Polish stands on the same occupations. ESCO has no Russian and no Belarusian in any version;
      with Wikidata's names (23% and 11% of the occupations) and the title model, Russian is 79% to 85%,
      shown 6.6 to 7.2. Belarusian is read as Ukrainian or Russian by the language reader (0 of 89 texts)
      and is 75% to 78%, shown 5.1 to 5.7, once it is told by its letter ў.
      *(21), a fifth held-out set*: ten made-up people, two each with documents in French, Czech,
      Ukrainian, Russian and Belarusian, the last six living in Czechia, Poland or Germany; 212 real
      postings in French, Czech, Polish, German and English, each pair read once. Of their 82 good fits
      the site today shows 15 as 7 or more and 49 as 4 or less; the plan 55 and 14; with the three rules
      below 58 and 10; no poor fit of 65 as 7 (the site: 2). Rank agreement 0.37, 0.72, 0.74; off by 3.0,
      1.5, 1.4. Good fits shown 7 or more, by the language of their documents: Ukrainian 4, 14, 15 of 22;
      Russian 2, 12, 13 of 17; Belarusian 0, 13, 14 of 16; Czech 4, 11, 11 of 20; French 5 of 7
      throughout (one person's; the local copy has few French accounting jobs). The site today marks
      every pair of five of the six down for the posting's language, 108 of 108: a languages line in
      Ukrainian, Russian or Belarusian is not read. The plan's "My search's languages as spoken" rights
      it, and is its largest single part for anyone who writes outside the eight languages.
      **(15)(b), if it is built, holds four rules more**, none a model or a call: (v) *Belarusian told
      by its letter*, ў twice (84 of 93 texts, none of 6,272 Russian, Ukrainian and Bulgarian ones).
      (vi) *The table of job names with ESCO's Ukrainian and Wikidata's Russian and Belarusian.*
      (vii) *A CV line that begins with a job name of ESCO's in the text's own language is a role line*,
      in place of (iii): it finds a French accountant's ("comptable" is not among the reader's job
      nouns), nothing worse anywhere, every interval touching nothing. (viii) *A trade certificate named
      in the person's own language is held*: German postings that ask for a completed apprenticeship hold
      a Russian-speaking electrician at 4 on 10 of 22 postings, four of them the reader's good fits;
      counted as held, all 8 of their good fits are shown 7 or more (Russian 13 to 17 of 17, the ten 58 to
      62 of 82). One person: the words to count are not written, and it needs more people first.
      A number of (iii) in the second part was computed on the wrong texts and is corrected in the
      CHANGELOG entry; its reading stands (harmless, no gain on people with whole documents).
      *Still shown low*: jobs under another title in every language (five of the ten good fits left at 4
      or less); Czech good fits a point or two low in the right order (6.3 for the readers' 8.6), as
      German, Dutch and Swedish; a posting that asks for English marks a French accountant down on seven
      postings, six of which the reader marked 6 to 8.
      *Limits*: the ten are made up and no native speaker checked their Ukrainian, Russian or Belarusian;
      one reading a pair; no posting in those three languages has been through any of it (their documents
      against the postings of where they live is the half that can be tested today); French is seven
      good fits.
      **Waiting for the owner.** (15)(b) still needs the yes (`onnxruntime` and `tokenizers` where
      postings are stored and profiles made), now with (i) to (viii) in it. (14) *Saved jobs as titles of
      theirs*, in the build or after it? (19) *A small model taught on marked pairs*, the one road
      measured that could reach a job under another title: tried, or left? (21) *What is still
      untested*: the twelve EU languages the local copy has under fifty postings of need about two
      hundred postings each read from production, read-only: wanted? And a posting in Ukrainian, Russian
      or Belarusian is not in the corpus until those countries are read.
    - **2026-12-17, fourth part: eleven more EU languages on real postings, then the build** (the owner:
      "test the twelve remaining languages first or any other language that needs more confirmation, then
      start the build"). Call (21) answered and (15)(b) given its yes; measured the same day (CHANGELOG,
      "fourth part").
      *A sixth held-out set*: seventeen made-up people writing and searching in Bulgarian, Danish, Greek,
      Estonian, Finnish, French, Lithuanian, Latvian, Romanian, Slovak and Slovenian; 352 pairs on real
      postings read from production (read-only, 2,388 copied to a scratch database on the laptop), each
      read once. Irish and Maltese have no posting in production to test on (0 of the newest 700,000).
      The site today: rank agreement 0.455, off by 2.30, 79 of 112 good fits shown 7 or more and 48 of
      146 poor fits with them (Danish 21 of 24, Greek 12 of 20: it has a word table for eight languages,
      so in any other every common word reads as a rare one shared). The rules alone: 0.673, 1.82, 91 and
      19. The rules and the title model: 0.758, 1.42, 90 and 5. The same configuration on the fifth set:
      0.741, 1.41, 59 of 82 and no poor fit; on the 63, the fourth set and their languages nothing worse
      than the plan beyond its interval.
      *What the rules cost*: the word table for every language (ii) takes the level down for a whole
      language, so good fits shown 7 or more fall 102 to 91 of 112 (Lithuanian 16 to 10 of 16) as poor
      fits shown 7 or more fall 11 to 5 and the miss 1.71 to 1.42; the order does not change. Kept.
      *Not reached, found here*: a qualification asked for in these languages is not read (the readers
      named one on 43 pairs, the ceiling held none; 5 are shown 7 or more), nor a language asked for (11
      pairs, 3 shown 7 or more): both lists are in the words of eight languages. Slovak, one person with
      three good fits, is the one language where the plan is not above the site (0.58 against 0.67).
      *Limits*: made-up people, no native check, one reading a pair, one or two people a language, three
      quarters of the postings LinkedIn's; German, Dutch, Swedish and Czech were given no more people.
      **The build, begun the same day** (CHANGELOG, "the build"): in two steps, since the first needs no
      package and no model. *Step one, the rules*: five letters a word, My search's words as titles of
      theirs and its languages as spoken, ESCO's names of their jobs in the languages they search in and
      do not write in, and rules (i), (ii), (v), (vi) and (vii). *Step two, the title model*: needs
      `onnxruntime` and `tokenizers`, a 1.1 GB file on the server, and a place to run where it fits (every
      container's memory ceiling is 1 GB or under today).
      **Step one built, the same evening** (CHANGELOG, "evening"; committed 190fc78): `libs/fit` at
      `VERSION` 5, with the bench of record fitted on the 75 people built on and judged on the 27 held
      out (`scripts/cvlab/fit/model.py held`): rank agreement 0.422 to 0.670, off by 2.56 to 1.73, good
      fits shown 7 or more 94 to 134 of 194, poor fits shown 7 or more 50 to 16 of 211. Worse in one
      place: on the first 63 people poor fits shown 7 or more go 10 to 15 of 496. The deploy makes every
      posting be read again, days at 90 s a harvest pass; until its turn a card shows no score.
      **Step two built, the same night** (CHANGELOG, "night"; committed, not pushed): the title model in
      the describer alone (the owner's yes to (25), 2026-12-17), its ceiling 2,500 MB, the model's files in
      its image at a pinned commit; a posting keeps the place of the closest of 16,384 reference titles, a
      person a byte for each, and a pair the model has read both of is scored by five signals, any other by
      step one's four. On the 27 held out: rank agreement 0.670 to 0.751, off by 1.73 to 1.48, poor fits
      shown 7 or more 16 to 4 of 211; good fits shown 7 or more did not move (134 to 133 of 194). Paired by
      person, +0.080 ± 0.016, better for 24 of 27. The image was not built on the laptop (no Docker access).
      (28) and (29) answered 2026-12-18: the legal pages reworded as the owner chose (`LEGAL_VERSION`
      2026-12-18), and the describer given a second processor, so the model's one thread and the reading
      of texts each have one (CHANGELOG 2026-12-18). Whether people are emailed of the new version (Terms
      19.1) is still the owner's. Checked end to end the same day with the real model (CHANGELOG
      2026-12-18): it works as built, and good fits across languages still show about 1.25 below the
      readers. (30) answered the same day: the texts' likeness across languages first. **Measured**
      (`scripts/cvlab/out/fit/work/2026-12-18-across/`, not in the repository): for good fits it reads
      0.10 to 0.11 across languages and 0.18 to 0.20 within one, while the title signals read the same.
      The research's second title-model signal had already measured nothing (+0.003). Chosen on the 75 by
      leaving one out, then judged on the 27: weighing the likeness apart across languages, with or without
      a constant, makes it worse (good fits' bias -1.25 to -1.81), because the 75's cross-language pairs are
      mostly poor fits (21 good, 70 poor) and the 27's mostly good (57, 33). ESCO's description and
      essential skills of their own occupations, in each language they speak and do not write in, added to
      their word profile at half weight: across languages good fits' bias -1.25 to -0.89, shown 7+ 41 to
      44 of 57, poor ones 0 of 33 still; in one language nothing moved (92 of 137, 4 of 178); order paired
      by person -0.001 ± 0.002. About a third of the gap, on seven people. Their own skills from ESCO
      (`research/skills.py`) added nothing on the 75 and were not judged. (31) answered the same day ("yes build the
      bridge"): built (CHANGELOG 2026-12-18), matching the measurement to within one pair: across languages
      good fits' bias -0.86, shown 7+ 44 of 57. Every profile is made again on its next use
      (`PROFILE_VERSION`) and no posting is read again. **Waiting for the owner.** (32) *More pairs across
      languages to fit and judge on*: the 75 hold 24 good ones, too few for any weight to learn the case.
      (33) *ESCO's credit line*: ESCO's terms ask a service that uses it to publish "This service uses the
      ESCO classification of the European Commission." (esco.ec.europa.eu, About ESCO, FAQ), and a changed
      version to be marked as one. Nothing on the site said so, since step one (190fc78). Answered the same day
      ("add the ESCO line to the legals, no footer mention is necessary"): the Data Use Policy 3.2
      (CHANGELOG 2026-12-18). (34) *Jobs read into a CV that
      it does not name*: an English mechanical engineer's CV gave "paper engineer" (weight 1) and, with "pump
      housings" in a line, "housing manager" (0.6) (`occupations.held`). Their ESCO words now join the
      profile at those weights too. Not measured.
      (26) *The re-read at the deploy*: deployed 2026-12-18 with no run by hand, so it goes on in the
      harvest's 90 s slots, newest first, for days, and a job not read again shows no score: the owner's 7+
      count fell from 300-500 to 86. Each batch read every posting already read again before it, fixed the
      same day (CHANGELOG 2026-12-18). The run by hand, about six hours of one core, is now one pass:
      `deploy/compose.sh run -d --rm --entrypoint python harvester -c "from time import monotonic; from
      libs.db import database; from libs import fit; print(fit.catch_up(database(), deadline=monotonic() +
      8 * 3600))"`. Whether to run it is the owner's. Step two reads no posting
      again: it gives each a number from its title, newest first, and until then scores it by the four
      signals. (27) *The scripts that fetched ESCO's tables* are with the research's
      work files, outside the repository: bring them in? (23) *Credentials and languages asked for, in the other languages*: the
      two lists widened to every EU language, from ESCO's and official registers' wording, measured on
      the sixth set's 54 blocker pairs: wanted next? (24) *The word tables counted on production's
      corpus* (2.1 million postings read once, read-only) in place of the laptop's copy and ESCO's
      descriptions: a truer level for every language, measured before it is kept: wanted? (14), (19)
      stand as written.

53. **The cover letter prompt** (owner, 2026-11-15, night: "some research on the company might need to be
    done too… motivation and so on, for it to be a great cover letter").
    - **Where the live prompt stands**: 18 letters on Haiku 5.5, none sent back, 24 s and 5,200 tokens out
      each; the outside letter checker 72 of 100 over the nine it read (63 to 78), its keyword mark 25 to 60.
    - **Needed before a wording is tried.** (1) *A reviewer for letters.* The bench's reviewer reads CVs;
      a letter needs its own questions (is the opening about this company and this job; is the motivation
      the person's; does each claim stand in their documents; would the reader go on to the CV). A bench
      prompt, shown to the owner before it judges anything. (2) *Only four of the panel's 11 uploaded a
      letter of their own*, so "sounds like them" can be judged for four.
    - **Where company facts come from: the owner's choice.** Today the prompt allows only what the posting
      says, so that nothing about a company is made up. (a) *The posting and the person* (recommended
      first): one optional line asked when a letter is made, "Why this company?", kept with their About;
      motivation is theirs to give and costs no call. (b) *The company's own page*, read once by the
      server when a letter is first made for that company and kept: a new hop, slower, wrong when a name
      is two companies', and never past a bot wall. (c) *The AI's own web search*: works on an API key
      only, not on a sign-in as we run it; slower and dearer; needs every company fact to carry where it
      came from. Each would be measured against the live wording on the same postings before it is used.
    - **2026-11-16, the owner: go ahead.** "Why this company?" as proposed; and research: "look at the
      company site, search it thoroughly, linkedin and other trustable sources, which do not need citing in
      the cover letter", everything used being positive and "something the writer of the cover letter wants
      in the company or the job".
    - **Measured that day** (CHANGELOG): what is stored never leads to a company's own site (8% of jobs
      have an application address, all of them applicant-tracking hosts). LinkedIn's public company page,
      linked from the job's page, read for 2 of 4 companies at the first try (about text, industry, size,
      headquarters, website) and was refused or lost for the other two.
    - **Design, to build next.** A `companies` collection, one row a company, nobody's name in it: its
      LinkedIn page's about text and facts, its website, the text of that site's front and about pages,
      when it was read, how often it was refused. Read by rules through the reader a pasted link uses (so
      never into a private network, never past a bot wall, LinkedIn through the site's proxy inside its
      budget), the first time somebody makes a letter for that company, shown as a step ("Reading about
      Screwfix…"), given a few seconds and never waited on: a letter is written from the posting alone
      when it is not back, and the next one has it. The prompt gets it in a slot of its own with the
      person's "Why this company?" line, and is told to take from it one or two true things this person
      would want, said as their reason, with no source named and nothing unkind. That wording is a bench
      variant first, measured against the live letter on the same 18 postings, with a reviewer for letters
      shown to the owner before it judges (CLAUDE.md §3a).
    - **The owner's to answer.** (1) *"Search it thoroughly" needs a search service*: the site has none.
      A search API with a key (Brave's or the like, a few pounds a thousand searches), or none and the
      company's own pages only. (2) *"Why this company?"* asked once a letter in a box that can be left
      empty, before the letter is made: one more tap on the way to a letter. Or asked once in About you,
      as what they look for in an employer, and used for every letter.
    - **2026-11-18, last of all: the measuring checked, every look, the loop, people it was not tuned on**
      (CHANGELOG). Ten faults in the measuring and the looks fixed first, each with a test: Ledger's and
      Kestrel's letterheads read contact-first, Kestrel's spaced capitals split for pdfminer (its CV too), two
      counts of a letter's length, a closing paragraph the docgen worker skipped, a reviewer shown neither the
      subject nor the job's place, a verdict cache that ignored the reviewer, and "names the employer" too
      literal for a board's company field (6 of 8 held-out letters sent back for it wrongly). The reviewer caught
      24 of 24 planted faults and agrees with six blind readers (0.70). **v3** (the opening names the job by the
      posting's title) is the best wording: the title in 17 of 18 letters, ATS checks in every look 99.2 of 100,
      and on 18 postings for 16 people it was not tuned on 96.0 and the title in 16 of 18; the score is not shown
      to differ by any read, and both reads see a small cost in evidence or fit. v4 to v7 not adopted.
    - **Waiting on the owner.** (1) Whether v3 becomes `write_cover.md`. (2) Whether the docgen worker sends back a
      letter without the posting's title (a second call for about 1 letter in 18). (3) The reason for wanting
      this employer stays near 4 of 10 under every wording tried, company facts included: what is left is the
      person's own reason, the "Why this company?" line above, asked or not. (4) No letter ATS figure on the site
      yet: 14 of 18 held-out letters pass all seven checks in all six looks.
    - **2026-11-19: the title roughly, the company as people say it, reasons to join from the posting**
      (CHANGELOG; the owner answered (3) above: the prompt finds two or three reasons, nobody is asked). Corrected
      first, each with a test: the title check reads the title roughly; the letter's address block names the
      company as people say it; a letter naming its employer as its own posting does ("1KOMMA5°", "AMC", "JRS") is
      no longer sent back; a number written as another language writes it ("1 100", "1.100", "3,5") is theirs.
      **v10** (v3; the company as people say it and the title roughly; two or three reasons particular to the
      work there, each tied to the person) is the candidate. On the 16 held-out people: ATS checks in all six
      looks 96.0 → 98.4, all seven in all six looks 13 → 16 of 18, the employer as people say it 4 → 8 of 8,
      sent back 7 → 6 of 18. Six blind readers: +1.8 ± 1.0 of 100, voice +0.39 ± 0.18. The bench's reviewer: level,
      the reason for this employer +0.14 ± 0.16 over 36 pairs. About 10% more output tokens and 2 to 3 s a letter.
      v8 (the naming alone) is sent back least, 1 of 18 held out. v9 (the reasons as first asked) read the
      company's own blurb back: not adopted.
    - **Waiting on the owner (2026-11-19).** (1) v10, v8 or neither as `write_cover.md`. (2) Then GPT on the same
      wording, on the owner's linked ChatGPT sign-in through Codex (`letters-2026-11-19/gpt.sh`); Gemini needs an
      API key. (3) Whether code hands the writer the company's short name (`build._job`), as the address block
      has it: that changes what every CV is written from too, so measure first. (4) Still open from 2026-11-18: a
      send-back for a letter without the posting's title (1 of 18 under v10, on either set).
    - **2026-11-19, later: v10 is live, and GPT measured** (CHANGELOG). The owner: "lets make v10 live and then
      run the gpt tests as well". `write_cover.md` is v10 (`43c12b6c9150`); the old prompt and every draft are in
      `libs/scaffolds/history/`. On the owner's ChatGPT Plus sign-in (Codex answers with gpt-6.2-sol) the same 36
      letters: never sent back (Haiku 2 and 6), honesty about +1 of 10, half the lines that are not theirs, ATS
      checks 100 and 99.2 in all six looks, the score level or better, 10 s faster; the opening weaker on the
      panel. The wording needs nothing for GPT. CVs from the live CV prompt on GPT: the score +2.2 ± 0.9, but
      more said that is not theirs (1.00 a CV against 0.44, "HGV Class 1" for an Irish C+E licence among them).
    - **Waiting on the owner (later the same day).** (1) Whether to try one GPT-only honesty sentence in the CV
      prompt (a prompt change, measured on GPT first). (2) A Gemini API key, for Gemini to be measured. (3) Then,
      as the owner set the order, the layouts and the token cost. Still open: (3) and (4) of the list above.
    - **2026-11-19, evening: which GPT, a reviewer on each platform, and a language read** (CHANGELOG). GPT's
      Sol with Codex's own instructions and tools left out ("lean") writes letters as good as today's by both
      reviewers, Claude's and GPT's own (gpt-6.2-astra), for about half the plan; Terra lean a quarter but weaker
      closes and reasons; Luna out. Every test person has an About you now. Blind native-level reads of the 32
      held-out letters not in English: Claude's (Haiku, and Sonnet too) about 4 to 5 more language errors a letter
      than Sol lean, mostly German and Hungarian; a general language line (draft v11) moved nothing.
    - **Waiting on the owner (evening).** (1) ChatGPT letters on Sol lean: `document_models.codex` set to
      `gpt-6.2-sol` in Admin, lean on for letters; CVs lean are unmeasured. (2) Claude's letters in other
      languages: code fixes the German mechanics, a measured proofreading call, measured language lines in the
      prompt, or leave it; the Hungarian greeting translated from "Dear Hiring Manager" needs a prompt line or a
      greeting set by code. (3) A Gemini API key, and whether the Gemini sign-in leaves Settings.
    - **2026-11-19, night: done on the owner's word** (CHANGELOG): ChatGPT letters are written on Sol, lean (the
      model named in `DEFAULT_DOCUMENT_MODELS`, lean by `build.LEAN`), so (1) above is done; letters are measured
      in English for now (other languages parked, so (2) waits with them); an AI-language check sends a letter
      back (`checks.AI_LANGUAGE`, measured: 1 of 452 bench letters, 17 of 20 AI sentences, 0 of 33 human ones);
      `scripts/cvlab/formulas.py` finds each model's stock phrase; CLAUDE.md §3b lists the gates.
    - **Waiting on the owner (night).** (1) A wording against each model's stock phrase ("what draws me to",
      "I would like to bring that"), measured on Haiku and Sol lean. (2) Haiku at low effort for letters: as good
      by both reviewers, about 30% fewer output tokens with second calls counted, but 8 of 28 sent back and one
      incomplete letter in 29. (3) Whether letters for postings in other languages are written in English for
      now (a `write_cover.md` line). (4) A Gemini API key.
    - **2026-11-20: done on the owner's word.** Every letter in English: `write_cover.md` v12 live
      (`ca6693d975c4`); level on English postings by both reviewers on Haiku and Sol lean, Sol's English letters for
      postings in other languages −4.1 ± 1.1 by Claude's reviewer. Medium effort kept. The bench checks the first
      document a run pays for and runs four calls at a time on a sign-in (CHANGELOG 2026-11-20).
    - **2026-11-20, afternoon: the stock-phrase line (v13) dropped** on the owner's word ("try something
      different"), kept in `libs/scaffolds/history/`.
    - **2026-11-20, evening, the last iteration** (owner: options 2 and 3, tested on people with a weak letter
      and About you of their own): a paragraph over four sentences cut in code, the bench writes only for people
      with a letter of their own (`--overlay`, `scripts/cvlab/panel/letters/`), and v14 measured: worse nowhere,
      better by one reviewer on each model, Haiku cheaper, the reason for this employer unmoved. **Waiting on the
      owner (2026-11-20):** (1) v14 live, yes or no (`scripts/cvlab/out/examples-2026-11-20-v14/` to read);
      (2) a posting's own brand beside the board's company, for the false "does not name" send-backs; (3) a
      Gemini API key.
    - **2026-11-21, the last iteration: v14 live, then v20, two new gates** (CHANGELOG). v14 made live on the
      owner's word ("if v14 is better than v13 then lets make it live"), which answers (1) above; Gemini left out for
      now ("we only need gpt and claude"), which answers (3). A hiring manager's read (`run.py --reviewer hire`) and
      nothing bigger than the record (the two trap developers) are CLAUDE.md §3b gates 9 and 10; the employer check
      accepts a company that writes its name in lower case. **v20 live that evening** ("if better make v20 live"),
      by a rule written before GPT's reads: both hiring managers put it ahead on Haiku (Claude's +4.4 ± 1.4, GPT's
      +3.9 ± 1.7 held out), accuracy up on both models by Claude's, nothing worse by either platform's readers,
      lines not theirs 226 → 142, ATS and AI language as v14, Haiku a third more tokens out. **Waiting:** (1) GPT's
      letter reviewer on v20 and GPT's readers on the trap after the ChatGPT week resets (2026-11-22 18:34 UTC,
      `scripts/cvlab/out/sell-2026-11-21/gpt-now.sh v20`, some 10% of a week; two errors worse takes v20 out);
      (2) for (2) above, the brand: the writer names the employer it wrote to and the check accepts it only as the
      posting writes it (a prompt line); (3) Haiku's "I would like to bring that ... to", Sol's "what draws me to"
      and both models' "the part of ... I enjoy most" on the AI-language list, or not.
    - **2026-11-21, night: Claude models for letters** (CHANGELOG). Against Haiku at medium on v20, by Claude's
      readers: Opus 5.5 the letter reviewer +5.0 ± 1.4*, the hiring manager +2.9 ± 1.5, 20 s a letter against 39,
      $0.063 against $0.004 on a key, 7% of a five-hour window for 14 letters; Sonnet 5.5 more lines not theirs
      (worse); Haiku at high nothing for twice the cost. **Waiting:** GPT's readers on Opus's letters after the
      ChatGPT reset (gate 2, 34 reads, about 4% of a week), then the owner: Opus for letters or not (a letters-only model setting,
      and Opus on people's own Claude plans to check).
    - **2026-11-26: v23 live on unfinished reads; no subject line or company block, the role in bold** (CHANGELOG).
      The owner, on their own letter: too much about themselves and their tools, too little about the job. The
      reviewers were changed first (the needs a letter answers counted by code, runs of detail marked down, a mark
      for wanting the CV and one for answering the posting). v22, the first wording, answered more needs and claimed
      more than the record: not made live by the rule written before it was read. v23 (no joining sentence, the
      proving figure kept) is level on Haiku by Claude's hiring manager and answers more needs on Sol, and is marked
      lower on the three developer postings. Made live on the owner's word ("v23 now"). **Waiting:** (1) the reads
      not run: Claude's letter reviewer on Haiku's v23, its hiring manager on Sol's, and every GPT read of v23
      (about two of ChatGPT's five-hour windows, a read now costing twice what it did); a reader two standard
      errors down on the mark or on accuracy takes v23 out (`history/write_cover.2026-11-26.pre-v23.md` is v20).
      (2) Developer letters on Haiku. (3) A recruiter's posting: the opening is sent back unless it names the
      recruiter as the company. (4) `scripts/cvlab/variants/cover/v20.md` and `v23.md` go once the reads are in.
    - **2026-11-27: tested until a difference could be told from luck** (CHANGELOG). The reads v23 went live
      without are in and it stays. Four single changes and their sum, on 30 pairs to tune on and 27 never tuned on,
      written and read on the bench's own machine's Claude (`--own-claude`): the one that led on the tune pairs (v27,
      +2.8 ± 1.0) was −0.5 ± 1.3 on the others, so no content wording replaces v23. **v32 is live** on the owner's
      word: v23 with one line for a recruiter's posting (the job placed at the recruiter in 12 of 15 letters → 0 of 14
      on Haiku, 3 of 5 → 0 of 5 on Sol; level elsewhere). **Waiting:** (1) v32's reads not run (Claude's letter
      reviewer, GPT's readers), then `variants/cover/v23.md` and `v32.md` go. (2) The model for letters, the only
      lever measured larger than any wording (2026-11-21). (3) Whether wording rounds go on at all: these sets cannot
      see under about a mark.
    - **2026-11-27, evening: a motivation letter** (CHANGELOG). The owner: a letter says why this employer, why
      this work and why them, and the CV carries the proof; the reason may be reasoned out; the close may ask to
      talk; judged by reading a few profiles. Built: what a company says of itself, gathered from its postings and
      kept once a company (`libs/corpus/companies.py`), in a slot of the prompt; **v37 live** on the owner's word,
      read on 8 profiles on both writers (no first draft sent back, ATS 100 in six looks). **Waiting:** (1) A
      company's own site or LinkedIn page as a second source: a search key or the proxy's budget. (2) A measured
      round, if one is wanted, with a reader built for a motivation letter, and the trap.
    - **2026-11-27, night: letters that read as a person wrote them, and the method kept** (CHANGELOG). A
      title's board punctuation is taken out in code (`build.in_a_sentence`); a contraction is no longer sent
      back; v38 to v41 each one step, **v41 live** on the owner's word: read whole on 17 pairs by both writers, six of them people
      it was never changed for (Sol 0 of 17 first drafts sent back, Haiku 3; AI list 0; one page; every fact
      traced). The method is the `prompt-lab` skill and `CLAUDE.md` §3c, with a look in the tree
      (`scripts/cvlab/look.sh`). **Waiting:** (1) Most letters open "I want to…": the opening said each
      person's own way is the next step, if one is wanted. (2) Whether the colons in the prompt's own new
      sentences teach Haiku the colon that is sent back. (3) The reviewers' rubrics rewritten for a motivation
      letter, before the paired bench is used again. (4) A look for the CV (`looks/cv.json`) before the CV
      prompt is worked on this way.
    - **2026-11-28: letters that flow, v48 live** (CHANGELOG). The owner read their v41 letter beside their v37 one
      ("the v37 read much better"). v42 to v48 from v37's structure, judged beside the live wording by a blind
      reader: v48 above v41 in 35 of 38 sets; 0 of 38 first drafts sent back. A colon before a list is a comma
      in code; a letter without its tags is kept. **Waiting:** (1) the faults the last reader still saw (a
      certificate at a paragraph's end, the employer told what it does, "appeals to me because"), if another
      step is wanted. (2) Haiku's cost: about 30% more tokens a letter than v41. (3) The reviewers' rubrics
      rewritten for a motivation letter. (4) A second source of company knowledge. (5) A look for the CV.
    - **2026-11-28, evening: the first and last paragraphs, v57 live** (CHANGELOG). The owner's round after v48:
      an opening that begins with the person and then the job, no label for a recruiter's client, a reason for
      this employer with no figure about it, certificates inside a sentence, and their close (a recap, a request
      to meet, thanks). v49 to v57; a blind reader put v57 first in 29 of 38 sets against v48 (Haiku 11, Sol 18
      of 19); every filter clean on 76 letters. A letter with no close is now sent back in code. **Waiting:**
      (1) Haiku still now and then treats a recruiter as the employer; code could count it, if wanted.
      (2) Haiku's cost: about 10% more tokens a letter than v48, the prompt 4,501 words from 3,496. (3) Sol
      opens "I like…" for most people. (4) The reviewers' rubrics rewritten for a motivation letter. (5) A
      second source of company knowledge. (6) A look for the CV.
    - **2026-11-28, night: company knowledge kept for good and read from the company's own website** (CHANGELOG).
      The owner's design: where a company's postings say nothing of it, the first letter for it asks its own model
      to find the employer's own site (provider's web search), and the note is kept for every letter after. Haiku
      found one for 38 of 58 employers, Sol 11 of 16; recruiters answered with nothing. **Waiting:** (1) letters
      with a looked-up note measured on the bench against letters from the posting alone. (2) Whether to look up
      the companies people apply to most ahead of time, so no first letter waits the ~14 s.
    - **2026-11-30: v58 live, Haiku kept** (CHANGELOG). Sonnet 5.5 was preferred to Haiku in 18 of 19 letters on the
      same prompt (17 s against 42 s, ~7x the API price); the owner kept Haiku. v58 answers a reader's notes (a
      personal reason first, "I'd like" 1.3 to 0.2 a letter, fewer contractions): blind, Haiku 12 of 19 over v57.
      **Waiting:** (1) two Haiku closes in 19 twisted round to avoid "I". (2) Haiku's cost, 11,559 tokens a letter.
      (3) A letters-only model setting, if Sonnet is wanted for letters later: **built 2026-11-30** (a model and
      Claude's effort for CVs and for letters apart, in Admin; CHANGELOG).
    - **2026-12-01: v67 live, letters by Haiku at high effort in one call** (CHANGELOG). v58 said once at half the
      length, the guards put back one round at a time; blind, 25 sets, place 1.80 against v58's 2.24 at high and
      2.2 sentences a letter to rewrite against 3.0, holding on six fresh people. Every filter clean on 25. The
      output cap, the docgen claim (360 s a call) and docgen's stop grace raised for high effort. **Waiting:**
      (1) v67 on ChatGPT (Sol), which runs it unmeasured from today. (2) A letter takes about two minutes at high;
      the thinking grows with each rule, and a trimmed final check measured against it may halve it. (3) The
      faults a reader still finds: the employer told about itself, "At X I would …". (4) Sonnet for letters if Haiku
      cannot get there (Admin → AI models, since f87aaed).

54. **Plans and the landing page: what waits for the owner** (2026-11-16, CHANGELOG).
    - At Stripe, live: a Starter product with a recurring monthly price of £2.99; its id as
      `STRIPE_STARTER_PRICE_ID` on the server; the portal set to switch between the two prices. Until then
      the live site has no Starter plan. (The sandbox has one since 2026-11-16, `price_1UcNvz…`, set on the
      owner's laptop only, and a Starter checkout opened on it.)
    - **What each plan includes: decided, and done** (owner, 2026-11-16, evening: "make sure this remains
      from now on"). Fixed in code (`libs.membership.PLANS`), the switches gone: Free, each job once it is 7
      days old; Starter, once it is 3 days old (`starter_delay_hours`), alerts and match scores; Member, at
      once, CVs and cover letters, a job added by its link and the members' chat. Numbers a month per plan
      (`libs.limits`) were not part of it.
    - 29.99 and 18.99 as crossed-out prices: confirmed by the owner as the plans' prices before the offer
      (2026-11-16). The offer is what Stripe charges, and a subscriber keeps it for as long as they stay.
    - Reviews: the section and 18 stand-ins are built; a stand-in is never shown on the live site. The
      real ones go in `web/src/landing/reviews.ts`, or tell Claude to move them to Admin.
    - **The members' chat**: its link in Admin → Subscriptions → The plans. Until it is there, no card
      promises it and Help shows nothing.
    - **Saved pricing cards**: the lists saved on the live site are no longer read (each card now says what
      its plan gives by itself); a name, button and small print saved there are kept. To have the small
      print of 2026-11-16 ("Card needed. Free to cancel in the trial."), type it on each paid card and save.
    - **Match scores are promised** on Starter's and Member's cards from the commit that fixed the plans, and
      the score and its filter (item 52) are committed with them: they reach the live site in one deploy.
    - **Starter is sold on Upgrade too** (owner, 2026-11-16: "yes we are also selling starter"): a free account
      picks Starter or Member there once Starter has a price at Stripe.
55. **Indeed and HelloWork as sources** (owner, 2026-11-22: "we have permission to use the backend, just like
    linkedin to host the jobs being posted on indeed ... We could do the same with hello work as well"). Looked
    into the same day (CHANGELOG 2026-11-22, night). **Blocked on both, as Hiring Cafe was (items 15, 50):** a
    permission has to reach the site's wall before anything here can read past it. Hiring Cafe gave its
    permission on 2026-11-14 and its wall went on refusing.
    - **Asked of Indeed, one of:** our addresses let through its Cloudflare check (the server's, or the site
      proxy's if Indeed is read through it); a token in a header the check lets through; or credentials for an
      API that reads jobs. Whichever it is should name `/viewjob`, a job's own page: a job is shown here only
      once its text is read, and that page holds the text, disallowed in `robots.txt` to anyone not named. And
      the rate we may read at.
    - **Asked of HelloWork, one of:** a feed of every offer with its text, the best by far (about 47,000 new ids
      a day, and no page read for any of them); or our client let through to `/fr-fr/horizon.xml` and the
      sitemaps under it, with the rate at which we may read job pages (open to everybody in `robots.txt`
      already, but about 500 of 230 KB each a run).
    - **How Indeed is read once it answers**, in the LinkedIn pass's shape (`services/harvester/linkedin.py`):
      every country somebody picked, each on Indeed's site for it (`fr.indeed.com`, `de.indeed.com`, ...), with
      no word, newest first, every job stored, and the text read by a describer as LinkedIn's is. Measured on
      the first day, before anything is built past it: whether `sort=date` holds on a list with no word
      (LinkedIn's `sortBy` does not, 2026-11-13, `linkedin.sweep_places`), how many jobs a country lists in 15
      minutes against how far one list can be read, and what a page holds. `fromage` counts days, so a run
      reads back to the jobs it has already stored rather than to a window.
    - **How HelloWork is read once it answers:** a board in the shared run (`services/harvester/sources`), read
      while somebody has picked France: each new offer's text from the feed, or from its page's JSON-LD, which
      the harvest's text reader already takes (`postings._fetch_board`); the time it went up from `datePosted`.
    - **Not before then:** neither goes on `HARVEST_SOURCES`. That list is the landing page's count of sources,
      the alerts' source picker and Admin's rows, so a board on it that reads nothing is a promise kept by
      nothing (CLAUDE.md §6). A source's window and floor arrive with it, measured
      (`test_every_per_source_setting_names_a_source_the_harvest_reads`).
    - **Meanwhile:** a HelloWork job pasted into Add a job is read whole already (title, company, a place read
      as France, the text). HelloWork's recruiters can send their offers on to Adzuna (its Buddi multiposting),
      whose French list the harvest reads with `ADZUNA_APP_ID` and `ADZUNA_APP_KEY` set; how many arrive that
      way is not measured. The landing page's line that it does not read Indeed (MESSAGING.md §8) stays true.
    - **Other ways in, looked at the same day** (owner: "try something along these lines ... or do research to try
      and find working solutions on github"):
      - *GitHub:* one Indeed reader that works, JobSpy (4,816 stars, pushed 2026-11-20), and it works by sending the
        key built into Indeed's iPhone app and calling itself that app (`jobspy/indeed/constant.py`: `indeed-api-key`,
        `appid=com.indeed.jobsearch; os=ios`). The rest are tutorials, or untouched since 2020 to 2024. Nothing kept
        up reads HelloWork; one small aggregator asks its search page (disallowed) for words.
      - *Scraping on order* (HasData, Apify's Indeed and HelloWork actors, ScrapingBee, Oxylabs): every request we
        send is fetched past the site's check for us. The bypass this item rules out, bought instead of built.
      - *Jobs a vendor has already collected* (Bright Data's Indeed dataset, up to $0.0025 a job with a $250 minimum;
        TheirStack, about $0.04 a job on its smallest plan; JobsPipe): our code would only call their API with our
        key, as the Adzuna adapter does. None says where its Indeed jobs come from, and showing a job board's
        listings here is what the EU's database right can forbid without the board's leave (CJEU C-762/19,
        *CV-Online Latvia v Melons*, 2021). A dataset is a day or more old, not 15 minutes. The owner's call, and
        measured first on a free sample or trial: jobs a day per country, how many are new after dedup, how many
        have their text, how late they arrive, and what each new one costs.
    - *Reverse-engineering an Apify Indeed crawler or the GitHub scrapers* (owner, 2026-11-22): not done. They read
      Indeed by getting past its refusal of automated clients, the bypass this item rules out.
56. **Free sources, read every run** (owner, 2026-11-22: "which sources can we use to get real time jobs in as fast
    as possible every 15 mins, for free?"). Built the same day: Arbeitnow, Remote OK and Sweden's Platsbanken
    (CHANGELOG 2026-11-22, late), then Reed on the owner's key (2026-11-23), then England's Teaching Vacancies and
    Catalonia's Feina Activa (2026-11-23, night). Waiting:
    - **NAV (Norway):** built, and skipped until its token is in server.env (`NAV_API_TOKEN`). The token is asked for
      by email to nav.team.arbeidsplassen@nav.no, with the terms (arbeidsplassen.nav.no/vilkar-api) accepted in
      writing, the company's name, a contact email, a phone number and a contact person.
    - **Germany's employment agency:** no open API, and the unofficial key its GitHub documentation gives answered
      403. Theirs to open.
    - **France Travail:** left out (owner, 2026-11-22); built on the owner's permission, 2026-12-12 (item 71).
    - Out: Remotive (its terms forbid showing its jobs on another job site, and hold them back a day); EURES (only
      its partners may extract).

    **What each source can be asked by time, and how a run every 15 minutes reaches what went up since the last**
    (owner, 2026-11-23). Only four take a time: the rest are read for their window (Admin → Settings, "fresh", any
    hours) by each posting's own time, as deep as the column says. A one-country board is read only while somebody
    has picked its country (`source_config.ONE_COUNTRY`).

    | Source | Time it can be asked for | A run reaches |
    |---|---|---|
    | LinkedIn | seconds (`f_TPR`) | every picked country, back to its last full read; 1,000 a list at most |
    | Platsbanken (SE) | minutes (`published-after`) | back to its last full read, newest first, every page (2,000 at most) |
    | NAV (NO) | seconds (`If-Modified-Since`) | everything changed since its last full read, every page; a withdrawn ad closed |
    | Adzuna | days (`max_days_old`) | 2 countries a run on the free tier, each its newest 50: not all |
    | Reed (UK) | none in its API; its site's list is newest first | its site's list back to its last full read (~27 h deep), its sitemaps after each rebuild |
    | Teaching Vacancies (UK) | none | newest first back to the day of its last full read (a day has no time) |
    | Arbeitnow | none | the whole API every run (30 pages, 10 MB as sent): each site's list is newest first only roughly |
    | Remote OK | none | the whole board |
    | Feina Activa (ES) | none | the whole file every run (7.5 MB), its last 48 h kept (a day has no time) |
    | Himalayas | none | newest first back to its last full read, however many pages |
    | Just Join IT (PL) | none | newest first back to its last full read, however many pages |
    | No Fluff Jobs (PL) | none | newest first by renewal back to its last full read, however many pages |
    | Profession (HU) | sitemaps' `lastmod` | every ad changed since its last full read, from its 23 sitemaps, each new one's page; an edited ad keeps its page's day |
    | Working Nomads | none | the whole list |
    | Jobicy | none | its 100 newest, the most it sends (41 minutes of a burst): said when that is not back far enough |
    | Findwork | none | newest first back to its last full read (not read: no key) |
    | Company boards (10 ATS) | none | every board whole, every run (Admin: "Every company"); Workday's to its window's edge |

    Since 2026-12-01 a list read back to its last full read keeps a mark per board as LinkedIn's places do, a read
    that failed leaves it, and every board is read at once, each batch stored as it is read (CHANGELOG). Adzuna is
    the one that cannot be: its free calls are a few a run. `check_sources.py --complete HOURS` measures every board.

    **2026-11-23, afternoon** (owner: why six sources showed nothing; Jooble and motorsport.com; other suggestions):
    Workday's boards were learned unreadable and The Muse's API is gone (both fixed, CHANGELOG); Teamtailor became a
    tenth company-board system; Jooble (a search word required) and motorsportjobs.com (an AWS WAF challenge) are not
    added. Waiting besides NAV: ReliefWeb's humanitarian jobs, which need an app name it approves on request.

    On the server, from the checkout: which keyed boards have a key, what the last runs said of the six, Workday's
    boards, and one real cycle with an account of each board (`check_sources.py`, right after a timer run, as the run
    holds the harvest's lock):

    ```
    grep -E '^(ADZUNA_APP_ID|ADZUNA_APP_KEY|FINDWORK_API_KEY|REED_API_KEY|NAV_API_TOKEN)=' certificates/server.env | sed -E 's/=.+/= set/; s/=$/= EMPTY/'
    grep -hE "sources enabled|themuse page|source (themuse|workday|workable|adzuna|findwork|reed)" logs/harvester.log | tail -25 | cut -c1-200
    deploy/compose.sh run --rm --entrypoint python harvester -c "from libs.db import database; from libs.db.models import AtsToken; c = database()[AtsToken.COLLECTION]; print('workday boards', c.count_documents({'ats': 'workday'}), 'alive', c.count_documents({'ats': 'workday', 'dead_at': None}), 'bare names', c.count_documents({'ats': 'workday', 'token': {'\$not': {'\$regex': ':'}}}))"
    deploy/compose.sh run --rm -v "$PWD/deploy/scripts:/app/deploy/scripts:ro" --entrypoint python harvester deploy/scripts/check_sources.py
    ```

    Once, after deploying the Workday fix and Teamtailor (a run learns boards from the last 48 hours' postings only):

    ```
    deploy/compose.sh run --rm --entrypoint python harvester -c "
    from libs.db import database
    from libs.db.models import CorpusJob
    from libs.corpus.ats import AtsRepository
    from libs.corpus.ats_urls import tokens_from_urls
    db = database()
    urls = (u for r in db[CorpusJob.COLLECTION].find({}, {'url': 1, 'application_url': 1}) for u in (r.get('url'), r.get('application_url')) if u)
    pairs = [p for p in tokens_from_urls(urls) if p[0] in ('workday', 'teamtailor')]
    print('boards added:', AtsRepository(db).add_tokens(pairs), 'of', len(pairs))"
    ```

    **2026-11-23, night** (owner: each major European country, as many sources as we can, those like LinkedIn
    first, then those with an API). Like LinkedIn, with lots of jobs and open to us: none (item 55). With an API or
    open data: Teaching Vacancies and Feina Activa built, NAV built and waiting for its token. What each other one
    would need:

    - **Czechia, the labour office's open data** (data.mpsv.cz): no rights reserved, about 300 new ads a weekday (59%
      with 200 characters of text), one SPARQL query a run for what was added since a day. Missing: a public page for
      one ad, for "Apply" to open and for a job here to be known by; the ministry's portal shows none we could find.
      Ask data.mpsv.cz which address shows one vacancy (its `portalId`). Its ads also hold a contact person's name,
      email and phone, which would not be stored.
    - **Poland, CBOP / ePraca:** a free API by application: a signed form (a Polish trusted profile or qualified
      e-signature, Polish company numbers), 20 requests a night, the CBOP logo on every offer.
    - **Spain, InfoJobs:** an API with a time filter, but no API terms, and the site's terms forbid reuse without
      permission: ask in writing. **Portugal, ITJobs.pt** (IT jobs only): the same.
    - **Croatia, HZZ:** county RSS feeds with text and no licence stated: ask HZZ. **Net-Empregos (Portugal):** ask
      for a partner feed (its RSS gives 300 characters, and its terms forbid commercial use).
    - North and west, the same day: England's NHS Jobs (an agreement), Find an apprenticeship (a key the owner
      makes), Belgium's VDAB (partners only), Finland and Denmark (applications with national ids), Germany's
      employment agency (its terms forbid automated reading), Austria and Switzerland (their terms forbid it),
      service.bund.de (its text carries the site's menus), Karriere.NRW (no text or link), Choisir le service public
      (its feed answers 404).
    - Not taken: Murcia's employment service (a Radware captcha page); Lanbide (refused connections); stale:
      Lithuania (308 new in November, from 10,187 in August), Castilla y León (last 27 October), Catalonia's Socrata
      copy (2023), Galicia (404), Sicily (2022); no feed of jobs: Estonia, Portugal's IEFP, Romania, Slovenia,
      Slovakia, Hungary's NFSZ, Greece, Italy, Spain's SEPE; Latvia's has no text.

    **2026-12-02** (owner: "go through all the EU countries and analyse how many jobs we are getting in, in the last
    24h ... find new sources ... from those countries and implement them"). New jobs per country on production in a
    day, against Eurostat's vacancies (`jvs_q_nace2`, 2025, a vacancy taken as open about a month): under a third
    of the expected flow in Slovenia (9%), Latvia, Czechia, Slovakia, Croatia, Lithuania, Estonia, Austria, Romania,
    Cyprus, Portugal, Germany (29%), Finland and Italy (32%), LinkedIn 90% or more of each; Sweden (96%, Platsbanken),
    Spain, Hungary and Poland are where a national board is read. Each official source checked again:

    - **Built: Czechia, the labour office** (`uradprace`): the open data above, with the page found, each ad at
      `up.gov.cz/volna-mista-v-cr#/volna-mista-detail/<portalId>`. A file of each day's changes, a day or more late.
    - **Built the same evening** (owner: permission for these, no VAT number or other details given): Germany's
      employment agency (its job search, its documented key, about 20,000 to 30,000 jobs a day: watch server_db's
      size), Croatia's HZZ (county feeds and printed pages), Portugal's Net-Empregos (its feed's own text; its pages
      ask for a sign-in after about seventy). CHANGELOG 2026-12-02 evening.
    - **Slovakia, the ministry's portal:** reachable, not built: no time an ad was made, a sort by change only,
      thousands renewed at once, so each changed ad's page would be read every run (two days did not finish in 13
      minutes). Ask MPSVR for a creation time or a "made since" filter in its search, or an export.
    - **Slovenia, ZRSZ:** a key of our own (kontaktni.center@ess.gov.si); the one in its site's script is not ours.
    - **Austria, AMS:** its job room reads through its web app's own key; a key or an export of our own.
    - **Finland, Työmarkkinatori:** needs a VAT number and fixed addresses: the owner will not give them.
    - **Romania, ANOFM:** its ads carry no text. **Portugal, IEFP:** no employer, no dates. **Belgium, Le Forem:** no
      text, left out by the owner (2026-12-02). VDAB: an agreement.
    - Nothing to ask for: Bulgaria (a captcha; data.egov.bg refused us, worth trying from the server), Cyprus (a
      sign-in), Italy (SPID), Lithuania (a week behind, no ad page), Latvia (built since, 2026-12-30: item 76), Estonia
      (no feed), Linz's 25 city jobs (CC BY, too few for a board).

    Once, after deploying (a run reads only its window), the week's jobs: Admin → Settings, for one run, Teaching
    Vacancies fresh 168 h and 20 pages, Feina Activa fresh 168 h; then back to 48 h and 10. For NAV once its token is
    in, 48 h and 8 pages for one run, then back to 2 h and 5: its ads' text is read 200 a run, newest first, so a
    longer catch-up only waits longer.

    **2026-11-23, midnight** (owner: "find the jobs per country, and all of it always" with no keywords, then "do
    all of them ... parallel work or async runs"). Google's `site:` searches and Handshake are not open to us
    (CHANGELOG). Every company board Common Crawl's latest crawl lists, 14,294 against the laptop's 626, is added by
    the seed, and a run gives the company boards half its time, the boards asked longest ago first. After deploying:

    ```
    deploy/compose.sh run --rm seed-ats --common-crawl --dry-run   # what it would add, by ATS, storing nothing
    deploy/compose.sh run --rm seed-ats --common-crawl             # stores them; again after each monthly crawl
    grep -E "polled [0-9]+ companies|left for the next run" logs/harvester.log | tail -12
    ```

    For the owner:
    - **Names: done** (owner, 2026-11-24: "switch the dns"). The harvester, the describer and the seed ask
      1.1.1.1 and 9.9.9.9 (`deploy/compose.yml`, `x-web-names`), 120 boards at once: 10,730 boards in 0.27 to
      0.28 GB, 9,099 reached over two runs against 6,034. If the server cannot reach them, every source fails at
      once and the harvest log says so: remove `dns: *web_names` and set `AT_ONCE` back to 60.
    - **Personio** answers about 2.5 asks a second whatever it is asked (2 at once: 1,852 refused, 465 answered in
      three minutes). Asking it at that pace, rather than refusing most, would be its own small change.
    - **The company boards as a process of their own** (the owner's "async runs"): reading them all the time
      rather than half of each run, in a container with its own memory. Not built: it is another service and
      another clock (CLAUDE.md section 6); the numbers above are what it would be measured against.
    - **Workday's window** is 96 hours, what its reader kept whatever the setting said (168) until now.

57. **Filters on every list, every job's town, and all of Europe in My search** (owner, 2026-11-24: "filtering ...
    not just the jobs page, but the bookmarks, and applied", "narrow down continent, then country and then city",
    "all the languages and countries, in my search so nothing is missed from europe"). Built the same day, not
    committed (CHANGELOG 2026-11-24). For the owner:
    - **LinkedIn, done the same afternoon:** every country tried, eight asked for by a name of their own
      (`linkedin.LINKEDIN_NAMES`). Georgia is asked for as "Tbilisi, Georgia", its capital's area: every name for
      the whole country gave the American state.
    - **The jobs' text out of the jobs collection: built** (2026-11-24 evening, CHANGELOG): a stored job 6,509 bytes
      to 2,735 on the dev copy, the Jobs page level, the deploy moving every text once. The match score's features
      stay in the job (29% of it): the Jobs page works the score out in the database from them, and apart, every
      page would join them in. For the owner, a day after the deploy: how much of server_db's cache the platform
      uses (`db.serverStatus().wiredTiger.cache["bytes currently in the cache"]`), and `SDB_CACHE_GB` (3.5) brought
      down toward it with room to spare, in server_db's own setup.
    - **A streaming JSON parser for the harvester** (`ijson`): a board's answer read as it arrives, about one job
      of each in memory. Not installed: this session was not allowed to add a package.
    - **120 company boards at once rather than 60**: a third faster on the laptop at the same memory, once the
      heaps were capped. Raise it with the resolver of item 56, not before: 60 at once already failed the server's.
    - **Russia and Belarus** are offered, as every country of Europe is. Say if they should not be.
    - **Towns of 5,000 people and more**: 78.7% of the dev copy's jobs have a town, against 47.5% before. Towns of
      1,000 and more would give 79.9% for about twice the memory. Each process that stores postings holds the
      table: 26 MB, where the old one took 4, inside the harvester's 1 GB (item 56 says how little is spare).
    - **Bookmarks' and Applied's filters** are kept while the site is open, not on the account as Jobs' are: a
      search left in Bookmarks would hide bookmarks the next day. Keeping them would be a field each on the user.
    - **The deploy reads every stored posting's place again, once** (`python -m libs.db`): 37,389 of 47,268
      postings changed on a copy of the dev database, in 2.2 s.

58. **Search engines and the site** (owner, 2026-11-25, after the SEO audit in `mahoraga.cc-audit/`: "Lets do all
    changes we need to to up the seo of the site and follow the full audit report and plan"). Built the same day
    (CHANGELOG 2026-11-25). For the owner:
    - **HSTS `includeSubDomains`, from 2026-12-02**: a week after the redirects to `https://mahoraga.cc` went live,
      once nothing under the domain is reached over plain HTTP. One line in `HEADERS` (`services/api/guard.py`).
      `preload` only if wanted: the browsers' list is slow to leave.
    - **After the deploy**: submit `https://mahoraga.cc/sitemap.xml` in Search Console and Bing Webmaster Tools,
      and run Bing's URL Inspection on `/terms`: it should now show the terms, where it had a 404. Read the served
      `/robots.txt` too: Cloudflare may still put its own comment text in front of the site's.
    - **The legal details** (Phase 12, item 1) read "[not filled in yet]" on the live Terms and Privacy, and the
      copies drawn for crawlers repeat whatever those pages say, within 15 minutes of a change.
    - **Whether crawlers may train on the site**: `robots.txt` says nothing either way (`Content-Signal`).

59. **The CV's introduction and the order of its page** (owner, 2026-12-02: "a more powerful introduction
    written for each user"; "experience and projects should come first"; "great titles, ats title check should
    pass, repetition should not occure ... we need to remain on one page"; 2026-12-03: "no there's no need to
    write an applying for line ... we can reinforce, but not repeat ... v37 is good, but if we can improve it
    then its even better"). Three rounds, in CHANGELOG 2026-12-02 (evening, night) and 2026-12-03. Settled by
    the owner: Experience first; a title line; no job named that is not theirs and no reference line; a point
    made once and backed where there is more to say; one page.
    **Done 2026-12-03** (owner: "yes make v45 live, count the seven checks"): v45 is `libs/prompts/write_cv.md`
    (`7a987d8e5d3b`), v12 kept in history; a CV is one page in code (`build.MAX_PAGES`); the landing page's ATS
    figure counts the seven checks that do not depend on the person and says 96% (261 of 272; the posting's
    title, counted beside it, is on 17 of 34 CVs). Committed, not pushed: it reaches the site with the owner's
    push. From here only Haiku is tuned (owner, the same day: "for now we only need haiku optimization").
    For the owner:
    - **The bench's dates check, a yes or no.** It reads a licence's "Valid until 07.02.2029" as a job's dates,
      which fails one driver's CV in all eight looks. Reading jobs and courses only, as the check describes
      itself, the figure is 269 of 272 and the page says 99%. Recommended, and left alone because it moves a
      public figure.
    - **Affinda's credits have expired**, so no outside parser has read a v45 CV. With credits, the driver's CV
      is the first to send.
    - **Still to mend, if wanted** (Haiku): a school leaver's page (thinner than v12's, the one set v12 won); the
      years in the bold line when the posting asks for more ("4.5 years" against "five"); a broken second
      sentence now and then; first drafts sent back for "my"; German CVs headed in English two times in eight
      (said back by the check, a second call) and their dates left as "04/2021".
    - **Left as found in the code**: the number check's "classes 2 to 6" for their 2 to 6.2.

60. **A CV wording for the GPT models, and every CV in its posting's language** (owner, 2026-12-03, on two CVs
    of their own, Claude's and Sol's: "use this v45 version for claude from now on, and copy the prompt and name
    it gpt and slightly optimize it so it works for gpt sol ... if there's a cheaper model we can get away with
    let me know ... whatever language the job is in ... that's the language we should give the CV ... we can
    translate them"). This ends "only Haiku is tuned" of item 59.
    **Done 2026-12-03, night** (CHANGELOG): `libs/prompts/write_cv_gpt.md` (`74f6520da601`) for a ChatGPT
    sign-in or an OpenAI key, picked by `build.prompt_for`, and kept with each document as its
    `prompt_version`; code names the posting's language to both prompts (`build.posting_language`); Claude's
    wording (`ad44e4913478`) is v45 byte for byte for a posting in the person's own language and says how to
    translate only for another (`build.another_language`, a prompt's `{{#another_language}}` part); four
    checks that read a translation as a fault mended; the ATS figure counted again, still 261 of 272. Sol
    stays the default: Luna is clearly weaker for CVs, Terra passes the filters at half the credits and reads
    a little worse. Committed, not pushed.
    For the owner:
    - **An OpenAI API key writes a CV with Luna by default.** This round found Luna clearly weaker (9 of 20
      first drafts sent back, last of four in 6 of 12 blind sets). Terra or Sol for `cv` in Admin, or leave it:
      it is the key holder's money.
    - **Terra for a ChatGPT sign-in, if a plan's usage matters more than the read**: half of Sol's credits, 1 of
      12 sent back, and a blind reader preferred Sol's CV in 10 of 11 pairs, 9 of them narrowly. A setting in
      Admin. Codex's lean mode for a CV was not tried (the owner's no of 2026-11-21).
    - **Haiku's translated CVs read as translations** (6.2 to 6.8 of 10 by native-level readers; Sol 8.3): a job
      title left in the person's language in two or three of ten, a line in the third person in two. Two
      drafts that mend the titles are in history (l5, l6); both shifted small facts in translation, so neither
      was kept.
    - **Sol's translated CVs take small liberties** (8 in ten CVs by one reader: "SQL" beside a man's
      PostgreSQL, a restaurant called Italian seafood, a sentence about moving into payroll). Nobody has read
      Sol's English CVs against the records that strictly, so it is not known whether translating causes them.
    - **No person who speaks Dutch, German, Hungarian or Polish has read one**, and the rule was read on the
      ten pairs it was written against (`scripts/cvlab/looks/cv-lang.json`). A second set of pairs across
      languages would be the held-out read.
    - A CV is now written in the posting's language even where the person does not say they speak it. It never
      adds that language to the ones they speak.
61. **The CV's introduction without a title line** (owner, 2026-12-03: "a stronger introduction for both claude
    haiku and gpt sol ... a nicely flowing intro ... remove ... any title we have in the intro section"; then, of
    examples: three connected sentences, no "I", one page, "decade of exerience or half a decade").
    **Done 2026-12-03, round five** (CHANGELOG): `libs/prompts/write_cv.md` (`621cd4e9984b`) and
    `libs/prompts/write_cv_gpt.md` (`b5b873b1778a`), each read blind against the wording it replaced (first in 13
    of 18 on Haiku, 11 of 18 on Sol, the owner's own pair on both); the profile check knows "a decade" as ten
    years; the ATS figure counted again, 264 of 272. Committed, not pushed.
    For the owner:
    - **A check sends a CV back for an "I" that is a Roman numeral**: "studia I stopnia" (a Polish first-cycle
      degree) is read as the first person, a second call on that person's plan (`checks._BARE_I`; the excuse
      for "Design Engineer I" needs a capitalised word before it). A small fix with a test: not done, it is a
      production check.
    - **A driver's licence validity dates fail the bench's dates check** in all eight looks, under this wording
      and the last: the 8 of 272 the ATS figure is short by. Narrow the check to jobs and courses, or have code
      set a licence's dates in the form it reads. It moves a public figure, so it is the owner's.
    - **Sol sets the posting's title beside the employer's name** where the employer words the post otherwise
      (9 of 26 CVs; in one it reads as a qualification she does not hold yet: "Early Years Educator at ..."
      for a Nursery Practitioner). One sentence in the GPT wording would say their own title there; it needs
      its own read.
    - **Haiku writes Hungarian and Dutch CVs in the third person** since this round (2 of 2 each). The rule on
      voice for other languages could move into the prompt's part for another language and be tuned there
      without touching an English CV, but a Hungarian CV for a Hungarian posting never gets that part.
    - **The introduction's fact is still said again under its job** (about 15 of 18 CVs a reader ranked first):
      the next thing to work on, and three wordings have failed at it (`references/cv.md`).
    - **`Request.sources` is their documents and the posting**, so a length the posting asks for would pass the
      profile check as theirs. Measured: 0 of 449 kept English CVs did it. Left alone.
    - Not run this round: the two reviewers (§3b gates 2 and 9), a native-level read, more than one sample a
      pair.

62. **The app's frame redrawn, desktop to phone** (owner, 2026-12-03: "a full updated design on the app and inside
    the mobile ... take help and support away from the top as a circle button ... zero tell tales of ai design"; to
    the wireframes' four changes, "yes to all four, build it").
    **Built 2026-12-03, evening** (CHANGELOG): one menu (`web/src/menu.tsx`) as a phone's bar and More under 600px,
    a rail from 600px or under 500px tall, a sidebar from 1024px; Help and support a page; no glow, frost or
    gradient; the device's own font for text. Job and Applied cards unchanged. **2026-12-04**: Back (Android's
    gesture) closes what is open first (`route.ts`'s `useBack`). Committed with it, not pushed.
    For the owner:
    - **Not built from the wireframes**: a thin progress line under the bar while a request waits, grey shapes on
      a first open, an account row and Sign out in More, More rising from the foot. Each is its own small change.
    - **The landing and sign-in pages keep the grid-and-glow backdrop and the frosted bar** (their layout is
      yours, 2026-11-25). Onboarding, the plan page and the upgrade page keep the backdrop too.
    - **The brand kit still says "Inter: everything else"** (`branding/build.py`, its sheet and pictures): the
      package stays for it. Redraw the kit in the new type, or leave it.
    - **The pricing editor's one-line width (204px) was measured in Inter**; it now measures in whatever the
      admin's computer draws, so a line near the limit can pass on one machine and not on another.

63. **Simpler pages** (owner, 2026-12-04: "simplify pages or the work that users have to do ... without having any
    hyperlinks anywhere"; "lets implement your suggestions to make the page simpler"). **Built 2026-12-04**
    (CHANGELOG), committed, not pushed: setting up two screens; Saved a place and on a phone's bar; "+ Add a job" beside the
    count; My search and My documents keep themselves; countries and languages typed; no text links in the app.
    The seven new features proposed with it were declined ("they're all complicating").
    **Later the same day** (CHANGELOG), committed, not pushed: the AI account asked for at the Make button, "Did you
    apply?" after a posting is opened, and the boxes over the page redrawn (a panel down the right, rising from the
    foot on a phone, title and buttons fixed), with the file's kind, the AI sign-in and the browser's `confirm`
    no longer boxes.
    For the owner:
    - **Skip has an Undo instead of asking first** (owner, 2026-12-04, evening: "yes use undo for skip").
    - **"Did you apply?" is forgotten on a reload** (kept on the page only). A person whose phone reloads the app
      while they are on the board's site comes back to the plain buttons.
    - **Admin still uses the browser's `confirm`** for giving up on stuck jobs: yours, so left.
    - **The landing page and Admin still have text links**: the landing's layout is yours (2026-11-25), Admin is
      yours. Say if either should follow.
    - **The server still says "upload a cover letter in My documents"** (`libs/documents/needs.py`) where the app now
      asks for it at the button. Still true, so left.
    - **Onboarding's pages carry a `title` and a `detail` nothing reads** (`libs/onboarding/state.py`), the client's
      bar names its own two steps. Before this change too. Remove them from the API, or show them.
    **2026-12-05** (CHANGELOG): the cards of Jobs, Saved and Applied (owner: "a cleaner layout ... they know
    exactly what the buttons do"; Applied "overwhelmingly big"). "Apply on …" the one main button, "I applied",
    "Save" in words, the actions under one line, a made document one small button with "Make again" joined to it;
    Applied's question out of its box. Gone: "Jobs stay here for …", "older ones gone", Applied's tally,
    "Checked for new jobs" (no "Live" mark instead: it could not say the checker had stopped; owner, same day).
    The landing says "Tap Save".
    **Afternoon, redrawn again** (owner: "worse than we had it before ... too overcroweded"): a job's card is the
    bookmark, "Apply on …" and Skip; Apply turns it to its CV, cover letter and "Did you apply?". A document is
    "+ CV" / "↓ CV" with the make-again arrow joined. Applied: the track is tapped to move on (an arrow on the
    next step, a cross "Ended"), Undo in the corner, "Open the job" and "I did not apply" in the job opened.
    The landing's "Save jobs for later" says "Tap the bookmark" again (owner).

64. **The map** (owner, 2026-12-05: "a world map ... where all the jobs are listed around the world ... like
    a digital intel board"). **Built 2026-12-05** (CHANGELOG), the first part committed (e1132b4), neither pushed:
    "Map" in the app (the whole page with panels over it, a phone's map on top and its list under it, a tab of its
    own on a phone's bar), and on the landing page behind the hero, risen in its own section and gone after it; a
    made-up pipeline, the purple on a dark board. That night: every job a Jobs page can show, each at its town of
    1,000 people and more, the count kept a harvest run, no letters falling, smaller lights. 2026-12-06, made light
    (owner: "smooth on the landing page for all devices ... inside the app we aliso need to make it light"; CHANGELOG):
    painted only when it changes, moved by the compositor while it glides, new jobs as elements of their own; a glide
    on a slowed phone 5 → 35 frames a second. Then (owner: "not including the backend jobs being disaplyed its just a
    simple animation ... page it, or do something to stop the lag"; CHANGELOG): the landing page's map a picture that
    asks for no job, the app's towns one light a 4-pixel square, 12 jobs a look; a glide on the slowed phone 42 frames
    a second, the risen landing a third of the main thread it was. For the owner:
    - **Behind the hero the map now stands still** (no rings, no scan; they start once it has risen): faint there,
      they were most of the work the page did while the hero is read. Yours to put back.
    - **Done 2026-12-30** (owner: "super smooth instead"; CHANGELOG): painted by a thread of its own and only moved by
      the page, a slowed phone's drag went from 5 frames a second to 60 with the live site's 27,862 towns. Not tried on
      a real iPhone or Android: say if it stutters on yours, and which phone it is.
    - **The landing page's line** ("Every new job, the moment it lands.") is yours to change; the count under it
      went with the jobs. The lights landing under it are made up, and nothing beside them says so; since
      2026-12-07 each is named by a general title and the country it lands in ("NURSE · GERMANY", twelve titles
      in `t.landing.map.titles`, Hungarian's for the native reader), which reads as a job found: a line saying it
      is a picture is yours to want or not.
    - **The map's data is still open to anybody**: `/map` and `/map/pings` (every town's count, the newest jobs'
      titles and towns) answer without a sign-in, and only the app's map, signed in, reads them now. Signed-in only
      would close them to anybody copying them; not done without your say.
    - **A search on the map has no limit per visitor** and is counted as asked, some 2.7 s over 700,000 jobs. The
      map without one is a stored row (2 to 3 ms). A `rate_limit` on `?q=` if it is used much.
    - **What still has no town**: 7,165 of the dev copy's 43,429 open jobs name a country and no town: "Hungary"
      alone (Profession.hu's stored before the microdata fix, gone with the shelf), counties and regions ("Pest
      megye", "Essex", "Gotland"), Swedish municipalities ("Botkyrka"), London's quarters ("North London"); and
      2,385 name no country ("Remote", "Europe", "2 Locations"). A county's middle as its light was not done: it is
      not where the job is.
    - **About 7 jobs in 43,429 placed wrongly** by the towns of 1,000 ("Lucerne" in the US, "Middle East - Doha").
    - **Then, 2026-12-07** (owner: "users probably can't percieve or know its interactable ... a top down on the
      jobs ... like the jobs page where we add the filters too"; CHANGELOG): the app's map opens on the world, the
      places a tap goes into pulse round their edges and are offered by name beside the list, and Filters narrows
      it to the person's own words or remote jobs, none by default. Open: **Job sites and "Posted"** are the Jobs
      page's filters the map does not have (each a count of every open job by site or time, at each change);
      **a word just added** is looked for in titles alone on the map until the harvest has searched the postings'
      text for it (`libs.corpus.terms.catch_up`, a stretch each run).

65. **The site in other languages** (owner, 2026-12-05: "first hungarian ... Then do the same for german ... formal,
    cleint quotes should be translated too, the offer should be translated too"; "go with your recommendations,
    start with hungarian"); then, the same day: "lets make it informal instead, that sounds much better", so
    every language speaks to the reader as a friend would ("te", "du"). **Hungarian built 2026-12-06** (CHANGELOG), not pushed: every page a visitor or a
    member reads, `/hu`, the offer card and the picker; Admin, the legal text and what the platform writes to people
    (but the sign-in emails) stay English. Then (owner, 2026-12-07: "the language integration looks terrible ...
    some text is falling out of place on mobile and maybe on larger screens"; CHANGELOG): the picker a pill, a switch
    faded, the landing page's sections in the bar's row, and every page walked at five sizes in both languages, the
    suite's fit check walking the app in Hungarian too. Next and open:
    - **Three Hungarian phrases made shorter to fit** (2026-12-07), for the native reader: the map's stages
      "Kódtörés" and "Bemérés" (were "Visszafejtés", "Helymeghatározás"), and "Munkakör vagy készség" (was "...
      hozzáadása") in My search's box.
    - **The landing page's three ways of searching, in Hungarian** (2026-12-09), for the native reader: its
      title "Kérdezd a ChatGPT-t / Bújd az állásoldalakat / Vagy légy az első", the line under it, "Jelentkezz
      elsőként, az állásra szabott önéletrajzzal. Így jutsz el az interjúig.", the table's fifteen answers ("Amit egy webes keresés kidob", "Másolgatsz, kérdezgetsz, formázol"
      among them), and the line over the prices, "Állást keresni itt is ingyen lehet. A lépéselőnyért fizetsz."
      Since that evening also the line over the sources, "A cégek először olyan karrieroldalakon hirdetnek, mint
      Greenhouse, Workday és Ashby. Mi egyenesen onnan hozzuk az állásokat, még mielőtt a LinkedIn kitenné őket,
      így elsőként jelentkezhetsz." (the names with no article, since code cannot pick "a" or "az" for a name the
      server gives).
    - **A made document opened on the site, in Hungarian** (2026-12-09), for the native reader: the question
      before a save, "Módosítások mentése", and its answers "Mentés", "Elvetés" and "Szerkesztés folytatása";
      the phone's three hints, "Kattints az oldalra és nagyobb betűkkel olvashatod.", "Kattints rá újra és a
      teljes oldalt látod." and "Szerkesztéshez felnagyítottuk. Mentés után ugyanúgy néz ki, mint eddig."; "Már
      nem szereplő állás" where a document's job has gone; "Az összes (N) megjelenítése"; and the four
      refusals of a save in `said` (nothing left in it, made before pages were kept, paused, the last one still
      being saved). Added that night: "Kattints az oldalra és írj." beside the buttons, "N. oldal" where a page
      ends, and three more refusals: "Ez {} új szó, egy mentésbe viszont legfeljebb {} fér. Vegyél ki belőle és
      mentsd újra.", "Ez a dokumentum már nincs meg. Készítsd el újra az állásánál." and "Ezt a dokumentumot
      közben újra elkészítetted. Nyisd meg az újat."
    - **Job type, in Hungarian** (2026-12-09), for the native reader: My search's title "Állás típusa", its three
      switches "Teljes munkaidő" ("Teljes óraszám, határozatlan időre"), "Részmunkaidő" ("Kevesebb óra,
      határozatlan időre") and "Határozott idejű" ("Ideiglenes vagy vállalkozói munka is, bármennyi órában";
      Contract: fixed-term, temporary or freelance, of which "határozott idejű" names the first), and "válaszd ki
      az állás típusát" when none is on.
    - **The note over About you, in Hungarian** (2026-12-10), for the native reader: "Amit ide írsz, azt arra
      használjuk, hogy … Minél többet írsz, annál jobb." (the middle is what the plan gives, as before), and the
      highlighted line under it, "Tipp: egy AI, amit már használsz (például a ChatGPT vagy a Claude), össze tudja
      foglalni a munkádat, a projektjeidet és az eredményeidet. Másold be ide." ("Tipp:" for the English
      "Suggestion:").
    - **Keywords refused and towns on the map, in Hungarian** (2026-12-10), for the native reader: under a keyword
      box, "A kulcsszó legalább 2 betűs legyen.", "A kulcsszó legfeljebb 40 betűs lehet. Próbálj rövidebbet." and
      "Elérted a maximumot: 25 kulcsszavad van. Új hozzáadásához vegyél ki egyet."; the map's search box "Állás vagy
      város" (made shorter to fit a phone, as the English "Job title or town" was), its list "Városok" and a
      town's "12 állás". Then the map's regions: "Régió választása" and "Város választása" beside the list, and
      Hungary's counties as "Hajdú-Bihar vármegye" (GeoNames' Hungarian names, each made "vármegye", as they are
      called since 2023). Then the photo on CVs (`photo` in `hu.tsx`), never put on this list when it was written:
      "Fénykép az önéletrajzaidon" for the switch, "Fénykép az önéletrajzaidon, ha szeretnéd" over it on
      onboarding's CV screen, "Fénykép kiválasztása", "Fénykép cseréje", "Fénykép törlése", and the line that it
      stays on the device ("Soha nem tároljuk a fényképedet. Csak ezen a telefonon vagy gépen marad…").
    - **Switching plans and the Affiliate page, in Hungarian** (2026-12-17), for the native reader: on the upgrade
      page, "Ma fizetendő: 4,99 GBP. Ezzel ma új hónap indul. A mostani csomagodból megmaradt napok árát nem
      számítjuk be." and the button "Maradok a Tagságnál"; on sign-up, "Kódod: ANNA20. Elmentjük a fiókodhoz és az
      első fizetésednél használjuk, ha még érvényes."; and the whole Affiliate page (`affiliate` in `hu.tsx`):
      "Partnerprogram", "Partnerlinked", "Minden fizetésük 30%-a a tiéd 2 hónapig.", "Regisztráltak",
      "Előfizettek", "Kereseted", "Beszámított fizetések", "Összegük adó nélkül", "Részesedésed", "Még függőben",
      "Visszatérítve", "A hónap lezárul: …", "Az utalás határideje: …", "Kifizettük: …".
    - **The way up at the head of Jobs, and the daily email, in Hungarian** (2026-12-22), for the native
      reader: the button's "Feloldás" beside "2 új állás vár"; Settings' "Napi e-mail" and "Új állások
      e-mailben minden reggel"; the page the email's link opens, "Leiratkozás a napi e-mailről" and its button
      "Leiratkozás".
    - **What a plan lacks, locked, and the menu's way up, in Hungarian** (2026-12-22), for the native reader: the
      count "az elmúlt 24 órában" (it wraps to two lines inside the button at 320 px); the way-up button's
      "Próbáld ki 7 napig ingyen"; the pop-up's lines, "Szólunk a telefonodon vagy
      Telegramon, amint megjelenik egy új állás.", "Minden állásnál látod, mennyire illik hozzád 10-ből, és
      szűrhetsz is rá.", "Minden álláshoz külön önéletrajz és motivációs levél a saját önéletrajzodból.", "Máshol
      talált állást is hozzáadhatsz. Az önéletrajzot és a levelet itt készíted el hozzá."; the card's
      "Illeszkedés ?/10".
    - **The landing page's comparison, plan buttons and See it working, in Hungarian** (2026-12-25), for the native
      reader, in place of the same parts' phrases below: the rows "Amint megjelennek / Amikor rákérdezel / Amikor
      megnézed", "Minden állásoldalon / A weben / Egyszerre egy oldalon", "Pontszám minden álláson / Bemásolod mindet /
      Elolvasod mindet", "Egy-egy kattintás / Kérdezel és javítasz / Mindig ugyanaz", "Egy helyen követed /
      Táblázatot vezetsz"; the buttons "Válaszd az Alapot" and, with no free days, "Válaszd a Tagságot"; and See it
      working's "Valódi állások, ahogy megjelennek. Írd be, mit keresel.", "Most érkeznek", "új állás az elmúlt 7
      napban", "Erre nem jött új állás az elmúlt 7 napban. Ezek most érkeztek." and "Nézd meg ingyen" (short, for a 320 px phone).
    - **The landing page made simpler, in Hungarian** (2026-12-23), for the native reader: the title over the
      prices, "Jelentkezz elsőként / Juss el az interjúig"; the hero, "Hívjanak be interjúra" and "A Mahoraga minden
      állásoldal új állásait egy listába gyűjti, amint megjelennek. Jelentkezz elsőként az álláshoz szabott
      önéletrajzzal, amíg mások még keresgélnek."; the line under each plan's name, "Keress ingyen állást minden
      oldalon.", "Hamarabb látod az állásokat, értesítéssel." and "Jelentkezz elsőként, szabott önéletrajzzal."
      (both shortened to one line); how soon a plan sees a job, "Új állások minden nap", "Új állások 4 nap
      előnnyel" (the number from Admin, with "előnnyel" a word of its own so no ending sits on it) and "Minden új
      állás azonnal"; "Szabott önéletrajz és levél" (the CV and the cover letter in one line, short to fit beside
      its question mark), which the plans page in the app now says too, with every other line as the cards word it;
      "Mentés és követés"; tips
      reworded with the English, "Ha kevés az állás, adj hozzá több kulcsszót. Ha sok a nem illő, vedd le a túl
      általánosakat.", "Válaszd ki az összes nyelvet, amin dolgozni tudnál.", "Teljes képernyőn nyílik meg,
      böngészősávok nélkül.", "A csomagodhoz tartozó szerepet megkaptad a szerveren."; the phone's lines, "Új állások, pár perccel a megjelenésük után", "Szűrés illeszkedés szerint",
      "Ments el egy állást későbbre", "Önéletrajz az álláshoz", "Jelöld, ha jelentkeztél", "A mentett állásaid",
      "Kövesd a jelentkezéseidet", and over it "Ez az Állások oldalad. Nézd végig egy állás útját a megtalálástól a
      jelentkezésig."; the end band's "Kezdd el pár perc alatt"; the menu's "Kapcsolat". Later that night: the line
      under the hero's title, "Légy az első minden új állásnál."; the hero's lede, now "…egy listába gyűjti és szól,
      amint megjelennek."; the comparison, "Kevesebb keresgélés / Több visszajelzés" over "A ChatGPT és az állásoldalak
      rád hagyják a keresgélést és az önéletrajz átírását. A Mahoraga mindkettőt elvégzi, így elsőként jelentkezel,
      az álláshoz szabott önéletrajzzal.", its rows "A telefonodon, amint megjelennek", "Önéletrajz és levél" with
      "Egy-egy kattintás, a hivatalos ATS-ellenőrzésekre készül", and "Jelentkezések" with "Egy helyen, a
      jelentkezéstől az ajánlatig", "Táblázatot vezetsz" and "Minden oldal külön vezeti"; the phone's alerts, "Szólunk,
      amint megjelenik egy neked való állás. Egy kattintással megnyitod, még eggyel elkészül hozzá az önéletrajz."
      over sample alerts such as "Raktári állások · Northwind Kft. · Győr".
    - **Notifications and the plans' new contents, in Hungarian** (2026-12-23, last), for the native reader:
      "Értesítések" for the page and the menu, where it was "Állásfigyelők", with "Új értesítés", "Értesítések
      beállítása" and every line of the page said with *értesítés*; under Starter's name "Értesítéssel és motivációs
      levéllel."; how many new jobs a plan sees at once, "Minden 5. új állás azonnal" (the number from Admin, an
      ordinal, so no ending sits on it); the cards' "Értesítés az új állásokról", "Szabott önéletrajz" and
      "Szabott motivációs levél" (each "minden álláshoz" ran onto two lines on a 320 px phone); My documents' "Motivációs levelet az Alap csomaggal,
      önéletrajzot a tagsággal készíthetsz minden álláshoz."; the stand-in review's "Az értesítéseknek köszönhetem.";
      then the bell at the top "Újdonságok" (its count "{n} olvasatlan újdonság"), and the match score's card line
      "Szűrés illeszkedés szerint", the score and its filter in one.
    - **The landing's pages in Hungarian, and its plans named Csomagok** (2026-12-23, at the close), for the native
      reader: each page's title and the line a search engine shows under it (`libs/pages.py` `SECTIONS`): "Miről
      szól" with "Minden állásoldal egy listában. Mindet átnézzük helyetted és csak a hozzád illő állásokat tartjuk
      meg. Nem kell többé egyenként végigjárnod az oldalakat."; "Így működik" with "Jelentkezz, a többit mi
      intézzük: új állások, amint megjelennek, illeszkedés minden álláshoz és mindegyikhez szabott önéletrajz.";
      "Mahoraga, ChatGPT vagy állásoldalak" with "A ChatGPT és az állásoldalak rád hagyják a keresgélést és az
      átírást. A Mahoraga mindkettőt elvégzi, így elsőként jelentkezel, álláshoz szabott önéletrajzzal.";
      "Működés közben" with "Ez az Állások oldalad: egy állás útja a megtalálástól a jelentkezésig és egy értesítés
      a telefonodon, amint megjelenik egy neked való állás."; "Csomagok" with "Kezdd el ingyen, minden állásoldal
      állásaival. Nagyobb csomaggal több új állást látsz azonnal, értesítést kapsz és minden álláshoz szabott
      önéletrajzot."; "Kapcsolat" with "Kérdezz bátran. Minden üzenetet elolvasunk és e-mailben válaszolunk."; and
      the menu's "Csomagok", where it was "Árak".
    - **German**, for Germany and Austria (Switzerland by its browser's language alone, as it is three languages):
      `de.tsx` typed against `en.tsx`, `de` in `LANGUAGES` and in `libs.languages`, `/de`, Cloudflare's `DE` and `AT`.
      The same fit check on a phone: German's words run longer still, and the pricing cards' buttons never wrap
      (`CARDS_OFF` and `_one_line_each`, walked on `/de` as they are on `/hu`).
    - **A native reader for each language before it goes live**, every page and the phone's own menu names quoted
      in the install steps. Nothing in the suite can say a sentence reads well. Since 2026-12-07 also: the eleven
      new Help answers ("Üres Állások oldal" to "Fiókod törlése"), the map's hints, its place picker and its
      filters ("A kulcsszavaimmal", "Távmunkás állások").
    - **The legal pages in Hungarian (and German)**: a legal translator's, and the owner's to commission. Until
      then they are English with a line saying so, and the sign-up box says so too.
    - **Before deploying**: the live pricing cards' words are the code's from then on (Admin's saved `name`,
      `highlight`, `button` and `note` are not read); the Cookie Policy's new `language` row, and whether it bumps
      `LEGAL_VERSION`; Cloudflare's IP Geolocation on, or nobody in Hungary is offered Hungarian by country.
    - **English, the owner's words**: with Starter priced (three cards), "Everything in Starter plan" sits on two
      rows at 320 and 1024 px, as it did before the translation. Shorten it or keep it.
    - **Left in English, by design or for now**: the help chat's answers (an AI, prompted in English; a prompt change
      is the owner's, CLAUDE.md §3a); city names in the alerts' place list (as the corpus has them: "Vienna", not
      "Bécs"); the server's messages `said` does not list, which show as the server wrote them.
66. **The CV's introduction: a summary of the whole person, written to sell them** (owner, 2026-12-09, three
    messages in a day: first "its just 3 random bullet points or facts about the user"; then "no faults and rarely
    any sendbacks ... powerful, and strong"; then "summerises the entire individual like you are selling them ...
    its enough to be abstract", with an example of their own and no figures in it, and "you can use haiku at high
    effort ... keep gpt the same"; 2026-12-10: "I like the way its going, lets continue", and "we need to choose
    the best best experience, projects and strongest, most professional and best sounding intro" from a person's
    many CVs, letters and a long About you).
    **Live since 2026-12-10** (owner: "i would look to reduce the claude time ... and then commit and use the
    latest best prompts"; CHANGELOG 2026-12-09, three entries, and 2026-12-10, three). **`libs/prompts/write_cv.md`
    is p6 (`da9f87af4374`) and `write_cv_gpt.md` is gp6 (`0b592b970e18`); Claude's CV effort stays at medium**,
    where p6 takes 48 s a CV against the wording before's 51 s on the same 20 pairs (-3.1 ± 3.0 s; at high it
    took 93 s). Three sentences: what they are and their field, what they have built, run or led, what they are
    deeply good at; abstract, no figures needed, nothing taken out of its job, nothing ranked that their
    documents do not rank, and each sentence held against the page under it. Both also give the CV prompt the
    person's cover letters, which it never had.
    Whole CVs read blind beside the wordings they replaced and the draft before them (one reader a writer,
    2026-12-10): p6 first in 15 of 23 and above the replaced wording in all 23 (which was first in none; claims
    a page does not back 38, 13 and 7 for the replaced wording, p4 and p6); gp6 first in 14 of 25, the replaced
    wording last in all 25. First drafts sent back: p6 0 of 26, gp6 1 of 26 (a check's mistake, mended). One
    page in all, in the look that holds least and in the posting's language; nothing invented; no Go on the page
    of the developer who has none, and no rank among the languages of the one who gives none. ATS in every look:
    gp6 136 of 136; p6 126 of 136 against the replaced wording's 128. Affinda, on the second account: name and
    contact read on every page, entries and dates as the replaced wording's. A long record
    (`scripts/cvlab/looks/cv-rich.json`): the facts planted in an old CV, the About you and a letter each reach
    the page of the posting that wants them.
    Everything in the paragraph above was measured with Haiku at high effort, as first offered.
    At medium, as it runs: 0 of 20 sent back, one page in all 20, nothing invented, ATS 128 of 136 (the
    driver's dates alone, as before), `ATS_MEASURED` 264 of 272 stamped with the new pair; the 20 introductions
    read by the session. The wordings before are `libs/scaffolds/history/write_cv.2026-12-10.pre-p6.md` and
    `write_cv_gpt.2026-12-10.pre-gp6.md`.
    For the owner:
    - **p6 at medium was not read blind** beside the wording before; the blind read was of pages written at
      high. Nor were the other-language look, the long page and the long record written again at medium. If CVs
      read thinner than the examples, Admin's CV effort at high gives the measured pages for about 45 s and
      11,400 tokens more a CV (a long record: 3 to 3.5 minutes against about 2).
    - **The letters as an input** went live with the pair. Taking them out again needs both wordings written
      once more without that block and that sentence, and measured (26 CVs a writer).
    - **Haiku writes a licence's validity into the date slot** ("08.02.2024 - 07.02.2029", "Valid until
      16.05.2028"), which the ATS date check refuses in every look: one CV of 17, under the wording before and the
      drafts alike; Sol does not. Not this round's. A line in the Claude wording, or code that moves it out of
      the slot (§0), is the owner's to ask for.
    - **A skill taken from the posting**: Haiku wrote "transportation planning" on the planner's skills line,
      which her documents never say and the posting does, under the wording before and under p6 alike; Sol did
      not. It is §3b gate 10's and not this round's: a line in the Claude wording's skills rule, measured, if the
      owner wants it.
    - **Haiku's Polish introduction** is now in the first person, as Hungarian is ("Pracuję", "Projektuję",
      "Dobrze znam"); it was in the third under p4. German and Dutch stay noun phrases. Read by the session
      only.
    - **Two bullets on one verb** still sends a page back for one repeated first word anywhere on it: none of the
      52 pages of the final pair, and one of Haiku's ten in another language, for two licences set as a list
      ("Driver CPC ...", "Driver card ..."). Of 2,075 kept English CVs it sent 66 back, 3 of them for such a
      list. Whether it is worth a second call is the owner's.
    - **The profile's rule is written out in both prompt files**, so every change is made twice and read twice.
      Left: it is what lets each be tuned on its writer ("combines ... with" and "hands-on" are Sol's alone).
    - **`CLAUDE.md` §0 says a CV is done in under 20 s.** Sol takes 23 s; Haiku takes 48 s at medium effort. The
      line or the target is the owner's to change.
    - Not run: the two reviewers (§3b gates 2 and 9), a native-level read, more than one sample a pair.

67. **Text read keeping up** (owner, 2026-12-09: "too many jobs not being read are piling up ... they should be
    read and queued up without me manually clicking the button ... or do we need to increase our proxies??").
    **Deployed 2026-12-09, about 22:30 UTC** (CHANGELOG 2026-12-09, night): Workday's texts are asked for in the
    session its lists were read in, a refusal stops one company's site and not every company of its ATS, and
    Workday's own "permission denied" closes a job taken down. Seen live: 817 Workday texts read in the first
    15 minutes, 4 waiting the next morning; no United States or Canada job stored since 23:00 UTC.
    **That deploy stopped LinkedIn's texts and alerts for nine hours** (22:38 to 07:38 UTC). The code before
    refused the job type's new fields, and the services that stay up ran it until they were recreated. Fixed
    2026-12-10, not deployed (CHANGELOG 2026-12-10): a field the code does not know is read past and said.
    The night's LinkedIn jobs are read last, newest first: 358 over an hour at 09:57 UTC, going down.
    For the owner:
    - **More proxy addresses is what raises LinkedIn's rate**: about 39 pages a minute an address, 231 on six,
      which the sweep and the describer share; a busy hour's new jobs (up to 9,571) meet what is left (9,000 to
      9,500 texts). Nine addresses is half as much again, twelve double; Admin's "Proxy addresses" has to say
      the same number. More describers on the same addresses read no more, and the proxy already sends each
      request from its next address.
    - **Decided 2026-12-09: jobs read in Europe alone, LinkedIn and the boards** (owner: "focus only on europe,
      we can upgrade when we have more proxies ... limit the company boards also"). The United States and Canada
      were 37% of LinkedIn's jobs a day (32,300 and 10,094 of 115,708), picked by one and two of seven accounts.
      Built as Admin → Settings, "Jobs read in", Europe only by default (CHANGELOG 2026-12-09, night). With more
      addresses: "Every country", and "Proxy addresses" to match. Owed after the deploy: no job of any source
      stored in either, and the text queue back near none at the busiest hour (10:00 to 13:00 UTC).
    - **People who picked the United States or Canada** still can, and see no new job there meanwhile. Whether
      My search should stop offering them is the owner's; nothing tells those people now.
    - **Done 2026-12-10, 09:58 UTC** (owner: "ye reset it"): 2,399 Workday jobs given up with no text before
      the fix set back to `describe_failures: 0`, so each is asked once more. Ids and old counts are in
      `~/.cache/textread/workday-reset-20261210T0958.json` on the laptop.
    - **75 dead notify jobs from that night** stay in Admin's health alert until cleared (the × on it). Every
      alert they carried was sent at 07:39 to 07:45.
    - **A Workday job added by its link** is asked for with no session (`postings.read_link`), so most
      companies refuse it. Asking the company's list first, as the run does, would be a request made to be let
      in: not built without the owner's word.
    - **Unexplained**: from 17:10 to 18:30 everything through the proxy was slower, texts at 110 to 135 a minute
      against 180 to 200 that afternoon and three sweeps out of time, then back to 200 by 18:35. LinkedIn
      refusing more, or something else using the proxy: the server's describer lines say which ("text(s) read
      of N tried", its `li_http_429`s).
68. **Our own check of what a parser takes from a CV, with no key** (owner, 2026-12-10: "we could also reverse
    engineer the affinda ATS system checks later, so we no longer have to use a key, but we get our own model
    checking cv and cover letter passes, but i guess the ats system checking them is different though").
    **Later; not built.** It is two things, and the owner's doubt is right about the second:
    - **Whether the text comes out of the PDF whole, in order, with its headings and dates in a form a parser
      takes** is already ours, with no key, for every CV and letter in all eight looks (`scripts/cvlab/run.py`
      `ats_checks`, `ats_letter_checks`: pypdf and pdfminer), and production runs the readability part on every
      document (`pdf.inspect_pdf`).
    - **What a vendor's trained parser makes of a job's title, employer and dates** cannot be stood in for by
      code of ours: a reader built from our own markup agrees with our markup. What can be had without a key is
      what the kept answers show a real parser to miss. The bench holds 184 of Affinda's raw answers (124 from
      November, 60 from the second account on 2026-12-10); over 148 of them: of 418 jobs, 10 not read, 10 with
      the employer not read and 14 read without their dates; of 193 qualifications, licences and courses, 26 not
      read, most of them a line with no school or awarding body. A check built from those shapes (an entry
      with no organisation, an entry with no date) would warn before a page is made, for any look, at no cost.
    - To build it: the list of shapes from the kept answers, each with its count; a check beside
      `ats_checks`; then a held-out batch through the real parser once, to show the check predicts its misses.
      A second, open parser as another reader would need a package installed: the owner's to allow.
    - The second account is a trial in Affinda's global region (not the EU one), on the legacy `resume`
      extractor so that results compare with November's; only made-up panel people are sent to it. Its newer
      extractor ("resume-v4") has not been tried.

69. **A photo on a CV, which the platform never has** (owner, 2026-12-10: Hungary and others expect one; "we do not
    want to store personal data, and we avoid it if possible at all times"). **Built** (CHANGELOG 2026-12-10): a
    switch (`User.cv_photo`, the only thing kept), a box beside the name of every CV made with it on, and the photo
    kept in the person's browser and put into the PDF as it downloads (`web/src/photo.tsx`), with the note that it
    stays on that phone or computer. The photo is shown above the looks whether the switch is on or not, and the
    switch alone puts it on CVs; on onboarding's CV screen it is there too, with no switch, and a photo added there
    is on (owner, the same day). **The owner's calls:**
    - **`LEGAL_VERSION`** was not moved for the Privacy Policy's new "Your photo" line (added on the owner's yes)
      or the Cookie Policy's `cv-photo` row. Whether either moves it, and so the 30 days' email, is the owner's.
    - **Halcyon with a photo.** Over 110 CVs of the live wordings, the box took 10 of 880 onto a second page (8 of
      them Halcyon, whose page holds the fewest words), each a second call that asks the model to cut. Telling the
      CV prompt's `page_words` less when the photo is on would change what is written: the bench first (§3b).
    - **A nudge on the postings that ask for one** ("fényképes önéletrajz", "Lebenslauf mit Foto"), found by code.
      Not built; how many postings ask is unmeasured (a read-only count on server_db was refused by this machine's
      permission check).
    - **A real phone.** Picking from an iPhone's library (HEIC, which the browser hands over as JPEG) and a camera
      photo's turn were not checked on a device.
70. **Counties on the map** (owner, 2026-12-10: "as for counties in each country, if we could add that that would be
    nice, but i don't know if rendering that will cost us more"). A town is found by name since that day (CHANGELOG
    2026-12-10). Measured that day, Natural Earth's 1:10m regions for Europe drawn as the countries are
    (`scripts/build_map.py`'s projection and `TOLERANCE`): **1,633 regions in 50 countries, 34,037 points, 282 KB
    (82 KB gzipped)**, against the whole world's countries today at 24,210 points and 221 KB (74 KB gzipped), and
    Europe's countries at 6,593 points. And a "county" is not one thing there: the UK's are 207 councils,
    Slovenia's 119 towns, Italy's 110 provinces, France's 100 departments, Hungary's 43 (its counties and towns
    with county rights), Germany's 16 states. **The owner's call, three ways:**
    - **All of Europe's outlines with the map:** the map's data more than doubled for everybody, and five times
      Europe's points drawn at every frame of a European view, on phones where the countries' fine outlines
      already took 80 ms (2026-12-07). Not advised.
    - **A country's regions only once it is picked:** a few KB a country, read then, and only that country's
      lines drawn. The cheap way to outlines; Natural Earth's uneven levels above stay.
    - **No outlines, a county as a step in the list:** World, Europe, Hungary, Hajdú-Bihar, Debrecen, from the
      region GeoNames gives each town (the server's towns file, never sent to a browser), the map fitted to the
      county's towns. Nothing more drawn or sent to the page.

    **The third built** (owner, 2026-12-10: "do the county step in the list"; CHANGELOG 2026-12-10). Outlines stay
    the owner's call. Open: GeoNames' first division is uneven (the UK's four nations, Slovenia's 212
    municipalities), and its names outside Hungary are in English where it has no Hungarian ("Thuringia", "State
    of Berlin" on `/hu`).
71. **Every board whole, and what waits for the owner** (owner, 2026-12-12: "we are not only fetching 95% or less
    jobs from a source, but all the jobs instead", "why has reed stopped", and France on their permission). Checked
    and fixed the same day (CHANGELOG 2026-12-12): Himalayas by its cursor, Teamtailor read whole, the check's
    sitemap reading, France Travail built, why a board stopped shown in Admin → Sources. **The owner's calls:**
    - **From the check of 2026-12-27** (CHANGELOG):
      - **eFinancialCareers blocks our address** since 24 December, with a page saying "Scheduled Maintenance": ask it to
        let the server's address in, on the consent it gave. The reader needs no change once it does. Its robots.txt
        allows the sitemap we read (2026-12-28), but its terms want its approval for any robot, and our address is
        refused robots.txt too: another address or a disguise would be going round its block, and is not built.
      - **HZZ (Croatia): a reader for its new job board, when it is up** ("at the latest in the second half of January
        2027"; hzz.hr will say). Until then its seasonal site's 349 ads of 23 December are read (`hzz_page`), and none
        of a later import: that reader goes when the new one comes.
      - **eJobs answers about 16 pages a run.** Ask it for more, or measure on the server whether one page every two
        seconds (as Jobbird's) gets more before its 429. A read it cuts short still counts as a full one in Admin.
    - **Keys on the server**, each a line in `certificates/server.env`, read by the next run with nothing restarted
      (owner, 2026-12-12 afternoon: "we just need the credentials to make sure these are running"). Each board
      without its key says so in Admin under its name. `WEB3CAREER_TOKEN`: an email and this site's address at
      web3.career/web3-jobs-api. `APPRENTICESHIPS_API_KEY`: a name, an email and a password at
      api-management.manage-apprenticeships.service.gov.uk/third-party-accounts/register, then the Display Advert
      API's key. `NAV_API_TOKEN`: by email to nav.team.arbeidsplassen@nav.no with the terms
      (arbeidsplassen.nav.no/vilkar-api) accepted, the company's name, a contact email, a phone and a person.
      `FINDWORK_API_KEY`: an account at findwork.dev (developers' jobs, mostly remote). `ADZUNA_APP_ID` and
      `ADZUNA_APP_KEY`: developer.adzuna.com; not US only, it has Austria, Belgium, France, Germany, Italy, the
      Netherlands, Poland, Spain, Switzerland and the UK, but its free allowance (about 250 asks a day) is two
      countries' newest 50 a run. France Travail needs none: it is read from the open search its own site calls.
    - **Reed: ask it to let the server in, or for a feed.** Its Cloudflare refuses the server its website's list
      (403 at the first page, every run since 2026-12-01: the server's log, 2026-12-09) and answers the laptop on the
      same address. Since 2026-12-12 evening it is read from what its key opens (CHANGELOG): its API's search as
      deep as it goes, which held 71% of its new jobs on a Saturday afternoon (a weekday unmeasured), and its
      sitemaps behind it, hours late and 100 a rebuild. Whether the server reaches its sitemaps shows in its log
      (`reed: its sitemaps' net stopped`: it does not). With the server allowed, the website's reader comes back
      from git (`0b92c61`, `reed_list`): its own order, newest first. **What its wall refuses is the server's TLS
      handshake, not its address** (2026-12-13): asked from the laptop with the cipher list the server's Python
      offers, its site answers 403, and with the list the laptop's Python offers, 200. Offering it the laptop's list
      from the server would let the website's reader back, and would be getting round its wall: the owner's call,
      with Reed's consent.
    - **eFinancialCareers, karriere.at, Jobbird, eJobs and Helplavoro** are read from their sitemaps since
      2026-12-12 evening, on their owners' consent (owner: "we have consent"). Their first runs are long:
      eFinancialCareers' 2,000 pages ten seconds apart take about five and a half hours of runs, and Jobbird's and
      eJobs' about 10,000 pages each; each run reads until its time runs out and the next reads on.
    - **Jobbird: ask it to allow the server's address.** Its CloudFront blocked us after the first run's 30,443
      pages (2026-12-13), the laptop too. It is now read one page every two seconds; whether the block lifts by
      itself is Jobbird's, and with its consent it can allow the address or give a feed. The morning's runs read
      about 630 pages each before its 403, two at once with no pause, so it limits how fast rather than blocking;
      `grep -h "source jobbird" logs/harvester.log | tail -4` says whether one every two seconds stays under it.
    - **Greenhouse and Recruitee refuse what a run asks past their allowance** (429; the server's log,
      2026-12-13: Greenhouse 857 to 1,147 of 2,227 boards a run, Recruitee 159 to 174 of 786). A refused board is
      now the first the next run asks (CHANGELOG); after the deploy, `grep -h "refused us" logs/harvester.log |
      tail -8` says how many a run, and whether fewer boards at once is worth measuring.
    - **How many boards a run reaches** (2026-12-13, with the crawl's 12,503): Workable 343 of 3,732 a run, Personio
      279 of 2,435, Recruitee 226 of 1,270, Ashby 1,016 of 2,018, each stopped by the boards' share of the run (half
      of its 11 minutes, `BOARDS_SHARE_OF_RUN`). Every family now fits the turns (CHANGELOG); `grep -hE "polled
      [0-9]+ companies" logs/harvester.log | tail -12` after the deploy says whether those rose. If they did not,
      the time is the harvester's own, and the share is what is left to give: the other half reads the jobs' texts,
      so that is the owner's call. Workday lists 42,000 to 48,000 jobs a run, read whole each time (it has no tag);
      how many are new, and the texts that waits on, is `harvest: by source` and Admin's text-read backlog.
    - **Texts, faster** (owner, 2026-12-13: "a new or revolutionary way to fetch texts extremely fast ... or find a
      way to fetch text with jobs in all instances possible"). Done (CHANGELOG 2026-12-13, evening): Workable's come
      with its list, and the run reads eight sites' texts at once, one page of each. Which systems send texts with
      their lists: Ashby, Lever, Recruitee, Personio, Teamtailor, Workable, and every public board that does. Not:
      Greenhouse (with `content=true` its largest boards answer 12 to 17 times as much, and whole again at every
      change), SmartRecruiters, Breezy, Workday, each read a page a job. Since that night every board's texts but
      Workday's are read all the time by the describer, 24 sites at once, a page at a third of its cost (CHANGELOG
      2026-12-13, night). For the owner:
      - **Most of the waiting texts were jobs outside Europe, shown to everyone**: 21,317 of 22,475 were Workday's
        (production, 2026-12-13), in places the run cannot read ("2 Locations"). Since 2026-12-13 late its lists
        are asked for the countries people picked, each job in its country (owner: "yes ask workday per
        country"; CHANGELOG). Checked after the deploy (server_db, 2026-12-14): about 20 Workday jobs an hour
        stored since, 3 or 4 in no country, most read in 1 to 5 minutes. The 8,986 still waiting were one hour of
        12-13 (13:00 UTC, read whole): the next deploy deletes the 7,541 in no country never read (owner: "discard
        them for now"; CHANGELOG 2026-12-14). Not yet looked at: whether the "refused us (429)" line rose; the
        placing asks a board once more for each picked country that holds a job named "2 Locations".
      - **For the owner: 11,151 Workday jobs in no country from that same hour have their text**, so everyone is
        shown them, and 6,742 alerts were sent for them: AdventHealth, Parsons, Spectrum Health, Northwell, and
        some European employers' (Mango, MBDA). Nobody holds one otherwise (no bookmark, application, skip or
        document). The owner (2026-12-14): "keep the jobs in for now", and find another way to tell their country
        or continent. Measured on server_db that day, none of what is stored tells it:
        - their texts: 30% of them say "City, ST", a US address or American hiring terms (E-Verify, 401(k),
          protected veteran), and so do 1.5 to 2.3% of jobs known to be in Europe (LinkedIn's and the boards');
        - their own address (`/job/<location>/`): a hospital's name, mostly ("ADVENTHEALTH OCALA"), 1,918 US;
        - their company's other jobs: wrong, as the only ones placed are the misread ones (AdventHealth's 24 are
          all "in Europe", MUSC's 248: "Florence", "Lancaster").
        What does tell it is Workday's own: each company's list of countries, read with its first page on every
        run since 2026-12-13 late (a company listing only the United States has every job there), and maybe each
        job's details, read for its text (not seen: Workday refuses the laptop). Built 2026-12-14, night (owner:
        "yes build it, and fix the place reader too"; CHANGELOG): a company whose list holds one country has its
        jobs there, stored ones moved as its board is asked; and the reader reads a US state and the one country
        a place ends with first, so "CT - Hartford", "Dublin, Ohio", "Paris, TX" and Helplavoro's "Porto
        Sant'Elpidio (FM), Italy" read right: 3,617 of production's postings change country on the deploy, 2,861
        out of Europe. After it, check the run's line ("put in their company's one country") and how many Workday
        jobs in no country are left; the companies listing several countries are not placed, and each job's
        details may still say its country (not seen). Profession's jobs abroad (74, "Svájc, Hungary") were in
        Hungary too, its reader adding Hungary to every place: in the country their page gives since 2026-12-14,
        night, last, and the stored ones moved by the deploy (CHANGELOG). Net-Empregos' jobs abroad (545,
        "Outros Locais - Estrangeiro") were in Portugal: since 2026-12-14 after midnight in the country their
        zone or title names, 429 of them, the stored ones moved by the deploy (CHANGELOG). 7cf1b19's re-read ran
        on production (its counter, `corpus.read_places.b2acadda858fdc35`).
      - **lxml** builds the pages' trees since 2026-12-13 late (owner: "add lxml"): a page's text 31 ms of
        processor to 2.3, the same text on 411 pages; 24 readers fill 0.55 of a core where they filled 0.9. Not
        compared on LinkedIn's live pages (it refused the laptop); after the deploy LinkedIn's texts were read as fast
        as its jobs were found, every hour (server_db, 2026-12-14). A page holding a control character raised
        instead (netempregos' list, every run): fixed 2026-12-14 (CHANGELOG). Since 2026-12-14, later, a page the
        describer cannot read fails alone, and a company page's error is no longer taken for a refusal (CHANGELOG).
    - **Recruitee's job lists need a token from 2027-02-10** (docs.recruitee.com, authentication): each company
      makes its own (`X-Careers-Sites-Token`), and a list asked without one answers 401. Its 786 boards stop then
      unless Recruitee gives a reader like this one a way in: worth asking Recruitee before February.
    - **web3.career and Adzuna store nothing with their keys set** (2026-12-13; none ever, in production). Since
      the next deploy, Admin says why for each: Adzuna every country's refusal, web3.career an answer with no jobs
      in it. The server's log says it now:
      `grep -h "harvest: by source" logs/harvester.log | tail -1` (listed/new per board), and
      `grep -hE "adzuna|web3career" logs/harvester.log | tail -20`. Or each key in its own file in the laptop's
      `certificates/`, to try them here. Adzuna asked no country at all from 2026-12-13 19:45 UTC, its own list
      replaced by the run's: fixed 2026-12-14 after midnight (CHANGELOG), so its key is tried on the next deploy.
      web3.career gave no reason in Admin on 2026-12-14, so its answer holds jobs and none are kept: in countries
      nobody picked (its newest 100, anywhere) or past the window; the log's "harvest: by source" line tells
      which (listed, against new). Not seen here: no token on the laptop. The server's line that afternoon said
      `'web3career': '0/0'`: it listed none, so its own reader drops every job, older than its window or without
      a link; since 2026-12-14 evening it warns which, with its newest date (`grep -h "web3career: none"
      logs/harvester.log | tail -1`), and Admin says what every quiet board's last read did (owner: "yes add the
      listed-but-none-kept line to Admin"; CHANGELOG). After the deploy: read that line, then fix its window or
      its date reading. Adzuna asked nobody on the new code too (`0/0 in 0.1s` at 17:15): most likely
      `ADZUNA_APP_KEY` is not in server.env, its reader stopping before asking and Admin asking only for the ID;
      Admin names the missing key since 2026-12-14 evening (CHANGELOG). **The owner: check
      `grep -c '^ADZUNA_APP_KEY=.' certificates/server.env`** (1 = set). It printed 0 (2026-12-14 night): **the
      owner adds `ADZUNA_APP_KEY` to server.env** (developer.adzuna.com, beside the ID). web3.career's warning
      that night: 100 jobs, all older than its day's window, the newest 37 hours old, while its site showed
      four from 4 to 18 hours: its API runs a day or more behind. Window three days since (CHANGELOG
      2026-12-14 night); after the deploy, Admin's sources should show jobs found under it. It did: 2 the next
      morning, its last read listing 4 inside three days, 3 of them in countries nobody picked.
    - **web3.career at the hour a job goes up: waits for the owner's reading of its terms** (2026-12-15). The site
      adds 8 to 11 jobs a day, every sector (its sitemap: 11 dated in the last day, 71 in a week; the API's
      "103,974" is everything it ever listed). The free API already covers every sector (its `tag` only narrows)
      and has no fresher form, no paging and no date to ask from (docs.bondex.app). `sitemap4.xml` lists every
      job page with its date, the newest minutes old, and robots.txt allows it; each page carries a JobPosting
      (title, company, place, pay, date by the day, its whole text). Its terms (`web3.career/legal`) are behind a
      Cloudflare check for any reader but a browser, so not read here. **The owner: read web3.career/legal in a
      browser** and say whether its pages may be read by a program; if so, its sitemap read like karriere's, a
      day sooner and every job, and the API's link rule (`apply_url`) no longer applies.
    - **Workday's jobs whose address names no country either** (2026-12-15): 10,299 open, shown to everyone,
      mostly American hospitals and campuses ("ADVENTHEALTH-OCALA", "Memorial-Regional-Hospital",
      "High-Point-University"). Each new one is placed by its details' country as its text is read, since
      2026-12-15 (owner: "build the workday details country reader too"; CHANGELOG); the form of that field
      was not seen here, so both are read. The ones already read stay as they were: a details read each, at
      Workday's 429s. After the deploy (2026-12-15) no Workday text waited and the runs read 1,380, 308 and
      113 (CHANGELOG). The 10,150 open ones read before stay in no country until they leave with the shelf
      life; a details read each would place them sooner, if wanted.
    - **Workday's jobs are stored with their text or not at all** (2026-12-16; owner: "can we not just
      permanently fix it"; CHANGELOG): read the moment the company's list answers, in its session, so none
      waits for a later run to open one again. From 21:00 UTC on 2026-12-15 85 had waited two to ten hours,
      every text on the platform past the hour, while the runs reached 20 to 100 of Workday's 2,783 companies
      instead of 1,100 to 1,600. **After the deploy (08:30 UTC, 2026-12-16):** no Workday job stored since has
      waited. The 9 past the hour at 11:47 were all stored before it, and their companies' lists no longer offer
      them inside the window, so nothing will read them: Admin's *Give up* takes them out. **Workday's refusals,
      from the server's log** (owner): from 20:48 UTC on 2026-12-15 it refused most of the server's asks until
      10:46 the next morning: 2,201 to 2,513 of its 2,783 boards not answered at the first ask a run, up to 827 of
      them refused again, and 271 to 584 read. It answered two runs (1,126 and 1,119 read, the second with the
      night's 2,021 texts) and refused again from 11:17. A board not answered is asked again after the rest, so a
      run sent some 3,000 asks that were not answered.
      **Open, for the owner:** asking Workday nothing more in a run once it refuses (a few dozen refused asks a
      run instead of some 3,000), measured by the hours a day it refuses, before and after.
    - **A board waits for another only while it finds a duplicate and inserts** (2026-12-16; owner: "we also
      have some interesting limits or issues arising in other sources too lets fix those as well"; CHANGELOG).
      Every job's text was written inside the one lock the boards store through, 85% of storing it, so every
      board waited for every other's: Arbeitsagentur's pages took 7.5 s where its site answers in 1.3, its read
      ran out of the run's share at page 35 every run since 2026-12-15 08:28, and Arbeitnow's at its 14th to 24th
      of 30. **After the deploy:** from server_db, a job's storing time inside the lock (first_seen_at of one
      batch, as measured) and whether Arbeitsagentur's and Arbeitnow's reads reach their end (`swept_at`, the
      `stopped` line gone from Admin). If Arbeitsagentur's still does not, its read goes on from the page it
      stopped at, rather than from its newest again (its list can be asked for any page).
    - **Jobbird read again, its newest three sitemaps** (2026-12-16; CHANGELOG): stopped from 08:04 that day, its
      question of which listings were stored grown to 17.6 MB, past MongoDB's 16 MB, when it dated some 90,000
      older listings anew. Asked 10,000 at a time now, and only its newest three sitemaps read, its jobs being in
      the order of their numbers.
    - **Run the crawl seed on the server: it has never run there** (production, 2026-12-13). No family's boards
      were stored or given up in bulk: Workable's 11 were all stored by 2026-11-09 and none is marked gone, and
      Greenhouse's 2,256 came a few dozen a day from postings' links. So the 14,294 boards Common Crawl lists
      (Workable 3,664, Workday 2,748, Personio 2,005, Greenhouse 3,037, ...) are not read. The commands are in item
      56 ("2026-11-23, midnight"): its dry run first, and it reads the newest crawl by itself. Its first try
      (2026-12-13) stopped at Common Crawl's first 503, "busy"; it now asks again, up to about eight minutes for
      one file, so run it again after the next deploy. Every board stored
      is asked each run now (all ten families in the last hour), and those marked gone are gone: eight of
      Greenhouse's 29 asked, each 404; Workday's 21 are the tenant-only kind learned before 2026-11-23.
    - **More of Europe's jobs** (owner, 2026-12-12 afternoon: "other sources in europe that can get us more jobs per
      country because they have popular sites and a lot of jobs we miss"). Surveyed that day, nothing built:
      - *With a credential:* **VDAB** (Flanders' public employment service): an API of every vacancy and what
        changed between two moments, 2,000 asks a minute, on a partner agreement: an account at
        developer.vdab.be, then the agreement asked of api.coe@vdab.be (whether it needs a Belgian company number
        or a fee is unknown); 26,000 to 52,000 vacancy changes a week. **ITJobs.pt** (Portugal, IT only): a free key
        sent to an email at itjobs.pt/api.
      - *Large private boards whose sitemaps are open to crawlers*: karriere.at, Jobbird, eJobs.ro and Helplavoro
        built on their consent (above). Smaller ones in Croatia, Slovenia, Estonia and Romania not built: **their
        owners' database right applies** whatever robots.txt allows (CV-Online Latvia v Melons, C-762/19, 2021), so
        each needs its consent first, as these had. (2026-12-30: ten more built on the owner's word: item 76.)
      - *Walled or closed:* Jobat, Nationale Vacaturebank, jobs.bg, kariera.gr, profesia.sk, cvbankas.lt,
        duunitori.fi, apec.fr (bot walls); UWV, Jobnet, AMS, Töötukassa (no reading API). Finland's KEHA needs a
        VAT number.
    - **A job listed again after its first row aged out** (21 days, `corpus_retention_days`). Profession re-dates an
      ad every six days and lists it again at 21 (167 came back as new on 12-11, their first rows gone); Greenhouse
      boards such as Accel Schools list the same role at the same school again every one to three weeks, held as the
      first while it is held, and stored at the board's next change once it is not (19 to 70 hours late, never past
      the 72-hour window). Ways: leave it (advised: it is mostly the same job again); never bring a re-listing back;
      or let a re-listing make the held row new again, which shows the same role every few weeks.
    - **France Travail's partner offers** (`offresPartenaires: true`): other boards' ads it lists, some of them
      boards read already. Not read; their number unmeasured.
    - **Choisir le service public**: three ways, none easy. Its feed (20 newest, no employer or place, each offer's
      209 KB page to read); its list (53,044 offers, no dates, ordered by last update, so new cannot be told from
      changed without the pages); data.gouv.fr's weekly file (150 MB, Licence Ouverte 2.0, a week late). Advised:
      the weekly file only if France's public jobs a week late are worth it to the owner.
    - **Himalayas** is keyless and its allowance shared by every keyless caller (a 429 came here at an uncached page
      after ~850 asks in 16 minutes of measuring). A run asks ~24 pages. If Admin shows a 429 there, a key from
      Himalayas, its terms read first.
    - **Not measured by the check from the laptop**: Personio (560 of 651 boards refused its burst), arbeitsagentur
      (its search refuses the laptop, 403, while production stores thousands a day), hzz (down since 2026-12-10). A
      check that asks fewer boards at once would measure the first.

72. **The Jobs page and the map at 2.1 million jobs** (owner, 2026-12-12: "issues with being stuck on the jobs page
    and its not loading either on desktop"; the map's search "should happen fast"). Built: CHANGELOG 2026-12-12,
    night. For the owner:
    - **Done: a list is its newest 5,000**, whatever the time asked, set in Admin (`list_most`; owner: "5000 is
      fine lets keep it in admin to change, but ideally its enough for us to store all the jobs every day").
      Raising it costs about 84 µs a job, 190 µs with a score picked. In production every active account's last
      24 hours is whole under it: 0 to 2,543 jobs (2026-12-12).
    - **Done: a list of many words in many countries** is asked in groups of under 200 ranges of the words index
      (words × countries, 248 for one account), which the database still reads newest first and stops; past 200 it
      read every match, 7.5 s in production. 9.6 s to 0.8 s on the copy (CHANGELOG 2026-12-12, late night). The
      200 is the database's own setting (`internalQueryMaxScansToExplode`), left as it is on the shared server.
    - **Done in part: a list with a score picked.** What is kept is the list's scores alone (`fit.fill` lets go of
      a job's once it leaves the list): 1.19 s to 0.84 s with 50,055 kept. Left: the score's features are still
      brought to every job of the list, 345 ms of it. Every lookup costs about 70 µs a job in the engine a list
      read runs in, whatever it finds; the ways tried and refuted are in the CHANGELOG.
    - **For the owner to know: the map's score filter shows the jobs of their list as it is now.** Before, it also
      showed jobs that had left the list in the three weeks before, while their scores were kept.
    - **Done: the map's search finds a word in its forms and at the end of a compound** ("nurses": "Nurse";
      "entwickler": "Softwareentwickler"; "vezető": "Áruházvezető"), and no word it only starts ("nurse" is no
      "Nursery"). "software developer" 1.06 s to 456 ms on the copy (CHANGELOG 2026-12-12, midnight). The text
      index it replaces found "nurses" in 101 of 5,615 nurses' jobs.
    - **For the owner: a broad word on the map** ("manager", 146,880 jobs on the copy) is still about 2 s: every
      job with it is read to count it by place, while the map says it is searching. Counts kept by word would
      answer at once, as a second way of counting the map: not built.
    - **No open job waits for its words** in production (`terms_at` empty: 0, 2026-12-12, the owner's go-ahead).

73. **Jobs at once, and the installed app's opening** (owner, 2026-12-15: "make the first jobs load instantly";
    "a purple wheel spinning faster as the app loads in, and underneath it says mahoraga"). Built: CHANGELOG
    2026-12-15, afternoon. For the owner:
    - **Done: Jobs drawn from the device**, their account and the first page of their list, the fresh ones in their
      place a moment later, new jobs marked New. A first card at 435-531 ms against about 1,000 on a slowed phone,
      before the server's own time, which the wait no longer includes.
    - **For the owner to know: the list can change within a second of opening**, as the fresh one replaces the one
      kept from last time. The page already did this within a visit; from one visit to the next more has changed.
    - **Done: the count in the heading runs up from 0** to the list's length in 0.7 s as Jobs opens.
    - **Done: the opening screen**, the purple wheel turning, "Mahoraga" under it, in the installed app only. Dark until
      2026-12-27; in the page's own theme since, and the phone's launch screen light.
    - **For the owner: the phone's own launch screen** comes before any page and shows the app's icon, the purple
      square with the white wheel; it cannot turn. It would match the opening screen with a purple wheel on the light
      background (the brand kit has none yet) as the manifest's icon, but Android uses the same icon on the home screen, so the app's icon would change there too. Phones
      already installed take a new icon when Chrome next updates the app. Not done: a brand choice.
    - **For the owner: a browser's badge** (Brave's, Chrome's) on the icon and at launch comes from a browser that
      adds the site as a shortcut instead of installing it. Only an app in the Play Store (a Trusted Web Activity)
      removes it there; App Store and Play were deferred (2026-12-08).
    - **For the owner: an offline copy of the site** (the service worker keeping the page and its script) would
      take the page's own fetch off each opening, about a tenth of a second on Wi-Fi and more on a phone network,
      and let the app open with no connection. Its cost: after each deploy, the app opens once more on the old
      version, and a page that loads its file later (the map, Admin) needs handling when that file is gone. Not
      built.
    - **Done (2026-12-16): the list opened on is not faded as loading** while it is read again, and **tabs swiped
      side by side**, 0.21-0.31 s from the finger lifting to the page still, against 0.32-0.39 (CHANGELOG
      2026-12-16, afternoon). Still to see on a real phone.
    - **For the owner: the count runs up from 0 each time Jobs opens**, coming back to it from another tab too. Kept
      as built; once a visit is a small change if wanted.

74. **One daily email for everybody, a way off the list, and a request for a review** (owner, 2026-12-22: "daily
    messages about jobs to people that have signed up, even on the free plan"; "ask users after 3 days ... to
    leave us a review on trustpilot"). Built: CHANGELOG 2026-12-22. For the owner:
    - **Done: the review request approved** (owner, 2026-12-22: "perfect ... we can use it for real"), after two
      previews. **For the owner: switch it on in Admin → Emails** when it is to go; it goes within a minute to
      everybody on the list who finished setup 3 days or more before (10 accounts that day), then to each new one
      3 days after setup. The 12 accounts that confirmed and never set up get none: say if they should.
    - **Done 2026-12-22: the Terms (5.1) and the Privacy Policy (3, Emails; Zoho's line)**, `LEGAL_VERSION`
      2026-12-22. Existing accounts were not emailed 30 days ahead (Phase 12, 8: no tool to email everybody).
    - **For the lawyer's read** (Phase 12, 6): whether a request for a public review counts as advertising by
      email, which Hungarian law (Grt. 6. §) allows only with consent given beforehand. Every one has the way off
      the list; none is sent to anybody already off it.
    - **On the first morning after the deploy**, every account on the list with something new on its Jobs page
      since the day before gets its first daily email: up to the 22 active accounts of 2026-12-22, where 1 got
      one before.
    - **Set in code, and why** (CLAUDE.md §5): three days before the review request (`ASK_AFTER`), 20 jobs an
      email (`DIGEST_LIMIT`), 50 emails a day kept for sign-up mail (`KEPT_FOR_ACCOUNTS`), the Trustpilot page
      and the name it lists the app under (`REVIEW_URL`, `LISTED_AS`). Left in code: each is your decision of
      2026-12-22 or follows from the mailbox's cap, and none is expected to change often. Any can move to Admin.
75. **The share model: each plan sees a share of the new jobs at once, the rest after its wait** (owner, 2026-12-23:
    "the 1 in 5 and 1 in 2 models are great"; "fork this talk to a new chat so there we can build the model and make
    sure that anything it touches is not broken either since this is a big change"). Free sees one in five new jobs
    at once and Starter one in two, picked at random, never by fit; every job reaches them after their wait (Free
    168 h, Starter 72 h); a member sees every one at once. **Built 2026-12-23 (CHANGELOG, "the share model") and
    pushed 2026-12-24 (1ef0d73). "Posted" on every plan, 2026-12-24 (CHANGELOG, "Posted" means the same on every
    plan), not yet pushed.**
    - **Already in the tree** (CHANGELOG 2026-12-23, last): the settings `free_one_in` (5) and `starter_one_in` (2),
      read by `libs.membership.one_in` (1 for a plan with `early_jobs`; 0 is none at once, 1 every one); their
      controls in Admin → Subscriptions, which refuse a negative value and a Starter share smaller than Free's; the
      pricing's `shares` and the cards' `share` line; the Terms' plans paragraph (`free_share`, `starter_share`,
      filled by `libs/legal/documents.py`), `LEGAL_VERSION` 2026-12-23.
    - **Built:**
      - A number drawn at random for every job as it is stored (`CorpusJob.lot`), and given by the deploy's schema
        step to every job already kept (`libs.corpus.repository.draw_lots`: 2,100,000 in 45 s on the
        production-size copy, 2 to 3 s on a run that finds none): one field, so a job is in a share or not the same
        way on every read and every device.
      - One rule (`libs.membership.Arrival`) everywhere a plan's wait decided what it sees, "in its share, or older
        than its wait": the Jobs list, its counts and what is new on it, the map's list, the Jobs page's way up
        (`/feed/waiting`: the jobs outside their share), a job's text, marks and documents asked by its number,
        the daily email, the notifications (Starter's share at once, the rest after its wait; Free has none) and
        the pricing cards. `delay_hours` and `jobs_as_of` are gone, so nothing is left on the old rule.
      - The Jobs page with it, at 2,100,000 jobs, busiest account: a member's list 167 ms, Starter's 187 and
        Free's 208, under the 300 ms of CLAUDE.md §0. A plan that waits has its share of the new jobs read from an
        index of its own (`open_terms_newest_early`, the half of the open jobs any such plan can see at once), and
        the rest of its list as a member's is read. As one question of the words index, the first version here,
        Free's took 271 ms: the database walked past every new job outside the share (owner, 2026-12-23: "i don't
        know why we get speed issues there"). On a wide search a plan that waits is now the faster (eight of the
        commonest words across Europe: Free 288 ms, Starter 233, a member 315).
      - Tests of what a person sees: a plan's share near its figure over 400 jobs and the same on each read; a job
        outside it there after the wait; a share of 1 and of 0; a member sees all; the email, the map and the
        notifications on the same rule.
      - **"Posted" on every plan (2026-12-24;** owner: "add the filters to free and starter too so we have 24 hour
        filters as well and users can see those jobs coming in"). A plan that waits is offered every time under
        "Posted", and its Jobs page opens on the last 24 hours as a member's does: its share of the day's jobs.
        At 2,100,000 jobs, busiest account, Free's 338 of a member's 1,690 in 50 ms and Starter's 844 in 77,
        where a member's takes 124 and each took 214 and 186 for the whole list it was given before. Only a plan
        the operator gives no share (`free_one_in` 0) is still offered no time shorter than its wait
        (`Feed.delay_hours`). Tested through the storing path and the page's own route: each plan's share of 400
        incoming jobs, the same for every account of a plan, each kept by its number and no other.
    - **Waits for the owner:**
      - **Free's list is still 38 ms over a member's on the busiest account** (14 ms on an ordinary one): its
        share is read apart and then again by number, and the index of the half holds Starter's jobs too. An index
        of the quarter beside it reads Free's share in 44 ms for 61 there, 17 ms of the 208, for one more index on
        every job stored. Not built: say if you want it.
      - **A free or Starter account's Jobs page now opens on its share of the last 24 hours**, where it opened on
        its whole list: "Posted" as everybody's opens (2026-11-07), "Any time" one tap away and kept once picked.
        With a narrow search that share can be no job at all, and the page says to choose a longer time. The
        jobs whose wait ended are under the longer times ("Last 2 weeks" and "Any time" on Free), in the daily
        email and by their link, not on the page as it opens. If a plan that waits should open on "Any time"
        until its person picks a time, say so: it is the default of `JobFilters.since_hours`, by plan.
      - **On the day it deploys** a free account's Jobs page gains about one in five of the last week's jobs at
        once. They are not counted as new, emailed or notified: a member's list had them already. The schema step
        says "corpus: N posting(s) given the number that says which plans see them at once": N is every stored job
        the first time.
    - Nobody was on Starter when it lost match scores and gained cover letters (owner, 2026-12-23: "no one is
      signed up on starter so its fine"). Each paying account is emailed 30 days before a new `LEGAL_VERSION`
      (Phase 12, 8): there is still no tool to.

76. **More countries, and who has to be asked** (owner, 2026-12-28: "serbia, belarus, ukraine, turkey, latvia, estonia,
    moldova ... more german jobs or austrian jobs, or croatian jobs"; 2026-12-30: "build all the ones we can actually access
    today ... leave any that we need requests for"). Eleven built (CHANGELOG 2026-12-30). **Waits for the owner:**
    - **The right in a database is still its maker's**, whatever robots.txt and terms say (item 71, *CV-Online Latvia v
      Melons*). The ten private boards built were built on the owner's word, not on theirs. Each is one line to take out, and
      one that writes to us should be taken out the same day.
    - **Ask first; their terms want it in writing:**
      - *Alma Career, one message for six sites:* MojPosao (Croatia, the largest there), mojposao.ba (Bosnia),
        vrabotuvanje.com.mk (North Macedonia), CV-Online (Estonia, Latvia, Lithuania), dirbam.lt.
      - *CVKeskus.ee, CVMarket.lv, CVMarket.lt:* one owner. **Its terms claim 10,000 euros for each automated query.** Some 50
        of its pages were read on 2026-12-30, before its terms were; none since, and none must be without its consent.
      - *Infostud and HelloWorld.rs* (Serbia); *jobber.md* (Moldova: it publishes a whole feed, `/feed/`, so the easiest yes),
        *rabota.md, lucru.md, delucru.md* (Moldova); *praca.by* (Belarus); *DOU, happymonday.ua, jobs.ua, novarobota.ua*
        (Ukraine); *derStandard, jobs.at, Ländlejob* (Austria); *yourfirm.de, get-in-it.de* (Germany); *posao.hr, oglasnik.hr,
        adorio.hr, freelance.hr* (Croatia); *Optius* (Slovenia); *secretcv.com, elemanonline.com.tr* (Turkey).
    - **Closed to a program, so only a feed from them would do:** work.ua, robota.ua, dcz.gov.ua, trud.com; eleman.net,
      yenibiris, İŞKUR, isbul.net, kariyer.net, isinolsun; heyjobs, jobware; HeadHunter's API; hokify and service.bund.de
      (robots.txt); Töötukassa.
    - **Serbia, Belarus, Ukraine, Turkey and Moldova are read by nobody until somebody picks them**, LinkedIn there too: in a
      day it lists 622 jobs in Turkey, 124 in Ukraine, 16 in Moldova and 3 in Belarus (2026-12-30).
    - **The larger gain that needs nobody's permission is still the crawl seed** (item 71): employers' own boards, 14,294 of
      them, which had never been added on the server on 2026-12-13.
    - **Set in code, and why** (CLAUDE.md §5): the newest 1,000 of willhaben and JobLab, the ten seconds and the one second
      between pages (`libs/corpus/site_limits.py`): each is what the site bears, not what an operator would choose. How far
      back each board is read is in Admin, as every board's is.

## Phase 9 — MongoDB instead of Postgres (added 2026-10-30)

**Why.** The owner's decision: users, their logins and everything stored about them live in MongoDB
Atlas (cluster `mahoraga`, Free tier). SQL is removed completely: Postgres, SQLAlchemy, Alembic and
their 58 migrations.

**Decisions (owner, 2026-10-30)**

- **Accounts only are copied.** People, their logins, settings, words, uploaded documents and
  profile files, credentials, push subscriptions and the operator's settings all move. Jobs do not:
  the harvester collects them again within hours, and applied and hidden marks are lost.
- **Free tier (M0).** Its limits shape the design, quoted from Atlas's docs on 2026-10-30:
  - 0.5 GB of data and indexes;
  - 100 operations a second;
  - 10 GB in and 10 GB out per rolling seven days;
  - 500 connections;
  - the cluster pauses after 30 days with no connections.
- **The switched-off model is saved in git, then removed.** It is under the tag `model-on-postgres`
  (CLAUDE.md §3).

**Design**

- **Driver and setup.** `pymongo`, synchronous like the code it replaces. There is one client per
  process, `libs.db.database()`, read from `MONGODB_URI` and `MONGODB_DB`. UUIDs are stored in the
  standard form and datetimes are timezone-aware.
- **Collections.** There is one collection per table that live code still reads, and the old
  primary key becomes `_id`. Numbers the site shows or links to (jobs, builds, notifications,
  messages, documents) stay integers, issued by a `counters` collection. Old-model tables and
  columns are not carried over.
- **The schema lives in `libs/db`.** A dataclass per collection holds its fields and their defaults,
  and each collection's indexes are declared beside it. `ensure_schema()` replaces Alembic: it is
  idempotent and runs when a service starts.
- **Matching runs in the database.** The jobs page used to pull up to 2,000 postings into Python, and
  alerts up to 10,000. Across the internet that is megabytes per page load, which breaks both the
  300 ms budget and the weekly transfer limit. The green words become one server-side regular
  expression over the title and the first 2,500 characters, and only matches come back.
  *2026-11-02:* over the whole description, and only the words found come back, not the text
  (431–451 ms against 491–500 ms locally, 459 jobs found against 400).
- **Writes are explicit, with no request-wide transaction.** Each write is atomic for one document.
  The few changes that must land together use a transaction.
- **Tests run on a local `mongod` 8.0.34**, the version Atlas runs, as a one-node replica set. They
  never run against Atlas.
- **Gates.** "`alembic upgrade head` from empty" becomes "`ensure_schema()` on an empty database".
- **Switch-over.** A one-off script copies the accounts out of the VPS's Postgres. Then the
  `postgres` service, the volume and the nightly `pg_dump` go. The nightly backup becomes
  `mongodump`, and Atlas's daily snapshots are switched on as a second copy.

**Done when** no file imports SQLAlchemy ✅, the six gates pass on MongoDB ✅ (2026-10-30), a copied
account keeps its login, words, documents and settings ✅ (tested against a Postgres built from the
tag), and the jobs page answers in under 300 ms against Atlas — 337–451 ms measured from the owner's
machine, which depends on the region (owner's item 8).

## Phase 10 — the membership, through Stripe (added 2026-11-11)

**Why.** The owner's decision: one subscription, seven days free and then billed automatically. Since
2026-11-12 the site is everybody's: a free account signs up with no card, sets up its search and uses every
page, seeing each job a week after members do, with no CVs, cover letters or alerts; the membership adds
those, and is picked after the email link, before setting up, or later.

**Built (2026-11-11 and 2026-11-12, CHANGELOG):** the one rule for who has a membership
(`libs/membership.py`), asked by the Jobs page, the documents and the alerts; the password typed twice and the
privacy-and-cookies box at sign-up; the plan picked on the landing page's two cards after the email link and
before setting up, nothing past it until it is; Stripe's own checkout inside the page (embedded); Stripe's
portal from Settings; Stripe read whole on its webhook
and when a person comes back; the account's membership fields; Admin's Membership column, card and *Free
access* switch, which holds what Stripe charges while it is on; an account's Stripe customer deleted before
the account; the trial's length and the free plan's wait in Admin. Jobs stay thirty days, for everybody.

**Tried on Stripe's test mode, 2026-11-11 (CHANGELOG, evening):** seven runs and 76 checks in a real browser
with real webhooks and test clocks: the trial, cancelling in it, the first payment, a renewal, cancelling
after, a failed payment paid in the portal, one never paid, coming back, and an account deleted while
paying. **2026-11-12:** the site's own form, signing up as a member, a card asking for the bank's check, and
free access on and off in a trial and over a failed payment (CHANGELOG). `tests/test_billing_stripe.py`
re-checks Stripe's part for every `stripe` upgrade.

**Decided (owner, 2026-11-11):** every account that exists at the deploy gets free access, once
(`libs.membership.free_for_existing`). **(2026-11-12):** the free plan above; the trial only with the
membership's card; jobs kept thirty days; alerts are members'.

**Waiting on the owner, for live (deploy/SERVER.md step 9; the account is Mahoraga's own, owner 2026-12-17).** Item 1
done by the owner on 2026-12-17 ("i've already done the setup for it all"); what is left of it is after the deploy,
below:

1. In it: a restricted key with the eleven permissions of step 2 (each plan's price is then made from Admin), the
   webhook endpoint, the portal (activated in the dashboard, as the sandbox's is), failed payments retried for two
   weeks and then cancelled (Terms 8.6, `PAY_WITHIN_DAYS`), and the trial-reminder and receipt emails. Then the
   three values in `certificates/server.env` and a deploy of every service. Adaptive Pricing stays on (owner, 2026-11-12). Its **Branding** (Dashboard →
   Settings → Branding: the purple, the background, the logo) is how the checkout in the page looks.
2. Optional, each a Stripe setting rather than code: VAT through Stripe Tax, a yearly price. (Promotion codes are
   Admin's since 2026-12-17, below.)

**Done when** the first real member has started a trial on the live site and cancelled it in the portal
without being charged.

**Prices, codes and affiliates from Admin (2026-12-17, CHANGELOG, afternoon).** Built: *Change price* makes each
price at Stripe and sets the portal; a dearer plan is charged whole at once and a cheaper one waits for the month's
end (owner); Admin → Codes makes discount and affiliate codes; an affiliate, switched on by an admin, has a link and
a page with their sign-ups, earnings and payouts; the Terms, the Privacy Policy and new Affiliate Terms
(`/affiliates`, approved by the owner 2026-12-17) say all of it. The owner's, after the deploy that carries it:

1. After the deploy: step 2's key check (`python -m services.api.billing_routes`, which names any permission
   missing), then *Set it as the Terms say* once.
2. Email existing accounts 30 days ahead of the Terms of 2026-12-17 (habit 8, Phase 12), and a lawyer's read of
   Terms 8.4-8.10 and the Affiliate Terms.
3. Once the server's prices are in Admin (the deploy's log: "plan price(s) moved from server.env"), take
   `STRIPE_PRICE_ID` and `STRIPE_STARTER_PRICE_ID` out of `certificates/server.env`, `deploy/compose.yml` and
   the template, with `libs.membership.prices_from_environment` and its schema step.
4. The statement reads every paid invoice of two months from Stripe each time it is asked: a second or two at
   hundreds of members, slow at tens of thousands. Then search Stripe by the subscription's code mark instead.

## Phase 11 — alerts of their own, and reaching the phone (added 2026-11-17)

**Why.** The owner: alerts "based on keywords (that they personally select, one or more), locations, cities,
companies, match score, and job sites", named, in a tab of their own, for Starter and Member; then reaching people
"even when they are off platform", ideally as a phone notification from the web app installed "through chrome as a
mini app", "without making an actual apk or ios app". For hundreds of accounts sending constantly, at virtually no
load.

**1. Setting them up ✅ built 2026-11-17 (CHANGELOG, night).** The Alerts tab; `libs.alerts` (one pass a minute for
everybody, 0.74 s where the per-account way spent 19.6 s on 500 accounts); "My search" for every account; the email
grouped by alert; Starter's three days kept. And ✅ built 2026-11-17 (CHANGELOG, late night): saving an alert says
what it *would* have found in the last 7 days, asked as a pass asks (`libs.alerts.would_have_found`).

**2. Reaching the phone ✅ built 2026-11-17 (CHANGELOG, late night), less the measurement on a phone.** Web Push
(`services/notifier`, `web/public/sw.js`) reaches Chrome and Firefox on Android and every desktop browser,
installed or not, and an iPhone or iPad from iOS 16.4 once the site is added to the home screen and opened from
there. Built:

- The manifest's icons, the brand kit's (`branding/build.py` writes the site's copies): Chrome's own check finds
  nothing missing and offers to install, where before it found two icons missing.
- An "Install the app" button on the Alerts page, from the browser's own offer (`web/src/install.tsx`), and Share →
  Add to Home Screen said in words on an iPhone or iPad. ✅ 2026-11-17, last of all: asked of a phone for Starter
  and Member until the app is opened from a home screen (`POST /account/app`): a sheet once a visit with why and
  how, and "Get the app" up top and in More (owner: "in front of users until they do install it"). ✅ 2026-11-18:
  asked until the app is on *that* phone, not once on any: a deleted app is asked for again. The account's flag
  and `POST /account/app` are gone; Chrome on Android tells (`related_applications`), an iPhone's browser asks.
- The notification's icon and its status-bar badge, and a tap that takes the open tab, or the installed app, to the
  job (the worker takes charge of the tab at once).

**Open:** measured on a real phone before it is claimed anywhere: a notification on a locked Android phone and a
locked iPhone, each through the installed app, and the time from a job's text being read to the phone buzzing. The
pass runs a minute apart (`libs.alerts.EVERY_SECONDS`), so the expectation is about a minute; no phone has said so.
The first deploy could not have said so: the server had no push keys, and every "Turn on notifications" failed
(2026-11-18). The platform now makes its own pair (CHANGELOG, 2026-11-18); after that deploy, notifications are
turned on again on each phone before it is measured.
Nor did any alert read a job: the pass never wrote its first cursor (fixed 2026-11-18, evening). Each phone now
has "Send a test" to check it in seconds.

**Set up inside each alert ✅ 2026-11-19 (the owner).** Where an alert sends is set up in its own form, and its
switch is the only on and off: no pause, no "Turn on notifications", no Telegram apart from the alerts (CHANGELOG).
**Open:** `User.active`, the pause, is declared and read by nothing. Retire it (RETIRED, and the `active=` the tests
still give) in the next change deployed after that one, not with it: the notifier still running while that deploy
prunes asks for `active: True`, and finding nobody it would pass over the jobs it read without alerting anyone.

**Not planned:** a native app; a Telegram channel per alert (owner, 2026-11-17: one chat, each card headed by its
alert); an email per job (the mailbox's daily cap).

## Phase 12 — the legal pages (added 2026-11-18)

**Why.** The owner: a privacy policy, a cookie policy, a data-use page and terms of service, "so we do not get
fined or procecuted", each a page of its own at the foot of the site, agreed to by everybody.

**Built (2026-11-18, CHANGELOG, night):** the four pages (`libs/legal/*.md`, `#/terms` `#/privacy` `#/cookies`
`#/data`), filled in from the code's own numbers and the operator's details in Admin; the sign-up box agreeing
to the Terms, the one place they are agreed to (owner, 2026-11-18: no screen inside the site asks); messages
deleted after three years and acknowledged by email; `deploy/scripts/export_account.py` for a person's copy of their data.

**Before the site takes real payments — the owner's:**

1. ~~**Legal details**~~ **Done 2026-12-24**: the name and the address, in `libs/legal/__init__.py` (`OPERATOR`).
   The registration and tax numbers, the phone and the hosting provider were taken off the pages by the owner
   ("remove from the legal form info that we don't need"), where Ekertv. 4. § lists them.
2. **The withdrawal button** (45/2014. Korm. r. 22. § (1a)–(1c); the EU's Article 11a, since 2026-06-19). For the
   14 days after a paid plan starts, a button reading "Withdraw from contract here" / "elállás a szerződéstől",
   a confirming step "Confirm withdrawal" / "elállás megerősítése", and a receipt by email giving what was sent,
   with its date and time; then the plan ends and everything paid is refunded. Not built: until it is,
   withdrawals arrive by email and are refunded by hand in Stripe.
3. **The order button in Stripe's form.** It must read "order with obligation to pay" or words as plain
   (45/2014. Korm. r. 15. § (2)), or the contract is void, at the consumer's choice. Only the words on the
   button count (CJEU C-249/21), and a trial that becomes paid needs them too (C-400/22). Stripe's embedded
   checkout says "Subscribe", or "Start trial". The choice is Stripe's button settings, if they reach that far, or
   a payment form whose button is ours (the Elements form before 2026-11-12). Ask the lawyer.
4. **VAT.** The Terms say prices include any VAT. An accountant should confirm Hungarian VAT, the EU's OSS for
   consumers elsewhere in the EU, UK VAT for UK consumers (from the first sale, for a business outside the UK),
   and Hungary's online invoice reporting (NAV). Stripe Tax is one way.

**Soon after — decisions with a lawyer:**

5. **AI Act Article 50(2)**, by 2026-12-02 for systems already offered (Regulation (EU) 2026/1744): text an AI
   writes is marked as such in a machine-readable way, unless it only assists "standard editing". Whether a CV
   written from the person's own falls under that exception is the lawyer's call. If it doesn't, the PDFs carry
   a mark in their metadata, which employers' systems may also read.
6. **A lawyer's read of the four pages**, above all Terms 14. A cap on a consumer's statutory rights is presumed
   unfair in Hungary (Ptk. 6:104 (2) h)), so expect it to hold against business users more than consumers. Also
   the conciliation boards (Fgytv. 17/A. § (1a)): the Terms link the national list and give Budapest's details
   in full, while a strict reading lists each county's. And whether a Hungarian translation is wanted.
7. **The UK.** Prices in pounds address UK consumers, so UK GDPR applies, and a business outside the UK may need
   a UK representative (UK GDPR Art 27).

**Habits the pages now promise:**

8. Email everybody 30 days before a new `LEGAL_VERSION` (Terms 8.5, 11.3, 19.1). There is no bulk-email tool yet.
9. The support inbox keeps messages too: set it to delete them after three years, as the Privacy Policy says.
10. After restoring a backup, delete again the accounts deleted since it was taken. Nothing does it yet; the
    `account.deleted` lines in the logs name them while the logs last.
11. The database server keeps monthly copies for 12 months (server_db, `--keep-monthly 12`), and the Privacy
    Policy says so (`libs.legal.documents.DATABASE_COPY_MONTHS`). Change both together.

**Discord linking (2026-11-19), the owner's:** the Privacy Policy names RoleLogic as working for us
(`libs.legal.disclosure`), but its operator states no company or location (searched 2026-11-19). Confirm who
runs it, where, and whether its terms protect what it reads, a Discord ID and the state of a plan, from Stripe;
or replace it. `LEGAL_VERSION` moved to 2026-11-19 for the change. It adds an optional use and changes no
existing one, so whether to email everybody first (8) is the owner's call.

**Open, smaller:** accounts never verified, and accounts unused for years, are kept until deleted. Deleting the
first after a week, and the second after a warning, would be a storage limit worth stating. The help-chat API
still answers on the platform's AI key, though no page calls it. If it ever gets a page, the Privacy Policy names
that provider, and the chat says it is an AI (AI Act Art 50(1)).

## Deliberately deferred

Do not build these before Phase 4, regardless of how appealing they look mid-build.

| Item | Why later |
|---|---|
| Query subsumption in the harvester | Result caps make it unsafe; exact dedup captures most of the win (`HARVESTER_PLAN.md` §2) |
| Redis | Postgres `SKIP LOCKED` is sufficient below ~100 users |
| pgvector | Nothing does similarity *search* yet |
| Non-Claude labelling models | Needs a relabel A/B per `MODEL_SELECTION_RESEARCH.md` §8; the ladder is Haiku+batch+cache first |
| ~~Billing / payments~~ | Built 2026-11-11: Phase 10 |
| Shared bootstrap model trained on all users' labels | Consent surface; launch with operator-only labels (`COLD_START_PLAN.md` §2) |
| Postgres row-level security | Second layer; get the repository layer right first |

## Sequencing risks

1. **The `store.py` port is the critical path** and the easiest to underestimate. Dedup semantics are
   tuned (canonical folding, location-aware content keys) and quietly load-bearing. T2 first is not
   optional.
2. **The per-user rubric AND feature extractor are one workstream, not two tasks.** Together they
   gate every user's scoring quality, they inherit the generation prompts' change-control rules, and
   splitting them risks labels and model artifacts drifting out of step (`PROFILE_CAPTURE_PLAN.md`
   §6.4).
4. ~~**Managed Agents is beta and sits on the onboarding path.**~~ **Retired 2026-07-28** — plain
   Messages calls, no beta on the onboarding path.
3. **Being your own first user (Phase 1 exit) is the cheapest bug-finding available.** Resist
   onboarding a second person early.
