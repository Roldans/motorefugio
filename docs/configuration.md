# Configuration

Settings are read from `appsettings*.json`, environment variables (a `:` in a key becomes `__`), .NET user secrets
(Development only) and the command line. Secrets live only in user secrets or environment variables; never write
them to a file in the repository. Validation messages name the key and never print its value.

| Key | Environment variable | Type | Default | Allowed values | Required | Secret | Notes |
|---|---|---|---|---|---|---|---|
| `ConnectionStrings:Main` | `ConnectionStrings__Main` | string | none | PostgreSQL connection string | Production start; `check-config` everywhere | yes | Use user secrets locally and `pgpass.conf`. |
| `Security:AbuseKey` | `Security__AbuseKey` | string | none | at least 32 characters | Production start; `check-config` everywhere | yes | Key for the HMAC that hashes abuse-log keys. |
| `Email:Sink` | `Email__Sink` | enum | `File` in Development | `File`, `Console`, `InMemory` (case-insensitive) | Outside Development | no | `File` writes `.eml` files under `.mail/`. Any other value is refused. |
| `Email:OutboxDirectory` | `Email__OutboxDirectory` | string | `.mail/outbox` | path; relative paths resolve against the content root | no | no | Where the `File` sink writes its `.eml` files. Keep it inside the gitignored `.mail/`. |
| `Email:FromAddress` | `Email__FromAddress` | string | `no-reply@example.invalid` | one email address | no | no | The From address. Placeholder until the sending domain is decided. |
| `Email:ContactAddress` | `Email__ContactAddress` | string | none | one email address, for example `contact@example.invalid` | when an email is rendered | no | Project contact shown in every email footer. Not checked at startup. |
| `Email:PublicBaseUrl` | `Email__PublicBaseUrl` | string | none | absolute URL without a path, for example `http://localhost:5000` in Development | when an email is rendered | no | Base of the links in emails, such as the privacy notice. Not checked at startup. |
| `Jobs:Enabled` | `Jobs__Enabled` | bool | `true` | `true`, `false` | no | no | Switches the in-process background jobs. |
| `Jobs:RetentionMinutes` | `Jobs__RetentionMinutes` | int | `60` | 1 or more | no | no | Interval of the retention job. |
| `Jobs:RelaySeconds` | `Jobs__RelaySeconds` | int | `60` | 1 or more | no | no | Interval of the mail relay job. |
| `Clock:OffsetDays` | `Clock__OffsetDays` | int | `0` | any integer in Development; `0` elsewhere | no | no | Shifts "now" for manual testing; refused outside Development. |
| `Retention:ProofDays` | `Retention__ProofDays` | int | none (see below) | 1 or more | Production | no | Days the consent proof is kept. |
| `RateLimiting:SignInPerIpPermits` | `RateLimiting__SignInPerIpPermits` | int | `10` | 1 or more | no | no | Sign-in POSTs allowed per IP address in one window. GET requests are never limited. |
| `RateLimiting:ReportPerIpPermits` | `RateLimiting__ReportPerIpPermits` | int | `10` | 1 or more | no | no | Report POSTs allowed per IP address in one window. |
| `RateLimiting:WindowSeconds` | `RateLimiting__WindowSeconds` | int | `60` | 1 or more | no | no | Length of the per-IP window, in seconds. |
| `RateLimiting:SignInPerEmailPermits` | `RateLimiting__SignInPerEmailPermits` | int | `5` | 1 or more | no | no | Sign-in requests allowed per email in one email window; the count uses the abuse log (hashed keys only). Past the limit no email is sent and the page looks the same. |
| `RateLimiting:SignInPerEmailWindowMinutes` | `RateLimiting__SignInPerEmailWindowMinutes` | int | `60` | 1 or more | no | no | Length of the per-email window, in minutes. |

## Retention:ProofDays

`Retention:ProofDays` has no default on purpose. The retention period is a pending legal decision
(`TODO(RETENTION_PROOF)`); the app must not launch in Production until it is set. Do not put a value in a committed
`appsettings*.json` file.

## Refusals

- **Production start**: the web host validates the options at startup and fails while `Retention:ProofDays` is unset
  (and when `ConnectionStrings:Main`, `Security:AbuseKey` or `Email:Sink` is missing or invalid).
  `ConnectionStrings:Main` and `Security:AbuseKey` are required at startup only in Production (a key that is set is refused if shorter
  than 32 characters, in any environment), and `Email:Sink` is required in every environment
  except Development. A value that is not a valid integer or boolean is refused by name in every environment.
  Any `RateLimiting:*` value below 1 also refuses startup.
- **`check-config`** (`dotnet MotoRefugio.Web.dll check-config`) exits 1, with key names only on stderr, when
  `Retention:ProofDays` is unset in Production, `Clock:OffsetDays` is non-zero outside Development, `Email:Sink` is
  not `File`, `Console` or `InMemory`, a required setting is missing, or a numeric setting is out of range. It exits 0
  and prints `Configuration OK` otherwise. It does not connect to the database.
  It reads `appsettings*.json`, user secrets (Development) and environment variables only; a command-line
  `--Key=value` override after the verb is rejected with a usage error (exit 64), so use `Section__Key` environment
  variables instead.
  The remaining `check-config` checks in the jobs contract (SMTP allowlist, `Site:Private`, template origins) arrive
  with the tasks that introduce those features.

**Logging.** The sign-in link token travels in the request path (`/s/{token}`), so the code raises the
`Microsoft.AspNetCore.Hosting.Diagnostics` category (the "Request starting" line that prints the path) to Warning.
This is fixed in code and has no setting; do not lower it in `Logging:LogLevel` for production.

Command-line verbs and exit codes: see [contracts/jobs.md](../specs/001-host-network-v1/contracts/jobs.md). Exit
codes: 0 success, 1 invalid configuration, 2 unknown verb, 3 verb not implemented yet, 64 usage error.
