---

description: "Task list for MotoRefugio v1 — development and local testing only"
---

# Tasks: MotoRefugio v1 — Free Host Network for Motorcyclists

**Input**: Design documents from `specs/001-host-network-v1/` (plan.md, spec.md, research.md,
data-model.md, contracts/, quickstart.md) and `.specify/memory/constitution.md` v5.0.1
(including the maintainer decisions of 2026-12-29 that resolve the /speckit-analyze findings).

**Scope**: development and local testing only. Everything runs on the maintainer's laptop (app,
PostgreSQL 18, emails written as `.eml` files to `.mail/outbox/`, relay replies simulated from
`.mail/inbox/`) and in GitHub Actions CI on Linux. **Nothing from plan.md "Deferred until public
launch" is included**: no hosting, no Dockerfile or container smoke test, no SMTP/IMAP
implementations, no email allowlist, no `Site__Private` mode, no DPAs or processor register, no
off-provider backup, no Render/Neon-specific work, no laptop OS upgrade. The only backup task is
the nightly local dump of the development database `motorefugio_dev` (T128); test databases are
temporary and are not backed up.

**Tests**: required. The constitution (Development Workflow) and spec SC-005/SC-010 make the
mandatory suite compulsory. Mandatory tests are tagged **[C1]–[C21]**, numbered as in
plan.md "Mandatory test suite", and live in `tests/MotoRefugio.IntegrationTests/Constitution/`
with `[Trait("Category", "Constitution")]`.

**Pull requests**: each task is sized for one PR. Tasks that must ship together are marked
"(same PR as Txxx)". Every PR that changes the EF model includes its migration under
`src/MotoRefugio.Web/Data/Migrations/`.

**Data-model citations**: field constraints are canonical in `data-model.md`; tasks cite
`data-model.md Entity.Field` instead of repeating them.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel (different files, no dependency on an unfinished task)
- **[Story]**: user story from spec.md (US1–US7)
- Paths follow plan.md "Source Code": `src/MotoRefugio.Web/`, `tests/MotoRefugio.UnitTests/`,
  `tests/MotoRefugio.IntegrationTests/`

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: repository skeleton, build rules, CI and the secret scan.

