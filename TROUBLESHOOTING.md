# Troubleshooting

Diagnostic walkthroughs for each `FAILED_AT_*` halt path in the
orchestrator pipeline. Each section tells you what to inspect, where the
files are, and what to do next. For the operational runbook see
`OPERATIONS.md`; for the system design see `docs/architecture-history/
architecture-plan.md` §12 (orchestration) and §14 (phases).

---

## Common diagnostics

Regardless of which stage failed, start here:

1. **Find the run's checkpoint directory:**
   ```
   $MPC_CHECKPOINT_DIR/<run_id>/
   ```
   Default: `.orchestrator/checkpoints/<run_id>/`.

2. **List what's on disk:**
   ```bash
   ls -la "$MPC_CHECKPOINT_DIR/<run_id>/"
   ```
   Which files exist tells you how far the run got (see `OPERATIONS.md`
   §2 for the full matrix).

3. **Check the structured logs.** If you wrapped runners with
   `make_logged_runner`, look for `agent.error` events at level
   `ERROR` in the `model_project_constructor.orchestrator` logger. The
   `context` dict includes `error_type` (the exception's class name) and
   `duration_ms`. It does not include what the exception said: that text
   can carry a host's reply or a token, so it is never logged (see
   `OPERATIONS.md` §3.1). A failed data stage is not an `agent.error`: the
   Data Agent returns a report, so the runner logs `agent.end` at `INFO` with
   `status=EXECUTION_FAILED`, and the class is in `DataReport.json`'s `summary`
   (§FAILED_AT_DATA). For the text, see the traceback the caller's
   own error handler prints (an intake or data crash that escapes its
   agent reaches it), or, for a failure an agent reported itself (a
   `FAILED_AT_*` status), the `failure_reason` it saved. A website-stage
   `unexpected_error:` keeps neither: see that entry above. Nor does the
   scripted intake's `interview_aborted:` (see `FAILED_AT_INTAKE`):
   `scripts/run_pipeline.py` catches the exception and saves its class
   only. Nor does the data stage's `graph crashed:` or `report assembly failed:`
   (see `FAILED_AT_DATA`): `DataAgent.run` catches an exception from inside its
   graph, or from building its report, and saves its class only, so no traceback
   reaches the caller.

4. **Check metrics.** If you used `MetricsRegistry`, call
   `registry.snapshot()` to see the status distribution and per-agent
   latency at a glance.

---

## FAILED_AT_INTAKE

**What happened:** The Intake Agent returned an `IntakeReport` with
`status != "COMPLETE"` (usually `DRAFT_INCOMPLETE`).

**Checkpoint state:** Only `IntakeReport.json` is present.

**What to inspect:**

```python
from pathlib import Path
from model_project_constructor.orchestrator import CheckpointStore

store = CheckpointStore(Path("<checkpoint_dir>"))
intake = store.load_payload("<run_id>", "IntakeReport")
print(intake.status)          # e.g. "DRAFT_INCOMPLETE"
print(intake.missing_fields)  # list of fields the stakeholder didn't provide
```

**Root causes:**
- The stakeholder didn't answer enough questions (the agent hit its
  20-question cap before converging on all 4 required sections).
- The fixture used in a scripted run was incomplete or missing fields.

**Resolution:**
- If live: run a new intake interview with the stakeholder, focusing on
  the `missing_fields`. Feed the completed report back into the pipeline
  as a new run.
- If fixture: fix the fixture file and re-run.

**`interview_aborted: <ExceptionClass>` in `missing_fields` (a scripted `--llm both`
run).** An exception stopped the interview, and `scripts/run_pipeline.py` saved its class
and nothing it said, because a model client or a gateway can quote the request headers, and
so the API key, in a message. `RuntimeError` is the scripted driver stopping itself: the
fixture ran out of interview answers or of review responses (add `qa_pairs`), it met an
interrupt of a kind it does not know, or the graph exceeded its turn cap. `IntakeLLMError`
is a model reply the client could not use. An `anthropic` class names the HTTP status or the
connection (`BadRequestError` is any 400, `AuthenticationError` a rejected key,
`RateLimitError`, `APIConnectionError`). The message is recorded nowhere; to read it, call
`IntakeAgent.run_scripted` yourself with the same fixture, which lets the exception reach you.

**An API key leaked by an intake run before Session 278.** A gateway or proxy that sends the
request headers back in an error reply put the key into the exception's message, and the
script copied that into `missing_fields[0]` (`interview_aborted: BadRequestError: Error code:
400 - {... x-api-key: sk-ant-...}`): printed in the `Failure:` line and saved in
`<checkpoint_dir>/<run_id>/IntakeReport.json`. Since Session 278 only the class is. Nothing
rewrites the files already on disk. To find an old leak, search for the first characters of
your key (`sk-ant-` for an Anthropic key; use your own prefix if it has another format):

