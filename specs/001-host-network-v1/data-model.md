# Data Model: MotoRefugio v1

**Feature**: `specs/001-host-network-v1` | **Date**: 2026-12-29 | **Plan**: [plan.md](./plan.md)

PostgreSQL 18 through **EF Core 10** code-first entities and committed migrations (research R2).
Only the fields in the spec's **Data Inventory** and the constitution v5.0.0 data constraints are
stored. Fields marked *(system)* are technical values with no personal content (ids, states,
hashes).

Conventions:
- Entities live in `src/MotoRefugio.Web/Data/Entities/`, with configuration in one
  `IEntityTypeConfiguration<T>` per entity. Table and column names are `snake_case` (set
  explicitly in `OnModelCreating`; no naming package).
- Every table has `Id` (`bigint`, identity). `Account` also has `PublicId` (UUID v4, random,
  **not derived from email or pseudonym**). It is the only identifier that leaves the live
  tables (ConsentProof, DeletionJournal), as the constitution's DeletionJournal rule requires.
  It is listed in the spec's Data Inventory (contract 6.1.b while the account exists; system
  only, never shown on a page; used only inside protected values: session ticket, unsubscribe
  link).
- Every FK that points at an account is `ON DELETE CASCADE` unless stated otherwise. The
  cascade test walks `DbContext.Model.GetEntityTypes()` (research R9).
- Times are `timestamp with time zone` (UTC, `DateTimeOffset`). Dates are `date` (`DateOnly`).
  "Today" is computed in `Europe/Madrid` from the injected `TimeProvider`.
- "Months" are calendar months with day clamping (`DateOnly.AddMonths`: 31 Aug + 6 months =
  28/29 Feb).
- Check constraints and unique indexes are declared in the model, so they are part of the
  migrations.

---

## Account

One person: host, traveller or both (FR-005).

| Field | Type | Rules | Source |
|---|---|---|---|
| PublicId | uuid | unique; `Guid.NewGuid()` (v4, random) | Inventory ("Account random identifier"); DeletionJournal |
| Email | text(≤ 254) | unique index on `lower(email)`; valid address; never rendered publicly (FR-052) | Inventory |
| Pseudonym | text(3–30) | unique index on `lower(pseudonym)`; no `@`, fewer than 7 digits (FR-006) | Inventory |
| Languages | text[] | ≥ 1 ISO 639-1 code from a fixed list | Inventory |
| InterfaceLanguage | text `es`/`it`/`en` (check) | default from `Accept-Language` at signup | Inventory |
| Bike | text(≤ 80), null | required when `IsTraveller` (FR-004) | Inventory |
| IsTraveller | bool | can become true only while the traveller switch is open (FR-005, FR-026); never reset by the switch | *(system, "traveller flag")* |
| IsModerator | bool | set only by the `set-moderator` command, never through the web | *(system)* |
| LastActivityOn | date | **date only**. Updated on sign-in, on any email-link open (even before sign-in) and on any signed-in POST (VII, FR-012). Written only if it changes (at most one write per account per day) | Inventory |
| InactivityWarnedOn | date, null | set when the 24-month warning is sent; cleared on activity | Inventory ("inactivity warning date") |
| NotificationsOptOut | bool | set by the unsubscribe link | Inventory |

**States**: `active` → (24 months without activity) `warned` → (activity) `active`, or (30 days
without activity after the warning) **deleted with the full cascade**.

## ConsentRecord

| Field | Type | Rules |
|---|---|---|
| AccountId | FK Account (CASCADE) | |
| Kind | text `privacy_notice` / `terms` / `listing_publication` / `age_18_plus` | each one is a separate, unticked, affirmative action (V); signup has three separate boxes (18+, privacy notice, terms) and writes three rows (FR-002) |
| LegalTextVersionId | FK LegalTextVersion (RESTRICT), null for `age_18_plus` | |
| AcceptedAt | timestamptz | |

A new privacy or terms version is accepted at the next sign-in. Each acceptance is a new row
(FR-043).

## ConsentProof (minimal proof, Principle V)

Written at account deletion from the account's ConsentRecords, and for each data-subject rights
request.

