# Contract: email relay (incoming mail)

**Feature**: `specs/001-host-network-v1` | Plan: [../plan.md](../plan.md) | Research: R5, R6

**Inbound mailbox: OPEN** (research R6, to be decided with the domain). Requirements: EU
provider, a catch-all (or plus-addressing) on the relay subdomain, IMAP over TLS on port 993,
client-side deletion (`EXPUNGE`), and a DPA. The behaviour below does not depend on the provider.

## Addresses

- Relay domain: `relay.{domain}` (production). A private pre-launch deployment uses its own
  subdomain, for example `relay.test.{domain}`. The MX points to the chosen mailbox provider, and
  one catch-all mailbox receives everything.
- Party address: `r-{token}@relay.{domain}`. `{token}` is 43 characters of base64url (32 random
  bytes). The database stores only `SHA-256(token)` (RelayAddress).
- Each contact request has two addresses: one the **host** writes to (it reaches the traveller)
  and one the **traveller** writes to (it reaches the host). The address is placed in the
  `Reply-To` of the emails each party receives (emails.md E06, E07, E18).
- `bounces@relay.{domain}` receives delivery failure reports. It is the envelope sender of all
  outgoing mail.

## Inbox implementations (`IRelayInbox`)

| Environment | Implementation |
|---|---|
| Production / private host | `ImapRelayInbox` (MailKit): host, port 993, user and password from env vars |
| Development (Windows laptop) | `DirectoryRelayInbox`: each `.eml` file in `./.mail/inbox/` is one incoming message. To simulate a reply, copy an outgoing `.eml` from `./.mail/outbox/`, edit `From`/`To`, and drop it in the inbox folder |
| Tests | `InMemoryRelayInbox` |

## Processing (`RelayJob.RunOnceAsync`, every minute while the app is awake)

**Step 0, the database budget rule**: first ask the inbox for the count of messages (IMAP
`STATUS`/`SELECT`, no database access). If it is 0, stop **without opening a database
connection**. This lets a scale-to-zero database sleep (research R5, Neon). Its test is deferred until public launch with the hosting choice.

For each message (oldest first, at most 200 per run, under the `relay` JobLease):

1. If it is addressed to `bounces@`: parse the DSN, find the original relay address in the
   embedded headers, and send E19 `relay_failed` to the original sender. Delete the message.
2. If it has `Auto-Submitted` ≠ `no`, `Precedence: bulk|junk|auto_reply`, or an empty envelope
   sender: **drop** it (prevents auto-reply loops).
3. Extract the token from the first recipient matching `r-*@relay.{domain}` (To, Cc,
   `Delivered-To`, `X-Original-To`). If there is no valid token, or no RelayAddress matches its
   hash: reply E19 `relay_ended` ("this conversation has ended") **at most once per sender per
   day** (anti-abuse log, kind `relay_ended_reply`). Delete the message.
4. Compare the `From` address (case-insensitive) with the email of the party who owns this
   address. If it does not match: **do not forward**; log `relay_rejected` (hashed key); delete
   (US3 s5).
5. If the recipient has blocked the sender: do not forward, and delete. The sender is not told
   (FR-018).
6. Build E18 with MimeKit: the text/plain part only (an HTML-only message is converted to plain
   text). **Attachments are dropped** with a one-line note. From: `MotoRefugio
   <no-reply@{domain}>`; Reply-To: the recipient's own relay address; the subject is kept with a
   `[MotoRefugio]` prefix. **None** of the original `From`, `Sender`, `Reply-To`,
   `Return-Path`, `Received`, `Message-ID`, `References`, `In-Reply-To` or `DKIM-Signature`
   headers is copied (US3 s1).
7. Send through `IEmailSender`, with the retries of emails.md rule 7 (FR-057). If the last
   retry fails, send E19 `relay_failed` to the sender and record an `EmailFailure` (no content).
8. **Delete the original from the mailbox** (IMAP `\Deleted` + `EXPUNGE`; file delete in
   development). Message bodies are never written to the database or the logs.

The job is idempotent. A message is deleted only after it has been handled, so a crash leads to
at most one duplicate forward, never a lost message. When the host sleeps, mail waits in the
mailbox and is processed at the next wake-up. The delay is visible to users only as a slower
reply (risk noted in plan.md).

## Guarantees (each one is a test)

| Guarantee | Spec |
|---|---|
| A forwarded email contains neither the sender's address nor any original header that reveals it | US3 s1, FR-028 |
| A third-party sender is not forwarded | US3 s5 |
| After the request is purged (retention rule 2) or deleted with an account, the token no longer forwards, and the sender gets "conversation ended" | US3 s4, FR-030 |
| A blocked user's messages do not reach the blocking host | FR-018 |
| Nothing from a relayed message is stored in the database after the job ends | II |
| An empty-inbox run opens no database connection (deferred until public launch with the hosting choice) | research R5 |
