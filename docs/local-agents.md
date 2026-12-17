# The local model log

Verdaphi reads every `*.jsonl` file in the local model's log folder, `Documents\Claude Archive\Local model log` by default.
Each line is one JSON object. Lines that don't parse are counted and skipped, never fatal. Times are ISO 8601 with a
time zone (UTC with `Z` is simplest). Paths are full Windows paths.

## A job line

Written by the local agent when a job finishes.

| Field | Needed | What it is |
|---|---|---|
| `type` | yes | `"job"` |
| `id` | yes | Unique id for the job, for example `20261205-151205-7f30bd` |
| `time` | yes | When the job finished |
| `model` | no | The model's name as you want it shown |
| `job` | no | The kind of job: `summarize`, `extract`, `sort`... |
| `inputs` | no | The files it read: `[{"path": ..., "sha256": ..., "bytes": ...}]` |
| `answer` | no | Full path of the file it wrote its answer to |
| `answer_sha256` | no | The answer's SHA-256 |
| `task`, `seconds`, `tokens_in`, `tokens_out`, `thinking`, `finish`, `gpu` | no | Kept in the log; not drawn on the map yet |

## A check line

Written when Claude has read the answer.

| Field | Needed | What it is |
|---|---|---|
| `type` | yes | `"check"` |
| `job` | yes | The job's `id` |
| `time` | yes | When Claude checked it |
| `result` | yes | `passed`, `fixed` or `rejected` |
| `note` | no | One line on why, shown in the story |
| `session` | no | The Claude Code session that checked it. Without it, Verdaphi picks the session that touched the answer or its inputs closest in time, within two hours |

A job checked twice keeps its newest check.

## Learning lines

A local model that learns from Claude's corrections writes three more kinds of line. Each names the kind of job it is
about in `job_type`. `local.py` writes all three; another agent can leave them out.

| Field | Needed | What it is |
|---|---|---|
| `type` | yes | `"rules"` when a kind of job's rules changed, `"lesson"` when Claude read a correction and kept the rules as they were, `"eval"` when the rules were tested |
| `job_type` | yes | The kind of job: `summarize`, `extract`... |
| `time` | yes | When it happened |
| `status` | no | For `rules`: `adopted`, or `refused` when the new rules made a case that passed before fail |
| `rules_version` | no | The version number of the rules (a whole number) |
| `file` | no | Full path of that version's file. Every version is kept as its own file, so it gets its own place on the map |
| `from_jobs` | no | The ids of the corrected answers that taught it. Each gets a link to the rules file |
| `reason` | no | One line on what changed and why, shown in the story |
| `eval` | no | For `rules`: the test run behind the decision, `{"passed": 4, "total": 4, "before": 3}`, or `{"skipped": "why"}` |
| `passed`, `total` | yes for `eval` | How many test cases passed, out of how many |

```json
{"type": "rules", "job_type": "extract", "time": "2026-12-05T15:20:00Z", "status": "adopted", "rules_version": 2,
 "file": "C:\\Users\\you\\Documents\\Claude Archive\\Local model log\\rules\\extract\\versions\\v0002 2026-12-05 152000.md",
 "from_jobs": ["20261205-151205-7f30bd"], "reason": "Hours come from the file row by row", "eval": {"passed": 3, "total": 3, "before": 2}}
{"type": "eval", "job_type": "extract", "time": "2026-12-11T14:00:00Z", "rules_version": 2, "passed": 3, "total": 3}
```

## On the map

- Each input gets a **Local model** step pointing to the answer.
- The answer becomes a file of its own (if Claude never touched it), placed next to the first file it read, with a
  **Local model** step listing what it read.
- The check is a **Checked by Claude** or **Claude threw it out** step on the answer, tied to its Claude session.
- An answer with no check yet says so under "What the records don't show".
- Each rules version is a file with a **Rules learned a lesson** step (or **Rules change refused**), and a **Rules
  tested** step for each later test run. A pale gold link runs from every corrected answer to the rules it taught.
- **Local model learning**, at the foot of the left panel, opens a card for each kind of job: Claude's checks week by
  week (passed as written, fixed, redone) and the rules versions, each with what it learned and how it tested.
  Tap a version to go to its file on the map.
