# Feature Specification: MotoRefugio v1 — Free Host Network for Motorcyclists

**Feature Branch**: none (no git repository; spec directory `001-host-network-v1`)

**Created**: 2026-12-28

**Status**: Draft

**Input**: User description: "Build MotoRefugio v1: a free host network for motorcyclists travelling in Spain and Italy. A host offers a sofa, a room or space for a tent at their home; a traveller finds a host along their route and asks to stay for one or two nights. Nobody pays anything and the site never handles money. Follow the project constitution." (Full description: accounts, hosts, travellers, messaging, references, map, legal pages, admin and statistics, out-of-scope list, success criteria and open legal points; all of it is reflected below.)

**Governing document**: `.specify/memory/constitution.md` v5.0.1. Where this spec and the constitution disagree, the constitution wins. Principle numbers (I–XV) below refer to it.

**Not legal advice.** Items marked `TODO(...)` are open legal or operational points. They are listed in "Open Items" and are not decided by this spec.

**Legal review timing**: the MVP is built and tested without a lawyer, using synthetic data only and without being open to the public. Lawyer review (TODO(LEGAL_REVIEW) and every LAWYER item in "Open Items") is required only before the site is opened to the public, that is, before it accepts any public registration (Launch Constraints).

## Clarifications

### Session 2026-12-28

- Q: Can a link in an email perform an action (accept/decline, write a reference, delete the account, manage the listing) by itself? → A: No. Every action requires a signed-in session. An email link only opens the relevant page, where the user acts with one click (how a user without a session gets signed in is superseded by the email sign-in link answer below). The only exception is unsubscribing from notification emails, which works without signing in. Signed action links and single-use action tokens are removed; the relay reply-by-email channel stays.
- Q: Can a host remove their listing without deleting their account? → A: Yes, with a "Delete listing" action: it deletes the listing, auto-declines its pending requests and keeps the account.
- Q: Is there a global limit on the length of a stay? → A: Yes, 7 nights per stay; a host's "maximum nights" can be set from 1 to 7.
- Q: What does closing the traveller registration switch block? → A: Only new traveller signups; existing travellers keep sending requests.
- Q: What counts as activity for the 24-month inactivity rule? → A: Any sign-in, any use of a link from our emails (opening it counts, even before signing in), and any action in a signed-in session. Only the last-activity date is stored.
- Q: Does a user without an active session have to request a magic link before acting from a notification email? → A: No. Links in notification emails identify the user: opening one signs in the account the email was sent to (like a magic link) and records activity. Each link is single-use, expires after 7 days and signs in only that account. It opens the relevant page; the action (accept, decline, write a reference, delete the account) still needs one confirmation click there, so mail scanners that open links cannot act. Unsubscribing still works without signing in. This replaces "sign in by magic link first" in the first answer above.

### Session 2026-12-29 (maintainer decisions resolving the /speckit-analyze findings)

- Q: Can an email link sign the moderator into the admin area? → A: No. Emails to the moderator (new pending listing, new report) contain plain links, never sign-in links. A session created from any email link never carries moderator rights; the admin area is entered only through the normal magic-link sign-in from the sign-in page (15 minutes). v1 has no passwords for anyone (FR-046, FR-048, FR-055).
- Q: What happens when the links in the inactivity warning have expired? → A: Email links keep their 7-day expiry, including the warning. The person signs in from the sign-in page with a new magic link; any sign-in counts as activity, so the 30-day grace still works (FR-012).
- Q: What happens to reports and moderator notes when the account concerned is deleted? → A: Their free text is kept for 12 months after the moderator's decision, visible only to the moderator, never published, then purged automatically (FR-010, FR-058; TODO(RETENTION_MODERATION) LAWYER).
- Q: Is "couples welcome" kept? → A: No. A listing has a maximum number of people from 1 to 5; a request is for 1 to 5 people and cannot be sent for more than the listing maximum (FR-013, FR-022, FR-033).
- Q: What happens when an email cannot be delivered? → A: The platform retries a few times with backoff; if it still fails, the failure is recorded and shown on the moderator panel (FR-057).
- Q: What happens to pending requests when the moderator removes a listing, and to future stays when a host deletes the account? → A: Pending requests to a removed listing are declined and the travellers notified; an accepted stay that has not started is cancelled and the traveller notified (FR-046, FR-010).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Host signs up and submits a listing for review (Priority: P1)

A rider who wants to host opens the site, signs up with an email address, follows the magic link, picks a pseudonym and languages, ticks "I am 18 or older", ticks the box accepting the privacy notice and the separate box accepting the terms (both linked inline). They create a listing: city, what they offer (sofa, room, tent space; one or more), the maximum number of people they can host (1 to 5), house rules, maximum nights (1 to 7) and whether there is space for the bike. They give consent to publish the listing and submit it. The listing is hidden until the moderator approves it. The moderator gets an email, reviews the listing (including house rules for contact details or location clues) and approves it, or rejects it with a written reason that the host sees.

**Why this priority**: during the founding-hosts phase only hosts can sign up. Without approved listings there is nothing for travellers to find, and the traveller switch stays closed until about 20 hosts are approved.

**Independent Test**: with traveller registration closed, a test host signs up, submits a listing, the moderator approves it, and the listing appears on the public map and city list with only city-level location and no contact data.

**Acceptance Scenarios**:

1. **Given** a visitor with no account, **When** they enter their email, **Then** the site sends a single-use sign-in link valid for about 15 minutes and shows the same confirmation whether or not the email already has an account.
2. **Given** a new person following their first magic link, **When** they try to finish signup without ticking the 18+ box, the privacy-notice box or the terms box (three separate boxes), **Then** signup does not complete and the missing box is pointed out.
3. **Given** a completed signup, **When** the moderator views that user's consent record, **Then** it shows the timestamp and the version of the privacy notice and of the terms that were accepted.
4. **Given** a signed-in host, **When** they submit a complete listing, **Then** it is stored as pending, is not visible on any public page, and the moderator receives an email notification whose link is a plain link (not a sign-in link) to the pending queue.
5. **Given** a pending listing, **When** the moderator rejects it with a written reason, **Then** the host is told by email and sees the reason on their account page, and the listing stays hidden.
6. **Given** a pending listing, **When** the moderator approves it, **Then** it appears on the map (pin at the city centre) and in the city list, and the decision is recorded in the moderator decision log.
7. **Given** an approved listing, **When** the host pauses it, **Then** it disappears from the map and list and cannot receive new requests; **When** the host resumes it, **Then** it reappears without a new review.
8. **Given** a signed-in host with a listing in any state, **When** they choose "Delete listing" and confirm, **Then** the listing is deleted, every pending request to it is declined automatically (travellers notified, slots freed), and the account is kept; the host may later create a new listing, which starts as pending.

