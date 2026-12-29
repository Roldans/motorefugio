# Contract: outgoing emails

**Feature**: `specs/001-host-network-v1` | Plan: [../plan.md](../plan.md)

Plain-text emails (an optional minimal HTML part with no images, no remote content and no
tracking pixels), in the recipient's `InterfaceLanguage` (FR-045), rendered from Razor templates
(`Emails/{id}/{lang}.cshtml`). Sender: `MotoRefugio <no-reply@{domain}>`; envelope sender
`bounces@relay.{domain}` (research R6).

**Provider: OPEN** (research R6, to be decided with the domain). Everything below is
provider-neutral and goes through `IEmailSender`:

| Environment | Sender | Effect |
|---|---|---|
| Development (Windows laptop) | `FileEmailSender` (default) or `ConsoleEmailSender` | `.eml` files in `./.mail/outbox/` plus a one-line console summary; nothing leaves the machine |
| Tests | `InMemoryEmailSender` | assertions on the captured messages |
| Pre-launch host (private) | `SmtpEmailSender` + `Email__Allowlist` | only allowlisted test addresses receive mail |
| Production | `SmtpEmailSender` (host, port, TLS mode from env vars; the port is configurable because some hosts block 465/587, research R5) | real delivery |

## Rules for every email (tested)

1. **Footer** in every email: the privacy notice and the project contact. Every email sent to
   the holder of an existing account also links to the account page with delete and export (an
   email sign-in link, rule 2; constitution VI). **Exceptions** (no account-page link): E17
   `account_deleted` (the account no longer exists) and emails whose recipient has no account
   (E19 to a relay sender who is not a party; any reply to a reporter's contact address).
   Notification emails also carry the unsubscribe link.
2. **Every link to the site** in an email is an **email sign-in link** `/s/{token}`
   (`kind=email_link`, single-use, expires 7 days after sending, signs in only the recipient,
   opens `target_path`) (FR-055). **Exceptions:** the magic link itself (`kind=magic`, 15
   minutes), the unsubscribe link `/u/{protected}` (Data Protection, purpose `unsubscribe.v1`),
   links to legal pages (plain URLs, no token), and **every link in an email to the moderator
   (E02, E03): plain URLs, never sign-in links** (FR-048).
2a. **Expiry is the same for every email sign-in link, including E16 (inactivity warning)**: 7
   days after sending. A used or expired link signs no one in and shows the sign-in form with
   `next`; the magic-link sign-in from that form updates `last_activity_on`, so the 30-day grace
   of FR-012 still works. E16 says this in plain words.
2b. A session created from an email sign-in link **never carries moderator rights**, whoever the
   recipient is (FR-048). The admin area needs a magic-link sign-in from `/{lang}/signin/`.
3. Opening any link performs **no action** except: a session for the recipient, the link marked
   as used, `last_activity_on` updated, and for `/u/`, the opt-out (SC-010).
4. No email contains the other party's email address, except the FR-029 "email exchange"
   email.
5. `notifications_opt_out` suppresses the emails marked *notification*. **Transactional** emails
   are always sent: magic links, the inactivity warning, the deletion and moderation outcomes,
   and anything that closes a request or a stay.
6. When `Email__Allowlist` is set (any private deployment), recipients outside it are refused by
   the sending layer, and the refusal is logged without the address. In `Development` the SMTP
   sender cannot be enabled without an allowlist.
7. **Delivery failures (FR-057)**: if sending fails (provider refusal or error), the sending layer
   retries with backoff: up to 3 retries, about 1, 5 and 30 minutes after the first attempt (an
   in-process queue; emails are sent after commit, so a retry never repeats a database change).
   If the last attempt fails, it writes an `EmailFailure` row (template id, recipient account if
   any, attempts, error kind; no content, no address; 30 days) shown on `/mod/`. For relayed
   messages, the sender also gets a "could not be delivered" reply (relay.md). Tested with an
   `InMemoryEmailSender` configured to fail.

## Catalogue

| ID | Trigger | To | Kind | Main link target | Spec |
|---|---|---|---|---|---|
| E01 magic_link | Sign-in form | person | transactional | `/s/{magic}` → `returnUrl` or signup | FR-001 |
| E02 listing_pending_mod | Listing submitted / back to pending | moderator | transactional | **plain link** `/{lang}/mod/listings/pending/` (never a sign-in link) | FR-048 |
| E03 report_mod | Report created | moderator | transactional | **plain link** `/{lang}/mod/reports/` (never a sign-in link) | FR-048 |
| E04 listing_approved | Approve | host | notification | `/account/` | US1 |
| E05 listing_rejected | Reject | host | transactional | `/account/` (shows the reason) and the reason in the email | FR-014 |
| E06 request_new | Request sent | host | transactional | `/requests/{id}/`; **Reply-To: `r-{token_host}@relay.{domain}`** | FR-017, FR-028 |
| E07 request_accepted | Accept | traveller | transactional | `/requests/{id}/`; Reply-To relay (traveller token) | US2 |
| E08 request_declined | Decline (incl. block, listing deleted by the host, listing removed by the moderator) | traveller | transactional | `/account/` | US2, FR-018, FR-046, FR-056 |
| E09 request_expired | Retention rule 1 | traveller | transactional | `/account/` | FR-025 |
| E10 request_closed | Other party deleted their account | other party | transactional | `/account/` (no reason given) | Edge cases |
| E11 stay_cancelled | Cancel stay / host or traveller deleted (stay not started) | other party | transactional | `/account/` | FR-010, FR-032, edge cases |
| E12 email_exchange | Both agreed to share | each party | transactional | contains the other party's address | FR-029 |
| E13 reference_invite | Retention rule 3 | both parties | notification | `/stays/{id}/reference/` | FR-034 |
| E14 references_revealed | Retention rule 4 | both parties | notification | listing/profile page | FR-035 |
| E15 reference_removed | Moderator removal | author and subject | transactional | the reason | FR-037 |
| E16 inactivity_warning | Retention rule 5 | person | transactional | `/account/` (email sign-in link, 7 days like all others); states the 30-day period, the deletion date, and that after 7 days the person signs in from the sign-in page with a new magic link, which counts as activity | FR-012 |
| E17 account_deleted | Self, inactivity or moderator deletion | person (sent to the address in memory after commit) | transactional | reason when deleted by the moderator | FR-046, FR-047 |
| E18 relayed_message | Relay job | other party | transactional | body text only, **Reply-To: their own relay address** | FR-028 |
| E19 relay_ended / relay_failed | Relay job | sender | transactional | "this conversation has ended" / "could not be delivered" | US3 s4, edge cases |
| E20 new_terms | New legal version (next sign-in shows the page) | — | none (no mass email in v1) | — | FR-043 |
| E21 listing_removed | Moderator removal of a listing | host | transactional | the reason | FR-046, FR-047 |

## Headers

- `List-Unsubscribe: <https://{domain}/u/{protected}>` and `List-Unsubscribe-Post:
  List-Unsubscribe=One-Click` on notification emails.
- `Auto-Submitted: auto-generated` on all emails, so the relay ignores auto-replies (relay.md).
- No tracking headers, no open or click tracking (Principle VIII).
- The chosen provider's **open and click tracking MUST be disabled** (Principle VIII); a
  pre-launch check sends a test email and asserts no rewritten links and no tracking pixel.
