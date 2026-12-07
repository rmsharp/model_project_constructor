# Backlog

**Open work only.** Completed items move to `CHANGELOG.md` (chronological, session-numbered). Milestone-grouped summaries live in `ROADMAP.md`. **Do not leave checked-off `[x]` items here** — remove the line on completion and record the work in `CHANGELOG.md` per `docs/methodology/README.md` §templates (v2.1 three-file split).

---

## Plain-language index — read this to the operator in Phase 0

**Why this exists.** In Session 223 the operator read a Phase 0 report that listed the open items by
their headings and said: *"I do not understand any of the 9 listed items."* That was a fair
complaint — the items below are written by sessions for sessions, and their headings are opaque
without the shared vocabulary. This section is the translation, **written once so no future session
has to regenerate it**, at the operator's explicit instruction (2026-08-17).

**Maintain it.** When you open, close, or materially change an item below, update its row here in the
same commit. A row that disagrees with its item is worse than no row.

### The vocabulary the headings assume

The pipeline's agents call a **large language model (LLM)**. Three routes to one are wired:
`anthropic` (the direct API — **the default, and what actually runs**), `bedrock` (Amazon's hosting),
and `opencode` (a command-line program fronting ~75 vendors, added so an enterprise standardising on
a different AI CLI is not a rewrite). Before any route becomes the default it must pass a **gate**:
eight measurements against real live calls, costing real money. The code that runs them is the
**eval harness** (`tests/eval/`) — test scaffolding, not shipped product. A **sweep** is one batch
run of it. A **transient** is a momentary glitch (timeout, dropped connection, one garbled reply) as
opposed to the model genuinely being bad at the task.

The eight gate measurements: valid JSON emitted; SQL syntactically valid; SQL actually executes;
agreement with reference answers on claim cycle-time; **never** rating a risk less severe than the
reference (zero tolerance); quality-check queries structurally correct; the interview reaches a
complete picture; **never** ending an interview early (zero tolerance).

### The items, in plain terms

**Five of these are one complaint** — *the measuring instrument cannot reliably tell "the model is
bad" from "something hiccuped."* That is what cost `opencode` its recorded verdict. The largest of
them — four surfaces applying three different glitch policies — **closed in Session 225**; the two
rows below it are the smaller residue that closing it exposed.

| Item (heading below) | In plain terms | Cost / note |
|---|---|---|
| What the restart fix left | Session 330 made a pipeline run save its choices and hold a restart to them, and the example now runs only with `--demo`. Left: some settings are not saved, the saved steps carry no checksum, and three wiki pages are now wrong. | Small each; the CI settings wait for audit step 18. |
| What closing the web UI's function-call hole left | Session 319 closed it (a model's reply can no longer make the web UI's saved interview state call a function, read a variable or crash a session) in two places, and its review found the places that are not covered. Mostly the second graph that takes a saver: the website agent's docstring still invites a plain `SqliteSaver` and nothing checks what that graph stores. | Small each, none urgent; the website graph's is the one a future change could trip over. |
| Re-measure `opencode` | `opencode` was recorded NO-GO on a single glitch in 15 samples. Session 220 re-ran 45 samples and it never recurred; Sessions 221 and 225 then fixed the harness to retry a glitch before scoring it — and deliberately did **not** re-run the measurement, because changing your instrument after seeing a number you dislike is how a gate stops being a gate. The verdict on the books rests on an instrument since repaired, now in both halves. | **~$16.40, ~130 min.** The only item that costs real money. Source `.env` first. |
| Two sweeps stay silent about a dropped sample | Closing the transient-policy item (Session 225) left two smaller siblings. The live interview gate is the one measurement surface that still passes the sweep no place to log to, so every retry and exclusion note it produces — including the error text that makes a failure attributable — is discarded. And the driver reports how many samples the governance and SQL sweeps dropped, but not the interview one, so that denominator can shrink invisibly in the report. | Two one-line changes. No money. |
| A glitch means different things per provider | The harness decides "network blip" vs "the model is bad" by looking at the *type* of error raised. Only the two direct-API providers raise the network types; `opencode` runs as a subprocess and reports a spawn failure, a crash and a timeout as the same error a garbled reply produces. So the identical real-world event is discounted for one provider and counted against another. | Pre-existing, affects all three sweeps. Fixing it means changing the adapter's error mapping, not the harness. |
| No circuit breaker | A run failing for a systemic reason grinds on sample after sample. The retry added in Session 221 tripled the SQL/QC worst case to **~7.5 hours of billed nothing**, and Session 225 added the same tripling to the governance block — so the figure in the item below now **understates** it. | Small. Should abort after ~5 consecutive total failures. |
| Unset `ANTHROPIC_API_KEY` scores as 45 failures | Without the key, every call fails with a generic "Unexpected server error" naming neither authentication nor the variable — and the harness faithfully scores that as *"this model cannot write SQL, 0%."* A misconfiguration is indistinguishable from a bad model. Actually happened; voided a run. | Half-fixed in Session 221 (the cause is now in the log). The message still names nothing. |
| The gate measures only ONE of three dialect prompts | Session 217 told the model which SQL dialect to write for in three places. The gate checks the effect of exactly one of them. | Closing it needs a **new scorer and a new gate key** — a design change, not a wiring fix. |
| `SESSION_NOTES.md` shards past the read cap | Session 222 moved 24,564 lines of history into an archive. When an agent reads a file past the cap it gets an **announced partial view** — the notice names the overage and the next page — and past a separate byte ceiling the read is refused outright. Nothing is dropped in silence. (This item said *“silently stops at 2,000 lines — no error, no marker”* until Session 249; that was measured and is false.) The dashboard has a watch-list for exactly this, but it is a list of exact filenames and the archive is not on it. **Session 224 made it two archives, Session 228 a third, Session 231 a fourth, Session 235 a fifth, Session 239 a sixth, Session 242 a seventh, Session 245 an eighth, Session 256 a ninth, Session 266 a tenth, Session 277 an eleventh, Session 287 a twelfth, Session 297 a thirteenth, Session 305 a fourteenth, Session 314 a fifteenth and Session 322 a sixteenth** (804, 933, 790, 976, 1,057, 644, 792, 1,732, 1,498, 1,754, 1,352, 711, 462 and 487 lines for the second through fifteenth, 574 for the sixteenth) — not all of the fifteen newer ones read whole either (measured Session 249 by probing each, Session 256 for the ninth, Session 266 for the tenth, Session 277 for the eleventh, Session 287 for the twelfth, Session 297 for the thirteenth, Session 305 for the fourteenth, Session 314 for the fifteenth and Session 322 for the sixteenth, never by line count; the count and the per-shard result are in the item below); all are equally unwatched, and every future trim adds one more. | **Operator call.** The fix is one line in shared fleet tooling at `~/Development/methodology`, synced to 13 projects — not this repo's to edit. |
| A clean `git merge` still publishes nothing | Closing the two items above (Session 241) showed the filed diagnosis was incomplete. `post-commit` now reads merge commits correctly, but git only runs `post-commit` for a merge **you** finish with `git commit` after a conflict. For a clean `git merge` or `git pull` git runs **`post-merge`**, and this repository installs no such hook — so a merge or pull that carries a wiki change still publishes nothing, silently. | Small: a `post-merge` hook using `ORIG_HEAD..HEAD` (a fast-forward pull moves many commits, so inspecting `HEAD` alone is not enough). Verified, and pinned red-if-git-changes by `test_a_clean_merge_never_reaches_this_hook`. |
| Two finished plans still sit in the active-plans folder | `httpx-adapter-migration.md` was fully executed but never archived — and `repository-rename.md` went EXECUTED in the very commit that filed this item, which is the identical case and the heavier one. | Small, but moving either re-points every citation of its path — sweep first, and rule on both together. |
| Enterprise migration | Handing the project to an enterprise as a one-time copy of the public GitHub repository. Landing the branch, closing public exposure, removing LGPL dependencies, and the legal packet are **done**. **Session 263 audited readiness: not ready yet, but close.** Its one blocker — unpushed commits the copy would have dropped — was cleared by the operator's push that session, and reopens whenever a session leaves commits unpushed. Five small fixes should land on the original first (a leftover licence text, a local-only commit, a missing tag, a stale secrets report, a missing pre-flight check). The runtime-readiness phase was never started: not a gate, but "only the fork remains" was wrong. | The fork itself still waits on five decisions only the operator can make: destination host, import strategy, contributor agreement, wiki destination, and what happens to existing releases. The punch list is in the item. |
| Three more channels can still write a file that will not reload | Session 267 closed the one this backlog had named, `--request-context`. Its review then found three siblings with the same defect: the `run` command's request file, a custom client's reply (Session 325 closed the shipped clients'), and the interview's stakeholder and session ids can each carry half an emoji or a stray byte that is accepted, written with exit 0, and refused when the next step loads it. | **Operator call** per channel (reject or degrade; what `run` should exit with). The fixes are small once ruled. |
| `run` crashes at the very end if a database check returns binary data | After the whole run — every model call made and paid for — writing the report fails on a sample row that is a binary value that is not valid UTF-8 (or a PostgreSQL `bytea`). Exit 1, and no report. | **Small**, but a choice: hex-encode the value, or record that check as errored. |
| Five more places can still put database, driver or other error text on the screen or in a report | Sessions 269 and 270 closed the routes that mattered most: the schema probe's messages, a failed connection (it ended in a traceback), the "database unreachable" note, and the SQL errors the `run` command copies into its report (one of which let a secret-looking string through unmasked). Five remain: an unparseable `--db-url` echoed as typed, warnings and log lines SQLAlchemy prints itself, the table and column names saved in the inventory, the output path, the website generator copying report text into files without a check of its own. Closed since: the repository host's error page, which could carry the access token itself (Session 274); the language model's error text copied into the data report (Session 279); the data agent's report assembly, which could raise instead of returning a failed report (Session 280); and the repository host's project address, project id, branch and commit id, which were printed and saved raw (Session 281). | **Small** for the SQLAlchemy lines, no ruling. **Operator call** on the saved names and on whether the website should check for itself. |
| The project id, the branch and one commit reference are sent in an address without being encoded | Left over from the item Session 282 closed. Session 282 made a request the HTTP library cannot build (a control character, a broken half of a character or a number such as `NaN` in a value the host sent) fail cleanly like any other call. Session 283 did the same for three more: a reply nested more than 64 levels (a limit it chose; it also refuses a reply whose deep part nothing reads, and real ones nest at most 5), a redirect the library cannot build (an address such as `mailto:x`, or about 65,500 characters, or malformed in a few other ways), and a broken half of a character in the GitLab group name, **when the adapter is called directly: the website command and the pipeline script still end in a traceback for such a name, from another layer** (see the item on channels that write a file that will not reload). What is left here is that the project id, the branch and GitHub's parent commit reference the host sent are put into addresses as they are, so a `/`, `?`, `#` or `..` in one changes which address is asked for; the host already holds the token, so this gives it nothing new: a nit. Two smaller points ride with it: one sentence in the wiki (the project id "is passed back unchanged") is now slightly wrong and is not edited, because editing the wiki publishes it; and CI tests only the newest `httpx` and one Python, although older ones are allowed (Session 283 ran its touched tests by hand on Python 3.11 to 3.14 and `httpx` 0.27.2: all pass). | **Nits** and operator calls: quote the values (that changes what is sent to the host) or leave them; the wiki sentence is an operator call. |
| Running the pipeline on a made-up company found defects in the tool and in what it scaffolds | Session 286 ran the whole pipeline on an invented insurer with no API key (`examples/larkspur_mutual/`). It worked end to end, and showed: the GitHub path failed on an empty repository (fixed); what the stakeholder says about the data never reaches the data stage; there is no route from a finished interview into the pipeline script; and the project the tool writes failed its own tests, 8 of 8. The class named read-only that was not (a `DROP TABLE` through it stuck on SQLite) was fixed in Session 288, the scaffold's failing tests, install line and formatting in Session 290, the token that followed `MPC_HOST` while the adapter followed `--host` in Session 292 (a `--live` run now refuses the two disagreeing; an `MPC_HOST_URL` meant for the other host is the part left), and the rest of the scaffold's own defects in Session 293 (stale "Phase 4B" prose and a wrong path, the governance job that only parsed JSON and ran after the tests, undeclared Jupyter, two unrelated ruff versions, a project name that is a Python module's name; what they left is the next row). Not fixed: the GitHub path on an empty repository, what the interview learns about the data, and the route from a finished interview into the pipeline script. | **Mixed.** The GitHub one needs a live run on a throwaway account; several are operator calls. |
| What the scaffold still gets wrong after the Larkspur fixes | Session 293 fixed the six defects Session 286 listed in the project the tool writes, its independent review found more, and Session 294 fixed two of those (a mapping file that omitted the EU AI Act document; a double quote in a metric or query name breaking the generated Python), Session 295 stopped report text from running in the notebooks Quarto renders, Session 296 made every query and check name a safe, unique file name (a name such as `../x` used to choose the path and could replace another file), and Session 301 did the same as Session 295 for the `.md` copies of the reports (the operator's ruling), and Session 302 stopped raw TeX (the typesetting code Quarto hands to the PDF engine) and raw HTML in a report field from acting when Quarto makes a PDF or a self-contained page (the operator's ruling; the costs are listed in the item, and one of them, a PDF with a strikeout in the report text failing to build, the operator accepted in Session 303). Session 310 then fixed point (1), as the operator ruled in Session 309: the governance documents the tool writes used to point at files that the lowest-risk projects, tier 4, do not get and at datasheets that do not exist when a report has no queries (the model card and the EU AI Act file did both), up to six of them cited a plan section the project does not contain, and one generated notebook named the data module wrongly; they now cite only what the project really has, and a new test checks the file paths, the plan name, the module name and what the two documents say about each. Session 312 then implemented one of the three calls the operator ruled in Session 311 (`WebsiteAgent.run` re-checks the intake report, so a bad value in it, such as a risk tier outside the four, fails before any project exists) and Session 313 the other two: the model card now names, by title, the documents the scaffold's map names for a declared framework and the project does not have, and the EU file says it is written for every consumer-facing project, that it applies only if the model or its output is used in the EU, and whether an EU framework is declared (with a note in the plan, a sentence in the Larkspur README and one corrected sentence in the wiki). Session 315 fixed the one found in the intake report (`payback_months = 10**30` made `run` create the project, then crash) and Session 316 the same crash in the data report (`row_count_estimate`, `raw_result`, `extra`), and Session 317 the same crash in what the intake graph stores from a model's replies (a draft, the governance block, a question: dict values and dict keys; a refused reply ends the run with the intake's own error, which the eval sweeps treat like any bad reply, retrying and then excluding it or scoring a miss). Session 318 did the rest of that family for the intake graph (a lone-surrogate string, nesting about 250 deep, an integer of more than 4,300 digits, nesting past what the JSON parser reads; the same parser fix is in the data agent). What is left: a fixture file with a number where text belongs, what a web UI session looks like after any failed node, and what Session 320 left after a wrong-shape reply began ending as `IntakeLLMError` (the leniencies, which the data agent's builders share, a fixture's other inputs, and two slow paths Session 324's review found; each in the item; Session 324 fixed the quadratic fence regex, which took a minute to read one long reply shape, and Session 325 a lone surrogate in a model's text, which ended a run `COMPLETE` with a report no writer takes). What is left: a project named like a package it imports (`pytest`, `pandas`) still fails; the generated README does not say it needs `uv` or `pre-commit`; the GitHub workflow assumes the branch is `main`; and several wiki pages now describe the old CI job, the old ruff floor and a render command that fails. | **Mixed; mostly small.** Twenty-two smaller findings found on the way (five by Session 311, three by Session 312, three by Session 313, two by Session 316, four by Session 317, five by Session 318) are not ruled; the review found four small things that were not fixed (the generated `.gitignore` can hide a check directory, a query named `fairness` is listed as a governance artifact, a project-name hint can be a Windows device name, one stale comment in the generated check); the wiki edits publish on commit, so they are the operator's call. |
| The database wrapper is now read-only, and what that left | Session 288 made `ReadOnlyDB` refuse anything but one read query and open each connection read-only (SQLite, PostgreSQL, MySQL, MariaDB). Left: three wiki pages still say the opposite; PostgreSQL and MySQL are tested only against a stand-in driver and MariaDB was never run; the prompt for quality checks never says "one SELECT", so a check the model words differently is refused and lost; the eval's "SQL executes" figure now counts those refusals; and a few small things. | **Small each.** The wiki edit (it publishes), a real-server CI job and the prompt change are operator calls. |
| Smaller follow-ups from the wrong-shape fix: a dead loop, an unchecked default branch, and a GitLab commit that is retried after it may have landed | **The main part closed in Sessions 284 and 285.** A repository host used to be able to crash the adapter by answering a successful call with valid JSON of the wrong shape (an empty object, an array, `null`, a number, a missing field): the website command ended in a traceback and the pipeline saved "unexpected error: KeyError". Now every value is checked where it is read and a clean error names the field; a wrong shape on the commit path is retried like any failed commit, and a failure to read the reply to the request that creates a project says that a project may exist. What stands: (4) a loop in GitHub's name-taken check that never changes its answer (an operator call to delete it); (5) a GitLab commit whose reply cannot be used is retried and the retry would be refused for creating files that now exist, hiding that the first commit landed (an inference, not measured); (6) the default branch is read, not checked, and goes back to the host (in GitHub's path unquoted); (7) a text of only spaces or control characters counts as non-empty; (8) the "a project may exist" note covers an unreadable success reply only, not a gateway timeout, a lost connection or a cut-off body; (9) the standalone website command exits 0 for a failed result, with a project that may exist. | **Small, each an operator call:** (4) delete it or not; (5) check the head commit after an unreadable commit reply, or send an action that tolerates an existing file; (6) refuse a non-text branch or fall back to `main`; (7) tighten or leave; (8) widen the note or read the reply as a stream; (9) exit non-zero and/or print the reason. |
| A website crash now leaves a result, but not where it happened, and the write of that result is still unguarded | Session 275 made the pipeline save a FAILED result when the website stage raises or is interrupted, so `--resume` refuses instead of making a second project. What it left: the result and the screen show only the exception's class, with no file or line; `--resume` refuses without saying why, or that a project may exist (the reason is in the JSON file); the write of that result is neither atomic nor guarded, so a full disk or a second Ctrl-C at that instant leaves no file or a half-written one that crashes `--resume`; and a hard kill (SIGKILL, power loss) leaves none. (Session 330 closed the repeated `--run-id`: a new run refuses an existing folder.) | **Small** for the `--resume` message and the atomic write. **Operator call** for where the exception was raised (the reason's wording was ruled in Session 275) and the hard-kill marker. |
| The run log now names an exception's class only; the wiki still says otherwise, and nothing can show the text | Session 276 stopped `make_logged_runner` writing `str(exc)` into the `agent.error` event, because a host-echoed access token (`httpx.InvalidURL` quotes it) reached a log file through the JSON formatter `OPERATIONS.md` recommends. Two things are left: two wiki pages still describe the old `error_message` field (a commit touching `docs/wiki/` publishes it, so they wait for you), and an operator who wants the text can no longer get it from the log. | **Small; operator call** for the wiki. A caller-supplied scrubber (the script knows its token and database address) is the design for the second, if it is wanted. |
| One more place puts a model's error text in a log | Found by Session 276's review, older than it. The data agent's schema probe logs a model failure through a masker that cannot see a bare token or a `Bearer` header. Its twin, the scripted intake runner copying a raw exception into the report it saves and the `Failure:` line it prints, was closed in Session 278: both now name the exception's class only. | **Low, a choice** for the log line. |
| The scripted intake stops for four reasons and the saved report now gives one name for all of them | Session 278 made the intake runner's failure report name the exception's class and not what it said, because a gateway can quote the API key in a message. The scripted run stops itself with a plain `RuntimeError` for four different causes (the fixture ran out of interview answers, ran out of review responses, hit an interrupt it does not know, or went past its turn cap), so the report now reads `RuntimeError` for each, and the message was the only place the cause was written (the exception is turned into a report, not re-raised). A bad model reply and an HTTP 400 collapse into one name each in the same way, and since Session 279 the data stage's report does the same (every crash of its graph reads `graph crashed:` and a class name; the model-reply error alone has 18 raise sites), and since Session 280 so does a failure to build its report from the model's replies (`report assembly failed:`, a `ValidationError` for a value outside the vocabulary and a `ValueError` for a different number of quality-check groups). | **Small; a choice:** one named error class per cause, which says which with no message to leak. The tutorial and the troubleshooting guide list the four meanwhile, and the troubleshooting guide the data stage's classes. |
| A model reply of `[]` for the primary queries is a `COMPLETE` report with no queries | Found by Session 280's review. If the language model answers the data agent's first question with an empty list, nothing refuses it: the report says `COMPLETE`, holds no queries, and the website stage builds a project with no query files and prints its address. The request is checked for being empty; the reply is not. | **Small; a choice:** treat it like invalid SQL (one retry, then a failed report), require at least one query, or accept it and say so. |
| `MPC_LOG_LEVEL` is read and used by nothing | The setting is parsed and validated (`OrchestratorSettings.log_level`), the operator guide lists it and the wiki says `MPC_LOG_LEVEL=DEBUG` gives "verbose output including handoff payloads". Nothing reads the value: no script or module configures logging from it, and no handoff payload is logged. Found by Session 276 while checking what installs a log handler (nothing does). | **Small; a choice:** wire it (the script installs a handler at that level), or stop documenting it. Pre-existing. |
| CI tests one Python, and it is not the one sessions run | CI uses whatever Python `ubuntu-latest` has (3.12.3 until 2026-10-30; 3.14.4 at Session 289's push, when the image moved from `ubuntu-24.04` to `ubuntu-26.04` with no change here, and the suite passed on both); this machine runs 3.13.5; the project says 3.11 or later and pins none. A standard-library error class differs between them, and 7 of Session 274's new tests would have gone red on the first push for that reason. | **Small; operator call:** pin 3.12, or test 3.11, 3.12 and 3.13 (a matrix triples the CI minutes). |
| CI runs three actions that GitHub now forces onto a newer Node | Every CI run prints a "Node.js 20 is deprecated" warning: `actions/checkout@v4`, `actions/upload-artifact@v4` and `astral-sh/setup-uv@v4` target Node.js 20, and the runner runs them on Node.js 24 instead. Nothing fails today; the last two runs passed with it. Found by Session 291 reading the log of the run its push started. | **Small; operator call.** Bump the three to releases that target the newer Node.js and read the next run, or leave it until GitHub removes the fallback. |
| The argument parser prints a mistyped address or token | An address typed without `--db-url` is echoed back as "unexpected extra argument", password and all, by the data agent's command and by `scripts/run_pipeline.py`. Session 272's review found the same for a bare token given to the website agent and for an address typed as the first word ("No such command"). **The other half closed in Session 272:** in Typer 0.16 to 0.22 an uncaught error printed every parameter's value (the address, and the website agent's token, which nobody had filed) in a box under the traceback; all three apps now switch it off, and a test holds it. | **Small; a secrets matter; a choice.** Catch the error and mask it, or take the address and token from an environment variable. The existing masking function hides an address's password but not a bare token. |
| An API key ending in a carriage return is quoted in the error chain | Found by Session 273's review, the sibling of the website-token item it closed. The language-model clients (Anthropic and Bedrock) put their key in an HTTP header, and the HTTP library refuses a key ending in a carriage return or line feed (a Windows-style `.env`) with a message that quotes the whole key. The SDK hides that message ("Connection error.") and the pipeline stores only that, so no report or checkpoint held the key (measured); but it sits in the exception's cause, so any log or traceback that prints the chain prints it (reproduced through the intake web UI's server log). The pipeline script also prints and saves a `MPC_HOST_URL` that carries a password or token. | **Small, a choice:** refuse such a key where it is read (the rule the website token now has), or give the SDK a client that withholds the library's message. |
| Smaller follow-ups from the password fix | Five items the review of Session 271's fix left: the error does not tell the operator that an `@` in a password must be written `%40` (the usage guide now does); a much smaller design that withholds the driver's text exists and was declined; a reliably parsed password with a space is masked only up to the space; a non-string address raises; and SQLAlchemy 2.1 fails one test that CI never meets. | Each small. **The first two are the operator's call.** |
| `redact_secrets` is slow on some text, and nothing limits how much text `safe_message` reads | A message made of thousands of `://x:` runs with no spaces takes seconds to minutes (4x longer each time the text doubles), and a 10-million-character message uses 1 to 2 GB. No database driver normally produces either. | **Small**, but a choice: a cap on the length shortens a very long `[SQL: ...]` that is now shown whole. |
| Only `typer`'s minimum version has ever been checked | Session 268 closed the `typer` item (the minimum is now `>=0.16.0`, and a test holds it) and, doing it, found that nothing installs ANY declared minimum, because the lock pins every package far above it. Asked of the others, `langgraph>=0.2` fails at once: at 0.2.0 the intake command cannot even start, and the first release that works is 0.2.57. The rest started, but only `--help` was run. | **Small** to raise `langgraph` (measure the data agent's own tests at its minimum first). **Operator call** for a CI job that installs the minimums, the only thing that would have caught either. |
| The tests need Click 8.2 and nothing says so | Under Click 8.1, 31 CLI tests fail because they read the error stream separately and Click 8.1 does not capture it that way; the program itself runs fine there. And one test imports Click directly although no file declares it: it arrives by accident through other packages, and newer Typer stops bringing it. | **Small** — declare `click>=8.2` in the dev extras. |
| A bad `--db-url` still exits 0 | **Two thirds of this closed in Session 260.** The run used to throw away the message naming the cause, so a typo'd port, an unexported shell variable and a genuine warehouse outage produced byte-identical reports; now the cause is in the report (with any password masked) and a URL that fails to *parse* also logs a warning. What is left: the run still reports `COMPLETE` and exits 0 with **every quality check unexecuted** — the cause is reported, but nothing gates on it. The CLI exits 0 for a failed (`EXECUTION_FAILED`) report too. | **Operator call.** Making it halt turns runs that succeed today into failures, which is the point of it, and changes `DataReport` status semantics across two packages. Three shapes are in the item. |
| CLI-adapter portability (`opencode` spec) | Not a bug — the umbrella record of the four-phase `opencode` adapter build. **All four phases are DONE.** It stays here as the provenance trail for the measurement items above. | Nothing to execute. |
| `sql_exec` — CLOSED | Historical marker, kept deliberately. Nothing to do. | Nothing to execute. |
| The docs toolchain has no version ceiling | `pyproject.toml` bounds the tutorial site's theme from below only (`>=9.0`), so a major Material release could be resolved into the public site. Deliberately deferred when the renderer landed. Session 243 made such a bump fail as a red job instead of a silent unstyled publish; the ceiling would stop it being resolved at all. | Small — 2 lines + `uv lock`. Non-binding today: Material 10.x does not exist. |

| `README.md`'s test counts are hand-typed and will drift again | Session 247 found three per-directory rows in `README.md`'s repo map stale by a combined 131 tests. **Session 250 fixed the numerals** — each re-measured against `pytest --collect-only`, not pasted from the filing — and every count in that block now agrees with the collection: the rows sum to the 1,347 collected, and the headline's 1,338 passing plus 9 live-skipped is the same figure. What remains is the design question the filing raised: nothing derives any of those counts, so the next test added re-opens the drift. | **Operator call.** Either accept periodic hand re-measurement (the verification command is in the item below), or build a sibling of the census guard that composes the rows from a collection pass — a design change, not a typo fix. |
| The wiki's `Contributing.md` carries a second, older test census | The contributors' wiki page states how many test **functions** each `tests/` directory holds — a different measure from `README.md`'s collected-test counts, since one parametrized function collects as many tests, and the page says so. Measured in Session 250 with the page's own command: `data_agent_package/`, `eval/`, `scripts/` and the top-level files are stale, its total is (997, now 1,167), and its "1110 passed plus 12 skip" sentence is (now 1,338 and 9); it also names four top-level test files where five exist. Filed, not fixed: the wiki publishes to GitHub on commit, so this is an outward-facing edit the operator did not ask for. | **Small**: one paragraph and a table, plus the same derive-or-accept decision as the `README.md` row above. Anything under `docs/wiki/` publishes via the post-commit hook. |

| Are the ledger budgets worth what they cost? | **Operator question, 2026-08-26.** The trim trigger (>1,500 lines), target (≤1,050) and floor (4 records) were each derived as a fraction of an agent read cap nobody had re-derived since Session 222. Measured at Session 247: **3 of the last 10 sessions were lossless trims, 5 of 10 were ledger-apparatus work, and the last 3 consecutively were.** Filed here rather than left in a handoff, because an item that lives only in a what's-next list gets carried ([#180](PROJECT_LEARNINGS.md)). | **ANSWERED — Session 248.** The analysis is [`docs/planning/ledger-budgets-review.md`](docs/planning/ledger-budgets-review.md): the read-cap premise was measured and is false, the retention rule is unsatisfiable as declared, and the options are laid out with mechanisms and costs. **What remains is an operator ruling**, then one session per option ruled. Re-tuning anything is still a SEPARATE session. **And the target is INSUFFICIENT, not merely unjustified** — measured Session 249, a trim that hits ≤1,050 lines exactly still produces 80,349 bytes against a one-`Read` budget of ~56,750, so no value the floor permits can deliver a one-pass file. **Option A landed in Session 249.** **RULED by the operator, Session 252 (2026-09-07)** — see [`§13`](docs/planning/ledger-budgets-review.md): **E retroactive first, then D (widened to the four mandated-read files, K expressed in bytes), then a CI step running `--self-test`; F ruled with that CI step as its substitute; B, C, G and H declined.** Three sessions, in that order. **The `--self-test` repair that came ahead of all three LANDED in Session 253, E in Session 254, and D, widened, in Session 255** (`PROJECT_CONVENTIONS.md` §5, `tests/test_read_budget.py`): the ruling is fully executed, and this row can close once read — except that F's own completion criterion — `CLAUDE.md`'s trim bullet saying no assertion is owed per trim and naming its substitute, and `L15`'s deferral recorded as a decision — was left undone until Session 256 recorded both there. Session 255 measured two more premises moved — every K figure in circulation, this row's old `K = 4` included, had counted claim stubs (one `Read` delivers two non-stub records), and the page is sized by the whole file, not the front matter alone (review §14). |

| The NO-OP guard cannot see a partially inert mutant | Session 253 repaired the broken proof and added a guard: a mutant that corrupts nothing is now reported as a broken *fixture* rather than a missed *assertion*. The guard compares the whole argument list, so it catches a mutant that has gone completely inert — and misses one that mutates three things and loses one of them. Measured: 7 of 46 are exposed, all of them reading frozen inputs that cannot drift, so nothing is broken today. | **Small.** Compare slot-by-slot, or accept the seven and say so. |
| Neither collapse proof is guarded by anything | `L10` enforces write-once over the ancestor *shard* proofs by a hand-declared list; `R4/GONE` covers every shard the table declares, and its proof. Nothing covers `SESSION_NOTES-pointer-collapse.verify.sh` or `SESSION_NOTES-pointer-collapse-S254.verify.sh` — and the second is the declared second custodian of the 276 deleted lines, the reason "nothing was lost" does not rest on git alone. Delete either file and the remaining proofs pass; CI errors only when *zero* proofs are found. **The same list has a second hole, found by Session 277's review:** nothing checks it names every ancestor proof, so dropping the newest proof's entry leaves every proof and guard green. | **Small.** Add both to a write-once list, or have each assert the other exists; and one assertion that the list is complete (operator call: it adds an assertion to a proof ruling F says need none). |
| A quotation can defeat the S254 collapse proof's self-test | Two of that proof's self-test mutations find the oldest live record by searching for the text `### What Session `, which matches the LAST place that text appears anywhere, not the last heading. A record that quotes it lands the search inside the quotation, the mutation edits nothing, and the proof reports a surviving mutant, which turns CI red. Session 266's trim would have hit it; rewording one quotation avoided it. The eleventh trim archived the two records that quoted it (264's and 266's), so none stands in the live ledger now; a record a later trim retains can bring one back. | **Operator call.** Small — anchor both searches at a line start — but it edits a custodian proof that nothing guards, in the session that needs it green. |
| The ledger table's rows after the eighth are guarded only in form | The table at the top of `SESSION_NOTES.md` names, for each trim, the commit that added its archive. A proof checks the first eight commit hashes against git; row 9's and every later one are not checked: the guard accepts any seven to forty hex digits, so a wrong hash, an extra trailing cell or trailing spaces on a later row stay green (each measured in a clone by Session 266's review). That trim typed row 9's hash by hand, after measuring it; the eleventh did the same for row 10, the twelfth for row 11, the thirteenth for row 12, the fourteenth for row 13, the fifteenth for row 14, the sixteenth for row 15, and the seventeenth will have to for row 16. A related trap found the same way: a session record that quotes the newest row word for word turns four guard tests red at its own commit. | **Small; operator call.** The guard reads no git on purpose (CI checks out shallow), so deriving the hash belongs in the trim's own proof, which does read git. |
| The read-budget guard cannot model "claim, then a wide close-out" from a close-out state | The guard tests each next commit by modelling what the following session will write. One of its models starts only when the newest record is still a claim stub, so from a finished close-out it never runs. Session 266's review measured the consequence with short lines: a close-out of about 19.7 to 19.9 KB, or of about 22 KB, passes at its own commit and turns the NEXT session's claim commit red. Behind it is a recurring cause: the mutant that isolates one check has been repaired five times in four sessions, each time for the quantity the last red named (learning #287). Session 287's review of the twelfth trim found it wider: a close-out of about 10.8 or 13.9 KB at about 170 to 190 bytes a line passes at its own commit and turns the next claim red; the same kind of fault in the sibling mutant (M04) had turned Session 287's own claim red (fixed in `3ef1a1b`); and where a close-out is hard-wrapped the largest record that keeps both commits green is about 11 to 12 KB. | **Small.** Add the missing model, an assertion inside that mutant, and pad the other mutant's tail as M04's now is. Until then, before committing a close-out, put the next claim stub above it in a scratch copy and run the guard. |
| The front matter of `SESSION_NOTES.md` grows 111 to 128 B every trim, and the read-budget guard's lines arm now binds before the bytes do | Session 298 settled the bytes on the operator's ruling: a one-off cut of 1,740 B of prose no guard reads (tier 3 of four measured options) took the strip from 7,931 B to 6,191 B and the room that counts from 73 B to about 1,800 B (14 to 15 trims at the observed growth; 12 at Session 322's cut, by arithmetic). Each trim still adds a table row of 111 to 124 B, the previous row's hash and the ordinals. **Lines bind first (measured by Session 322's review).** That trim kept only the floor of four closed records, because the six that fit under 98,304 B turn two read-budget tests red by 3 lines (Sessions 318 to 321 are 16 to 17 KB in 51 to 55 lines, so the page in lines is short), and at the floor `test_next_state[after-close-out-then-claim]` has 0 lines of margin: one more front-matter line or table row turns it red. A close-out must cost at most about 51 by `0.42 x lines + 2.44 x KB` (about 12 KB in 50 lines, 14 KB in 42); a record of Session 321's size passes its own commit and turns the next session's claim commit red, and records of 16.8 KB in 50 lines would turn the live arm red by Session 326, 55 KB below the point where a trim may fire. The census guard's ordinal tables now end at 17 (the seventeenth trim needs an 18, and more number words). | **Operator call, no deadline.** A way out that needs your ruling, as Session 298's cut did: reflow the front matter's hard-wrapped paragraphs (83 lines to 43, the same bytes), which gave 20 to 21 lines of margin with both guards green in a private clone; it must be its own docs commit before a trim, since inside a trim commit it breaks the proof's confinement check. Otherwise close-outs stay under the budget. Re-open at the first trim whose close-out-then-claim state is red, or when the strip passes about 7,500 B. |
| The bequest list is the front matter's remaining growth seam | Session 254's record claimed the new standing block is "fixed-size by construction". Measured, one region is not: the bequest list was 12 lines / 1,013 B at Session 254, **14% of the front matter**, and it is per-trim by content. Session 256 resolved one item into its own record and carried the rest to the tenth trim (8 lines / 0.7 KiB); Session 266, that trim, retired the rest into a three-line "nothing is bequeathed" paragraph, with both instructions recorded in `CLAUDE.md`, so the list is empty today. Nothing asserts its size and nothing stops a trim appending rather than rewriting. | **Small**, and it is a discipline rather than code: a session that resolves a bequest moves it into its own record. Or assert a byte ceiling on that region. |
| The `HANDOFFS.md` archive is unwatched, and its next trim has a window | Session 299 moved 22 old handoff receipts out of `HANDOFFS.md` into `docs/archive/`, and Session 328 moved 31 more into a second file there (nothing lost either time, proved byte for byte), forcing the tool, whose own rule said to slow the file's growth instead. Four points were left. **(1) Ruled in Session 308: leave it unwatched.** The question was whether the automatic checks that run after a push (CI) should watch that archive file. The script that proves nothing was lost only re-reads the original commit's saved copy, so it stays green however the file is changed afterwards (a flipped byte, a deleted file); putting it in CI, or adding a test of the script itself, would not have watched the file, and a real watcher was declined. The 19 receipts in the first file that still say `commit: pending` are part of that ruling. **(2)** To avoid forcing it again, the next archive must be made while `HANDOFFS.md` is over 196,608 and under 246,672 bytes. **(3)** The file's header has a dead link, a missing line and two instructions that are wrong as written. **(4)** A comment in the synced dashboard source is out of date (a report to send upstream). | **Small; none is urgent.** Point 1 stays in the item, ruled, so it is not filed again; points 2 to 4 are open. |
| The proof loop is written out twice, and nothing makes a session run it | Session 300 ruled on CI versus push cadence: CI stays the backstop after a push, a `pre-push` hook was rejected (it fires when CI does, so it sees nothing sooner), nobody pushes on a schedule, and the loop in `CLAUDE.md` now fails a proof that has no self-test mode, as CI does. Left: the loop is prose in `CLAUDE.md` and shell in `ci.yml`, no gate makes a session run it, and it takes about 3 to 4 minutes serial, growing by about one proof's cost per trim. One incident is on file (Session 249), none in the 47 sessions since. | **Optional, with a trigger.** One shared script that runs the proofs in parallel (about a minute), called from both. Build it if a second break traces to an edit of a proof's inputs, or when the serial run is longer than you will wait. |
**Also standing, not an item below:** `tests/eval/README.md` has three stale statements (`:49`, `:51-52`, `:86`), unfixed for a seventh session. $0, no risk. Two more of the same kind, found by Session 266's review: `.github/workflows/ci.yml:62` and `:70` state Session 253's measurements in the present tense (a proof count and a set count), and two docstrings in `tests/test_session_notes_census.py` (`:245`, `:741`) were written when nine table rows existed and now read ambiguously. A third, found by Session 277's review, is `:857`: it calls the `An eleventh ... an eleventh` wording the one count no session has exercised, and the tenth trim wrote exactly that sentence. A fourth, noted by Sessions 306 to 308 and unassigned: the read-cap item says "`docs/archive/` does not exist in this repository at all", a Session 249 measurement left undated beside its option (b); the directory has existed since Session 299 (`d03a5ac`).

**Also standing, found by Session 325's review and not fixed (pre-existing):** `anthropic>=0.94` has no ceiling: a fresh resolve picks 2.14.0, where 39 tests fail, 27 of them Session 325's real-SDK tests (they inject an `httpx.Client`; 2.x uses `httpx2`); the lock pins 0.94.1, so CI is unaffected.

**Also standing, left by Session 326's encoding fix and not fixed.** The fix itself is done: shipped code now names UTF-8 (the universal text encoding) at all 24 places it reads or writes a text file, and two tests hold it (a source scan, and a module that runs the code under a non-UTF-8 default). What it deliberately left: (1) **Console output.** A `print` or `typer.echo` of non-ASCII text to a console that cannot hold it raises `UnicodeEncodeError`; under an ASCII default four of six `--help` calls, the default `scripts/run_pipeline.py` run (its banner) and the Larkspur example die before touching a file, `--resume` fails printing a non-ASCII `project_url`, and the generated `governance/check_governance.py` can lose its problem list the same way. An operator call (reconfigure stdout, or escape the text). (2) **The tests' own file reads and writes**: about 150 in `tests/` use the locale's encoding, so under an ASCII default about 1,277 of 10,582 tests fail and a plain run aborts at collection; `tests/eval/eval_corpus.py:212` (5 sweep tests) is one. **Operator question: is a Windows or other non-UTF-8 test leg a goal?** If not, nothing; if so, those calls get `encoding="utf-8"` and the scan's roots take `tests/`. (3) **Strict reads** now reject a file saved in a legacy code page (an older checkpoint with an accented letter, a hand-made request, report, inventory or YAML fixture) with a `UnicodeDecodeError` that does not name the file; `TROUBLESHOOTING.md` says what to do. Accepting a leading byte-order mark (`utf-8-sig`) on operator-supplied inputs, or naming the file in the error, is a small follow-up. (4) **Doc recipes that read a file without an encoding**: `OPERATIONS.md:370`, `TROUBLESHOOTING.md:278`, `docs/tutorial.md:499, 621, 622` (its Step 1 should also say the file must be saved as UTF-8), `packages/data-agent/USAGE.md:225, 397` and two wiki pages (a commit that touches `docs/wiki/` publishes it). (5) `methodology/*.py` (4 synced files, 49 unnamed text opens, one the session-protocol dashboard, which crashes under an ASCII default) is outside the scan by decision D1: fix upstream. (6) Both OpenCode clients now pass `encoding` to their injected runner, so a stand-in runner with a fixed signature raises `TypeError` (every runner in the repo takes `**kwargs`; the clients' `Runner` note says so). (7) `scripts/check_site_assets.py` and `check_published_site.py` already named UTF-8 and are untouched.

---

## Open Items

### What the restart fix left (Session 330)

Closed: audit B2, F5 (a pipeline run keeps its choices; the example needs `--demo`). Left, unruled: (1) not saved, so a restart can differ: `MPC_CI_*` (audit step 18; `MPC_CI_INDEX_URL` is also copied verbatim into the generated CI), OpenCode's routing, proxy and `PG*` variables; (2) saved steps carry no checksum; (3) a blank `AWS_BEARER_TOKEN_BEDROCK` sets the Bedrock client to API-key mode; (4) a demo's project is unmarked and named `subrogation_pilot` (step 13); (5) wiki now wrong: `Getting-Started.md` :51 :79, `Worked-Examples.md` :112 :298 :301, `Monitoring-and-Operations.md` :53 :55; (6) a `:` in a `--db-url` user name splits unrefused.

### What closing the web UI's function-call hole left (Session 319)

Closed: `_store` refuses a dict with `lc` 1 or 2 and a `type` key (`agents/intake/nodes.py`) and the web UI's saver is `InertSqliteSaver` (`ui/intake/saver.py`, built by `build_inert_saver`, which measures the saver before use). Left, each found by that review and not ruled:

1. **The website agent's graph** takes a `checkpointer`, stores model-written dicts and its docstring (`agents/website/graph.py`) invites a plain `SqliteSaver`; nothing in the repository builds one. The saver sits under `ui/`, whose package import runs `create_app()` (it creates `intake_sessions.db` in the working directory and imports FastAPI: older than this), so another graph cannot reuse it cleanly.
2. `from_conn_string` builds a plain `SqliteSaver` on `langgraph-checkpoint-sqlite` 2.0.0 and 2.0.1; `AsyncSqliteSaver` has no inert twin. Nothing here uses either.
3. `_refuse_revivable_dicts` does not read a `deque`, dataclass or model holding such a dict (no JSON reply or YAML fixture makes one; a custom client can; the inert saver covers the web UI) and names the channel, not the path.
4. A poisoned row already in an old `intake_sessions.db` is read inertly now and never scrubbed.
5. Test limits: `needs_a_reviver` is decided by the `lc` 2 shape alone (a release that kept `lc` 1 would skip 39 tests with a half-true reason); a lost walk guard shows as a hung run; the oracle tests fail by design the day upstream stops reviving, and should then be deleted.

### CLI-adapter portability — spec the `OpenCodeLLMClient` adapter

**Decision accepted by the operator, 2026-08-01:** extend the LLM provider seam (`LLMProvider` in both agents'
`factory.py` modules — currently `"anthropic"` | `"bedrock"`) with a new `"opencode"` branch, shelling out to the
`opencode` CLI (`github.com/anomalyco/opencode`) rather than calling an SDK directly. OpenCode is itself a
vendor-agnostic multiplexer (75+ model providers via the Vercel AI SDK / Models.dev), so one adapter unlocks many
underlying vendors through OpenCode's own config — the actual goal being prepared for is an enterprise environment
that may standardize on a different AI CLI than Anthropic's. Full research (four candidates compared: OpenCode,
Codex CLI, Gemini CLI, GitHub Copilot CLI — headless-mode syntax, structured-output support, auth mechanics,
portability verdicts, citations) and the decision record live in
`docs/wiki/model_project_constructor/AI-Dependencies.md` §9 and `docs/wiki/model_project_constructor/Architecture-Decisions.md`
AD-11 — read both before starting, so the next session doesn't re-derive the comparison.

**The spec is DONE (Session 211, 2026-08-01): `docs/planning/opencode-adapter-spec.md`.** It specifies
`OpenCodeLLMClient` for both packages as a **transport-method override** — subclass each package's
`AnthropicLLMClient` and replace only `__init__` plus `_call_json` (intake) / `_call_claude` (data agent), so every
prompt, dataclass builder, and `_extract_json` is inherited and prompt drift across providers is structurally
impossible. It carries the full interface contract, the error-mapping table (spawn failure / non-zero exit /
timeout / no-assistant-text / malformed JSON → `IntakeLLMError`/`LLMParseError`), a grep-based file inventory with
line numbers at `a3f33d8`, the test plan (including the drift guard C4 forces for the *new* duplicated helper
pair), a risk register, and four build phases. **AI-Dependencies.md §9.2's prerequisite is discharged:** the
`--format json` event stream is JSONL of shape `{type, timestamp, sessionID, ...payload}` with types
`text`/`reasoning`/`tool_use`/`step_start`/`step_finish`/`error`, pinned from OpenCode's own emitter source at a
recorded commit — see spec §3.2.

**Phase 1 (the live verification spike) is DONE (Session 212, 2026-08-01)** — `opencode` **v1.18.11** installed
(`npm i -g opencode-ai`), all seven probes run, six verbatim fixtures committed to `tests/fixtures/opencode/`, and
findings recorded as spec **§13 Appendix A** with §3/§4 annotated inline. Cost: $0.1295 over 16 billed calls. All
four `[unverified]` markers resolved — notably the replace-vs-append question behind the spec's largest design
risk: **partial replace**, a custom agent's prompt drops ~4,720 tokens of built-in persona but a constant
**~4,830-token scaffold survives** every call. D2 (folding the system prompt into the user message) was validated
end-to-end: the real `next_question` payload produced schema-valid output that parses with the project's own
unmodified `_extract_json`.

**⚠ Phase 1 also produced seven corrections to the spec (Appendix A.4), one of them a safety defect.** Hazard
H4's claim that "the default is already safe" is **false**: without `--auto`, a live run listed the sandbox, **read
a file and disclosed its contents**, exit 0. The tool-denying agent definition (with `read: deny`) is therefore
**mandatory, not defence-in-depth**, and the "caller supplied their own agent ⇒ adapter writes nothing" escape
hatch in §4.4 must be removed or hard-gated. Also corrected: stderr is empty on the error path (so §4.7's
`{stderr_tail}` message yields `""` — build it from the stdout `error` event's `name`/`message`/`ref`);
`step_finish` exposes `reason`/`tokens`/`cost`, which restores the truncation guard §3.3 declared impossible;
blind concatenation of `text` events picks up narration on multi-step runs; a malformed agent file fails as
usage-help-on-stderr with empty stdout; the sandbox needs a **runtime npm install** (so npm reachability is a
deployment prerequisite, sharpening §11 Q3); and sessions persist prompt/response text in a **global SQLite DB**
that survives sandbox deletion.

**Phase 2 (both clients, both factory branches, the registry entry, the deterministic tier) is DONE (Session 213,
2026-08-01)** — `"opencode"` is a live provider in both packages, shipped with all seven Appendix A corrections
applied. See `CHANGELOG.md`'s 2026-08-01 entry. Gate: **1100 passed + 8 live-skipped @ 97.79%**, mypy and ruff
clean. **Two as-built deviations**, both recorded in the spec: §4.4/§5.1's `agent=` escape hatch was **removed**
(not merely hard-gated) in favour of `agent_name`, which renames the generated tool-denying definition rather than
substituting a caller-owned one — so no constructor path reaches an unlocked agent; and §5.3's twin helpers take
the parsed event list rather than raw `stdout`.

**⚠ The adapter is wired but entirely unmeasured.** `anthropic` remains the default everywhere, and it must stay
that way: spec risk #1 (parses fine, quality silently degrades under the D2 prompt-role change) is untouched, and
no data-agent method has been exercised against OpenCode at all.

**Phase 3 (eval wiring + documentation) is DONE (Session 214, 2026-08-01)** — `"opencode"` is a candidate in the
Phase E cutover gate with all eight thresholds PENDING, and thirteen wiki pages plus `README.md`, `OPERATIONS.md`,
`.env.example` and the published `docs/tutorial.md` now describe a shipped third provider. Gate: **1110 passed + 12 live-skipped @ 97.79%**, mypy and ruff clean. **One deliberate
deviation from spec §7.4, chosen by the operator before implementation:** the credential probe requires the
`opencode` binary **and** `OPENCODE_EVAL_MODEL`, not the binary alone. Binary-only was unsafe — the binary is
installed globally on this machine and `addopts` carries no `-m 'not live'`, so it would have turned every
`uv run pytest -q` here into a billable live run while CI still looked hermetic. The same variable is the pinned
model id (new `provider_eval_model`, threaded through `test_eval_live.py` and `shadow_run.py`), which makes D6's
"every evaluated run passes an explicit model" true and discharges Phase 4's "operator names the model to pin"
pre-flight. Both the spec's §7.4 and its Phase 3 entry carry the correction inline.

**Phase 3b (unplanned — the eval harness could not drive the provider at all) is DONE (Session 215, 2026-08-01)**
— `a0c3930`. Phase 4 was blocked and nobody knew, because the live tier skips so no test could see it. The
stakeholder simulator reached through to `intake_client._client.messages.create`, which for this provider is the
`_UNUSED_SDK_CLIENT` placeholder that raises by design; the resulting bare `AttributeError` is not in
`interview_sweep._TRANSIENT_ERRORS`, so a shadow run would have **billed ~31 live calls and then aborted with no
report**, leaving `interview_convergence` and `interview_premature` unmeasurable. A second defect on the same path
would have run the simulated-stakeholder half of every interview on **no model** while the interviewer half ran
pinned. Fixed with a transport-shape-resolved `TextCompleter` seam; no production code touched; +11 hermetic
tests. Gate: **1121 passed + 12 live-skipped @ 97.79%**, mypy and ruff clean. See `CHANGELOG.md`'s 2026-08-01
entry and spec §9 Phase 3b.

**Phase 4 (the live shadow run + cutover decision) is DONE (Session 216, 2026-08-02) — verdict NO-GO,
`anthropic` stays primary.** 451 live calls pinned to `anthropic/claude-sonnet-4-6` (the baseline's own model id,
so the A/B isolates the transport change per §11 Q2), $13.99, 99.5 min, plus a 31-call same-session `anthropic`
governance+SQL refresh. **7 of 8 thresholds PASS; `sql_exec` FAILs at 42.9%.**

**The result that matters: spec risk #1 did not materialize.** The D2 prompt-role fold degraded nothing
measurable — `opencode` ties the baseline on governance (`cycle_time` 100%, laxer 0), `qc_structural` (100%),
`sql_parse` (100%), and **both interview thresholds** (`convergence` 100% at 20/20, `premature` 0). Cost profile
now quantified (risk #12): mean $0.0310/call, p99 latency 105.8 s, 4.4% of calls >60 s taking 14% of spend, only
8.4% of calls getting any prompt-cache read. See `tests/eval/PHASE_E_AGREEMENT_REPORT.md` §"Update — Session 216".

### `sql_exec` — CLOSED (Session 218): cause fixed S217, re-measured S218, both providers PASS

**Resolved.** Session 218 re-measured under the dialect fix at an N≥5-sampled denominator:
**`anthropic` 18/18 and `opencode` 34/34 executable, zero execution errors** — no `DATEDIFF`,
`PERCENTILE_CONT ... WITHIN GROUP`, `MEDIAN` or `ILIKE`. The entire S216 failure class is gone.
`SQL_EXECUTABLE_MIN` was never lowered; the SQL block simply got the same N≥5 sampling every other
capability already had (`4e2c8ec`, extracted to `tests/eval/sql_sweep.py`). 60 live calls, $0.63
measured + ~$1.00 estimated, 24 min. **The `opencode` cutover verdict flipped NO-GO → GO** — but
five of its eight cells are carried forward from S216, and **no production default was changed**.
See `tests/eval/PHASE_E_AGREEMENT_REPORT.md` §"Update — Session 218", including its six explicit
non-establishments. **What remains open is the cutover *decision*, not the measurement:** if the
swap is going to be taken, one session should measure all eight thresholds fresh.

The original entry follows as the historical record.

#### (historical) dialect cause FIXED (Session 217); the re-measure is what remains

**The root cause is closed.** Session 216 diagnosed `sql_exec` as a SQL *dialect* mismatch — both providers
emit competent *warehouse* SQL (`DATEDIFF(...)`, `PERCENTILE_CONT(...) WITHIN GROUP`, `MEDIAN(...)`), the eval
runs it on SQLite, and nothing in the data-agent prompt named the dialect. **Session 217 fixed it at the source
(`9c9fe35`), choosing the prompt fix over the warehouse-target-DB alternative:** the dialect is derived from the
database the caller configured (`ReadOnlyDB.dialect` / `sql_dialect_from_url`, parse-only, no connection) and
injected into the three SQL-emitting prompts. This also fixes **production**, where the same silence shipped —
the CLI and `scripts/run_pipeline.py` now derive it from `--db-url`. A 6-call live A/B on `anthropic` measured
**2/5 executable dialect-blind vs 4/4 dialect-aware**, and surfaced a fourth offender S216 had not seen:
**`ILIKE`**. Parse-validity was 100% in both arms — which is why it failed silently.

**What remains open — the re-measure, which this session deliberately did NOT do.** The probe is a diagnostic,
not a re-score: tiny n, model-chosen denominator, `anthropic` only, single run. **`SQL_EXECUTABLE_MIN` stays
0.95, the recorded 60.0% / 42.9% rates stand, and the `opencode` NO-GO stands.** Re-scoring means a full
`shadow_run.measure_provider` sweep (S216's cost `anthropic` + `opencode`: $13.99 / 99.5 min) and is a separate,
operator-authorized session. **Do not "fix" this by lowering `SQL_EXECUTABLE_MIN`** — the §5 rule is encoded in
`evaluate_cutover` and must not be relaxed to produce a green report.

**Still note when re-measuring:** the metric's denominator is model-chosen (how many queries the model writes),
so the rate moves run to run and the provider ordering *reverses* — sweep `anthropic` 3/5 = 60.0% vs `opencode`
3/7 = 42.9%; diagnostic re-run `anthropic` 2/4 = 50.0% vs `opencode` 4/7 = 57.1%. Report numerator and
denominator, never a bare rate. Reopening the `opencode` cutover decision is downstream of the re-measure.

**Still open on the adapter:** spec §11 Q1 (`DEFAULT_MODEL` shipped as `None`) — reversible in one line. The
non-Anthropic measurement that discharges `AI-Dependencies.md` §6.7's model-family diversification is a **second**
run and is now unblocked, since the transport itself is cleared on 7/8.

### The gate measures only ONE of the three dialect-injected prompts

**Found Session 218**, recorded rather than fixed (scope). Session 217 injected the dialect note into three
methods — `generate_primary_queries`, `generate_quality_checks`, `generate_baseline_query`. The Phase E gate
exercises the effect of exactly one:

| method | called by the gate? | scored how |
| --- | --- | --- |
| `generate_primary_queries` | yes | `sql_parse` + `sql_exec` — SQL is parsed **and executed**, so a dialect miss is visible |
| `generate_quality_checks` | yes | `qc_structural` only, which is `len(qc_lists) == n_primary_queries` — the QC SQL is **never parsed or executed** |
| `generate_baseline_query` | **never called** | no gate key exists |

`grep -rn "generate_baseline_query" tests/eval/` returns zero hits in any `.py`. The `kind: baseline` corpus case
(`subrogation_recovery_rate`, `corpus/sql_cases.yaml`) is filtered out of every live path by
`if case.kind != "primary": continue`; its only consumers are two deterministic oracle self-tests that score the
**human-authored** `reference_sql`, no LLM involved. So baseline-query dialect correctness is unmeasured, and QC
dialect correctness is unmeasured. Closing either means a new scorer (parse/execute the QC SQL) and, for the
baseline case, a gate key that does not exist yet — a design change, not a wiring fix.

### Re-measure `opencode` under the fixed (retry-symmetric) harness

**Unblocked by Session 221**, which closed the retry asymmetry that produced the S219 NO-GO. That
session deliberately **did not re-score** the verdict — a harness change made after seeing a disliked
number is how a gate stops being a gate (learning #86) — so the recorded verdict is still **NO-GO** and
the two failing cells in `tests/eval/PHASE_E_AGREEMENT_REPORT.md` are pre-fix numbers.

A GO produced by the fixed harness would be the first one resting on eight same-session cells **and** a
symmetric retry policy. Cost at S219's measured rates: **~$16.4, ~130 min** for the full eight-cell
`opencode` sweep (the SQL block alone is ~$1.78 / ~18 min per 5-sample pass — cost it at $0.0593/call,
not the $0.0318 global mean). **Its own session**, and read these before quoting anything it produces:

1. **Post-fix numbers are not comparable with S219's or S220's.** Best-of-3 turns a per-sample failure
   rate `p` into `p³` against unchanged bars. Quote `transient_retries` alongside every rate — it is
   what bounds the first-attempt rate. **Session 225 widened this**: the governance block now retries
   too, so the governance cells are non-comparable with **S216-S220**, a different span from the
   SQL/QC cells' S219-S220. Do not quote one rule for both. The same session added
   `governance_excluded_transient`, `governance_seam_failures` and `governance_transient_retries` to
   the driver's output — record all three, and remember that an exclusion can only move the
   zero-tolerance `governance_laxer_miss` **count** toward PASS.
2. **Do not lower `SQL_PARSE_VALID_MIN` or `QUALITY_CHECKS_STRUCTURAL_MIN`** (learning #82). Four
   sessions running have refused to calibrate a bar to a number.
3. **Source `.env`** — `set -a && . ./.env && set +a`. Without it every sample fails at $0 in ~36 s and
   the harness scores that as 45 model-quality failures (see the item below).

### Two live surfaces stay silent about a dropped or retried sample

**Filed Session 225**, found by the adversarial review of that session's own change and deliberately
not fixed there — the deliverable was the governance transient policy, and both of these are the
*interview* block, which the closed item pinned byte-stable. Two one-line changes, no money, no
threshold.

1. **`test_eval_live.py`'s interview gate passes no `on_event`.** `sweep_interview_convergence(
   load_interview_cases(), run_one)` at `tests/eval/test_eval_live.py:221` leaves `notify` at its
   no-op default, so every retry and exclusion note the sweep produces is discarded inside the gate
   that most needs them. This is the *identical* defect Session 221 fixed for the SQL test and
   Session 225 fixed for the governance test — the same file now has two call sites with a sink and
   one without. `shadow_run` has always passed `_warn` here (`shadow_run.py:157-159`), so only the
   assertion gate is blind.
2. **`shadow_run` reports no interview exclusion counter.** `measure_provider`'s returned mapping
   carries `sql_excluded_transient` and `governance_excluded_transient` but nothing for the
   interview sweep, even though `InterviewSweepResult.excluded_transient` exists and is populated.
   The interview denominator can therefore shrink invisibly in the agreement report — the exact
   condition `tests/eval/README.md` tells readers to check for. (The live *assertion* already prints
   it in its failure message; the *report* does not.)

**Both are diagnosability, not correctness:** no rate or count changes, and no verdict turns on
either. They are filed because a sink-less call site is how the Session 219 event became permanently
unattributable.

### The transient tiers key on exception class, so a glitch means different things per provider

**Filed Session 225** (reproduced by two independent refuters during that session's review, then
ruled out of scope by the panel — the mechanism is real, the severity ruling was "not this session's
defect"). **Pre-existing and wider than any one sweep: all three apply it.**

Every sweep splits transients into a *scored* tier (a seam error — the model produced something
unusable) and an *excluded* tier (a transport error — no model output exists to judge). The split is
made on the **exception class**, and only the SDK-backed providers (`anthropic`, `bedrock`) raise the
transport classes: `AnthropicLLMClient` lets `APITimeoutError` / `APIConnectionError` out of
`_call_json` unwrapped, which is what the excluded tier catches.

`OpenCodeLLMClient` is a subprocess adapter. Per the adapter spec's error-mapping table it converts
**spawn failure, non-zero exit, timeout, no-assistant-text and malformed JSON** all into
`IntakeLLMError` / `LLMParseError`. So for `opencode` a dropped connection or a killed process is
**scored a model-quality miss**, where the same real-world event on `anthropic` is *excluded*. Two
providers are judged by different rules on the same corpus against the same thresholds — and
`opencode` is the provider whose recorded verdict is NO-GO.

**This is not a reason to distrust the S216-S220 numbers on its own** — no measured event has been
attributed to it, and the exhaustion path requires three consecutive failures. It is a reason not to
compare a scored-tier count across providers without saying so.

**Sketch:** the fix belongs in the adapter, not the harness — give the subprocess client a distinct
exception for transport-shaped failures (spawn/exit/timeout) so the existing tier split can see them,
rather than teaching each sweep about provider internals. That changes shipped package code under
`mypy --strict`, so it is its own session. Until then, any surface quoting a scored-exhaustion count
should name the provider.

### A bad `--db-url` still exits 0 and reports `COMPLETE` — option (c), and it needs a ruling

**Filed Session 223 as three options. Session 260 shipped (a) and (b); this is the residue.**
What closed: `execute_qc` binds the `DBConnectionError` instead of discarding it, `agent.py` appends
the cause (password-masked) to `data_quality_concerns`, and `sql_dialect_from_url` logs a WARNING
naming a *parse* failure. A typo'd port, an unexported shell variable and a genuine warehouse outage
no longer produce byte-identical reports — pinned by
`tests/agents/data/test_data_agent.py::test_two_different_db_failures_produce_different_concerns`.

**What is left is option (c): give the report a status that makes the pipeline halt.**
`agent.py`'s `_assemble_complete_report` returns `status="COMPLETE"` unconditionally, and
`src/model_project_constructor/orchestrator/pipeline.py`'s halt fires only
`if executed and data_report.status != "COMPLETE"`. So the data-agent CLI still prints
`wrote report.json (COMPLETE)` and exits 0, and the full pipeline still generates every project file
and exits 0, with **every quality check unexecuted**. The cause is now *in* the report; nothing
*gates* on it. (The CLI exits 0 for an `EXECUTION_FAILED` report as well: a crash of the graph and, since
Session 280, a failure to build the report, which used to end in a traceback and exit 1. `packages/data-agent/USAGE.md`
says so. Whatever is ruled here for `COMPLETE` should be ruled for `EXECUTION_FAILED` too.)

**Why it was not done with (a) and (b).** It is an operator-visible behaviour change, not a bug fix:
runs that succeed today would start failing, and that is the point of it. It also changes
`DataReport` status semantics, which the orchestrator's `FAILED_AT_DATA` halt keys on — a design
change across two packages. The filed recommendation was explicitly "(a) + (b), leaving (c) as a
separate decision."

**Operator call.** Three shapes, ascending blast radius: leave it (the cause is reported and a human
reads the concerns); add a non-halting signal the pipeline surfaces more loudly; or give `DataReport`
a status that halts, which means deciding whether an unreachable DB is a *failed* run or a
*degraded* one. Note the same question governs `nodes.py`'s baseline branch, whose
`"database not reachable at baseline-collection time"` caveat is the parallel case.

**A precedent now exists, and it is not this ruling.** In Session 261 the operator ruled twice on the
sibling command, `model-data-agent discover`: a **degraded** `DataSourceInventory` — reflection failed
so it is empty, or ranking failed so it is unranked — is still **written**, and the command **exits
1**. That is the third shape above, in the form "keep the artifact, fail the status". It was ruled
for `discover` only; it does not decide `run` or the orchestrator's halt, whose blast radius is the
reason this item is still open. Session 265 added a variant, also for `discover` only: a *partial*
inventory (tables the database could not reflect were skipped) exits 1 too, but an opt-in flag,
`--allow-skipped`, accepts it with exit 0. That is "fail by default, let the operator accept a known
degradation", a shape option (c) could borrow.

### Three more channels can still write a file that will not reload

**Found by Session 267's adversarial review while it closed the `--request-context` item; each was
reproduced through the real command, and none is a defect of that change.** The operator's rulings so
far (Sessions 261 to 267) cover `discover`'s own channels: ranking, reflected text and
`--request-context`. Three siblings have the same shape: a `str` holding a surrogate code point
validates, is written with exit 0, and then fails to load.

1. **`model-data-agent run --request`** (`cli.py:331`). `_load_request` uses `json.loads` and then
   `DataRequest.model_validate`, so a JSON escape for half an emoji anywhere in the request — the
   target description, a feature name, an embedded inventory's `request_context` — passes. `run`
   exits 0 and writes a `DataReport` that `DataReport.model_validate_json` and the website agent
   refuse (`ValidationError: Invalid JSON`). Reproduced with `--fake-llm`.
2. **A model reply** carrying the same escape. **Closed in Session 325 for the shipped clients**: the five builders
   that write report text refuse it as `LLMParseError`, so `run_pipeline` halts `FAILED_AT_DATA` with the report saved
   (it raised `PydanticSerializationError` at `checkpoints.py:67`). **Open:** a custom or fake `LLMClient` still ends
   `COMPLETE` and unwritable, and `cli.py:164` still writes a file that will not reload; `model_dump_json()` inside
   `DataAgent`'s assembly `try` closes both (measured): an operator call. Reject is by analogy to Sessions 264 and 267.
3. **`intake_qa_pairs_to_inventory`** (`orchestrator/adapters.py:197-199`) builds `request_context`
   from `IntakeReport.stakeholder_id` and `session_id`, which accept the same text, and
   `model_dump_json` then raises. `merge_inventories` embeds only counts, so it is not affected.
4. **The website command's `--namespace`, and the pipeline script's.** *(Found by Session 283's review while the
   GitLab adapter's own catch for the same text was being closed; the command reproduced by Session 283, the script by
   the reviewer.)* A command-line argument that is not UTF-8 arrives as a lone surrogate.
   `GitLabAdapter.create_project` now refuses it cleanly (a `RepoClientError`), but through the shipped entry points the
   adapter is never reached: `python -m model_project_constructor.agents.website ... --namespace $'a\xffb'` ends in a
   traceback, `TypeError: string contains surrogates` out of LangGraph's checkpointer (exit 1), and
   `scripts/run_pipeline.py --live --host gitlab` with `MPC_NAMESPACE` set the same way dies at its own
   `print(f"... Target: {repo_target.namespace} ...")` (`scripts/run_pipeline.py:634`, `UnicodeEncodeError` under a UTF-8
   locale), or, with `LANG=C`, in the checkpoint save (`PydanticSerializationError`, in `CheckpointStore.save`, before the
   website stage). `validate_namespace` (`orchestrator/config.py:360`) rejects a URL and nothing else, and the website
   command never calls it. Session 283's documents said, wrongly, that a surrogate namespace "now fails cleanly"; that is
   true of a direct call of the adapter only.

**Sketch, once ruled.** For 1, `DataRequest.model_validate_json(path.read_text())` rejects it before
any work runs (it changes the exception type for malformed JSON); a usage error, exit 2, is
`discover`'s shape. For 2, what is left is a custom client: `report.model_dump_json(indent=2)` in a `try` in `cli.py` (exit 1, nothing
written), or inside `DataAgent`'s assembly `try`. For 3, a field
validator on the two ids, or `validate_request_context` on the f-string. For 4, a check where the argument is read (a
usage error, exit 2, as for `discover`) or in `RepoTarget` or `validate_namespace`. **Needs an operator ruling
per channel** (reject or degrade; the exit status for `run`), which is why none was done inside
Session 267's one deliverable. The library check that exists now is
`discovery.validate_request_context`, and the CLI wires it as an option callback (`cli.py`,
`_check_request_context`).

### `run` crashes at the very end when a quality check returns a binary value that is not valid UTF-8

**Found by Session 267's review; reproduced; not fixed.** `ReadOnlyDB.execute` rows go into
`QualityCheck.raw_result["sample_rows"]` unsanitised (`nodes.py:159`). A BLOB that is not valid UTF-8
(`SELECT x'ff'` on SQLite) makes `report.model_dump(mode="json")` raise `UnicodeDecodeError` at
`cli.py:164`, after every LLM call has been made and billed: exit 1, no report written. A
`memoryview`, which is what psycopg2 returns for a PostgreSQL `bytea`, fails the same dump with
`PydanticSerializationError` even when its bytes are valid UTF-8 (that second case was reproduced
against the model, not against a live PostgreSQL). `bytes` that are valid UTF-8, and `inf`, dump
fine. **Sketch:** make the sample rows JSON-safe in `make_execute_qc` before the `QualityCheck` is
built (hex for `bytes` and `memoryview`), or build it, try the dump, and on failure record the check
as `ERROR` with the reason, the way the existing `db.execute` failure path does. **Small, but a
choice between the two, so an operator call.**

### Seven more routes can still put database, driver or exception text on a terminal or in a report

**Routes 1 to 3 of Session 269's list closed in Session 270** (the connect error `discover` let escape as a
traceback; the "database unreachable" concern; the quality-check and baseline SQL errors): all go through
`db.safe_message` now, and the review of that change filed the rest. **Each of routes 1 to 7 was
reproduced by a lens and re-checked by two skeptics and none was fixed when filed; since then route 1's secrets half
closed (Session 271), route 7 closed (Session 274), route 5 closed (Session 279), route 9 closed (Session 280) and route 8 closed (Session 281). Route 8 was found by Session 274's scouting workflow and
measured there by one agent; Session 281 reproduced it through the real command and script before changing anything. Route 9 was found by Session 279's review and reproduced by probe.** What each was reproduced on: a real SQLite file where the
route allows it, otherwise a **simulated** driver (a fake SQLAlchemy dialect whose DBAPI error carries what
PostgreSQL echoes of a role name), so no route below was reproduced against a live PostgreSQL, MySQL,
Oracle or SQL Server.

1. **An unparseable `--db-url`** (`db.py:538`, in `sql_dialect_from_url`'s WARNING). `redact_db_url(url)`
   goes through `%s` and nothing in it replaces a control character: 1 ESC and 1 BEL on stderr from the
   operator's own argument, exit 0. **Nit** for the control codes. **Its secrets half closed in Session 271.**
2. **SQLAlchemy's own emissions.** (a) The reflection warnings ("Did not recognize type '%s' of column
   '%s'" in the PostgreSQL, MySQL, Oracle and SQL Server dialects; SQLite's foreign-key-signature
   warning) go through Python's `warnings`, not the logger, so nothing in this package touches them.
   Reproduced end to end on SQLite (a case-mismatched foreign key on a table with a control-character
   name: 2 ESC and 1 BEL, exit 0); the unrecognised-type warning only at the `PGDialect` level. (b)
   **Found by Session 270's review:** when a driver raises on rollback or close at pool return, SQLAlchemy
   logs the whole exception, traceback included, on its pool logger ("Exception during reset or
   similar"). No handler is configured anywhere in the repository, so Python's last-resort handler prints
   it to stderr raw: the probe's own WARNING and `discover`'s `error:` line are clean and the same text
   appears a second time unredacted beside them (simulated, with a `PWD=hunter2` in the message).
   **Fix for both:** a `warnings` filter or `catch_warnings` around the probe, and a logging filter on the
   `sqlalchemy` loggers that runs the record through `safe_message` and drops `exc_info`.
3. **The persisted inventory** carries table, namespace and column names and `relevance_reason`
   verbatim. The file is safe to `cat` (`json.dumps` escapes them), but a consumer that loads it and
   prints them gets live ESC and BEL (6 ESC and 3 BEL measured). Nothing in the repository prints
   them, and no test pins `ensure_ascii`, so a later `ensure_ascii=False` would write raw DEL and C1
   characters. **A design call:** scrub names (changing identifiers a consumer joins on) or record them
   faithfully and say so.
4. **The operator's own `--output` path** is echoed raw by `cli.py:165,268,311,323`. Not database text.
   **Nit**, arguably not a defect.
5. **Exception text that is not the database's, written to the same sinks raw — CLOSED in Session 279.**
   *Found by Session 270's review (measured; not database text, so outside the class `safe_message` was written
   for, and the same defect on the same sinks).* `nodes.py`'s baseline collection wrote `caveats=[f"LLM
   baseline-query generation failed: {e}"]` and `DataAgent.run` wrote `f"graph crashed: {e}"` into
   `data_quality_concerns` and the summary: a raw LLM or SDK exception, whose text is a gateway's reply or an
   upstream error event. Session 278's review showed the key reaches `DataReport.json` through a gateway that
   echoes it; Session 279 reproduced that through the real script before changing anything. **Fixed:** both sites
   write `db.safe_class_name(e)` (the class name, or `<unprintable>`), not the planned `safe_message(e)`, which
   leaves a bare `sk-ant-` token and `Authorization: Bearer <key>` (measured). Held at each site by its own
   test, and end to end by `tests/scripts/test_run_pipeline_data_error_text.py` (the real script) and
   `tests/agents/data/test_gateway_error_text.py` (the real client and SDK). **The cost** is filed with the
   intake runner's, under *The scripted intake stops for four reasons* below. **Still open from this route:** the
   review's guard idea, a small AST test that fails on any f-string interpolating a bare exception name in
   `nodes.py`, `agent.py` and `cli.py` unless allow-listed, which would stop new routes arriving raw; not built.
6. **The website templates are an unguarded sink.** *Found by Session 270's review.* Routes were fixed at
   the producer, and `templates.py` (around `:421`, `:530-533`, `:758`, `:767`) writes the summary, the
   confirmed and unconfirmed expectations, the caveats and the concerns raw into committed markdown, so
   the guarantee holds only for a `DataReport` made by the fixed producer: a checkpoint written before
   Session 270 and resumed (`determine_resume_point` returns the website stage for a `COMPLETE` report,
   inferred, not run), a report from another producer (`website run --data <any DataReport JSON>`), and
   the LLM-written fields, which are always raw. A raw ESC and BEL in a report's concerns, caveats and
   summary reached `analysis/02_data.qmd`, `analysis/06_implementation_plan.qmd` and
   `reports/data_report.md` (measured). **Fix:** either say the guarantee is the producer's, or a one-line
   sanitiser in the templates for report-derived strings, which makes the producer fixes defence in depth.
   *(Session 279's review: `render_reports_data_json` writes the whole `DataReport` into `reports/data_report.json`,
   so up to five sample rows of every quality check, each `result_summary` and the inventory's producer notes are
   committed as well; a sanitiser has to run over that dump, not only over the four rendered fields.)*
7. **Repo-host failure text — CLOSED in Session 274** (commits `043af67`, `b4480e3`, `b5d7ee7`, `f18639d`,
   `0f3508b`, then the review's fixes `32292f0`, `69303d1`, `58b21ba`).
   A host or proxy that echoed the request headers in an error reply (a debug gateway, an echoing reverse proxy,
   a misconfigured firewall page) put the access token in `failure_reason`, which the website command printed and
   wrote to `-o` and the pipeline script printed and saved in `RepoProjectResult.result.json`; a malformed reply
   did the same through `h11`'s quotation (`illegal header line: bytearray(b'PRIVATE-TOKEN glpat-...')`); a body
   of ESC `[2J` and BEL reached the script's terminal raw; a megabyte body went in whole. Both adapters now leave
   through `scrubbed_errors` (`agents/website/_host_text.py`): every `RepoClientError` that leaves
   `create_project` or `commit_files` has the token removed by value (as written, and as a JSON body, `h11`'s
   bytes repr, a Python `repr` and the repr of a longer message, an HTML page and a URL write it, two levels
   deep), each control character turned into a space, one line, cut to 1,000 characters (a one-line notice of
   about 40 more follows a cut), and no exception chain behind it; and a body is read through `response_text`,
   because `response.text` raises on a body that is not in its declared charset (a plain `UnicodeError` on Python
   3.11 and 3.12, which CI runs, and `UnicodeDecodeError` on 3.13) and on a charset that is not a text codec
   (`undefined`, `rot13`, `hex`, `zlib`, `idna`...): the matrix of 80 replies found the first, the review the
   rest and that CI's Python differs from the one the work was done on. Held by
   `tests/agents/website/test_host_text.py`, `test_host_failure_text.py` (every request of GitLab's sequence and of
   GitHub's two, organisation and personal account, answered in turn by eight hostile replies on a real socket,
   plus a transport error in three classes) and `test_host_failure_end_to_end.py` (the real command and the real
   script; stdout, the `-o` file, the checkpoint directory). **Not closed, and not part of this route:** the
   token a run before Session 274 already saved (`TROUBLESHOOTING.md` says how to find it and to rotate it); an
   echo the host altered (cut short, characters inserted, only some escaped, base64 or a hash: the party that
   echoes already holds the token, so this is the limit of an innocent echo); a second credential (userinfo in
   the host URL travels as `Authorization: Basic base64(user:password)`; see the API-key item below); an
   exception that is not a `RepoClientError`, which left no result and let `--resume` create a second project
   (**closed in Session 275**: the orchestrator saves a FAILED result for any exception, and for an interrupt); and a `RepoClient` that is neither adapter, though the registry-wide test goes red for a
   registered one whose protocol methods do not carry `scrubbed_errors`'s marker.
8. **The repository host's success values, printed raw — CLOSED in Session 281** (`ab71441`, `24e6091`, and after the
   review `1f205ea`, `2e759ae`; tests `d132f1e`, `71c5ff8`). *Found by Session 274's scouting workflow and measured there
   by one agent; Session 281 reproduced it first, through the real command and the real script against a socket.* The
   project address, project id, default branch and commit id are the host's words, and went (1) to the website
   command's `Project:` and `Commit:` lines and the script's `Project:` line raw (the command's `echo` strips a CSI
   sequence when stdout is not a terminal, but an OSC title sequence, `ESC c`, a bell and the C1 controls passed; the
   script's `print` passed everything; the command's `-o` file is JSON with every non-ASCII character escaped, so it
   was safe to `cat`), (2) into `RepoProjectResult.result.json` (pydantic escapes the C0 controls and writes DEL and
   every C1 control raw), (3) back out of that file on `--resume`, where `json.loads` turns the escapes into real
   control characters again, and (4) for the id and the branch, into the next request's path, where a C0 control or
   DEL made `httpx.InvalidURL` escape from `commit_files` (the website command ended in a traceback, after the host had
   already made the project; a C1 control is percent-encoded and sent). A lone surrogate in the address or the sha
   made the graph's checkpointer raise `TypeError` before anything was printed. **Fixed:** `create_project` and
   `commit_files` of both adapters leave through `scrubbed_values` (`_host_text.py`), the return-side twin of
   `scrubbed_errors`: `scrub_host_text` over the four values with the adapter's own token (each control character a
   space, one line, 1,000 characters and a notice, a lone surrogate U+FFFD), a new object each time, `files_committed`
   (the caller's own paths) left alone, the secret read inside a guard (every field `<unprintable>` without one), a
   `TypeError` for any other result type, and a registry-wide test that every registered host's adapter carries the
   marker on every protocol method. `--resume` of a finished run scrubs the address it reads back, which no adapter can
   reach, with room for the notice so an address the adapter cut prints as saved. **The review** (5 lenses, 2 skeptics
   per finding, 37 agents) found no host text reaching a terminal from the shipped adapters; it found that the
   surrogate's first replacement, `?`, started a query in a request path (a GitHub id with one then named the real
   repository and crashed with `KeyError`; the fixture router had matched the raw target, `?` included, and now routes
   on the path), a false count on `--resume` for a cut address, an unguarded secret read, and docs that overstated what
   becomes of an id; all fixed. **Why the adapters, and not the three prints or the nodes:** the prints do not reach the
   id, the branch or the saved file; the nodes are where every `RepoClient` funnels but hold no token, and Session 275's
   crash-resume test modelled a host that echoes it as the project id (that case now lives in
   `test_host_success_end_to_end.py`). **What it does not do:** (a) a `RepoClient` that is not one of the two adapters is
   not scrubbed (the limit `scrubbed_errors` has; a test states it); (b) nothing rewrites a checkpoint already on disk,
   which `cat` can still show DEL and C1 controls from (whether a terminal acts on the UTF-8 form was not measured), and
   `--resume` does not remove a token from one, since it scrubs without the token; (c) a cleaned id is a different
   string: a control code at an end just disappears (`42` and a bell is `42`, the real project), one inside names no
   project and the commit fails as any other does (retried three times), and one made of nothing but control codes
   becomes empty and is sent empty (a branch so becomes `""`, where a missing branch becomes `main`); the project is
   already made in every case; (d) the cut and its notice apply to an address and a sha as to any host text (pinned by
   a test; no real value is 1,000 characters); (e) a run of whitespace, a non-breaking space or a Unicode line
   separator inside a value becomes one space, so a branch whose name holds one would be changed (git allows it; none
   was seen); (f) a GitHub commit sha that is not text now comes back as its text, where it was a pydantic error; (g) a
   value an adapter reads and uses itself is not on what it returns: closed in Session 282 except the unquoted id and
   branch in a path, filed below as *The id and the branch go into request paths unquoted*. Held by `tests/agents/website/test_host_success_text.py` (every field, every kind of
   hostile text, all three host sequences, the token, the registry), `test_host_success_end_to_end.py` (the real
   command and script, the round trip through `--resume`, an id with a control code, a token echoed as the id),
   `tests/scripts/test_run_pipeline_resume.py` (the resume print's own scrub, its fallback and its room) and
   `test_host_text.py`, and by a mutation check of 21 mutants of the fix and the review's fixes, all caught.
9. **`DataAgent.run` could still raise: the report was assembled outside its `try` — CLOSED in Session 280.** *Found by
   Session 279's review (a probe by one lens; two skeptics reproduced it, one calling it a nit and one low).* Only
   `self._app.invoke` was guarded. `_assemble_complete_report` builds `PrimaryQuery` objects whose
   `expected_row_count_order` is a `Literal`, zips the specs, quality-check groups and datasheets with `strict=True`,
   and builds the `DataReport` itself, so a model reply with a value outside the `Literal` or a different number of
   quality-check groups than primary queries (the two the shipped clients can produce), or, from a custom `LLMClient`, a
   summary that is not text, made `run` raise instead of returning `EXECUTION_FAILED`,
   against `agent.py`'s module docstring and `packages/data-agent/USAGE.md`. Session 280 measured it through the real
   script: exit 1, a traceback on stderr that quoted the model's reply (pydantic's `input_value`), no status line and no
   `DataReport.json` in the checkpoint directory. **Fixed:** the call sits in the same kind of handler as the graph's
   and writes `report assembly failed: ` and `db.safe_class_name(e)`. Held by the `"assembly"` arm of `SITES` in
   `tests/agents/data/test_data_agent.py` (the four tests the other two sites have, and that no guard swallows an
   interrupt) and the three real causes through the real assembly, and end to end by
   `tests/scripts/test_run_pipeline_data_bad_reply.py` (the real script, client and SDK, a socket). **The cost** is the
   same as the other two sites' and is filed with them, under *The scripted intake stops for four reasons* below, and it is smaller
   here: through the shipped clients two causes give two class names (`ValidationError` the row-count order,
   `ValueError` the group count).

Left out on purpose: the Unicode format characters (`Cc`'s neighbour `Cf`: bidirectional marks,
zero-width characters, the tag block; 170 on Python 3.13) are not scrubbed. They are not the escape
and control codes this was about, and scrubbing them would split Persian and emoji sequences. Whether a
given terminal reorders text on them was not measured.

**Cost:** route 2(b) is small and needs no ruling; 6 is one decision then one function; 3 is an
operator call; 1 and 4 are nits. (Routes 7, 5, 9 and 8 closed in Sessions 274, 279, 280 and 281, so five remain:
1, 2, 3, 4 and 6. The title keeps the count at filing.)

### The id and the branch go into request paths unquoted, and one wiki sentence is now imprecise

**Residue of *An adapter puts a value the host sent into its next request, and the request cannot be built*, found by
Session 281's scouting and review and closed by Session 282 except for the points below.** An adapter reads a value
from one reply and writes it into the next request, where route 8's scrub (on what a method RETURNS) cannot reach it.
`httpx` refuses to build some of those requests, and the refusal was an exception that is not an `httpx.HTTPError`, so no
adapter `except` caught it and the run ended in a traceback, possibly after the host had made the project. Session 282
made `RepoHttpClient.build_request` (`_http.py`) turn `InvalidURL` and `ValueError` (which holds `UnicodeEncodeError`)
into an `httpx.LocalProtocolError` with a fixed text and nothing chained behind it. The adapters catch that as any failed
call, so these now fail as a `RepoClientError`: a C0 control or DEL, or a lone surrogate, in GitHub's `parent_sha` (a
path; any `httpx`); a lone surrogate in GitHub's base-tree, blob, tree or commit sha or GitLab's group id (a JSON
body; `httpx` 0.28 only, since 0.27 escapes it and sends it), **and a `NaN` or an infinity there until Session 285,
which refuses them by field name before any request is built, on every `httpx`** (`the reply has no usable "sha"`; a
GitLab group id then fails at the group lookup and not at `create_project`); and a non-ASCII cookie
a host set, after which the client refuses every later request (permanent for that adapter). What the operator sees
differs by site: GitHub's commit sites are attempted three times, with a 1 s and a 2 s wait, and the run ends
`repo_error_retry_exhausted` with the repository already made; GitLab's group id fails at `create_project` (`repo_error:
create_project failed ...`), before anything is made, and is not retried. **The filed fix said to extend the client's
`send` override. That cannot work:** the refusal is raised by `build_request`, before `send`, which the traceback shows,
so the override is `build_request`. Held by `test_repo_http_client.py`, `test_host_reuse_text.py` (a real socket that
records what reached the host, so a refused request is shown to be ABSENT and not sent with something cleaned out) and
two end-to-end tests (the real command and the real script), and by a mutation check of 16 mutants, all caught. The four
strict expected failures (`GITHUB_REUSES_THE_SHA`) are gone: those runs now FAIL cleanly, which is the outcome the new
tests hold.

**Session 283 closed the three more that Session 282's review filed here** (`e265f8c` and `8cde06f`, `f445c5d`, `ee8fec0`,
then the review's corrections), each with a test that failed first. (a) *A reply nested very deeply.* `json` raised
`RecursionError` out of both adapters' `_parse_json` and, which the filing did not list, out of both `_is_name_conflict`
(GitHub reads a 422 body, GitLab a 400 or 409), from a depth that depends on the interpreter (measured by bisection:
995 levels on CPython 3.11, 9,998 on 3.12, 9,999 on 3.13, 116,211 on 3.14); and a value nested a little under that
parsed and then could not be written into the next request (`json.dumps` fails at 994, 9,997, 9,998 and about
104,600), a window of one level on 3.11 and about 12,000 on 3.14. A catch in `_parse_json` would have closed the first
and left the second, so `_host_text.reply_json` is now the one reader of a reply: it turns the `RecursionError` into a
`ValueError` and refuses a reply nested more than `MAX_REPLY_NESTING` (64) levels, which does not depend on the
interpreter. **The limit is a choice the operator was not asked, and it has a cost:** it refuses a reply whose deep part
nothing reads (at `6075853` a `201` with an unused field 100 levels deep completed), and for a `2xx` the project may
then exist while `failure_reason` says only `repo_error: ... invalid JSON body: the reply nests more than 64 levels
deep`, with no project address (Session 285 added the warning that a project may exist, to this and to a `201` with
malformed JSON, which always did the same). The real replies measured nest at most 5 levels (GitHub's and GitLab's
own, live, and GitHub's published examples), so 64 leaves a margin of more than ten; a narrower design (catch at the
read, check the six values written back) would have changed no working reply and was not taken because those checks
were the wrong-shape item. **Session 285 made them:** every value written back is now a non-empty string or, for
GitLab's ids, an integer, so no nested value can reach a request through an adapter. **That does not make the narrower
design one catch away** (Session 285 first wrote that, and its review measured it false): on Python 3.14 a reply nested
100,000 levels parses and `str()` of it raises `RecursionError`, and both adapters' name-conflict checks run `str(body)`
on a `4xx` body while both read the default branch with `str()` on a `2xx`, so dropping the limit needs a guard at those
three places as well as the catch. The limit's cost (a reply whose deep part nothing reads is refused) stands until the
operator rules on it. (b) *A lone
surrogate in the GitLab namespace* is a `RepoClientError` ("group lookup failed for ...: the namespace holds a
character that cannot be written into an address") where `quote` raises it, **for a direct call of the adapter only:**
the website command and the pipeline script end in a traceback for such a namespace before the adapter is reached
(*Three more channels can still write a file that will not reload*, point 4). (c) *A redirect `httpx` cannot build.*
`httpx` builds the request a 301, 302, 303, 307 or 308 asks for even when told not to follow it. A fuzz of 60,000
random `Location` values found three classes of error leaving `send`, not the one filed (`InvalidURL`, `idna`'s errors
and a plain `ValueError`), and `InvalidURL` also for `mailto:x` or `urn:x`, which a real host can send and which is far
easier to meet than a 65,500-character address. A catch in `send` would also have hidden a `ValueError` from the
transport, so `RepoHttpClient._build_redirect_request` (a private method of `httpx`, on 0.27.2 and 0.28.1, held by a
canary test that fails if it is renamed) converts them to an `httpx.RemoteProtocolError` with a fixed text; a response
hook that drops the `Location` is the public-API alternative, not taken (a caller that follows redirects would lose
them) and the fallback if a release renames the method. Held by `test_host_reply_nesting.py`,
`test_repo_http_client.py` and the pipeline tests, by a mutation check of 24 mutants (all caught; the two the review
found, on 3.14 and for a leaked message, since killed), and by the touched test files run by hand on Python 3.11, 3.12, 3.13 and 3.14 and on
`httpx` 0.27.2.

1. **The id, the branch and GitHub's `parent_sha` go into paths unquoted** (`gitlab_adapter.py:168,185`;
   `github_adapter.py:197,207,215,227,240,250,264`, `:215` being the parent; the namespace is quoted, at
   `gitlab_adapter.py:104`; numbers as of Session 285): `/`, `?`, `#` and `..` survive any scrub (an id of `1/../../x` is normalised by `httpx` to
   `/api/v4/x`, measured at the `httpx` level by Session 281's scouting). The host already holds the token, so this is no
   new capability: a nit. Quoting them is the fix, and it changes what is sent to the host: an operator call.
2. **A wiki sentence is now imprecise:** `docs/wiki/model_project_constructor/Extending-the-Pipeline.md:106` says the id
   is host-opaque and callers pass it back unchanged; the adapters hand back a scrubbed id (identical for every real
   one). **Not edited, because any commit that touches `docs/wiki/` publishes it.** An operator call, with the two
   logging pages filed above.
3. **CI runs `httpx` 0.28.1 only** (the lock); `pyproject.toml` admits `>=0.27`. The `httpx` 0.27 half of the new tests
   (the lone-surrogate body cases skip there; the path, cookie, nesting, redirect and, since Session 285, `NaN` and
   infinity cases run) is run by hand with `uv run --with
   httpx==0.27.2 pytest ...`, which Session 282 did (336 passed, 44 skipped) and Session 283 did for its four touched test
   files and the neighbouring `test_host_reuse_text.py` (251 passed, 44 skipped on the final tree). Session 283 also ran those five on Python
   3.11, 3.12 and 3.14 (295 passed on each, in separate
   environments: `UV_PROJECT_ENVIRONMENT=<dir> uv run --frozen --extra agents --extra ui --extra dev --python 3.12
   python -m pytest ...`, since a bare `pytest` there is whatever is first on the `PATH`); CI runs 3.12.3 only. Related
   to the item *CI tests one Python* below, which is about the interpreter.

### Running the pipeline on a made-up company found defects in the tool and in the project it scaffolds

**Found by Session 286, by running the whole pipeline keyless on a fictitious insurer (`examples/larkspur_mutual/`;
its `README.md` carries the full list, each with how it was learned: *ran*, *read* or *review* — an independent reviewer
ran or read it, a second could not refute it, and Session 286 has not re-run it).** The run itself worked end to end
(`COMPLETE`, 55 files, 14 quality checks of which 11 pass). Point (1), `ReadOnlyDB` not
being read-only, was fixed in Session 288 and removed, and what that fix left is its own item below; point (2) was fixed in
Sessions 290 and 293 and what it left is its own item below; point (3) was fixed in Session 292 except what its text below
still lists. The other numbers stay because Session 286 cites them. In the order
Session 286 would take them (an estimate, not a measurement):

**(2) The scaffold's own defects: fixed in Sessions 290 and 293 (read; ran for the fixes).** Session 290 made the project
the tool writes pass its own tests, `ruff check` and `ruff format --check`. Session 293 fixed the rest of what this point
listed, each held by a test that a mutant fails and run for real on a generated project: the text that said governance, datasheets
and the fairness package were still to come ("Phase 4B") and the `src/fairness/` path; the `governance` CI job, which only
parsed JSON and ran after `test` on GitLab (it now runs `governance/check_governance.py` in the `lint` stage, from both CI
files and the pre-commit hook); Jupyter for the notebooks (a `notebooks` extra and a README section); the ruff floor and the
pre-commit pin (one `RUFF_VERSION`); and a project name that is a Python module's name (`_model` is appended). The
`CHANGELOG.md` entries tagged S293 give the reasoning; what these left, and what the review found, is the next item.

**(3) `--host` and `MPC_HOST` could disagree about which token to send; fixed in Session 292 except one part (read, then
run).** `scripts/run_pipeline.py` took the token from the settings (which follow `MPC_HOST`, default `gitlab`) and built
the adapter from `--host`, so `--host github --live` with `GITLAB_TOKEN` set sent that token to `api.github.com`, and
the mirror (`MPC_HOST=github --live` with no `--host`, the documented setup) sent the GitHub token to `gitlab.com`.
Now `resolve_host` uses whichever is given, `gitlab` if neither, and refuses a `--live` run whose two differ (the
operator's ruling); `build_website_runner` reads the token for the host it is given. **Still open:** `MPC_HOST_URL` is
read for whichever host is chosen, so an address meant for the other host (a self-hosted GitLab's, with `--host github`)
still receives that host's token. Two fixes: one address variable per host (each address then belongs to its host by
construction, at the price of a new variable and a migration for every `MPC_HOST_URL` user), or refusing an address the
host's own default does not match (which cannot tell a legitimate enterprise address from a wrong one, so it would also
refuse every self-hosted instance). **Operator call**, a nit while the operator sets `MPC_HOST_URL` and `--host`
together.

**(4) The GitHub live path has never been run against a real host (audit R7).** The empty-repository failure is fixed
(`auto_init`, Session 329); whether a real GitHub accepts the whole commit sequence is unproven. **Operator call:**
settling it needs a live run against a throwaway account.

**(5) What the interview learns about the data is not passed on (read).** `adapters.py:130` sets
`data_quality_concerns=[]` and `:33` fixes `time_range` at "last 5 calendar years of historical records", whatever
the stakeholder said. The baseline reaches the scaffold as a bare float with no window and no caveat, and its SQL is
saved only inside `data_report.json` (review).

**(6) No route from a finished interview into `scripts/run_pipeline.py` (ran), and the web UI exports nothing as a
file (ran).** None of its 13 flags takes an `IntakeReport`; the UI keeps the report in its session database and
serves it at `/sessions/{id}/report.json`; `model-intake-agent --anthropic` exits 2 ("not shipped in Phase 3A"). The
programmatic `run_pipeline` call, and a hand-placed checkpoint envelope with `--resume` (read; since Session 330
with `--llm data`), do work. **Operator
call:** build the bridge, or document the API route.

**(7) A failed quality check carries no count (ran).** It records `row_count: 0` and `sample_rows: []`, so a report
that says a check failed cannot say how many rows violate it (the example's database holds 173, 1,226 and 9). The
"returns a row means pass" convention in `execute_qc` is the cause.

**(8) Smaller (review or read):** the target definition and the 12 candidate features appear in no human-readable file
of the scaffold; at risk tier 3 no `regulatory_mapping.md` is emitted, so the NAIC mapping shows only in the
checkpoint; the stakeholder's request for a review of who gets the fast track is reduced to booleans in the governance
files; importing `model_project_constructor.ui.intake` opens `./intake_sessions.db` as a side effect (`app.py:277`).

**(9) Nothing runs the example.** It is not in `tests/` or CI, so the figures in its README are observations that will
go stale. `run_example.py` does stop if the database no longer matches the counts its datasheets quote. **Operator
call:** a smoke test (about 2 seconds, needs the `ui` extra) or leave it as documentation.

### What the scaffold still gets wrong after Larkspur point (2)

**Left by Session 293**, whose scouting and independent review (four lenses and an end-to-end run, two skeptics per finding)
found these. None stops a generated project passing its own checks. Each was reproduced (ran) unless marked. In the order
Session 293 would take them (an estimate, not a measurement). Points (1) to (3) and (7)(a), (b), (c), (e) and (g) are fixed or settled (Sessions 294 to 296, 301, 302, 310, 312 and 313; each in its `CHANGELOG.md` entry); their numbers stay so that the records that cite them still resolve:

**(1) Governance documents that cited files, datasheets and a plan section the project does not have, and a notebook line that
named a module wrongly. Fixed in Session 310**, as the operator ruled in Session 309 (the `CHANGELOG.md` entries tagged S310,
"the scaffold's governance documents cite only what the project has" and "a guard for the scaffold's citations"). The measured
defects, the five ruled parts with their costs and the scouting lane's figures are in this item as it stood at `c813e30`
(`git show c813e30:BACKLOG.md`).

- **What was done:** the `CHANGELOG.md` entries tagged S310 (and `c813e30`, above) have the five parts, the counts and the diff of the generator's output.
- **Declined, so it is not filed again.** Emitting the three plan files at tier 4 (tiers 3 and 4 become identical, +3 files, the
  generated check's tier table and `test_governance.py:388` change, four wiki pages go stale); static "from tier 3 upward" wording
  in the two documents (nothing can check it); naming the repository for the plan, or shipping a `governance/README.md` in every
  project (+1 file at every tier); naming the notebook's file path instead of its module (leaves a `<package>` placeholder);
  a tier-4 and a tier-2 variant in `test_scaffold_runs.py` (about 26 tests each; alone it catches none of this); and leaving any
  of it.
- **Still true.** The guard reads a backticked token in an `.md` or `.qmd` file only if it has no space and a slash or one of nine suffixes
  (so `uv.lock`, `.gitignore` and `Makefile` are not read, nor is a markdown link, a bare-text path or text in a code fence)
  and skips a token containing `<`, so the model card's `data/datasheet_<query>.md` placeholder is held by the check for the word
  "datasheet" (the fourth rule, over all 16 projects, and the word-level test in `test_scaffold_runs.py`, over its eight
  scaffold variants, none at tier 4). Four (file, token)
  pairs are named by design and allowed: the README's `_quarto.yml`, and `review.md`, `artifacts/` and `signoffs.yaml` in the
  audit-log README. Files written after `build_governance_files` (`analysis/`, `tests/`) are not in the set; the two documents
  cite only `analysis/` and `reports/data_report.json`, which every project has. A search of the wiki for the old
  citation text finds no "Required for tier" and no `data_loading.load_primary`, and two lines that say "per architecture-plan §8"
  as the history of the module (`Changelog.md:164`, `Evolution.md:115`), which do not quote the generated text.
- **Ruled in Session 311 (the three calls point (1) left open; each the recommended option at a picker, and the operator
  allowed two wiki sentences to be edited: see (i), where one of them turned out to be true). All three are fixed: (iii) in
  Session 312, (i) and (ii) in Session 313** (the `CHANGELOG.md` entries tagged S312 and S313; the ruling as it stood, with the
  lanes' figures: `git show 9e5f3e4:BACKLOG.md`).
  **(i) The model card names the documents, by title. Fixed in Session 313** (the `CHANGELOG.md` entries tagged S313): when a declared framework's entry in the scaffold's map names documents the file set lacks, one line after `- Regulatory frameworks:` names them by title, never by path; 26 of the 64 cells get it, a test pins that. `examples/larkspur_mutual/README.md` and `Governance-Framework.md` line 85 follow; point (8) of the item on the made-up company still says the NAIC mapping shows only in the checkpoint, which stays true of the mapping, and is not edited. *Cost accepted in Session 311, still true:* prose, not a list; the manifest still shows `[]`
  for a known framework that lost every file, as for an unknown one (EU or GDPR at tier 3 or 4 with `affects_consumers` false:
  6 of 64 cells, none of the 9 reports). *Declined, so not filed again:* a mapping file at tiers 3 and 4 (+1 file in 28 of 32
  cells, the check changes, and at tier 4 the EU entry would list the mapping itself, so an omitted framework looks covered);
  refusing the project (26 of 56 framework-bearing cells and 5 of the 9 reports, Larkspur among them, would be refused); a
  framework raising the depth to tier 2 or driving each document, so that tier stops fixing the file set (framework-conditional
  forms of what Session 310 declined unconditionally); a manifest field (a public schema, and an old strict reader rejects a new
  result); documentation only.
  **(ii) The trigger stays; the file states its scope. Fixed in Session 313** (the `CHANGELOG.md` entries tagged S313): the EU file's header says it is written for every consumer-facing project and applies only if the model or its output is used in the EU, and a yes/no line answers whether an EU framework is declared, read from the framework map with no declared name printed. The scope sentence is my wording: a compliance owner should confirm it. *Measured when ruled:* the file is written iff
  `affects_consumers` and the generated check demands it on the same condition; the intake captures no jurisdiction; 5 of the 7
  consumer-facing blocks in the repo's YAML and JSON files declare no EU framework. *Cost accepted, still true:* a US-only
  consumer project still gets the file and cannot delete it without failing its own check; a project declaring EU or GDPR with
  `affects_consumers` false still gets none. *Declined, so not filed again:* the file only when `affects_consumers` and an EU
  framework (32 of 256 cells lose it, the check must change with it, 6 files and 9 failing tests, 7 wiki lines go false, and a
  free-form framework name becomes the scope signal, which the prompt never defines); an intake field `eu_deployment_in_scope`
  (15 files, +94 -18, the intake prompts, a schema-version question, one of the 20 questions, unvalidatable offline); the
  framework alone driving it (128 of 256 cells change); correcting the plan line only.
  **(iii) `WebsiteAgent.run` revalidates the report. Fixed in Session 312** (the `CHANGELOG.md` entries tagged S312; the ruling's figures: `git show 9e5f3e4:BACKLOG.md`): a report altered after validation returns the precondition `FAILED` result (`precondition_failed: intake_report_invalid=` and the dotted paths of the invalid fields, never a value) before the host is asked anything; 20 tests, 16 failing on the old code. *Cost accepted in Session 311,
  still true:* a direct call to the public `build_governance_files` still gets a silent tier 4, and a missing `risk_tier` still
  defaults to tier 4; the new FAILED result carries the placeholder manifest (`tier_4_low`, `tactical`), as every precondition
  failure does; the check is not strict, so a coercible wrong value passes (`affects_consumers="false"` after
  `model_copy(update=...)`) and the state is built from it (the last of those tests pins both).
  *Declined:* also making the builders raise `ValueError` (+74 lines in 3 files, a new exception on the public
  `build_governance_files` export, and its wiki excerpt, `Extending-the-Pipeline.md`, goes stale, which publishes); an unknown tier
  ranking most severe (the generated check would still read it as tier 4, so two copies of the rule disagree); a logged warning;
  a tolerant `_website_failure` (it saves a result but the orphan project stays); `validate_assignment=True` on the schema base
  (measured, not shown at the picker; it does not stop `model_copy(update=...)`); documentation only.
  **Found on the way, not ruled** (reproduced by the blast-radius lane; I read the code for the last three): tier 4 drops the cycle-time monitoring cadence without a word
  (`ongoing_monitoring.md` starts at tier 3); a framework name the map does not know (`GDPR`, `sr_26_2`) gets `[]` at every
  tier, and `regulatory_frameworks` is an unvalidated `list[str]`; the intake agent turns the two flags into booleans with
  `bool()` (`anthropic_client.py:451-452`), so a model reply of `null` or `0` silently drops the EU file and the fairness
  scaffolds and any non-empty string, `"false"` included, adds them; `render_ongoing_monitoring` defaults an unknown cycle
  time to "Quarterly review" and never says it fell back (the file prints the declared value on the line above); the agent's
  precondition FAILED result (`_precondition_result`, `agent.py`) carries a placeholder manifest (`tier_4_low`, `tactical`)
  whatever the intake said, while the graph's FAILED results and the pipeline's `_website_failure` carry the intake's own.
  *Figures: the `CHANGELOG.md` entries tagged S311.* By design, not defects: the README's `_quarto.yml`, the audit-log README's sub-folder names and the generated check's tier table.
  **Found by Session 312, not ruled** (each re-run by me): the data report is not revalidated (a bad `queries` after
  `model_copy` still gives `COMPLETE`); a report whose dump itself raises (`created_at=object()`) still raises out of
  `run`, before any project exists.
  **Found by Session 313, not ruled:** the model
  card's new line starts "Documents the scaffold's framework map names ...", which can read as a verb, and says nothing of why a
  document is missing (the risk tier, or `affects_consumers` false); the EU file's yes/no line says nothing of what `no` means
  for whether the file applies (the intake records no jurisdiction); and dropping or reordering a document in the NAIC_AIS or
  ASOP_56 entry of the framework map, or reordering SR_26_2's, is seen by no test (only `regulatory_mapping.md` shows it, and
  none reads it). The model card still raises `TypeError` on a non-text entry in `regulatory_frameworks` (its `", ".join`, older
  than this).
  **Found by Session 315; fixed for the reports by Session 316 and for what the intake graph stores from a model's replies by Sessions
  317 (integers) and 318 (a lone surrogate, nesting past about 250 levels, an `Enum`, dataclass, model or deque holding a wide integer,
  an integer of more than 4,300 digits and nesting past `json.loads`' limit in a live reply: `_store` asks the serializer itself and both
  `_extract_json` copies name what the parser cannot read).** **Found by Sessions 317 and 318, not ruled:** a fixture with a number where
  text belongs (`load_fixture` checks no types); after a failed node a web UI session reads `not_started`, raises on every read
  (governance) or serves the unrevised draft (revise), the web UI answers HTTP 500 and the CLI prints a traceback; **a reply of the
  wrong shape** (`"model_solution": "text"`, `null`, a number, a list of non-text) **ended in a bare `TypeError` or `ValueError` out
  of `_build_draft` and `_build_governance`: closed in Session 320** (`protocol.coerce_field`; what each coercion accepts is unchanged).
  **Found by its review, not ruled:** (i) the builders still accept leniently what a reply should not hold, and the sweeps were measured
  through it (a pair list as an object, `"ab"` as two entries, `"false"` as true, `null` as `"None"`): an operator call and a
  re-measure; (ii) **a `risk_tier` outside the four aborted the governance sweep: closed in Session 323** (retried, then scored a miss; `governance_sweep.py` has the choices); (iii) the fixture client's other inputs (a block that is not a mapping, `qa_pairs` entries,
  `draft_after`, ids, a surrogate in an answer) and `load_fixture`'s YAML errors still end in bare errors; (iv) the OpenCode event
  parser catches only `JSONDecodeError` (a line with a 4,301-digit integer raises `ValueError`; the data agent's twin, `_iter_events` in
  `opencode_client.py`, too; both also split on `splitlines()`, so a reply holding U+2028, U+2029 or U+0085, which OpenCode emits raw, is lost: Session 325's review); (v) **the data agent's builders had the same defect: closed in Session 321** (`_coerce_field` in the
  wheel; all six builders, not the two the old item named; what each coercion accepts is unchanged, so (i) holds for them too).
  **Found by that session's review, not ruled, both older than it:** (vi) **`_CODE_FENCE` backtracked quadratically: closed in Session 324**
  (59 s at 100,000 characters; `tests/test_code_fence_is_linear.py`); (vii) **a lone surrogate in a text: closed in Session 325** for the five report-text builders (a custom client and
  `cli.py:164` are point 2 of *Three more channels*). **Found by Session 324's review, older:** (viii) `derive_file_stems`
  (`_file_stems.py:134`) is quadratic in names that fold to one stem (8,000: 5.6 s); (ix) `str()` of a nested list in `_texts` is
  quadratic in depth (50,000 levels: 0.57 s).
  The web UI (HTTP 500) and the CLI (a traceback) fail a node of any kind as before. Small,
  each; (i) is an operator call: `SqliteSaver` also JSON-dumps each write into the metadata, which refuses a dict key that is not text (a YAML date key) and a
  `memoryview` (only a fixture can make one); a nested `question` is checked up to two levels early (`ask_user` stores it again in
  an interrupt payload); langgraph-checkpoint and ormsgpack have no declared floor (the refusals exist from checkpoint 2.0.22 and
  ormsgpack 1.12, the new tests skip below that, and with checkpoint 2.1.2 beside ormsgpack 1.10 or 1.11 a lone surrogate still
  crashes in the interrupt payload); `_store` could take the serializer from the compiled saver (optional). **Found by Session 316, not
  ruled:** a check whose rows hold an integer (PostgreSQL `jsonb`) ends the data stage `EXECUTION_FAILED`; the wiki's
  `Schema-Reference.md` shows `int | None` (publishes on commit).

**(2) `regulatory_mapping.md` left out `eu_ai_act_compliance.md`. Fixed in Session 294** (the `CHANGELOG.md` entry tagged S294,
"the regulatory mapping is rendered from the files the project really emits"). The file is now rendered last, from the files the
build really holds. The fix proposed here (add that one path to the set) was measured and rejected: three files are written after
the mapping's old place, so it would have left `lcp_integration.md` and `audit_log/README.md` blind to any framework entry that
names them. **Still true:** the two groups of files written after `build_governance_files` (`analysis/` by `build_analysis_files`,
`tests/` by `build_test_files`) are not in the set, so a framework entry naming one would be dropped from the file while the
manifest, built from the committed set, listed it. No shipped entry names one; the comment above the final render says so.

**(3) A `"`, a backslash or a newline in a metric or query name broke the generated Python. Fixed in Session 294** (the entry
"a metric or query name is written as the Python string it is"). `json.dumps`, proposed here, was measured and rejected: it always
uses double quotes, which `ruff format` rewrites to single quotes for `a"b`, so the project's own hook would change the file on
its first commit. `_py_str_literal` picks the quote ruff keeps and spells every other character as `repr` does. What the same
names still do elsewhere is (7).

**(4) Names that shadow what the project imports.** A slug equal to a package the scaffold's test runner or code imports
(`pytest`, `pluggy`, `sklearn`, `sqlalchemy`) shadows it the way the standard-library names did and is not on the reserved
list (an open-ended class). A project NAMED like one of its own dependencies (`pandas`, `pytest`) writes `name = "pandas"` in
`pyproject.toml` and `uv lock` refuses it ("depends on itself at an incompatible version"); that fix is at `pyproject.toml`'s
`name`, not the slug. And two repository names can share one package name (`types` and `types-model` both give
`types_model`), which matters only if something later treats the registry's `model_id` as unique (nothing reads it today).

**(5) The generated project does not say what it needs (read; ran for the pre-commit part).** Its README names neither `uv`
nor `pre-commit`, and `pre-commit` is not in the dev extra, so the shipped `.pre-commit-config.yaml` cannot be installed from
the project (`uvx pre-commit` works, which is how Session 293 ran it). CI's lint job runs `ruff check` and not `ruff format --check`, so the formatter is enforced only by the hook. The
project ships no lock file, so each CI run resolves its dependencies afresh. A pre-commit mirror that lacks the `v0.15.10` tag
(or the `ruff-check` hook id) fails `pre-commit install`; the pin has no per-host setting, because nothing says a mirror is in use.

**(6) Wiki pages Session 293's changes made stale (they publish on commit, so an operator call; not edited).**
`Generated-Project-Structure.md` (`ruff>=0.5` at line 100, no `check_governance.py` in the tree, the per-tier file counts a file
short, the governance job and hook described as "schema validation"), `Development-Workflow.md` (line 80 tells the reader to run
`quarto render analysis/`, which fails without a `_quarto.yml`; lines 14, 91 and 99 call the governance check JSON
well-formedness), `Software-Bill-of-Materials.md` (`ruff>=0.5` at line 130, no `notebooks` extra, no hook pin),
`Governance-Framework.md` (the "always emitted" table at line 26 and the `~38 files` total), `Extending-the-Pipeline.md:168`,
`Worked-Examples.md` (lines 174-182 and 195: the tier-3 example is 40 files) and `Monitoring-and-Operations.md:113`.
`README.md`'s repo map and test counts do not list
`_governance_check.py` or `_reserved_names.py` (the existing item about hand-typed test counts covers the numbers).

**(7) A metric or query name reaches more places than the two Python lists (found by Session 294's scouts and review).**
`PrimaryQuery.name` is a bare `str` and `evaluation_metrics` a `list[str]`, so a report can carry any string. Session 294 made the
two Python lists safe; these are open:

- **(a) A path. Fixed in Session 296** (the `CHANGELOG.md` entries tagged S296, from "`_file_stems`" to the review's). The name
  was part of `queries/primary/<name>.sql` and `data/datasheet_<name>.md`, and `QualityCheck.check_name`, which this item did
  not name and which had the same hole, of `queries/quality/<name>/<check>.sql`. **The operator ruled at pickers: repair at the
  file name** (not reject in the schema, not refuse before the project exists), for both names and for duplicates.
  `_file_stems.py` turns each name into a stem: lower-case ASCII letters, digits and underscores, at most 64, `_file` after a
  Windows device name, `unnamed` when nothing is left. **A name that is already such a stem is its own stem**, so a report of
  such names generates byte-identical projects (768 generation cells, 35,520 files, compared before and after); names that fold
  together are numbered `_2`, `_3` in report order. The readable name stays in headings and in `reports/data_report.json`, and
  `PRIMARY_QUERY_NAMES` lists the stems, because `read_sql` reads `queries/primary/<name>.sql`. **What this item got wrong:**
  "replacing the model card" held only when the files are written in the order they were generated (the in-memory client and the
  Larkspur example script); both real adapters send them sorted, where the model card survived, and local git refuses a tree
  with `..` in a path (ran). What real GitLab and GitHub do with `..` was never measured, and the stems make it moot. A name of
  243 to 251 characters also crashed the generated governance check; at 252 or more the file could not be written at all and
  the old check reported no problem. **Not covered:** a name's effect on Markdown or Quarto (that is (e)); the lone surrogate
  (d); and `read_sql(query_name)` in the generated loader, which still opens whatever string a caller passes (it is no longer
  given a report's raw name).
- **(b) Quarto runs it. Fixed in Session 295** (the `CHANGELOG.md` entries tagged S295: the fix, the corrections its review
  forced, and the render test). It was not small. The proposal here, to neutralise the opening of an inline chunk, was measured
  and left most of it open. Rendered for real with Quarto 1.7.33: a line of three or more backticks and `{python}` is a cell that
  runs, in a notebook with no cell of its own (it needs its closing fence too, which can come from another field, from the
  template, or from a third single-line field); `{{< env NAME >}}` expands anywhere and `{{< include path >}}` splices a file in
  when it is the whole line; a second `---` block in the body is read as metadata and a `filters` entry in it ran. Twenty fields
  reach four notebooks (01, 02, 05 and 06; this item named three). `_quarto_markup.py` puts one zero-width space (U+200B) in
  front of the text Quarto's patterns need to see, and the four renderers call it first. The review then found two more ways in,
  both run against Quarto: the renderers `.strip()` a field after the neutraliser has run, so a field of ` ---` and YAML became a
  live block, and Quarto deletes `<!-- -->` comments before it looks for a block, so `---<!---->` is a `---` line. Both are
  fixed, and so are two that only a hand-built dict reaches (the template's backtick in front of two more in the review
  cadence; the `[:10]` cut of a date made after neutralising). **Costs a reader sees:** a field that starts with a brace, or a
  code span that opens with one, carries an invisible character, and so does a line that starts with a brace right after a bare
  fence; a `<!--` comment is shown as the text it is; a `---` alone on its line renders as a hyphen and an en dash, so it is no
  longer a horizontal rule and no longer underlines a heading above it. **What it does not cover, and why:** raw HTML and
  `![](url)` images in prose act in the reader's browser, not when the notebook renders; a `_quarto.yml` with a `jupyter:` key
  is not something the tool writes; and the `.md` copies are (e) below (settled in Session 301). A `...` line that closes one body metadata block and is
  followed by another makes Quarto fail the render (it strips only a closing `---`), so only the last block of a document can
  close that way; the model of Quarto still counts it, so it breaks the opener.
- **(c) The terminal. Closed in Session 296 as a side effect** (read; not run through the CLI). `agents/website/cli.py`
  (lines 262-270) prints `sorted(result.files_created)`, which holds only the fixed paths and the stems now, so a terminal
  escape sequence in a query or check name no longer reaches the file tree. The JSON under it is `json.dumps`, which escapes
  control characters.
- **(d) A lone surrogate (ran).** `WebsiteAgent.run` raises: `TypeError` from the checkpointer for a metric, `UnicodeEncodeError`
  from `FakeRepoClient`'s hash for a name. The same family as *Three more channels can still write a file that will not reload*.
- **(e) The `.md` copies of the reports. Settled in Session 301: the operator ruled to neutralise them, and it is done.** The 12
  `.md` renderers (`README.md`, `data/README.md`, `reports/*.md`, the governance documents and the datasheets) now call
  `neutralise_report` on the report they are given, as the four notebooks do; the framework names that become `### ` headings in
  `regulatory_mapping.md` go through `neutralise_quarto_markup` themselves, because `neutralise_report` leaves dict keys alone.
  With Quarto 1.7.33 every effect tried (`{{< env >}}`, `{{< include >}}`, a second `---` block with `filters`, a whole-line
  `{{< embed >}}` that runs a notebook) is 0 in every render route, and 0 of 4,831 saved strings changed. The measurements that
  shaped the ruling are in Session 301's record: **a directory render is refused in the project as written** (no `_quarto.yml`),
  so what acted was rendering one named file; a shipped `render: [analysis/*.qmd]` would not have stopped that, and a schema rule
  was rejected. Two corrections to what this item used to say: `governance/impact_assessment.md` carries the value narrative and
  the framework names, not the cost-of-inaction narrative; and the datasheet, expectation and data-quality-concern fields reach
  no notebook at all. What the change does not close is (g) below.
- **(g) Raw TeX and raw HTML in report text. Settled in Session 302: the operator ruled to harden the scout's option D,
  attack it, and adopt what survives; the rules are in, with costs, and the claim is only what was tried. The last open
  cost, a PDF with a strikeout, was accepted in Session 303.**
  `neutralise_quarto_markup` puts its one zero-width space (U+200B) where Quarto, Pandoc or TeX need two characters to
  touch: after every `{`, after `<` before a letter, `/`, `?` or `!`, after a backslash before a letter, between two carets,
  between `!` and `[`, after a `]` before `(`, `[` or `:`, after a `+` before `-` or `:` (a grid table), after a bare
  carriage return, and in a `---` that ends any line. No rule lists a spelling. **What the filed item got wrong** (Quarto
  1.7.33, Pandoc 3.6.3, MacTeX, scrubbed environment): raw HTML reaches the plain `format: html` page too (11 of 11
  constructs tried: a script, an `img` with `onerror`, an `iframe`, a stylesheet `link`, an `object`, an `embed`, a
  `javascript:` link, `{onclick=...}` on a heading, a span and a div, a `~~~{=html}` block); the `../` read works only from
  the file whose directory resolves the path; a markdown image reads a file under `embed-resources` only by a path that
  resolves; `<style>@import`, `<iframe>` and `<embed>` inline files and `<object>` does not; a tilde-fenced `{=latex}` block
  got past Session 301's raw-attribute rule; a `from:` setting is not applied to `README.md`, notebook 03 carries no report
  text, and a shipped `_quarto.yml` would make a directory render legal (it is refused today) and add `/.quarto/` to the
  tracked `.gitignore`, so **option B is out**; a Windows path in report text already failed the PDF build at HEAD. **How it
  went:** four attack rounds, 16 agents. The scout's list rules fell to Pandoc's `{-` attribute, a U+200B the writer puts
  before a brace, a definition not at a line start, and blanks and control characters in a destination. The structural rules
  fell to a metadata block behind a container prefix (a quote, a list item, a footnote, a grid table cell: Quarto inlined
  the file named by `css`). The final patch fell to a bare carriage return, which Pandoc deletes before it reads a
  character, so a pair split by one is whole again (a live `<img onerror>`, a `javascript:` link and a braceless `\input` in
  real Quarto HTML): the TeX adversary left it among six unresolved fuzz hits and the round reported `holds: false` with
  nothing marked as through; resolving the hits by hand found it. The fourth round found nothing through (every code point
  between two letters, every pair gap over the Basic Multilingual Plane, about 63,000 fuzz documents, three Quarto routes,
  30 of 30 mutants killed) and one more gap, which was fixed: the letter class had followed the running Python (3.11 and
  3.12 leave 4,970 and 622 newer letters Pandoc reads as a tag or a command). **Costs** (the module docstring has the full
  list): the operator accepted literal tags and autolinks shown as text, `![alt](p)` as a link text, and a PDF whose math
  carries a TeX command failing to build instead of leaking. Not put to the operator or found afterwards: a backslash before
  a letter shows without the backslash (`C:\Users` shows as `C:Users`, and the `\n` in a saved report's model-written error
  message as `n`); **a PDF with a `~~strikeout~~` that holds a neutralised character fails to build with XeLaTeX (accepted
  in Session 303, below)**; under pdflatex any fenced code block the rules touch fails to build; a pipe table
  without outer pipes, a simple table with `---` underlines and a grid table become paragraphs; `x^^2` shows as `x2`;
  Pandoc's parse time on text with hundreds of tags grows with the square of their number; an invisible character stays in
  code spans and fenced code. **Left open and not measured:** a heading, emphasis, a list or a table is still whatever the
  model wrote, and so is a fenced div's class; a `%` title block at the start of a file (no generated file begins with
  report text); a `from:` that adds extensions; Quarto, Pandoc, TeX and Python versions other than the ones tried, Windows,
  Linux, a browser, `docx` and `revealjs` by hand; who renders a PDF or publishes a page on a target team (the operator did
  not know); whether a live model copies such text into a field (Session 302 recorded 0 of 4,096 saved strings holding any
  of the constructs; Session 303's scouting could not reproduce that figure and counted 821 distinct strings in the 105
  saved JSON files, 2 of which the rules change, none holding `~~`). The generated README now carries one paragraph saying
  to read the text before rendering to PDF or publishing.
  **The strikeout cost: settled in Session 303 (the operator accepted it, at a picker, over three other options).**
  Measured in clones with Quarto 1.7.33, Pandoc 3.6.3 and TeX Live 2026; the cause and one claim in Session 302's note were
  wrong. Pandoc writes a strikeout for LaTeX as `\st{...}` of the `soul` package and writes U+200B as `\hspace{0pt}`, which
  `soul` cannot take; the build ends with `I've run across a '}' that doesn't seem to match anything` at
  `\st{old \{\hspace{0pt}x\}}` in the generated `.tex`, and no report field is named. Under XeLaTeX 27 of 34 cases fail
  (every rule but the caret pair; inside bold, a heading, a table cell, a list, a quote; across a line break); a strikeout
  of plain words and a code span inside one build; HTML (the `<del>` stays), typst, docx and LuaLaTeX build every case;
  pdflatex fails 28. With the neutraliser off, 25 of the 27 build. "No rule can avoid it" was false: a character between
  the two tildes is a dead end (Pandoc reads a subscript of it), but a word joiner (U+2060) in place of U+200B builds under
  XeLaTeX and LuaLaTeX, as does U+2063; U+200C fails (the scouting lanes' sweeps disagreed about a few others). **Why the
  operator accepted:** none of 1,827 distinct report strings in eight corpora (fixtures, the eval corpus, the Larkspur
  example, saved checkpoints, generated projects) holds `~~`, and 23 hold a `~`, all but one an approximation such as
  `~$30M`; no prompt asks for Markdown or strikeout; no code path, workflow or README example in the generated project
  builds a PDF (all 7 notebooks say `format: html`), so a person must choose `--to pdf`; the failure is loud and produces
  nothing wrong. The evidence is weak at the edges: about six live-model reports exist (299 model-written strings), and a
  model does write strikeout to mark a superseded item in prose (27 spans in four planning documents).
  **The remedy, priced and not adopted** (prototype `hybrid-block`, tested in a clone, patch not kept): in every
  blank-line-delimited block that holds `~~`, insert U+2060 where U+200B would go. The strikeout stays struck and the XeLaTeX
  PDF builds (27 cases through real Quarto; 0 of 1,388 fuzzed strikeouts, read by Pandoc, still held U+200B; idempotent on
  200,000 strings; the unit file and the 6 real-Quarto tests pass with its test edits). Its costs: a second invisible
  character and a final block-level pass (about 25 lines of rule code, plus restating in the unit file 8 oracles, the
  order test, the letter test and 4 expectations); pdflatex gets worse (a block with a plain-word strikeout and a brace outside it builds now and fails,
  reproduced); a writer's own U+200B in such a block becomes U+2060; a strikeout across two report fields joined on one line,
  with a middle field that holds the character and no tildes, keeps the failure (reasoned, not rendered). Its tests were not
  enough yet: two of 11 mutants survived (the constant set back to U+200B, and a blank line of spaces or tabs no longer
  ending a block) and no test built a PDF with a strikeout. Also priced and set aside: escaping the tildes of a strikeout
  that holds a touched character (builds on every engine, but the text shows as `~~text~~` in HTML too and the module's
  one-character invariant goes) and a TeX-side swap to `\sout` in per-file front matter (a pdf format declared in every file
  and YAML on every `.md` copy). **Found on the way, not ruled on:** under pdflatex a plain `$x_{i}$` fails once its brace
  carries U+200B, an unlisted cost; the generated README does not mention the strikeout failure (one line would change
  every generated project's README). Nothing in (g) is waiting.
- **(f) What Session 296's independent review found and did not fix** (48 agents; ran unless marked; none is a defect in the
  stems, and each is as old as the code it sits in):
  - the generated `.gitignore` has unanchored `build/`, `dist/`, `venv/`, `htmlcov/`, `_site/` and `*_files/`, so a query that
    folds to one of those stems (or ends in `_files`) has its checks in a directory `git add` ignores without a word (files
    committed through the host API stay tracked). The old code wrote the same directories. The fix, anchoring the patterns,
    changes `.gitignore` in every generated project;
  - `governance_templates.is_governance_artifact` classifies by the substring `/fairness/`, so a query named `fairness` has
    its quality checks listed as governance artifacts in the manifest (`governance_templates.py:1037`);
  - the project name hint becomes the package directory `src/<slug>/` and the project name without the device-name and length
    rules the stems apply: a hint of `con`, `nul`, `aux` or `com1` is a Windows device name, and a 300-character hint a
    300-byte directory (operator input, not a report string);
  - the comment in `_governance_check.py` (lines 120-121) still says a query named `""` is written as `.sql`. It ships in every
    generated project, so it was left to keep that file's bytes unchanged;
  - wiki sentences that are true only for names that are already stems (they publish on commit, so they wait with (6)):
    `Data-Guide.md:53` (the loader lists "the query names") and `:23` ("organized by primary query name"),
    `Development-Workflow.md:47`, `Generated-Project-Structure.md:134` ("nested by query name"), and `datasheet_<query>.md`
    as a placeholder at `Data-Guide.md:33`, `Development-Workflow.md:115`, `Extending-the-Pipeline.md:168`,
    `Generated-Project-Structure.md:67` and `Governance-Framework.md:35`.

### `ReadOnlyDB` is now read-only; what it left: the wiki, real servers, the quality-check prompt, the eval metric

**Left by Session 288**, which made `ReadOnlyDB.execute` refuse anything but one `SELECT`, `WITH` or `VALUES` statement
(`read_only_gate.py`) and `connect` open the connection read-only on SQLite, PostgreSQL, MySQL and MariaDB (`db.py`); the
`CHANGELOG.md` entries tagged S288 describe it, and the first of them the five-lens review. None of the points is a way to
write through the shipped configuration: the review's red team measured the gate alone, the connection alone and both on
real SQLite, and with both nothing got through. In the order Session 288 would take them (an estimate):

**(1) Three wiki pages still say the opposite. Operator call: editing the wiki publishes it, on commit.**
`Security-Considerations.md` §4.1 is headed "Read-only is enforced at the credential layer, not in code", says `ReadOnlyDB`
"does not parse incoming SQL or attempt to reject mutating statements" and block-quotes the old module docstring, which no
longer exists (as of Session 288 at lines 222-228); its §10 item 1 repeats it (line 368); `Architecture-Overview.md`
(line 62) and `AI-Dependencies.md` (§6.2 and §7, lines 122 and 183) say the same. Not edited. A replacement for §4.1's
body: "`ReadOnlyDB` runs SQL a language model wrote, so it refuses before it runs: `execute` accepts exactly one SELECT, WITH
or VALUES statement (one trailing semicolon is fine) with no write keyword, INTO, row lock, assignment or function on a short
side-effect list, and raises `ReadOnlyViolation` (a `ValueError` carrying a constant rule code, never the SQL) before the
database is touched. It over-refuses on purpose. `connect` also opens the connection read-only on SQLite, PostgreSQL, MySQL
and MariaDB; on any other dialect it logs a WARNING and only the gate applies. The operator's responsibility is unchanged:
the URL must still be a role with SELECT-only privileges. The gate cannot stop an expensive SELECT or a side-effecting
function that is not on its list, and a refusal is not proof the SQL is wrong." Section 10's item and the headings change
with it.

**(2) PostgreSQL, MySQL and MariaDB have no CI job against a real server. Operator call: a service-container job or a
scheduled run.** `tests/data_agent_package/test_db_read_only_dialects.py` runs SQLAlchemy's real dialects on a stand-in
`psycopg2` or `pymysql` module in `sys.modules`; it names what SQLAlchemy 2.x imports from each driver, so a release that
imports more can break the tests without any change here. The server behaviour was measured once, by a scout, on throwaway
PostgreSQL 17 and MySQL 8.4 containers; MariaDB was never run (it is sent the MySQL statement). pg8000 applies
`postgresql_readonly` as a session default, so on that driver the gate is the only thing behind the session setting
(SQLAlchemy's source; no pg8000 was run).

**(3) The quality-check prompt never says SELECT, and a refused check is lost. Operator call: it changes prompts the live
eval measures.** The primary-query prompt says "Always return valid SELECT SQL" and the baseline prompt "a single SELECT
query"; `generate_quality_checks` (`anthropic_client.py`) says neither, `execute_qc` does not retry a failed check, and the
refusal names its rule but not the word. A plausible claims column spelled like one of the 47 words in `_WRITE_WORDS`
(`handler`, `cluster`, `use`, `copy`, `refresh`) is refused wherever it stands unquoted. A fix sketch: one sentence in the
quality-check and baseline system prompts (one read-only statement, no comments, quote an identifier spelled like a keyword),
an assertion beside `test_dialect_named_in_every_sql_emitting_prompt`, and the matched word (a constant, never the SQL) in
the refusal message.

**(4) The eval's "executable ≥ 95%" now counts the gate's refusals.** `sql_execution_error` runs the model's primary SQL
through `ReadOnlyDB.execute`; production never executes primary queries. Documented in `tests/eval/README.md`. Whether the
metric should report a refusal separately is a scoring change: operator call.

**(5) Smaller, from the review.** MySQL and MariaDB re-run `SET SESSION TRANSACTION READ ONLY` on every pool checkout, about
three round trips per table in `get_information_schema` (3.04 checkouts per table measured on SQLite; the MySQL cost is
inferred, no server), which is redundant while the gate refuses `SET`. A mistyped SQLite path connects and creates a 0-byte
file (`query_only` does not stop it; opening through a `file:` URL with `mode=ro` would, and a WAL database needs care).
`connect()` called twice without `close()` orphans the first engine (older than this change), and a failed `connect` does not
dispose the engine it built (the hook now closes the raw connection). The gate cannot stop an expensive `SELECT` (no row cap,
no statement timeout) or a side-effecting function that is not on its list.

### Smaller follow-ups from the wrong-shape fix: a dead loop, an unchecked default branch, and a GitLab commit that is retried after it may have landed

**Residue of *A reply of the wrong shape ends as a raw `KeyError` or `TypeError` out of the adapter*, found by Session
283 and closed by Sessions 284 and 285 except for the points below.** An adapter used to subscript the JSON it read
without checking its shape (`_parse_json(response, context)["object"]["sha"]`, `group["id"]`, `project["web_url"]`), so
a `2xx` reply that was valid JSON and an empty object left as a bare `KeyError`, and one that was an array, `null`, a
string or a number as a `TypeError`: 45 of 45 combinations at the nine places an adapter reads one (GitLab: the group
lookup, the create reply, the commit reply; GitHub: the create reply, the ref, the parent commit, a blob, the tree and
the commit). **(1) Closed by Session 285, as the operator ruled:** each value is checked where it is read
(`_host_text.reply_object`, `reply_string`, `reply_id`) and a `RepoClientError` names the field in this repository's
words, never the host's (`the reply has no usable "object.sha"`, `the reply is not a JSON object`): a text (an
address, a sha, GitHub's `owner/name`) must be a non-empty string, and an identifier a non-empty string or an integer
that is not `true` or `false`, so `null`, a number where text belongs, an empty string, an array, an object, `NaN`
and an infinity are all refused (the last two were `httpx`'s to refuse, from 0.28 only; 0.27 sent them). A wrong shape
on the commit path is RETRIED like a reply that is not JSON (`MAX_COMMIT_ATTEMPTS`, `nodes.py`, no new error class:
the operator's ruling); on the creation it ends the run at once. **(2) Closed by Session 284** (GitHub's
`_is_name_conflict` on a `422` whose `errors` is not a list). **(3) Closed by Session 285:** a failure to read the
reply to the request that CREATES a project (a body that is not JSON, nested too deeply, or of the wrong shape) now ends
with `(the host answered with a success status, so a project may already exist on it)` (`reading_a_creation_reply`;
the group lookup and the commit steps do not say it, because they make no project). `test_host_reply_shape.py`
(396 tests, 191 of them wrong-shape cases) and the older ones that pinned the old crash rewritten; Session 275's net is now held by
`BUGGY_BOOT` in `test_run_pipeline_website_crash_resume.py`, an adapter with an injected bug, because a host can no
longer cause a bare exception.

These were the last known ways a host's REPLY makes an adapter fail with something other than a clean repository
error; a bug, or an error in a `RepoClient` of someone's own, still ends as `unexpected_error`.

**(4) A nit, found by Session 284's mutation check:** the entry-by-entry loop in GitHub's `_is_name_conflict`
is dead code. The whole-body match after it (`"already exists" in str(body).lower()`) answers the same on every body: a
variant with the loop deleted agreed with the function on 60,000 random `422` bodies (25,671 of them conflicts) and, in
the review, on 200,000 more and on 69,075 single-character Unicode variants of the phrase; and two mutants of the loop
(stop after the first entry; never report a match from it) survive all 121 tests of `test_github_adapter.py` and, on the
code from before Session 284, the 42 tests that existed then. Deleting the loop would give
GitHub's check the same shape as GitLab's, which has none. It was not done: deleting code that a docstring and
`test_422_with_multiple_errors_matches_second_entry` describe is a refactor (`SAFEGUARDS.md`), and the guard was the filed
fix. **Operator call; a nit.**

**(5) A GitLab commit whose reply cannot be used is retried, and the retry cannot succeed** (an inference from GitLab's
API, not measured here: the fake hosts of the tests answer every attempt alike). A `201` to
`POST .../repository/commits` means the commit was made. If its reply is not JSON, is nested too deeply or (since
Session 285 the same) is of the wrong shape, the adapter raises a `RepoClientError`, the node retries (the operator
chose to keep one rule), and the second attempt asks GitLab to `create` the same files again, which a host that refuses
to create a file that exists will answer with a `400`. The result then ends `repo_error_retry_exhausted` with the LAST
attempt's complaint and no sign that the first commit landed. GitHub's walk starts from the ref each time, so a retry
after a lost reply is harmless there. Not new for the reply that is not JSON (Session 285 added the wrong shape to it).
**Operator call;** the cheapest repair is to check the project's head commit after an unreadable commit reply, or to
send the commit with an action that does not refuse an existing file.

**(6) The default branch is not checked.** Both adapters read it as `str(reply.get("default_branch") or "main")`: null,
an empty string and a missing field become `main`, and any other truthy value is written as its `str()` (`7` is `"7"`,
`["x"]` is `"['x']"`) and then goes back to the host in the commit request: in GitHub's PATH, unquoted (point 1 of
*The id and the branch go into request paths unquoted*), and in GitLab's JSON body as `"branch"`, which is not a path.
It was left as it was because it never crashed and the ruling was about the fields
the adapter cannot do without. **A decision:** refuse a non-text branch as the other fields are, or fall back to `main`.

**(7) A text made only of spaces or control characters is a "non-empty string"** and is accepted. What a method RETURNS
(`ProjectInfo`, `CommitInfo`) is scrubbed, which empties such a text as it did before; what goes BACK to the host
(GitLab's group id, GitHub's parent, base-tree, blob and tree shas) is never scrubbed (`_host_text.py` says so), so a
group id of only spaces is sent as `namespace_id` as it came. A tightening if wanted (`value.strip()`). Nothing known
sends one.

**(8) The note that a project may exist covers an unreadable `2xx` and nothing else** (found by Session 285's review;
an operator call on whether it should). A host that made a project and then failed to tell us says nothing in several
ways the note does not reach, each reproduced: a `502`, `503` or `504` from a gateway and a `500` after the host
committed (the reply is a `5xx`, so the adapter reports the refusal as it always did); a connection that broke or timed
out AFTER the request left (`create_project failed for 'n': timed out`); and a `201` whose headers arrived and whose BODY
was cut off, had bad gzip data or bad chunking (8 of 8 cases, both adapters: `httpx` reads the whole body inside `post`,
so the error is a transport error raised before any reply exists to be read). In each the operator reads a plain
creation failure; `--resume` refuses, but the standalone website command has no such guard (point 9), and the name-conflict
loop of a re-run would make `n-v2`. Two smaller limits of the same note: it is the LAST words of the message and
`scrubbed_errors` cuts a message at 1,000 characters, so a project name of about 850 characters or more (derived from
`project_name_hint`, which nothing bounds) loses it; and a message could carry it FIRST instead, at the cost of every
`repo_error: create_project failed` prefix this repository and its documents quote. The fix for the first group is a
choice: say it for any creation failure that is not a plain `4xx` (a noisier note), or read the creation reply as a
stream so the status is known when the body fails.

**(9) The standalone website command exits 0 and prints `Status:  FAILED` for a wrong-shaped reply** (found by Session
285's review; read from `cli.py`, which prints the status and returns for any result, and reproduced). Until Session 285
such a reply ended the command in a traceback with exit 1 and wrote no file; it is now a `FAILED` result like any other
`RepoClientError` (a `401`, a refused name), which this command has always reported with exit 0, an empty `Project:` line
and, with `-o`, only `Wrote <file> (status=FAILED)`: the words that say a project may exist are in the JSON's
`failure_reason`, on the screen only when `-o` is not given. The command has no `--resume` guard, so a re-run after
reading `Status: FAILED` can make a second project. Not new for the other errors (it is the website command's
counterpart of the owed ruling on what the data agent's `run` exits with for a failed report, the item *A bad `--db-url`
still exits 0*); this change moved a class of replies into it. **Operator call:** exit non-zero on `FAILED`, and/or print `failure_reason`; an interface change either way.

### A website crash now leaves a result, but not where it happened, and the write of that result is still unguarded

**Residue of Session 275, which closed *"A website stage that raises something other than a `RepoClientError` saves
no result, so `--resume` creates a second project"* (`36a4172`, `2f5dea7`, `6d989ee`; `CHANGELOG.md`).** The
orchestrator's website stage now saves a FAILED `RepoProjectResult` for any exception (`unexpected_error: <ClassName>
(the website stage may already have created a project on the repository host)`, exit 1) and for an interrupt
(`interrupted: <ClassName> (...)`, saved and re-raised), so `--resume` refuses to run the stage again. The operator chose
the shape (answering `1` to the two options put to them: orchestrator only; convert an ordinary exception into a
clean exit 1; the reason names the class and never the message). A 30-agent review found no defect above low in
the change and these gaps beside it. Two skeptics checked each finding: only the first below was confirmed by both;
the others were rated nit or low, and some were refuted as defects of *this change*. They are filed because they are
real in the code, not because any is urgent. **The scoping below (the `--resume` message, hard kills) was
Session 275's own and was not put to the operator.**

1. **No stack survives.** *(Confirmed by both skeptics.)* The conversion removed the traceback, so after a crash
   nothing on screen, in the result or in the checkpoint says which file, function or line raised. The log's
   `agent.error` carries the class and the duration and no frame (Session 276 removed the message from it, so the
   text of such a crash is now recorded nowhere: see the log item below). **Operator call, because it reopens the
   ruling on what `failure_reason` holds:** add the innermost frame (`module:function:line`; chosen by code, never by
   the host) to the reason, or log the frames alone at DEBUG. (A traceback logged with `exc_info` ends with the
   exception's message, which Session 276 keeps out of the log, so `exc_info` itself is not an option.)
2. **`--resume` refuses without saying why.** `_handle_already_complete` (`scripts/run_pipeline.py`, the
   "Delete ... to retry" message) prints the status and the path, not the saved `failure_reason` or `project_url`, so
   the operator who has only run `--resume` does not read that a project may exist. The reason was on the first run's
   `Failure:` line and is in the file. **Small:** print both. (Left out of Session 275 as a separate change; the operator was not asked.)
3. **The write of the result is neither atomic nor guarded** (`CheckpointStore.save_result`, `path.write_text`, after the
   irreversible step). A second Ctrl-C inside the window (about 80 microseconds, as measured by the review) or a full disk leaves no
   file, which is the old duplicate, or a half-written one, which makes `--resume` crash with `JSONDecodeError`
   instead of refusing. In the interrupt branch the save runs inside the handler, so a failing save replaces the
   interrupt (the new tests pin that the disk error surfaces with the interrupt as its context). **Small:** write to a
   temporary file and `os.replace`, and have `_handle_already_complete` treat an unreadable file as a refusal.
4. **A hard kill leaves nothing.** SIGKILL, SIGTERM, an out-of-memory kill or power loss between the project being
   created and the file being written. Left out of Session 275 (my scoping; the operator was not asked). Only a marker written **before** the
   runner covers it; a placeholder `PARTIAL` result needs no change to `determine_resume_point` but makes `--resume`
   print `status='PARTIAL'` and breaks `TestWebsiteSaveOrdering`. **Operator call.**
5. **Closed (Session 330):** a new run refuses a `--run-id` whose folder already exists.
6. **The docs.** `docs/wiki/model_project_constructor/Monitoring-and-Operations.md:48-49` still describes
   `FAILED_AT_WEBSITE` and the resume table as they were; `TROUBLESHOOTING.md` and `OPERATIONS.md` were updated in
   Session 275. Any commit that touches `docs/wiki/` publishes it, so it waits for a decision to publish.
7. **`_website_failure` reads the class name unguarded** (`orchestrator/pipeline.py:661`, inside the
   `except Exception` block). A class whose metaclass makes `__name__` raise (code, not host data) makes
   `run_pipeline` raise with no result saved: the duplicate-project case Session 275 closed for ordinary exceptions.
   The log's copy of the rule (`logging.py::_class_name`) is guarded and requires an exact `str`;
   `test_it_is_the_name_the_website_stage_saves` holds the two equal for ordinary classes only. *(Found by Session
   276's review; its skeptics split nit and low.)* **Small:** the same guard, four lines and a test. Session 278's
   `scripts/run_pipeline.py` imports `_class_name` for its own failure report, so the script is not a third copy;
   `pipeline.py` stays the only unguarded one, and it does not import `logging.py` (by that module's own design).
8. **Session 275's `echoed-id` end-to-end case never had the token in the exception's text.** It assumed `httpx`
   quotes a URL; for a control character in the path it names the character and its position, not the URL
   (measured on httpx 0.28.1 and 0.27.0), so its token assertions hold trivially. Session 276 corrected the
   comment and put the message-carrying cases (a pydantic error, an `httpx` port error) in
   `tests/orchestrator/test_logging_error_text.py`, in-process, not through the real script. **Small, optional:** a
   host reply that makes a real exception quote the token, driven through the script.

### The run log now names an exception's class only; the wiki still says otherwise, and nothing can show the text

**Residue of Session 276, which closed the item *"The run log records the full text of any exception a runner
raises"* (found by Session 275's review).** `make_logged_runner` (`orchestrator/logging.py`) no longer puts `str(exc)`
in the `agent.error` event. It carries `error_type` (the class name, `<unprintable>` for one that is not a short ASCII
identifier) and `duration_ms`; no `error_message`, no `exc_info`, and the exception's text is never read. A redaction
that needs no secret cannot find a bare token (a pydantic `ValidationError` quotes the input it refused, a driver can
echo the connection, a gateway a header), so the message was dropped, as Session 275 did for the website stage's
`failure_reason`; the event is also emitted after the `except` block, because a log handler that fails while writing
had the exception chained to its own failure and `logging` printed the chain. **The item's own example was wrong:**
`httpx.InvalidURL` does not quote a project id placed in a URL path (it names the control character and its
position; measured on httpx 0.28.1 and 0.27.0), only a refused host or port. Session 275's item, and this session's
first draft, said it did. Two things are left:

1. **Two wiki pages describe the removed field.** `docs/wiki/model_project_constructor/Security-Considerations.md`
   section 6.1's table lists `error_message` and section 6.2 says it "is `str(exc)` for whatever exception propagated"
   and that the shipped adapters do not put a token in one; `Monitoring-and-Operations.md` (under "Structured logging")
   lists "Error details for failures (type, message, duration)". **Not edited, because any commit that touches
   `docs/wiki/` publishes it.** Small, an operator call (publish the correction, or leave the pages until the next wiki
   pass).
2. **An operator cannot get the text from the log any more.** The traceback still reaches the caller (the wrapper
   re-raises unchanged), and `FAILED_AT_*` results carry their scrubbed `failure_reason`; the website stage's
   `unexpected_error:` result and the log say the class only. **If the text is wanted:** a `scrub` callable on
   `make_logged_runner` that the caller supplies (`scripts/run_pipeline.py` knows the host token and the database
   address, which is exactly what `scrub_host_text` and `safe_message` need); with none given the message stays out.
   A choice, and it reopens what the log may hold; not needed until someone misses the text.

### One more place puts a model's error text where a token could be

**Found by Session 276's review (its leak-channels sweep; pre-existing, untouched), reproduced by two skeptics.** It
was filed as two places. The first, `scripts/run_pipeline.py` (`_draft_incomplete_from_exception`) copying the raw
exception text into the saved `IntakeReport.json` and the printed `Failure:` line, **was closed by Session 278**
(`CHANGELOG.md`): the report names the exception's class only, through `logging._class_name`, and a test drives the
real script against a gateway that echoes the API key. What is left:

1. **`packages/data-agent/.../discovery.py:293-297, 300-306, 315-322`** logs `safe_message(e)` at `WARNING`.
   `safe_message` masks `key=value` and `PRIVATE-TOKEN:` shapes and, by its own docstring, not a bare token, a
   `Bearer` header or a signature; a ranker that raises `RuntimeError('... authorization Bearer <token>')` prints the
   token through Python's last-resort handler when no handler is configured (reproduced). `discovery.py:240-244` keeps
   such text out of the persisted note for that reason and still logs it. A documented best-effort trade-off the
   operator has not ruled on for the log. **Low, a choice:** log the class name only, as the orchestrator now does.
2. **`discovery.py` names an exception's class with a bare `type(e).__name__`** (`:292` and `:316` for a driver's and a
   ranker's exception, `:304` and `:345` for a skipped entity's), into the log line and the persisted inventory note
   (`RANKING_FAILED_NOTE_PREFIX (<name>)`), where Session 279's `db.safe_class_name` is the guarded form. *(Found by
   Session 279's review.)* A class built at run time can be named anything and reaches the file, and a metaclass whose
   `__name__` raises would raise inside the `except`. Real driver and SDK classes are named by code, so this is
   hypothetical today. **Low, small:** the four reads through `safe_class_name`.

### The scripted intake stops for four reasons, and the saved report gives one name for all of them

**Residue of Session 278, which made `_draft_incomplete_from_exception` name the exception's class and nothing it said**
(`scripts/run_pipeline.py`; a gateway can quote the request headers, and so the API key, in a message, and the string is
printed as `Failure:` and saved in `IntakeReport.json`). `IntakeAgent.run_scripted` stops itself with a plain
`RuntimeError` at four sites (`agents/intake/agent.py:141` the fixture ran out of interview answers, `:149` it ran out
of review responses, `:153` an interrupt of an unknown kind, `:157` more than `max_turns` turns), so `interview_aborted:
RuntimeError` no longer says which. Before, the message did, and it was the only place the cause was written: the
runner converts the exception into a report and does not re-raise, so no traceback reaches the operator.
`docs/tutorial.md` (Failure behavior) and `TROUBLESHOOTING.md` (`FAILED_AT_INTAKE`) list the four meanwhile. **Small, a
choice:** one `RuntimeError` subclass per cause (for example `FixtureExhaustedError`), which names the cause with no
message to leak and keeps every `except RuntimeError` working; it adds four names to the intake agent's surface. **The
four are not the only collision** *(found by Session 278's review)*: `IntakeLLMError` has about eleven raise sites on
the Anthropic path (`anthropic_client.py:303-490`, `nodes.py:269`: a reply cut off at the token limit, not JSON, an
empty content list, a missing key) and more for `opencode`, and the SDK names a failure by its status, so every HTTP 400
is `BadRequestError` whatever the reason. The four `RuntimeError`s are the ones whose cause was written only in the
message by this repository's own code, which is why they come first; a fuller version gives `IntakeLLMError` a subclass
per cause too.

**The data stage has the same cost (Session 279, which made `graph crashed:` and the baseline caveat name the
exception's class).** `DataAgent.run` turns every exception into a report and does not re-raise, so the message was the
only place the cause was written, and the node that raised is not recorded either. `LLMParseError` is raised at 20
sites in `anthropic_client.py` and 8 in `opencode_client.py` (`grep -c 'raise LLMParseError'`): an empty content list, a
reply cut off at `max_tokens`, JSON that does not parse, `opencode` timing out, rejecting its invocation or reporting an
error event. The report now says `LLMParseError` for all of them, and a reply with the wrong fields (a `KeyError` until Session 321)
names no key. It also lost the `opencode` version the client appends to two of those messages (`opencode_client.py`,
`_version_suffix`), which `docs/wiki/model_project_constructor/AI-Dependencies.md` and
`Software-Bill-of-Materials.md` present as how a schema break diagnoses itself; for the data stage's report that is no
longer so, and `docs/wiki/` is the operator's to republish. **The fix has the same shape as the intake's:** a subclass per cause, with no message to leak.
`TROUBLESHOOTING.md` §FAILED_AT_DATA says what the classes mean meanwhile.

**And the report's assembly (Session 280, which made it return `report assembly failed: <ExceptionClass>`).** With the
shipped clients two causes give two names (a value outside the row-count vocabulary is `ValidationError`, a number of
quality-check groups different from the number of queries is `ValueError`, from `zip(strict=True)`), so the class
says which; a custom `LLMClient` can add a field of the wrong type (`ValidationError` again), `TypeError` and
`KeyError`. What the class does not say is which value: pydantic's message names the field but quotes the model's
reply, so it stays out of the report, and the cause is read by running the graph and the assembly yourself
(`TROUBLESHOOTING.md` has the recipe, which calls a private function). A fixed sentence per cause, chosen by checking
the conditions before the build and naming the field and never the value, would say which with nothing to leak; not
built, because it adds checks to an agent whose reply handling is the next ruling.

### A model reply of `[]` for the primary queries is a `COMPLETE` data report with no queries

**Found by Session 280's review, older than that session's change and not touched by it.** The reviewer reproduced it end to
end (the real script, the real client, a loopback gateway answering `[]` to the primary-queries and quality-check prompts:
exit 0, `Status: COMPLETE`, a project URL printed) and two skeptics with a stand-in client. `generate_queries` checks each
spec in a loop, which is vacuous on an empty list; `_assemble_complete_report` zips three empty lists without raising; and
`DataReport.primary_queries` is a bare `list` with no minimum. So `DataAgent.run` returns `COMPLETE` with no queries and the
website stage builds a project with no query files. That stage accepts an empty report on purpose
(`tests/agents/website/test_templates.py`, `test_empty_data_report_yields_no_query_files`), so nothing downstream objects.
The request is checked for vacuity (`_missing_semantics`); the reply is not. **Small, a choice:** treat an empty list like
invalid SQL (the one retry, then `EXECUTION_FAILED`), or give `primary_queries` a minimum of one (which would also refuse
any older saved report that holds none), or accept it and say so. Not built: it changes what `COMPLETE` means for two
agents.

### `MPC_LOG_LEVEL` is read and used by nothing

**Found by Session 276 while checking what installs a log handler.** `OrchestratorSettings.from_env`
(`orchestrator/config.py:266-269`) parses and validates `MPC_LOG_LEVEL` into `settings.log_level`. A search of
`src/`, `scripts/` and `packages/` finds no read of it: no script or module calls `logging.basicConfig`, adds a
handler or sets a level from it (only `tests/orchestrator/test_config.py` reads it back). `OPERATIONS.md:30` lists it
as "Stdlib level name"; `docs/wiki/model_project_constructor/Monitoring-and-Operations.md:70` says "Set
`MPC_LOG_LEVEL=DEBUG` for verbose output including handoff payloads" (no handoff payload is logged at any level), and
`Security-Considerations.md:309` says `DEBUG` "is safe". The orchestrator's `agent.*` events are emitted, and Python's
default handler prints only `WARNING` and above and only the event's name (measured: a runner that raises prints the
bare words `agent.error`), so **a deployment sees no `agent.start` or `agent.end`, and no context, unless its own code
installs a handler**, as `OPERATIONS.md` section 3.1 shows. Pre-existing. **Small, a choice:** wire
it (a handler installed by `scripts/run_pipeline.py` at that level, with a formatter that does not render what it must
not), or stop documenting it as a control. The wiki lines publish on commit.


### CI tests one Python, and it is not the one sessions run

**Found by Session 274's review.** `.github/workflows/ci.yml` runs `uv sync` with no interpreter pin (CPython 3.12.3 on
`ubuntu-24.04` through 2026-10-30, and **3.14.4 on `ubuntu-26.04`**, which `ubuntu-latest` had become by Session 289's
push a day later, with no change in this repository; read from the two runs' logs, 41132134289 and 41241062531, and the
suite passed on both); `pyproject.toml` says `requires-python = ">=3.11"`; there is no `.python-version`; this
machine's project environment is 3.13.5. A stdlib exception class differs between them (`UnicodeError` on 3.11 and 3.12,
`UnicodeDecodeError` on 3.13, for a UTF-16 body with no byte-order mark), and 7 of Session 274's 66 new tests would have
been red on the first push for that reason alone; learning #303 already says to run the tests on the other interpreters
you have. **Fix, small, an operator call:** a `.python-version` of 3.12 (what CI used until `ubuntu-latest` moved), or a CI matrix over 3.11, 3.12 and
3.13 (pytest alone ran 180 s on 3.12.3 and 136 s on 3.14.4 in those two runs, so a matrix triples the minutes). On 3.14.4
the suite printed 7,351 warnings, nearly all dependency `DeprecationWarning`s, against none printed on 3.12.3 and 5 locally
on 3.13.5; `pyproject.toml` sets no `filterwarnings`, so none fails the run. Session 275's end-to-end test for a
100,000-deep JSON reply was skipped on a Python that parses it, and Session 283 replaced it (the crash it caused is
fixed): the replacement runs on every interpreter, and Session 283 ran its touched test files on 3.11, 3.12 and 3.14 by
hand (295 passed on each), so a matrix that adds 3.14 would meet no skip of Session 275's.

### CI runs three actions that target Node.js 20, and the runner now forces them onto Node.js 24

**Found by Session 291, reading the log of the run its push started (`41251659508`); the run before it (`41241062531`) printed
the same.** Both logs carry three `##[warning]Node.js 20 is deprecated. The following actions target Node.js 20 but are being
forced to run on Node.js 24` annotations, one per group of jobs, naming `actions/checkout@v4`, `actions/upload-artifact@v4`
and `astral-sh/setup-uv@v4` (the three the workflows under `.github/workflows/` pin), with a link to GitHub's changelog of
2025-09-19. Nothing fails: both runs passed with the warning. **Not known:** when GitHub stops forcing Node.js 20 actions
onto 24 (the linked page was not read) and which newer releases of the three exist. **Publish Tutorial prints it too
(read by Session 292, run `41257326075`):** it names `actions/checkout@v4` and `astral-sh/setup-uv@v4`, the two that workflow
pins (`publish-tutorial.yml:40-41`), so a bump touches two workflow files and the second deploys the tutorial site.
**Fix, small, an operator call:** bump the three to releases that target the newer Node.js and read the next run, including
its `Using CPython` line because the item above is open (learning #375); or leave it until the fallback is removed.

### The argument parser prints a mistyped `--db-url` or `--private-token`, value and all

**Found by Session 271's completeness critic and sinks lens; reproduced on the locked versions;
pre-existing; a secrets matter. Its second half, Typer's locals box, closed in Session 272:** all three apps
pass `pretty_exceptions_show_locals=False` and `tests/test_typer_locals.py` holds it (the website agent's
`--private-token` leaked the same way; the CHANGELOG entry has the 38-release measurement). What is left goes
through neither `redact_db_url` nor `safe_message`, and no test can see it, because `CliRunner` tests pass the
option correctly. **A password-bearing address, or a token, given without its flag name is echoed.**
`uv run model-data-agent run -r request.json -o o.json --fake-llm
'postgresql://bob:Zq7Lm9Xt@db.internal/claims'` prints `Got unexpected extra argument
(postgresql://bob:Zq7Lm9Xt@db.internal/claims)` (Typer 0.24.1, Click 8.3.2, the lock), and
`scripts/run_pipeline.py`'s argparse prints `unrecognized arguments: <the address>`. **Session 272's review
reproduced three more shapes** on Typer 0.16.0, 0.24.1 and 0.27.2: the data agent given the address as its
first word prints `No such command '<the address>'.` (Click's group resolution, a different branch from "extra
argument", so a fix that matches only the latter misses it); the website agent given a bare token prints
`Got unexpected extra argument (<token>)` (`argument(s)` on 0.27.2); and a value typed into the wrong
slot is echoed by `Invalid value for '--intake': File '<token>' does not exist` and by the website's own
`ERROR: --host must be one of [...] (got '<token>')` (`website/cli.py`, an app message, so a one-line fix).
An option spelled wrongly (`--dburl=URL`, `--db_url URL`) echoes only the option's name. **Fix:** catch
`click.UsageError` around `app()` (`standalone_mode=False`) and print a masked message, and override
`argparse.ArgumentParser.error` the same way; or take the address and token from an environment variable so
neither is ever on the command line (an added option: an operator ruling). **`redact_secrets` is not enough
for the token:** measured Session 272, it masks `postgresql://bob:***@...` but leaves
`(glpat-TOKENSECRET9f3k)` untouched, so the website agent needs the message withheld or a token pattern, not
that call. `USAGE.md` says to pass the flag name. Test it through a real subprocess. **Small, with a choice.**

### An API key ending in a carriage return or line feed is quoted in the exception chain (the Anthropic and Bedrock clients)

**Found by Session 273's review (the sinks and completeness lenses; reproduced by two skeptics each); the sibling
of the website-token item that session closed; pre-existing; not touched by it, which changed only the website
agent.** `ANTHROPIC_API_KEY` (`x-api-key`) and `AWS_BEARER_TOKEN_BEDROCK` (`Authorization: Bearer`) are credentials in
`httpx` headers built by the Anthropic SDK: `anthropic.Anthropic()` at `agents/intake/anthropic_client.py:281` and
the data agent's `anthropic_client.py:158`, and `AnthropicBedrockMantle` in both `bedrock_client.py` files (`:144`).
A key read from a file with Windows line endings ends in a carriage return (the `.env` recipes in `docs/tutorial.md`,
Options B and C, keep it), and `h11` refuses it with `Illegal header value b'<the key>\r'`. The SDK turns that into
`APIConnectionError('Connection error.')`, so **`str(exc)` is clean, and the repository's own runners, which store
`str(exc)`, printed and checkpointed nothing (measured through the pipeline)**. But the quoted key is the exception's
`__cause__`: `traceback.format_exception` contained it for a trailing carriage return, line feed, space and tab, at
the SDK level for both providers and through one shipped entry point, the intake web UI's server log
(`ui/intake/app.py` catches only `InvalidPhaseError`, `:210` and `:218`). Anything that prints or logs the chain
prints the key. **Fix, small, one choice:** refuse such a key where each provider reads it, with the rule the website
token now has (`validate_repo_token`'s regular expression is not specific to repository hosts and would move to a
shared module), or hand the SDK an `http_client` that withholds the library's message (`RepoHttpClient` is the shape).
Also measured, a different credential route: **`MPC_HOST_URL` with userinfo or a query token** was printed verbatim by
`scripts/run_pipeline.py` and saved in `RepoTarget.json`; since Session 330 the script refuses it, but the website
command's `--host-url` still takes one, and `redact_db_url` has no counterpart for it. **And a host
that echoes request headers sends it back:** `httpx` turns userinfo in the host URL into `Authorization: Basic
base64(user:password)`, which Session 274's scrub (`agents/website/_host_text.py`) does not remove, because it
knows only the access token (a review skeptic reproduced it through a mock host that echoed its headers: `'authorization':
'Basic Ym9iOmh1bnRlcjJwdw=='` in the `RepoClientError`).

### Smaller follow-ups from Session 271's review of the password fix

**None is a leak the fix introduced; each was reproduced.** (a) **The connect error does not say what is
wrong** when the cause is an unencoded `@` (`USAGE.md` now does). A fixed sentence appended whenever
`_untrusted_userinfo` fires (constant text, so it carries no password) would; it changes a message a test or
a script may match. (b) **A smaller design exists:** withhold the driver text whenever the parse is untrusted
(the simplicity lens's variant: db.py 622 lines, 89 fewer, 19 tests fewer, none of the scrub's documented
limits, and a better place for (a)). Session 271 declined it because Session 260's contract needs the
dialect warning to name `invalid literal for int()`, because it hides the real cause when the trigger
over-fires on a legitimate address, and because the scrub has a measured result (59 of 59 mutants, 0 of
1,242 real-driver rows). Revisit if the scrub's limits become a burden. (c) **A reliably parsed password
holding whitespace, `;`, `&` or `,`** that a driver echoes as a URL or `password=x y` is masked only up to
the whitespace (`redact_secrets`' patterns): simulated, no real driver echoes one; pre-existing. (d)
**`redact_db_url(None)`, bytes or an int** raise `TypeError` from the `except` blocks that deliver "never
raises": pre-existing, unreachable from the shipped CLI. (e) **SQLAlchemy 2.1:** `sqlalchemy>=2.0,<3` admits
it, `render_as_string` there percent-encodes a `:` in a SQLite path, and
`test_db.py::test_redact_db_url_leaves_a_secretless_url_alone[sqlite:///:memory:]` fails on 2.1.1
(pre-existing; the three of Session 271's own tests that did are fixed); Session 321's review found a second on 2.1.9,
`test_db_read_only_dialects.py::test_a_real_postgresql_dialect_is_read_only_before_the_first_statement[postgresql://u:pw@h/db]`:
2.1's default `postgresql://` driver is psycopg 3 and the test installs a stand-in psycopg2. The lock pins 2.0.49, so CI never
meets it (learning #303). **Small each; (a) and (b) are the operator's call.**

### `redact_secrets` is quadratic on some text and `safe_message` has no input bound

**Found by Session 270's review; reproduced; pre-existing, and not fixed.** `_USERINFO_TEXT`
(`db.py:75`, `(://[^:/\s]*:)[^\s]*(@)`) is tried at every `://x:` and scans to the end of the
whitespace-free run: `safe_message('://a:' * n)` takes 0.15 s at 10,000 characters, 2.3 s at 40,000, 37 s at
160,000 (x4 per doubling, so about 25 minutes extrapolated for 1 MB), and it runs twice per call. A
comma-joined list of 4,000 URLs with no whitespace (71 KB) takes about 2 s; with a space after each it is
linear. No driver normally emits that, which is why it is a nit. Separately `safe_message` has no bound on
its input: about 85 to 230 bytes of memory per character (a 10 MB message peaked at 0.8 to 2.3 GB, 1 to 4
s), linear in time. (`redact_db_url`'s own `.*(@)` fallback had the same shape on the operator's argument;
Session 271 replaced it with `find` and `rfind`, which its review measured at 0.003 s on a 300 KB address.
The new password scrub is linear and has its own size tests, but `safe_message` still has no input bound.)
**Fix:** make the userinfo pass linear (within a whitespace-free token only the
first `://x:` matters and it pairs with the last `@` in that token: a per-token `rfind('@')`, or skip
tokens with no `@`); and a cap on the text `safe_message` processes (8 to 64 KB with a visible
`...[truncated]`) before it redacts, which also bounds the quadratic case. A cap changes what a long
`[SQL: ...]` shows, which is why it is a choice. (Session 274's `scrub_host_text` in the website agent already
cuts to 1,000 characters with a visible notice, `... [N more characters not shown]`, after removing a secret: a cap
here should use the same figure and notice, so the two do not diverge.)

### Only `typer`'s dependency floor has ever been measured — `langgraph>=0.2` cannot start the intake CLI

**Found by Session 268's review while closing the `typer` floor; reproduced by a skeptic;
pre-existing.** `uv.lock` pins every package far above the minimum the project declares, so no job
ever installs a declared minimum. Session 268 measured `typer`'s (now `>=0.16.0`, held by
`tests/test_dependency_floors.py`). Asked of the rest, on Python 3.11,
`uv pip install --resolution lowest-direct '<repo>[agents]' '<repo>/packages/data-agent'`:
**`langgraph>=0.2` resolves 0.2.0 and `model-intake-agent --help` dies with `ModuleNotFoundError: No
module named 'langgraph.types'`** (`agents/intake/agent.py:17`, then `nodes.py:14`). Bisected over
langgraph 0.2.0 to 0.2.76 with the lock's other pins held: the import first works at 0.2.47, but the
website agent's graph still fails (`InvalidUpdateError: Expected node scaffold_analysis to update at
least one of ...`) until **0.2.57**, where the intake, website and data-agent test directories pass.
So the working floor is `>=0.2.57`, not the 0.2.47 a first bisect suggests. The other direct floors
(pydantic 2.6.0, anthropic 0.94.0, sqlalchemy 2.0.0, httpx 0.27.0, sqlparse 0.5.0, pyyaml 6.0)
installed and `model-data-agent` ran, but only `--help` was exercised, not the tests. Two limits on
any such check: `pyyaml` 6.0 has no wheel for Python 3.12 and its source build fails
(`cython_sources`), so lowest-direct installs only on 3.11 as the floors stand; and resolving every
transitive package to its minimum (`--resolution lowest`) fails building a `greenlet` source
distribution, independent of any floor here.
**Fix, two sizes.** (1) **Small:** run the data agent's own tests at langgraph 0.2.0, then raise
`langgraph` in `pyproject.toml:19` (and `packages/data-agent/pyproject.toml:13` if its tests need it)
to `>=0.2.57`, with a drift guard shaped like the `typer` one. (2) **Operator call:** a CI job that
installs `--resolution lowest-direct` on Python 3.11 and runs the CLI test files, which is the only
thing that would have caught either floor; it adds a job and may need `pyyaml` raised to install on
anything newer. **The method that worked for `typer`** (Session 268's harness was session-local and is
not committed; rebuild it from this): `uv export --frozen --no-hashes --all-extras --all-groups
--no-emit-workspace --no-emit-project`, drop the lines for the packages under test, then for each
candidate version `uv venv` a fresh environment, `uv pip install` the rest plus the candidate, run with
`PYTHONPATH=src:packages/data-agent/src`, and for each CLI build the app, render `--help` for it and
every command, and run the three CLI test files with `--no-cov -p no:cacheprovider`. Launch the jobs
with `nohup setsid` and print each environment's resolved versions before reading a result
(learnings #296 and #297).

### The test suite needs Click 8.2 or later, and nothing declares it

**Found by Session 268's matrix and review; reproduced by a skeptic; pre-existing.** (1) Under Click
8.1.8, 31 of the 87 CLI tests fail (**measured by Session 271's review with Typer 0.17.0**; it was 26 of 77
at the close of Session 270 and 18 of 69 at Session 268, and every test that reads `result.stderr` adds
one: Session 269 added two, Session 270 six and Session 271 five) for every Typer from 0.12.4 to 0.17.0, all
`ValueError: stderr not separately captured`: they read `result.stderr`, and Click 8.1's `CliRunner`
mixes stderr into stdout unless told otherwise. The CLIs themselves build and render `--help` there.
(2) `tests/agents/intake/test_cli.py:10` does `import click` (used at `:21`, `click.unstyle`) while no
`pyproject.toml` declares Click: it arrives through Typer up to 0.25, `uvicorn` (the `ui` extra) and
`mkdocs` (the `docs` extra). **Typer 0.26 and later vendor Click and require none**, so when the
lock's Typer (0.24.1) moves past 0.25, an environment synced with `--extra agents --extra dev` only,
which is the CI decoupling job's shape and a developer's, has no Click and that file fails at
collection. **Fix:** declare `click>=8.2` in the `dev` extra (it is a test dependency), or drop the
direct import. **Small**; do both halves in one commit and re-run the three CLI test files under
Click 8.1.8 to see what the declaration changes.

### No circuit breaker on a systematically-failing live sweep

**Filed Session 221. Arithmetic revised Session 225 — the original figure now understates it.**
The S221 retry tripled the SQL/QC block: a sweep's 30 calls become up to 90 when every sample
exhausts. Against `DEFAULT_TIMEOUT_S = 600.0` (`opencode_client.py`), a timeout-shaped systematic
failure goes from ~2.5 h to ~7.5 h before the run reports anything. **Session 225 gave the governance
block the same retry**, so its 25 calls (5 cases x N_SAMPLES) become up to 75 on the same failure —
the worst case is now the sum over three blocks, not one. Note the ceiling is bounded by the timeout,
not by the retry count alone; the point stands either way and the number in this paragraph should be
re-derived, not quoted, when the breaker is built. The cheap, already-diagnosed signature to break on is the one from the item below —
a run whose calls are failing at $0 is an environment fault, not a measurement. **Sketch:** abort the
sweep with a named error after K consecutive exhausted samples (K ≈ 5), so the operator gets the
diagnosis in one minute instead of seven hours of billed nothing.

### An unset `ANTHROPIC_API_KEY` scores as 45 model-quality failures (`opencode` diagnosability)

**Found Session 220**, cost $0 to find and voided one probe run; **filed, not fixed** — that session was
measurement-only. Not a blocker: every committed live path already sources `.env`.

Running the SQL sweep against `opencode` **without `ANTHROPIC_API_KEY` in the environment** returns
**0/45 on `sql_parse`, `sql_exec` and `qc_structural` in 36 seconds at $0**, with every sample logging
`LLMParseError on primary queries -> parse+exec+qc fail`. Three facts combine:

1. `opencode auth list` reports **0 stored credentials** — the CLI has no auth of its own here.
2. `packages/data-agent/.../opencode_client.py:174` shells out via `subprocess.run(argv, **kwargs)` with
   **no `env=`**, so the child inherits the parent environment; `ANTHROPIC_API_KEY` is the only way an
   `anthropic/…` model authenticates.
3. Unauthenticated, the CLI exits 1 with
   `UnknownError: Unexpected server error. Check server logs for details. (ref=…)` — **a message that
   names neither auth nor the missing variable**, and which reads like a provider-side outage.

**Why it matters:** a misconfigured environment and a provider that genuinely cannot write SQL produce
**the same 0% on the same three gate keys**, and the fast-and-free signature (36 s, $0, 45/45) is only
obvious if someone thinks to check call count and spend. This is the same diagnosability class as the
retry asymmetry closed in Session 221 (see that `CHANGELOG.md` entry) — the harness cannot tell a seam
failure from a quality failure.

**Half-fixed, Session 221.** The cheap interim landed: both `sql_sweep.py` `notify(...)` calls now carry
`str(exc)`, so the `ref=…` reaches the log and the cause is searchable. **The item stays open** — the
message still names neither auth nor the variable, so a reader must already know what they are looking
at. Session 221 also **worsened the cost profile of this exact scenario**: the doomed run's call count
rises 45 → 135 as every sample burns its full retry budget (still ~$0 and fast, since the CLI fails in
under a second — but see the circuit-breaker item above, which this scenario is the motivating case for).

**Sketch:** have `OpenCodeLLMClient.__init__` (or the eval credential probe in `tests/eval/`) fail fast
with a named error when the selected model's provider prefix has neither a stored credential nor the
corresponding key in the environment.

### The NO-OP guard cannot see a PARTIALLY inert mutant — 7 of 46 are exposed

**Filed Session 253**, by the session that built the guard, because the header of
`docs/architecture-history/SESSION_NOTES-pointer-collapse.verify.sh` states this limitation and a
statement of a limitation should resolve to a filing.

Session 253's `--self-test` driver compares each mutant's whole 10-tuple of arguments against the
pristine tuple and reports `NO-OP` when they are equal. That catches a mutant whose *only* mutation
has become a no-op — the Session 249 failure exactly. It is structurally blind to a mutant that
mutates **two or more** slots and loses only one of them: the tuple still differs, so the guard
stays silent, and whether the survivor is caught then depends on the mutation that still lands.

**Measured, not estimated** (instrumented copy printing which slots differ, repo untouched):

| slots changed | mutants | which |
|---|---|---|
| 1 | 39 | (unexposed — inertness is total, and the guard sees it) |
| 2 | 3 | `M27`, `M28`, `M44` (`before`, `after`) |
| 3 | 4 | `M38`, `M39`, `M40`, `M41` (`after`, `live_wt`, `new_table`) |

**Lower risk than the bug it follows, and the reason is structural.** All seven derive their
operands from frozen sources — `M27`/`M28`/`M44` from `before` (read at `ddd5660`) plus the pinned
`OLD_BLOCKS`/`FRONT_SUBST`; `M38`–`M41` from `NEW_TABLE.replace(...)` fed through `with_table()`,
which rebuilds `after` and `live_wt` from `before`. None reads the working tree, so none can drift
out from under its needle the way `live_wt` did at `5243242`. This is a gap to close on purpose,
not a fire.

**Not audited in the other eight proofs.** A generic detector exists — instrument each mutant's
argument tuple, or scan for `.replace()`/`re.sub()` call sites whose every execution returns its
input unchanged. Session 253's review ran the latter across all nine and found **zero** totally
dead replace sites today, so nothing is currently broken; the item is that nothing *watches*.

**DONE** = either the guard compares slot-by-slot and reports which slot went inert, or a documented
decision that whole-tuple comparison is sufficient with the seven named above accepted as residual.
**VERIFY:** re-run the slot census; every mutant is either 1-slot or explicitly accepted.

### Neither collapse proof is guarded by anything

Filed Session 254, same review.

`L10` enforces write-once over the ancestor shard proofs from a hand-declared list. `R4/GONE`
asserts every shard the table declares, and its `.verify.sh`, are on disk. **Nothing covers either collapse
proof.** `SESSION_NOTES-pointer-collapse.verify.sh` and
`SESSION_NOTES-pointer-collapse-S254.verify.sh` are not shards, are not in any declared list, are
not matched by the census guard's `SESSION_NOTES-*.md` glob, and CI's loop errors only when it finds
**zero** proofs — so deleting one leaves the gate green.

This matters most for the S254 proof, which the front matter names as the **second custodian** of the
276 replaced lines: *"the retired prose is readable byte-for-byte in three places … embedded verbatim
inside the proof named below."* If that file can vanish silently, one of the three custodians is
unasserted. (Nothing is actually at risk today: the pre-collapse commit `8c9bb35` and each shard's
own banner both survive independently.)

**Small.** Either add both files to a declared write-once list in the style of `L10`, or have each
collapse proof assert the other exists and matches its add-commit blob. The second is symmetric and
needs no new list to maintain.

**A second hole in `L10`'s list, found by Session 277's review of the eleventh trim (a skeptic reproduced it).**
The list is typed by hand and nothing compares it with the shards the table declares. In a clone,
deleting the tenth proof's entry from the eleventh proof's list left all 13 proofs green in both
modes, both guards green, and the eleventh proof's own `--self-test` green ("all 109 mutants caught"):
mutant M55 indexes the list's last entry by position, so it retargets whichever entry is left. The same
edit to the tenth proof against the ninth's entry stays green too, so this is inherited, not new. The
consequence: a later trim that forgets to add the previous proof to the list leaves that proof
editable for good, while the summary line it prints says every ancestor proof is held. `L14/set`
exists to force exactly this handover for the shards; nothing forces it for their proofs.
**Small.** One assertion that the list names the proof of every ancestor shard, with a mutant that
drops one. **Operator call**: ruling F ends the assertion-per-trim convention and permits one only on
evidence of a real gap, and this is that evidence; it is still an assertion added to a proof.

**The same hole seen from the other side (Session 287's review of the twelfth trim, measured by a
perturbation lens).** Until the NEXT trim lists a proof in `L10`'s list, it is not write-once at all:
a one-byte edit to the newest proof, or deleting a required string from its own declarations, passes
all 14 proofs, both guards and its own `--self-test` ("all 109 mutants caught"); only weakening an
assertion that has a sole-catcher mutant is caught. It was equally true of the eleventh proof at the
twelfth trim's parent commit. The one assertion above closes both.

### A quotation can defeat the S254 collapse proof's self-test

**Filed Session 266. Operator call — it changes a custodian proof.**

`SESSION_NOTES-pointer-collapse-S254.verify.sh` builds its oldest-record mutations with
`rfind("### What Session ")` (`:1091` and `:1158`). That is the LAST occurrence of the literal
anywhere in the text, not the last record heading, so a record that quotes the literal after its own
heading moves the anchor into the quotation. The mutation then changes nothing, the mutant survives
and `--self-test` exits 2. Measured by Session 266's mapping analyst on a simulation of its trim:
the cut retained Session 258's record, whose line 1149 quoted `### What Session N Did`, and M43
survived (50 of 50 were caught at HEAD). Session 266 avoided it by rewording that one quotation to
"everything above the first record heading", the operator's ruling at Phase 1, which left both
proofs byte-identical.

**It comes back.** Session 264's record quoted `### What Session 262 Did` in its handoff evaluation
(`SESSION_NOTES.md:313` when this was filed), and Session 266's record quoted the literal too. **The
eleventh trim (Session 277) archived both records, and none stands in the live ledger now** (measured:
no non-heading occurrence of the literal remains in `SESSION_NOTES.md`, so `rfind` lands on Session
318's heading). Whenever the oldest record a trim retains holds such a quotation after its heading,
the same red returns, and the workaround is another reword.

**Small.** Anchor both searches at a line start (`rfind("\n### What Session ") + 1`); the analyst
verified that gives 50 of 50 caught. **Operator call** because it edits a custodian proof that
nothing guards (the item above) in the session that needs it green, which reads as gate erosion
(failure mode 17) even though the anchor is stricter, not looser. Best done together with the item
above, since both are about what protects those two files.

### The ledger table's rows after the eighth are guarded only in form

**Filed Session 266 (the tenth trim's adversarial review). Operator call — it is a guard design question.**

`SESSION_NOTES-pointer-collapse-S254.verify.sh` pins rows 1 to 8, and its `R4` checks each of those
hashes against the git history of its archive. Rows 9 to 16 have no such custodian. The census guard
(`tests/test_session_notes_census.py:422`) composes every cell of every row except the hash, and its
hash slot is only the form `[0-9a-f]{7,40}` or the words `this commit`. Session 266's review committed
each perturbation into a clone and ran every proof and both guards: row 9's hash changed to a wrong
one (7 hex digits) passes all 82 guard tests and every proof; so does `this commit` replaced by a
made-up hash in row 10, an extra trailing cell on a row, and trailing spaces on a row.

The tenth trim resolved row 9's `this commit` with a declared substitution in its proof, typing the hash
after measuring it with `git log --diff-filter=A`. L2 compares the ledger against that same typed value,
so a wrong hash typed on both sides also passes. The eleventh trim (Session 277) copied the pattern for row 10 (`49d23b7`, measured the same way), the twelfth (Session 287) for row 11 (`b461d7d`), the thirteenth (Session 297) for row 12 (`60e9901`), the fourteenth (Session 305) for row 13 (`640524e`), the fifteenth (Session 314) for row 14 (`7c0e90e`) and the sixteenth (Session 322) for row 15 (`00d9abe`); the seventeenth will have to for row 16, which still says `this commit`.

**A second trap, found the same way:** the census guard's row mutants anchor on the newest row's full
text and require it to occur exactly once, so a session record that quotes that row word for word turns
four guard tests red at its own commit, and neither the trim's proof nor the trim commit can see it.
Session 266's record avoids the quotation; nothing tells the next author to. Session 277's review
re-measured it on the eleventh trim: quoting row 11 word for word turns four guard tests red, quoting
row 10 turns three red, and quoting only the first 60 characters of row 11 stays green.

**A third, found by Session 287's review of the twelfth trim (a perturbation lens measured it):** the
sentences in this file that name row ordinals are pinned by nothing, so a trim that forgets one leaves
it false and every guard green. The twelfth advanced four by hand, the thirteenth advanced
the same four, the fourteenth advanced them again, the fifteenth did the same and the sixteenth did too: the sentence ending `the seventeenth will have to for row 16` (twice, in this item's
index row and in this item), `Rows 9 to 16 have no such custodian.`, and, in the quotation item above,
the one naming `Session 318's heading` (hard-wrapped after `Session`, so find it with
`grep -n 'lands on Session$' BACKLOG.md`). Session 297's review mangled each of them in turn: every
proof and both guards stayed green, as for the twelfth. It also found the earlier ordinals in
`CLAUDE.md`'s "since the Nth the S… banner does too" chain unread in the same way. The seventeenth trim
advances them by hand.

**Small.** Options: derive each resolved hash inside the trim's proof from `git log --diff-filter=A`
(the proof already reads git; the census guard deliberately does not, because CI checks out shallow),
and anchor the composed row pattern to the whole line with a mutant. **Operator call** because ruling F
already names the CI guard as the home for table checks, and a hash check that needs history belongs
in a job that fetches it.

### The front matter of `SESSION_NOTES.md` grows 111 to 128 B every trim, and only a judgment constant bounds it

**Filed Session 287 as "has room for one more trim"; restated Session 297 as "has no room for a
fourteenth trim"; settled in part and re-scoped by Session 298, on the operator's ruling. This item
carries no per-trim figure that a trim would make stale: re-measure with `tests/test_read_budget.py`.**

`tests/test_read_budget.py` holds the front matter (every byte above the first record heading) to
8,192 B (`FRONT_MATTER_BYTES`, a judgment constant set in Session 255), and its model of the next trim
reserves the widest existing table row (124 B, row 1) plus 64 B (`ROW_MARGIN`), so the strip can really
reach only 8,004 B before two next-state tests turn red at a trim's own commit. After the thirteenth
trim it was 7,931 B: 73 B of room that counts (a padding probe passed at +73 B and failed at +74 B).

**What Session 298 did.** On the operator's ruling it cut prose no guard reads: the separator row compacted,
the pointer tails of the write-once and bequest paragraphs removed, and the paragraph "The proofs, and what
each can see" replaced by a six-line stub that keeps both links to the collapse proofs. Both guards and all
15 proofs stayed green; the strip fell to 6,191 B. The cut was its own docs commit before the trim, so no trim proof needs a declared substitution for it; the old wording is at `74cc9db`.

**What is left.**
- **The slope.** A trim still adds 111 to 128 B (measured for trims 11 to 16): a table row of 111 to
  124 B, the previous row's `this commit` resolved to a hash, and the ordinals. By bytes the room fits
  12 more trims at Session 322's cut (arithmetic: (8,004 - 6,536) / 121, the measured growth; Session 314's cut gave 13). **The lines arm binds first:** here
  `test_next_state[after-close-out-then-claim]` has 0 lines of margin, so one more table row turns it red. Sessions 318 to 321 are
  16 to 17 KB in 51 to 55 lines; keeping Session 317 too fell 3 lines short, so this trim kept the floor plus the claim stub, not the six
  records that fit under 98,304 B. Close-outs have a budget now (index row).
- **Due whatever is ruled.** The fourteenth trim's proof (Session 305) anchored its front-matter substitution on text
  that had changed, as predicted: the bequest paragraph ends "The standing instructions are in `CLAUDE.md`." The
  fifteenth trim (Session 314) needed no census edit, as predicted; the sixteenth (Session 322) added 17 to `SPELLED` and `ORDINAL`
  (`tests/test_session_notes_census.py:149-159`, on their existing last lines), the first trim to edit a test; the seventeenth
  makes `ORDINAL[total + 1]` (`:427`) raise `KeyError` until they gain an 18; `NUMBER` and `HEAD_NOUN` (`:473-491`) stop at 'seventeen'. Session 298's critic wrote that the cut "lands just before" this wall; it does not, the
  wall is about twelve trims nearer.
- **Options not taken, each measured in Session 298.** Raise the limit (9,216 B buys about 8 trims and
  then the lines arm binds; four literals change: the constant and the sentences in `CLAUDE.md` and
  `PROJECT_CONVENTIONS.md`). Budget only the prose, not the table rows (an 11-line edit in
  `tests/test_read_budget.py` that redefines an S255 constant; the proof loop was not run on the
  prototype). Shrink the guard's reserved row (`ROW_MARGIN` 64 to 0 buys one trim). Move the oldest rows
  out or drop columns: breaks the census guard and the collapse proofs' working-tree arms `C6`, `R6`
  and `R7`, which no write-once guard protects; not recommended.

**Operator call, no deadline.** Re-open at the first trim whose close-out-then-claim state is red, or when the strip
passes about 7,500 B (about four trims left; arithmetic), and choose then between a larger constant, a prose-only
budget, a rolling structure for the table and the reflow in the index row.

### The read-budget guard cannot model "claim, then a wide close-out" from a close-out state

**Filed Session 266 (the tenth trim's review; a skeptic reproduced it).**

`tests/test_read_budget.py`'s `_successor_wide_closeout_then_claim` (`:995`) returns at once (`:1002`) unless
the newest record is a claim stub, so `test_next_state` never composes a claim and THEN a wide close-out
starting from a finished close-out. In the claim state that follows, the wide model parks the K prefix
within about a line of the page, and mutant M01's padded ledger shifts the page by one line, so
`check_k_lines` co-fires and `check_ceiling` stops being a sole catcher. Measured at 45 B per line: a
close-out of 19,650 B, 19,725 to 19,850 B or 21,975 to 22,050 B is green at its own commit and red at
the next session's claim commit; none at 50, 60, 68 or 73 B per line in about 600 samples. The
close-out's own commit cannot show it.

**Wider than that, and a second window, measured by Session 287's review of the twelfth trim (two
skeptics reproduced it and rated it low: a gap in this item's measurement, not a defect of that trim).**
At about 174 and 193 B per line a close-out of 10,788 B and of 13,903 B is green at its own commit and
turns `test_next_state[after-a-wide-close-out-then-claim]` red at the next claim (`check_ceiling` the
sole catcher of no mutant); sizes either side, from 10,336 to 15,283 B at about 300 B per line, stay
green, so the bands are narrow and not monotonic. The sibling mutant M04 had the same kind of fault:
with the four newest records as dense as Sessions 283 to 286 its predicted page fell short of the K
prefix (93 lines against 102) and Session 287's own claim commit went red on
`test_next_state[after-a-trim-then-its-close-out]`; `3ef1a1b` fixed it by padding the mutant's tail
with blank lines until the page keeps pace, and M01 is the same shape. **The close-out's own window is
narrow too:** `check_k_lines` binds first, not the bytes. Session 286's record holds 10,972 B in 41
lines (268 B per line), so the two newest records must end before a predicted page of about 270 lines,
and a hard-wrapped close-out of 12,469 B at 125 B per line is red at its own commit. About 11 KB (at
110 to 125 B per line) or 12 KB (at 140) is the largest that keeps both its own commit and the next
claim green; at the ledger's own width of about 300 B per line, 9 to 13.6 KB is green with scattered
holes. Which sizes are green depends on the newest records, so re-measure with the rehearsal below
rather than quote this.

**Behind it, a recurring cause (learning #287).** `_m08_the_retention_rule_has_no_compliant_cut` exists
to make `check_satisfiable` fire alone. It has been repaired five times in four sessions (256 twice,
258, 262 and 266), and each repair held the quantity the previous red had named. Session 266's was the
bytes of the page's head, which the pad had entered although it sat beyond the K prefix.

**Small.** Add a parametrisation that runs `_successor_claim` and then `_successor_wide_closeout_then_claim`
from a close-out state (the skeptic verified it is red from there on the failing sizes and the other
tests stay green), and assert `page_estimate(mutated) == page_estimate(original)` inside M08, so a promise
it cannot keep is a build error. **Until then:** before committing a close-out, put a claim stub for the
next session above it in a scratch copy and run `uv run pytest tests/test_read_budget.py --no-cov`.
The durable fix for the M01 half is the one `3ef1a1b` applied to M04: pad M01's tail until the predicted
page keeps pace with the K prefix.

### The proof loop is written out twice, and nothing makes a session run it

**Ruled in Session 300 (operator): (a) accept CI as the backstop; no `pre-push` hook; no routine push, which stays the operator's.** Filed in Session 253 as "CI runs the proofs on push, and this repository pushes in bursts"; the measurements and the rejected options are in Session 300's record. The filed premise ("four sessions late") measured bringing a new CI job online: a `pre-push` hook fires when CI does, and with the job in place Session 249's break would have reached `origin` 2.95 hours after the commit. Its cause was an edit to `SESSION_NOTES.md`'s front matter, outside the directory the proofs live in, so a path filter would have missed it.

**Done:** the loop in `CLAUDE.md` requires `SELF-TEST OK`, as `ci.yml` does (a proof with no self-test mode exits 0 without it).

**Left, optional:** the loop is prose in `CLAUDE.md` and shell in `ci.yml`, and no gate makes a session run it. One script (parallel, about a minute), called from `CLAUDE.md` first and from `ci.yml` only once it has run on a CI runner, would make the two copies one. **Build it when** a second break traces to an edit of a proof's inputs, or the serial run is longer than the operator will wait. "None since Session 253" is thin: 54 of 311 commits were re-run in both modes, all green, and the rest are unexamined. Widening either loop to `docs/archive/` is declined (the Session 308 ruling, in the `HANDOFFS.md` archive item below): that proof has no self-test mode and would turn the loop red, and it reads only the trim commit's git objects.

### The `SESSION_NOTES.md` shard is past the agent read cap and nothing watches it

**Filed Session 222 by the session that created it**, deliberately not fixed there — the fix lives
upstream in a repository this project does not own.

`docs/architecture-history/SESSION_NOTES-through-S216.md` is **24,564 record lines** (24,590 total). A default
agent `Read` of it is **refused outright** — `File content (3.9MB) exceeds maximum allowed size
(256KB)`, zero content returned, measured Session 249 — so it cannot be read in one pass at all.
The refusal is loud and `offset`/`limit` still reach every line, which is the part the original
filing got wrong: the defect the trim was scoped to remove was relocated, not eliminated, but it was
never the *silent* loss this item claimed until Session 249. **Sessions 224, 228, 231, 235, 239, 242, 245, 256, 266, 277, 287, 297, 305, 314 and 322 widened this:**
there are now **sixteen** unwatched shards. The second, `SESSION_NOTES-S220-through-S217.md` (804 lines), the
third, `SESSION_NOTES-S224-through-S221.md` (933 lines), the fourth,
`SESSION_NOTES-S227-through-S225.md` (790 lines), the fifth,
`SESSION_NOTES-S231-through-S228.md` (976 lines), the sixth,
`SESSION_NOTES-S235-through-S232.md` (1,057 lines), the seventh,
`SESSION_NOTES-S238-through-S236.md` (644 lines), and the eighth,
`SESSION_NOTES-S241-through-S239.md` (792 lines), were each probed with a default `Read` in
Session 249: the S224, S231 and S235 files **truncate** (26,374 / 27,077 / 30,683 tokens against a
25,000-token cap, announced in full), and the S220, S227, S238 and S241 files return whole. The ninth, `SESSION_NOTES-S248-through-S242.md` (1,732 lines), was probed by Session 256 with an explicit `offset`/`limit` `Read` spanning the whole file: **48,717 tokens**, so a default `Read` of it truncates too. The tenth, `SESSION_NOTES-S257-through-S249.md` (1,498 lines), was probed by Session 266 the same way: **42,378 tokens**, so a default `Read` of it truncates as well. The eleventh, `SESSION_NOTES-S269-through-S258.md` (1,754 lines), was probed by Session 277 the same way: **50,371 tokens**, so a default `Read` of it truncates as well. The twelfth, `SESSION_NOTES-S279-through-S270.md` (1,352 lines), was probed by Session 287 the same way: **51,663 tokens**, so a default `Read` of it truncates as well. The thirteenth, `SESSION_NOTES-S289-through-S280.md` (711 lines), was probed by Session 297 the same way: **46,379 tokens**, so a default `Read` of it truncates as well. The fourteenth, `SESSION_NOTES-S298-through-S290.md` (462 lines), was probed by Session 305 the same way: **44,531 tokens**, so a default `Read` of it truncates as well. The fifteenth, `SESSION_NOTES-S306-through-S299.md` (487 lines), was probed by Session 314 the same way: **46,313 tokens**, so a default `Read` of it truncates as well. The sixteenth, `SESSION_NOTES-S317-through-S307.md` (574 lines), was probed by Session 322 the same way: **53,456 tokens**, so a default `Read` of it truncates as well. Line
counts do not predict that and never did — the cap is token-denominated — so the claim this item
carried until Session 249, that all seven newer files read whole, was false. Every future trim adds another unwatched path. (The 924 figure this item carried for the
third shard was wrong; 933 is the measured `wc -l`.) Verified: `READ_CAP_WATCHED`
(`methodology_dashboard.py:287-288`, consumed at `:1481`) is an **exact-path membership test** over
`SESSION_NOTES.md`, `CHANGELOG.md`, `HANDOFFS.md` and three `BACKLOG.md` locations. The shard is in
none of them, is not LOC-discounted as a framework doc (`FRAMEWORK_SEED_DOCS` is root-anchored,
`:684-690`), and raises no "large files" row either (that check gates on `ext in SOURCE_EXTS`,
`:2929-2936`). **So no tooling will ever warn about it.**

**The premise is not only prose — it is a CONSTANT in three write-once proofs, and one of them is
green while certifying a falsehood.** `"read_cap": 2000` is declared in the S235, S238 and S241
proofs, and `L12` fails a cut whose shard's LINE count reaches it, with the message
*"truncates in silence"*. Measured Session 249: that shard's line count is nowhere near 2,000
— it is composed above and deliberately not restated here — so the arm passes and the proof
certifies the file as readable in one pass, while a default `Read` of it returns an announced
PARTIAL view at 30,683 tokens against a 25,000-token cap.
**A green, self-tested assertion certifies as readable a file that cannot be read in one pass.** All
three proofs are pinned byte-for-byte by `L10` and can never be corrected. A future proof must
declare the cap in bytes, or not declare it at all. **A byte proxy is derivable here, and the claim
that nothing in this repository can measure the harness — which this item asserted earlier in
Session 249 — is too strong.** Measured at the three cuts probed this session, a default `Read`
stopped after 54,904 / 55,470 / 55,126 bytes; the fleet tool's computed `READ_CAP_BYTES` of 56,750
over-predicts each by under 3.4%. **The ninth trim (Session 256) changed all FIVE things this item
listed** — the `SIZE_PROSE` row keyed to `read_cap`, the `read_cap` key in `SIZES`, the `L12/cap`
arm, the `M63` mutant and the `--self-test` summary line, each re-targeted to the 262,144-byte
refusal ceiling — **and its banner states that ceiling instead of the false premise.** Eight of the
sixteen banners state the 2,000-line cap and seven of them the silent truncation; the ninth, tenth, eleventh, twelfth, thirteenth, fourteenth, fifteenth and sixteenth do neither.

**Three live files are past the real cap too, and two of them return NOTHING.** Measured Session 249
by a default `Read`: `PROJECT_LEARNINGS.md` (272.5 KB) and `CHANGELOG.md` (626.4 KB) are **refused
outright** — `exceeds maximum allowed size (256KB)`, zero content returned — while `SESSION_NOTES.md`
and this file truncate with an announced notice. `CLAUDE.md`'s Learnings pointer directs every session
to read `PROJECT_LEARNINGS.md` when a task resembles earlier work, and that instruction currently
returns nothing at all. This **corrects** Session 248 §12.3, which derived "4.19x the cap" from a
bytes-per-token ratio and therefore predicted truncation: the observed behaviour is refusal, which
delivers none of the file rather than part of it. Not fixed here — Option A was the premise
correction. **Ruled 2026-09-10 (Session 255):** both files are declared over the ceiling and each is
filed as its own remediation item above; at that ruling they measured 291.7 KB and 643.0 KB.
**Narrowed 2026-09-14 (Session 257):** `CHANGELOG.md` is outside the read budget, so only
`PROJECT_LEARNINGS.md` is still declared; the other item now records only that file's order.
**Ruled 2026-11-09 (Session 304):** `PROJECT_LEARNINGS.md` leaves the read budget too, so applying
that ruling empties the declared list (see that item for the work list).
**Applied 2026-11-09 (Session 306):** the declared list is empty (`KNOWN_REFUSED` in
`tests/test_read_budget.py`), the guard's scope is `SESSION_NOTES.md` and `BACKLOG.md`, and
`PROJECT_LEARNINGS.md` is outside the read budget as `CHANGELOG.md` is. That item is closed and
removed from this file; its ruling, evidence and costs are in
[`docs/planning/ledger-budgets-review.md`](docs/planning/ledger-budgets-review.md) §17. The pointer
in `CLAUDE.md` that the sentences above say returns nothing now tells a session to search the file,
and gives the commands.

**The same false claim is repeated inside the write-once shards and their proofs, where it can
never be repaired.** Those copies join the stale banners this project already documents as
permanently-false-but-frozen. Enumerate them with
`git grep -nE '2,?000|no error and no missing-data marker' -- 'docs/architecture-history/*'` rather
than trusting a count typed here; the classified breakdown (cap-value vs silence, live vs frozen) is
[`docs/planning/ledger-budgets-review.md`](docs/planning/ledger-budgets-review.md) §1.4. **Session 249
corrected every live site and left every frozen one alone.**

**What ships today is prose, and prose only:** the pointer block's second paragraph in
`SESSION_NOTES.md`, the corresponding paragraph of each shard's own banner, and the `CLAUDE.md`
adaptations subsection. Warnings in prose are weaker than one entry in a watched set — and the count
of files carrying them grows by one at every trim, which is the wrong direction.

**Why it was not fixed in Session 222.** The remedy is a `READ_CAP_WATCHED` entry (or a glob) in
`methodology_dashboard.py`, which lives at `~/Development/methodology` and is synced to 13 projects.
Editing it here is forbidden (`CLAUDE.md`; `NOTICE` §1) and editing it upstream is a change to shared
fleet tooling — **an operator call, not an implementer's**, and a different repository's session.

**Options, in ascending cost:** (a) add the shard's path to `READ_CAP_WATCHED` upstream — smallest,
but hardcodes one adopter's filename into fleet tooling; (b) make the watch a **glob** over
`docs/archive/**` and `docs/architecture-history/SESSION_NOTES-through-*.md` — generalises to every
adopter that ever shards a ledger, and is the shape the dashboard's own comment implies it wanted;
(c) accept prose-only and record the acceptance. **Recommended: (b)**, upstream, its own session in
the methodology repo. Note (b) also fixes the same blind spot for the 5 fleet projects that already
have shards under `docs/archive/`.

**⚠ That option was written in Session 222 for a one-shard world and no longer works as stated.**
Measured Session 249: `SESSION_NOTES-.../SESSION_NOTES-through-*.md` matches **one** of the eight files
that existed then — `PROJECT_CONVENTIONS.md` §3 mandates the range form `<STEM>-<NEWEST>-through-<OLDEST>.md`
for every non-first shard and fifteen trims have obeyed it — and `docs/archive/` does not exist in
this repository at all. Any implementer of (b) must re-derive the pattern first. **And the premise
half of this item is already fixed upstream:** the canonical dashboard was re-denominated onto
bytes on 2026-08-26 (`9e71f83`, `READ_CAP_TOKENS = 25_000`, `READ_CAP_BYTES` computed from it,
the line rate deleted), so what remains here is the WATCH-LIST coverage question, not the cap's
unit. The copy at `~/Development/methodology_dashboard.py` is the stale v2.15.2 and still declares
`READ_CAP_LINES = 2000`; sync it before quoting anything it reports.

### A clean `git merge` or `git pull` carrying a wiki change still publishes nothing

**Filed Session 241, from executing the two items this replaces.** Not a regression — a gap their
diagnosis did not reach, found while proving the fix.

Session 234 filed `.githooks/post-commit` as blind to merge commits, and it was: `git diff-tree
--no-commit-id --name-only -r HEAD` prints nothing for a merge. `72b5718` fixed that with
`--diff-merges=first-parent` (`-m --first-parent` is **not** the fix — `diff-tree` ignores
`--first-parent` when `-m` is given and emits the union over all parents).

**But most merges never reach `post-commit` at all.** Verified in a synthetic repo with both hooks
installed as echo stubs: a clean `git merge --no-ff` fires **`post-merge`** only; `post-commit` fires
for a merge just when the user finishes a *conflicted* merge with `git commit`. This repository
installs no `post-merge` hook, so a clean merge or `git pull` that carries a wiki change publishes
nothing, silently — the same fail-open the two closed items were about, one hook over.

**Fix:** add `.githooks/post-merge`. It must diff **`ORIG_HEAD..HEAD`**, not `HEAD` — a fast-forward
`git pull` advances many commits at once and `diff-tree HEAD` sees only the tip. Guard the squash
case (`$1 = 1`), where no commit was created. **Cost: small.**

**Already pinned:** `tests/scripts/test_wiki_publishing.py::test_a_clean_merge_never_reaches_this_hook`
asserts the publisher does *not* run, so the gap is visible and the test reddens if git ever changes.

### The docs toolchain has no version ceiling — `mkdocs-material>=9.0` admits a major bump

**Filed Session 243, from executing the `uv.lock` / `paths:` ruling.** Not a regression — the other
half of the option the operator did not take, and a deferral that has been outstanding since the
tutorial renderer landed.

`pyproject.toml:41-42` declares `mkdocs>=1.5` and `mkdocs-material>=9.0` — **neither has an upper
bound**, so `uv lock --upgrade` may resolve a major version. This was deliberate:
`docs/architecture-history/tutorial-renderer-migration-plan.md:291` risk #1 says *"A future Material
10 would be a separate review pass. Implementer may choose a tighter ceiling (`<10`) for safety"*,
and `CHANGELOG.md:960` records that the implementer chose not to.

**Why it matters here specifically.** `mkdocs.yml:22-26`'s `exclude_docs` allowlist is a fail-closed
`/*` plus negations, and `!/assets/` is load-bearing because MkDocs applies those patterns to the
**theme's** static files, not just `docs_dir`. That interaction already shipped an unstyled public
site for four weeks (2026-07-27 `b27cc98` → 2026-08-22, Session 237). A theme reorganisation is
exactly the kind of change a major bump makes.

**Session 243 substantially de-risked this, which is why it is small and not urgent.** With `uv.lock`
now in the `paths:` filter and `uv sync --extra docs --locked` asserting the lock governs, a major
bump now *fires a build* and meets `scripts/check_site_assets.py` **before** `gh-deploy` — so it
fails as a red job rather than as a silent unstyled publish. The ceiling is defence in depth: it
stops the resolution instead of catching its result.

**Fix:** `mkdocs>=1.5,<2` and `mkdocs-material>=9.0,<10`, then `uv lock` and commit the lock.
**Non-binding today** — PyPI's latest is `mkdocs-material 9.7.7` / `mkdocs 1.6.1`; 10.x does not
exist (measured 2026-08-24). **Cost: small**, 2 lines + a lock refresh. Note that the lock refresh
itself now fires a deploy, which is correct and is the point.

### Two delivered plans are still filed under `docs/planning/` — `httpx-adapter-migration.md` and `repository-rename.md`

**Filed Session 234 (Phase 5), from `repository-rename.md` §8.1 finding 4.**
`docs/methodology/PROJECT_CONVENTIONS.md` §3: active plans live at `docs/planning/`, and when a
plan's primary scope is delivered it moves to `docs/architecture-history/`. This one's scope is
delivered and it has not moved.

**§8.1's framing is spent — do not carry it forward.** It said the file's *"2 old-name hits would
become historical the moment it is archived — which would shrink this rename's scope by one file.
Worth doing before execution if it is cheap."* Session 233's `1865fc2` rewrote both in place, so the
count is **0** and there is no rename saving left to collect. What remains is filing hygiene, plus
the question the move actually raises: archiving it re-points every citation of its path.
**Cost: small, but do the referrer sweep first** (`git grep -l 'httpx-adapter-migration'`), and it
needs an operator call on whether it moves at all.

**And it is now two files, not one.** `docs/planning/repository-rename.md` went **EXECUTED** in the
same commit that filed this item, so it is the identical case — a delivered plan still sitting in the
active-plans folder. It is the heavier of the two: it is cited from `CLAUDE.md`, `SESSION_NOTES.md`,
`enterprise-migration.md` and its own §7.2 allowlist, and **moving it would change a path that its own
completion criterion matches on**. Rule on both together, or on neither.

### Enterprise migration (`docs/planning/enterprise-migration.md`)

Land the `feat/bedrock-mantle-migration` branch on `origin/master`, converge the three
documentation surfaces, and provision a one-time enterprise clone of the repository + wiki.
**Goals 1 and 2 (land the branch, close the public exposure) are complete** — Phases A1–A4 done
(Sessions 186–189, `41ab834`/`b27cc98`/A3's `35ccbd9`/A4's landing PR #2 → `master@9cabe0e`).
**Correction:** the prior version of this entry (written by Session 188) claimed A4 was still
open and that a later session would mark "Goals 1–2 done" here — that update never actually
landed (Session 189's close-out claimed it did; `git log -- BACKLOG.md` shows no commit between
Session 188's `35ccbd9` and this one touched this file). Fixed by Session 190.

**Plan-revision session done (Session 194, 2026-07-28):** `enterprise-migration.md` §1.3 now
reconciles the operator's 2026-07-27 sequencing decision (D3 + the "platform team" bucket — D4,
D5, D8, D9, D14, D15, D16 — resolved post-fork, inside the clone, not reported back to this
repository; the "security" bucket, D10/D13, is unaffected and stays live) with the plan's phase
gates, §3 Decision Register, dragon #20, §6, and §7. The phase list below reflects the revised
plan; the bullets below are a summary — `enterprise-migration.md` is authoritative.

**Phase C4's gate is now fully satisfied (Session 195, 2026-07-28):** B2 (below) is DONE. C4 can
run as soon as the operator supplies D9 (destination host), D5 (import strategy), D4 (DCO), D8
(wiki destination), and D16 (release disposition) live at that session's start — see
`enterprise-migration.md` Phase C4's "Before step 1" note and dragons #22/#24. This repository does
not pre-answer those five; whoever runs C4 gets them from the operator directly.

**Readiness audit (Session 263, 2026-09-21): not ready yet, but close.** A 13-agent read-only audit
(six dimensions, each adversarially re-verified) measured the tree against the plan; this list is
what the plan's text does not yet say — the plan stays authoritative on the phases. Its one
blocker — local `master` 10 commits ahead of `origin`, which a mirror of `origin` would have dropped
for good, `1e53c20`'s `redact_secrets` fix among them — was cleared the same session by the
operator's push (`f987a6f..0adc8ae`, CI green, 1,481 passed). It reopens whenever a session leaves
commits unpushed. **Do on the original before forking** — the clone cannot receive a fix later:
1. `docs/methodology/README.md:361-369` still carries the superseded no-redistribution licence and
   links a `LICENSE` that does not exist (upstream relicensed to MIT in `49a103a`; `bin/sync` does not
   distribute this file). Fix `NOTICE` with it: `:28` says no listed file has a copyright header,
   `:40` names the canonical upstream as the sync source (it is the operator's fork), and it never
   cites the public relicense.
2. `4795c29` (Session 189's close-out record) exists only on local `feat/bedrock-mantle-migration`:
   push it or drop it deliberately.
3. Tag `v0.3.0` (D12's tag half): both `pyproject.toml` files say 0.3.0; only `v0.1.0`/`v0.2.0` exist.
4. Refresh `audits/2026-07-28-b2-import-readiness.md`: 385 commits scanned where history has 579, a
   pre-rename wiki path, and 39 placeholder database-URL credential lines left unclassified.
5. Give Phase C4 a local-vs-`origin` parity pre-flight (`git ls-remote origin` against local `master`,
   and CI green on that tip); it has none.

**C4-time facts the plan does not carry:** a squash import or signed-history rewrite (D5/D4) turns
every ledger proof red permanently. `git push --mirror` carries `refs/pull/*`, which GitHub-family
hosts reject, and `gh-pages`, which bundles `wordcut.js` from `mkdocs-material` (upstream LGPL-3.0;
Python runtime deps remain copyleft-free) — push `refs/heads`/`refs/tags` explicitly. On GHES,
disable Actions before the push or `publish-tutorial.yml` fires. `scripts/publish_wiki.sh:48` falls
back to the personal wiki when `WIKI_CLONE` is empty, and the C4/C5 "fails closed" check *runs* the
publisher — step 4 must land before that check or any hook. Stale figures: the wiki has 44 commits /
25 pages (plan: 33 / 23), 188 intra-wiki links (plan: 157), and step 6's `SESSION_RUNNER.md:209`
text is now `CLAUDE.md:75`. Arm 1 of the independence check measures 243 hits against "→ 0"; its
exclusions need a ruling. **C2 was never started** (htmx from unpkg, no intake-UI auth,
`MPC_HOST_URL` ignored, stores created 0644, `--model` defaults wrong for Bedrock, proxy/CA
undocumented) — not a C4 gate, so it becomes the clone's work. Evidence: `SESSION_NOTES.md`,
Session 263.

- **B1 — The legal packet.** **D3-independent core: DONE (Session 190)** — wiki LGPL mislabeling
  fixed, root `SECURITY.md`/`CODEOWNERS`/`THIRD-PARTY-LICENSES`/baseline `CONTRIBUTING.md`/`NOTICE`
  added, D1 attribution in place. **Full B1 (the corporate DCO/CLA mechanism section) is no longer
  a session this repository schedules** — per §1.3, it depends on D3/D4/D9, all deferred post-fork;
  it will be authored inside the enterprise clone, not here. B1's D3-independent core is the actual
  gate on Phase C4, and it's satisfied.
- **B2 — Import readiness.** **DONE (Session 195).** `.gitleaksignore` + classification table +
  secrets attestation + external-asset register at `audits/2026-07-28-b2-import-readiness.md`;
  `releases-export.json`/`prs-export.json` at repo root. The three GitLab pilot projects
  (`subrogation-pilot`, `-v2`, `-v3`) and the two GitHub Releases + tags are registered with a named
  disposition (undecided/D16 for the Releases and pilot projects — recreate-vs-pointer and
  migrate-vs-leave stay live D16/operator calls, not pre-decided). **The three `.env` credential
  rotations, originally flagged here as not done: RESOLVED as not required (Session 198)** — the
  rationale ("so the clone never depends on personal dev credentials") was wrong; Phase C4 step 1's
  `git clone --mirror` already carries zero credential values, so rotation was neither necessary
  nor sufficient. See `docs/planning/enterprise-migration.md` §1.4 and Phase C4 step 9 (corrected):
  the real requirement is provisioning `<enterprise-clone>` with enterprise-owned credentials at
  C4 time, not rotating the personal ones beforehand — no pre-fork action needed. The 162 MB
  `.git`/loose-objects fact from §2.9 is pre-existing repo state, not a B2 action item — `git clone
  --mirror` (C4 step 1) repacks on push regardless.
- **B3 — LGPL removal.** **DONE** (both LGPL SDKs removed via `docs/planning/httpx-adapter-migration.md`,
  Sessions 191–193 — see `CHANGELOG.md`'s 2026-07-27/2026-07-28 entries). D11 is moot; no further action.
- **C1 — Bedrock enterprise correctness.** **Narrowed by §1.3.** **D10 RESOLVED (Session 199):
  Regional. D13 RESOLVED (Session 200):** `require_sigv4` sub-scope only (guard completeness + env
  wiring), not `http_client`. **`bedrock-enterprise.md` §0's three security questions RESOLVED
  (Session 201, 2026-07-29, operator):** Guardrails not mandated, FIPS not mandated (mantle path
  confirmed correct — the plan's scope, which assumed "no" to both, was right), runtime quota
  expected yes (established enterprise account) but not independently verified. **Phase C1's own
  bundled scope is DONE (Session 202, 2026-07-29):** fixed the stale/false `base_url` claims in
  `bedrock-enterprise.md` §4 (it wrongly said the override "does not yet" exist, and wrongly cited
  `ANTHROPIC_BASE_URL` — the SDK's Bedrock-mantle client actually reads a different, mantle-specific
  var, `ANTHROPIC_BEDROCK_MANTLE_BASE_URL`, verified against the installed SDK 0.94.1 source);
  documented that var in `.env.example` and §7; extracted the §3 IAM policy into two standalone
  applyable JSON artifacts — `docs/deployment/bedrock-mantle-execution-role-permissions.json` (the
  real permissions policy) and `docs/deployment/bedrock-mantle-execution-role-trust.json` (the
  trust policy, `Principal` left an explicit D14-blocked placeholder, not guessed). **Phase C1 is
  now fully complete** — no scope remains; D14's trust-relationship fill-in is the enterprise
  clone's own post-fork work, per §1.3.
- **C2 — Runtime, network, and data-at-rest readiness.** **Narrowed by §1.3.** **D13 RESOLVED
  (Session 200) — D13 was this phase's only gate, so C2 is now fully ungated and schedulable.**
  D15's dependency (index-variable documentation) is carved out and deferred post-fork.
- **C2b — Deployment artifact.** **Out of scope for this repository (§1.3)** — its only gate (D14)
  is unanswerable here; this is now the enterprise clone's own future work, not a session this
  repository will schedule.
- **C3 — CI and supply-chain hardening** (targets the enterprise clone's own CI). Gated on **C4
  complete only** — D9/D15 no longer need a written answer here, but the operator must supply both
  live at C3's session start (same pattern C4 uses for D9/D5/D4). Still a session this repository
  schedules, even though its edits land inside `<enterprise-clone>`.
- **C3b — Generated-project CI portability.** **DONE (Session 205, 2026-07-29).** New `CIHostConfig`
  dataclass (base image, index URL, action prefix, pre-commit repo — default to today's public
  values) threaded through `governance_templates.py` → `WebsiteAgent` → the website agent CLI →
  `scripts/run_pipeline.py`'s new `MPC_CI_*` env vars, so pipeline-generated projects can target
  enterprise-internal hosts instead of Docker Hub / the public GitHub Actions marketplace / public
  PyPI / the public `astral-sh/ruff-pre-commit` mirror. Verified: fake-mode run with all four env
  vars set → 0 public-host matches across 39 generated files; unset → public values unchanged.
  See `docs/planning/enterprise-migration.md` Phase C3b for the full breakdown.
- **C4 — Enterprise clone provisioning ("the fork").** Gated on **A1–A4 complete (done), B1's
  D3-independent core complete (done), and B2 complete (done, Session 195) — the gate is fully
  satisfied**. D4/D5/D8/D9/D16 no longer need written answers here; the operator supplies them live
  at C4's session start.
- **C5 — Fork independence verification.** Gated on **C4 complete only** — D16 no longer a written
  pre-req; C5 records whatever the operator decided, live, inside the clone (not back into this
  repository's own tracking).
- **Executive summary / stakeholder readiness dossier — DONE (Session 196).** Requested by the
  operator, 2026-07-28; produced Session 196, 2026-07-28/29. Delivered as
  `executive-summaries/stakeholder-readiness-dossier.qmd` (+ reproducible `.html`/`.pdf` renders,
  gitignored per the `business-value-capture` precedent — the `.qmd` is the committed source of
  truth), covering all three requested sections: (1) business benefit of the pipeline, with an
  honest evidence/limits split (real engineering smoke-test traction vs. no claims-team adoption
  yet); (2) legal safety, re-derived fresh against D1/D2/D3 and the §2.7 licence table (MIT
  consistent, zero LGPL/GPL/AGPL, third-party methodology material under a documented permission
  grant) plus two open items surfaced independently — the generated-project license gap and the
  published wiki's own lack of a license (**both closed, Session 197** — see the dossier's own
  "Open items and owners" table); (3) enterprise-environment readiness across security,
  testing, data readiness, and Bedrock readiness, each split into resolved vs. genuinely open with
  named owners cross-referenced to the plan's §3 decision register and C1-C3 phases. Built via a
  research → draft → 4-lens adversarial verify → fix workflow; verify found 1 blocking gap (the
  wiki-license omission) and 4 minor gaps (an unsubstantiated third disposition option, and three
  "Unassigned"-owner claims that actually duplicate already-scoped C2/C3 phase items) — all fixed
  and spot-checked live before commit (commit counts, license files, LGPL-freedom, wiki license
  absence, and test-collection count independently re-verified, not just trusted from the
  sub-agent). **Phase-structure decision (resolved by this session, as the prior note left open):
  standalone document, not a new lettered A/B/C phase** — it does not gate or get gated by any
  phase; Phase C4's gate (A1–A4, B1-core, B2) remains independently satisfied. Recommendation
  stated in the document: proceed to the fork, carrying the open-items table forward.

**Open decisions this repository still tracks:** none, from either the D-numbered register or
`bedrock-enterprise.md` §0's three (non-D-numbered) security questions — **everything in the
security bucket is now answered.** **D10 (Bedrock endpoint Regional vs Global) is RESOLVED (Session
199, 2026-07-29): Regional** — operator accepted the recommendation; recorded in
`enterprise-migration.md`'s Decision Register and `bedrock-enterprise.md` §5, with the hard-block
residency SCP templated at `docs/deployment/bedrock-residency-scp.json` (specific region allowlist
still an open platform-team placeholder). **D13 (wire `require_sigv4`/`http_client` to app/env) is
RESOLVED (Session 200, 2026-07-29)** — its `require_sigv4` sub-scope only: the guard now checks
both SDK-recognized bearer-token env vars (`AWS_BEARER_TOKEN_BEDROCK` and `ANTHROPIC_AWS_API_KEY`,
was only the first) and defaults from a new `BEDROCK_REQUIRE_SIGV4` env var when not passed
explicitly; recorded in `enterprise-migration.md`'s Decision Register and `bedrock-enterprise.md`
§7. `http_client` wiring remains undone, as the recommendation itself deferred it pending
TLS-inspection confirmation. **`bedrock-enterprise.md` §0's three security questions are RESOLVED
too (Session 201, 2026-07-29, operator):** Guardrails not mandated, FIPS not mandated (mantle path
confirmed correct), runtime quota expected yes (established enterprise account) but **not
independently verified** — that verification needs live access to the actual enterprise account
and is carried forward as a flag, not a blocker, since C1's own remaining scope makes no live AWS
calls. **Phase C1 is now fully complete (Session 202, 2026-07-29)** — its own bundled scope (the
stale `base_url`/`ANTHROPIC_BASE_URL` doc fix, the §3 IAM-permissions-policy extraction into
applyable JSON artifacts) is done; see the C1 bullet above for the full breakdown. No scope remains
in this repository for C1. **Phase C2's gate was already cleared by D13 alone** (D13 was C2's sole
listed gate) — C2's own
scope (htmx vendoring, intake UI auth posture, the `MPC_HOST_URL` gap, plaintext-at-rest,
`run_pipeline.py:450`) is itself untouched but no longer blocked from starting.

**Decisions no longer tracked here (§1.3):** D1, D2, D6, D7, D11, D12 are already answered;
**D3, D4, D5, D8, D9, D14, D15, D16** are resolved by the operator after Phase C4 runs, inside the
enterprise clone, live — not written up in this repository's Decision Register, `BACKLOG.md`, or
`SESSION_NOTES.md`. Whoever runs C3/C4/C5 must get the relevant answers directly from the operator
at that session's start (`enterprise-migration.md` §4's "Before step 1" notes and dragon #22/#24).
See `docs/planning/enterprise-migration.md` §3 for the full Recommendation-column text, preserved
as forward context for whoever eventually answers these inside the clone.

---

Most recently completed: **`httpx-adapter-migration`** (`docs/planning/httpx-adapter-migration.md`)
— all three phases DONE and LANDED (Phase 1 GitLab: Session 191; Phase 2 GitHub: Session 193; Phase
3 optional rename: Session 203). Zero direct dependencies are LGPL as of Session 193's `9aad76b`.
Full per-commit breakdown in `CHANGELOG.md`'s 2026-07-27/2026-07-28/2026-07-29 entries.

Previously completed: **harden the `cycle_time` cadence definitions and corpus**
(gap #2 robustness follow-up) — Session 177 refined `CYCLE_TIME_DEFINITIONS` to
discriminate `tactical`/`operational` on **output purpose** (not run frequency) and
added the role≠frequency corpus case `claim_workqueue_triage` (live cycle_time 60/60 =
100%, gate assert PASS). The operator **deferred** the optional event-driven/episodic
`CycleTime` member (YAGNI — no corpus case needs it; a schema-`Literal` change with a
larger blast radius); reopen only if such a case arises. See `CHANGELOG.md` and
`tests/eval/PHASE_E_AGREEMENT_REPORT.md`.

---

### `README.md`'s test counts are hand-typed and will drift again

**Filed Session 247; the drift it reported was fixed in Session 250.** The three stale rows —
`data_agent_package/` (207 → **257**), `eval/` (94 → **157**) and `test_llm_json_parity.py`
(16 → **34**) — were corrected against a fresh collection pass, not pasted from the filing. At that
pass `pytest --collect-only` reported **1,347** collected, of which 9 skip without live LLM
credentials, and every per-directory row in the block agreed with it, including the three that sum
into `agents/` (155 intake + 199 website + 19 data). The rows sum to the collected total.

**What is still open is the class, not the instance.** Every count in that block is typed by hand
and nothing derives it — this is the fourth surface in this repository to state a count nobody
derives, after the shard census, the size figures and the span sentences.
`tests/test_session_notes_census.py` covers the shard census only; a sibling check that composes
these rows from a collection pass would close the class instead of the instance. That is a design
call, which is why the item stays rather than closes. The alternative is to accept that the block
is re-measured by hand whenever someone notices, with this command:

```bash
uv run pytest --collect-only -q --no-cov 2>/dev/null | command grep '::' \
  | sed 's|^tests/||' | awk -F'/' '{print ($2==""? "ROOT:"$1 : $1"/")}' \
  | sed 's/::.*//' | sort | uniq -c | sort -rn
```

### The wiki's `Contributing.md` carries a second, older test census

**Filed Session 250, found while sweeping for other copies of the counts `README.md` states.**
`docs/wiki/model_project_constructor/Contributing.md` — the "Current snapshot" paragraph and the
`grep` command beneath it annotated *"997 at time of writing"* — counts test **functions** per
directory (`def test_` occurrences), a different measure from `README.md`'s collected tests, and the
page says so itself. Measured with the page's own method at Session 250:

| directory | page says | `def test_` now |
| --- | ---: | ---: |
| `orchestrator/` | 211 | 211 |
| `data_agent_package/` | 199 | **225** |
| `agents/website/` | 191 | 191 |
| `agents/intake/` | 150 | 150 |
| `schemas/` | 81 | 81 |
| `eval/` | 75 | **137** |
| `ui/intake/` | 32 | 32 |
| `scripts/` | 22 | **95** |
| `agents/data/` | 16 | 16 |
| top-level `test_*.py` | 20, across four named files | **29**, across five |
| total | 997 | **1,167** |

The page's *"`pytest -q` currently reports 1110 passed plus 12 credential-gated `live` cases"* is
1,338 and 9 today. **Not fixed here**: a different file in a different denominator, and anything
under `docs/wiki/` publishes to the live GitHub wiki on commit — an outward-facing edit outside what
Session 250 was asked to do. It is the same class as the `README.md` item above and closes under the
same decision: derive it, or accept re-measuring by hand.

```bash
for d in orchestrator data_agent_package agents/website agents/intake agents/data eval schemas scripts ui; do
  printf '%-22s %s\n' "$d" "$(command grep -rhoE '^\s*(async )?def test_' tests/$d --include='*.py' | wc -l | tr -d ' ')"
done
command grep -rhoE '^\s*(async )?def test_' tests --include='*.py' | wc -l   # total
```

### The `HANDOFFS.md` archive is unwatched, and its next trim has a window

**Left by Session 299**, which settled the old item (`HANDOFFS.md` past the trimmer's trigger, no rule named) on the operator's
ruling: archive it, with the clean-seam cut `--cut 2026-10-03`. The trim is `d03a5ac`: 22 receipts (2026-09-19 to 2026-10-03)
moved to `docs/archive/HANDOFFS-through-2026-10-03.md`, the live file 212,763 B to 98,967 B, proved lossless by the generated
`docs/archive/HANDOFFS-through-2026-10-03.md.verify.sh` (the live file without its pointer block plus the archive's records equals
the original, sha256 `924fcfa9…`). What decided it was the file's own header (`HANDOFFS.md:92-93` and `:124-125`: this file does
not take `CHANGELOG.md`'s optional archiving), which the old item did not mention. The other two options were measured and not
taken: a ruling that puts it outside the read budget clears nothing (the 2026-09-14 ruling left every one of `CHANGELOG.md`'s
dashboard flags in place, and no configuration can exempt a file), and accepting the flag only moves the same trim later.

What the first trim left, measured by Session 299's workflow (`wf_de43bbc6-75c`) or at its close; point 1 was measured again, and ruled, in Session 308; point 2 and part of 3 are Session 328's:

1. **RULED, Session 308 (2026-11-10), by the operator at a picker: accept. Nothing in CI or in any test watches the archive or
   its proof, on purpose.** Do not "fix" it by any route below. CI's proof step globs `docs/architecture-history/*.verify.sh`
   only (`.github/workflows/ci.yml:81`), and the generated proof has no `--self-test` mode, so widening that glob (declined)
   turns the step red on its `SELF-TEST OK` check. Since Session 328 there are two archives, both under this ruling, and the
   trimmer's `--check` raises no finding when either one alone is deleted.
   - **What the proof does.** It reads git objects at the commit that last added the archive path, which it finds afresh on every
     run (`d03a5ac` today: `git show` of `d03a5ac^:HANDOFFS.md`, `d03a5ac:HANDOFFS.md` and the archive at `d03a5ac`), and reads
     the working tree only for a trim not yet committed. So it certifies the past. **Reproduced by the session** in a fresh clone
     of `034dada`: a one-byte flip in the archive, committed, and the archive deleted, committed, each left its plain run at exit
     0; `--self-test` exits 0 without running one; it fails in a depth-1 clone, so it needs the `proofs` job's `fetch-depth: 0`
     (line 63, the only job that has it); deleting the proof itself exits 127.
   - **Lane-derived, not re-run by the session** (scouting workflow `wf_09df3210-0b9`, three lanes, each in its own clone of
     `034dada`): seven perturbations in 20 variants (six left the plain run at exit 0, among them the sanctioned `commit:`
     reconciliation at `HANDOFFS.md:142-144`; the seventh was the proof's deletion); a plain-run step's size (about 14 lines,
     about 0.1 s); a self-test catching 11 of one lane's 15 in-memory mutants (missed: an edited or deleted archive banner, a
     deleted or miscounted live pointer block; and a second lane found that a duplicated archived record placed in order passes
     too); the working-tree watcher prototype; and the second trim's proof having no self-test (two lanes agree). Measured
     locally; no workflow was run on a GitHub runner.
   - **What each option would have bought.** A plain-run CI step would watch only that the trim commit is still in history, the
     checkout is deep enough and the proof file exists. A self-test (a wrapper under `docs/architecture-history/`, since the
     generated proof's wrapper does not forward its arguments) shows the proof can fail, not that the file is intact. Neither
     watches the file, and a green tick would read as if something did.
   - **Declined:** both, widening the glob, and a working-tree watcher (a hand-built proof comparing the archive with its
     first-committed blob and tolerating only `commit: pending` becoming a hash; the prototype caught a flip, an append, a delete
     and a delete-and-re-add and tolerated the sanctioned edit; it would need its own mutants, the two smallest existing proofs
     with a self-test being 305 lines with 9 mutants and 409 with 15). Also not taken: moving the archive and its proof into
     `docs/architecture-history/` so the glob sees them, which breaks the header's path rule (`HANDOFFS.md:107`) and hides that
     archive from the trimmer (with only one, that silently dropped point 2's refusal; now both would have to move).
   - **What stands, accepted** (as of the ruling): no commit has touched the archive or its proof since the trim commit, git
     history is its only write-once guard, and 19 of its 22 receipts still say `commit: pending`.
   - **To re-open it:** `git log --oneline --diff-filter=MDRT -- 'docs/archive/HANDOFFS-through-*.md'` prints a commit that does
     more than turn a `commit: pending` line into a hash, or a sync brings a trimmer that emits a self-test mode (the synced one,
     v1.8.0, emits none).
2. **The next trim has a window.** Session 328 made the second (`446a381`, `--cut 2026-11-14`: 31 receipts, 246,672 B to
   98,267 B), forced past `SRF_RED` on the operator's choice; the window before it, opened by the S318 claim, had closed at the
   S320 close-out unused. The third fires above 196,608 B; from 246,672 B (a factor of 1.00 against `446a381`) it needs
   `--force` and the reason in its commit. The second lowered the level, not the rate (about 5.1 KB a receipt).
   `FRONTIER_PENDING_STUB` also applies: trim in its own commit, never the one that finalizes the newest receipt. **Under the
   point 1 ruling** each new proof stays outside CI: run it (`bash <proof>`) before the trim commit and after, and check its
   `records:` line against the new pointer, since it passes wherever the cut fell.
3. **The header has small defects.** Its link to `docs/methodology/FRAMEWORK_APPARATUS.md#the-action-ledger`
   (`HANDOFFS.md:123`) is dead (the file is `methodology/FRAMEWORK_APPARATUS.md`), and it lacks the "retained receipt count" line
   the trimmer expects (`FRONTMATTER_FIELD_ABSENT`). Its command (`:98`) omits `methodology/`, and its `git add` (`:103`) omits
   `CHANGELOG.md`, which the trim writes. The section must keep its `handoffs-format: 2` marker.
4. **A stale source comment.** `methodology/methodology_dashboard.py:2628-2634` says `--write` on `HANDOFFS.md` "refuses twice
   over"; Session 299 ran it and it succeeded. The starter kit's v2.23.0 carries the same comment (`:2644`), so this is a report to
   the canonical repository, not a local edit to a synced file.

**Not taken, for the record:** capping receipt length (Session 299's critic measured 19% overlap with `SESSION_NOTES.md` and
`CHANGELOG.md`, so the growth is mostly distinct prose and a cap would delete content); a size tripwire test; and a deeper cut
(dry runs only: `--cut 8`, `5` and `3` leave about 49, 34 and 21 KB live).
