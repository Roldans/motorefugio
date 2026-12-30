# Research: MotoRefugio v1 — Technical Choices

**Feature**: `specs/001-host-network-v1` | **Date**: 2026-12-29 | **Plan**: [plan.md](./plan.md)

**Governing document**: `.specify/memory/constitution.md` **v5.0.0** (2026-12-29: plain links in
moderator emails and no moderator rights from email sign-in links, 12-month moderation text,
maximum people 1–5, email retries; see the spec's clarification session of 2026-12-29).

**Status**: R1–R3 and R7–R9 apply the **maintainer decisions of 2026-12-29** (stack, dev
environment, CI). Hosting (R5), the outbound email provider and the inbound mailbox (R6) are
**OPEN**. Nothing has been signed up for, installed or bought. Web sources were read on
**2026-12-29** (see [Sources](#sources-read-2026-12-29)). Free tiers change, so check them again
on the day of signup.

**Scope (2026-12-29)**: during development and testing everything runs **locally on the
maintainer's laptop** (app, PostgreSQL 18, emails written as `.eml` files); the only backup is a
nightly local dump of the development database (`motorefugio_dev`); test databases are temporary
and not backed up. Hosting (R5), the email provider and relay mailbox (R6),
DPAs, the off-provider backup (R11), the Render sleep and Neon quota risks (R5) and the laptop OS
upgrade (R8 risk) are **deferred until public launch** (plan.md, section of that name). The
assessments below are kept as input for that later decision.

This document replaces the 2026-12-28 version (Django 5.2 + alwaysdata). That plan is not
carried forward. Only the map approach (R10) and the backup/journal logic (R11) are kept, with
changes.

## Constraints used for every decision

1. Maintainer decisions of 2026-12-29 (items 1–6 of the planning request).
2. Constitution v5.0.0: no tracking and no third-party origins (VIII), EU database and an EU
   email provider (IX), public repository with no secrets or personal data (X), server-rendered
   HTML that works without JavaScript and justified dependencies only (XIII), retention run by
   code (VII), DeletionJournal and backup rules (Data and Processor Constraints).
3. No credit card for any service. Zero monthly cost apart from the domain.
4. One maintainer, so few moving parts. The same code must run natively on a 2014 Windows 10
   Home laptop with 8 GB of RAM, on Linux in CI, and in one Linux container in production.

---

## R1. Runtime and framework — DECIDED: C# on .NET 10 (LTS) + ASP.NET Core Razor Pages

**Decision**: .NET 10 SDK and runtime (LTS), C# 14, ASP.NET Core 10 **Razor Pages**,
server-rendered, with no front-end build step.

**Version check (Microsoft official pages, read 2026-12-29)**:

| Version | Type | Released | End of support | Latest patch |
|---|---|---|---|---|
| .NET 10 | **LTS** | 2025-11-11 | **2028-11-14** | 10.0.16 (2026-12-08) |
| .NET 11 | STS | 2026-11-10 | 2028-11-14 | 11.0.1 (2026-12-08) |
| .NET 9 | STS | 2024-11-12 | 2026-11-10 (ended) | 9.0.23 |
| .NET 8 | LTS | 2023-11-14 | 2026-11-10 (ended) | 8.0.34 |

LTS releases get three years of free support and patches, and STS releases get two (.NET support
policy). **.NET 10 is the current LTS.** It and .NET 11 end on the same day, and .NET 10 is the
release the maintainer asked for. The next LTS (.NET 12, expected November 2027 under the
even-numbered-is-LTS rule) must be adopted before 2028-11-14. Upgrading one LTS a year later is
a planned task, not a risk.

**Rationale**: the built-in pieces cover the hard parts of the spec, so few packages are needed:

| Need (spec / constitution) | Built-in ASP.NET Core / .NET feature |
|---|---|
| Server-rendered pages, forms without JS (XIII, FR-050) | Razor Pages, tag helpers, model binding, `DataAnnotations` + server-side validation |
| CSRF on every POST | Antiforgery (automatic on Razor Pages POST handlers) |
| ES / IT / EN interface and emails (FR-045) | `Microsoft.Extensions.Localization` (`IStringLocalizer`, `.resx`), `RequestLocalizationMiddleware` with a route-value provider for `/{lang}/` |
| Sessions that can be listed and deleted (FR-007, FR-010) | Cookie authentication + a custom `ITicketStore` backed by EF Core (server-side session rows with an account FK) |
| Unsubscribe link, protected values | Data Protection (`IDataProtector`, purpose strings), keys persisted to the database (see R2) |
| Scheduled retention, relay and reminders (VII, FR-053) | Hosted services (`BackgroundService` + `PeriodicTimer`) |
| Injectable clock for time-based tests | `TimeProvider` (built into .NET 8+); `FakeTimeProvider` in tests |
| Rate limits without captcha (III) | `Microsoft.AspNetCore.RateLimiting` middleware (per IP) + the anti-abuse log (per email hash) |
| Security headers, HSTS, static files with HTTP Range (PMTiles) | Middleware; `StaticFileMiddleware` serves byte ranges |
| Health check for the host | `Microsoft.Extensions.Diagnostics.HealthChecks` (`/healthz`) |
| Tokens and hashes | `RandomNumberGenerator`, `SHA256`, `HMACSHA256` |
| JSON data export (FR-008) | `System.Text.Json` |
| Integration tests | `Microsoft.AspNetCore.Mvc.Testing` (`WebApplicationFactory`, an in-process HTTP client without JS) |

**Alternatives considered**:
- *ASP.NET Core MVC (controllers + views)*: equivalent, but more ceremony per page. Razor
  Pages maps one page to one URL with its GET and POST handlers, which fits this form-driven
  site.
- *Blazor (Server or WebAssembly)*: rejected. Blazor Server needs a persistent SignalR
  connection with JavaScript, and WebAssembly is an SPA. Both break XIII (works without JS). Static
  SSR Blazor adds nothing that Razor Pages lacks.
- *Minimal APIs + a template engine*: rejected. Forms, validation and antiforgery would need
  more hand-written code.
- *.NET 11 (STS)*: same end date, but the maintainer asked for LTS, and some libraries track the
  LTS first. Rejected.

---

## R2. Data access and database — DECIDED: EF Core 10 with migrations, PostgreSQL 18

**Decision**:
- **Entity Framework Core 10** (it ships with .NET 10 and follows the same support dates) using
  **code-first migrations**, which are committed to the repository.
- Provider: **Npgsql.EntityFrameworkCore.PostgreSQL 10.0.x** (the 10.x line, latest 10.0.4 on
  NuGet, 2026-11-20; the 11.x line targets EF Core 11 / .NET 11, so it is not used).
- **PostgreSQL 18** everywhere: on the Windows laptop, in CI, and at the future host. PostgreSQL
  18 is supported until **2030-11-14** (PostgreSQL versioning policy). It is the default for new
  Neon projects (Neon version policy). Native Windows binaries exist (R8).
- Data Protection keys are stored in the same database with
  `Microsoft.AspNetCore.DataProtection.EntityFrameworkCore` (a Microsoft package), because a
  container's filesystem is ephemeral on most free hosts (R5).

**Rationale**:
- `ON DELETE CASCADE` foreign keys make the deletion cascade (VI, FR-010) a database guarantee.
  A test walks every entity type in the EF model after a deletion (R9).
- Check constraints (`people BETWEEN 1 AND 5`, `max_people BETWEEN 1 AND 5`, `max_nights BETWEEN 1 AND 7`), unique indexes on
  `lower(pseudonym)` and `lower(email)`, and `date` columns (the last-activity date is a date
  only, VII) are declared in the EF model, so they exist in the database and appear in the
  migrations.
- Migrations are applied by an explicit command (`dotnet MotoRefugio.Web.dll migrate`, see
  contracts/jobs.md), never silently at web startup, except in the throwaway test database.

**Alternatives considered**:
- *Dapper + hand-written SQL migrations*: smaller, but the maintainer chose EF Core, and EF
  gives typed queries and migrations in one tool.
- *SQLite in development, PostgreSQL in production*: rejected. Two databases would behave
  differently on constraints, case-insensitive indexes and dates, which are exactly the things
  the constitution tests depend on.
- *PostgreSQL 17*: also fine (supported until 2029-11-08). Rejected only because 18 is supported
  for longer and is the Neon default. *PostgreSQL 19* (released 2026-11-19) is too new: Neon notes
  gaps in its extensions, and EDB tests Windows installers only on server releases.

---

## R3. Third-party packages — DECIDED: two runtime packages, each justified

Principle XIII: "New dependencies MUST be justified by a need that cannot reasonably be met
without them." Microsoft packages that are part of ASP.NET Core / .NET (`Microsoft.*`, shipped and
supported with .NET 10) are counted as built in.

| Package | License | Runtime? | Why it is needed | Why the built-in option is not enough |
|---|---|---|---|---|
| **Npgsql.EntityFrameworkCore.PostgreSQL** (10.0.x, pulls in **Npgsql**) | PostgreSQL License | yes | EF Core provider for PostgreSQL | .NET has no built-in PostgreSQL driver. Choosing PostgreSQL (maintainer decision) requires it |
| **MailKit** (5.x, pulls in **MimeKit**) | MIT | yes | IMAP client for the relay inbox; MIME parsing of incoming mail (headers, text part, attachments to drop); SMTP submission with STARTTLS on any port | .NET has **no IMAP client and no MIME parser**. Microsoft's own docs say `System.Net.Mail.SmtpClient` is not recommended for new development and point to MailKit |
| xunit.v3, xunit.runner.visualstudio, Microsoft.NET.Test.Sdk | Apache-2.0 / MIT | tests only | xUnit (maintainer decision) | — |
| Microsoft.AspNetCore.Mvc.Testing, Microsoft.Extensions.TimeProvider.Testing | MIT (Microsoft) | tests only | in-process HTTP tests; `FakeTimeProvider` | built in |

**Not used, on purpose**: no ORM extras, no MediatR or AutoMapper, no front-end framework,
no CSS framework, no logging framework (built-in `ILogger` to the console), no job scheduler
library such as Hangfire or Quartz (hosted services are enough), no Testcontainers (it needs
Docker, which the laptop does not run; CI uses a GitHub service container instead), no HTML
parser in tests at first (AngleSharp may be added later, **test-only**, if regex-based checks in
the public-page scans become fragile; it needs its own justification in that PR).

**Plan amendment (build-time tooling, issue #4)**: `Microsoft.EntityFrameworkCore.Design` (referenced with
`PrivateAssets=all`, so it does not flow to referencing projects such as the test projects) and the `dotnet-ef` local tool
(`.config/dotnet-tools.json`) are Microsoft build-time tooling for creating migrations; they are not runtime packages.

**Supply chain**: package versions are pinned in `Directory.Packages.props` (central package
management) with a `packages.lock.json` lock file. `dotnet restore --locked-mode` runs in CI.
Dependabot (free on public repositories) opens update PRs. `dotnet list package --vulnerable`
runs in CI.

---

## R4. Admin area and statistics panel — DECIDED: our own Razor Pages under `/{lang}/mod/`

**Decision**: there is no generated admin. A small set of server-rendered pages in an
`Areas/Moderation` folder, protected by an authorization policy `Moderator` (claim set at
sign-in from `Account.IsModerator`). Every POST requires a non-empty reason where the spec says
so (FR-047), and writes one `ModeratorDecision` row in the same transaction as the change.
Statistics are a single page of `COUNT(*) … GROUP BY` queries over our own tables (FR-049). No
charts library: plain HTML tables. The page shows no per-person rows and never uses
`last_activity_on` (VIII).

**Rationale**: about ten pages (see contracts/http-routes.md). Building them ourselves costs less
than learning and restricting an admin framework, and it keeps every field shown under review
(II).

**Alternatives considered**: a third-party admin UI package for ASP.NET Core was rejected.
It would add a dependency, generic CRUD screens that show every column (including emails), and
often JavaScript.

---

## R5. Hosting — OPEN (to decide before public launch); the app stays portable

> **Deferred until public launch** ([plan.md](./plan.md#deferred-until-public-launch)): this whole section: hosting choice, container image, Render sleep, Neon quota, DPAs. Not in scope
> now; no task in tasks.md covers it. During development everything runs locally on the
> maintainer's laptop.

**Decision now**: hosting is **not chosen**. The app is built as **one Linux container image**
with **12-factor configuration**, so any provider that runs a container and offers an EU
PostgreSQL database can host it. The candidates are assessed below so the decision is ready
when it is needed.

**Portability rules (binding on the design)**:
1. All configuration comes from **environment variables** (ASP.NET Core configuration maps
   `Section__Key`). No secrets in `appsettings*.json`. `appsettings.json` holds only
   non-secret defaults. Required settings are validated at startup (`ValidateOnStart`), and the
   app refuses to start if one is missing.
2. **Stateless web process**: no local files survive a restart. Sessions, Data Protection keys,
   the anti-abuse log and job state all live in PostgreSQL.
3. Listens on `PORT` (default 8080) over plain HTTP behind the provider's TLS proxy. Forwarded
   headers are trusted only from the configured proxy (`ForwardedHeaders`).
4. Logs go to stdout as text, with no IPs, emails or pseudonyms (VII).
5. One process runs both the web app and the hosted background jobs. A database lease row
   (`JobLease`) ensures that only one instance runs a given job at a time, so scaling to more
   instances later stays safe.
6. `GET /healthz` returns 200 when the app is up and the database answers.
7. `Dockerfile`: a multi-stage build (SDK image → official ASP.NET Core 10 runtime image), running
   as a non-root user. The same image runs in CI smoke tests and at the host.

**Candidate A (maintainer's current preference): Render (web service, Frankfurt, Docker) +
Neon (PostgreSQL, Frankfurt)**

What the official pages say (read 2026-12-29):

| Fact | Render free web service | Neon Free |
|---|---|---|
| Card | The free docs do not say a card is required. Without a payment method, exceeding the free bandwidth **suspends all free services for the rest of the month** | "The Free plan is permanent (not a trial); no credit card required." |
| Region | Frankfurt is a Render region. The free page does not say whether free instances may use it (**to confirm at signup**) | AWS Europe (Frankfurt) `aws-eu-central-1` is listed, with no plan restriction stated |
| Compute | 0.1 CPU / 512 MB RAM. **750 free instance hours per workspace per month** | **100 CU-hours per project per month** (= 0.25 CU for 400 h). Autoscaling up to 2 CU |
| Sleep | **Spins down after 15 minutes with no inbound traffic**; spin-up takes about one minute. May be restarted at any time | **Scale to zero after 5 minutes idle; cannot be disabled** |
| Storage | Ephemeral filesystem; **no persistent disk** on free | 1 GB per project (per branch) |
| Email | **Ports 25, 465 and 587 are blocked** for outbound traffic on free web services | — |
| Jobs | Cron jobs and background workers have **no free plan** | — |
| Backups | Render's free Postgres expires after 30 days and has no backups (**so Render Postgres is not used**) | Instant restore / history window of **6 hours**; 1 manual snapshot; **no scheduled backups** |
| Owner | Render Services, Inc. (US) | "from Databricks" (US) |

**Consequences for the design if Candidate A is chosen** (built in from the start, because they
also make the app more portable):
- **Jobs run in-process** (hosted services), because free cron jobs do not exist. While the
  service sleeps, no job runs. So every job is **catch-up safe**: rules are expressed as
  "everything past its limit as of now", so a run after a sleep does all the overdue work (R9).
  The jobs also run once at startup.
- **Waking the service**: Principle VII says retention MUST NOT depend on manual action. With a
  sleeping host, retention depends on traffic. Mitigation: an **external scheduled ping** of
  `/healthz`, for example a scheduled GitHub Actions workflow in the public repository (no
  secrets, no personal data). Caveats: GitHub disables scheduled workflows in public repositories
  after 60 days without repository activity (to check on the GitHub page when it is set up), and
  a ping every 14 minutes keeps the service awake about 24/7. That is up to 744 h in a 31-day
  month, just inside the 750 h allowance, which leaves no room for a second free service in the
  same workspace (for example staging).
- **Neon compute budget**: 100 CU-hours at 0.25 CU gives about 400 awake hours per month, which is
  **not enough to keep the database awake 24/7** (744 h). So **no job may touch the database every
  minute**. The relay job first asks the IMAP server whether there is new mail and opens a
  database connection only when there is. Retention runs **hourly**, and the other jobs piggyback
  on that run. Expected use: about 24 wakes × (job + 5 min idle) a day ≈ 60–80 h/month, plus page
  traffic. A test asserts that an idle relay poll opens no database connection. If the budget
  runs out, Neon suspends compute ("HTTP 402") until the next month, which takes the site down.
  This is a risk (plan.md).
- **Outgoing email on Render free**: SMTP must use a port other than 25/465/587 (many providers
  also accept 2525), or the provider's HTTPS API. The email layer therefore sits behind an
  `IEmailSender` interface with an SMTP implementation where the **port is configurable**. An HTTP
  API sender is added only if the chosen provider requires it (R6).
- **Inbound IMAP (port 993)** is not blocked.
- **Principle IX**: Render and Neon are US companies. The database is created in Frankfurt (EU
  region), but both must be **certified under the EU-US Data Privacy Framework and have a signed
  DPA** before they receive personal data. Principle IX also says processors SHOULD be EU-based
  where an equivalent exists. **To verify before choosing** (DPF list, DPA terms); not checked
  here.
- **Backups**: Neon Free keeps 6 hours of history and no scheduled backups. That is enough for the
  accepted v1 risk (no backup outside the provider, while not public). Before launch, the
  off-provider encrypted backup of R11 is required in any case.

**Other candidates**:
- *Any EU container host with an EU PostgreSQL (paid, from a few €/month)*: the portable image
  runs there unchanged. Fallback if no free option without a card fits.
- *A small VPS (EU, paid)*: the container plus PostgreSQL on the same machine. Most control,
  but one person has to administer it.

**Rejected**:
- **alwaysdata (France)** — previously chosen, now **rejected**: its signup requires validating a
  credit card ("To continue the sign-up and to limit abuse, you must validate a credit card";
  without one, the account is in a restricted mode with limited SMTP; read 2026-12-28). The
  maintainer's rule is that no card may be required. It also does not run containers on the
  free plan, which would make the app less portable.
- *Render Postgres (free)*: it expires after 30 days, and only one database is allowed per
  workspace.
- *Oracle Cloud Always Free*: card required (research of 2026-12-28).
- *Koyeb free*: its free Postgres compute (5 h/month) is too small (research of 2026-12-28).

---

## R6. Email (notifications + reply-by-email relay) — design kept; provider and inbound mailbox OPEN

> **Deferred until public launch** ([plan.md](./plan.md#deferred-until-public-launch)): the outbound provider, the inbound relay mailbox, `SmtpEmailSender`, `ImapRelayInbox`
> and `Email__Allowlist`. **In scope now**: `IEmailSender` with `FileEmailSender` /
> `ConsoleEmailSender` / `InMemoryEmailSender`, and `IRelayInbox` with `DirectoryRelayInbox` /
> `InMemoryRelayInbox`. Not in scope
> now; no task in tasks.md covers it. During development everything runs locally on the
> maintainer's laptop.

**Decision now**: the email **design** stays as specified (contracts/emails.md,
contracts/relay.md). These two choices are **OPEN, to be decided together with the domain**:

1. **OPEN — outbound email provider.** Requirements: established in the EU (Principle IX
   **MUST**); a free tier for tens of emails per day with no card; SMTP submission on a port
   the chosen host allows (on Render free, not 465/587) or an HTTPS API; SPF, DKIM and DMARC for
   our domain; **open and click tracking off** (VIII); a DPA. Example to evaluate: Brevo (France,
   EU data hosting, 300 emails/day free, no card, per the 2026-12-28 research). Its allowed SMTP
   ports and how to turn off tracking are **not verified**.
2. **OPEN — inbound mailbox for the relay.** Requirements: an EU mailbox on a relay subdomain
   (`relay.<domain>`) with a **catch-all** (or plus-addressing) so `r-<token>@relay.<domain>`
   arrives, **IMAP over TLS (993)**, deletion by the client (IMAP `EXPUNGE`), and a DPA. It may be
   the same provider as (1) or the domain registrar's mail service. Inbound webhooks were rejected
   for now: a public endpoint and provider-specific parsing are more surface than IMAP polling.

**Interfaces (provider-neutral, chosen by configuration)**:

| Interface | Production implementation | Development (Windows laptop) | Tests |
|---|---|---|---|
| `IEmailSender` | `SmtpEmailSender` (MailKit; host, **port**, TLS mode, user, password from env vars) | **`FileEmailSender`**: writes each message as an `.eml` file to `./.mail/outbox/` and logs a one-line summary to the console (`Email__Sink=File` or `Console`) | `InMemoryEmailSender` |
| `IRelayInbox` | `ImapRelayInbox` (MailKit) | **`DirectoryRelayInbox`**: reads `.eml` files dropped in `./.mail/inbox/` and deletes them after processing, so replies can be simulated without any mail server | `InMemoryRelayInbox` |

`.mail/` is in `.gitignore`. In development the file sink is the **default** and cannot send
real mail. The app refuses to start with the SMTP sender in the `Development` environment
unless `Email__AllowRealSendingInDevelopment=true` is set, and even then only to
`Email__Allowlist` addresses (synthetic or the maintainer's own test addresses, Principle X).

**Rationale**: MailKit is the only extra runtime library for mail (R3). With these interfaces, the
provider choice is a configuration change, and the Windows laptop needs no mail server, no
Java and no Docker (GreenMail, used in the previous plan, needs one of them).

---

## R7. CI — DECIDED: GitHub Actions on a public repository

**Decision**: GitHub public repository; GitHub Actions on standard `ubuntu-latest` runners.

Workflow `ci.yml` (on every PR and push to `main`):
1. `actions/checkout`, `actions/setup-dotnet` (10.0.x).
2. **Secret and personal-data scan** (X; Development Workflow requires it before every push):
   gitleaks (run as a CLI binary in the job, not added to the app) plus a project script that
   rejects email addresses outside `example.invalid`/`example.com` in fixtures, `.env` files,
   `*.dump`/`*.sql.gz`/`*.eml` files, and Data Protection key XML. The same script is documented
   as a local **pre-push hook** (quickstart.md).
3. `dotnet restore --locked-mode`, `dotnet build -warnaserror`, `dotnet format --verify-no-changes`.
4. `dotnet test` with a **PostgreSQL 18 service container** (`postgres:18`). Service containers
   require a Linux runner; GitHub-hosted runners must be Ubuntu (GitHub docs). Unit tests and
   integration tests run against the real database. The **constitution suite** is a separate,
   named test category that must pass.
5. `dotnet list package --vulnerable --include-transitive` (fails the job on any finding).
6. *(Deferred until public launch, with the hosting choice)*: `docker build` of the production
   image plus a `/healthz` smoke run. Not in the CI built now.

Branch protection requires green CI and a review. There are no deploy secrets in CI until a host
is chosen. Standard GitHub-hosted runners are **free in public repositories** (GitHub Actions
billing docs, read 2026-12-29).

**GitHub as a processor**: GitHub receives no personal data of users. Tests and fixtures are
synthetic, and CI never connects to a real database (constitution, Public repository). It holds
only the maintainer's own account, which must have MFA (X).

---

## R8. Development environment — DECIDED: native Windows 10 Home, no Docker

**Machine**: the maintainer's living-room laptop (Windows 10 Home, 8 GB RAM, 2014 hardware). It
is the internal test environment at the start of development. **Synthetic data only.**

**Setup (documented in quickstart.md, nothing installed now)**:
- **.NET 10 SDK** (x64), from Microsoft's download page or `winget`.
- **PostgreSQL 18 for Windows** from EDB: either the interactive installer (server, optional
  pgAdmin), or the **zip archive of the binaries without an installer**. The zip archive is
  recommended here: no Windows service, the server is started only while developing
  (`pg_ctl start`), and there are no background processes. The postgresql.org page says the EDB
  installers are tested on Windows Server 2025/2022 for 18 and "can generally be expected to run
  on other comparable versions, for example, desktop releases of Windows".
- Git for Windows. Editor: VS Code with the C# extension, or any editor plus the `dotnet` CLI.
  Visual Studio is not required (heavy for 8 GB).
- Low-memory settings: PostgreSQL `shared_buffers = 128MB`, `max_connections = 20`. App and tests
  run with `DOTNET_gcServer=0` (workstation GC). Expected peak use while running tests is well under
  3 GB (SDK build + PostgreSQL + test host).

**Same app on Linux**: no Windows-only API is used (no DPAPI, no registry, no Windows auth). Data
Protection keys are stored in PostgreSQL in every environment, not in the Windows user profile.
Paths use `Path.Combine`, and line endings are normalised with `.gitattributes`. Time-zone rules
use the IANA id `Europe/Madrid`, which .NET resolves on Windows through its built-in ICU support
(Windows 10 1903+). CI on Linux is the reference: a green Linux CI decides, not the laptop.

**Risk — Windows 10 Home support status (Microsoft pages, read 2026-12-29)** — *the OS upgrade
and ESU enrolment are deferred until public launch (plan.md); development continues on the laptop
with synthetic data only*:
- Windows 10 Home and Pro **reached end of support on 2025-10-14**. 22H2 is the final version.
- Consumer **Extended Security Updates** cover Windows 10 22H2 "through **October 12, 2027**", if
  the device is enrolled.
- The .NET 10 supported-OS list includes Windows 10 only as 21H2 (E), 21H2 (IoT), 1809 (E) and
  1607 (E). **Windows 10 Home 22H2 is not listed**, and the page says "OS versions that are out of
  support by the OS publisher are not tested or supported by .NET".
- Consequence: .NET 10 is expected to run on the laptop (same Windows build family), but **without
  Microsoft support**. Mitigations: (1) enrol the laptop in consumer ESU so it receives security updates until
  2027-10-12 (the page requires 22H2, a licensing preparation update and an administrator
  Microsoft account; the enrolment cost options were not checked here); (2) synthetic data only,
  and no production secrets on the laptop; (3) Linux CI is the source of truth; (4) before
  2027-10-12, move development to a supported OS: Windows 11 only if the 2014 hardware qualifies,
  which is unlikely; otherwise a Linux distribution that .NET 10 supports, such as Ubuntu 24.04 or
  Debian 13. The same quickstart then works with the Linux commands.

**Alternatives considered**: Docker Desktop (rejected by the maintainer: too heavy); WSL 2 with
Linux PostgreSQL (possible on Windows 10 Home 22H2, but it adds a VM using 1–2 GB of RAM and a
second environment to explain; kept as an option, not the default); SQLite locally (rejected, R2).

---

## R9. Testing — DECIDED: xUnit, real PostgreSQL, injected `TimeProvider`

**Decision**:
- **xUnit v3** for everything. Two test projects:
  - `MotoRefugio.UnitTests`: pure domain rules (date limits, month arithmetic, token checks), with
    no database.
  - `MotoRefugio.IntegrationTests`: `WebApplicationFactory<Program>` + **a real PostgreSQL**.
    Locally it uses the laptop's PostgreSQL 18; in CI, the service container. Connection string
    from `ConnectionStrings__Test`. Each test class gets a **fresh database created from the EF
    migrations** (template database `motorefugio_test_template` cloned with
    `CREATE DATABASE … TEMPLATE …`, which is fast), so migrations themselves are tested on every
    run.
- **Time**: all code reads time from an injected `TimeProvider`. Tests use `FakeTimeProvider` and
  move it across each limit. "Today" is computed in `Europe/Madrid`. No static `DateTime.Now`
  (an analyzer rule bans it: `BannedApiAnalyzers` is a Microsoft package; or a test that scans the
  source).
- **Jobs**: each job exposes `RunOnceAsync(CancellationToken)`. Tests call it directly, twice
  (idempotence), at "just past" and "just inside" each limit (contracts/jobs.md). The hosted
  service wrapper is only a timer around the same call.
- **Without JavaScript**: the integration HTTP client does not run scripts, so every core flow
  test is a no-JS test by construction (XIII, SC-007). Forms are posted with the antiforgery token
  read from the page.
- **Public-page scans**: crawl every public route in the three languages. Assert no `@`-address,
  phone-number pattern or seeded street address in bodies and headers (II, SC-003), and no
  absolute URL to another origin in `src`, `href` (except the legal outbound allowlist), CSS
  `url()` or headers (VIII). The strict CSP header is asserted too.
- **Deletion cascade**: after deleting a seeded account, iterate over `DbContext.Model.GetEntityTypes()`
  and query every table for rows that reference the account (by FK or by stored pseudonym/email).
  New tables are covered automatically.
- **Relay**: tested with `InMemoryRelayInbox` and `InMemoryEmailSender`. *(Deferred with the Neon
  quota risk: the test that an empty-inbox poll opens no database connection, R5.)*
- *(Deferred with hosting: the container smoke test in CI, R7.)*

**Alternatives considered**: Testcontainers (needs Docker; not on the laptop), the EF in-memory
provider or SQLite for tests (rejected: they hide PostgreSQL behaviour), Playwright (deferred: only
the map's progressive enhancement would need a browser).

---

## R10. Map and tiles — KEPT: Protomaps PMTiles + MapLibre GL JS, self-hosted

Unchanged in substance from the 2026-12-28 research. One `.pmtiles` file cut with
`pmtiles extract --bbox <launch regions> --maxzoom ≈10` (budget ≤ 150 MB). MapLibre GL JS and the
pmtiles JS protocol are vendored with pinned versions and SHA-256 checksums. Glyphs and the
sprite are self-hosted. City pins are embedded as JSON in the page. Without JS, the city list is
the page (FR-019).

Changes for this stack:
- Served by ASP.NET Core `StaticFileMiddleware` from `wwwroot/`. It supports **HTTP Range
  requests**, which PMTiles needs. A test asserts a `206 Partial Content` response for a range
  request.
- The `.pmtiles` file is **not committed** to git (size). It is built by a script and published
  as a release asset of the public repository (no personal data: OpenStreetMap data with ODbL
  attribution). The Docker build downloads it by pinned URL and checksum. Locally, a tiny
  placeholder tile set covering one city is used, so development works offline.
- These front-end files are vendored, not npm packages: they run in the browser and are
  justified by FR-019/FR-020 and VIII (no third-party tile servers).

---

## R11. Backups and DeletionJournal — host-neutral design

**Now (development)**: the only backup is a **nightly local `pg_dump`** (custom format) of the
development database `motorefugio_dev` on the laptop (test databases are temporary, created and
dropped by the test run, and never backed up), stored outside the repository (`*.dump` is git-ignored) and deleted after
30 days or less; never restored selectively. The restore drill (quickstart V11) uses it to test the
DeletionJournal replay locally. **Deferred until public launch**: provider backups and the
off-provider encrypted backup below.

- **Provider backups**: whatever the chosen host offers (Neon Free: 6-hour history, no scheduled
  backups). They must rotate within 30 days (Data and Processor Constraints). This is the
  **accepted v1 risk** while the site is not public.
- **Off-provider encrypted backup — required before public launch** (Launch Constraints): a
  scheduled `pg_dump` (custom format), encrypted with a public key before it leaves the job (only
  the maintainer holds the private key), stored at an EU storage provider listed in the processor
  register, and deleted after 30 days or less. Where it runs and where it is stored are **OPEN**,
  decided with hosting. The app adds no backup library; the job is a script around `pg_dump` and
  `age`, or the provider's own feature.
- **DeletionJournal** (constitution v5.0.0, Data and Processor Constraints): every account has a
  random `PublicId` (UUID v4). Each deletion writes `{PublicId, DeletedOn}`. Entries are purged
  after 30 days. **On every startup, before Kestrel accepts requests**, the app replays the journal:
  it deletes, with the full cascade, any account whose `PublicId` is in the journal, then runs the
  retention job once. A restored backup therefore can never serve deleted data, without anyone
  having to remember a manual step. If startup takes too long on a cold start, the replay only
  touches journal ids, which is a handful of rows.

---

## R12. Other technical decisions

| Topic | Decision | Why |
|---|---|---|
| Sign-in | Our own magic-link and email-sign-in-link flow (`SignInLink` table), then cookie authentication. No ASP.NET Core Identity (it is built around passwords and adds many tables and fields we must not store). The session records how it was created (`SignInKind`); the moderator claim is issued only for a magic-link session, so an email sign-in link never opens the admin area. Password sign-in, TOTP and passkeys are v2 backlog (plan.md) | III, II, X |
| Session cookie | `mr_session`: HttpOnly, Secure, SameSite=Lax, absolute 30 days. The ticket is stored server-side (`ITicketStore` → `Session` table), and the cookie holds only an opaque key | FR-007, FR-010; cookie notice |
| Antiforgery cookie | `mr_af`: HttpOnly, Secure, SameSite=Strict, session lifetime | cookie notice (FR-041) |
| Language | in the URL (`/es/`, `/it/`, `/en/`), so there is **no culture cookie** (the built-in cookie provider is removed) | fewer cookies |
| Tokens | 32 random bytes, base64url; only SHA-256 hashes are stored; compared in constant time | X |
| Unsubscribe link | `IDataProtector` with purpose `unsubscribe.v1` over the account `PublicId`; no table; also `List-Unsubscribe` + one-click POST (RFC 8058) | FR-055 exception |
| Rate limits | built-in rate limiter per IP (fixed window, in memory) + per-email-hash counts from `AbuseLogEntry` (HMAC with a server secret; 30-day purge) | III, VII |
| CSP | `default-src 'self'`; `worker-src 'self' blob:` and `img-src 'self' data: blob:` only for MapLibre; no inline script (the pin JSON block is `type="application/json"`, which CSP does not execute) | VIII |
| Emails | plain text + an optional minimal HTML part with no remote content; rendered with Razor (`IRazorViewEngine` rendering to a string, built in) in the recipient's language | FR-045, VIII |
| Background jobs | `RetentionJob` (hourly), `RelayJob` (every minute, mailbox check first), `ReminderJob` folded into retention; each with a `JobLease` row | VII, R5 |
| Email delivery failures | in-process retry queue with backoff (about 1, 5 and 30 minutes) around `IEmailSender`; after the last failure an `EmailFailure` row (no content, no address, 30 days) shown on `/mod/`. No outbox table: it would store message content. A restart loses queued retries, which is accepted for this scale | FR-057, II, VII |
| Time zone | `Europe/Madrid` for every date rule | one calendar for Spain and Italy |
| App logs | console only, no IP/email/pseudonym/message text; the host's log retention must be ≤ 30 days (**deferred: verify at the chosen host**) | VII |

---

## Sources (read 2026-12-29)

- .NET and .NET Core support policy (LTS 3 years, STS 2 years; .NET 10 LTS released 2025-11-11, end of support 2028-11-14, patch 10.0.16; .NET 8 and 9 ended 2026-11-10; page updated 2026-12-08): https://dotnet.microsoft.com/en-us/platform/support/policy/dotnet-core
- Microsoft Lifecycle, .NET and .NET Core (same dates): https://learn.microsoft.com/en-us/lifecycle/products/microsoft-net-and-net-core
- .NET 10 supported OS versions (Windows 10 only 21H2 (E)/(IoT), 1809 (E), 1607 (E); Ubuntu 26.04/24.04/22.04; Debian 13; "OS versions that are out of support by the OS publisher are not tested or supported by .NET"): https://github.com/dotnet/core/blob/main/release-notes/10.0/supported-os.md
- Windows 10 Home and Pro lifecycle (end of support 2025-10-14; 22H2 final): https://learn.microsoft.com/en-us/lifecycle/products/windows-10-home-and-pro
- Windows 10 consumer ESU (coverage through 2027-10-12, 22H2): https://www.microsoft.com/windows/extended-security-updates
- PostgreSQL versioning policy (18 supported to 2030-11-14; 17 to 2029-11-08; 19 released 2026-11-19): https://www.postgresql.org/support/versioning/
- PostgreSQL on Windows (EDB installer; zip archive of the binaries without the installer; tested platforms): https://www.postgresql.org/download/windows/
- Npgsql EF Core provider on NuGet (10.0.4 for EF Core 10; 11.0.0 targets .NET 11): https://www.nuget.org/packages/Npgsql.EntityFrameworkCore.PostgreSQL
- MailKit on NuGet (5.2.1, MIT): https://www.nuget.org/packages/MailKit
- GitHub Actions billing (standard runners free in public repositories): https://docs.github.com/en/billing/concepts/product-billing/github-actions
- GitHub PostgreSQL service containers (Linux/Ubuntu runner required): https://docs.github.com/en/actions/use-cases-and-examples/using-containerized-services/creating-postgresql-service-containers
- Render free instances (15-minute spin-down, ~1 min spin-up, 750 h/month, SMTP ports 25/465/587 blocked, no persistent disk, free Postgres expires in 30 days without backups): https://render.com/docs/free
- Render pricing (cron jobs and background workers have no free plan): https://render.com/pricing
- Render regions (Frankfurt): https://render.com/docs/regions
- Neon pricing (Free permanent, no credit card; "from Databricks"): https://neon.com/pricing
- Neon plans (100 CU-hours/project/month, 1 GB/branch, scale to zero after 5 min that cannot be disabled, 6-hour restore window, suspension when the limit is exceeded): https://neon.com/docs/introduction/plans
- Neon regions (AWS Europe (Frankfurt) `aws-eu-central-1`): https://neon.com/docs/introduction/regions
- Neon Postgres version policy (14–19 supported; 18 default): https://neon.com/docs/postgresql/postgres-version-policy
- alwaysdata signup requires validating a credit card (read 2026-12-28, earlier research): https://www.alwaysdata.com/en/register/
- Brevo free plan (300 emails/day; read 2026-12-28, earlier research): https://help.brevo.com/hc/en-us/articles/208580669
- Protomaps PMTiles CLI (read 2026-12-28): https://docs.protomaps.com/pmtiles/cli
