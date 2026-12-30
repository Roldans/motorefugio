# Contract: HTTP routes (server-rendered HTML)

**Feature**: `specs/001-host-network-v1` | Plan: [../plan.md](../plan.md) | Data: [../data-model.md](../data-model.md)

ASP.NET Core 10 Razor Pages (research R1). There is no JSON API. Every route returns HTML from
the same origin. Forms are plain `<form method="post">` with an antiforgery token (built-in
antiforgery, validated on every POST handler). Every action works without JavaScript (FR-050).
User-facing routes are prefixed with the language (`/es/`, `/it/`, `/en/`); `/` redirects
according to `Accept-Language`.

## Global response rules (tested on every route)

- Headers: `Content-Security-Policy: default-src 'self'; img-src 'self' data: blob:; worker-src 'self' blob:; style-src 'self'; script-src 'self'; frame-ancestors 'none'; form-action 'self'`
  (`blob:` only for MapLibre workers), `Referrer-Policy: same-origin`,
  `X-Content-Type-Options: nosniff`, HSTS outside `Development`.
- No URL in the HTML points to another origin, except outgoing links in legal texts (for
  example to the supervisory authority) (FR-051).
- The footer of every page links to the privacy notice, cookie notice, terms, community rules
  and the report page, in the current language. Every form also links to the privacy notice
  inline (FR-040).
- No email, phone or street address of any user in any response, except the user's own email
  on their own account page (FR-052). Enforced by the "public page scan" test.
- Any non-public deployment (`Site__Private=true`, for example a pre-launch host): HTTP Basic
  auth in front of everything (our own small middleware, credentials from env vars), plus
  `X-Robots-Tag: noindex`.
- Cookies: only `mr_session` (authentication; HttpOnly, Secure, SameSite=Lax, absolute 30 days;
  holds an opaque key to the server-side `Session` row) and `mr_af` (antiforgery; HttpOnly,
  Secure, SameSite=Strict, browser session). No culture cookie: the language is in the URL. Both are listed in the cookie notice (FR-041).

Auth column: **public** = anyone; **session** = signed-in account; **host** = has a listing;
**traveller** = `is_traveller`; **mod** = `is_moderator` **and** a session created from a magic
link (`Session.SignInKind = magic`; a session from an email sign-in link never qualifies, FR-048). All POST routes require a session
unless marked public. Every signed-in POST updates `last_activity_on`.

## Public

| Method | Path | Auth | Purpose | Spec |
|---|---|---|---|---|
| GET | `/{lang}/` | public | Home; explains the service; links to browse and to host signup | — |
| GET | `/{lang}/browse/?country=&region=&offer=` | public | City list grouped by country/region with counts and filters (GET form). With JS, a map above the same list | FR-019 |
| GET | `/{lang}/cities/{city_id}/` | public | Approved, active listings in a city (cards) | FR-021 |
| GET | `/{lang}/listings/{listing_id}/` | public | Listing page: FR-021 fields, references about the host, recommendation count, maximum number of people (1–5) shown before the request button | FR-021, FR-033, FR-039 |
| GET | `/{lang}/legal/{document}/` | public | Current version of privacy notice / cookie notice / terms / community rules | FR-040–043 |
| GET | `/{lang}/legal/{document}/{version}/` | public | Past version | FR-043 |
| GET, POST | `/{lang}/report/?target=listing:{id}\|user:{pseudonym}\|reference:{id}` | public | Report form (reason, optional contact); shows email fallback and DSA contact; rate-limited | FR-044, FR-048 |
| GET | `/{lang}/contact/` | public | Project email (DSA single point of contact), rights requests route | Principle VI, XI |

## Sign-in and signup