---

### User Story 2 - Traveller finds a host and sends a request (Priority: P1)

Once the maintainer opens traveller registration, a rider browses the public map (or the city list without JavaScript), filters by country, region and what is offered, opens a listing and reads the host's offer and house rules. They sign up (pseudonym, languages, bike, the 18+ box, the privacy-notice box and the terms box), follow the magic link and send a request: dates, number of people (1 to 5, never more than the listing's maximum) and two or three lines about themselves. The host receives the request by email; its link signs the host in and opens the request page, where the host answers with one confirmation click: accept or decline.

**Why this priority**: this is the core value of the service — a traveller finding a bed on their route.

**Independent Test**: with the switch open and one approved listing, a new traveller goes from opening the listing to a sent request in under 3 minutes (excluding email delivery delay); the host receives it by email, follows the link (which signs them in even without an active session) and accepts it with one click; the traveller is notified.

**Acceptance Scenarios**:

1. **Given** the traveller switch is closed, **When** someone tries to sign up as a traveller (through any route, including a direct form submission), **Then** the server refuses and the page explains that traveller registration is not open yet; host signup still works, and travellers who signed up while the switch was open keep sending requests normally.
2. **Given** a visitor with JavaScript disabled, **When** they open the browse page, **Then** they see a list of cities with listings, grouped by country and region, with the same filters available.
3. **Given** a signed-in traveller with 3 pending requests, **When** they try to send a fourth, **Then** it is refused with an explanation, and they can withdraw a pending request to free a slot.
4. **Given** a request form, **When** the number of people is less than 1 or more than 5, or the number of nights exceeds the host's maximum or 7, or the arrival date is before today or more than 5 months after the day the request is sent, **Then** the request is refused.
5. **Given** a listing whose maximum is N people, **When** a traveller tries to send a request for more than N people (through the form or a direct submission), **Then** the server refuses it and the page clearly explains that this host accepts at most N people.
6. **Given** a pending request, **When** the host does not answer within 7 days, **Then** the request expires, the traveller's pending slot is freed and the traveller is notified by email.
7. **Given** a pending request and a signed-in host, **When** the host clicks accept, **Then** the request becomes accepted, a stay record (two accounts and the dates) is created, and the traveller is notified; **When** the host clicks decline, **Then** the traveller is notified and the slot is freed.
8. **Given** a host who has blocked a traveller, **When** that traveller tries to send a request to that host, **Then** it is refused, and any pending request from that traveller to that host is declined automatically.
9. **Given** a request email, **When** the host (or an email scanner) opens its unused, unexpired link, with or without an active session, **Then** the host's account is signed in, the last-activity date is updated, the request page shows accept and decline buttons, and the request stays pending until one is clicked; **When** the link is already used or older than 7 days, **Then** it signs no one in and the page asks for sign-in by magic link, returning the host to the request page afterwards.

---

### User Story 3 - Host and traveller talk through the email relay (Priority: P1)

Each request email contains an opaque reply address. When the host or traveller replies to it, the platform forwards the message to the other party without revealing the sender's email address. After acceptance, both can choose to share their email addresses; they are revealed to each other only when both have agreed.

**Why this priority**: without a channel the parties cannot arrange arrival time or directions; without the relay their email addresses would be exposed.

**Independent Test**: host and traveller exchange messages by replying to relay addresses; neither forwarded message contains the other's address; after both click "share my email", each receives the other's address.

**Acceptance Scenarios**:

1. **Given** a request email, **When** the host replies to the relay address, **Then** the traveller receives the message body from the platform address, with no trace of the host's email address in the forwarded content or headers.
2. **Given** an accepted request where only one party has agreed to share email, **When** either party looks at the conversation, **Then** neither email address has been disclosed.
3. **Given** both parties have agreed to share, **Then** each receives the other's email address by email, and the disclosure is not shown on any public page.
4. **Given** a contact request sent more than 6 months ago, **When** the retention job runs, **Then** the request is deleted and its relay address no longer forwards messages (the sender gets a short "this conversation has ended" reply).
5. **Given** a message sent to a relay address from an address that is not one of the two parties, **Then** it is not forwarded.

---

### User Story 4 - Two-way references after a stay (Priority: P2)

After the last night of an accepted stay, both host and traveller get an email linking to the reference page where, signed in, each writes one reference about the other, with "Would you recommend this person? yes / no". Neither sees the other's reference until both have written, or until 14 days after the invitation. At reveal, references are published automatically. Anyone can report a reference; the moderator can remove it with a written reason.

**Why this priority**: references build trust in the network, but the service already works without them.

**Independent Test**: create a stay with an end date in the past; both parties get invitations; one writes; it is not visible to anyone; the other writes; both appear at once and the recommendation counts update. In a second run only one writes and both are revealed at day 14.

**Acceptance Scenarios**:

1. **Given** a stay whose last night has passed, **Then** both parties receive an email linking to the reference page; opening the link signs that party in (FR-055) and the reference is submitted with one confirmation click; each party can submit only one reference per stay, and a second submission is refused.
2. **Given** only one reference has been written and fewer than 14 days have passed since the invitation, **Then** it is visible to no one, including the person it is about and the other writer.
3. **Given** both references are written, **Then** both are published at the same moment; **Given** only one is written and 14 days have passed, **Then** that one is published and the window closes for the other.
4. **Given** the reference window has closed, **Then** the stay record is deleted.
5. **Given** a published reference, **When** the moderator removes it with a written reason, **Then** it disappears, the recommendation count updates, the author and the subject are told the reason, and the decision is logged.
6. **Given** any profile or listing, **Then** no stars or numeric scores are shown; the only number is how many people recommend the person.

