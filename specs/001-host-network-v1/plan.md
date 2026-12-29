# Implementation Plan: MotoRefugio v1 — Free Host Network for Motorcyclists

**Branch**: none (no git repository; feature directory `specs/001-host-network-v1`) | **Date**: 2026-12-29 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `specs/001-host-network-v1/spec.md`, governed by
`.specify/memory/constitution.md` **v5.0.1** (amended 2026-12-29).

**Status**: this plan replaces the 2026-12-28 plan (Django + alwaysdata). It applies the
**maintainer decisions of 2026-12-29**: C#/.NET 10 LTS, Razor Pages, EF Core, PostgreSQL, xUnit,
our own admin pages, native Windows development without Docker, CI on GitHub Actions with a
public repository. It also applies the **maintainer decisions of 2026-12-29 that resolve the
/speckit-analyze findings** (constitution v5.0.0): plain links in moderator emails and no moderator
rights from email sign-in links; 7-day expiry kept for the inactivity warning; 12-month moderation
text; maximum people 1–5 instead of "couples welcome"; email retries with failure records; listing
removal and host deletion notifying travellers; nightly backup of the development database.
Nothing has been signed up for, installed or committed.

**Scope now: development and local testing only.** During development and testing everything
runs **locally on the maintainer's laptop**: the app, PostgreSQL 18, and outgoing email, which is
written as `.eml` files to `.mail/outbox/` (relay replies are simulated by dropping `.eml` files
in `.mail/inbox/`). The **only backup** is a **nightly local dump of the development database
(`motorefugio_dev`)** on the laptop; test databases are temporary and are not backed up. **No hosting work is in scope now.** Hosting, email providers, DPAs, the off-provider
backup, provider quota risks and the laptop OS upgrade are listed in
[Deferred until public launch](#deferred-until-public-launch) and are not part of tasks.md.

## Summary

A free, server-rendered web application where motorcyclists in Spain and Italy find a rider who
hosts them for 1–7 nights. Hosts publish a moderated listing; travellers send requests; the two
talk through a reply-by-email relay; both write references after the stay. No money, no tracking,
data in the EU, retention enforced by scheduled code.

**Technical approach**: one ASP.NET Core 10 (LTS) Razor Pages application in C#, with EF Core 10
migrations on PostgreSQL 18. It renders plain HTML that works without JavaScript; the only
JavaScript is a self-hosted MapLibre + PMTiles map as progressive enhancement. Built-in
framework features cover antiforgery, data protection, localization (ES/IT/EN), rate limiting,
health checks and hosted background services. The only third-party runtime packages are the
Npgsql EF Core provider and MailKit (research R3; MailKit's MIME parser is used now by the relay,
its SMTP/IMAP clients only after the deferred provider choice). Retention and relay run as
in-process hosted services that are idempotent and catch-up safe. Configuration follows 12-factor
rules (environment variables / user secrets, validated at startup), so a later host choice is a
configuration change. It runs natively on the maintainer's Windows 10 laptop without Docker and
on Linux in CI.

## Technical Context

**Language/Version**: C# 14 on **.NET 10 (LTS)**: released 2025-11-11, supported until
2028-11-14, latest patch 10.0.16 (Microsoft support policy, read 2026-12-29; research R1).

**Primary Dependencies**: ASP.NET Core 10 Razor Pages; EF Core 10;
`Npgsql.EntityFrameworkCore.PostgreSQL` 10.0.x; MailKit 5.x (MimeKit for building and parsing
`.eml` messages now; SMTP/IMAP only after the deferred provider choice);
`Microsoft.AspNetCore.DataProtection.EntityFrameworkCore`. Vendored browser files with no build
step: MapLibre GL JS, the pmtiles protocol, a Latin glyph subset and a sprite.

**Storage**: PostgreSQL 18 on the laptop (`motorefugio_dev`, plus throwaway test databases), with
EF Core code-first migrations. Backup during development: a nightly local `pg_dump` of the development
database `motorefugio_dev`, kept on the laptop outside the repository and rotated within 30 days.
Test databases are created and dropped by the test run and are never backed up.
Data Protection keys live in the database. Map: one static `.pmtiles` file (≤ 150 MB) served from
our own origin. Legal texts: versioned Razor partials in the repository.

**Testing**: xUnit v3. Unit tests, plus integration tests with `WebApplicationFactory` against a
**real PostgreSQL 18**: local on the laptop, a service container in GitHub Actions. Time comes from
`TimeProvider`, with `FakeTimeProvider` in tests. Email and the relay inbox use in-memory fakes.
CI runs the same tests on Linux.

**Target Platform (now)**: the maintainer's laptop, native Windows 10 Home 22H2 x64 (research
R8), with `ASPNETCORE_ENVIRONMENT=Development`. CI: GitHub-hosted `ubuntu-latest` (source of
truth for green builds). The production platform is deferred (see below). Browsers: any modern
browser, including old phones on weak signal.

