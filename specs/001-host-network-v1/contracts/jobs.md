# Contract: background jobs and command-line verbs

**Feature**: `specs/001-host-network-v1` | Plan: [../plan.md](../plan.md) | Rules: [../data-model.md](../data-model.md#retention-rules-retentionjobrunonceasync-hourly--at-startup)

## Background jobs (hosted services inside the web process)

There is no external scheduler: free hosts may offer none (research R5), and one process is easier
to move. Each job is a class with `RunOnceAsync(CancellationToken)`. A `BackgroundService` wraps
it with a `PeriodicTimer`. Every job:
- reads time only from the injected `TimeProvider` (tests use `FakeTimeProvider`);
- is **idempotent** (a second run with the same clock changes nothing) and **catch-up safe**
  (one run after any downtime does all overdue work);
- takes its `JobLease` row first, so only one instance runs it at a time;
- logs only counts (for example `expired=2 purged=5`), never emails, pseudonyms or message text;
- on an exception: logs the error type (no data), keeps the lease time-bounded, and retries at the
  next tick. `/mod/` shows `LastCompletedAt` for each job, so a stalled job is visible.

| Job | Interval | At startup | What it does | Spec |
|---|---|---|---|---|
| Startup gate | once | **before Kestrel accepts requests** | DeletionJournal replay (retention rule 0), then one `RetentionJob` run | Data constraints, research R11 |
| `RetentionJob` | every 60 min (`Jobs__RetentionMinutes`) | yes (via the gate) | Retention rules 0–12 of data-model.md, in order, each in its own transaction; emails after each commit | FR-053, VII |
| `RelayJob` | every 1 min (`Jobs__RelaySeconds`) | yes | [relay.md](./relay.md); no database connection when the inbox is empty (the test for this is deferred with the hosting choice) | FR-028 |
| Email retry queue | in-process, per message | — | Retries a failed send after about 1, 5 and 30 minutes; after the last failure writes `EmailFailure` (emails.md rule 7) | FR-057 |

The jobs are disabled in the test host (`Jobs__Enabled=false`). Tests call `RunOnceAsync`
directly.

## Command-line verbs (same binary: `dotnet MotoRefugio.Web.dll <verb>`, or `dotnet run -- <verb>`)

| Verb | Where | What it does | Spec |
|---|---|---|---|
| `migrate` | every environment, before starting a new version | Applies EF Core migrations, then exits | research R2 |
| `check-config` | every deploy; CI | Fails if: a required setting is missing; `Retention__ProofDays` is unset in `Production`; the SMTP sender is enabled in `Development` without an allowlist; `Site__Private=true` without Basic-auth credentials; any page template references a non-self origin | X, VII |
| `seed-synthetic` | Development / private host only (refuses in `Production`) | Synthetic hosts, travellers, listings, requests, stays and references with `@example.invalid` addresses | X |
| `set-moderator <email>` | manual | Marks the single moderator account | FR-046 |
| `load-cities <csv>` | manual | Loads or updates regions and cities | FR-013 |
| `run-job <retention\|relay>` | manual (development) | Runs one job once, for example after moving the development clock | — |

Development-only clock: `Clock__OffsetDays` shifts the `TimeProvider` for manual scenario runs.
`check-config` refuses it outside `Development`.

## Test contract for `RetentionJob`

For each rule *R*, the test suite has `Retention_<Rule>_Boundary` that:
1. sets `FakeTimeProvider` to `T`;
2. creates one record exactly at the limit (it must be affected) and one record one unit inside
   the limit (one minute, or one day for date rules; it must be untouched);
3. calls `RunOnceAsync` twice;
4. asserts the first record is deleted/expired/revealed, the second is unchanged, and the emails
   captured by `InMemoryEmailSender` are exactly the expected ones, sent once.

A **catch-up test** also moves the clock 40 days forward in one step and checks that a single run
applies every overdue rule (sleep scenario, research R5).

Rules covered: 7-day expiry; 6-month purge (and the relay token no longer forwards); reference
reveal (both written, and the 14-day case) and stay deletion; inactivity warning at 24 months
(each kind of activity in FR-012 moves the date: sign-in, opening an email link, a signed-in
POST); inactivity deletion 30 days after the warning with the full cascade; **the warning's
email link is rejected after 7 days, and a magic-link sign-in from the sign-in page on any day
before day 30 still cancels the deletion**; 30-day logs, including `EmailFailure` rows;
moderation text purge 12 months after the decision (closed reports and decision notes, including
those about a deleted account; open reports and newer rows kept);
sign-in-link cleanup (15 minutes and 7 days); session expiry; DeletionJournal purge at 30 days;
DeletionJournal replay after a simulated restore (restore a database snapshot taken before a
deletion, start the app, and assert that the account is gone before the first request is served).