| Field | Type | Rules |
|---|---|---|
| SubjectPublicId | uuid, null | no email, no pseudonym. Required for proofs written at account deletion; null for a `rights_*` proof when the requester has no account |
| Kind | text (as ConsentRecord, plus `rights_access`, `rights_rectification`, `rights_erasure`, `rights_restriction`, `rights_objection`, `rights_portability`) | |
| Version | text, null | legal text version |
| OccurredAt | timestamptz | |
| CreatedAt | timestamptz | start of the retention period |
| AnsweredOn | date, null | `rights_*` only: date the request was answered |
| Outcome | text `granted` / `partially_granted` / `refused`, null | `rights_*` only: set when answered |

A `rights_*` proof stores only the request type (Kind), the dates (OccurredAt = date received,
AnsweredOn) and the outcome, plus SubjectPublicId when the requester has an account. Check:
SubjectPublicId is not null unless Kind starts with `rights_`; AnsweredOn, Outcome null unless
Kind starts with `rights_`.

**Retention**: TODO(RETENTION_PROOF) LAWYER. The period is the setting `Retention__ProofDays`.
In the `Production` environment the app **refuses to start** while the setting is unset, so the
missing decision blocks launch visibly instead of keeping data forever.

## LegalTextVersion

| Field | Type | Rules |
|---|---|---|
| Document | text `privacy_notice` / `cookie_notice` / `terms` / `community_rules` | |
| Version | text (e.g. `2027-01-15`) | unique per document |
| PublishedOn | date | |

The texts are Razor partials in the repository
(`Pages/Legal/Texts/{document}/{version}/{lang}.cshtml`), so past versions stay retrievable
(FR-043) and every change is reviewed. The table is seeded by a migration whenever a version is
added.

## Region and City

| Region | Type | Rules |
|---|---|---|
| Code | text, unique | e.g. `ES-AN`, `IT-25` |
| Country | text `ES` / `IT` | |
| NameEs / NameIt / NameEn | text | |
| IsOpen | bool | launch regions only (Launch Constraints) |

| City | Type | Rules |
|---|---|---|
| RegionId | FK Region (RESTRICT) | |
| Name | text | |
| Lat, Lon | numeric(7,4) | **city-centre point**, never an address (FR-020) |

Loaded from a reviewed `data/cities.csv` (no personal data) by the `load-cities` command.

## Listing

One per host (FR-005, FR-013).

| Field | Type | Rules |
|---|---|---|
| HostId | FK Account (CASCADE), unique | |
| CityId | FK City (RESTRICT) | the city's region must be open |
| OffersSofa / OffersRoom / OffersTent | bool | check: at least one true |
| MaxPeople | smallint | check 1–5 (FR-013) |
| HouseRules | text(≤ 1000) | reviewed at approval (II) |
| MaxNights | smallint | check 1–7 |
| BikeSpace | bool | |
| Status | text `pending` / `approved` / `rejected` / `paused` (check) | |
| RejectionReason | text, null | check: required when `rejected` |

There is **no price field of any kind** (I, FR-054). A test asserts that no entity has a property
whose name matches `price|fee|cost|donation|payment`.

**State transitions**:

```text
(create) → pending
pending  → approved   (moderator; decision logged)
pending  → rejected   (moderator + written reason; host emailed; decision logged)
approved → paused     (host)        paused → approved (host, no review)
approved/paused → pending   (host edits City or HouseRules, FR-015)
rejected → pending    (host edits and resubmits)
any      → (deleted)  (host "Delete listing" FR-056, account deletion, or moderator removal with reason;
                       in every case its pending requests are declined and the travellers emailed E08)
```

Public pages show only `approved` listings whose host has not blocked the viewer (FR-018).

## ContactRequest

| Field | Type | Rules |
|---|---|---|
| TravellerId | FK Account (CASCADE) | `IsTraveller` must be true |
| HostId | FK Account (CASCADE) | copied from the listing, so the relay keeps working if the listing is deleted after acceptance |
| ListingId | FK Listing (SET NULL), null | |
| ArrivalOn, DepartureOn | date | `ArrivalOn ≥ today`; `ArrivalOn ≤ SentOn.AddMonths(5)` (FR-031); `1 ≤ nights ≤ min(MaxNights, 7)` (FR-022) |
| People | smallint | **check `BETWEEN 1 AND 5`**; `≤ Listing.MaxPeople` checked server-side at creation (FR-022, FR-033) |
| Message | text(≤ 500) | |
| State | text `pending` / `accepted` / `declined` / `expired` / `withdrawn` / `cancelled` | all six counted on the statistics page (FR-049) |
| SentAt | timestamptz | drives the 7-day expiry and the 6-month purge |
| HostSharesEmail, TravellerSharesEmail | bool | addresses are sent once both are true (FR-029) |

