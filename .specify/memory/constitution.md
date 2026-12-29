# MotoRefugio Constitution

MotoRefugio is a free, non-profit community site that helps motorcyclists find a place to sleep
at another rider's home in Spain and Italy. It processes real people's personal data, so legal
compliance is a product requirement that applies to every feature from its first line, not a
phase that happens later. Nothing in this document is legal advice; items marked LAWYER stay
open until a lawyer confirms them.

## Core Principles

### I. Free Forever

- The product MUST NOT include payments, subscriptions, commissions, advertising, sponsored
  placement, premium tiers or donations. Donations are out of scope for this version; adding
  them requires a constitutional amendment.
- No feature, field, integration or data flow MAY create a way to charge money, including
  hidden or optional ones (for example, a "price" field on a listing or a payment-provider SDK).
- The community rules MUST forbid hosts from charging guests in money or in kind as a
  condition of a stay.
- Any proposal that touches money in any form is a constitutional amendment, not a feature.

**Rationale**: the community relies on hospitality between peers; money changes the nature of
the relationship, the legal obligations and the trust model.

### II. Privacy by Default and Data Minimisation

- A host listing MUST collect only: a pseudonym, a city, an email address, the languages the
  host speaks, and what the host offers and expects: what is offered (sofa, room or tent space;
  one or more), the maximum number of people (1 to 5), the host's own house rules, the maximum
  number of nights, and whether there is space for the bike.