```bash
grep -rlF 'sk-ant-' <checkpoint dir> <saved CI logs>
```

Rotate a key that turns up, then delete or redact those files and logs. (The same search
finds a `DataReport.json` saved before Session 279 when the data stage's model call failed:
it recorded the message too. Since Session 279 it names the class only; see
§FAILED_AT_DATA. A baseline-query failure from before Session 279 left the report `COMPLETE`,
so the pipeline went on to the website stage and the message, and a key in it, was written into
the generated project: also search that project's `reports/data_report.json` and
`analysis/06_implementation_plan.qmd`, and its history if it was pushed, where deleting a local
file removes nothing. Do not `--resume` such a run from its saved report.)

---

## FAILED_AT_DATA

**What happened:** The Data Agent returned a `DataReport` with
`status != "COMPLETE"` (e.g. `EXECUTION_FAILED`, `INCOMPLETE_REQUEST`).

**Checkpoint state:** `IntakeReport.json`, `DataRequest.json`, and
`DataReport.json` are present. `RepoTarget.json` is NOT written
(the pipeline halts before the website stage).

**What to inspect:**

```python
store = CheckpointStore(Path("<checkpoint_dir>"))
request = store.load_payload("<run_id>", "DataRequest")
report  = store.load_payload("<run_id>", "DataReport")
print(report.status)
print(report.data_quality_concerns)
print(report.summary)
for q in report.primary_queries:
    print(q.name, q.status, q.sql)
```

**Root causes:**
- `EXECUTION_FAILED`: a SQL query failed against the database. Check
  `report.primary_queries` for individual query statuses and error
  messages. Common causes: table doesn't exist, column renamed, read-
  only credential lacks permission on a specific schema.
- `EXECUTION_FAILED` with `Data Agent run failed: graph crashed:
  <ExceptionClass>` in `report.summary` (and as the only
  `data_quality_concerns` entry): an exception escaped the agent's graph,
  usually a model call or a reply the client could not read. The report names
  the class and never the message, because an SDK error carries the gateway's
  reply and a gateway that quotes the request headers puts the API key in it.
  An `anthropic` class names the HTTP status or the connection
  (`BadRequestError` is any 400, `AuthenticationError` a rejected key,
  `RateLimitError`, `APIConnectionError`); `LLMParseError` is a reply or an
  `opencode` run the client could not use, and several different causes share
  that name (among them a reply of the wrong shape, since Session 321: a key the
  model left out, a null or a number where a list or a text belongs, an element
  that is not an object; a text holding a lone surrogate, since Session 325, which
  no report can be saved with; and the `opencode` version the client appends to
  two of its messages). `KeyError` and `TypeError` used to be such a reply; the shipped
  clients no longer raise them for one, so they now mean a custom `LLMClient` or
  a defect, and a `DataReport.json` saved before Session 321 may read `KeyError`
  for a reply with the wrong fields. `AttributeError`
  can be a 200 reply that is not a Messages API reply at all, such as a proxy's
  login page. This code records neither the message nor the node that raised
  (LangSmith tracing, if the environment turns it on, exports the message to its
  own endpoint). To read both, run the graph yourself, without the agent's handler,
  as shown below. A baseline query the client could not generate shows as
  `LLM baseline-query generation failed: <ExceptionClass>` in the baseline's
  `caveats` instead, and the report stays `COMPLETE`. A `DataReport.json` saved
  before Session 279 holds the message instead and may hold a key
  (§FAILED_AT_INTAKE shows how to search for one, and where else to look).
- `EXECUTION_FAILED` with `Data Agent run failed: report assembly failed:
  <ExceptionClass>` in `report.summary` (and as the only `data_quality_concerns`
  entry): the graph ran to its end and the report could not be built from what the
  model returned. With the shipped clients `ValidationError` is a reply whose
  `expected_row_count_order` is not one of `tens`, `hundreds`, `thousands` or
  `millions`, and `ValueError` is a number of quality-check groups different from the
  number of queries (they coerce every other field to text). A custom `LLMClient` can
  also give a `ValidationError` (a field of the wrong type), a `TypeError` or a
  `KeyError`. A pydantic message quotes the reply it refused, so the report names the
  class only, and so the cause is not in the report: read it as shown under **Reading
  a `report assembly failed:` message** below. Before Session 280 this raised out of `DataAgent.run` instead (measured
  through the script): exit 1 with a traceback on stderr that quoted the reply, no status
  line, and no `DataReport.json` in the checkpoint directory; a library caller got the
  same exception. The report does not say which step of the build failed, and neither
  does `graph crashed:` say which node.