Server-side checks at creation (each one tested): fewer than 3 `pending` requests for the
traveller (FR-023, checked inside a transaction with a row lock on the traveller's account row,
so two parallel posts cannot both pass); listing `approved`; traveller not blocked by the host
(FR-018); not one's own listing. The traveller switch is **not** checked (existing travellers
keep sending, FR-026).

**State transitions**:

```text
(send) → pending
pending → accepted   (host click; creates StayRecord)
pending → declined   (host click | host blocks traveller | listing deleted by the host | listing removed by the moderator; E08)
pending → expired    (retention job, SentAt + 7 days; traveller notified)
pending → withdrawn  (traveller)
accepted → cancelled (either party, before ArrivalOn; deletes StayRecord; E11 to the other party)
accepted → (deleted) (either account deleted before ArrivalOn: the stay is cancelled; E11 to the other party)
any      → (deleted) (retention job at SentAt + 6 months, or either account deleted)
```

## RelayAddress

| Field | Type | Rules |
|---|---|---|
| ContactRequestId | FK ContactRequest (CASCADE) | deleted with the request, so the relay stops (FR-030) |
| Party | text `host` / `traveller` | the party who **sends** with this address |
| TokenHash | bytea(32), unique | SHA-256 of a 32-byte random token. The token appears only in `r-<token>@relay.<domain>` |

Relayed message bodies are **never stored**. The relay job forwards each one, then deletes it
from the mailbox (contracts/relay.md).

## StayRecord

Created on acceptance (FR-032). Holds only the two accounts and the dates (II).

| Field | Type | Rules |
|---|---|---|
| HostId, TravellerId | FK Account (CASCADE) | |
| ArrivalOn, DepartureOn | date | |
| InvitedOn | date, null | set when reference invitations are sent (the departure day = the day after the last night) |

Deleted when both references are written, at `InvitedOn + 14 days`, on cancellation, or with
either account.

## Reference

| Field | Type | Rules |
|---|---|---|
| AuthorId, SubjectId | FK Account (CASCADE) | the cascade covers references written by and about the person |
| StayRecordId | FK StayRecord (SET NULL), null | unique `(StayRecordId, AuthorId)` while the stay exists (one per party per stay, XV) |
| Text | text(≤ 1000) | |
| Recommends | bool | |
| WrittenAt | timestamptz | |
| RevealedAt | timestamptz, null | set on both references at the same moment (FR-035) |

Visible to others only when `RevealedAt` is set; the author can always see their own. The
recommendation count is **computed** (`COUNT(*) WHERE RevealedAt IS NOT NULL AND Recommends AND
SubjectId = X`). No stored counter, no scores (FR-038).

## Block

| Field | Type | Rules |
|---|---|---|
| BlockerId | FK Account (CASCADE) | must own a listing |
| BlockedId | FK Account (CASCADE) | unique `(BlockerId, BlockedId)` |

## Report

| Field | Type | Rules |
|---|---|---|
| TargetListingId / TargetAccountId / TargetReferenceId | FK (SET NULL), null | exactly one set at creation, enforced in application code (`ReportService`, tested) and **not** as a database CHECK, because deleting a target later sets its column to NULL; the text stays |
| Reason | text(≤ 2000) | moderator only, never published |
| ReporterContact | text(≤ 254), null | optional, for the reply; moderator only |
| State | text `open` / `closed` | |
| CreatedAt | timestamptz | |
| ClosedAt | timestamptz, null | the moderator's decision; check: set when `closed`. **Purged at ClosedAt + 12 months** (FR-058) |

No account is needed (FR-044). Rate-limited through the anti-abuse log. An open report is kept
until the moderator decides; the 12 months run from the decision, also if the account concerned
has been deleted (constitution VI exception, TODO(RETENTION_MODERATION) LAWYER).

## ModeratorDecision

