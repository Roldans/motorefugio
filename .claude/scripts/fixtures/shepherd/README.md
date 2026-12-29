# Shepherd fixtures

Synthetic tails of a child agent return. The agent that was spawned is `planner`. The expected trailer is the heading
`## Agent report` followed by one line of three fields: agent, status, summary. A missing first-line announcement is never
a defect. The oracle below was worked out by hand.

| File | What it holds | Defects | Exit of `check --agent planner` |
|---|---|---|---|
| `good.txt` | one trailer, last block, name and status right | none | 0 |
| `no_trailer.txt` | prose only, no heading | no-trailer | 6 |
| `not_last.txt` | a good trailer followed by more prose | trailer-not-last | 6 |
| `bad_status.txt` | status is `finished` | bad-status | 6 |
| `wrong_name.txt` | the agent field says `implementer` | name-mismatch | 6 |

The tests build the remaining defects in memory from `good.txt`: two headings (multiple-trailers), a line with two
fields (bad-line), a summary of 301 characters (summary-too-long).

Steering with `--max 2`: cycles 1 and 2 respawn, cycle 3 stops, cycle 0 is bad input (exit 2).