- `INCOMPLETE_REQUEST`: the `DataRequest` built by the adapter was
  too ambiguous for the Data Agent. Check
  `request.target_description` and `request.required_features`.
- Database connectivity: the `db_url` or read-only credential was
  wrong or expired.
- A quality check is `ERROR` with `execution error: refused by the read-only gate
  (<RULE>): ...` in its `result_summary` (or the baseline snapshot is `FAILED` with
  `baseline SQL execution error: refused by the read-only gate ...` in its `caveats`):
  `ReadOnlyDB` allows exactly one `SELECT`, `WITH` or `VALUES` statement and refused
  this SQL before it ran. The rule code says which rule; the SQL itself is in the
  check's `check_sql`. The gate over-refuses on purpose, so a refusal is not proof the
  SQL is wrong: quote a column or alias that is spelled like a keyword (`set`, `do`,
  `use`, `load`, `call`, `refresh`, `copy` and about forty more), put a space after
  `--`, remove a second statement. The codes and their one-line reasons are the
  `_REASONS` table in `read_only_gate.py`.
- `cannot connect to ...` although the URL and credentials are right: `connect` also
  makes the connection read-only (`PRAGMA query_only` on SQLite, `SET SESSION
  CHARACTERISTICS AS TRANSACTION READ ONLY` on PostgreSQL, `SET SESSION TRANSACTION
  READ ONLY` on MySQL and MariaDB) and fails the connection if the database refuses or
  ignores that; the cause is on the same line.

**Reading a `graph crashed:` message.** Build the graph with the provider and model the
run used and invoke it without the agent's `try`; the exception reaches you with its
traceback, which names the node. Pass `ReadOnlyDB(url)` instead of `None` if the crash
came after the quality checks. The message can hold the API key: do not paste it.

```python
from model_project_constructor_data_agent.factory import make_llm_client
from model_project_constructor_data_agent.graph import build_graph

llm = make_llm_client("anthropic", model="<the run's --model>")
request = store.load_payload("<run_id>", "DataRequest")
build_graph(llm, None).invoke({"request": request, "sql_retry_count": 0, "db_executed": False})
```

