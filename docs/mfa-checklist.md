# MFA checklist

Principle X (security and privacy by design) requires multi-factor authentication on the accounts that can change or recover the project. While the project is local-only, that is exactly two accounts:

- [ ] The maintainer's GitHub account has MFA enabled (passkey or authenticator app; keep the recovery codes offline).
- [ ] The maintainer's mailbox has MFA enabled (it can reset the GitHub password).

Other providers (hosting, database, DNS, email relay) are added to this list at public launch, when they exist.
