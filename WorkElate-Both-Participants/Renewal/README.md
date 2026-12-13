# WorkElate · Are the 12 buses booked? (Renewal Track)

Offline, deterministic decision engine for WorkElate's Renewal track. It evaluates access-gated, time-filtered room snapshots across contracts, riders, quotations, email threads, team chat, sign-offs, policy limits, handoffs, and reminders—producing exact JSON Lines decisions, evidence traces, rejection reasons, capacity-only supplier drafts, and a simulated reminder ledger.

## Stack & Dependencies

- **Language:** Python 3.9+ (verified on Python 3.13.0)
- **Dependencies:** Standard library only (no external packages, no network, no API keys, no `.env`)
- **Encoding:** UTF-8 everywhere

## Architecture

One-way dependency flow:

```
timeutil / money / models → loader → store → snapshot → decision modules → engine → run.py / demo.py / bench.py
```

- `renewal/timeutil.py`: Offset-aware ISO-8601 parsing (including `Z` on Python 3.9+) and IST (`+05:30`) minute formatting.
- `renewal/money.py`: Indian digit-grouping INR line parser (`month` × 12, `year` unchanged, `once` unscaled) and integer half-away-from-zero `rdiv`.
- `renewal/models.py` & `renewal/loader.py`: Typed frozen dataclasses and strict JSONL schema/enum validation with file name and line number error reporting.
- `renewal/store.py`: `(table, org, room)` indexes sorted by `(at, id)`, `(org, staff_id)`, and `(org, task_id)` lookups, `apply()` deduplication/conflict rejection, and per-room/per-org versioning.
- `renewal/snapshot.py`: Enforces task visibility and latest viewer `access` grant (`grant`/`revoke`) before exposing any room data.
- `renewal/{agreement,price,approval,followup,action}.py`: Pure functions of `(question, snapshot, earlier_results)`.
- `renewal/engine.py`: Orchestration and selective cache invalidation by `(org, room)` and `record.at <= question.at` (or `org` for `staff`).
- `renewal/trace.py` & `renewal/drafts.py`: Template-based labeled evidence traces, rejection codes, Leena summary brief, privacy-safe capacity-only supplier drafts, and static self-contained HTML trace report (`render_trace_html`).
- `renewal/ledger.py`: In-memory simulated reminder ledger keyed by `(org, task)` with idempotent replay.
- `baseline.py`: Linear-scan unindexed baseline reusing the exact same five decision modules.

## Quick Commands

Run from `WorkElate-Both-Participants/Renewal`:

```sh
# Evaluate pilot & rollout and verify with check.py
python run.py data/1000/renewal --out pilot.jsonl
python check.py renewal 1000 pilot.jsonl

python run.py data/10000/renewal --out rollout.jsonl
python check.py renewal 10000 rollout.jsonl

# Interactive terminal replay + static HTML trace report (demo_trace.html)
python demo.py

# Fresh-process baseline vs entry benchmark
python bench.py

# Unit tests
python -m unittest discover -v tests
```

## Verified Results

- **Pilot (`1,000` staff, `121` questions):** `121/121 complete | 0 missing | Correct groups 605/605 | 20.00/20 | PASS`
- **Rollout (`10,000` staff, `1,201` questions):** `1201/1201 complete | 0 missing | Correct groups 6005/6005 | 20.00/20 | PASS`
- **Performance (`bench.py` on Windows 11, Python 3.13.0, 8 CPUs, `PeakWorkingSetSize`):**
  - 1,000: Entry `0.2985 s` (`24.21 MiB`) vs Baseline `0.4840 s` (`22.77 MiB`) — `1.62x` faster; 1-record update `2.06 ms` vs `257.94 ms` full reload (`1/2,131` records re-read, `6` recomputed, `115` cache hits).
  - 10,000: Entry `2.2470 s` (`57.90 MiB`) vs Baseline `17.3513 s` (`41.18 MiB`) — `7.72x` faster; 1-record update `5.54 ms` vs `2,195.68 ms` full reload (`1/21,293` records re-read, `6` recomputed, `1,195` cache hits).