---

### User Story 5 - Control over own data: export and deletion (Priority: P1)

Anyone with an account can download a copy of their data and delete their account, from their account page, which every email sent to the holder of an existing account links to (except the account-deleted confirmation). Deletion requires a signed-in session and one confirmation; it is immediate and cascades across all their data.

**Why this priority**: data subject rights are a constitutional requirement (Principle VI) and must exist from the first public signup.

**Independent Test**: a test user with a listing, requests, a stay, references written and received, a block and an open session deletes their account in one confirmation; afterwards no record anywhere in the live data refers to them except the three permitted survivors: the minimal consent proof, the DeletionJournal entry (random identifier and date, 30 days) and the free text of reports and moderator decision notes about them (12 months after the moderator's decision, moderator only).

**Acceptance Scenarios**:

1. **Given** a signed-in user, **When** they request a data export, **Then** they get a file in a structured, commonly used, machine-readable format with all data held about them.
2. **Given** any email from the platform to the holder of an existing account, **When** the recipient follows the account-deletion link, **Then** it signs the recipient in (FR-055) and opens the deletion page, where a single confirmation deletes the account immediately. Opening the link alone never deletes anything.
3. **Given** a deleted account, **Then** its profile, listing, contact requests (sent and received), stay records, references written by and about the person, their recommendation count, blocks created by or targeting them, sessions and outstanding sign-in links are gone; the other party's pending requests with them are closed (other party notified); and every accepted stay that has not started yet is cancelled, with the other party (the traveller when a host deletes, the host when a traveller deletes) notified by email.
4. **Given** an account with no activity (FR-012) for 24 months, **Then** the person receives a warning email; **If** there is no activity within 30 days of that email (opening any link from our emails counts), **Then** the account is deleted with the full cascade.
5. **Given** an inactivity warning sent more than 7 days ago, **When** the person opens its link, **Then** the link has expired and signs no one in, and the page offers sign-in by magic link; **When** they sign in with a new magic link from the sign-in page before day 30, **Then** that sign-in counts as activity and the account is not deleted.
6. **Given** a notification email, **When** the recipient follows its unsubscribe link, **Then** they are unsubscribed from notification emails without signing in.
7. **Given** a deleted account that was the target of a report or of a moderator decision, **Then** the report text and the decision note are still visible to the moderator (without a link to the deleted account), appear on no public page, and are purged 12 months after the moderator's decision.

---

### User Story 6 - Legal pages and reporting (Priority: P1)

Any visitor can read the privacy notice, cookie notice, terms and community rules in Spanish, Italian or English, from the footer of every page and from every form. Anyone, without an account, can report a listing, a user or a reference, or use an email fallback. The DSA single point of contact is published.

**Why this priority**: required before any public registration (Launch Constraints).

**Independent Test**: crawl every page in each of the three languages and confirm a working link to the privacy notice in the footer and next to every form; submit a report without an account and confirm the moderator receives an email.

**Acceptance Scenarios**:

1. **Given** any page or form, **Then** a link to the privacy notice in the current language is present, and the notice is available in ES, IT and EN.
2. **Given** the cookie notice, **Then** it lists every cookie the site sets (name, purpose, duration), including the session cookie, and no other cookies exist.
3. **Given** a visitor without an account, **When** they submit a report about a listing, user or reference, **Then** it is stored, the moderator receives an email with a plain link (not a sign-in link) to the reports page, and the visitor sees a confirmation and the email fallback address.

---

### User Story 7 - Moderator administration and statistics (Priority: P2)

The maintainer signs in to the admin area by a magic link requested on the sign-in page (never through a link in a notification email) and handles the pending listings queue, removals, user deletion, consent records, the decision log, reports and the traveller registration switch. A statistics panel shows aggregate counts only.

**Why this priority**: approval is needed for Story 1, but the admin area can start minimal (queue + switch) and grow.

**Independent Test**: as moderator, approve one listing and reject another with a reason, remove a reference with a reason, open the traveller switch, view a user's consent record and see all four actions in the decision log; the statistics panel shows the expected counts and no per-person data.

**Acceptance Scenarios**:

1. **Given** a non-moderator account, **When** it tries to reach any admin or statistics page, **Then** access is refused. **Given** the moderator's own account signed in through an email sign-in link (for example from a notification it received as a host), **When** it opens any admin page, **Then** access is refused and the page asks for sign-in by magic link from the sign-in page; after that sign-in the admin area opens.
2. **Given** any approve, reject, remove or delete action, **When** the moderator tries to submit it without a written reason (approve excepted), **Then** it is refused.
3. **Given** the traveller switch, **When** the moderator opens or closes it, **Then** new traveller signup is allowed or refused accordingly from that moment (existing travellers are unaffected and keep sending requests), and the change is logged. The admin view shows the number of approved hosts against the target of 20.
4. **Given** the statistics panel, **Then** it shows only aggregate counts: hosts, travellers, listings by region and status, requests sent / accepted / declined / expired / withdrawn / cancelled, references, and reports.
5. **Given** an approved listing with pending requests, **When** the moderator removes it with a written reason, **Then** the host gets the reason by email, every pending request to it is declined automatically, and each traveller is notified by email and gets their slot back.
6. **Given** an email that still fails after the retries (FR-057), **Then** the moderator panel shows the failure (email type, recipient pseudonym if any, date, error kind; no message content).

---

### Edge Cases

- **Magic link reuse or expiry**: a used or expired link shows a clear message and an option to request a new one; it never signs anyone in.
- **Email links opened by scanners or without a session**: opening any email link never accepts, declines, writes, deletes or changes anything; it only signs in the recipient account, opens a page and records activity (FR-012, FR-055). The unsubscribe link is the only link that changes a setting (FR-055).
- **Email link already used (for example by a mail scanner) or older than 7 days**: it signs no one in; the page asks for sign-in by magic link and returns the user to the same page afterwards. The same applies when the session has expired. This includes the inactivity warning: after 7 days its link no longer works, the person signs in with a new magic link from the sign-in page, and that sign-in counts as activity (FR-012).
- **Moderator opens a link from an email**: emails to the moderator contain plain links; any email sign-in link (for example in an email the moderator receives as a host) gives a session without moderator rights. The admin area asks for a magic-link sign-in from the sign-in page (FR-048).
- **Forwarded notification email**: anyone who opens an unused link within 7 days is signed in as the recipient; single-use, 7-day expiry and the confirmation click on the page limit this. A link never signs in any account other than the recipient's.
- **Email enumeration**: requesting a sign-in link always shows the same message, whether the email exists or not.
- **Sign-in link flooding**: repeated link requests for the same address or from the same source are rate-limited without captcha or third-party services.
- **Request to a paused, rejected or deleted listing**: refused; a request already pending when the host pauses stays answerable until it is answered or expires.
- **Host deletes the listing with pending requests**: those requests are declined automatically, travellers are notified and their slots are freed; the host account, accepted stays and references are kept (FR-056).
- **Stay longer than 7 nights**: refused server-side whatever the host's maximum (FR-022).
- **Traveller switch closed after travellers have signed up**: existing travellers keep browsing and sending requests; only new traveller signups (including an existing host account trying to become a traveller) are refused (FR-026).
- **Host deletes account with pending requests**: those requests are deleted in the cascade, and the travellers are told by email that the request is closed (without saying why) and their slots are freed.
- **Host deletes account with an accepted stay that has not started**: the stay is cancelled (the stay record is deleted in the cascade) and the traveller is told by email that the stay was cancelled (FR-010).
- **Moderator removes a listing with pending requests**: those requests are declined automatically, the travellers are notified by email and their slots are freed (FR-046).
- **Traveller deletes account after acceptance**: the stay record and any unrevealed references are deleted; the host is told the stay was cancelled.
- **Stay cancelled before it starts**: either party can cancel an accepted stay before its first night; the stay record is deleted and no reference invitations are sent.
- **Overlapping requests**: a traveller can send requests for overlapping dates to different hosts (within the 3-pending limit); a host can accept several requests for the same night — the site keeps no calendar, and the listing maximum applies to each request, not to their sum.
- **Request for more people than the listing maximum**: refused with a clear message stating the maximum (FR-033).
- **Request far in the future**: a stay starting more than 5 months after the request is sent is refused (FR-031), so the relay, kept for 6 months after sending (FR-030), stays open through the stay.
- **Relay abuse**: messages to a relay address from third parties, or after the request is deleted, are not forwarded; messages from a blocked user are not forwarded to the host who blocked them.
- **Free text with contact details**: house rules are checked at approval; references and request messages are checked when reported; special-category data found anywhere is deleted.
- **Reference about a user who is later blocked**: the block prevents new references from the blocked user about the host; already published references stay unless reported and removed.
- **Notice version changes**: existing users are asked to accept the new privacy notice/terms version at next sign-in; the new acceptance is recorded with its version and timestamp.
- **Email delivery failure**: the platform retries a few times with increasing delays; if the email still cannot be delivered, the failure is recorded (no content) and shown on the moderator panel, and for a relayed message the sender is told it could not be delivered (FR-057).
- **Moderator deletes themselves**: not possible from the admin area; the moderator account is configured by the maintainer.

## Requirements *(mandatory)*

### Functional Requirements

**Accounts and sign-in**

- **FR-001**: The system MUST let anyone create an account with an email address and sign in only by magic link: a single-use link, valid for about 15 minutes, invalidated on first use. Links in notification emails also sign in their recipient (email sign-in links, FR-055). No password is ever requested or stored, for anyone, including the moderator.
- **FR-002**: Signup MUST ask for a pseudonym, the languages the person speaks, the interface language, and three separate required unticked checkboxes: "I am 18 or older", one accepting the privacy notice and one accepting the terms (each document linked inline). Signup MUST NOT complete without all three boxes.
- **FR-003**: The system MUST record, for each acceptance, a timestamp and the version of the privacy notice and of the terms accepted. Consent to publish a host listing MUST be a separate, unticked, affirmative action, recorded the same way (Principle V).
- **FR-004**: Travellers MUST also give their bike (free text, short). No photos are collected from anyone.
- **FR-005**: One email address MUST map to at most one account. An account MAY act as host (with at most one listing) and as traveller; becoming a traveller is possible only while the traveller switch is open, and once a traveller, the account keeps that capability when the switch closes (FR-026).
- **FR-006**: Pseudonyms MUST be unique (case-insensitive) and MUST NOT be an email address or phone number.
- **FR-007**: Users MUST be able to edit their pseudonym, languages, bike and interface language, and sign out of all sessions.

**Data rights and inactivity**

- **FR-008**: Users MUST be able to download a copy of all their data in a structured, machine-readable format from their account page.
- **FR-009**: Users MUST be able to delete their account from their account page, with a signed-in session and a single confirmation. Every email sent to the holder of an existing account MUST include a link to that page, which signs the recipient in (FR-055); the account-deleted confirmation and emails whose recipient has no account (reporter contact, relay sender who is not a party) have no such link. Opening the link MUST NOT delete anything by itself.
- **FR-010**: Deletion MUST be immediate in the live data and MUST cascade to: account and profile, listing, contact requests sent or received, stay records, references written by and about the person, their recommendation count, blocks created by or targeting them, sessions, and outstanding sign-in links. Deletion MUST also cancel every accepted stay of the person that has not started yet and notify the other party by email, and close the other party's pending requests with a notification. Only three things survive, none with contact data of the deleted person: the minimal proof of consent/rights requests (Principle V; TODO(RETENTION_PROOF)); the DeletionJournal entry (random identifier and date, 30 days); and the free text of reports and moderator decision notes concerning the person, kept for 12 months after the moderator's decision and visible only to the moderator (FR-058). Their structured links to the account (identifier and pseudonym label) are removed at deletion.
- **FR-011**: Backups MUST rotate out within 30 days and MUST never be restored selectively; the privacy notice MUST say so.
- **FR-012**: An account with no activity for 24 months MUST receive a warning email; if there is no activity within 30 days of that email, the account MUST be deleted with the full cascade. The warning email MUST state the 30-day period and the deletion date. Activity is any sign-in, any use of a link from a platform email (opening it counts), and any action in a signed-in session. The system MUST store only the last-activity date per account (no activity history, no time of day). The links in the warning email are email sign-in links with the usual 7-day expiry (FR-055); after that, the page asks for sign-in by magic link from the sign-in page, and that sign-in counts as activity, so the 30-day period still works. The warning email MUST say so.

**Host listings**

- **FR-013**: A host MUST be able to create one listing with: city (chosen from a list of cities in the launch regions), what is offered (one or more of sofa / room / tent space), maximum number of people (a whole number from 1 to 5), house rules (free text with a length limit), maximum nights (a whole number from 1 to 7), and whether there is space for the bike. Languages shown on the listing are the host's account languages. No other fields; no price field of any kind.
- **FR-014**: A new listing MUST be pending and invisible on every public page until the moderator approves it. A rejection MUST carry a written reason, shown to the host on their account page and sent by email.
- **FR-015**: Changes to the city or the house rules of an approved listing MUST send it back to pending review (hidden until re-approved). Changes to the other fields MUST take effect immediately.
- **FR-016**: A host MUST be able to pause and resume an approved listing. A paused listing is hidden from the map, list and listing pages and cannot receive new requests. Resuming does not require review.
- **FR-017**: A signed-in host MUST be able to accept or decline each request with one click on the request page, reached from the request email link or from their account page (FR-055).
- **FR-018**: A host MUST be able to block a user. A blocked user MUST NOT be able to send requests to that host or write new references about them, and their messages MUST NOT be relayed to that host. Pending requests from the blocked user to that host are declined automatically. The blocked user is not told they were blocked; they see that the listing is not available to them.

**Browsing and requests**

- **FR-019**: Anyone, without an account, MUST be able to browse approved, active listings on a map of host cities, or, without JavaScript, on a list of cities, and filter by country, region and what is offered.
- **FR-020**: Map pins MUST sit at the centre of the city, never at an address. Map tiles MUST be served from the site's own origin from a small self-hosted set covering the launch regions.
- **FR-021**: Listing cards and listing pages MUST show: host pseudonym, city, what is offered, maximum number of people, languages, house rules, maximum nights, bike space and the recommendation count, plus published references about the host. They MUST NOT show any email, phone or address.
- **FR-022**: A signed-in traveller MUST be able to send a request with: arrival and departure dates, number of people (1 to 5), and a short message (limited to a few lines). The number of nights MUST NOT exceed the listing's maximum nights nor the global maximum of 7 nights per stay (refused server-side); the number of people MUST NOT exceed the listing's maximum number of people (FR-033).
- **FR-023**: The system MUST refuse, server-side, a request when the traveller already has 3 pending requests.
- **FR-024**: A traveller MUST be able to withdraw a pending request, which frees the slot.
- **FR-025**: A pending request MUST expire 7 days after creation without an answer; expiry frees the slot and notifies the traveller by email.
- **FR-026**: New traveller registration (a new account, or an existing account becoming a traveller) MUST be refused server-side while the admin switch is closed. Closing the switch MUST NOT affect existing travellers, who keep sending requests. Host signup stays open. Browsing stays public.
- **FR-027**: The host MUST see about the traveller only: pseudonym, languages, bike, recommendation count, published references about them, and the request (dates, number of people, message). The terms MUST state exactly this.

**Messaging and relay**

- **FR-028**: All communication between host and traveller MUST go by email through the platform: each contact request has an opaque, unguessable reply token; replies to the platform address with that token are forwarded to the other party with the sender's address removed. No WhatsApp, SMS, push or on-site messaging.
- **FR-029**: Neither party's email address MUST be disclosed to the other until both have agreed, after acceptance, to exchange addresses; then each receives the other's address by email.
- **FR-030**: Contact requests (with their relayed messages, relay channel and reply tokens) MUST be deleted 6 months after the request is sent, whatever their state. After deletion the relay token no longer forwards. TODO(RETENTION_REQUESTS) LAWYER: confirm that 6 months is proportionate before public launch.
- **FR-031**: The arrival date of a request MUST be no earlier than today and no later than 5 months after the day the request is sent; the system MUST refuse other dates server-side with a clear message. This keeps the relay channel (deleted 6 months after sending, FR-030) open through the stay.
- **FR-032**: When a request is accepted the system MUST create a stay record holding only the two accounts and the stay dates. Either party MAY cancel the stay before its first night, which deletes the stay record.
- **FR-033**: A request for more people than the listing's maximum number of people MUST NOT be sent: the system MUST refuse it server-side and show a clear message stating the maximum. The listing MUST show its maximum before the traveller fills in the request, and the request form MUST offer only 1 up to that maximum.

**References**

- **FR-034**: The day after the last night of a stay, both parties MUST receive an email linking to the reference page, where, signed in (FR-055), each can write one reference about the other (a second submission for the same stay is refused): written text plus "Would you recommend this person? yes / no". References exist only for stay records.
- **FR-035**: References MUST be revealed and published together when both are written, or 14 days after the invitation, whichever comes first. Before reveal, no one but the author sees a reference. A reference not written by then can no longer be written.
- **FR-036**: The stay record MUST be deleted when the reference window closes.
- **FR-037**: References MUST be published at reveal without prior moderation. Anyone MAY report a reference; the moderator MAY remove it with a written reason sent to its author and its subject.
- **FR-038**: No stars, numeric scores or rankings anywhere. The only number shown is how many people recommend the person (count of published "yes" answers about them).
- **FR-039**: Published references about hosts MUST appear on their listing page; published references about travellers MUST be visible to the traveller and to hosts who receive a request from them.

**Legal pages and reporting**

- **FR-040**: A privacy notice MUST exist in ES, IT and EN with every element of art. 13 GDPR, reachable from the footer of every page and from every form. Controller identity and contact are TODO(CONTROLLER_IDENTITY).
- **FR-041**: A cookie notice MUST list every cookie set (name, purpose, duration), all strictly necessary, including the session cookie. No cookie banner.
- **FR-042**: Terms of use and community rules MUST exist in ES, IT and EN and state: 18+ only; no charging guests in money or in kind; what a host receives about a guest (FR-027); that the site only puts people in contact and is not responsible for stays; that others may write references about you after a stay and that you can ask for their removal.
- **FR-043**: Legal texts MUST be versioned; past versions MUST remain retrievable; a change MUST bump the version, and users MUST accept the new version at next sign-in.
- **FR-044**: A public page, usable without an account, MUST let anyone report a listing, a user or a reference, with a reason and an optional contact address for the reply; it MUST show an email fallback and the Digital Services Act single point of contact (TODO(CONTROLLER_IDENTITY)).
- **FR-045**: The site interface and all emails MUST be available in ES, IT and EN; emails use the recipient's chosen language.

**Admin, moderation and statistics**

- **FR-046**: An admin area, reachable only by the moderator in a session created from a magic link requested on the sign-in page (no second factor in v1, accepted risk), MUST provide: pending listings queue; approve, or reject with a written reason; remove listings (declining their pending requests automatically and notifying the travellers by email) and references with a written reason; delete a user and all their data; view each user's consent record; view reports; view the moderator decision log; view emails that failed after retries (FR-057); and open or close the traveller registration switch, showing approved hosts against the target of 20.
- **FR-047**: Every moderator decision (approve, reject, remove, delete, switch change) MUST be logged with date, action and reason; every reason MUST be communicated to the affected person where one exists.
- **FR-048**: The moderator MUST receive an email for each new pending listing and each new report. These emails MUST contain plain links, never email sign-in links. A session created from an email sign-in link MUST NEVER carry moderator rights, even for the moderator's own account; the admin area MUST ask for a magic-link sign-in from the sign-in page.
- **FR-049**: A statistics panel MUST show aggregate counts only, computed from the site's own data: hosts, travellers, listings by region and status, requests sent / accepted / declined / expired / withdrawn / cancelled, references, and reports. No analytics tools, no per-person tracking, no third-party requests.

**Cross-cutting**

- **FR-050**: Core flows (browse, sign up and sign in, send and answer a request, write a reference, block, pause or delete a listing, unsubscribe, export and delete data, read notices, report) MUST work without JavaScript.
- **FR-051**: No page MUST load anything from a third-party origin (fonts, scripts, tiles, images, embeds).
- **FR-052**: No public page, response or export MUST contain anyone's email address, phone number or exact address.
- **FR-053**: All retention rules (6-month contact requests and relay tokens, 30-day logs, 7-day expiry, stay record deletion, inactivity, 12-month moderation text) MUST run automatically on a schedule, with no manual step.
- **FR-054**: No feature MUST handle, request or display money: no payments, donations, prices or fees.
- **FR-055**: Links in platform emails MUST NOT perform any action by themselves. Every action (accept or decline a request, write a reference, delete the account, manage, pause, resume or delete the listing, share email, cancel a stay, withdraw a request) MUST require a signed-in session and one confirmation click on the page. Each link in a notification email MUST be an email sign-in link: opening it signs in the account the email was sent to (like a magic link), records activity (FR-012) and opens the relevant page. Email sign-in links MUST be unguessable, single-use, expire 7 days after the email is sent, and sign in only the recipient account. A used or expired email sign-in link MUST sign no one in; the page then asks for sign-in by magic link and returns the user to that page afterwards. The only exception is the unsubscribe link in notification emails, which MUST work without signing in. Emails to the moderator (FR-048) contain plain links instead, and a session created from an email sign-in link never carries moderator rights. No signed action links or single-use action tokens exist; the only single-use tokens are magic sign-in links and email sign-in links, and relay reply tokens (FR-028) are kept.
- **FR-056**: A signed-in host MUST be able to delete their listing ("Delete listing") with one confirmation. This deletes the listing, declines all its pending requests automatically (travellers notified, slots freed) and keeps the account. The host MAY later create a new listing, which starts as pending (FR-014).
- **FR-057**: When an email cannot be delivered, the system MUST retry it a few times with increasing delays (backoff). If it still fails, the system MUST record the failure (email type, recipient account if any, date, error kind; no message content and no address) in the server/anti-abuse log, kept 30 days, and show it on the moderator panel. For a relayed message the sender is also told it could not be delivered.
- **FR-058**: The free text of reports and of moderator decision notes MUST be kept for 12 months after the moderator's decision, also when the account concerned is deleted, visible only to the moderator and never published, and MUST be purged automatically 12 months after the decision. TODO(RETENTION_MODERATION) LAWYER: confirm the period.

### Data Inventory *(required by the constitution)*

| Data | Legal basis (Principle IV) | Retention | Who can see it |
|---|---|---|---|
| Account: email, pseudonym, languages, interface language, last-activity date (date only), inactivity warning date, notification-email opt-out | Contract 6.1.b — TODO(LEGAL_BASIS_ACCOUNTS) | Until deletion, or inactivity deletion (24-month warning + 30 days without answer) — TODO(RETENTION_OTHER) | Email: the person and the moderator only. Pseudonym/languages: public on listings, and to hosts receiving a request |
| Account random identifier (PublicId: random, not derived from email or pseudonym) | Contract 6.1.b while the account exists — TODO(LEGAL_BASIS_ACCOUNTS); after deletion it survives only in the DeletionJournal and the minimal proof (legal obligation 6.1.c) | Until account deletion; then 30 days in the DeletionJournal and the TODO(RETENTION_PROOF) period in the minimal proof | Nobody (system only); never shown on any page; used only inside protected values (session, unsubscribe link) |
| Traveller bike | Contract 6.1.b — TODO(LEGAL_BASIS_ACCOUNTS) | Until account deletion | The person; hosts receiving a request |
| Consent and terms acceptance records (timestamp, versions) | Legal obligation 6.1.c (proof, art. 7.1) | While the account exists, then minimal proof — TODO(RETENTION_PROOF) | The person; the moderator |
| Minimal proof of each data-rights request (ConsentProof `rights_*`: request type, date received, date answered, outcome; the account's random identifier only when the requester has an account, otherwise none; no email, no pseudonym, no free text) | Legal obligation 6.1.c (proof of compliance with arts. 12–22 GDPR, art. 5.2) | TODO(RETENTION_PROOF) LAWYER, from the record's creation; survives account deletion | The moderator only |
| Host listing (city, offer, maximum people 1–5, house rules, max nights, bike space, status, rejection reason) | Consent 6.1.a | Until withdrawn or account deleted — TODO(RETENTION_OTHER) | Public once approved and active (except status/reason: host and moderator) |
| Contact request (dates, people, message, state, relay token, relayed messages, email-sharing agreement) | Contract 6.1.b — TODO(LEGAL_BASIS_RELAY) | 6 months after the request is sent — TODO(RETENTION_REQUESTS) LAWYER | The two parties; the moderator only if reported |
| Stay record (two accounts, dates) | Contract 6.1.b — TODO(LEGAL_BASIS_ACCOUNTS) | Until the reference window closes | The two parties |
| Reference (text, yes/no, author, subject, reveal state) | Terms accepted at signup, 6.1.b — TODO(LEGAL_BASIS_REFERENCES) | Until removed or either account deleted — TODO(RETENTION_OTHER) | Author before reveal; per FR-039 after |
| Block (blocker, blocked) | Legitimate interest 6.1.f — TODO(LEGAL_BASIS_ACCOUNTS) | Until either account deleted — TODO(RETENTION_OTHER) | The blocker; the moderator |
| Sessions, magic sign-in links and email sign-in links | Contract 6.1.b | Session lifetime (up to 30 days); sign-in links until used or expired (magic links about 15 minutes, email sign-in links 7 days) | Nobody (system only) |
| Reports (target, reason, optional reporter contact, decision date) | Legitimate interest 6.1.f; kept after the target's deletion under art. 17(3)(e) | Until the moderator's decision, then 12 months, also if the account concerned is deleted (link to the account removed at deletion) — TODO(RETENTION_MODERATION) LAWYER | The moderator only; never published |
| Moderator decision log (action, reason note, date) | Legitimate interest 6.1.f; kept after the subject's deletion under art. 17(3)(e) | 12 months after the decision, also if the account concerned is deleted (identifier and pseudonym label removed at deletion) — TODO(RETENTION_MODERATION) LAWYER | The moderator only; never published |
| DeletionJournal (random identifier of the deleted account, deletion date; purpose: a restored backup cannot bring deleted accounts back) | Legal obligation 6.1.c (making erasure effective, art. 17) — TODO(LEGAL_BASIS_ACCOUNTS) LAWYER: confirm | 30 days after the account deletion | Nobody (system only) |
| Server/anti-abuse logs, including failed-email records (email type, recipient account, date, error kind; no content, no address) | Legitimate interest 6.1.f | 30 days after creation; failed-email records also deleted with the recipient account | The maintainer (failed-email records: the moderator panel) |
| Traveller switch state, aggregate statistics | No personal data | — | The moderator |

### Key Entities

- **Account**: one person (host and/or traveller); email, pseudonym, languages, interface language, optional bike, traveller flag (set only while the switch is open, then kept), last-activity date (date only, FR-012), inactivity warning date, notification-email opt-out.
- **Consent Record**: what was accepted (privacy notice, terms, listing publication), version, timestamp.
- **Listing**: belongs to one host account; offer fields of FR-013 (maximum people 1–5, maximum nights 1–7); status (pending, approved, rejected, paused); rejection reason. Deleted by the host with "Delete listing" (FR-056) or with the account.
- **City**: from a predefined list covering the launch regions; name, region, country, city-centre point.
- **Contact Request**: a traveller → listing request; dates, number of people (1–5, not above the listing maximum), message, state (pending, accepted, declined, expired, withdrawn, cancelled — an accepted stay cancelled before it starts by either party), relay token, email-sharing agreement of each side; deleted 6 months after it is sent.
- **Stay Record**: the two accounts and the stay dates; created on acceptance, deleted when the reference window closes or the stay is cancelled.
- **Reference**: author, subject, stay, text, recommend yes/no, written time, revealed time.
- **Block**: blocker (host) and blocked user.
- **Report**: target (listing, user or reference), reason, optional reporter contact, state, decision date; kept 12 months after the decision (FR-058).
- **Moderator Decision**: action, target, reason, date; kept 12 months (FR-058).
- **Legal Text Version**: document (privacy notice, cookie notice, terms, community rules), language, version, publication date.
- **Site Setting**: traveller registration switch (gates only new traveller signups).
- **Session**: a signed-in session lasting up to 30 days; required for every action (FR-055); records whether it was created from a magic link or from an email sign-in link, and carries moderator rights only in the first case (FR-048).
- **Email Sign-in Link**: one link in a notification email; recipient account, target page, expiry (7 days), used flag. Signs in only its recipient (FR-055).
- **DeletionJournal**: one entry per deleted account; only the account's random identifier (not derived from its email or pseudonym) and the deletion date. Kept 30 days so a restored backup cannot bring deleted accounts back.
- **Email Failure**: an email that still failed after the retries; email type, recipient account (if any), date, error kind. Part of the server/anti-abuse log (30 days) (FR-057).

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A new traveller goes from opening a listing to a sent first request, including signup and following the magic link, in under 3 minutes (excluding email delivery delay).
- **SC-002**: A new host goes from the home page to a listing submitted for review, including signup, in under 5 minutes (excluding email delivery delay).
- **SC-003**: An automated scan of every public page and response finds zero email addresses, phone numbers or street addresses of users.
- **SC-004**: An account deletion completes with one confirmation and an automated check finds zero remaining records about the person, apart from the minimal consent proof, the DeletionJournal entry and, for 12 months after the moderator's decision, the free text of reports and moderator decision notes about them.
- **SC-005**: Automated tests prove: the 6-month purge of contact requests and relay tokens, the 30-day purge of logs, refusal of stays starting more than 5 months after the request is sent, refusal of requests for more people than the listing maximum, the 7-day expiry, the 3-pending limit, simultaneous reveal of references (both written, and the 14-day case), stay record creation and deletion, the full deletion cascade (including references about the person and their recommendation count), inactivity warning and deletion after 30 days without activity (each kind of activity in FR-012 resets the date, including opening an email link; a magic-link sign-in after the warning's link has expired still cancels deletion), the closed traveller switch (refuses new travellers, existing travellers still send requests), single-use and expiring magic links, email sign-in links (single-use, expired after 7 days, sign in only the recipient), refusal of requests with fewer than 1 or more than 5 people, refusal of stays longer than 7 nights or than the host's maximum, "Delete listing" (listing gone, pending requests declined, account kept), moderator listing removal (pending requests declined, travellers notified), host deletion cancelling future stays with notification, 12-month retention and purge of moderation text including after account deletion, email retries and failure records, and no moderator rights in sessions created from email sign-in links.
- **SC-006**: The privacy notice is reachable from 100% of pages and forms, in each of ES, IT and EN.
- **SC-007**: Zero requests to third-party origins on any page; all core flows complete with JavaScript disabled.
- **SC-008**: Every moderation rejection and removal has a written reason recorded and communicated (100%).
- **SC-009**: Traveller registration is opened once at least 20 host listings are approved (operational target).
- **SC-010**: An automated test requesting every email link type without a session finds zero state changes other than a session for the recipient account, the link marked as used, the last-activity date and, for the unsubscribe link, the notification opt-out (100% of links); no request, reference, listing or account changes until the confirmation click.
- **SC-011**: With or without an active session, a host goes from opening an unused request email link to an accepted or declined request in one click on the opened page.
- **SC-012**: 100% of moderator notification emails contain no sign-in link, and no admin page opens in a session created from an email sign-in link.

## Assumptions

- The launch covers a small number of regions in Spain and Italy; hosts choose their city from a predefined list for those regions. A missing city is requested from the maintainer by email.
- One account can be both host and traveller; one listing per host. **Confirmed by the maintainer.**
- Interface and emails are offered in ES, IT and EN; the language is chosen by the person and defaults to the browser's preference.
- A sign-in session lasts up to 30 days and ends on sign-out or "sign out everywhere"; the exact duration is listed in the cookie notice. **Confirmed by the maintainer.**
- Relayed emails carry the message text only; attachments are dropped.
- Email links sign in their recipient and open pages; every action, including account deletion, needs a signed-in session and one confirmation click on the page, so email scanners that pre-open links cannot act on anyone's behalf (FR-055; clarified 2026-12-28, replaces the earlier "deletion without sign-in" assumption). Unsubscribing from notification emails is the only action that works without signing in.
- Changing the city or the house rules of an approved listing sends it back to review; other changes apply immediately (FR-015). **Confirmed by the maintainer.**
- Either party can cancel an accepted stay before its first night (FR-032). **Confirmed by the maintainer.**
- Reference invitations are sent the day after the last night; both parties are invited at the same time, so "first invitation" is that date.
- Hosts can accept several requests for the same dates; the site keeps no calendar.
- The moderator is the maintainer; there is a single moderator account, configured by the maintainer, not created through public signup.
- Email retries (FR-057) use a few attempts with increasing delays (for example about 1, 5 and 30 minutes); the exact schedule is an implementation choice.
- Email delivery depends on an EU email provider that also receives replies for the relay (Principle IX).
- Anti-abuse relies on rate limits and the 3-pending limit, with no captcha or third-party services.

## Out of Scope (v1)

Photos; moderation of references before publication; on-site/internal messaging; availability calendars; bookings; payments; donations; mobile app; push notifications; numeric ratings; identity document verification; forum; blog; GPX routes; analytics; advertising; WhatsApp; SMS.

**v2 backlog** (recorded 2026-12-29; not part of v1):

- Optional password sign-in alongside the magic link (needs a constitutional amendment: Principle III forbids passwords in v1).
- An authenticator app (TOTP) as a second factor for the admin area (required in v2 by the constitution's Accepted Risks).
- Passkeys: an idea to evaluate, not a commitment.

## Open Items

Legal points (not decided by this spec). The MVP is built and tested without a lawyer; a lawyer reviews these points before the site is opened to the public — TODO(LEGAL_REVIEW):

- **TODO(CONTROLLER_IDENTITY)**: controller identity, postal contact and project email (needs the domain); also blocks the DSA single point of contact and the email fallback on the report page.
- **TODO(LEGAL_BASIS_RELAY)** LAWYER: legal basis for relaying requests — art. 6.1.b proposed.
- **TODO(LEGAL_BASIS_REFERENCES)** LAWYER: legal basis for publishing references, including about the person who did not write them.
- **TODO(LEGAL_BASIS_ACCOUNTS)** LAWYER: bases for accounts, stay records, blocks and inactivity deletion.
- **TODO(RETENTION_REQUESTS)** LAWYER: confirm that deleting contact requests, relayed messages and reply tokens 6 months after the request is sent is proportionate.
- **TODO(RETENTION_PROOF)** LAWYER: retention of the minimal proof of consent and rights requests.
- **TODO(RETENTION_MODERATION)** LAWYER: confirm keeping report text and moderator decision notes for 12 months after the decision, including after the account concerned is deleted (art. 6.1.f; art. 17(3)(e)).
- **TODO(RETENTION_OTHER)** LAWYER: retention for active accounts and listings, references and blocks (other than the periods fixed above: 6-month contact requests, 30-day logs, 7-day expiry, stay record until reference window closes, 30-day backup rotation, 24-month inactivity warning with deletion after 30 days without answer, 12-month moderation text).

Product decisions (resolved by the maintainer, 2026-12-28):

- FR-012: deletion 30 days after the 24-month inactivity warning if there is no answer.
- FR-030 / FR-031: contact requests and the relay deleted 6 months after sending; stays must start no later than 5 months after sending.
- FR-033 (revised 2026-12-29): "couples welcome" removed; requests for more people than the listing maximum (1–5) are blocked with a clear message.
- The four assumptions marked "Confirmed by the maintainer".
- Clarification session 2026-12-28: session-only actions with unsubscribe exception (FR-055), "Delete listing" (FR-056), 7-night global maximum (FR-013/FR-022), traveller switch gates only new signups (FR-005/FR-026), activity-based inactivity with last-activity date only (FR-012), email links that sign in the recipient (single-use, 7 days) with a confirmation click for every action (FR-055).
- Maintainer decisions of 2026-12-29 (clarification session above): plain links in moderator emails and no moderator rights from email links (FR-048); 7-day expiry kept for the inactivity warning (FR-012); 12-month moderation text (FR-058); maximum people 1–5 (FR-013, FR-033); email retries (FR-057); moderator listing removal declines pending requests (FR-046); host deletion cancels future stays (FR-010); v2 backlog (Out of Scope).
