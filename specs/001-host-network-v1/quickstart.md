# Quickstart and validation guide: MotoRefugio v1

**Feature**: `specs/001-host-network-v1` | Plan: [plan.md](./plan.md) | Research: [research.md](./research.md)

How to set up the development machine, run the app, and prove end to end that v1 works. The code
does not exist yet: this guide is the target that `/speckit-tasks` and `/speckit-implement` must
make true. **Nothing has been installed.** All data is **synthetic** (Principle X).

## 1. Development machine: the maintainer's laptop (Windows 10 Home, 8 GB RAM, 2014), no Docker

Read research R8 first. Windows 10 Home is out of Microsoft support (2025-10-14), and .NET 10 does
not list it as a supported OS. Keep only synthetic data and no production secrets on it.

One-time steps, in this order (PowerShell, as a normal user unless noted):

1. **Check the machine**: `Settings → System → About` must show a **64-bit** OS and version
   **22H2**. Free at least 10 GB of disk space.
2. **Git for Windows** (default options; choose "Checkout as-is, commit Unix-style line endings").
3. **.NET 10 SDK, x64** from Microsoft's .NET download page, or
   `winget install Microsoft.DotNet.SDK.10`. Check: `dotnet --list-sdks` shows `10.0.x`.
4. **PostgreSQL 18 without a Windows service** (recommended: it uses RAM only while you develop):
   1. Download the **zip archive of the binaries** (EDB, linked from
      https://www.postgresql.org/download/windows/), version 18.x, Windows x86-64. Check its SHA-256.
   2. Extract it to `C:\pgsql18\` (contains `bin\`). Add `C:\pgsql18\bin` to the user `PATH`.
   3. Create a data directory with password authentication (you are asked for the `postgres`
      password):
      `initdb -D C:\pgdata18 -U postgres -E UTF8 --locale=C -A scram-sha-256 -W`
   4. Low-memory settings in `C:\pgdata18\postgresql.conf`: `shared_buffers = 128MB`,
      `max_connections = 20`, `listen_addresses = 'localhost'`.
   5. Start and stop it when needed: `pg_ctl -D C:\pgdata18 -l C:\pgdata18\log.txt start` /
      `pg_ctl -D C:\pgdata18 stop`.
   6. Create the role and the databases:
      `psql -U postgres -c "CREATE ROLE motorefugio LOGIN CREATEDB PASSWORD '<local password>'"`
      then `createdb -U postgres -O motorefugio motorefugio_dev`.

   *Alternative*: the EDB **interactive installer** (installs a Windows service; you can set it to
   "Manual" start in `services.msc`). Skip pgAdmin to save memory.
5. **Editor**: VS Code + the C# extension, or any editor plus the `dotnet` CLI. Visual Studio is
   not needed.
6. *Optional, only to rebuild the map tiles*: the `pmtiles` CLI (research R10). Development uses
   a small placeholder tile set that is committed to the repository.

Linux (CI and a future dev machine) uses the same steps with the distribution packages:
`dotnet-sdk-10.0` and `postgresql-18`.

## 2. Project setup

Local secrets go in **.NET user secrets** (stored in the Windows user profile, outside the
repository), never in `appsettings*.json` or a committed file:

```powershell
git clone <repo-url>; cd motorefugio
dotnet restore --locked-mode
dotnet user-secrets --project src/MotoRefugio.Web set "ConnectionStrings:Main" "Host=localhost;Database=motorefugio_dev;Username=motorefugio;Password=<local password>"
dotnet user-secrets --project src/MotoRefugio.Web set "Security:AbuseKey" "<random 32+ chars>"
dotnet user-secrets --project src/MotoRefugio.Web set "Email:PublicBaseUrl" "http://localhost:5080"
$env:ConnectionStrings__Test = "Host=localhost;Username=motorefugio;Password=<local password>"   # tests create their own databases
dotnet run --project src/MotoRefugio.Web -- migrate
dotnet run --project src/MotoRefugio.Web -- load-cities data/cities.csv
dotnet run --project src/MotoRefugio.Web -- seed-synthetic
dotnet run --project src/MotoRefugio.Web -- set-moderator mod@example.invalid
dotnet run --project src/MotoRefugio.Web
```

Open http://localhost:5080/ (the port is set in `launchSettings.json`). Emails are written as
`.eml` files to `.mail/outbox/` (open them with any mail client or a text editor) and summarised
in the console (`Email__Sink=File`, the default in `Development`). To simulate a relay reply,
drop an `.eml` file into `.mail/inbox/` (contracts/relay.md). `.mail/` is git-ignored.

Install the **pre-push hook** once: `git config core.hooksPath .githooks`. It runs the secret and
personal-data scan before every push (Principle X).

## 3. Automated checks (the same commands run in CI on Linux)

```powershell
dotnet build -warnaserror
dotnet format --verify-no-changes
dotnet test                                   # unit + integration tests, against local PostgreSQL 18
dotnet test --filter-trait "Category=Constitution"  # the mandatory suite alone (xunit v3 on Microsoft.Testing.Platform; exit code 8 = no test matched)
dotnet run --project src/MotoRefugio.Web -- check-config
```

**Local nightly backup**: `scripts/backup-local.ps1` dumps the development database
`motorefugio_dev` (registered in Windows Task Scheduler, see `docs/restore.md`). Test databases are
temporary and are not backed up.

**Expected**: all green. The mandatory tests are listed in
[plan.md](./plan.md#mandatory-test-suite-constitution-development-workflow). A failure in any of
them blocks the merge. On the laptop a full `dotnet test` is expected to take a few minutes. Close
the browser while it runs if memory is tight.

CI (GitHub Actions, `ubuntu-latest`) also runs the repository scan and a vulnerable-package
check (research R7). There is no image build in CI now: the container image and its smoke test
are deferred until public launch with the hosting choice.

## 4. Manual end-to-end scenarios (laptop first)

Each scenario maps to a user story in [spec.md](./spec.md). Run them with JavaScript **on** and
**off** (browser dev tools → disable JavaScript). Move time with `Clock__OffsetDays` and
`run-job retention` (contracts/jobs.md).

| # | Scenario | Expected outcome |
|---|---|---|
| V1 | Switch closed. Sign up as a host (three separate boxes: 18+, privacy notice, terms), create a listing (maximum people 1–5), give publication consent | Listing `pending`, not on `/browse/`; moderator email in `.mail/outbox/` with a plain `/mod/` link, no `/s/` link (US1, FR-048) |
| V2 | As moderator, sign in with a magic link from `/signin/`, reject with a reason; edit and resubmit; approve. Then open a host notification email link as the moderator account and try `/mod/` | Host sees the reason; after approval the pin is at the city centre and the city is in the no-JS list; decisions in `/mod/decisions/`; `/mod/` from the email-link session asks for a magic-link sign-in (US1, US7) |
| V3 | Traveller signup with the switch closed, including a hand-crafted POST | Refused with an explanation; host signup still works (US2 s1) |
| V4 | **SC-001, manual timing.** Open the switch. With a stopwatch, a person who has not used the site goes from opening a listing to a sent first request, including signup and following the magic link | Under 3 minutes, excluding email delay; record the time in the PR (SC-001) |
| V5 | Send 4 requests; 6 people; more people than the listing maximum (form and hand-crafted POST); arrival 5 months + 1 day ahead; 8 nights | Each refused with a clear message; the maximum is stated (US2 s3–s5) |
| V6 | Open the host's request email link in a private window (no session), then open it again | First: signed in, request page, still `pending` until the click; second: "link no longer valid", sign-in form that returns to the page (US2 s9, SC-010, SC-011) |
| V7 | Simulate replies from host, traveller and a third address in `.mail/inbox/` | Forwards in `.mail/outbox/` contain no original address in the body or headers; the third party is not forwarded (US3) |
| V8 | Both click "share my email" | Each receives the other's address (US3 s3) |
| V9 | Move the clock past the stay; write one reference, then the other; repeat with only one and +14 days | Simultaneous reveal; stay record gone; recommendation count updated (US4) |
| V10 | Export data; report the host, close the report as moderator; then delete the host account (with an accepted future stay) from an email link | JSON downloaded; opening the link deletes nothing; one confirmation deletes everything except the three survivors: ConsentProof, the DeletionJournal row and the report/decision text (12 months after the decision, still on `/mod/`, unlinked); the traveller gets E11 (US5) |
| V11 | Restore-replay drill: take a dump of `motorefugio_dev` with `scripts/backup-local.ps1`, delete an account, restore the dump into a new database, start the app on it | The deleted account is gone before the first page is served (Data constraints) |
| V12 | Report a listing without an account | Confirmation, email fallback shown, moderator email (US6) |
| V13 | Open the browser network panel on every page type | Zero requests to another origin, including the map page (SC-007) |
| V14 | **SC-002, manual timing.** With a stopwatch, a person goes from the home page to a listing submitted for review, including signup and following the magic link | Under 5 minutes, excluding email delay; record the time in the PR (SC-002) |
| V15 | **p95 timing check.** With `seed-synthetic` data and the app running in `Development` on the laptop, run `scripts/timing-check.ps1` (warms up, then requests each main page type 200 times from localhost and prints the p95 per page) | p95 ≤ 300 ms for every page type (plan.md Performance Goals); record the output in the PR |
| V16 | Make the test email sink fail (`Email__Sink=InMemory` with failure injection in a test, or stop the sink) and trigger E06 | Retries with backoff; after the last failure one row on `/mod/` (template, recipient, date, error kind; no content) (FR-057) |

## 5. Public launch

**Not before** these are closed: TODO(LEGAL_REVIEW) and the other LAWYER items;
TODO(CONTROLLER_IDENTITY); `Retention__ProofDays` set; hosting, email provider and inbound
mailbox chosen and in the processor register; the **off-provider encrypted backup** in place
with a tested restore including the DeletionJournal replay (Launch Constraints). Then remove
`Site__Private` and the allowlist.

## Deferred until public launch

### Deferred validation scenario

| # | Scenario | Expected outcome |
|---|---|---|
| L1 (was V14) | On the chosen host, leave the app running idle with an empty relay inbox and watch the database log | No database queries from the relay job while the inbox is empty (research R5, Neon budget) |

### Laptop: Windows 10 consumer ESU

Enrol the laptop in consumer ESU (security updates until 2027-10-12).

### Pre-launch hosting (OPEN — not done now)

Hosting, the email provider and the inbound mailbox are **not chosen** (research R5, R6). When the
maintainer decides:
1. Check again, on the providers' pages, that no card is required, that the region is in the EU,
   and the DPF/DPA status (Principle IX). Add each one to `docs/processors.md`.
2. Create the database (EU region) and the web service from the repository's `Dockerfile`. Set
   the environment variables listed in `docs/configuration.md` (connection string, SMTP/IMAP,
   `Security__AbuseKey`, `Site__Private=true` with Basic-auth credentials, `Email__Allowlist`)
   in the provider's panel. Never commit them.
3. Run `migrate` and `check-config`, then V1–V16 and L1 with allowlisted test addresses only.
4. Check by hand: delivery to Gmail, Outlook and a European webmail (not in spam); no tracking
   added by the provider; Range requests for `.pmtiles`; host log retention ≤ 30 days; behaviour
   after the service sleeps (jobs catch up; relay delay).
