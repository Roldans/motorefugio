# Economy fixture (hand-checked oracle)

Synthetic data only. Run:

    report --since 2026-03-01T00:00:00Z --repo-path /work/demo-repo --root <tmp> --pricing-file pricing.json

Layout under `<tmp>`: `proj-a/s-main.jsonl` (main.jsonl), `proj-a/s-main/subagents/agent-1.jsonl` (agent-1.jsonl),
`proj-b/other.jsonl` (other.jsonl, a different working directory, excluded by default).

Prices (USD per million tokens, input / output / cache_write / cache_read):
claude-opus-x 10 / 50 / 12.5 / 1; claude-sonnet-x 2 / 10 / 2.5 / 0.2; claude-haiku-x has no price.
Cost of a message = tokens x price / 1,000,000, so tokens x price is in micro-USD.

Messages (tokens in / out / cache_write / cache_read), skill and issue as attributed:

| id | time (UTC) | model | tokens | micro-USD | skill | issue |
|---|---|---|---|---|---|---|
| m1 | 03-01 10:00:10 | opus-x | 1000 / 200 / 0 / 0 | 10000 + 10000 = 20000 | captain | #12 |
| m2 | 03-01 10:01:00 | opus-x | 0 / 100 / 400 / 2000 | 5000 + 5000 + 2000 = 12000 | captain | #12 |
| m3 | 03-01 10:02:00 and 10:02:01 | sonnet-x | 5000 / 1000 / 0 / 10000 (output 400, then 1000: keep the max) | 10000 + 10000 + 2000 = 22000 | dev-flow | #12 |
| s1 | 03-01 10:03:00 (subagent) | sonnet-x | 4000 / 500 / 0 / 0 | 8000 + 5000 = 13000 | dev-flow | #12 |
| m4 | 03-02 09:00:00 | sonnet-x | 2000 / 500 / 0 / 0 | 4000 + 5000 = 9000 | dev-flow | (none) |
| m10 | 03-02 10:00:00 | haiku-x | 300 / 100 / 0 / 0 | unpriced | demo-skill | (none) |
| m5 | 03-02 23:59:59 | opus-x | 100 / 0 / 0 / 0 | 1000 | retrospective | (none) |
| m6 | 03-03 00:00:00 | opus-x | 100 / 0 / 0 / 0 | 1000 | retrospective | (none) |

Signals: a captain command opens the file; m2 reads the dev-flow skill file (applies to messages after m2); m4 calls
the Skill tool for demo-skill (applies after m4); a retrospective command precedes m5. The subagent s1 inherits the
parent's skill and branch at its first timestamp. m4 onward sit on the protected branch main, so they carry no issue.

Excluded rows in main.jsonl: one record before the window (999999 input tokens), one synthetic zero record, one
non-JSON line, and one assistant record with no usage that reads a private-looking path.

Oracle:

| dimension | value | input | output | cache_write | cache_read | usd | usd_priced |
|---|---|---|---|---|---|---|---|
| model | claude-opus-x | 1200 | 300 | 400 | 2000 | 0.034 | 0.034 |
| model | claude-sonnet-x | 11000 | 2000 | 0 | 10000 | 0.044 | 0.044 |
| model | claude-haiku-x | 300 | 100 | 0 | 0 | null | 0 |
| day | 2026-03-01 | | | | | 0.067 | 0.067 |
| day | 2026-03-02 | | | | | null | 0.01 |
| day | 2026-03-03 | | | | | 0.001 | 0.001 |
| skill | captain | | | | | 0.032 | 0.032 |
| skill | dev-flow | | | | | 0.044 | 0.044 |
| skill | demo-skill | | | | | null | 0 |
| skill | retrospective | | | | | 0.002 | 0.002 |
| issue | #12 | | | | | 0.067 | 0.067 |
| issue | (none) | | | | | null | 0.011 |
| total | | 12500 | 2400 | 400 | 12000 | null | 0.078 |

Counts: 2 sessions (main and agent-1), 8 messages. Each dimension's usd_priced sums to 0.078.
unpriced is claude-haiku-x, with one alert. Attribution counts: skill on 8 of 8 messages, issue on 4 of 8.
With `--until 2026-03-03T00:00:00Z` m6 drops out and the priced total is 0.077.