| Field | Type | Rules |
|---|---|---|
| Action | text `approve` / `reject` / `remove_listing` / `remove_reference` / `delete_user` / `switch_open` / `switch_close` | |
| SubjectPublicId | uuid, null | **no FK** to Account; set to null on account deletion |
| TargetLabel | text | pseudonym at decision time; **replaced with `deleted-user`** on account deletion (FR-010) |
| Reason | text | check: required except for `approve` and the switch changes (FR-047). Moderator only, never published; **kept after the subject's deletion** |
| DecidedAt | timestamptz | **row purged at DecidedAt + 12 months** (FR-058) |

## SiteSetting

A single row: `TravellerRegistrationOpen` (bool, default `false`). No personal data.

## Session (server-side store for cookie authentication)

Backs a custom `ITicketStore`. The `mr_session` cookie holds only the opaque `Key`.

| Field | Type | Rules |
|---|---|---|
| Key | text (base64url of 32 random bytes), PK | |
| AccountId | FK Account (CASCADE) | |
| SignInKind | text `magic` / `email_link` | how the session was created |
| Ticket | bytea | the serialised authentication ticket, protected with Data Protection. Claims: account `Id`, `PublicId`, sign-in kind, and the moderator claim **only when `SignInKind = magic` and `Account.IsModerator`** (a session from an email sign-in link never has moderator rights, FR-048). **No email, no pseudonym** |
| ExpiresAt | timestamptz | sign-in + 30 days, absolute (not sliding) |

"Sign out everywhere" deletes all rows for the account (FR-007).

## SignInLink

Magic links (FR-001) and email sign-in links (FR-055) in one table.

| Field | Type | Rules |
|---|---|---|
| Kind | text `magic` / `email_link` | |
| TokenHash | bytea(32), unique | |
| AccountId | FK Account (CASCADE), null | null only for a magic link for a not-yet-existing account |
| PendingEmail | text, null | the email of a new signup until the link is used; deleted with the row |
| TargetPath | text | internal path only, validated against the route table (never an external URL) |
| ExpiresAt | timestamptz | magic: +15 min; email_link: **+7 days after the email is sent** |
| UsedAt | timestamptz, null | set on first use, atomically (`UPDATE … WHERE UsedAt IS NULL`); any later use signs no one in |