**Project Type**: server-rendered web application (one ASP.NET Core project, no separate front
end, no JSON API).

**Performance Goals**: a few hundred users, well under 1 request/s at peak. Server time ≤ 300 ms
p95 on the laptop for a warm request, checked by a simple local timing script
(`scripts/timing-check.ps1`, quickstart V15). HTML+CSS ≤ 60 KB compressed per page. Map JS loaded only on
the browse page.

**Constraints**: 0 € per month; no external service receives any data during development (no
processor at all: laptop + synthetic data); no third-party origins (CSP `default-src 'self'`);
core flows without JS; development on 8 GB of RAM without Docker; jobs are idempotent and
catch-up safe; public repository with no secrets or personal data.

**Scale/Scope**: about 300 accounts, ≤ 100 listings, a few thousand requests a year, about 30
screens plus about 10 moderator pages, 3 languages, 21 email types, 2 background jobs plus an
in-process email retry queue, 6 command-line verbs.

**Open decisions**: none for development. Every open provider decision is listed under
[Deferred until public launch](#deferred-until-public-launch); none is NEEDS CLARIFICATION for
the work in scope now, because the email and relay layers sit behind `IEmailSender` and
`IRelayInbox` with local file implementations.

## Constitution Check

*GATE: checked before Phase 0 and again after Phase 1 design. The table shows the post-design
result.*

| # | Principle / section | How this plan complies | Result |
|---|---|---|---|
| I | Free Forever | No money fields, SDKs or routes. A test fails if any entity property matches `price/fee/cost/donation/payment` (FR-054) | PASS |
| II | Privacy by default | Entities hold only inventory fields (data-model.md), including `Account.PublicId` and `MaxPeople` 1–5; city-centre points; no photos; relayed bodies never stored; session tickets carry no email; public-page scan test | PASS |
| III | Light accounts | Magic link (15 min) and email sign-in links (7 days, single-use, recipient only), both hashed. No passwords for anyone, and no ASP.NET Core Identity (R12). Moderator rights only in a session created from a magic link (`Session.SignInKind`); moderator emails carry plain links. Opening a link only signs in, marks the link used and records activity; every action is a POST with antiforgery and one click; unsubscribe works without sign-in; traveller switch enforced server-side; rate limits without captcha | PASS |
| IV | Fixed legal bases | No processing outside the table. Balancing tests go in `docs/legal/balancing-tests.md`. DeletionJournal under 6.1.c; 12-month moderation text under 6.1.f / art. 17(3)(e) (LAWYER TODOs open, allowed before launch) | PASS |
| V | Transparency, consent | Separate unticked boxes; `ConsentRecord` with version and time; versioned legal partials; `ConsentProof` at deletion; the app refuses to start in Production without `Retention__ProofDays` | PASS |
| VI | Data subject rights | Every email to an existing account holder links to the deletion page through an email sign-in link (not E17 nor emails to recipients without an account); rights requests recorded as ConsentProof from `/mod/rights-requests/` (one-month deadline, `docs/rights-requests.md`); deletion is a signed-in POST with one confirmation; DB cascade + a test over every EF entity type with exactly three survivors (ConsentProof, DeletionJournal, moderation text); future stays cancelled with E11; JSON export; `/contact/` route | PASS |
| VII | Retention by code | `RetentionJob` covers every rule, with boundary tests and a catch-up test; activity stored as a date only; the inactivity warning's link expires after 7 days and a later magic-link sign-in still counts; DeletionJournal purge at 30 days; moderation text purge at 12 months; failed-email records in the 30-day log; runs hourly and at startup in the local app. The re-check for a sleeping host is deferred with the hosting choice | PASS (re-check deferred, see below) |
| VIII | No tracking | No analytics; system fonts; vendored JS; self-hosted PMTiles; strict CSP; cookies `mr_session` and `mr_af` only (no culture cookie); statistics are counts from our own DB and never use `LastActivityOn`; the provider's email tracking must be off | PASS |
| IX | EU residency | No processor receives any data during development: app, database and email files stay on the laptop, data is synthetic. Provider choice, EU residency and DPAs are deferred (see below) | PASS for development; **gate deferred** |
| X | Security baseline | MFA on the GitHub account and on the maintainer's mailbox (README checklist; provider accounts deferred); secrets only in env vars or user secrets; public repo scan in CI and a pre-push hook; synthetic data only; 32-byte tokens, stored hashed, constant-time compare; only the four allowed link-token types exist | PASS |
| XI | Moderation with reasons | Our own `/mod/` pages: queue, reasons required server-side, decision log in the same transaction, moderator emails with plain links, listing removal declines pending requests, failed emails on `/mod/`, public report route, DSA contact page (identity TODO) | PASS |
| XII | Adults only | Required unticked 18+ box; rule in the community rules | PASS |
| XIII | Small surface | Razor Pages server-rendered HTML, no SPA, no Blazor; JS only for the map; city list without JS; two third-party runtime packages, each justified (R3) | PASS |
| XIV | Host control | One-click accept/decline after sign-in; block with auto-decline; rules shown before requesting; 3-pending limit under a row lock | PASS |
| XV | Two-way references | Invitation by email sign-in link; written in a session with one confirmation; unique `(stay, author)`; simultaneous reveal by the job; only a computed recommendation count | PASS |
| — | Data constraints | DeletionJournal with a random `PublicId`, replayed at every startup before serving; the only backup is the nightly local dump of the development database, rotated within 30 days and never restored selectively (test databases are temporary, not backed up); GitHub receives no user data | PASS |
| — | Accepted risks | Admin without a second factor (v1); no off-provider backup while not public (only a local dump of the synthetic development database exists) | Accepted, time-limited |
| — | Launch constraints | Synthetic data only; nothing deployed; traveller switch defaults to closed; `Region.IsOpen`; lawyer review, hosting and off-provider backup before going public (deferred) | PASS |
| — | Mandatory tests | All of them in the [mandatory test suite](#mandatory-test-suite-constitution-development-workflow), required in CI | PASS |

### Gate result: **PASS**

The 2026-12-28 plan was blocked by a conflict between the spec and an older constitution. That
is resolved: v4.0.0 adopted email sign-in links, activity-based inactivity, the DeletionJournal
and the public-repository rule, and v5.0.0 adopts the 2026-12-29 decisions listed in the Status
above. Spec, plan and constitution agree. No violation is justified here.

Two items are gates **at a later decision, not now**, because the maintainer deferred those
decisions: Principle IX for the chosen host and email providers, and the Principle VII re-check on
a sleeping host. Both are in [Deferred until public launch](#deferred-until-public-launch).


## Project Structure

### Documentation (this feature)

```text
specs/001-host-network-v1/
├── spec.md
├── plan.md              # this file
├── research.md          # Phase 0: decisions, open items, sources (2026-12-29)
├── data-model.md        # Phase 1: EF Core entities, states, retention rules, deletion cascade
├── quickstart.md        # Phase 1: Windows/Linux setup, checks, validation scenarios
├── contracts/
│   ├── http-routes.md   # every page and form, auth, response rules
│   ├── emails.md        # every email type, link rules, headers, sinks
│   ├── relay.md         # incoming mail processing and guarantees
│   └── jobs.md          # hosted jobs, CLI verbs, test contract
├── checklists/
│   └── requirements.md
└── tasks.md             # Phase 2 (/speckit-tasks): development and local testing only
```

### Source Code (repository root)

```text
MotoRefugio.sln
Directory.Build.props            # net10.0, nullable, warnings as errors, analyzers (incl. banned DateTime.Now)
Directory.Packages.props         # central package versions (pinned) + packages.lock.json per project
global.json                      # SDK 10.0.x roll-forward latestPatch
.gitattributes / .gitignore      # LF normalisation; ignores .mail/, *.pmtiles, .env*, *.dump
.githooks/pre-push               # repository secret / personal-data scan
src/MotoRefugio.Web/
├── Program.cs                   # composition root; CLI verbs; startup gate (journal replay)
├── appsettings.json             # non-secret defaults only
├── Data/                        # AppDbContext, Entities/, Configurations/, Migrations/
├── Domain/                      # pure rules: dates and limits, token generation/hashing, state machines
├── Auth/                        # SignInLink service, DbTicketStore (ITicketStore), activity tracking, Moderator policy
├── Accounts/ Listings/ Requests/ References/ Reports/   # services per area (no repository layer over EF)
├── Mail/                        # IEmailSender (File/Console/InMemory now; Smtp deferred), email template rendering
├── Relay/                       # IRelayInbox (Directory/InMemory now; Imap deferred), RelayProcessor
├── Jobs/                        # RetentionJob, RelayJob, JobLease, hosted-service wrappers
├── Web/                         # middleware: security headers/CSP (private-site Basic auth and forwarded headers deferred)
├── Pages/                       # Razor Pages per contracts/http-routes.md; Shared/_Layout; Legal/Texts/{doc}/{version}/{lang}
├── Areas/Moderation/Pages/      # our own admin + statistics pages
├── Emails/                      # Razor email templates {id}/{lang}.cshtml
├── Resources/                   # .resx for es / it / en
└── wwwroot/                     # css/, js/map.js, vendor/ (maplibre, pmtiles + checksums), glyphs/, sprite/, tiles/ (placeholder; real file at build)
tests/
├── MotoRefugio.UnitTests/
└── MotoRefugio.IntegrationTests/    # WebApplicationFactory + PostgreSQL; Constitution/ (Category=Constitution)
data/cities.csv                  # launch regions, city-centre points (no personal data)
docs/                            # balancing-tests.md, retention.md, configuration.md, restore.md (local dump), mfa-checklist.md
scripts/                         # repo-scan, build-tiles, backup-local (nightly pg_dump of motorefugio_dev), timing-check
.github/workflows/ci.yml         # scan → build → format → test (postgres:18 service) → vulnerable packages
.github/dependabot.yml
```

**Structure decision**: one web project, organised by feature folders, plus two test projects.
There is no separate domain library, API or front-end project. The small `Domain/` folder holds
the pure rules that unit tests cover without a database. The constitution suite lives in one
folder and one test category, so CI can require it by name.

## Mandatory test suite (constitution, Development Workflow)

All of these are in `tests/MotoRefugio.IntegrationTests/Constitution/` (`[Trait("Category",
"Constitution")]`) and required in CI:

1. Retention: logs > 30 days purged; requests + relay tokens > 6 months purged (the relay stops); pending expires after 7 days (VII).
2. A request whose stay starts more than 5 months after sending is rejected (VII, FR-031).
3. Self-service deletion requires a signed-in session and one confirmation, and cascades completely for hosts and travellers, checked over every EF entity type; only ConsentProof, the DeletionJournal entry and the moderation text (Report, ModeratorDecision) survive (VI).
4. Public pages and responses contain no email, phone or street address (II, SC-003).
5. No page references a third-party origin; the CSP header is present (VIII, SC-007).
6. Core flows pass with the no-JS test client; browse shows the city list (XIII).
7. Magic links are single-use and expire; no password field or column exists (III).
8. Email sign-in links are single-use, rejected after 7 days and sign in only the recipient (III, X).
9. Opening every email-link type without a session changes nothing except the recipient's session, the used flag, the last-activity date and, for unsubscribe only, the opt-out; nothing happens without the confirmation click (III, SC-010).
10. The unsubscribe link works without signing in (III).
11. A fourth pending request is rejected, including two parallel posts (XIV).
12. References are hidden before both are written or 14 days have passed, published automatically at reveal, and a second reference by the same party for the same stay is refused (XV).
13. A stay record is created on acceptance and deleted when the window closes or the stay is cancelled (II, VII).
14. Deletion removes references about the person and their recommendation count (VI).
15. Each kind of activity updates the last-activity date (stored as a date only); warning at 24 months; deletion if there is no activity within 30 days; the warning's link is rejected after 7 days, and a magic-link sign-in from the sign-in page before day 30 still cancels the deletion (VII).
16. Deletion writes a DeletionJournal entry with only the random id and the date; entries older than 30 days are purged; after a simulated restore, journalled accounts are deleted before the first request is served (Data constraints).
17. Traveller signup is refused while the switch is closed; existing travellers still send requests (III, FR-026).
18. A request with people < 1 or > 5 is rejected; a request for more people than the listing's maximum is rejected with a message stating the maximum (II, FR-033).
19. Stays over 7 nights or over the host's maximum are rejected; "Delete listing" declines pending requests and keeps the account (FR-022, FR-056).
20. Report text and moderator decision notes survive account deletion (unlinked), are visible only on `/mod/` pages and on no public page, and are purged 12 months after the decision; open reports and newer rows are kept (VI, VII, FR-058).
21. A session created from an email sign-in link has no moderator rights (every `/mod/` route refuses it, also for the moderator's own account); a magic-link session of the moderator gets in; E02 and E03 contain no `/s/` link (III, X, FR-048).

The **repository secret and personal-data scan** is a CI step and a pre-push hook, not an xUnit
test (X).

## Cost summary (development)

| Piece | Choice | Monthly cost | Card? |
|---|---|---|---|
| Development and local testing | maintainer's laptop (app, PostgreSQL 18, `.eml` email files, nightly local dump) | 0 € | — |
| CI + code hosting | GitHub public repository, standard runners | 0 € | no |
| Map | self-hosted PMTiles | 0 € | — |

Domain, hosting, database service, email provider, relay mailbox and off-provider backup costs
are deferred (see below).

## Risks (development)

1. **8 GB / 2014 hardware**: slow builds and test runs. Mitigation: no Docker, PostgreSQL started
   only when needed, workstation GC, VS Code instead of Visual Studio.
2. **Laptop is the only machine and holds the only backup**: losing the laptop loses the local
   dump of `motorefugio_dev` too. Accepted: the data is synthetic and can be recreated with
   `seed-synthetic`; the code is on GitHub. Test databases are temporary and never backed up.
3. **No real mail during development**: the relay is tested only with `.eml` files and in-memory
   fakes, not with a real mailbox. Real-mail checks are deferred with the email provider choice.
4. **Data Protection keys in the database**: a database leak also leaks the keys that protect
   session tickets and unsubscribe values. Mitigation: tickets hold no email; sessions can be
   revoked; keys can be rotated.
5. **Public repository**: an accidental commit of a secret or real data is published at once.
   Mitigation: CI scan, pre-push hook, `.gitignore`, and revoke-and-replace if it ever happens (X).
6. **.NET 10 end of support (2028-11-14)**: plan the upgrade to the next LTS during 2028.
7. **Lawyer items** (IV, V, VII TODOs, CONTROLLER_IDENTITY, LEGAL_REVIEW): needed before the
   public launch, not before development.

## Deferred until public launch

**Not in scope now. No task in tasks.md covers anything in this section.** During development and
testing everything runs locally on the maintainer's laptop: the app, PostgreSQL 18 and email
(written as `.eml` files to `.mail/outbox/`; relay replies simulated from `.mail/inbox/`). The
only backup is a nightly local dump of the development database (`motorefugio_dev`). No hosting
work is in scope now. Each
item below is decided and done before the site is opened to the public (Launch Constraints), and
the Constitution Check is re-run at that time.

1. **Hosting choice** (research R5). Candidates assessed: Render (free web service, Frankfurt) +
   Neon (PostgreSQL, Frankfurt), an EU container host with EU PostgreSQL (paid), or an EU VPS.
   Includes: the container image (`Dockerfile`, multi-stage, non-root, `PORT`), the CI
   `docker build` + `/healthz` smoke test, forwarded-headers configuration behind the host's TLS
   proxy, HSTS in a deployed environment, the `Site__Private` Basic-auth + `noindex` mode for a
   private pre-launch deployment, host log retention ≤ 30 days, and any deploy secrets in CI.
2. **Outbound email provider** (research R6): an EU provider with a free tier and no card, SPF,
   DKIM, DMARC, tracking off; the `SmtpEmailSender` (configurable port and TLS mode), the
   `Email__Allowlist` for a private deployment, and the deliverability checks (Gmail, Outlook,
   EU webmail, no rewritten links or pixels).
3. **Inbound relay mailbox** (research R6): an EU mailbox on `relay.<domain>` with catch-all,
   IMAP over TLS (993) and client-side deletion; the `ImapRelayInbox`; MX records; end-to-end
   relay tests with real mail. The domain itself and TODO(CONTROLLER_IDENTITY) come with it.
4. **DPAs with providers** (Principle IX): DPF certification and a signed DPA for each provider
   (Render and Neon are US companies; EU alternatives SHOULD be preferred), and the processor
   register `docs/processors.md`. MFA on every provider account.
5. **Off-provider encrypted backup** (research R11, Launch Constraints): scheduled `pg_dump`
   encrypted with a public key (`age`), stored at an EU storage provider in the processor
   register, rotated within 30 days, with a tested restore including the DeletionJournal replay
   on the hosted database.
6. **Render sleep and Neon quota risks** (research R5): jobs stop while a free host sleeps (cold
   start about 1 min, delayed relay replies), the external wake-up ping and its 750 h budget, the
   Principle VII re-check on a sleeping host; Neon's 100 CU-hours/month and scale-to-zero, the
   rule that no job may touch the database every minute, the test that an empty-inbox relay poll
   opens no database connection, the budget alarm; Render's blocked SMTP ports 25/465/587; free
   tiers changing without notice.
7. **Upgrading the laptop OS** (research R8): Windows 10 Home reached end of support on
   2025-10-14 and is not on the .NET 10 supported-OS list. Options: consumer ESU (until
   2027-10-12), then a supported OS (likely Linux on the same laptop). Until then the laptop keeps
   synthetic data only and Linux CI is the source of truth.
8. **Production-only configuration checks**: `Retention__ProofDays` set (TODO(RETENTION_PROOF))
   and the final `check-config` run against the chosen host's environment. The code check itself
   (refuse to start in `Production` without the setting) is built now; the decision is deferred.

## v2 backlog (not v1; recorded 2026-12-29)

Not planned or tasked for v1 (spec, Out of Scope):
1. **Optional password sign-in** alongside the magic link. Needs a constitutional amendment of
   Principle III (no passwords in v1) and a review of R12 (no ASP.NET Core Identity).
2. **Authenticator app (TOTP)** as a second factor for the admin area. Required in v2 by the
   constitution's Accepted Risks.
3. **Passkeys** (WebAuthn): an idea to evaluate, not a commitment.

## Complexity Tracking

No constitution violations are justified here. The two deferred gates (IX at the provider
choice, the VII re-check on a sleeping host) follow from decisions the maintainer deferred until
public launch; they are not violations.