**Reading a `report assembly failed:` message.** The graph succeeds in this case, so the
recipe above returns a state instead of raising. Keep it, assigned (a bare call in a REPL or
notebook echoes the state, which holds the model's reply), and build the report from it
yourself; the exception reaches you with its traceback. A `ValidationError` names the field
and quotes the model's reply, so do not paste it; a `ValueError` names the `zip` that found
the counts different. This calls the model again and it may answer differently: a call that
returns a report did not reproduce the failure. `_assemble_complete_report` is a private
function and may be renamed. (Run with a stand-in client in Session 280: `ValidationError ...
expected_row_count_order ... Input should be 'tens', 'hundreds', 'thousands' or 'millions'`.)

```python
from model_project_constructor_data_agent.agent import _assemble_complete_report

final_state = build_graph(llm, None).invoke(
    {"request": request, "sql_retry_count": 0, "db_executed": False}
)
_assemble_complete_report(request, final_state)
```

**Resolution:**
- Fix the upstream problem (database access, query logic, or the
  intake report's `target_definition`).
- Re-run with a fresh `run_id`. The intake stage is deterministic
  for fixtures, so you can stub it with the checkpoint:
  ```python
  intake = store.load_payload("<old_run_id>", "IntakeReport")
  result = run_pipeline(
      new_config,
      intake_runner=lambda: intake,
      data_runner=real_data_runner,
      website_runner=real_website_runner,
  )
  ```

---

## FAILED_AT_WEBSITE

**What happened:** The Website Agent returned a `RepoProjectResult`
with `status != "COMPLETE"` (usually `FAILED` or `PARTIAL`), or the
website stage raised an exception or was interrupted and the
orchestrator saved a `FAILED` result itself (a `failure_reason` that
begins `unexpected_error:` or `interrupted:`; see below).

**Checkpoint state:** All envelope files AND
`RepoProjectResult.result.json` are present. The terminal result is
persisted even on failure so you can inspect the partial project.

**What to inspect:**

```python
import json
from pathlib import Path

result_path = Path("<checkpoint_dir>/<run_id>/RepoProjectResult.result.json")
result = json.loads(result_path.read_text())
print(result["status"])
print(result["failure_reason"])
print(result["files_created"])     # partial list if PARTIAL
print(result["project_url"])       # may be set even on FAILED if the project was created
                                   # (always empty for the three reasons below)
```

**Root causes:**
- `FAILED`: the repo host rejected the commit or project creation.
  Common causes: expired token, namespace doesn't exist, name
  collision (project already exists), permission error.
- `PARTIAL`: the project was created but some files failed to commit
  (e.g. the governance tier required an artifact that hit a template
  error). Check `files_created` against the expected set.
- Timeout: the repo host was too slow. Check `duration_ms` in the
  `agent.end` or `agent.error` log event.

**`failure_reason: unexpected_error: <ClassName> (the website stage may already have created a project ...)`**
(since Session 275). The website stage raised something that is not a
repository-host error: a bug. (A reply that was not a JSON object, or lacked a
field the adapter reads, was the commonest cause until Session 285; it is now
the next entry. A project id or branch with a control character was on this list
until Session 281, and so were a control character in the commit reference GitHub hands back
and a lone surrogate in any id or commit reference an adapter sends back to the
host until Session 282, and JSON nested very deeply and a redirect the HTTP
library could not build until Session 283, and a GitHub `422` whose `errors`
field was a number or `true` until Session 284 (that one is now an ordinary
`repo_error: create_project failed ... 422 ...`, or, when the body says
"already exists" anywhere, a name conflict like any other; the host had
refused the request, so no project was made); see *A project address, id, branch
or commit id with terminal control codes* below. A successful reply nested more
than 64 levels deep is now `repo_error: ... invalid JSON body: the reply nests
more than 64 levels deep`, with `repo_error_retry_exhausted:` in place of
`repo_error:` at the commit steps; an error page that deep is shown cut, like
any other.)
The exit code is 1 and
the status `FAILED_AT_WEBSITE`, as for any other failure. **No traceback is
printed and none is saved**: the reason names the exception's class and nothing
it said, because the message can quote what the host sent. The project id, URL
and commit are empty because the stage cannot tell whether it got as far as
creating the project. **Treat the project as possibly existing**: look in the
target namespace for a project named after the target's `project_name_hint`
before you re-run. `--resume` refuses (exit 2, "Delete ... to retry the website
stage"); that refusal is what stops a second project being made. The
`agent.error` log event has the class and the duration, not the message
(Session 276: see `OPERATIONS.md` section 3.1), so the text of this
exception is recorded nowhere. To see it, run the website stage by itself
(`OPERATIONS.md` §4.1–§4.3) against a scratch namespace: that command does
not go through the pipeline and lets an unexpected exception reach the
command line as a traceback.

**`failure_reason: repo_error: create_project failed for '<name>': the reply has no usable "<field>" (the host answered with a success status, so a project may already exist on it)`**
(since Session 285; also `the reply is not a JSON object`, and `invalid JSON body: ...` for a reply that is not JSON or
is nested more than 64 levels deep, which said nothing about the project until the same session). The host answered
the request that creates a project with a success status, so it probably made one, and what it sent back cannot be
used. **Treat the project as possibly existing**, as for `unexpected_error` above: the project address and id are empty,
and `--resume` refuses. The adapter checks every value it reads from a success reply where it reads it: an address, a
sha and GitHub's `owner/name` must be a non-empty string, and an identifier a non-empty string or an integer that is not
`true` or `false`, so `null`, a number where text belongs, an empty string, an array and `NaN` are refused. The
message names the field (`id`, `web_url`, `full_name`, `html_url`, `login`, `object.sha`, `tree.sha`, `sha`) and holds nothing
the host wrote. A reply that cannot be read at a step that creates nothing says the same without the parenthesis:
GitLab's group lookup fails before anything exists on the host, and so does GitHub's owner lookup, which reads `login`
from `GET /user` for a personal-account run and nothing else; the steps of a commit fail as `repo_error_retry_exhausted: commit_files failed ...: the reply has no usable "sha"` after
three attempts, **with the project already created** (a wrong shape is retried like any failed commit, though a host
that sent it once will probably send it again; `BACKLOG.md`, *Smaller follow-ups from the wrong-shape fix*, point 5,
says what a retry of GitLab's commit may do). **Two limits.** The warning is for an unreadable *success* reply: a
`502`, `503` or `504` from a gateway, a connection that broke after the request left, and a `201` whose body was cut
off are plain creation failures that do not say a project may exist, although one may (`BACKLOG.md`, point 8). And
**the standalone website command exits 0 and prints `Status:  FAILED`** for this result, as it does for any failed
call (point 9): with `-o` the screen shows only `Wrote <file> (status=FAILED)`, and the words that say a project may
exist are in the JSON's `failure_reason`. That command has no `--resume` guard, so look for the project before running
it again.

**`failure_reason: interrupted: KeyboardInterrupt (...)`** (or `SystemExit`).
The run was stopped (Ctrl-C, or a `sys.exit`) while the website stage ran. The
result is saved and the interrupt is re-raised, so the process still ends as
you asked. The same advice applies: the project may exist. A kill the process
cannot catch (`kill -9`, the machine losing power) saves nothing, and `--resume`
then re-runs the stage; check the host first.

**A token leaked by a run before Session 273.** If the token had a trailing carriage
return, line feed, tab or space (or a NUL, vertical tab or form feed inside it), the HTTP
library refused the request and quoted the whole token in its message, and the agent
copied that into `failure_reason` as `repo_error: ... Illegal header value b'<the
token>'`. The website CLI printed that on stdout and wrote it to its `-o` file;
`scripts/run_pipeline.py` printed it in its `Failure:` line and saved it in
`<checkpoint_dir>/<run_id>/RepoProjectResult.result.json`. Since Session 273 such a token
is refused before any request and nothing is printed. To find an old leak:

```bash
grep -rl 'Illegal header value' <checkpoint dir> <your -o files> <saved CI logs>
```

`<checkpoint dir>` is the directory you gave `--checkpoint-dir` to `scripts/run_pipeline.py`
(if you gave none, `MPC_CHECKPOINT_DIR`, else `.orchestrator/checkpoints`; before Session 330
the script did not read `MPC_CHECKPOINT_DIR`, so search `.orchestrator/checkpoints` as well).
A `grep` warning such as `No such file or directory` means that place was not searched, and
it is not the same as "found nothing". Rotate any token that turns up, then delete or redact
those files and logs. (A token with a non-ASCII character was not quoted whole: the error
named the character and its position.)

**A token the repository host echoed back, in a run before Session 274.** A host, gateway
or proxy that sends the request headers back in an error reply (a debug gateway, an echoing
reverse proxy, a misconfigured firewall page) put the valid token into `failure_reason`, in the same three places: the website CLI's JSON
on stdout or in its `-o` file, the pipeline script's `Failure:` line, and
`<checkpoint_dir>/<run_id>/RepoProjectResult.result.json`. The same happened when the host's
reply was malformed and the HTTP library quoted it (`illegal header line:
bytearray(b'PRIVATE-TOKEN glpat-...')`). Since Session 274 every failure message that leaves
a repository adapter has the token replaced by `***`, control characters turned into spaces,
and a cut at 1,000 characters (`... [N more characters not shown]`). Nothing is written to
the old files again, and nothing rewrites the ones already on disk. To find an old leak,
search for the first characters of your token, which a checkpoint directory has no other
reason to hold (`glpat-`, `ghp_` and `github_pat_` are the usual prefixes; use the first
characters of your own token if it has another format):

```bash
grep -rlF 'glpat-' <checkpoint dir> <your -o files> <saved CI logs>
```

The party that echoed the headers already held the token, so the exposure is wherever the
output went: the terminal, CI logs, the checkpoint directory. Rotate a token that turns up,
then delete or redact those files and logs.

**What the removal does not cover.** It removes the access token where the host echoed it whole,
or re-encoded as JSON, a Python or `h11` quotation, HTML or a URL. A host that cut its echo short,
put characters inside the token or escaped only some of them can still show part of it: if a
`failure_reason` shows a run of characters from your token, rotate it. A password written into
the host URL (`https://user:password@host`) is a second credential and is not removed; it is also
printed by `scripts/run_pipeline.py` (see `BACKLOG.md`).

**A project address, id, branch or commit id with terminal control codes, in a run before
Session 281.** A host that put an escape sequence (one that sets the window title, one that
clears the screen) in the project address or commit id of a *successful* reply had it printed
raw by the website command's `Project:` and `Commit:` lines and by the pipeline script's
`Project:` line, and saved in `<checkpoint_dir>/<run_id>/RepoProjectResult.result.json`, which
`--resume` printed again. JSON escapes most control characters but not DEL or the C1 controls,
so a `cat` of an old result file can still deliver those. An id or branch with a control
character (other than a C1 one, which is percent-encoded) made the website command end in a
traceback (`InvalidURL`), after the project already existed. Since Session 281 both adapters scrub the four values before anyone sees them (each
control character becomes a space, one line, cut at 1,000 characters, a lone surrogate becomes
the replacement character U+FFFD, your access token becomes `***`), and `--resume` scrubs the
address it reads from a checkpoint (but cannot remove a token from it). The cleaned id is what
goes back to the host: a control code at the end of an id simply disappears, one in the middle
names no project, and the commit then fails like any failed commit (`repo_error_retry_exhausted`)
**with the project already created**, so look for it as for `unexpected_error`. An id or branch
made of nothing but control codes is sent empty. Nothing rewrites a result file already on disk,
and a snippet that prints `result['project_url']` after `json.loads` (see above) prints an old
value as it was saved.
**What this does not cover:** a `RepoClient` of your own is not scrubbed (the same limit as for
failure text), and a value an adapter reads and sends in its next request (GitHub's commit
references, GitLab's group id) is not on what it returns, so it goes back to the host as it came.
Before Session 282 a request the HTTP library could not build from such a value (a control code
in GitHub's parent commit reference; a broken half of a character, a `NaN` or an infinity in any
of them; a cookie the host set that is not ASCII) ended the run in a traceback (`InvalidURL`,
`UnicodeEncodeError`, `ValueError`), and for GitHub's commit that was possibly after the project
already existed. Now the call fails like any failed call, the `failure_reason` says `the request
could not be built` and the HTTP library's own words are not shown. (A `NaN` or an infinity is no longer
among them: since Session 285 the adapter reads each of these values as text or an identifier, so it refuses a float
where it reads it, with `the reply has no usable "sha"` in place of `the request could not be built`, before any
request is built and on every version of the HTTP library; 0.27 used to send it.) Which failure you get depends
on the step. For GitHub's commit references the commit is attempted three times
(`repo_error_retry_exhausted`) **with the project already created**; retrying cannot help,
because the value is the host's, so look at what the host answered at that step. For GitLab's
group id the run fails at `repo_error: create_project failed ...`, before anything exists on the
host, and is not retried. A cookie a host set that is not ASCII is permanent for that adapter:
every later request it makes fails the same way. The project id and the branch are still sent in
an address without being encoded (`BACKLOG.md`, *The id and the branch go into request paths
unquoted*). Until Session 283 a reply nested about 1,000 to 100,000 levels deep (the depth depends on
the Python) and a redirect whose address the HTTP library could not build (`Location: mailto:x`,
about 65,500 characters, or malformed in a few other ways) also ended the run in a traceback; each
now fails the call like any other, with text of this repository's own: "the reply nests more than
64 levels deep" (a successful reply; **any** reply nested that deep is refused, including one whose
deep part nothing reads) and "the host's reply redirected the request, and the HTTP library could
not build the redirected request". A successful reply to the request that creates a project that is
not usable (not JSON, nested too deeply, or not the shape the adapter reads) says that a project may
exist, since Session 285; a reply to any other request does not, because none of them makes one. A broken half
of a character in the GitLab group name is refused by the adapter ("the namespace holds a
character that cannot be written into an address") **only when the adapter is called directly**:
the website command and the pipeline script, given such a name (a command-line argument that is
not UTF-8), still end in a traceback before the adapter is reached (`BACKLOG.md`, *Three more
channels can still write a file that will not reload*, point 4).

**Resolution:**
- Fix the host-side issue (token, permissions, namespace).
- If the project was partially created, delete the partial project on
  the host before re-running. The Website Agent creates idempotent
  commits but does NOT delete existing projects.
- Re-run with a fresh `run_id`, stubbing the intake and data stages
  with the previous checkpoints if they were fine:
  ```python
  intake = store.load_payload("<old_run_id>", "IntakeReport")
  data   = store.load_payload("<old_run_id>", "DataReport")
  result = run_pipeline(
      new_config,
      intake_runner=lambda: intake,
      data_runner=lambda _req: data,
      website_runner=real_website_runner,
  )
  ```

---

## Unhandled exceptions (pipeline crash)

If the pipeline raises an unhandled exception (as opposed to returning
a `FAILED_AT_*` status), the `PipelineResult` was never constructed.
An exception from the **website** runner is not one of these: since Session 275
it is saved as `FAILED_AT_WEBSITE` (see `unexpected_error:` above). Exceptions
from the intake and data runners still propagate.
The checkpoint files written before the crash are still on disk.

**What to inspect:**
- The exception traceback from the caller's error handler.
- The `agent.error` structured log event (if runners were instrumented
  with `make_logged_runner`): it names the exception's class and the
  duration, never its text.
- The checkpoint directory — files stop at whichever stage was running
  when the crash happened.

**Resolution:**
- Treat as a bug. The pipeline is designed to capture all agent-level
  failures as status codes and only crash on true infrastructure
  failures (disk full, network timeout, serialization error in the
  checkpoint store, etc.).
- File a bug report with the traceback and the checkpoint directory
  contents.

---

## Quick reference

| Symptom | First action |
|---|---|
| `ConfigError: GITLAB_TOKEN is required` | Set `GITLAB_TOKEN` in the environment or `.env` file. |
| `run_pipeline.py: error: MPC_HOST must be one of ['github', 'gitlab'], got '…'` (a library caller sees it as `ConfigError`) | `MPC_HOST` is set to something that is not a host: a typo, or a blank `MPC_HOST=` line. Fix it or unset it. `scripts/run_pipeline.py` reads it whenever `--host` is not given, dry runs included. |
| `run_pipeline.py: error: --host github disagrees with MPC_HOST=gitlab. A live run needs one host …` (or the reverse) | A `--live` run chooses its token by one setting and its address by the other, so the script refuses before anything is built or sent. Set `--host` and `MPC_HOST` to the same host, or unset `MPC_HOST` to follow `--host`, and set that host's token (`GITHUB_TOKEN` for `github`). A dry run never refuses this: the flag wins. |
| `ERROR: --private-token: a repository host token may contain only printable ASCII characters ...` (or the same sentence, as `InvalidRepoTokenError`, at the end of a traceback from `scripts/run_pipeline.py`) | The token has a trailing carriage return, line feed, tab or space, or a non-ASCII character. A CRLF file keeps its carriage return, and so do the `.env` loading recipes in `docs/tutorial.md` (Options B and C). Clean the value (`printf %s "$GITLAB_TOKEN" \| tr -d '\r\n '`) or convert the file to LF. This is a configuration error, not a bug. If a run **before Session 273** had such a token, see "A token leaked by a run before Session 273" under `FAILED_AT_WEBSITE`. |
| `run_pipeline.py: error: A --live GitHub run needs MPC_NAMESPACE …` | A live GitHub run has no default owner, because a made-up one could belong to anyone. Set `MPC_NAMESPACE` to the organization to create the project in, or to your own GitHub username for your personal account. A resumed run uses the namespace saved with it (since Session 330), and refuses an `MPC_NAMESPACE` that names another. A dry run (no `--live`) still previews with `my-org` and needs nothing. |
| `repo_error: owner lookup failed for 'x': 401 …` or `403 …` (GitHub) | The lookup was refused. A `401` is a bad or expired token. A `403` from the organization lookup is usually SAML single sign-on (authorize the token for the organization), an organization policy or a rate limit: read the host's words after the status. A `403` that says `Resource not accessible by integration` is typically the call that asks whose token it is (`GET /user`), which a GitHub App installation token or a workflow's `GITHUB_TOKEN` cannot answer: a personal-account run needs a personal access token. |
| `repo_error: 'x' is not an organization this token can see, and it is not the account the token belongs to ('y') …` (GitHub) | GitHub creates a repository only in an organization or in the token owner's own account, and `x` is neither: another person's name, a typo, or an organization this token cannot see (for example SAML authorization is missing). Name the organization, or `y` to use your personal account. Nothing was created. |
| `repo_error: create_project failed for 'name': 403 …` or `404 …`, and the organization exists (GitHub) | A public organization can be looked up by anyone, so the lookup passed and the creation was refused: you are not a member, the token's resource owner is not that organization, an administrator has not yet approved a fine-grained token, or the organization restricts who may create repositories. The message names the project, not the organization: check `MPC_NAMESPACE` and the token's resource owner. Nothing was created. |
| `repo_error_retry_exhausted: commit_files failed …: 409 … Git Repository is empty … (after 3 attempts)` (GitHub) | The repository was created, but GitHub kept answering that it has no commit to build on. Two causes are reported: an organization ruleset or required workflow rejected the automatic first commit (users report this; GitHub's documentation does not say so), or GitHub had not finished creating the repository (documented as possible, with no duration). The empty repository is left in place: delete it, re-run once, and if it repeats ask an organization owner to relax the rule for new repositories or to add a bypass for the token's owner. |
| A GitHub project was created but the run failed while committing the files, with a `403`, `404` or `422` from the host | Usually the token cannot write `.github/workflows/ci.yml`: a classic token needs the `workflow` scope as well as `repo`, a fine-grained one needs Workflows (read and write) as well as Contents. The status differs by token type. The repository is left behind: fix the token and delete it before re-running. |
| Run completes but no project on host | Check `result.status` — it may be `FAILED_AT_WEBSITE` with a descriptive `failure_reason`. |
| All checkpoints present but `status=FAILED` | Read `RepoProjectResult.result.json → failure_reason`. Usually a host-side permission issue. |
| `failure_reason` (or the `Failure:` line) holds `***`, or contains `... [N more characters not shown]` | `***` is where your access token was: the repository host, or a proxy in front of it, sent the request headers back in its reply, and the agent removed the token before it reached the screen, the `-o` file or the checkpoint. The host's message is on one line and cut at 1,000 characters; the notice follows the cut, and `failure_reason` adds its own words around the whole (a `repo_error: ` prefix and, after retries, `(after N attempts)`), so the line can reach about 1,100. Look at what sits between you and the host (a debug gateway, an echoing proxy), and rotate the token if that party is not yours. |
| No checkpoint directory at all | The pipeline crashed before the first agent returned. Check the traceback and `agent.error` log events. |
| `UnicodeDecodeError: 'utf-8' codec can't decode byte ...` from `--resume`, or from a command that reads a request, a report, an inventory or a YAML fixture | Files are read as UTF-8 (since Session 326). The file was saved in a legacy code page (on Windows, cp1252: a checkpoint an earlier version wrote containing an accented letter, or a file saved from an editor's default). Re-save it as UTF-8, or delete the run's checkpoint directory and start again. |
| `run_pipeline.py: error: say what to run. The built-in example interview and data, as a demonstration: --demo. …` | Since Session 330 the example is used only when asked for by name. Add `--demo` for a demonstration, `--llm both --intake-fixture PATH` for a scripted interview, or `--resume RUN_ID` to carry on a saved run. `--llm none` and `--llm data` also need `--demo`, because they serve the example interview. |
| `run_pipeline.py: error: --provider is 'anthropic' now but was 'bedrock' when the run was made. …` (any choice: `--llm`, `--model`, `--host`, `--db-url`, `MPC_NAMESPACE`, …), or `--no-live was given, but the run was made with --live` | `--resume` holds a run to the choices saved in `<checkpoint dir>/<run_id>/run.choices.json` when it started. Leave the choice out to use the saved one, or start a new run with a new `--run-id` to choose again. Nothing was run or written. |
| `run_pipeline.py: error: … AWS_REGION (or AWS_DEFAULT_REGION, …) was 'eu-west-1' when the run was made and is 'us-east-1' now …` (or `ANTHROPIC_BASE_URL`, `ANTHROPIC_BEDROCK_MANTLE_BASE_URL`, `AWS_PROFILE`) | The model library reads that setting from the shell by itself, so a resumed run that calls a model cannot be handed the saved value. Set it back as it was, or start a new run. |
| `run_pipeline.py: error: the run was made with --db-url … A password or a query value is never saved, …` | The resumed run runs the data stage again, and the saved choices keep only where the database is. Give `--db-url` again, naming the same database. |
| `run_pipeline.py: error: --db-url names another database than the run was made with (…): its query string differs …` | The address given to the resume has another query string than the one the run was made with. The query string is not saved or shown, because it can hold a password, but it is compared, because it can name the server (`?host=`, an `odbc_connect` payload). Give the address the run was made with. |
| `run_pipeline.py: error: MPC_HOST_URL must be an http or https address with a host …`, or `MPC_NAMESPACE must be a group path, not a URL or an address with a user name …` | The value is not printed, because it may hold a credential (`oauth2:TOKEN@host`). Set `MPC_HOST_URL` to the address alone (`https://gitlab.example.com`) and `MPC_NAMESPACE` to the group path alone (`data-science/model-drafts`); the token belongs in `GITLAB_TOKEN` or `GITHUB_TOKEN`. |
| `run_pipeline.py: error: --intake-fixture: … has changed since the run was made` (or `is no longer there`; or `--curated-inventory`) | The stage that reads the file runs again, and the file is not the one the run was made with. Put the original back, or start a new run. |
| `run_pipeline.py: error: this run holds the built-in example (it is a demonstration): resume it with --demo …`, or `… was made before runs kept their choices: say once how to carry it on, and they are saved with it …` | The run predates Session 330 and has no `run.choices.json`. Give its choices once (as for a new run) and they are saved with it; its saved content decides whether it is a demonstration. A run whose saved interview did not finish, or a real interview whose data would be the example's, is refused: start a new run. |
| Tests pass locally, CI fails | Check that CI has `uv` available and runs `uv sync --extra agents --extra dev` before `pytest`. See `.github/workflows/ci.yml`. |