Rows are deleted by the retention job 1 day after `ExpiresAt` or `UsedAt`. An expired
`email_link` (including the inactivity warning's, FR-012) signs no one in; the person then asks
for a magic link on the sign-in page, and that sign-in updates `LastActivityOn`.

## AbuseLogEntry (the single "server/anti-abuse" log, Principle VII)

| Field | Type | Rules |
|---|---|---|
| Kind | text `signin_request` / `report` / `request_sent` / `relay_rejected` / `relay_ended_reply` | |
| KeyHash | bytea(32) | HMAC-SHA256(server secret `Security__AbuseKey`, email or IP); never the raw value |
| CreatedAt | timestamptz | **deleted after 30 days** |

## EmailFailure (part of the "server/anti-abuse" log, Principle VII)

An email that still failed after the retries (FR-057). No message content, no address.

| Field | Type | Rules |
|---|---|---|
| TemplateId | text (e.g. `E06`) | |
| RecipientAccountId | FK Account (CASCADE), null | null for recipients without an account (reporter contact, relay sender) |
| Attempts | smallint | |
| ErrorKind | text | short provider error class (e.g. `smtp_5xx`, `timeout`); never the server's full message |
| FailedAt | timestamptz | **deleted after 30 days** (retention rule 7) |

Shown on `/mod/` (template, recipient pseudonym if any, date, error kind).

## DeletionJournal (constitution v5.0.0, Data and Processor Constraints)

| Field | Type | Rules |
|---|---|---|
| SubjectPublicId | uuid, PK | the deleted account's random identifier; nothing else |
| DeletedOn | date | **purged 30 days after** |

Written in the same transaction as every account deletion: by the person, by the moderator or by
the inactivity rule. **Replayed at every startup** before the app serves traffic, then the
retention job runs once (research R11). Legal basis: legal obligation, art. 6.1.c / art. 17 —
TODO(LEGAL_BASIS_ACCOUNTS) LAWYER. Listed in the spec's Data Inventory.

## DataProtectionKey (framework table)

From `Microsoft.AspNetCore.DataProtection.EntityFrameworkCore`: `Id`, `FriendlyName`, `Xml`. It
holds **key material only, no personal data**. It is needed because containers have no persistent
disk (research R2/R5). It is never exported and never committed (the repository scan rejects key
XML).

## JobLease *(system)*

| Field | Type | Rules |
|---|---|---|
| JobName | text, PK | `retention`, `relay` |
| LeasedUntil | timestamptz | taken with `UPDATE … WHERE LeasedUntil < now` |
| LastCompletedAt | timestamptz, null | shown on `/mod/` so a stalled job is visible |

No personal data.

---

## Retention rules (`RetentionJob.RunOnceAsync`, hourly + at startup)

Every rule is "everything past its limit as of now", so a run after the host has slept catches up
fully (research R5).

| # | Rule | Condition (simplified) | Spec |
|---|---|---|---|
| 0 | DeletionJournal replay | account `PublicId` ∈ journal → full cascade (normally finds nothing) | Data constraints |
| 1 | Expire pending requests | `State = pending AND SentAt ≤ now − 7 days` → `expired`, email traveller | FR-025 |
| 2 | Purge contact requests + relay addresses | `SentAt ≤ now.AddMonths(−6)` → delete (any state) | FR-030 |
| 3 | Reference invitations | `DepartureOn ≤ today AND InvitedOn IS NULL` → invite both, set `InvitedOn` | FR-034 |
| 4 | Reveal references, close windows | both written → reveal both; `InvitedOn + 14 ≤ today` → reveal what exists; then delete the StayRecord | FR-035, FR-036 |
| 5 | Inactivity warning | `LastActivityOn ≤ today.AddMonths(−24) AND InactivityWarnedOn IS NULL` → email, set the date | FR-012 |
| 6 | Inactivity deletion | `InactivityWarnedOn ≤ today − 30 AND LastActivityOn ≤ InactivityWarnedOn` → full cascade | FR-012 |
| 7 | Server/anti-abuse log | `AbuseLogEntry.CreatedAt ≤ now − 30 days` or `EmailFailure.FailedAt ≤ now − 30 days` → delete | VII, FR-057 |
| 8 | Sign-in links | `ExpiresAt ≤ now − 1 day OR UsedAt ≤ now − 1 day` → delete | Inventory |
| 9 | Sessions | `ExpiresAt ≤ now` → delete | Inventory |
| 10 | DeletionJournal purge | `DeletedOn ≤ today − 30` → delete | VII |
| 11 | Minimal proof | `CreatedAt ≤ now − Retention__ProofDays` | TODO(RETENTION_PROOF) |
| 12 | Moderation text | `Report.State = closed AND ClosedAt ≤ now.AddMonths(−12)` → delete; `ModeratorDecision.DecidedAt ≤ now.AddMonths(−12)` → delete | FR-058, TODO(RETENTION_MODERATION) |

Each rule runs in its own transaction, is idempotent, and has a boundary test
(contracts/jobs.md). Emails triggered by a rule are sent after its commit.

## Deletion cascade (FR-010), inside one transaction

1. Collect what is needed to notify the other parties after the commit: their `pending` requests
   with this account ("request closed", E10) and the other party of each `accepted` request whose
   `ArrivalOn` is after today ("stay cancelled", E11): the traveller when a host is deleted, the
   host when a traveller is deleted. Keep the email address in memory for E17.
2. Write `ConsentProof` rows from the account's ConsentRecords. Write the `DeletionJournal`
   entry.
3. Unlink `ModeratorDecision` rows (`TargetLabel = 'deleted-user'`, `SubjectPublicId = null`).
   Their `Reason` text is **kept** until rule 12 purges it (12 months after `DecidedAt`, FR-058).
4. `DELETE FROM account WHERE id = …`. FKs cascade to Listing, ContactRequest (→ RelayAddress),
   StayRecord, Reference (written and received; the recommendation count is computed, so it
   disappears too), Block (both directions), ConsentRecord, Session, SignInLink and EmailFailure.
   Reports that target the account, its listing or its references keep their text with the
   target set to NULL, moderator only, until rule 12 purges them 12 months after the decision
   (FR-058, TODO(RETENTION_MODERATION)).
5. Commit, then send the emails from step 1 and E17 (outside the transaction, so a mail failure
   cannot undo a deletion).

**What survives a deletion** (and nothing else): the ConsentProof rows, the DeletionJournal entry
(30 days), and the free text of Report and ModeratorDecision rows about the person (12 months
after the decision, unlinked from the account).