| Method | Path | Auth | Purpose | Spec |
|---|---|---|---|---|
| GET, POST | `/{lang}/signin/` | public | Enter email → same confirmation page whether or not the account exists; rate-limited per email hash and IP hash | FR-001, edge cases |
| GET | `/s/{token}` | public | Magic link **or** email sign-in link. Valid → mark used, create a session for the recipient account (`SignInKind` = the link kind; moderator rights only for `magic`), set `last_activity_on`, redirect to `target_path` (or to signup completion for a new email). Used/expired (including the 7-day-old link of the inactivity warning) → page "link no longer valid" + sign-in form with `next=target_path` (signs no one in); the magic-link sign-in that follows counts as activity | FR-001, FR-012, FR-048, FR-055, SC-010 |
| GET, POST | `/{lang}/signup/` | session-less pending email | Complete signup: pseudonym, languages, interface language, three separate **unticked** checkboxes: 18+, privacy notice, terms (each with its inline link), role choice (host / traveller; traveller refused while the switch is closed) | FR-002, FR-003, FR-026 |
| GET, POST | `/{lang}/accept-new-terms/` | session | Shown at sign-in when a new privacy/terms version exists | FR-043 |
| POST | `/{lang}/signout/` | session | Sign out this session | FR-007 |
| POST | `/{lang}/signout-everywhere/` | session | Bump `session_epoch`, delete all sessions | FR-007 |
| GET | `/u/{protected_value}` | public | **Unsubscribe** from notification emails without signing in; shows a "resubscribe" button (POST, session). Also accepts POST (RFC 8058 one-click) | FR-055 exception |

## Account (session)

| Method | Path | Auth | Purpose | Spec |
|---|---|---|---|---|
| GET | `/{lang}/account/` | session | Own data, listing status and rejection reason, requests sent/received, stays, links to export and delete | FR-014, US5 |
| GET, POST | `/{lang}/account/edit/` | session | Pseudonym, languages, bike, interface language | FR-007 |
| POST | `/{lang}/account/become-traveller/` | session | Adds bike; refused server-side while the switch is closed | FR-005, FR-026 |
| GET | `/{lang}/account/references/` | session | Published references about the signed-in person (and the ones they wrote, also before reveal); recommendation count | FR-039, FR-035 |
| GET | `/{lang}/account/export.json` | session | Download all own data (JSON, `Content-Disposition: attachment`) | FR-008 |
| GET | `/{lang}/account/delete/` | session | Confirmation page listing what will be deleted | FR-009 |
| POST | `/{lang}/account/delete/` | session | **One confirmation** → full cascade (data-model.md), sign out, confirmation page | FR-009, FR-010 |
| GET, POST | `/{lang}/account/notifications/` | session | Shows whether notification emails are on; POST opts in or out (also the resubscribe target of `/u/`) | Inventory, FR-055 |

## Host (session + host)

| Method | Path | Auth | Purpose | Spec |
|---|---|---|---|---|
| GET, POST | `/{lang}/listing/new/` | session | Create listing; **separate unticked consent** to publish; → `pending`; moderator emailed | FR-003, FR-013, FR-014, FR-048 |
| GET, POST | `/{lang}/listing/edit/` | host | Edit; city/house rules change → back to `pending` | FR-015 |
| POST | `/{lang}/listing/pause/` · `/{lang}/listing/resume/` | host | Pause / resume | FR-016 |
| GET, POST | `/{lang}/listing/delete/` | host | Confirmation, then delete listing, auto-decline pending requests, keep account | FR-056 |
| GET | `/{lang}/requests/{id}/` | party | Request page: details, traveller info allowed by FR-027, accept/decline buttons (host), withdraw (traveller), share-email (after acceptance), cancel stay (before arrival) | FR-017, FR-027 |
| POST | `/{lang}/requests/{id}/accept/` · `/decline/` | host of the request | One click; accept creates the StayRecord; traveller emailed | FR-017, FR-032 |
| POST | `/{lang}/blocks/` (`account=pseudonym`) | host | Block; auto-decline pending requests from that user | FR-018 |
| POST | `/{lang}/blocks/{id}/delete/` | host | Unblock | FR-018 |

## Traveller (session + traveller)

| Method | Path | Auth | Purpose | Spec |
|---|---|---|---|---|
| GET, POST | `/{lang}/listings/{listing_id}/request/` | traveller | Request form (arrival, departure, people 1 up to the listing maximum (≤ 5), message). Server-side refusals with a clear message: switch is not checked (existing travellers always may send); 3 pending; dates (past, > 5 months, > max nights, > 7 nights); people < 1 or > 5; people > the listing's maximum (message states the maximum); blocked (shown as "not available"); listing not approved/paused | FR-022–FR-026, FR-031, FR-033 |
| POST | `/{lang}/requests/{id}/withdraw/` | traveller of the request | Withdraw pending request | FR-024 |
| POST | `/{lang}/requests/{id}/share-email/` | party, state `accepted` | Agree to share; when both agree, each receives the other's address by email | FR-029 |
| POST | `/{lang}/requests/{id}/cancel-stay/` | party, before `arrival_on` | Cancel stay, delete StayRecord, notify other party | FR-032 |