- [x] T001 Create `MotoRefugio.sln`, `global.json` (SDK 10.0.x, rollForward latestPatch), `src/MotoRefugio.Web/MotoRefugio.Web.csproj` (ASP.NET Core 10 Razor Pages, net10.0), `tests/MotoRefugio.UnitTests/MotoRefugio.UnitTests.csproj` and `tests/MotoRefugio.IntegrationTests/MotoRefugio.IntegrationTests.csproj` (xUnit v3), with an empty `Program.cs` that serves one page
- [x] T002 Add `Directory.Build.props` (net10.0, nullable, TreatWarningsAsErrors, analyzers, `Microsoft.CodeAnalysis.BannedApiAnalyzers` with `BannedSymbols.txt` banning `DateTime.Now/UtcNow/Today` and `DateTimeOffset.Now/UtcNow`) and `Directory.Packages.props` (central pinned versions: Npgsql.EntityFrameworkCore.PostgreSQL 10.0.x, MailKit 5.x, Microsoft.AspNetCore.DataProtection.EntityFrameworkCore, xunit.v3, Microsoft.AspNetCore.Mvc.Testing, Microsoft.Extensions.TimeProvider.Testing; `RestorePackagesWithLockFile=true`), committing each project's `packages.lock.json`
- [x] T003 [P] Add `.gitattributes` (LF normalisation), `.gitignore` (`.mail/`, `*.pmtiles` except the committed placeholder, `.env*`, `*.dump`, `*.sql.gz`, `*.eml`, `bin/`, `obj/`) and `.editorconfig` used by `dotnet format`
- [x] T004 [P] Write the repository secret and personal-data scan in `scripts/repo-scan.ps1` and `scripts/repo-scan.sh` (gitleaks CLI + project rules: emails outside `example.invalid`/`example.com`, `.env` files, `*.dump`/`*.sql.gz`/`*.eml`, Data Protection key XML) and the hook `.githooks/pre-push` that runs it (Principle X)
- [x] T005 [P] Add `.github/workflows/ci.yml` (on PR and push to `main`): checkout, setup-dotnet 10.0.x, repo scan, `dotnet restore --locked-mode`, `dotnet build -warnaserror`, `dotnet format --verify-no-changes`, `dotnet test` with a `postgres:18` service container, a separate required step `dotnet test --filter-trait "Category=Constitution"`, `dotnet list package --vulnerable --include-transitive`. No Docker build and no deploy step (deferred)
- [x] T006 [P] Add `.github/dependabot.yml` (nuget and github-actions ecosystems)
- [x] T007 [P] Write `README.md` (link to quickstart.md, local-only scope, pre-push hook install `git config core.hooksPath .githooks`) and `docs/mfa-checklist.md` (MFA on the GitHub account and the maintainer's mailbox only)

**Checkpoint**: an empty app builds; CI is green on Linux; the scan blocks a planted fake secret.

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: configuration, clock, database, localisation, layout and security headers, sign-in,
email files, the retention-job framework and the moderator gate. Every user story needs them.

**⚠️ CRITICAL**: no user story work can begin until this phase is complete.

### Configuration, time and database

- [x] T008 Add the command-line verb dispatcher in `src/MotoRefugio.Web/Program.cs` and `src/MotoRefugio.Web/Cli/CommandRunner.cs` (verbs from contracts/jobs.md: `migrate`, `check-config`, `run-job`, `seed-synthetic`, `set-moderator`, `load-cities`; unknown verb → non-zero exit). Verbs are filled in by later tasks
- [x] T009 Add typed options with `ValidateOnStart` in `src/MotoRefugio.Web/Configuration/` (`ConnectionStrings:Main`, `Security:AbuseKey`, `Email:Sink` (`File` default in Development, `Console`, `InMemory`), `Jobs:Enabled`, `Jobs:RetentionMinutes`, `Jobs:RelaySeconds`, `Clock:OffsetDays`, `Retention:ProofDays`) ; in `Production` the app refuses to start (options validation at startup fails) while `Retention:ProofDays` is unset, so the missing TODO(RETENTION_PROOF) decision blocks launch visibly; and the `check-config` verb: refuses `Retention:ProofDays` unset in `Production`, `Clock:OffsetDays` outside `Development`, and any `Email:Sink` other than File/Console/InMemory; document every setting in `docs/configuration.md`
- [x] T010 [P] Register `TimeProvider.System` plus a Development-only offset provider (`Clock:OffsetDays`) and a `Europe/Madrid` "today" helper in `src/MotoRefugio.Web/Domain/Clock.cs`; unit tests for date-only today, `DateOnly.AddMonths` clamping (31 Aug + 6 months) in `tests/MotoRefugio.UnitTests/Domain/ClockTests.cs`
- [x] T011 Create `src/MotoRefugio.Web/Data/AppDbContext.cs` with explicit snake_case naming, Data Protection keys persisted with `Microsoft.AspNetCore.DataProtection.EntityFrameworkCore` (data-model.md DataProtectionKey), the `migrate` verb, and the initial migration
- [x] T012 Add the `Account` entity and configuration in `src/MotoRefugio.Web/Data/Entities/Account.cs` and `src/MotoRefugio.Web/Data/Configurations/AccountConfiguration.cs` (data-model.md Account.PublicId, Account.Email, Account.Pseudonym, Account.Languages, Account.InterfaceLanguage, Account.Bike, Account.IsTraveller, Account.IsModerator, Account.LastActivityOn, Account.InactivityWarnedOn, Account.NotificationsOptOut; unique indexes on `lower(email)` and `lower(pseudonym)`) with its migration
- [x] T013 Add `SiteSetting`, `JobLease` and `AbuseLogEntry` entities in `src/MotoRefugio.Web/Data/Entities/` (data-model.md SiteSetting.TravellerRegistrationOpen, JobLease.JobName, JobLease.LeasedUntil, JobLease.LastCompletedAt, AbuseLogEntry.Kind, AbuseLogEntry.KeyHash, AbuseLogEntry.CreatedAt) with a migration seeding the single SiteSetting row (closed)
- [x] T014 Add `LegalTextVersion` and `ConsentRecord` entities in `src/MotoRefugio.Web/Data/Entities/` (data-model.md LegalTextVersion.Document, LegalTextVersion.Version, LegalTextVersion.PublishedOn, ConsentRecord.AccountId, ConsentRecord.Kind, ConsentRecord.LegalTextVersionId, ConsentRecord.AcceptedAt) with a migration seeding draft version rows for the four documents (`privacy_notice`, `cookie_notice`, `terms`, `community_rules`)
- [x] T015 [P] Unit test that no entity property name matches `price|fee|cost|donation|payment` over the EF model (Principle I, FR-054) in `tests/MotoRefugio.UnitTests/Model/NoMoneyFieldsTests.cs`

### Test infrastructure

- [x] T016 Build the integration test host in `tests/MotoRefugio.IntegrationTests/Infrastructure/`: `AppFactory` (`WebApplicationFactory<Program>`, `Jobs__Enabled=false`, `FakeTimeProvider`, `Email__Sink=InMemory`), a per-class database cloned from `motorefugio_test_template` built from the migrations (`ConnectionStrings__Test`), a no-JS form client that reads the antiforgery token from the page, synthetic data builders (`@example.invalid` only), and a generic "snapshot every table in the EF model" helper used by later tests

### Security primitives, localisation, layout

- [x] T017 [P] Implement 32-byte base64url token generation, SHA-256 hashing, constant-time comparison and HMAC-SHA256 key hashing (`Security:AbuseKey`) in `src/MotoRefugio.Web/Domain/Tokens.cs`; unit tests in `tests/MotoRefugio.UnitTests/Domain/TokensTests.cs`
- [x] T018 Configure localisation in `src/MotoRefugio.Web/Program.cs` and `src/MotoRefugio.Web/Web/LanguageRouteConvention.cs`: `/{lang}/` prefix (`es`/`it`/`en`) on every user-facing page, route-value culture provider only (cookie provider removed, no culture cookie), `/` redirect by `Accept-Language`; `src/MotoRefugio.Web/Resources/SharedResource.{es,it,en}.resx`; test in `tests/MotoRefugio.IntegrationTests/Web/LocalizationTests.cs`
- [x] T019 Create `src/MotoRefugio.Web/Pages/Shared/_Layout.cshtml`, the footer (privacy notice, cookie notice, terms, community rules, report page, in the current language), the inline privacy-link partial `Pages/Shared/_PrivacyLink.cshtml` for forms, the home page `Pages/Index.cshtml` (`/{lang}/`) and `wwwroot/css/site.css` (system fonts, no external resources)
- [x] T020 Add `src/MotoRefugio.Web/Web/SecurityHeadersMiddleware.cs` with the exact CSP, `Referrer-Policy: same-origin` and `X-Content-Type-Options: nosniff` from contracts/http-routes.md "Global response rules", and configure the antiforgery cookie `mr_af` (HttpOnly, Secure, SameSite=Strict, session)
- [x] T021 [C5] Constitution test: crawl every GET route from the endpoint data source in ES/IT/EN and assert no URL to another origin in `src`, `href`, CSS `url()` or headers (legal outbound allowlist excepted) and the CSP header present, in `tests/MotoRefugio.IntegrationTests/Constitution/ThirdPartyOriginTests.cs` (new routes are covered automatically)
- [x] T022 Add the legal-page routes `/{lang}/legal/{document}/` and `/{lang}/legal/{document}/{version}/` in `src/MotoRefugio.Web/Pages/Legal/` rendering versioned partials `Pages/Legal/Texts/{document}/{version}/{lang}.cshtml`, with short placeholder drafts for the four documents in three languages marked TODO(LEGAL_REVIEW) (full texts in US6)

### Email files

- [x] T023 Implement `IEmailSender` with `FileEmailSender` (MimeKit message written as `.eml` to `./.mail/outbox/`, one-line console summary without the address), `ConsoleEmailSender` and `InMemoryEmailSender` in `src/MotoRefugio.Web/Mail/`; every message gets `Auto-Submitted: auto-generated`; sink chosen by `Email:Sink`
- [x] T024 Implement Razor email rendering to string in the recipient's `InterfaceLanguage` in `src/MotoRefugio.Web/Mail/EmailRenderer.cs`, the shared footer `src/MotoRefugio.Web/Emails/_Footer.cshtml` (privacy notice, project contact; the account page with export and delete only in emails to the holder of an existing account, never in E17 `account_deleted` nor in emails whose recipient has no account; unsubscribe link for notification emails), and the transactional/notification kind check that suppresses notification emails when `Account.NotificationsOptOut` (data-model.md Account.NotificationsOptOut) is set (contracts/emails.md rules 1, 5)

### Sessions and sign-in

- [x] T025 Add the `Session` entity and `DbTicketStore : ITicketStore` in `src/MotoRefugio.Web/Data/Entities/Session.cs` and `src/MotoRefugio.Web/Auth/DbTicketStore.cs` (data-model.md Session.Key, Session.AccountId, Session.SignInKind, Session.Ticket, Session.ExpiresAt); cookie authentication with `mr_session` (HttpOnly, Secure, SameSite=Lax, absolute 30 days), claims `Id`, `PublicId`, sign-in kind, and the moderator claim only when the session was created from a magic link (FR-048); migration
- [x] T026 Add activity tracking in `src/MotoRefugio.Web/Auth/ActivityTracker.cs`: updates data-model.md Account.LastActivityOn (date only, written only when it changes) and clears Account.InactivityWarnedOn; a page filter applies it on every signed-in POST
- [x] T027 Add the `SignInLink` entity and `SignInLinkService` in `src/MotoRefugio.Web/Data/Entities/SignInLink.cs` and `src/MotoRefugio.Web/Auth/SignInLinkService.cs` (data-model.md SignInLink.Kind, SignInLink.TokenHash, SignInLink.AccountId, SignInLink.PendingEmail, SignInLink.TargetPath, SignInLink.ExpiresAt, SignInLink.UsedAt): create magic (15 min) and email_link (7 days) links, atomic single-use consume, internal-path validation of TargetPath; migration
- [x] T028 Build the sign-in pages: `/{lang}/signin/` (same confirmation whether or not the email exists, sends E01 `magic_link` from `src/MotoRefugio.Web/Emails/E01_magic_link/{es,it,en}.cshtml`), `/s/{token}` (valid → mark used, session for the recipient with `SignInKind` = the link kind, activity, redirect to TargetPath or to signup completion; used/expired → "link no longer valid" + sign-in form with `next`, whose magic-link sign-in records activity), `/{lang}/signout/` and `/{lang}/signout-everywhere/` in `src/MotoRefugio.Web/Pages/SignIn/` and `src/MotoRefugio.Web/Pages/S/`
- [x] T029 Add rate limiting in `src/MotoRefugio.Web/Web/RateLimiting.cs` and `src/MotoRefugio.Web/Auth/AbuseLog.cs`: built-in per-IP fixed window on sign-in and report posts, plus per-email-hash counts in data-model.md AbuseLogEntry.KeyHash (HMAC, never the raw value); no captcha
- [x] T030 Add `src/MotoRefugio.Web/Mail/EmailLinkFactory.cs`: every site link in an email becomes an email_link SignInLink for the recipient and target page (contracts/emails.md rule 2); legal links stay plain URLs; the magic link, the unsubscribe link and every link in an email to the moderator (E02, E03: plain URLs, never sign-in links, FR-048) are the only exceptions
- [x] T031 [P] [C7] Constitution test: magic links are single-use and rejected after 15 minutes (FakeTimeProvider), and no password field exists in any form nor any password-like column in the EF model, in `tests/MotoRefugio.IntegrationTests/Constitution/MagicLinkTests.cs`
- [x] T032 [P] [C8] Constitution test: email sign-in links are single-use, rejected after 7 days, and sign in only the recipient account (also when another account is signed in), in `tests/MotoRefugio.IntegrationTests/Constitution/EmailSignInLinkTests.cs`
- [x] T033 [P] Integration tests for identical sign-in responses (no email enumeration) and sign-in rate limiting in `tests/MotoRefugio.IntegrationTests/Auth/SignInTests.cs`

### Unsubscribe and link-opening safety

- [x] T034 Implement `/u/{protected}` (GET and RFC 8058 one-click POST, no sign-in; `IDataProtector` purpose `unsubscribe.v1` over data-model.md Account.PublicId) with a resubscribe button (session POST) and `/{lang}/account/notifications/` in `src/MotoRefugio.Web/Pages/U/` and `src/MotoRefugio.Web/Pages/Account/Notifications.cshtml`; add `List-Unsubscribe` and `List-Unsubscribe-Post` headers to notification emails in `src/MotoRefugio.Web/Mail/`
- [x] T035 [P] [C10] Constitution test: the unsubscribe link sets the opt-out without signing in, in `tests/MotoRefugio.IntegrationTests/Constitution/UnsubscribeTests.cs`
- [x] T036 [C9] Constitution test harness: for each registered email-link type, open it without a session and assert (table snapshot from T016) that only the recipient's session, the used flag, the last-activity date and, for unsubscribe, the opt-out changed, in `tests/MotoRefugio.IntegrationTests/Constitution/EmailLinkNoStateChangeTests.cs`; covers magic and unsubscribe now; later stories register their link types

### Jobs and moderator gate

- [x] T037 Implement the job framework in `src/MotoRefugio.Web/Jobs/`: `JobLease` acquisition (`UPDATE … WHERE LeasedUntil < now`, data-model.md JobLease.LeasedUntil), `RetentionJob.RunOnceAsync` running ordered rules each in its own transaction with emails after commit and count-only logs, a `BackgroundService` + `PeriodicTimer` wrapper (`Jobs:RetentionMinutes`, disabled by `Jobs:Enabled=false`), and the `run-job retention|relay` verb
- [x] T038 Add retention rules 7 (anti-abuse log 30 days), 8 (sign-in links 1 day after expiry/use) and 9 (expired sessions) from data-model.md "Retention rules" in `src/MotoRefugio.Web/Jobs/Rules/`, and the startup gate in `src/MotoRefugio.Web/Program.cs` that runs `RetentionJob` once before Kestrel accepts requests (journal replay added in T097)
- [x] T039 [P] [C1] Constitution test (logs part): anti-abuse log entries at exactly 30 days are purged and one minute inside are kept, run twice, in `tests/MotoRefugio.IntegrationTests/Constitution/RetentionLogsTests.cs`; boundary tests for rules 8 and 9 in `tests/MotoRefugio.IntegrationTests/Jobs/RetentionSignInLinksAndSessionsTests.cs`
- [x] T040 Implement the email retry queue in `src/MotoRefugio.Web/Mail/RetryingEmailSender.cs` (decorator over `IEmailSender`: up to 3 retries after about 1, 5 and 30 minutes using `TimeProvider`; in-process queue; contracts/emails.md rule 7) and the `EmailFailure` entity (data-model.md EmailFailure.TemplateId, EmailFailure.RecipientAccountId, EmailFailure.Attempts, EmailFailure.ErrorKind, EmailFailure.FailedAt; no content, no address) with migration; extend retention rule 7 to purge `EmailFailure` rows after 30 days (FR-057)
- [x] T041 [P] Integration tests for email delivery failures (FR-057): with an `InMemoryEmailSender` set to fail, the send is retried with backoff (FakeTimeProvider), succeeds if a retry works, and after the last failure writes exactly one `EmailFailure` row with no message content and no address; the row is purged at 30 days and deleted with the recipient account, in `tests/MotoRefugio.IntegrationTests/Mail/EmailRetryTests.cs`
- [x] T042 Add the `Moderator` authorization policy, the `Areas/Moderation` area with its own layout (`src/MotoRefugio.Web/Areas/Moderation/Pages/_ViewStart.cshtml`), 403 for non-moderators, sign-in redirect for anonymous visitors, and for the moderator's account in a session from an email sign-in link a redirect to `/{lang}/signin/` asking for a magic-link sign-in (the policy requires the moderator claim, issued only to magic-link sessions, FR-048), and the `set-moderator <email>` verb (data-model.md Account.IsModerator); test that every `/mod/` route refuses a non-moderator (US7 s1, covers routes added later automatically) in `tests/MotoRefugio.IntegrationTests/Moderation/ModeratorAccessTests.cs`
- [x] T043 Add the `seed-synthetic` verb skeleton in `src/MotoRefugio.Web/Cli/SeedSynthetic.cs` (refuses in `Production`; `@example.invalid` addresses only); later stories extend it

**Checkpoint**: a person can request a magic link, open the `.eml` in `.mail/outbox/`, follow it and
get a session; CSP, localisation, retention framework and email retries work; C1 (logs), C5, C7,
C8, C9 (base), C10 pass.

---

## Phase 3: User Story 1 - Host signs up and submits a listing for review (Priority: P1) 🎯 MVP

**Goal**: a host signs up, creates a listing, the moderator approves or rejects it, and the
approved listing appears on the map and city list with city-level location only.

**Independent Test**: with the traveller switch closed, a synthetic host signs up, submits a
listing, the moderator approves it, and it appears on `/{lang}/browse/` (map and no-JS list) with
no contact data (quickstart V1, V2).

### Tests for User Story 1

- [x] T044 [P] [US1] Integration tests for signup (US1 s1–s3, FR-002, FR-003, FR-006): three separate unticked boxes (18+, privacy notice, terms), each required on its own and each recorded as its own ConsentRecord, consent records with version and timestamp, pseudonym unique case-insensitive and not an email or phone, one account per email, in `tests/MotoRefugio.IntegrationTests/Accounts/SignupTests.cs`
- [X] T045 [P] [US1] Integration tests for the listing lifecycle (US1 s4–s8, FR-014–FR-016, FR-056 without requests): created pending and hidden, moderator email E02 with a plain link (no `/s/` link), reject with reason shown on the account page, approve shows it publicly, pause/resume without review, city or house-rules edit returns to pending, "Delete listing" deletes it and keeps the account, in `tests/MotoRefugio.IntegrationTests/Listings/ListingLifecycleTests.cs`
- [X] T046 [P] [US1] Integration tests for moderation of listings: reject without reason refused, approve and reject each write one ModeratorDecision in the same transaction, consent record page shows versions and timestamps, in `tests/MotoRefugio.IntegrationTests/Moderation/ListingModerationTests.cs`
- [X] T047 [P] [US1] [C4] Constitution test: crawl every public route in ES/IT/EN with seeded synthetic data that includes emails, phone numbers and street addresses in fields that must never be rendered, and assert none appear in bodies or headers, in `tests/MotoRefugio.IntegrationTests/Constitution/PublicPageScanTests.cs` (new public routes are covered automatically)
- [X] T048 [P] [US1] [C21] Constitution test: a session created from an email sign-in link has no moderator rights (every `/mod/` route refuses it, also for the moderator's own account, and redirects to sign-in by magic link), the moderator's magic-link session gets in, and E02 and E03 contain no `/s/` link, in `tests/MotoRefugio.IntegrationTests/Constitution/ModeratorSessionTests.cs` (E03 part enabled in T111; the E03 assertion exists as a skipped test until T111)

### Implementation for User Story 1

- [x] T049 [US1] Implement signup completion `/{lang}/signup/` in `src/MotoRefugio.Web/Pages/Signup/` and `src/MotoRefugio.Web/Accounts/SignupService.cs`: pseudonym, languages, interface language (default from `Accept-Language`), three separate unticked boxes (18+, privacy notice, terms) with inline links; creates the Account (data-model.md Account.Pseudonym, Account.Languages, Account.InterfaceLanguage, Account.PublicId) and ConsentRecords (data-model.md ConsentRecord.Kind `age_18_plus`, `privacy_notice`, `terms`); host role only (traveller role in T068)
- [x] T050 [US1] Implement `/{lang}/account/` (own data, listing status and rejection reason) and `/{lang}/account/edit/` (pseudonym, languages, interface language; FR-007) in `src/MotoRefugio.Web/Pages/Account/`
- [x] T051 [P] [US1] Add `Region` and `City` entities (data-model.md Region.Code, Region.Country, Region.NameEs, Region.NameIt, Region.NameEn, Region.IsOpen, City.RegionId, City.Name, City.Lat, City.Lon) with migration, the `load-cities <csv>` verb in `src/MotoRefugio.Web/Cli/LoadCities.cs`, and `data/cities.csv` with a few launch-region cities at city-centre points
- [x] T052 [US1] Add `Listing` and `ModeratorDecision` entities with check constraints (data-model.md Listing.HostId, Listing.CityId, Listing.OffersSofa, Listing.OffersRoom, Listing.OffersTent, Listing.MaxPeople, Listing.HouseRules, Listing.MaxNights, Listing.BikeSpace, Listing.Status, Listing.RejectionReason, ModeratorDecision.Action, ModeratorDecision.SubjectPublicId, ModeratorDecision.TargetLabel, ModeratorDecision.Reason, ModeratorDecision.DecidedAt) with migration
- [x] T053 [P] [US1] Implement the listing state machine (data-model.md Listing "State transitions") in `src/MotoRefugio.Web/Domain/ListingStateMachine.cs` with unit tests in `tests/MotoRefugio.UnitTests/Domain/ListingStateMachineTests.cs`
- [X] T054 [US1] Implement `/{lang}/listing/new/` in `src/MotoRefugio.Web/Pages/Listing/New.cshtml` and `src/MotoRefugio.Web/Listings/ListingService.cs`: FR-013 fields only, city from an open region, separate unticked publication consent (data-model.md ConsentRecord.Kind `listing_publication`), status pending, E02 `listing_pending_mod` to the moderator with a plain link (`src/MotoRefugio.Web/Emails/E02_listing_pending_mod/{es,it,en}.cshtml`)
- [X] T055 [US1] Implement `/{lang}/listing/edit/`, `/{lang}/listing/pause/`, `/{lang}/listing/resume/` and `/{lang}/listing/delete/` (confirmation page, deletes the listing, keeps the account; request handling added in T072) in `src/MotoRefugio.Web/Pages/Listing/`; city or house-rules change returns to pending and sends E02 (FR-015)
- [X] T056 [US1] Implement the moderator pending queue `/{lang}/mod/listings/pending/` (house rules highlighted), approve and reject (reason required server-side) in `src/MotoRefugio.Web/Areas/Moderation/Pages/Listings/`, each writing a ModeratorDecision in the same transaction; emails E04 `listing_approved` (notification) and E05 `listing_rejected` (with reason) in `src/MotoRefugio.Web/Emails/`
- [X] T057 [P] [US1] Implement the consent record page `/{lang}/mod/users/{pseudonym}/consents/` in `src/MotoRefugio.Web/Areas/Moderation/Pages/Users/Consents.cshtml` (US1 s3)
- [X] T058 [US1] Implement the public browse city list `/{lang}/browse/` (grouped by country and region with counts, no JS), city page `/{lang}/cities/{city_id}/` and listing page `/{lang}/listings/{listing_id}/` (FR-021 fields, maximum number of people shown before the request button, recommendation count) in `src/MotoRefugio.Web/Pages/Browse/`, showing only approved listings
- [ ] T059 [P] [US1] Vendor MapLibre GL JS, the pmtiles protocol, a Latin glyph subset and a sprite with pinned versions and SHA-256 checksums in `src/MotoRefugio.Web/wwwroot/vendor/`, add a small committed placeholder tile set in `src/MotoRefugio.Web/wwwroot/tiles/`, and `scripts/build-tiles.ps1` documenting `pmtiles extract` (research R10)
- [ ] T060 [US1] Implement `src/MotoRefugio.Web/wwwroot/js/map.js` (progressive enhancement above the city list, city-centre pins from a `type="application/json"` block, no inline script), loaded only on the browse page; integration test for a `206 Partial Content` Range response on the `.pmtiles` file in `tests/MotoRefugio.IntegrationTests/Web/StaticTilesTests.cs`
- [X] T061 [US1] Extend `seed-synthetic` with hosts, listings in every status and a moderator, and register the E04/E05 link types in the C9 harness (T036)

**Checkpoint**: US1 works end to end on the laptop with the switch closed; C4 and C21 (E02 part) pass.

---

## Phase 4: User Story 2 - Traveller finds a host and sends a request (Priority: P1)

**Goal**: with the switch open, a traveller browses, signs up and sends a request; the host
accepts or declines with one click from the email link.

**Independent Test**: switch open, one approved listing; a new traveller sends a request; the
host opens the E06 link without a session and accepts with one click; the traveller gets E07
(quickstart V3–V6).

### Tests for User Story 2

- [ ] T062 [P] [US2] [C17] Constitution test: traveller signup (new account and become-traveller, including a hand-crafted POST) is refused while the switch is closed, host signup still works, and an existing traveller still sends requests, in `tests/MotoRefugio.IntegrationTests/Constitution/TravellerSwitchTests.cs`
- [ ] T063 [P] [US2] [C11] Constitution test: a fourth pending request is refused, including two parallel posts, and withdrawing frees a slot, in `tests/MotoRefugio.IntegrationTests/Constitution/PendingLimitTests.cs`
- [ ] T064 [P] [US2] [C2] [C18] [C19] Constitution tests: arrival more than 5 months after sending is refused (and arrival in the past); people < 1 or > 5, or more people than the listing's maximum (form and direct POST), is refused with a clear message stating the maximum; more than 7 nights or more than the host's maximum is refused, in `tests/MotoRefugio.IntegrationTests/Constitution/RequestRulesTests.cs`
- [ ] T065 [P] [US2] [C13] Constitution test (creation and cancellation part): accepting creates a StayRecord with only the two accounts and the dates; cancelling before arrival deletes it and sends E11, in `tests/MotoRefugio.IntegrationTests/Constitution/StayRecordTests.cs`
- [ ] T066 [P] [US2] Integration tests for the request flow: E06 link opened without a session signs in the host and leaves the request pending until the click (US2 s9, SC-011), accept/decline/withdraw, block auto-declines and hides the listing as "not available" (FR-018), requests to paused/rejected listings refused, host sees only FR-027 traveller data, in `tests/MotoRefugio.IntegrationTests/Requests/RequestFlowTests.cs`
- [ ] T067 [P] [US2] Integration test: `/{lang}/browse/` without JavaScript shows the city list with country, region and offer filters (C6, browse part; full core-flow test in T127), in `tests/MotoRefugio.IntegrationTests/Browse/BrowseNoJsTests.cs`

### Implementation for User Story 2

- [ ] T068 [US2] Add the traveller role: signup option and `/{lang}/account/become-traveller/` with bike (data-model.md Account.Bike, Account.IsTraveller), refused server-side while data-model.md SiteSetting.TravellerRegistrationOpen is false (FR-026), in `src/MotoRefugio.Web/Accounts/TravellerService.cs` and `src/MotoRefugio.Web/Pages/Account/BecomeTraveller.cshtml`
- [ ] T069 [US2] Add the bike field to `/{lang}/account/edit/` for travellers (data-model.md Account.Bike: required and ≤ 80 characters while Account.IsTraveller; not shown to non-travellers; FR-007, FR-004) in `src/MotoRefugio.Web/Pages/Account/Edit.cshtml`, with integration tests (edit saved, empty bike refused for a traveller, field absent for a host-only account) in `tests/MotoRefugio.IntegrationTests/Accounts/AccountEditTests.cs`
- [ ] T070 [US2] Implement the moderator switch `POST /{lang}/mod/switch/` with a ModeratorDecision (`switch_open`/`switch_close`, data-model.md ModeratorDecision.Action) and the approved-hosts-vs-20 count, in `src/MotoRefugio.Web/Areas/Moderation/Pages/Switch.cshtml`
- [ ] T071 [US2] Add the country, region and offer filters (GET form) to `/{lang}/browse/` and the map in `src/MotoRefugio.Web/Pages/Browse/Index.cshtml` and `src/MotoRefugio.Web/wwwroot/js/map.js`
- [ ] T072 [US2] Add `ContactRequest`, `StayRecord` and `Block` entities with check constraints (data-model.md ContactRequest.TravellerId, ContactRequest.HostId, ContactRequest.ListingId, ContactRequest.ArrivalOn, ContactRequest.DepartureOn, ContactRequest.People, ContactRequest.Message, ContactRequest.State, ContactRequest.SentAt, ContactRequest.HostSharesEmail, ContactRequest.TravellerSharesEmail, StayRecord.HostId, StayRecord.TravellerId, StayRecord.ArrivalOn, StayRecord.DepartureOn, StayRecord.InvitedOn, Block.BlockerId, Block.BlockedId) with migration
- [ ] T073 [P] [US2] Implement pure request rules (dates, 5-month limit, nights ≤ min(MaxNights, 7), people 1–5 and ≤ Listing.MaxPeople) in `src/MotoRefugio.Web/Domain/RequestRules.cs` with boundary unit tests in `tests/MotoRefugio.UnitTests/Domain/RequestRulesTests.cs`
- [ ] T074 [US2] Implement `/{lang}/listings/{listing_id}/request/` (people choices 1 up to data-model.md Listing.MaxPeople) and `RequestService.SendAsync` in `src/MotoRefugio.Web/Pages/Requests/New.cshtml` and `src/MotoRefugio.Web/Requests/RequestService.cs`: every server-side refusal from contracts/http-routes.md, 3-pending check under a row lock on the traveller's account row, `request_sent` abuse-log entry, E06 `request_new` to the host (Reply-To added in T084)
- [ ] T075 [US2] Implement the request page `/{lang}/requests/{id}/` (FR-027 data only) with accept, decline and withdraw POSTs in `src/MotoRefugio.Web/Pages/Requests/`; accept creates the StayRecord in the same transaction; emails E07 `request_accepted` and E08 `request_declined`
- [ ] T076 [US2] Implement `POST /{lang}/requests/{id}/cancel-stay/` (either party, before arrival; deletes the StayRecord; E11 `stay_cancelled`) in `src/MotoRefugio.Web/Pages/Requests/CancelStay.cshtml.cs`
- [ ] T077 [US2] Implement blocks `POST /{lang}/blocks/` and `POST /{lang}/blocks/{id}/delete/` in `src/MotoRefugio.Web/Pages/Blocks/` (auto-decline pending requests from the blocked user with E08; listing shown as "not available" to them, FR-018)
- [ ] T078 [US2] Extend "Delete listing" (T055) to decline every pending request with E08 and free the slots (FR-056), and add the C19 "Delete listing" assertions to `tests/MotoRefugio.IntegrationTests/Constitution/RequestRulesTests.cs`
- [ ] T079 [US2] Add retention rule 1 (pending → expired at SentAt + 7 days, E09 `request_expired`) in `src/MotoRefugio.Web/Jobs/Rules/ExpirePendingRequests.cs` and its [C1] boundary test (expiry part) in `tests/MotoRefugio.IntegrationTests/Constitution/RetentionRequestsTests.cs`
- [ ] T080 [US2] Add email templates E06–E09 and E11 in ES/IT/EN under `src/MotoRefugio.Web/Emails/`, list requests sent and received on `/{lang}/account/`, extend `seed-synthetic` with travellers, requests and stays, and register the new link types in the C9 harness (T036)

**Checkpoint**: US1 + US2 give a working host network without messaging; C2, C11, C13 (part),
C17, C18, C19 pass.

---

## Phase 5: User Story 3 - Host and traveller talk through the email relay (Priority: P1)

**Goal**: replies to opaque relay addresses are forwarded without revealing addresses; email
exchange after both agree.

**Independent Test**: drop `.eml` replies from host, traveller and a third address into
`.mail/inbox/`, run `run-job relay`; forwards in `.mail/outbox/` reveal no address; the third
party is not forwarded; after both click "share my email", each gets E12 (quickstart V7, V8).

### Tests for User Story 3

- [ ] T081 [P] [US3] Integration tests for every relay guarantee in contracts/relay.md (no sender address or revealing header in the forward, third party not forwarded, blocked sender not forwarded, attachments dropped, auto-replies dropped, unknown or purged token gets E19 `relay_ended` at most once per sender per day, nothing from the body stored in the database, a forward that still fails after the retries sends E19 `relay_failed` to the sender and writes one EmailFailure row (FR-057)), in `tests/MotoRefugio.IntegrationTests/Relay/RelayProcessorTests.cs`
- [ ] T082 [P] [US3] Integration tests for email sharing (US3 s2, s3): no disclosure with one agreement, E12 to both when both agree, never on a public page, in `tests/MotoRefugio.IntegrationTests/Requests/EmailExchangeTests.cs`

### Implementation for User Story 3

- [ ] T083 [US3] Add the `RelayAddress` entity (data-model.md RelayAddress.ContactRequestId, RelayAddress.Party, RelayAddress.TokenHash) with migration and `src/MotoRefugio.Web/Relay/RelayAddressService.cs` creating the two addresses when a request is sent; relay domain from a `Relay:Domain` setting (local default `relay.localhost`)
- [ ] T084 [US3] Put the right party's relay address in the `Reply-To` of E06 and E07 in `src/MotoRefugio.Web/Requests/RequestService.cs` and the email templates
- [ ] T085 [P] [US3] Implement `IRelayInbox` with `DirectoryRelayInbox` (reads and deletes `.eml` files in `./.mail/inbox/`) and `InMemoryRelayInbox` in `src/MotoRefugio.Web/Relay/`
- [ ] T086 [US3] Implement `RelayProcessor` steps 1–8 of contracts/relay.md in `src/MotoRefugio.Web/Relay/RelayProcessor.cs` (MimeKit parsing, header stripping, plain-text body only, E18 `relayed_message`, E19 `relay_ended`/`relay_failed`, `relay_rejected` and `relay_ended_reply` abuse-log entries, delete after handling) and `RelayJob` with its JobLease and hosted wrapper (`Jobs:RelaySeconds`) in `src/MotoRefugio.Web/Jobs/RelayJob.cs`
- [ ] T087 [US3] Implement `POST /{lang}/requests/{id}/share-email/` (state accepted; E12 `email_exchange` to both when both agree) in `src/MotoRefugio.Web/Pages/Requests/ShareEmail.cshtml.cs`
- [ ] T088 [US3] Add retention rule 2 (delete contact requests and relay addresses at SentAt + 6 months, any state) in `src/MotoRefugio.Web/Jobs/Rules/PurgeContactRequests.cs` and its [C1] boundary test (6-month part, including "the token no longer forwards") in `tests/MotoRefugio.IntegrationTests/Constitution/RetentionRequestsTests.cs`
- [ ] T089 [US3] Add templates E12, E18, E19 in ES/IT/EN under `src/MotoRefugio.Web/Emails/` and document the local reply simulation (copy an outbox `.eml`, edit From/To, drop in `.mail/inbox/`) in `docs/relay-local.md`

**Checkpoint**: messaging works locally with `.eml` files; C1 is complete.

---

## Phase 6: User Story 5 - Control over own data: export and deletion (Priority: P1)

**Goal**: export, self-service deletion with full cascade, DeletionJournal, inactivity rules.

**Independent Test**: a synthetic user with a listing, requests, a stay, a block and a session
deletes the account from an email link with one confirmation; nothing about them remains except
the three survivors: ConsentProof, the DeletionJournal row and the free text of reports and
moderator decision notes about them (12 months after the decision, unlinked, moderator only)
(quickstart V10).

### Tests for User Story 5

- [ ] T090 [P] [US5] [C3] Constitution test: deletion requires a session and one confirmation (opening the link deletes nothing), then for a host and for a traveller iterate `DbContext.Model.GetEntityTypes()` and assert no row references the account by FK, email or pseudonym, and that only the three survivors remain: ConsentProof, the DeletionJournal entry and the unlinked Report/ModeratorDecision text, in `tests/MotoRefugio.IntegrationTests/Constitution/DeletionCascadeTests.cs`
- [ ] T091 [P] [US5] [C15] Constitution test: sign-in, opening an email link (before sign-in) and a signed-in POST each update the last-activity date (stored as a date only); warning E16 at 24 months; deletion 30 days after the warning without activity; activity after the warning cancels deletion; the E16 link is rejected on day 8 (signs no one in, shows the magic-link form) and a magic-link sign-in from `/{lang}/signin/` on day 20 updates the last-activity date and cancels the deletion, in `tests/MotoRefugio.IntegrationTests/Constitution/InactivityTests.cs`
- [ ] T092 [P] [US5] [C16] Constitution test: deletion writes a DeletionJournal row with only the random id and the date; rows at 30 days are purged; after a simulated restore (database cloned before the deletion with `CREATE DATABASE … TEMPLATE`, app started on it) the journalled account is gone before the first request is served, in `tests/MotoRefugio.IntegrationTests/Constitution/DeletionJournalTests.cs`
- [ ] T093 [P] [US5] Integration tests for deletion notifications (US5 s3, FR-010, edge cases): a host deleting the account with an accepted stay not yet started cancels it and sends E11 to the traveller; a traveller doing the same sends E11 to the host; a stay already started is deleted without E11; other parties' pending requests get E10, in `tests/MotoRefugio.IntegrationTests/Accounts/DeletionNotificationsTests.cs`
- [ ] T094 [P] [US5] Integration tests for export (US5 s1, FR-008, FR-052): JSON attachment with all own data and no other party's email, in `tests/MotoRefugio.IntegrationTests/Accounts/ExportTests.cs`
- [ ] T095 [P] [US5] Integration tests for data-rights requests: recording each `rights_*` type on `/{lang}/mod/rights-requests/` writes exactly one ConsentProof row with the kind and the date received and, when the requester has an account, its PublicId (no email, no pseudonym, no free text); a request from someone without an account is recorded with SubjectPublicId null; recording the answer sets only the answer date and the outcome; the page shows the answer deadline one month after receipt, an unknown type or outcome or a non-moderator is refused, and the row survives the account's deletion, in `tests/MotoRefugio.IntegrationTests/Moderation/RightsRequestsTests.cs`

### Implementation for User Story 5

- [ ] T096 [US5] Add the `Report` entity (data-model.md Report.TargetListingId, Report.TargetAccountId, Report.TargetReferenceId, Report.Reason, Report.ReporterContact, Report.State, Report.CreatedAt, Report.ClosedAt; FKs to Listing and Account `ON DELETE SET NULL`; Report.TargetReferenceId created as a nullable column whose FK to Reference is added in T116; no database CHECK on the targets, because a deleted target becomes NULL: "exactly one target at creation" is enforced in application code in T111 and tested in T106) with migration in `src/MotoRefugio.Web/Data/Entities/Report.cs`, so the deletion cascade (T098) can unlink reports; the public report page comes in T111
- [ ] T097 [US5] Add `ConsentProof` and `DeletionJournal` entities (data-model.md ConsentProof.SubjectPublicId (nullable for `rights_*` proofs), ConsentProof.Kind, ConsentProof.Version, ConsentProof.OccurredAt, ConsentProof.CreatedAt, ConsentProof.AnsweredOn, ConsentProof.Outcome, DeletionJournal.SubjectPublicId, DeletionJournal.DeletedOn) with migration, and add retention rule 0 (journal replay) to the startup gate before the first `RetentionJob` run in `src/MotoRefugio.Web/Program.cs` and `src/MotoRefugio.Web/Jobs/Rules/ReplayDeletionJournal.cs`
- [ ] T098 [US5] Implement `AccountDeletionService` following data-model.md "Deletion cascade" steps 1–5 in `src/MotoRefugio.Web/Accounts/AccountDeletionService.cs` (ConsentProof, DeletionJournal, unlinked ModeratorDecision via data-model.md ModeratorDecision.TargetLabel and ModeratorDecision.SubjectPublicId with its Reason kept, Report targets set to NULL with their text kept, DB cascade, emails E10 `request_closed`, E11 to the other party of every accepted stay not yet started (host or traveller deleted), E17 `account_deleted` after commit)
- [ ] T099 [US5] Implement `/{lang}/account/delete/` (GET confirmation listing what will be deleted, POST one confirmation → cascade, sign out, confirmation page) in `src/MotoRefugio.Web/Pages/Account/Delete.cshtml`
- [ ] T100 [P] [US5] Implement `/{lang}/account/export.json` (`System.Text.Json`, `Content-Disposition: attachment`) in `src/MotoRefugio.Web/Pages/Account/Export.cshtml.cs` and `src/MotoRefugio.Web/Accounts/ExportService.cs`
- [ ] T101 [US5] Add retention rules 5 and 6 (inactivity warning E16 stating the 30-day period, the deletion date, and that after 7 days the link expires and a sign-in by magic link from the sign-in page counts as activity; inactivity deletion through `AccountDeletionService`), rule 10 (DeletionJournal purge at 30 days) and rule 11 (ConsentProof purge by `Retention:ProofDays`, skipped when unset outside Production) in `src/MotoRefugio.Web/Jobs/Rules/`, with boundary tests for rules 10 and 11 in `tests/MotoRefugio.IntegrationTests/Jobs/RetentionJournalAndProofTests.cs`
- [ ] T102 [US5] Add templates E10, E16, E17 in ES/IT/EN under `src/MotoRefugio.Web/Emails/` and register the account and delete link types in the C9 harness (T036)
- [ ] T103 [US5] Implement the moderator page `/{lang}/mod/rights-requests/` in `src/MotoRefugio.Web/Areas/Moderation/Pages/RightsRequests.cshtml` (contracts/http-routes.md): records each data-subject rights request received by email as a ConsentProof row (data-model.md ConsentProof.SubjectPublicId, set only when the requester has an account and null otherwise, ConsentProof.Kind `rights_access` / `rights_rectification` / `rights_erasure` / `rights_restriction` / `rights_objection` / `rights_portability`, ConsentProof.OccurredAt = date received), records the answer (data-model.md ConsentProof.AnsweredOn, ConsentProof.Outcome) and lists recent ones with their answer deadline; nothing else about the request is stored; document the procedure and the one-month answer deadline from receipt (Principle VI, art. 12(3) GDPR) in `docs/rights-requests.md`

**Checkpoint**: C3, C15, C16 pass; data rights work end to end; future stays are cancelled with E11 on deletion.

---

## Phase 7: User Story 6 - Legal pages and reporting (Priority: P1)

**Goal**: complete versioned legal texts in three languages, new-version acceptance, public
reporting and the contact page.

**Independent Test**: every page in ES/IT/EN links to the privacy notice in the footer and next to
every form; a visitor without an account reports a listing and the moderator gets E03
(quickstart V12).

### Tests for User Story 6

- [ ] T104 [P] [US6] Integration tests: every page in ES/IT/EN has a working footer link to the privacy notice and every form has the inline link (SC-006); past versions are retrievable, in `tests/MotoRefugio.IntegrationTests/Legal/LegalLinksTests.cs`
- [ ] T105 [P] [US6] Integration test: across all routes only `mr_session` and `mr_af` cookies are ever set, and the cookie notice lists both with purpose and duration (US6 s2, FR-041), in `tests/MotoRefugio.IntegrationTests/Legal/CookieInventoryTests.cs`
- [ ] T106 [P] [US6] Integration tests: report without an account is stored, sends E03, shows the confirmation and email fallback, and is rate-limited; a report with no target or with more than one target is refused at creation (application check, no database CHECK); a new privacy/terms version must be accepted at next sign-in and is recorded with version and time (FR-043), in `tests/MotoRefugio.IntegrationTests/Reports/ReportTests.cs` and `tests/MotoRefugio.IntegrationTests/Legal/NewTermsTests.cs`

### Implementation for User Story 6

- [ ] T107 [P] [US6] Draft the privacy notice in ES/IT/EN with every art. 13 GDPR element, the 30-day backup rotation and no selective restore (FR-011), the 12-month retention of report text and moderator decision notes after the decision, also after account deletion (FR-058, TODO(RETENTION_MODERATION)), and failed-email records in the 30-day log (FR-057), and TODO(CONTROLLER_IDENTITY)/TODO(LEGAL_REVIEW) markers, in `src/MotoRefugio.Web/Pages/Legal/Texts/privacy_notice/{version}/{es,it,en}.cshtml`
- [ ] T108 [P] [US6] Draft the cookie notice in ES/IT/EN (`mr_session`, `mr_af`: name, purpose, duration; no banner) in `src/MotoRefugio.Web/Pages/Legal/Texts/cookie_notice/{version}/{es,it,en}.cshtml`
- [ ] T109 [P] [US6] Draft the terms and community rules in ES/IT/EN with the FR-042 statements and exactly the FR-027 list, in `src/MotoRefugio.Web/Pages/Legal/Texts/terms/` and `src/MotoRefugio.Web/Pages/Legal/Texts/community_rules/`, plus a migration adding their LegalTextVersion rows
- [ ] T110 [US6] Implement `/{lang}/accept-new-terms/` shown after sign-in when a newer privacy or terms version exists, recording new ConsentRecords (data-model.md ConsentRecord.Kind, ConsentRecord.LegalTextVersionId), in `src/MotoRefugio.Web/Pages/AcceptNewTerms.cshtml`
- [ ] T111 [US6] Implement `/{lang}/report/` over the Report entity from T096 (public, rate-limited, exactly one target enforced at creation in `ReportService`, E03 `report_mod`, email fallback and DSA contact with TODO(CONTROLLER_IDENTITY)) in `src/MotoRefugio.Web/Pages/Report/` and `src/MotoRefugio.Web/Reports/ReportService.cs`
- [ ] T112 [P] [US6] Implement `/{lang}/contact/` (project email placeholder, rights-request route) in `src/MotoRefugio.Web/Pages/Contact.cshtml`
- [ ] T113 [P] [US6] Write `docs/legal/balancing-tests.md` with one balancing test for every processing with legal basis 6.1.f in the spec's Data Inventory: blocks, reports, moderator decision log, 12-month moderation text after account deletion with art. 17(3)(e), server/anti-abuse log including failed-email records, aggregate statistics, inactivity warning and inactivity deletion, the 3-pending request limit, and moderator notification emails (E02, E03) and `docs/retention.md` (every retention rule and its job rule number)

**Checkpoint**: all P1 stories done; US6 acceptance passes.

---

## Phase 8: User Story 4 - Two-way references after a stay (Priority: P2)

**Goal**: invitations after the stay, one reference per party, simultaneous reveal, computed
recommendation count.

**Independent Test**: a stay ending in the past; both invited; one writes (hidden); the other
writes (both revealed at once); in a second run only one writes and it is revealed at day 14
(quickstart V9).

### Tests for User Story 4

- [ ] T114 [P] [US4] [C12] [C13] Constitution tests: invitations at departure; references hidden from everyone but the author before reveal; both revealed at the same moment when both are written; at day 14 the written one is revealed and the window closes; a second reference by the same party is refused; the StayRecord is deleted when the window closes, in `tests/MotoRefugio.IntegrationTests/Constitution/ReferenceRevealTests.cs`
- [ ] T115 [P] [US4] [C14] Constitution test: deleting an account removes references written by and about it and its recommendation count, in `tests/MotoRefugio.IntegrationTests/Constitution/DeletionReferencesTests.cs`

### Implementation for User Story 4

- [ ] T116 [US4] Add the `Reference` entity (data-model.md Reference.AuthorId, Reference.SubjectId, Reference.StayRecordId, Reference.Text, Reference.Recommends, Reference.WrittenAt, Reference.RevealedAt; unique `(StayRecordId, AuthorId)`) with migration, which also adds the FK data-model.md Report.TargetReferenceId → Reference (`ON DELETE SET NULL`) to the Report table created in T096
- [ ] T117 [US4] Add retention rule 3 (invitations E13 `reference_invite`, sets StayRecord.InvitedOn) and rule 4 (reveal, close window, delete StayRecord, E14 `references_revealed`) in `src/MotoRefugio.Web/Jobs/Rules/`, with templates E13 and E14 in ES/IT/EN, and register the E13 link type in the C9 harness (T036)
- [ ] T118 [US4] Implement `/{lang}/stays/{stay_id}/reference/` (party only, window open, not blocked by the subject, one confirmation, second submission refused) in `src/MotoRefugio.Web/Pages/Stays/Reference.cshtml` and `src/MotoRefugio.Web/References/ReferenceService.cs`
- [ ] T119 [US4] Show published references and the computed recommendation count (no stored counter, no stars) on listing pages and, for travellers, on the request page (FR-038, FR-039) in `src/MotoRefugio.Web/Pages/Browse/Listing.cshtml` and `src/MotoRefugio.Web/Pages/Requests/Show.cshtml`; extend `seed-synthetic` with references
- [ ] T120 [US4] Implement `/{lang}/account/references/` (session; published references about the signed-in person with the computed recommendation count, plus the references they wrote, also before reveal; FR-039, FR-035) in `src/MotoRefugio.Web/Pages/Account/References.cshtml`, linked from `/{lang}/account/`, with an integration test (own published references shown, unrevealed references about them hidden) in `tests/MotoRefugio.IntegrationTests/References/OwnReferencesTests.cs`

**Checkpoint**: references work; C12, C13, C14 pass.

---

## Phase 9: User Story 7 - Moderator administration and statistics (Priority: P2)

**Goal**: the rest of the admin area: dashboard, removals with reasons, user deletion, reports,
decision log and statistics.

**Independent Test**: as moderator, approve one listing, reject another, remove a reference,
open the switch, view a consent record and see all actions in the decision log; the statistics
page shows only counts.

### Tests for User Story 7

- [ ] T121 [P] [US7] Integration tests: remove listing, remove reference and delete user are refused without a reason, each is logged, the reason is emailed to the affected person, the moderator cannot delete themselves; removing a listing declines its pending requests with E08 to each traveller (slots freed) and sends E21 to the host and closes the open reports about that listing (`State = closed`, `ClosedAt` set); the dashboard lists `EmailFailure` rows; and the statistics page shows only the FR-049 counts (requests sent, accepted, declined, expired, withdrawn, cancelled) with no per-person rows, in `tests/MotoRefugio.IntegrationTests/Moderation/ModerationActionsTests.cs`
- [ ] T122 [P] [US7] [C20] Constitution test: after deleting an account that was reported and the subject of moderator decisions, the report text and decision notes remain (unlinked, `deleted-user`), appear only on `/mod/` pages and on no public page, closed reports and decisions at exactly 12 months are purged by retention rule 12 while those one day inside and open reports are kept (run twice), in `tests/MotoRefugio.IntegrationTests/Constitution/ModerationTextRetentionTests.cs`

### Implementation for User Story 7

- [ ] T123 [US7] Implement the dashboard `/{lang}/mod/` (pending count, open reports, switch with approved hosts vs 20, each job's data-model.md JobLease.LastCompletedAt, and failed emails from data-model.md EmailFailure with the recipient's pseudonym) and the decision log `/{lang}/mod/decisions/` in `src/MotoRefugio.Web/Areas/Moderation/Pages/`
- [ ] T124 [US7] Implement `POST /{lang}/mod/listings/{id}/remove/` (declines every pending request with E08 and frees the slots, closes the open reports about that listing by setting data-model.md Report.State = closed and Report.ClosedAt, E21 `listing_removed` to the host with the reason), `POST /{lang}/mod/references/{id}/remove/` (E15 `reference_removed` to author and subject) and `POST /{lang}/mod/users/{pseudonym}/delete/` (cascade via `AccountDeletionService`, E17 with the reason), each with a required reason and a ModeratorDecision, in `src/MotoRefugio.Web/Areas/Moderation/Pages/`; templates E15 and E21 in ES/IT/EN
- [ ] T125 [US7] Implement `/{lang}/mod/reports/` with `POST /{lang}/mod/reports/{id}/close/` (sets data-model.md Report.State = closed and Report.ClosedAt) and the statistics page `/{lang}/mod/stats/` (`COUNT … GROUP BY` over own tables, requests by all six states including withdrawn and cancelled; never reads Account.LastActivityOn) in `src/MotoRefugio.Web/Areas/Moderation/Pages/`
- [ ] T126 [US7] Add retention rule 12 (delete closed Reports at ClosedAt + 12 months and ModeratorDecisions at DecidedAt + 12 months, FR-058) in `src/MotoRefugio.Web/Jobs/Rules/PurgeModerationText.cs`, and add it to `docs/retention.md`

**Checkpoint**: all user stories complete; C20 passes.

---

## Phase 10: Polish & Cross-Cutting Concerns (local only)

- [ ] T127 [C6] Constitution test: every core flow of FR-050 (browse, sign up and sign in, send and answer a request, write a reference, block, pause or delete a listing, unsubscribe, export and delete, read notices, report) completes with the no-JS client, and browse shows the city list, in `tests/MotoRefugio.IntegrationTests/Constitution/NoJavaScriptCoreFlowsTests.cs`
- [ ] T128 [P] Write the nightly local backup `scripts/backup-local.ps1` (`pg_dump -Fc` of the development database `motorefugio_dev` to a folder outside the repository; test databases are temporary and never backed up; delete dumps older than 30 days, never selective restore) and document its Windows Task Scheduler registration and the local restore in `docs/restore.md`
- [ ] T129 Add the retention catch-up test (clock moved 40 days in one step; one run applies every overdue rule) in `tests/MotoRefugio.IntegrationTests/Jobs/RetentionCatchUpTests.cs`
- [ ] T130 [P] Add a test that every email template in `src/MotoRefugio.Web/Emails/` exists in ES/IT/EN, has the footer (with the account-page link except in E17 and emails to recipients without an account), uses only email sign-in links for site URLs, and that every link type is registered in the C9 harness, in `tests/MotoRefugio.IntegrationTests/Mail/EmailTemplateTests.cs`
- [ ] T131 [P] Add `GET /healthz` (200 when the database answers, no details) in `src/MotoRefugio.Web/Program.cs` and extend `check-config` to fail when any page template references a non-self origin
- [ ] T132 [P] Add a page-weight test (HTML+CSS ≤ 60 KB compressed per page; map JS only on browse) in `tests/MotoRefugio.IntegrationTests/Web/PageWeightTests.cs`
- [ ] T133 [P] Write the local timing check `scripts/timing-check.ps1` (warm-up, then 200 requests per main page type to localhost with seeded synthetic data, prints p95 per page and fails above 300 ms; quickstart V15)
- [ ] T134 Run the final validation on the laptop: quickstart.md §2–§4 (V1–V16, with V11 using a dump of `motorefugio_dev` from `scripts/backup-local.ps1`), including the manual stopwatch checks V4 (SC-001: listing to sent first request in under 3 minutes) and V14 (SC-002: home page to listing submitted in under 5 minutes) and the p95 ≤ 300 ms timing check V15; record the times in the PR and update `specs/001-host-network-v1/quickstart.md` with any corrected command

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: none.
- **Foundational (Phase 2)**: after Setup; blocks every story.
- **US1 (Phase 3)**: after Foundational. MVP.
- **US2 (Phase 4)**: after US1 (needs approved listings and the signup page).
- **US3 (Phase 5)**: after US2 (relay addresses belong to contact requests).
- **US5 (Phase 6)**: after Foundational for export/deletion of accounts and listings; its cascade
  test covers whatever entities exist, so it can follow US1 directly if needed. Planned after US3
  so the cascade covers requests, stays and relay addresses on first delivery.
- **US6 (Phase 7)**: after Foundational (T022 legal routes) and T096 (Report entity, created at the
  start of US5 implementation so the deletion cascade T098 can unlink reports); the reference
  target FK is added with the Reference entity in T116 (US4).
- **US4 (Phase 8)**: after US2 (stays) and US5 (C14 extends the cascade).
- **US7 (Phase 9)**: after US4, US5 and US6 (remove reference, delete user, reports).
- **Polish (Phase 10)**: after all stories; T128 (backup script) and T133 (timing script) may be done any time after T011.

### Within each story

Tests first (they must fail), then entities + migration, then services, then pages, then emails
and seed data. One migration per PR that touches the model.

### Parallel Opportunities

- Setup: T003–T007 together after T001–T002.
- Foundational: T010, T015, T017 in parallel; T031–T033 and T035 in parallel once sign-in exists; T041 once T040 exists.
- US1: tests T044–T048 together; T051, T053, T057, T059 in parallel with the listing work.
- US2: tests T062, T063–T067 together; T073 in parallel with T072.
- US5: tests T090–T092, T093, T094 and T095 together; T100 in parallel with T098–T099; T103 after T097.
- US6: T107–T109, T112, T113 in parallel (different files).

## Parallel Example: User Story 1

```text
Together: T044 SignupTests, T045 ListingLifecycleTests, T046 ListingModerationTests, T047 PublicPageScanTests
Then in parallel: T051 Region/City + load-cities, T053 ListingStateMachine, T059 vendored map files
```

## Implementation Strategy

### MVP first

1. Phases 1–2 (T001–T043).
2. Phase 3 US1 (T044–T061): founding hosts can sign up and be approved on the laptop.
3. Stop and validate with quickstart V1, V2.

### Incremental delivery

US2 (requests) → US3 (relay) → US5 (data rights) → US6 (legal, reporting) → US4 (references) →
US7 (full admin) → Polish. Each phase ends at a checkpoint with its own tests green in CI.

## Notes

- Mandatory suite coverage: C1 T039+T079+T088; C2 T064; C3 T090; C4 T047; C5 T021; C6 T067+T127;
  C7 T031; C8 T032; C9 T036 (+ link types in T061, T080, T102, T117, checked by T130); C10 T035;
  C11 T063; C12 T114; C13 T065+T114; C14 T115; C15 T091; C16 T092; C17 T062; C18 T064; C19
  T064+T078; C20 T122 (+ rule 12 in T126); C21 T048.
- Other tests added on 2026-12-29: email retries and failure records T041; deletion notifications
  (future stays cancelled) T093; moderator listing removal declining pending requests T121.
- Tests added by the /speckit-analyze fixes of 2026-12-29: bike edit T069; data-rights requests
  T095 (page T103, `docs/rights-requests.md`); `relay_failed` in T081; own references T120;
  listing removal closes its reports in T121.
- Out of scope here (plan.md "Deferred until public launch"): Dockerfile and container smoke test,
  SMTP sender, IMAP inbox, email allowlist, `Site__Private` Basic auth, forwarded headers, HSTS in a
  deployed environment, DPAs and `docs/processors.md`, off-provider encrypted backup, the
  empty-inbox-no-database-connection test (Neon budget, quickstart L1), laptop OS upgrade.
- v2 backlog (plan.md), not tasked: optional password sign-in, TOTP for the admin area, passkeys.