- A traveller profile MUST collect only: a pseudonym, an email address, the languages they
  speak, and their bike. Each request MUST collect only: the dates, the number of people
  travelling (1 to 5, and never more than the listing's maximum number of people) and a short
  message.
- Every account MAY also store the user's interface language (Spanish, Italian or English).
- When a request is accepted, the system MUST create a stay record holding only: the two
  accounts and the dates of the stay. It exists only so that references (XV) can be written
  after the contact request is deleted (VII).
- Any additional field, for hosts or travellers, requires a constitutional amendment.
- No photos are collected from anyone in this version. Photos are deferred to v2.
- Email addresses, phone numbers and exact addresses MUST NEVER be published, rendered in
  public HTML, exposed in an API response or included in any public export, for hosts or
  travellers.
- The map MUST show a city-level point only. Stored coordinates, if any, MUST be city-level;
  no geocoding of street addresses.
- House rules MUST be reviewed during listing approval (XI) for contact details and location
  clues that would defeat this principle. References and request messages MUST be reviewed
  for the same when they are reported.
- *Deferred note*: when photos arrive (v2, by amendment), all metadata including EXIF GPS MUST
  be stripped before storage, and photos MUST be added to the deletion cascade (VI).

**Rationale**: hosts open their homes; the minimum data published is the best protection
against stalking, burglary and harassment (GDPR art. 5.1.c and art. 25).

### III. Light Accounts for Hosts and Travellers

- Hosts and travellers MUST have an account to use the service. Sign-in MUST be by one of two
  password-free links only:
  - a **magic link**: requested on the site, sent by email, single-use, valid for about 15
    minutes, invalidated on first use;
  - an **email sign-in link**: every link in a notification email. Opening it signs in only
    the account the email was sent to, records activity (VII) and opens the relevant page. It
    MUST be single-use and MUST expire 7 days after the email is sent. A used or expired email
    sign-in link MUST sign no one in; the page then offers sign-in by magic link and returns
    the user to that page afterwards. That sign-in counts as activity (VII).
- Opening any link from an email MUST NOT perform any action by itself. Every action (accept or
  decline a request, write a reference, delete the account, manage, pause, resume or delete the
  listing, share email, cancel a stay, withdraw a request) MUST require a signed-in session and
  one confirmation click on the page, so mail scanners that open links cannot act.
- The only exception is the unsubscribe link in notification emails: it MUST work without
  signing in and MUST change nothing but the notification-email opt-out.
- No passwords MAY be stored or requested, for anyone: hosts, travellers or the moderator.
- A first-time traveller MUST be able to go from opening a listing to having sent a first
  request, including signup and following the magic link, in under 3 minutes.
- Anti-abuse measures on signup and request flows MUST NOT add steps beyond the magic link and
  MUST respect Principle VIII (no third-party captcha or tracking services).
- Everyone, hosts and travellers, creates an account with their email through the magic
  link. There are no invitation codes.
- Traveller registration MUST be controlled by an admin switch (see Launch Constraints).
  While the switch is closed, the server MUST reject traveller signups; host signup stays
  open.
- In v1 the admin area uses the magic link only, the same as everyone. Moderator rights MUST be
  granted only to a session created from a magic link requested on the sign-in page. A session
  created from an email sign-in link MUST NEVER carry moderator rights, whoever the recipient
  is. Emails to the moderator (new pending listing, new report) MUST contain plain links, never
  email sign-in links. An authenticator app (TOTP) for the admin area is a v2 requirement
  (Principle X and Accepted Risks).

**Rationale**: accounts are needed for two-way references, blocking and request limits, but a
password-free, minimal-field account keeps friction and stored data low. Email sign-in links
remove a step for people acting from a notification, while the confirmation click keeps
automatic link scanners from acting on anyone's behalf.

### IV. Fixed Legal Bases

Every processing operation MUST map to exactly one of the following legal bases. New processing
that does not fit this table requires a constitutional amendment.

| Processing | Legal basis (GDPR) |
|---|---|
| Publishing a host listing | Consent, art. 6.1.a |
| Account, magic-link and email sign-in-link sign-in, last-activity date (hosts and travellers) | Contract, art. 6.1.b — TODO(LEGAL_BASIS_ACCOUNTS) LAWYER: confirm |
| Relaying a traveller's request to a host | Contract, art. 6.1.b (the service the user asks for) — TODO(LEGAL_BASIS_RELAY) LAWYER: confirm |
| Stay record (two accounts and dates) for writing references | Contract, art. 6.1.b — TODO(LEGAL_BASIS_ACCOUNTS) LAWYER: confirm |
| Publishing a reference, including about the person who did not write it | Terms accepted by everyone at signup (others may write references about you after a stay; you can ask for removal), contract art. 6.1.b — TODO(LEGAL_BASIS_REFERENCES) LAWYER: confirm |
| Blocking a user and enforcing request limits | Legitimate interest, art. 6.1.f — TODO(LEGAL_BASIS_ACCOUNTS) LAWYER: confirm |
| Server/anti-abuse logs, including records of emails that could not be delivered | Legitimate interest, art. 6.1.f |
| Inactivity warning email and deletion of inactive accounts | Legitimate interest, art. 6.1.f (storage limitation, art. 5.1.e) — TODO(LEGAL_BASIS_ACCOUNTS) LAWYER: confirm |
| DeletionJournal (random identifiers of deleted accounts, 30 days) | Legal obligation, art. 6.1.c (making erasure effective, art. 17) — TODO(LEGAL_BASIS_ACCOUNTS) LAWYER: confirm |
| Moderation, including email notifications to the moderator | Legitimate interest, art. 6.1.f |
| Keeping report text and moderator decision notes for 12 months after the decision, also after the account concerned is deleted (defence against claims, keeping banned users from returning) | Legitimate interest, art. 6.1.f; erasure exception art. 17(3)(e) — TODO(RETENTION_MODERATION) LAWYER: confirm |
| Aggregate statistics computed from our own database | Legitimate interest, art. 6.1.f |
| Handling data subject rights requests | Legal obligation, art. 6.1.c |

- No special-category data (art. 9 GDPR) is requested by any form. Any special-category data
  that arrives (for example, in free text) MUST be deleted when detected.
- Processing on legitimate interest MUST have a written balancing test kept in the repository
  documentation (without personal data).
- Rows marked TODO MUST be resolved before going public (see Launch Constraints).

**Rationale**: a fixed, small set of legal bases keeps the privacy notice truthful and makes
every feature reviewable against it.

### V. Transparency and Recorded Consent

- A privacy notice MUST exist in Spanish, Italian and English and MUST contain every element
  required by art. 13 GDPR.
- The notice MUST be reachable by a link from every page and from every form.
- A cookie notice MUST list every cookie the site sets (including the sign-in session cookie),
  with name, purpose and duration.
- Every consent MUST be recorded with a timestamp and the version identifier of the notice
  that was accepted. Notices MUST be versioned; past versions MUST remain retrievable.
- Consent MUST be a separate, unticked, affirmative action per purpose; it MUST NOT be bundled
  with acceptance of the community rules or terms.
- Acceptance of the terms at signup MUST be recorded with a timestamp and the terms version.
  The terms MUST state, in plain words, that others may write references about you after a
  stay and that you can ask for their removal.
- A minimal proof of consent and of rights requests (what, when, notice version, without
  contact data) MUST be kept for a fixed period after the related data is deleted.
  TODO(RETENTION_PROOF) LAWYER: set that period.

**Rationale**: art. 7.1 GDPR requires the controller to be able to demonstrate consent; without
a version we cannot prove what the person agreed to.

### VI. Data Subject Rights Are Real

- A documented email route MUST exist for access, rectification, restriction, objection and
  portability requests, and requests MUST be answered within one month of receipt.
- Every email sent to the holder of an existing account MUST include a link to the account
  deletion page. That link is an email sign-in link (III), so a recipient without an active
  session reaches the page signed in. This does not apply to the account-deleted confirmation
  (the account no longer exists) nor to emails whose recipient has no account (for example a
  reporter's contact address or a relay sender who is not a party).
- Deletion MUST require a signed-in session and exactly one confirmation click on the deletion
  page; it MUST be immediate. Opening the link alone MUST NOT delete anything.
- Deletion MUST remove, in one cascading operation, for a host or a traveller: the account and
  listing or profile, their contact requests (sent or received, pending or not), their stay
  records, the references they wrote, the references written about them and their
  recommendation count, blocks they created or that target them, their sessions and any
  outstanding magic links and email sign-in links. Only three things survive: the minimal proof
  of Principle V, the DeletionJournal entry (Data and Processor Constraints), and the moderation
  text described below.
- **Exception, moderation text**: the free text of reports and of moderator decision notes MUST
  be kept for 12 months after the moderator's decision, even if the account concerned is
  deleted, for the defence of legal claims and to keep banned users from returning (art.
  17(3)(e) GDPR; legitimate interest). Only the moderator sees it; it MUST NEVER be published;
  it MUST be purged automatically 12 months after the decision (VII). The structured links to
  the deleted account (identifier, pseudonym label) are removed at deletion.
  TODO(RETENTION_MODERATION) LAWYER: confirm the period.
- Anyone a reference is about MAY ask for its removal through the public report route (XI);
  the maintainer decides and gives written reasons.
- Deletion MUST be covered by an automated test that asserts no residual rows or files remain
  beyond the three survivors above.
- Withdrawing consent MUST be as easy as giving it (art. 7.3 GDPR).

**Rationale**: rights that require effort or goodwill to exercise are not real rights; the
confirmation click keeps a mail scanner from deleting someone's account by opening a link.

### VII. Retention Enforced by Code

- There is a single log type, "server/anti-abuse". It includes records of emails that could
  not be delivered after retries (no message content). Log entries MUST be deleted 30 days
  after creation.
- Contact requests, with their relayed messages, relay channel and reply tokens, MUST be
  deleted 6 months after the request is sent, whatever their state. After deletion the relay
  MUST NOT forward messages. TODO(RETENTION_REQUESTS) LAWYER: confirm that 6 months is
  proportionate before public launch.
- The requested stay MUST start no later than 5 months after the request is sent, so the
  relay channel stays open through the stay. The system MUST refuse later start dates
  server-side.
- A pending request MUST expire 7 days after creation if the host has not answered; expiry
  frees the traveller's pending slot (XIV) and notifies the traveller.
- A stay record MUST be deleted when its reference window closes: when both references are
  written, or 14 days after the first invitation to write (XV), whichever comes first.
- **Activity** is any sign-in, any use of a link from a platform email (opening it counts, even
  before signing in), and any action in a signed-in session. The system MUST store only the
  last-activity date per account: no activity history and no time of day.
- An account with no activity for 24 months MUST receive a warning email. If there is no
  activity within 30 days of that email, the account MUST be deleted with the full cascade of
  Principle VI. The email MUST state this period and the deletion date. Its links are email
  sign-in links and expire after 7 days like all others (III); after that the person signs in
  from the sign-in page with a new magic link, and that sign-in counts as activity, so the
  30-day period still works.
- DeletionJournal entries MUST be deleted 30 days after the account deletion they record.
- Reports and moderator decision notes MUST be deleted 12 months after the moderator's decision
  (VI exception). TODO(RETENTION_MODERATION).
- Minimal proof of consent and of rights requests MUST be deleted when the fixed period of
  Principle V ends. TODO(RETENTION_PROOF).
- All of the above MUST be run by a scheduled job. An automated test MUST prove, for each
  rule, that records past the limit are deleted or expired and that newer records are kept.
- Retention MUST NOT depend on manual action. Backups MUST NOT extend retention beyond what is
  documented in the privacy notice (see Backups and DeletionJournal in Data and Processor
  Constraints).
- TODO(RETENTION_OTHER) LAWYER: retention for active accounts and listings, references and
  blocks is not yet fixed.

**Rationale**: a retention period that is only written in a policy is not enforced. Counting
every kind of use as activity avoids deleting accounts of people who act only from emails.

### VIII. No Tracking

- No analytics, tracking pixels, fingerprinting, social widgets, third-party fonts or
  third-party embeds of any kind.
- All assets (fonts, scripts, styles, images, map tiles) MUST be served from our own origin.
  Map tiles MUST come from a small self-hosted tile set covering Spain and Italy.
- Operational statistics MUST be aggregate counts computed from our own database (listings,
  requests, reports, references). No per-person tracking, event streams or analytics tools.
  The last-activity date (VII) exists only for the inactivity rule and MUST NOT be used for
  statistics or profiling.
- Only strictly necessary cookies are allowed, and each one MUST be listed in the cookie
  notice. Because no non-essential cookies exist, no cookie banner is required; adding one is a
  sign this principle has been broken.

**Rationale**: every third-party request leaks a visitor's IP address and turns a non-profit
community into a data source for others.

### IX. EU Data Residency

- The database MUST be created in an EU jurisdiction.
- The email provider MUST be established in the EU.
- Other processors SHOULD be EU-based where an equivalent exists. Any US processor MUST be
  certified under the EU-US Data Privacy Framework and MUST have a signed DPA (art. 28 GDPR) on
  file before it receives personal data.
- A register of processors (name, purpose, location, transfer mechanism, DPA status) MUST be
  maintained and reflected in the privacy notice.

**Rationale**: keeping data in the EU minimises transfer risk and keeps the notice simple.

### X. Security Baseline

- MFA MUST be enabled on every provider account (hosting, database, email, domain, code
  hosting) and on the maintainer's personal email account that receives admin magic links.
- In v1 the admin area is reached by magic link only. Adding an authenticator app (TOTP, for
  example Microsoft Authenticator) as a second factor for the admin area is a v2 requirement.
  Until then, this is an accepted risk (see Accepted Risks).
- The source repository is public on GitHub. Secrets, personal data and production data
  (including database dumps, backups, exports and real log extracts) MUST NEVER be committed,
  in any file or in the history. Secrets MUST be supplied through environment variables. If a
  secret is ever committed, it MUST be revoked and replaced, not only removed.
- No real personal data MAY appear in the repository, tests, fixtures, seeds, screenshots or
  logs committed to version control. Test data MUST be synthetic.
- No signed action links or single-use action tokens exist. The only link tokens are: magic
  links, email sign-in links (III), relay reply tokens and unsubscribe links. Each MUST be
  unguessable and verified server-side. Magic links and email sign-in links MUST be
  single-use, MUST expire (about 15 minutes and 7 days respectively) and MUST sign in only the
  account they were issued for. A session created from an email sign-in link MUST NEVER carry
  moderator rights (III). An unsubscribe link MUST change nothing but the notification-email
  opt-out.

**Rationale**: a breach of hosts' data could expose people's homes; the baseline is cheap and
non-negotiable. A public repository makes any committed secret or record public at once.

### XI. Human Moderation with Reasons

- The maintainer is the only moderator.
- Every host listing MUST be approved by a person before it is published.
- In v1 references are not moderated before publication: they are published automatically
  when revealed (XV). Anyone MAY report a reference through the public report route, and the
  maintainer MAY remove it with a written reason. Moderation of references before publication
  is deferred to v2.
- The moderator MUST receive an email notification for every new pending listing and every
  new report. These emails contain plain links, never email sign-in links (III).
- When the moderator removes a listing, its pending requests MUST be declined automatically
  and the travellers notified by email.
- Every rejection and every removal MUST carry a written statement of reasons that is
  communicated to the affected person (EU Digital Services Act).
- A public route MUST exist, without registration, to report content or a user.
- A single point of contact (the project email address) MUST be published for users and
  authorities, as required by the EU Digital Services Act. TODO(CONTROLLER_IDENTITY).
- The admin panel and the statistics panel are moderator-only and subject to Principles VIII
  and X.

**Rationale**: decisions that affect people need a human and an explanation; it also supports
the right to contest decisions.

### XII. Adults Only

- The service is for people aged 18 or over.
- Hosts and travellers MUST declare they are 18 or over with a required, unticked checkbox at
  signup; signup MUST NOT complete without it.
- The 18+ rule MUST be written into the community rules.

**Rationale**: staying overnight at a stranger's home is not appropriate for minors, and it
avoids the specific rules for children's consent (art. 8 GDPR).

### XIII. Small Surface

- Pages MUST be server-rendered plain HTML. A single-page JavaScript application is not
  allowed.
- Core flows (browse listings, sign up and sign in, send and answer a request, write a
  reference, block, delete data, unsubscribe, read notices, report) MUST work with JavaScript
  disabled. JavaScript MAY be used only as progressive enhancement, served from our own origin.
- Without JavaScript, the map MUST be replaced by a list of cities with listings.
- New dependencies MUST be justified by a need that cannot reasonably be met without them.

**Rationale**: less code and fewer dependencies mean fewer vulnerabilities, fewer processors
and a site that works on a phone at a petrol station with bad signal.

### XIV. Host Control

- A host MUST be able to accept or decline a request with one click on the request page,
  reached from the request email (III) or from their account page.
- A host MUST be able to block a user; a blocked user MUST NOT be able to send requests to,
  or write new references about, that host.
- A host's own rules and offer (Principle II) MUST be shown on the listing before a traveller
  sends a request.
- A traveller MUST NOT have more than 3 pending requests at a time; the system MUST enforce
  this server-side.

**Rationale**: hosts carry the risk of opening their homes; they need simple, fast controls
and protection against mass requests.

### XV. Two-Way References Without Scores

- After a stay, the host and the traveller MAY each write one written reference about the
  other, plus an answer to "Would you recommend this person? yes/no".
- Each party MUST be invited by email. The invitation link is an email sign-in link (III) to
  the reference page; the reference MUST be written in a signed-in session and submitted with
  one confirmation click. Each party MAY submit only one reference per stay; a second
  submission MUST be refused.
- Both references MUST be revealed at the same time: when both have been written, or 14 days
  after the first invitation to write, whichever comes first. Neither side MAY see the other's
  reference before that.
- References are published automatically when revealed. They can be reported and removed
  under Principle XI.
- References can be written only for a stay record (Principle II), never for a contact
  request alone.
- No star ratings, numeric scores or rankings. The only number shown is how many people
  recommend the person.

**Rationale**: simultaneous reveal avoids retaliation; dropping scores keeps references
human and avoids reducing people to a number.

## Data and Processor Constraints

- **Data inventory**: every feature spec MUST list the personal data it stores, the legal basis
  from Principle IV, the retention period and who can see it. Data not in the inventory MUST
  NOT be stored.
- **Controller**: the data controller is the maintainer as a natural person, reachable at a
  project email address on the project domain. TODO(CONTROLLER_IDENTITY): pending until the
  domain exists.
- **Languages**: all user-facing legal text (privacy notice, cookie notice, terms, community
  rules, consent wording, deletion confirmations) MUST exist in Spanish, Italian and English.
- **Geography**: the service targets Spain and Italy. Nothing in the product MAY imply
  operation outside the EU without an amendment reviewing Principle IX.
- **Processors**: no new processor MAY receive personal data until it is added to the
  processor register and satisfies Principle IX.
- **Backups**: backups MUST rotate out within 30 days and MUST NEVER be restored selectively.
  The privacy notice MUST say so.
- **DeletionJournal**: every account MUST have a random identifier that is not derived from
  its email or pseudonym. When an account is deleted (by the person, by the moderator or by
  the inactivity rule), the system MUST write a DeletionJournal entry holding only that random
  identifier and the deletion date needed to purge it after 30 days (VII): no email,
  pseudonym or other data. After any backup restore, and before the site serves traffic, the
  system MUST delete with the full cascade (VI) every account whose identifier is in the
  journal, then run the retention job (VII), so a restored backup cannot bring deleted data
  back.
- **Public repository**: the source code is published on GitHub. GitHub MUST receive no
  personal data of users, so it is not a processor of user data; anything that would change
  this requires an amendment reviewing Principle IX (see also Principle X).

## Accepted Risks

- **Admin area without a second factor (v1 only)**: the admin area uses the magic link
  requested on the sign-in page only (never an email sign-in link), so control of the
  maintainer's email account gives admin access. Mitigation: the
  maintainer's email account MUST have MFA (Principle X). Time limit: this risk is accepted
  for v1 only; TOTP for the admin area MUST ship in v2. Any further extension requires an
  amendment.
- **No backup outside the hosting provider (v1, while not public)**: backups exist only at the
  hosting provider, so losing the provider account or a provider-wide failure can lose all
  data. Accepted while the site is not open to the public and holds synthetic or test data.
  Time limit: before the public launch an encrypted backup stored outside the hosting
  provider MUST be in place (Launch Constraints). That backup's storage provider MUST be in
  the processor register and satisfy Principle IX, and it MUST follow the Backups and
  DeletionJournal rules.

## Launch Constraints

- **Founding hosts first**: the service MUST start with a "founding hosts" phase. There are
  no invitation codes: hosts sign up with their email through the magic link, and every
  listing still needs human approval before publication (XI).
- **Traveller switch**: an admin switch MUST keep traveller registration closed until the
  maintainer opens it. Target for opening: at least 20 approved hosts.
- **Limited regions**: launch MUST cover a small number of regions, not the whole of Spain
  and Italy. Opening a new region is an operational decision recorded in the project docs.
- **Legal review before going public**: the MVP MAY be built and tested without a lawyer,
  using synthetic data only (Principle X) and without being open to the public. Before the
  site is opened to the public (that is, before it accepts any public registration; host
  signup is public from the first day), a lawyer MUST review the privacy notice, terms,
  community rules, liability for stays, the open legal bases (Principle IV TODOs) and the
  open retention periods, including the 6-month retention of contact requests (Principles V
  and VII TODOs). TODO(LEGAL_REVIEW).
- **Off-provider backup before going public**: before the site is opened to the public, an
  encrypted backup outside the hosting provider MUST be in place and a restore, including the
  DeletionJournal replay, MUST have been tested (Accepted Risks).

## Development Workflow and Quality Gates

- Every plan MUST pass a Constitution Check against all fifteen principles and the Launch
  Constraints before design and again after design. Violations MUST be removed, not
  justified, unless an amendment is adopted.
- The following automated tests are mandatory and MUST pass before any release:
  - retention job deletes server/anti-abuse logs older than 30 days and contact requests
    (with relay tokens) older than 6 months, and expires pending requests after 7 days (VII);
  - a request whose stay starts more than 5 months after it is sent is rejected (VII);
  - self-service deletion requires a signed-in session and one confirmation, and cascades
    completely for hosts and travellers, leaving only the three survivors of VI (VI);
  - report text and moderator decision notes survive account deletion, are visible only to
    the moderator, and are purged 12 months after the decision (VI, VII);
  - public pages and responses never contain anyone's email, phone or exact address (II);
  - no page references a third-party origin (VIII);
  - core flows work without JavaScript, and the city list replaces the map (XIII);
  - magic links are single-use and rejected after expiry; no password is stored (III);
  - email sign-in links are single-use, rejected after 7 days and sign in only the recipient
    account (III, X);
  - a session created from an email sign-in link never has moderator rights, and emails to
    the moderator contain no sign-in links (III, X);
  - opening every type of email link without a session changes nothing except a session for
    the recipient, the link marked as used, the last-activity date and, for the unsubscribe
    link only, the notification-email opt-out; no action happens without the confirmation
    click (III);
  - the unsubscribe link works without signing in (III);
  - a fourth pending request from the same traveller is rejected (XIV);
  - neither reference is visible before both are written or 14 days have passed, both are
    published automatically at reveal, and a second reference by the same party for the same
    stay is refused (XV);
  - a stay record is created when a request is accepted and deleted when the reference
    window closes (II, VII);
  - deletion removes references about the person and their recommendation count (VI);
  - each kind of activity (sign-in, opening an email link, action in a session) updates the
    last-activity date, which is stored as a date only; inactive accounts get a warning at 24
    months and are deleted if there is no activity within 30 days; a magic-link sign-in after
    the warning's links have expired still cancels the deletion (VII);
  - deletion writes a DeletionJournal entry with only the random identifier and date; entries
    older than 30 days are purged; after a simulated restore, journalled accounts are deleted
    before the site serves traffic (Data and Processor Constraints);
  - traveller signup is rejected while the traveller switch is closed (III);
  - a request for fewer than 1 or more than 5 people, or for more people than the listing's
    maximum, is rejected (II).
- A secret and personal-data scan of the repository MUST pass before every push to the public
  repository (X).
- Code review MUST check for new fields, new cookies, new third-party requests, new
  processors and new link types; each one triggers the relevant principle.
- Changes to legal text MUST bump the notice version recorded with consent (V).

## Governance

- This constitution supersedes all other project practices, specs and plans. Where a spec or
  plan conflicts with it, the constitution wins.
- **Amendments**: proposed in writing, with the reason, the affected principles, the impact on
  the privacy notice and any migration needed for existing data. Amendments that change what
  data is collected, the legal bases or the processors MUST also update the privacy notice
  before the change ships.
- **Versioning**: semantic versioning. MAJOR for removing or redefining a principle; MINOR for
  adding a principle or section or materially expanding guidance; PATCH for clarifications and
  wording.
- **Compliance review**: every spec, plan and code review MUST verify compliance. The full
  constitution, processor register and privacy notice MUST be reviewed at least once a year.

**Version**: 5.0.1 | **Ratified**: 2026-12-28 | **Last Amended**: 2026-12-29