## References (session)

| Method | Path | Auth | Purpose | Spec |
|---|---|---|---|---|
| GET, POST | `/{lang}/stays/{stay_id}/reference/` | party of the stay, window open, not blocked by subject | Write one reference (text + recommend yes/no); second submission refused | FR-034, FR-018 |

## Moderator (session + mod)

Razor Pages area `Moderation`, authorization policy `Moderator`. Every non-moderator gets **403**
on all of these (US7 scenario 1); anonymous visitors are sent to sign-in. The moderator's account
in a session created from an email sign-in link is sent to `/{lang}/signin/` with a message asking
for a magic-link sign-in (FR-048); emails to the moderator carry plain links to these pages. Plain server-rendered
pages and HTML tables, built by us (research R4).

| Method | Path | Purpose | Spec |
|---|---|---|---|
| GET | `/{lang}/mod/` | Dashboard: pending queue count, open reports, traveller switch with approved hosts vs target 20, each job's last completion, **emails that failed after retries** (template, recipient pseudonym if any, date, error kind) | FR-046, FR-057 |
| GET | `/{lang}/mod/listings/pending/` | Pending queue (house rules highlighted for review) | FR-046 |
| POST | `/{lang}/mod/listings/{id}/approve/` | Approve; decision logged | FR-046, FR-047 |
| POST | `/{lang}/mod/listings/{id}/reject/` (`reason` required) | Reject; host emailed; decision logged | FR-014, FR-047 |
| POST | `/{lang}/mod/listings/{id}/remove/` (`reason` required) | Remove listing; host emailed the reason (E21); every pending request to it declined, travellers emailed (E08), slots freed; open reports about that listing closed (`State = closed`, `ClosedAt` set); decision logged | FR-046, FR-047 |
| POST | `/{lang}/mod/references/{id}/remove/` (`reason` required) | Remove reference; author and subject emailed | FR-037 |
| POST | `/{lang}/mod/users/{pseudonym}/delete/` (`reason` required) | Full cascade; user emailed with the reason | FR-046 |
| GET | `/{lang}/mod/users/{pseudonym}/consents/` | Consent record (timestamps, versions) | FR-046, US1 s3 |
| GET | `/{lang}/mod/reports/` · POST `/{lang}/mod/reports/{id}/close/` | Reports (text kept 12 months after closing, also when the target account was deleted; moderator only); closing sets `State = closed` and `ClosedAt` | FR-046, FR-058 |
| GET, POST | `/{lang}/mod/rights-requests/` | Record a data-subject rights request received by email (type `rights_access` / `rights_rectification` / `rights_erasure` / `rights_restriction` / `rights_objection` / `rights_portability`, date received; the person's account chosen by pseudonym when they have one, none otherwise; date answered and outcome added when answered) as a ConsentProof row (SubjectPublicId or null, Kind, OccurredAt, AnsweredOn, Outcome; no email, no pseudonym, no free text); shows the one-month answer deadline | Principle V, VI |
| GET | `/{lang}/mod/decisions/` | Decision log (last 12 months; notes about deleted accounts shown unlinked as `deleted-user`) | FR-047, FR-058 |
| POST | `/{lang}/mod/switch/` (`open=true\|false`) | Traveller registration switch; logged | FR-026, FR-046 |
| GET | `/{lang}/mod/stats/` | Aggregate counts only (FR-049 list, including requests withdrawn and cancelled) | FR-049 |

There is no generated or third-party admin UI. Every field the moderator sees is listed in a
page of this contract.

## Static assets

| Path | Served by | Notes |
|---|---|---|
| `/static/…` | ASP.NET Core `StaticFileMiddleware` from `wwwroot/` (same origin; research R10) | CSS, vendored MapLibre + pmtiles JS, glyphs, sprite; long cache headers |
| `/static/tiles/{region-set}.pmtiles` | same | HTTP **Range** requests → `206 Partial Content` (tested) |

## Operational endpoints

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/healthz` | public | `200` when the app is up and PostgreSQL answers; no body details; not localised. Used by the host and by an optional external wake-up ping (research R5) |
