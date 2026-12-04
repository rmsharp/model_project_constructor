# Ready to be cloned and adapted? — readiness audit and order of work

**Date:** 2026-12-04 · **Session:** 327 · **Workstream:** `methodology/workstreams/AUDIT_WORKSTREAM.md`
**Examined:** the program as of commit `96bb656`; `b1654c4` adds only this session's claim.
**Companion file:** `audits/2026-12-04-backlog-blocks.tsv` — every block of `BACKLOG.md` as
classified, and the 181 open points, so the cleanup need not start over.
**Nothing was fixed.** No program file and no `BACKLOG.md` item was changed. No call was made to a
model service or to a repository host with a real credential, and nothing was pushed or published.
Probes that run code ran in throwaway copies.

## 1. The short answer

**The repository is not ready to be cloned yet.** It installs from its lock file (the exact-version
list) and passes its tests. The problems are in what the tool does when a company really uses it,
and in what a copy would carry with it.

1. **One thing comes first and needs no work session: push.** The copy on GitHub is 45 commits
   behind the program here and lacks a security fix to the web interview (B1). Read question Q1 in
   §5 before pushing: a plain push would also publish this report.
2. **Five blockers** (§4): that one, a restart that fills a run with example data, GitHub runs that
   should fail, a web interview anyone can read or overwrite, and data checks scored by a rule the
   model is never told.
3. **56 further things are worth fixing once, here** (§6), because otherwise every copy has to fix
   them for itself.
4. **`BACKLOG.md` is mostly not a backlog** (§7). Of its 259,000 bytes about 89,000 are open work or
   questions for you; about 169,000 are finished history, repeats, notes on how work sessions run
   and settled matters. It is also so close to its size limit that nothing new can be filed in it.
5. **The order of work is in §3**: 28 steps, roughly 36 to 40 work sessions. About 16 of them give
   a first copy without the five blockers or the known ways of sending things where they should not
   go; §3 says what such a copy would still lack.

Many of these were never in `BACKLOG.md`, including two of the five blockers and parts of two
others. Working down the backlog would not have made the repository ready.


## 2. What "ready" was taken to mean

From your answers on 2026-12-04 (paraphrased):

1. The repository will be cloned to one or more places and then adapted and customised for a
   company's use. It should be as ready for that as it can be made here.
2. Finished model projects must be creatable on **both** GitLab and GitHub.
3. Models are reached through **Anthropic's own service and through Amazon Bedrock**.
4. The interview interface is **not decided**. A web page would suit many users; driving the
   interview from a script must not be ruled out by the design.

Where each of those answers stands today:

| Your answer | Today |
|---|---|
| Clone and adapt | Not ready: tests depend on the work records, a licence passage contradicts the notice file, the wiki publisher falls back to the author's public wiki, and no guide says what to change (§6.8) |
| GitLab and GitHub | GitLab created real projects in April 2026, with a connector since replaced. Real GitHub runs should fail (B3) |
| Anthropic and Bedrock | Anthropic has been used live in paid evaluations. Bedrock has never completed a real call in this project's records, and two commands send it wrong model names (M1) |
| Web, with scripts not ruled out | The web page works but has no sign-in (B4). The design does not rule scripts out: the interview logic is separate from the input, a prepared file can be replayed, and another program can drive the web page. No command runs a live interview from typed answers |

So a copy is ready when a company can (a) install it the same way every time; (b) take one of its
own interviews through to a project on either host, using either model route; (c) believe what that
project says about the data and the risk level; (d) not send company information anywhere it did
not intend; and (e) receive nothing that should have stayed behind. The deciding question for each
item is: **is it cheaper and safer to fix it once, here, or in every copy afterwards?**

| Rating used below | Meaning | Audit-workstream equivalent |
|---|---|---|
| **Blocker** | Would stop a company, or do it serious security, privacy, data or legal harm, soon after cloning | Critical |
| **Fix before cloning** | Every copy would otherwise need the same fix, or it is much harder to change once copies differ | Moderate |
| **Leave to each copy** | Depends on the company's own environment | Minor |
| **Optional** | Worth doing some day; nothing waits on it | Minor |

## 3. Recommended order of work

One row is one deliverable. "Needs" names the questions in §5 and any step that must come first.
Sizes are estimates in work sessions. Letters and numbers in "Covers" are the findings in §4 and §6.

| Step | Deliverable | Covers | Sessions | Needs |
|---:|---|---|---:|---|
| **0** | **You, now:** push the program to GitHub and wait for the automated checks | B1 | none | Q1 |
| | **Make room** | | | |
| 1 | Clean `BACKLOG.md` and rewrite its index (§7.6, first cut), then move the kept material and file these findings | §7 | 2 | Q1, Q24 |
| 2 | Archive the handoff log before it reaches its size limit (§8, point 4). By the backlog's figures the trimming tool must now be forced, with the reason in the commit | — | 1 | no later than the second work session after this one |
| | **Stop what would do harm** | | | |
| 3 | A restart keeps the run's choices and never fills in example data | B2, F5 | 1 | Q4 |
| 4 | Real GitHub runs work, and cannot land in a personal account | B3, R1, R2, R3 | 1 | — |
| 5 | Data checks mean what they say | B5, D3, D4, D5 | 1 | Q3 |
| 6 | No one can overwrite or wander into another's web interview; sign-in decided and applied | B4, W5 | 1 | Q2 |
| | **Safe to install and run** | | | |
| 7 | Safe installs and test runs: version limits, paid tests only on request, tracing off, a safe install route for the data component | I1, I2, I4, I6, I7 | 1 | Q5, Q6, Q12, Q18 |
| 8 | Library security updates that fit today's limits, and an automated check for new ones | I8 | 1 | after 7 |
| 9 | Move to the newer major versions of LangGraph, or record why the remaining advisories cannot be reached | I8 | 1–2 | Q7 |
| | **Results a company can believe** | | | |
| 10 | Row and time limits on model-written queries | D2 | 1 | — |
| 11 | A run whose database work failed says so, stops or marks itself, and ends in error | D1, D6, D7 | 2 | Q8; after 10 |
| 12 | Decide and enforce what is saved into a new project | D8, I5 | 1 | Q9 |
| 13 | Take your own interview through to a project under its own name | F1, F2, F4 | 1 | Q10; after 3 |
| 14 | The stakeholder's data facts reach the query-writing step (changes the report format) | F3 | 2 | Q10; after 13 |
| 15 | The risk rating has definitions, hears corrections, and records who and what produced it (changes the report format) | G1–G4 | 2 | Q11 |
| | **Works in the company's environment** | | | |
| 16 | Both model routes start first time | M1, M2, M5 | 1 | — |
| 17 | Setup faults are named; company network and database connectors documented | M3, M4, I3 | 1 | after 16 |
| 18 | Separate host settings; company build machines | R4, R6 | 2 | Q13 |
| 19 | Host time limits and retries | R5 | 1 | after 4 |
| 20 | The web interview survives a failed model call and reads yes and no correctly | W1, W4, W7 | 1 | — |
| 21 | The web interview serves several people at once | W2 | 1 | after 20 |
| 22 | The review page shows everything being accepted | W3 | 1 | — |
| 23 | Generic hosting pieces, if they are to be built here | W6 | 0–2 | Q14; after 6, 20, 21 |
| 24 | One real run on each repository host and model route, and a re-run of the paid quality measurement after the instruction changes | R7 | 1–2 | Q15, Q22 (accounts, cost); after 4, 5, 15, 16, 18, 19 |
| | **Make the copy (last)** | | | |
| 25 | Licence text correct and complete; wiki publisher and automation cannot harm a copy | C1, C2, C11 | 1 | Q16, Q17, Q21 |
| 26 | A known-issues file that travels, and one wiki correction pass | C5, C9 | 2 | Q18 |
| 27 | Product-only tree (leaving out the borrowed material if so decided), record-keeping items moved aside, personal references replaced, adapting checklist, documented commands that work | C3, C4, C6, C12, §7.6 second cut | 3 | Q16, Q19, Q23; after 26 |
| 28 | Rescan for secrets, rewrite the copy steps, set the version tag, push | C7, C10, C8 | 2 | Q20; after everything that ships |

The totals leave out about four further sessions that archiving this repository's own session logs
will need along the way, one per archive.

**If a copy is needed sooner:** steps 0, 1, 3–8, 12, 13, 16, 18, 25 and 28 — about 16 sessions (plus
step 2 while work continues here). That removes the five blockers and the known ways of sending
things where they should not go, and lets a company run its own interview. Such a copy **still**
reports success when its database failed (steps 10–11), can strand a web interview or read a model's
"false" as yes on the compliance questions (step 20), carries the work records and the author's
references (step 27), and has never been tried on a real GitHub or on Bedrock (steps 19 and 24).
Closing all four adds about ten sessions. Everything left out has to be fixed separately in each
copy. **If there will be more than one copy, add steps 14 and 15** (4 sessions): they change the
report formats, which is cheap now and painful once copies differ.


## 4. Blockers

### B1 — The copy on GitHub is behind and lacks a security fix

- **Where:** GitHub's `master` at `3c4d3de`; here `96bb656`: 45 commits, 16 program files.
- **What happens:** in the older version a reply from the language model can make the web interview
  program call a program function of the reply's choosing when it reads saved interview data back.
  The version here refuses such a reply.
- **Evidence:** both versions were run with a scripted stand-in model; the old one created a folder
  named in the reply, the new one refused. GitHub's branch head was checked by a read-only listing
  during the session. How easily a real model can be led into such a reply was not measured.
- **Impact:** every clone taken from GitHub carries the hole.
- **Fix:** push, wait for the checks, and make the copy steps compare the two (C10). The push is yours.

### B2 — A restart can fill a run with the built-in example and report success

- **Where:** `scripts/run_pipeline.py`; the example lives under `tests/fixtures/`.
- **What happens:** the run's choices are not saved. Restarted without the option that selects the
  real model (the one-line instruction in `README.md` omits it), the data step is filled with an
  example about recovering claim money from other parties, including invented "passed" checks and
  an invented current-state figure of 0.41, and the run reports success. With the real-host option a
  real project is created holding your interview and the example's data. The model service, model
  name and database address are not saved either: a Bedrock run restarted with the command in
  `OPERATIONS.md` §5.1 or the tutorial goes to **Anthropic's own service**, with no database.
  Restarting a saved interview that is incomplete overwrites it with the example interview.
- **Evidence:** reproduced with no credentials and a stand-in repository host.
- **Impact:** a false record in a governance project; company interview text sent to a service the
  operator did not choose.
- **Fix:** save the choices beside the saved steps; on restart reuse them or refuse a difference;
  use example data only when a demonstration is asked for by name. One session.

### B3 — Real GitHub runs should fail

- **Where:** `src/model_project_constructor/agents/website/github_adapter.py`, `create_project`,
  which sends only a name and a visibility flag.
- **What happens:** the repository is created with no first commit, then the files are saved by a
  method GitHub documents as refusing an empty repository. So every real run should fail.
- **Evidence:** GitHub's documentation says the method "will return a `409 Conflict` if the Git
  repository is empty" and that the option creating a first commit is off by default. Against a
  stand-in applying that rule, a run failed after three tries and left an empty private repository,
  and the next added another ending `-v2`. Not tried on GitHub itself. The 148 connector tests pass
  because none models an empty repository.
- **Impact:** half of the "both hosts" requirement does not work.
- **Fix:** ask for a first commit; make the stand-in refuse as GitHub does. Part of a session.

### B4 — The web interview has no sign-in, and names collide

- **Where:** `src/model_project_constructor/ui/intake/app.py` (lines 179–199) and `runner.py`.
- **What happens:** anyone who can reach the page and knows an interview's name can read, answer,
  accept and download it. Starting an interview under an existing name replaces it on every screen
  without warning. A name containing `?`, `#` or `/` sends the browser to a different interview or
  to "Not found". A single anonymous form submission could also stall the page for everyone for more
  than half a minute (the library update in step 8 cures that part).
- **Evidence:** run against a local server, partly in a headless browser. The wiki's security page
  says the page has no sign-in and must sit behind an authenticating proxy; the read-me, operations
  guide, security file and tutorial do not say so.
- **Impact:** one stakeholder reads, alters or destroys another's interview.
- **Fix:** refuse reused names, restrict the characters, and record and check an owner supplied by a
  company sign-in gateway (or build sign-in). One session.

### B5 — Data checks are scored by a rule the model is never told

- **Where:** `packages/data-agent/src/model_project_constructor_data_agent/nodes.py:156` marks a
  check passed when its query returns any row and failed when it returns none. The instruction that
  asks the model for checks (`anthropic_client.py:419-439`) does not say so.
- **What happens:** a query that **counts** bad records always "passes", however many are bad. A
  query that **lists** bad records fails when the data is clean and passes when it is dirty. The
  step that writes the "confirmed expectations" sees only pass or fail and a row count, and the run
  ends complete whatever the checks show.
- **Evidence:** reproduced with a stand-in model: a table with half its identifiers missing and
  half its amounts negative passed both checks. The worked example looks right only because its
  stand-in checks were written to fit the rule. What a real model writes was not measured.
- **Impact:** the project a data science team receives may state that bad data was verified.
- **Fix:** one fixed shape — each check returns one row with a count of violations; passed only at
  zero; anything else is an error — and show the expectation and count to the summary step. Tell the
  model each check must be a single read-only query (already an open backlog item). One session,
  and the paid evaluation should be re-run afterwards.


## 5. Decisions only you can make

None of these can be settled from the code. All but Q15 and Q17, which need facts and accounts only
you have, carry a recommendation.

| # | Question | Recommendation | Before step |
|---:|---|---|---|
| Q1 | May the program be pushed now, and may this report ever be public? | Push up to the last commit before this audit: `git push origin 96bb656:master`. That publishes the security fix and not this report, and changes nothing that publishes the wiki or the tutorial website. Every later ordinary push publishes the report, and step 1 copies its findings into `BACKLOG.md`, so settle Q5 first and hold later pushes until steps 3–7 are done. If the report should never be public, say so before the next push: while unpushed it can still be taken out of the history | 0 |
| Q2 | How do web users sign in, and who besides the owner may read an interview? | A company sign-in gateway in front, with the program checking the user name it passes | 6 |
| Q3 | What shape must a data check take, and may its violation count be sent to the model? | One row with a violation count; yes, the count only | 5 |
| Q4 | On restart, reuse the saved choices or refuse a difference? May the example data ever create a real project? | Reuse and refuse differences; only when a demonstration is asked for by name | 3 |
| Q5 | How should the data component's package name be settled: reserve it, rename it, fold it into the main package, or rely on a written install rule? | Write the rule in step 7 and reserve both names in the same step. Reserving is a publishing act only you can approve | 7 |
| Q6 | May tracing (a library's optional upload of each run's contents to LangSmith, a hosted recording service; see I7) ever send data out? | Only behind an explicit setting of this project | 7 |
| Q7 | Move to the newer major versions of LangGraph (the library that runs each stage's steps) and of its add-on that saves web interviews before cloning? | Yes if the company scans libraries; the move is cheaper once than per copy | 9 |
| Q8 | When the database cannot be reached or queries fail, stop, or continue marked "unverified"? | Stop, unless continuing is asked for | 11 |
| Q9 | May database rows, error text and the stakeholder's exact words be stored in a project? | Counts only by default; rows and transcript only on request | 12 |
| Q10 | What should a project be named by default? Should the interview report gain fields for data facts, or should the transcript be passed on? | Name from the interview, with an option; add fields | 13, 14 |
| Q11 | Whose definitions of the risk levels ship? Must someone other than the interviewee confirm the level? | Clearly marked placeholders; yes for the two higher levels | 15 |
| Q12 | Cap library versions now, or first move to the newest Anthropic library? | Cap now. The newest one sends the access key in a different way, which a company gateway may refuse (not tried live) and one warning message would not hide | 7 |
| Q13 | Separate server-address and group settings for GitLab and GitHub, even though shared names must then be renamed? | Yes | 18 |
| Q14 | Should generic hosting pieces be built here, and where will the web page run? (The earlier migration plan left this to each copy) | Limits and a short guide here; the rest per copy | 23 |
| Q15 | Can you provide a throwaway GitLab group and GitHub organisation, say whether the company uses the public or self-installed servers, and name an Amazon account for one small paid Bedrock check? | — | 24 |
| Q16 | Does the borrowed process material ship to the company, and do you hold the permission in writing? | Do not ship it | 25 |
| Q17 | Will copies live on GitLab, GitHub or both, and does any need the tutorial website? | — | 25 |
| Q18 | Do known problems travel as a file or go into an issue tracker? May the wiki be edited, knowing a commit publishes it? | A file; yes | 7, 26 |
| Q19 | Do copies receive the work records or a product-only tree? Full history or a fresh one from a tagged release? Will copies take later fixes? Which personal references stay in the original? | Product-only; fresh history (only that removes personal details held in past commits); yes, from a tagged starting point; placeholders in everything that ships | 27 |
| Q20 | What version number marks the starting point for copies? | A new one, not 0.3.0 | 28 |
| Q21 | The wiki publisher's built-in folder must go (C2). May this original then need a local setting to keep publishing? | Yes; set it before the next wiki change | 25 |
| Q22 | Will you pay to re-run the live quality measurement after the model instructions change (steps 5 and 15)? | Yes, once, after the last such change | 24 |
| Q23 | May the items about the session record-keeping leave the backlog for a maintenance file, with the test that requires their wording changed? (§7.6, second cut) | Yes | 27 |
| Q24 | Does your instruction to keep a plain-language index at the top of the backlog still stand? | Yes: one short row for each remaining entry | 1 |
| Q25 | An open backlog question: replace the password-hiding code with a much smaller design that withholds the database driver's error text altogether? | Keep the current code; revisit if its limits become a burden | any time |

One more that can wait: what "script-driven input" should mean. Documenting the web requests as the
supported way for a program to drive an interview costs least; add a terminal command only if people
want to type interviews there.


## 6. Findings to fix before cloning

"Size" is an estimate in work sessions: **part** (shares a session), **1**, or **several**.
"Checked" says how the finding was tested: **run** (reproduced by running the code, against
stand-ins where a service is involved), **read** (from the code or files), **host documentation**
(the repository host's published rule; not tried on the host), or **one reader** / **one worker**
(reported once and not re-tested). A "reader" or "worker" is a separate AI assistant given one part
of this audit; no person other than you has checked any of it.

### 6.1 The data step

| # | What goes wrong | Where | What to do | Size | Checked |
|---|---|---|---|---|---|
| D1 | The step is marked complete, and the whole run succeeds, when the database cannot be opened or every check query errors. The main data queries are never run, and the database's table list is not read unless someone builds it separately | data agent `nodes.py` (the check and report steps), `agent.py` | With a database given: read the table list, trial-run each main query under a limit, and stop or visibly mark the report | several | run |
| D2 | The program sets no row limit and no time limit on model-written queries (a database administrator can set a time limit); 3 million rows used about 1.3 gigabytes | data agent `db.py` | Fetch at most a set number of rows; time limit where the database supports one. Do this before D1 | 1 | run |
| D3 | A current-state figure returned as an exact decimal (as PostgreSQL does for averages) is dropped silently; so is a blank result | data agent `nodes.py:248-252` | Accept decimals; record a caveat when no number comes back | part | run, with stand-in values |
| D4 | A binary value in a check result crashes the run while saving the report, after the model calls are paid for | data agent `nodes.py` | Convert to text, or mark that check errored | part | run |
| D5 | An empty list of queries from the model is reported as a complete data report, and a project with no queries is created | data agent `nodes.py` | Retry once, then fail | part | run |
| D6 | The data command and the website command end with a success code when their report says failed or incomplete | data agent `cli.py`; `agents/website/cli.py` | Print the reason and end with an error code | part | run |
| D7 | Check results and errors appear on no page a person reads; they are only in `reports/data_report.json` | website templates | Show each check's outcome on the data page | part | run, one worker |
| D8 | Up to five returned rows of each check, database error text, and the whole word-for-word interview are committed into the new project; error text is also sent to the model. No setting leaves them out. **Fix before any run on real claims data** | data agent `nodes.py`, website report writers | Store counts by default; rows and transcript only on request; reduce error text | 1 | run |

### 6.2 Getting from an interview to a project

| # | What goes wrong | Where | What to do | Size | Checked |
|---|---|---|---|---|---|
| F1 | No command takes your own finished interview report through the remaining steps. A developer can hand-write a saved-step file | `scripts/run_pipeline.py` | Add options for a report file and a project name | 1 | run |
| F2 | Every project made by the pipeline script is named `subrogation_pilot`; once five such projects exist in a group, the next run fails | `scripts/run_pipeline.py:143-160` | Name from the interview; add the option; cap the length | part | run, stand-in host |
| F3 | What the stakeholder says about data worries and history does not reach the query-writing step, which gets a fixed "last 5 calendar years", no concerns, "one row per claim" even for a pricing question, and no business-problem text. **This changes the report format, which is far harder after copies exist** | `orchestrator/adapters.py:102-137`, interview report format | Add data-fact fields to the interview report, or pass the transcript | several | run |
| F4 | The current-state figure is printed with "Measurement window: (not recorded)" although the interview stated one; its query, the target definition and the input features are on no page a person reads | website templates | Print them | part | run (query and window); one reader (definition and features) |
| F5 | The documented setting for where run records are saved is ignored by the pipeline script | `scripts/run_pipeline.py:537` | Use it as the default | part | run |

### 6.3 The web interview

| # | What goes wrong | Where | What to do | Size | Checked |
|---|---|---|---|---|---|
| W1 | One failed model call (three "busy" replies, one bad request, no credentials) leaves the interview looking never started, erroring on every view, or "finished but incomplete". No retry button, although re-running the pending step recovered every case | `ui/intake/runner.py`, `app.py` | Show a failed state with a retry | 1 | run |
| W2 | One step runs at a time for everyone: another user waited 7 seconds behind an 8-second model call; opening the status feed froze the health check; a double click records one answer against two questions; a hung call can hold everyone about 30 minutes | `ui/intake/runner.py`, `app.py` | One lock per interview; time limit and retry settings; reject stale forms | 1 | run, in three browsers |
| W3 | The review page hides the measurement plan, regulations and the two yes/no compliance answers; "Accept." or "accepted" is treated as a change request; a fourth change request is dropped and closes the interview as incomplete, which cannot be reopened | `ui/intake/templates.py`, interview `nodes.py` | Show everything; separate Accept button; allow reopening | 1 | run |
| W4 | The model's "false" or "no" is read as **yes** for the compliance questions, which silently adds or removes the fairness files and the file on the European Artificial Intelligence (AI) Act. Do after W1 | interview `anthropic_client.py:309, 488-489` | Accept only real yes or no values | part | run |
| W5 | Every page loads, from a public internet site, a script that no page uses; where the request is silently dropped each page stayed blank for about 75 seconds | `ui/intake/templates.py:46-50` | Delete it | part | run |
| W6 | Nothing exists for hosting the page for others: no container or service file or hosting guide; no limit on answer size (one very large answer is copied into every later saved step) or interview count; the automatically generated pages describing the web interface are left open; no delete tool | `ui/intake/`, `OPERATIONS.md` | Limits and a short hosting guide behind a sign-in gateway; do after B4, W1, W2 | several | run |
| W7 | Once the model has said it has enough, the person can still be shown a blank question that must be answered | `agents/intake/graph.py:46`, `anthropic_client.py:296` | Go straight to drafting | part | run, one worker |

### 6.4 GitLab and GitHub

| # | What goes wrong | Where | What to do | Size | Checked |
|---|---|---|---|---|---|
| R1 | The guides ask for a GitHub token with `repo` permission only; adding the generated check file also needs `workflow` (or the equivalent on a newer token), and an organisation may need to approve the token | `.env.example`, `OPERATIONS.md`, tutorial | State the permissions | part | host documentation |
| R2 | With no group set, a made-up placeholder is used; on GitHub a name that is a person, not an organisation, creates the project **in the token owner's personal account** and reports success | `scripts/run_pipeline.py:149`, `github_adapter.py:151-184` | Refuse placeholders on real runs; use the personal route only for the owner's own name | part | run, stand-in host |
| R3 | Generated GitHub checks run only on a branch called `main` | `governance_templates.py:924-926` | Use the host's branch name | part | run |
| R4 | Generated projects cannot be pointed at a company's own build machines; a password in the package-server address is copied into every new project | `governance_templates.py` | Settings for machine labels and tags; refuse credentials in addresses | part | run; host documentation |
| R5 | Both connectors give up after 5 seconds and ignore "retry after": a GitLab save that lands late is reported failed although the project is complete | `agents/website/_http.py`, both adapters | About 60 seconds, adjustable; check before retrying | 1 | run, stand-in host |
| R6 | One address setting and one group setting serve both hosts, so a leftover address receives the other host's token; the website command also ignores the configured company address and sends the token to the public site | `orchestrator/config.py`, `agents/website/cli.py`, `scripts/run_pipeline.py` | Separate settings per host; refuse mismatches | 1 | run |
| R7 | The current connectors have never created a project on a real server; GitHub never has with any connector, and B3 shows the stand-ins accept what GitHub refuses | project records | One throwaway live run per host after B3 and R1–R6 | 1 | read |

### 6.5 Model routes (Anthropic and Amazon Bedrock)

| # | What goes wrong | Where | What to do | Size | Checked |
|---|---|---|---|---|---|
| M1 | On Bedrock without a model name, the data command sends `claude-sonnet-4-6` and the pipeline script `claude-opus-4-7`; Bedrock names begin `anthropic.`. Typing a model name works | `scripts/run_pipeline.py`, data agent `cli.py` | Let each route pick its own default | part | run, stand-in; rejection taken from published reference |
| M2 | All four model clients read only the first part of a reply, so a reply that starts with the model's "thinking" fails (today's default models send none unless asked; several newer models do); a refusal is not named as one | both `anthropic_client.py` files | Join the text parts; name refusals | part | run, stand-in |
| M3 | A missing key, missing Amazon credentials or an untrusted company certificate show as an internal error name; the data command still ends in success and the web health check still says ok | clients, scripts, `TROUBLESHOOTING.md` | One start-up check that names the missing setting | 1 | run |
| M4 | The proxy and company-certificate settings that work (`HTTPS_PROXY`, `SSL_CERT_FILE`) are in no user guide, and one deployment guide implies code is needed | `OPERATIONS.md`, `.env.example` | A short "company network" section | part | run, stand-ins |
| M5 | A key or token with a stray line ending (common when copied from Windows) fails as "connection error" with the **whole credential in the error trace**, which the web server logs | client factories | Check credentials when read | part | run |

### 6.6 Installing and testing

| # | What goes wrong | Where | What to do | Size | Checked |
|---|---|---|---|---|---|
| I1 | Key libraries, including the model library and the web framework, have no upper version limit, and the database library's is too wide: installing without the lock file (the exact-version list) failed 57 tests on 2026-12-04, including every web page answering with an error | `pyproject.toml`, data agent `pyproject.toml` | Cap the versions; a scheduled unlocked test run | part | run |
| I2 | An ordinary test run on a machine with credentials makes **paid model calls** (590 requests against a stand-in) | `pyproject.toml` test options | Exclude live tests unless asked | part | run |
| I3 | No database connector is installed beyond SQLite; with any company database a run reports complete with checks not run until someone adds one | `pyproject.toml`, data agent guide | Declare optional connectors and say which are tested | part | one reader; no driver declared (confirmed) |
| I4 | The Python version is not pinned | repository root, `ci.yml` | Pin it | part | one reader; no pin file (confirmed) |
| I5 | The database library's own warnings bypass password masking | `src/`, data agent | Filter its log output | part | one reader; **not reproduced** |
| I6 | Only the project's own install tool, run on a source copy, is sure to take the data component from that copy; one guide tells readers to install the component by name | `pyproject.toml`; data agent `USAGE.md` | Remove that instruction, document the safe install and settle the package name (Q5). Details are left out of this file until it is fixed | part | run, offline |
| I7 | One setting common on developers' machines (`LANGSMITH_TRACING=true`) uploads interview text, up to five returned rows per check and report contents to a hosted recording service run by a library's maker; no access key is needed for the data to leave, nothing in the code turns it off, the wiki's checklist would not stop it, and the library's "hide inputs" settings do not either | every graph run (`agents/*/agent.py`, `ui/intake/runner.py`) | Force it off unless a project setting asks for it; correct the wiki checklist | part | run, against a local stand-in |
| I8 | The locked library versions match 44 published security advisories in 15 libraries, 21 of them rated high or critical. Ordinary use reaches 4 of those 21 (the certificate list and web-form handling) and 3 more only through unusual query text from the model. Upgrading everything the project's own limits allow still leaves 12 advisories, all held back by the limits on LangGraph and its saved-interview add-on; the two of those examined most closely cannot be exploited here. A company scanner may also report a critical one against LangGraph that belongs to a companion library. Nothing checks for new ones | `uv.lock`, `pyproject.toml` | Upgrade within limits and scan automatically. Taking the newest allowed `langchain-core` fails 5 tests until a warning is filtered (every test passed only with it held back, which leaves one more high advisory). Separately move past the limits, or record why the rest cannot be reached | several | run |

### 6.7 The risk rating and the record of how it was made

| # | What goes wrong | Where | What to do | Size | Checked |
|---|---|---|---|---|---|
| G1 | The instruction that sets the project's risk level gives no meaning for the four levels, the five regulation codes or the two compliance questions, and the model rates its own draft without seeing the interview answers. The level decides which governance documents a project gets; only the interviewee accepts it | interview `anthropic_client.py:218` | Definitions the company replaces; pass the answers; mark the level "proposed by a model" until confirmed | 1 | read |
| G2 | A correction to the risk rating typed at review is not passed to the rating step; it arrives only if the model happens to write it into the revised draft | interview `nodes.py:314` | Pass the reply to the rating step | part | run, one worker; code re-read |
| G3 | Nothing saved says which model service, model or tool version wrote the report, rated the risk or wrote the queries, or when it was accepted | report formats, `governance_templates.py:321` | Add a "how this was produced" record | 1 | run |
| G4 | The web report's creation time is the time it was downloaded, and is copied into the project's model registry | interview `nodes.py:463`, `ui/intake/runner.py` | Store the time at acceptance | part | run, one worker (the copy was read) |

### 6.8 Preparing the copy itself

| # | What goes wrong | Where | What to do | Size | Checked |
|---|---|---|---|---|---|
| C1 | A shipped process manual still says the borrowed material may not be redistributed and links to a licence file that is not there, while `NOTICE` says permission was given; paths moved in October are still cited and the outside author's licence text does not travel with the material | `docs/methodology/README.md:361-369`, `NOTICE`, `README.md` | Replace the section, fix paths, include the licence text — or do not ship the material | part | read |
| C2 | The wiki publishing script falls back to the author's public wiki when no folder is set, so a copy on this computer could publish its pages there; the migration plan's own check that the publisher "fails closed" (the lines beginning `WIKI_CLONE= ` in its phases C4 and C5) runs it in exactly that way. **Do not run those lines before step 25** | `scripts/publish_wiki.sh:48` | Remove the default | part | run, against a pretend wiki |
| C3 | Removing or replacing the work records makes tests fail (about 28 to 43), and importing as one commit fails all 18 history checks — though only 2 test files and 1 automated job truly depend (2 more test files if the wiki and its publisher go too) | two record test files, `ci.yml` | Decide what ships, then delete those or script a product-only copy | 1 | run |
| C4 | About 73% of tracked bytes are working records and process material, about 4% program code, and `CLAUDE.md` tells any assistant opened in a copy to follow the author's session routine | root files, `docs/`, `methodology/`, `audits/` | Ship a product-only tree with a short `CLAUDE.md` | 1 | run (measured) |
| C5 | The only consolidated list of known product defects is `BACKLOG.md`, and about two dozen code comments and several guides point at it | `BACKLOG.md`, source comments | A short known-issues file that travels (or the company's tracker) before C3/C4 | 1 | read |
| C6 | About 35 lines in product files carry the author's account names and addresses, and no guide lists what a company must change | `config.py`, `.env.example`, `SECURITY.md`, owner file, others | Neutral placeholders; a one-page adapting checklist | 1 | run (searched) |
| C7 | The security report prepared for a reviewer says the secret scan is clean; it now reports 10 hits, all in test files and apparently made up | `audits/2026-07-28-b2-import-readiness.md`, `.gitleaksignore` | Check, record, build test tokens at run time, rescan | 1 | run |
| C8 | Packaging says version 0.3.0, the program says 0.2.0, no 0.3.0 tag exists, and 616 commits have landed since the number was set | both `pyproject.toml`, `__init__.py:3` | New number and tag, as the last step | part | read |
| C9 | Wiki pages say model-written queries are not blocked from changing data (they now are), say sensitive tables are safe to query because rows never reach the model (database error text can quote row values and is sent, D8), describe a removed log field, and describe an old generated project | wiki: security, operations, structure pages | One correction pass (committing a wiki edit publishes it) | 1 | read |
| C10 | The written copy steps never compare GitHub with local work, copy every reference (including the website branch, which holds a script under a share-alike licence), run the publisher as a test, and quote old counts | `docs/planning/enterprise-migration.md` | A short repeatable checklist; push only the main branch and version tags | 1 | read |
| C11 | A GitLab copy gets no automated checks; GitHub checks run only on `master`; a copy's first matching push runs the website publishing job, which then "confirms" success on the author's site | `.github/workflows/`, `mkdocs.yml` | Publish only when a per-repository setting says so; add a GitLab pipeline if wanted | 1 | read; script run with a stand-in |
| C12 | Following the documents on a fresh copy fails in places (6 tests without the web extra; a pre-commit command with no configuration; 612 style errors, all in the process folder, from the contributor guide's whole-tree check; the narrower one the automated checks run is clean; a tutorial command that stops working; test counts far wrong) | `README.md`, `CONTRIBUTING.md`, `docs/tutorial.md` | Remove typed counts, correct commands | part | run |


## 7. `BACKLOG.md`: what belongs and what does not

### 7.1 Size

`BACKLOG.md` is 258,723 bytes in 2,314 lines. At 262,144 bytes the assistant's file-reading tool
refuses a file and returns nothing, and a test enforces that limit. That leaves 3,421 bytes on
paper, but the real room is far smaller: the same test file also checks that each of its checks can
still fail, and that self-check breaks once the file grows by more than about **116 bytes** below
its `## Open Items` heading (116 passes; 200 fails seven tests). **The findings in this report
therefore cannot be filed until something is taken out.**

### 7.2 What it holds

Three readers classified every line into 254 blocks. A fourth worker then tried to find open work
hidden in the blocks counted as not belonging; it found a handful of small open points (listed in
7.5) and no blocker.

| Kind of material | About how many bytes | Belongs in a backlog? |
|---|---:|---|
| Open work | 66,500 | Yes |
| Questions waiting for your decision | 22,100 | Yes (better as one list) |
| Finished work and its history | 61,600 | No |
| The same point written a second time | 42,800 | No |
| How the work sessions and their record-keeping run | 25,700 | No, or a separate maintenance list |
| How a thing was found or measured | 20,900 | No |
| Things you or a session ruled out | 12,000 | No — a decision record |
| Reference material, reading aids and other | 6,900 | No |

In round figures **89,000 bytes belong and 169,000 do not.** The figures are a classification by
judgement, so treat them as about right rather than exact.

### 7.3 Where the rest should go

| Material | Where it should live |
|---|---|
| Finished fixes and their stories | `CHANGELOG.md` (check each has an entry), plus one frozen copy of today's `BACKLOG.md` under `docs/architecture-history/`, because code comments cite its items |
| "Declined, so it is not filed again" lists and accepted costs | One decision record (for example `docs/decisions/`): what, who ruled, when, cost, what would reopen it |
| Limits an adopter must know (a repository connector the company writes itself is not protected; saved runs from before a fix may still hold a token; rendering limits; the generated data loader opens any file name it is given; gaps in compliance documents) | `SECURITY.md`, an extension guide, or the generated project's read-me |
| Facts needed at copy time (what a mirror copy sends, automation to disable first, the wiki publisher's default, expected counts, effects of a one-commit import) | `docs/planning/enterprise-migration.md`, revised for more than one copy |
| Rules for reading paid measurements, and the glossary of measurement terms | `tests/eval/README.md` |
| The recipe for testing the oldest library versions allowed | A script under `scripts/`, or the contributor guide |
| Notes on how sessions work | The methodology and conventions documents |

### 7.4 What is wrong with the index at the top

- The table is **broken**: a Markdown reader ends it at line 79, because of blank lines at 80, 83
  and 85, so rows 81–94 appear as ordinary text.
- Several rows no longer match their items: one gives a count of three where the item lists four;
  one says a bad database address is echoed "as typed" when the password is now masked; two say
  nothing is left to do while their items leave decisions open; the row on read-me test counts says
  they agree, but the read-me says 1,587 tests and about 10,700 exist; two rows have no item under
  the headings; several rows omit points their items contain; the paragraph introducing the table
  describes rows that have moved or gone.

### 7.5 Open points hiding in blocks that do not look open

None is serious. Each should be carried into the cleaned list or a decision record before the block
that holds it is removed:

- Lines 1444–1458: whether to replace the password-hiding code with a much smaller design that
  withholds the database driver's error text altogether. Labelled "declined"; it is your open call.
- Lines 2054–2059 and 2165–2171: **who owns the code** once a company takes it in (assignment, work
  made for hire, or intake as outside open-source software). Each company must settle it.
- Lines 758–811: when the European Union Artificial Intelligence Act or the General Data Protection
  Regulation is declared on a project at either of the two lower risk levels that does not affect
  consumers, the project's machine-readable record lists no documents, exactly as for an unknown name
  (6 of 64 combinations, as recorded; not re-measured).
- Lines 915–917: the data loader written into each generated project opens whatever file name it is
  given, including paths outside the query folder.
- Lines 981–994: who on a receiving team renders the generated project to a document or web page.
- Lines 2175–2187: a postponed monitoring rhythm for event-driven models, "reopen only if such a
  case arises" — a claims organisation scoring each claim as it arrives may be that case.
- Lines 509–579: warnings about custom repository connectors and old saved runs (see 7.3).
- Lines 1503–1512: the only written recipe for testing the oldest library versions allowed.
- Lines 7–17: your standing instruction of 2026-08-17 to keep a plain-language index. A rewrite
  must keep one unless you change the instruction.
- One sentence to **drop, not copy:** lines 206–215 say the alternative model route (OpenCode)
  passed and awaits a switch decision. A later full measurement reversed it.

### 7.6 What limits a rewrite, and how to do it

- Two test files read `BACKLOG.md`. Deleting it fails 28 tests and errors 9; nothing else breaks.
- One test composes exact sentences about the 16 archived session-note files and requires them in
  `BACKLOG.md` (the index row at line 50, and the item at lines 1816–1922).
- About 60 program, script and test files and several guides mention `BACKLOG.md`, many by item
  title or point number. Nothing goes red when such a citation dangles.

**First cut (step 1 of §3) — a rewrite, not a mechanical cut.** Removing every block classified as
not belonging leaves the two guard files green (79 tests; the file drops to about 100,000 bytes),
but that shows only that the tests allow a cut of that size. Done mechanically it also deletes all
but one of the 49 index rows and 21 of the 47 item headings, and leaves open text from 12 items, the
GitHub blocker among them, under other items' headings. So: keep or rewrite the heading of every
item with open text; keep the instruction to maintain the index (lines 7–17); keep or write one
index row for every entry that remains and every finding filed (no test checks that the rows exist);
keep the item about the handoff log until step 2 is done, and row 50 and lines 1816–1922 until the
second cut; move the material in 7.3 and 7.5 first; then run the two guard files. The size after
doing it that way has not been measured. The block-by-block classification is in the companion file;
line numbers there are those of `96bb656`.

**Second cut — needs your decision (Q23).** Move the items about the session record-keeping (the
index rows at lines 50 and 86–94; the item text at lines 1578–1922 and 2249–2314) to a maintenance
file, and change the test that requires their sentences in the same commit. A clean backlog of open
work alone is estimated at about 50,000 bytes (an estimate, not a measurement).

**What one clean entry should hold:** a short fixed identifier that code can cite; a plain title; the
problem in two or three sentences; the files, found by name rather than line number; the rating
from §2; the decision needed, as one question with options and a recommendation; how to tell it is
done; its size and whether it costs money or needs an account; one pointer to history. No session
narrative, review statistics or struck-out points. Order the file: blockers; fix before cloning, by
area; your open questions in one list; leave to each copy; optional.

## 8. Patterns behind the findings

1. **Success is reported when the work did not happen.** A restart fills in example data (B2); the
   data step completes with an unreachable database or every check in error (D1); commands end in
   success after failing (D6); the web health check says ok with no credentials (M3); an empty query
   list is a complete report (D5). *One rule fixes the family:* a stage says complete only if it did
   its work, a command ends in error otherwise, and each stage has a test with its outside
   dependency broken.
2. **Demonstration material is the default.** The example interview and data, the example project
   name, a placeholder group, the public host address and the author's wiki are all what you get
   when you say nothing; the pipeline script even reads two files from the test folder. *Rule:* a
   real run refuses unless every input that matters was given.
3. **Proven only against stand-ins written here.** The GitHub failure (B3), the Bedrock model names
   (M1) and the dropped decimal (D3) all pass the tests, and the worked example's stand-in checks
   were written to fit the unstated scoring rule (B5). *Rule:* keep one small live check per outside
   service in the repository, so each copy can run it against its own.
4. **The work records and the product are one tree.** Tests depend on the records (C3); most of the
   bytes are records (C4); `BACKLOG.md` is at its limit (§7.1); the handoff log, `HANDOFFS.md`, is
   about 19,000 bytes from the same limit and grows about 5,000 bytes a session, so it must be
   archived by about the second session after this one, whatever else is decided.
5. **Settings assume one environment.** One address and group for two hosts (R6); a model name that
   suits one route (M1); two documented settings that do nothing (F5, and the log level).


## 9. What already works

Measured in fresh copies with no credentials:

- A fresh clone installs with one command and passes: 10,678 tests passed, 16 skipped and 6 expected
  failures on macOS with Python 3.13, 98.71% of lines covered; the style and type checks are clean.
  A Linux container with Python 3.11 also passed (10,639 passed, 55 skipped).
- All 18 history-proof scripts pass in both modes on a full-history clone.
- The worked example (`examples/larkspur_mutual/run_example.py`) runs offline from an interview in
  the real web page to a 56-file project, and that project passes its own tests.
- A web interview survives a server restart and resumes at the same question.
- Write protection held on a real PostgreSQL 18 server even with an all-powerful login.
- The data summary step sends the model check outcomes and row counts, not the returned rows (but
  see D8 for what error messages can carry).
- Company web proxy settings work on both model routes and both repository connectors without any
  code change.
- Four settings redirect a generated project's build image, package server and automation sources to
  company mirrors.
- Rewording the industry text and system names in the model instructions broke only the one test
  that pins those names.
- The program separates cleanly from the work records: with the records removed, only 2 test files
  and one automated job depend on them (removing the wiki and its publisher breaks 2 more files).
- The published tutorial site and wiki match their sources, and the earlier public exposure of audit
  files remains closed in the local copy of the site.

## 10. Comparison with earlier audits

| Audit | Date | What it looked at | Result then | What this audit adds |
|---|---|---|---|---|
| Technical debt (`audits/2026-06-01-technical-debt-audit.md`) | 2026-06-01 | Structure of the program code | Healthy; 0 critical, 15 moderate, 29 minor | Not re-measured. This audit looked at behaviour in use, not structure, and the two do not conflict |
| Wiki against code (`audits/2026-06-10-wiki-vs-code-accuracy-audit.md`) | 2026-06-10 | The wiki | Out of date; 79 confirmed discrepancies | The wiki again states some things that are now false, including on security (C9) |
| Import readiness (`audits/2026-07-28-b2-import-readiness.md`) | 2026-07-28 | Secrets and non-code assets | Secret scan clean | The same scanner now reports 10 hits, all in test files (C7) |
| Readiness against the migration plan (recorded in `BACKLOG.md`) | 2026-09-21 | The tree against the one-time copy plan | "Not ready yet, but close"; one blocker, unpushed commits | That blocker has returned (B1). This audit used a wider test — clone, adapt and run — and found behaviour defects the earlier one did not look for |

Three problems recur across audits: **commits waiting to be pushed, a report of record that has gone
stale, and documents that lag the program.** Each has a mechanical remedy (a check at copy time, a
re-run at copy time, and counts that are measured rather than typed).

## 11. How this was done, and what was not examined

**Method.**

1. Three workers read all 2,314 lines of `BACKLOG.md`, split between them, classified them into
   254 blocks and restated the open work as 181 items.
2. Six more looked for gaps from six viewpoints — running the pipeline from start to finish, the two
   repository hosts, the two model routes, copying the repository, a newcomer's first day, and the
   existing migration plan — and reported 75 findings.
3. Five workers then tried to **disprove** the priority findings: 77 verdicts, 46 confirmed, 31
   confirmed only in part (the statements above are the corrected ones), none refuted outright. A
   sixth checked the backlog classification and a seventh looked for what everyone had missed,
   adding 15 findings.
4. Two more tried to disprove 11 of those 15: 8 confirmed, 3 confirmed in part, none refuted. The
   other 4 are minor and were not re-tested. These two also reported new points, which appear above
   as W7, G2 and G4 and inside B4, I7 and I8. The five in step 3 reported 19 new points of their own
   that nobody re-tested; those used here include the Bedrock-restart and overwritten-interview parts
   of B2, the name characters in B4, D7, the fourth change request in W3 and the large answer in W6.
5. Three further workers then attacked this report (facts; order and completeness; readability) and
   their corrections are in it.

In all, 88 verdicts: 54 confirmed, 34 confirmed in part, none refuted outright. That nothing was
refuted outright is itself worth caution: the "confirmed in part" cases show the workers did push
back, but every worker is the same kind of reader, and a shared blind spot would not show here.

**Coverage.** `BACKLOG.md`: every line. Program: the interview, data, website, orchestration and web
interface paths a company would use, plus install, test, copy and publish mechanics. Findings
marked "one reader" were not re-tested by a second worker.

**Not examined — do not read silence here as a pass:**

- How a real Claude model, direct or through Bedrock, writes quality checks, rates risk, names
  regulations, behaves at the question limit, or reacts to hostile text. No live call was made.
  **The Bedrock route has never completed a real model call in this project's records.**
- Anything needing a real GitHub or GitLab server, including generated projects on real build
  machines. Published host rules were read; GitHub's current copy of this repository was checked
  only by a read-only listing of its branch heads during the session.
- Real Windows, Intel or AMD company Linux images, and locked-down networks.
- Whether the 23 lower-rated library advisories can be reached through this program; reach for the
  21 high or critical ones was judged by one worker.
- Whether the generated governance documents satisfy any regulator or company model-risk policy; no
  legal or compliance review was done. Model providers' data-retention terms.
- Whether database table or column descriptions can steer the queries a model writes.
- Reading web interviews saved by an older version; web accessibility; load; backup and restore.


## Appendix A — every backlog item, and what to do with it

All 47 items under `## Open Items`, in file order. Line numbers are those of the file as audited.
**14 hold something to fix before cloning** (two of them a blocker). **9 are about the session
record-keeping**, which no company needs. The rest are optional, depend on the company, or concern
the alternative OpenCode model route, which is not one you named.

| # | Line | Backlog item (short title) | What to do before cloning | Step |
|---:|---:|---|---|---|
| 1 | 105 | What closing the web interview's function-call hole left | Nothing; optional | — |
| 2 | 115 | OpenCode adapter specification | Move to history, keeping two deployment facts (lines 149–160: a package install at run time; prompt text kept on disk) | 1 |
| 3 | 206 | `sql_exec` — marked closed, with three open OpenCode points inside | Remove the closed history and the reversed sentence; keep the switch decision, default model and second-vendor run (lines 216–220, 245–248) as one optional entry | 1 |
| 4 | 249 | Quality gate measures one of three prompts | Optional | — |
| 5 | 268 | Re-measure OpenCode | Nothing unless that route is wanted | — |
| 6 | 293 | Two test runs say nothing about a dropped sample | Optional | — |
| 7 | 318 | A network glitch is counted differently per provider | Nothing | — |
| 8 | 347 | A bad database address still reports success | **Fix** (D1, D6) | 11 |
| 9 | 388 | Three ways to write a file that will not reload | Optional | — |
| 10 | 433 | A binary check value crashes the run | **Fix** (D4) | 5 |
| 11 | 447 | Seven routes for error text to reach screens or files | **Fix two points:** library warnings (I5), rows committed into projects (D8). Rest optional | 12 |
| 12 | 607 | Project id and branch placed in addresses unquoted | Optional | — |
| 13 | 690 | Defects found running a made-up company | **Blockers:** GitHub (B3); the pass rule behind its point (7) (B5). **Fix:** F1, F3, F4, R6 | 4, 5, 13, 14, 18 |
| 14 | 752 | What the generated project still gets wrong | **Fix:** yes/no reading (W4), stranded web interview (W1), branch `main` (R3), wiki (C9). Rest optional or per copy | 4, 20, 26 |
| 15 | 1045 | What read-only database access left | **Fix:** query limits (D2), tell the model checks must be one read-only query, wiki (C9). Real-server tests per copy | 5, 10, 26 |
| 16 | 1096 | Follow-ups from the wrong-shape fix | **Fix:** website command ends in success on failure (D6). Rest optional | 11 |
| 17 | 1182 | A website crash keeps a result but not the place | **Fix:** wiki pages (C9). Rest optional | 26 |
| 18 | 1239 | Run log names only the error class | Optional (its wiki point goes with C9) | — |
| 19 | 1266 | Another place for error text that may hold a token | Optional now; **required before any model-library upgrade** | — |
| 20 | 1287 | Scripted interview stops for four reasons under one name | Optional | — |
| 21 | 1328 | An empty query list is a complete report | **Fix** (D5) | 5 |
| 22 | 1342 | The log-level setting does nothing | Per copy | — |
| 23 | 1358 | Automated checks use one unpinned Python | **Fix** (I4) | 7 |
| 24 | 1375 | Three automation steps use an old runtime | Optional | — |
| 25 | 1388 | A mistyped option prints a password or token | Optional | — |
| 26 | 1414 | A key with a line ending appears in error traces | **Fix** (M5). Rest optional | 16 |
| 27 | 1438 | Follow-ups from the password fix | **Fix:** tests that fail on the next database library (I1). One question is yours (Q25) | 7 |
| 28 | 1460 | Secret masking slows badly on some text | Optional | — |
| 29 | 1480 | Declared oldest `langgraph` cannot start | Optional; cheap alongside I1 | 7 |
| 30 | 1513 | Tests need Click 8.2, which nothing declares | Optional; cheap alongside I1 | 7 |
| 31 | 1530 | Paid evaluation does not stop early | Optional | — |
| 32 | 1544 | A missing key scores as bad model quality | Nothing | — |
| 33–40 | 1578–1922 | Eight items on the session record-keeping tools | Not needed by a company; move to a maintenance list | 27 |
| 41 | 1923 | A clean merge publishes no wiki change | Optional | — |
| 42 | 1946 | Documentation tools have no upper version limit | Optional; cheap alongside I1 | 7 |
| 43 | 1975 | Delivered plans filed as active | Optional | — |
| 44 | 1996 | Enterprise migration | **Blockers:** unpushed commits (B1); no web sign-in (B4), which the item leaves to the copy. **Fix:** M1, R6, C1, C2, C3, C6, C7, C8, C10, C11, I2, W5, M4. Small: push or drop the local-only commit `4795c29`. The rest is each copy's own work | 0, 6, 7, 16–18, 25, 27, 28 |
| 45 | 2191 | Read-me test counts are typed by hand | **Fix** (C12) | 27 |
| 46 | 2214 | A second set of old test counts in the wiki | Optional | — |
| 47 | 2249 | The handoff-log archive is unwatched | Not needed by a company, but **due here by the second session after this one** | 2 |


Three notes above `## Open Items` are open and have no row: line 95, stale sentences in test and
automation files (no company needs it); line 97, no upper limit on the model library (I1, step 7);
line 99, what the text-encoding fix left (optional or per copy; one asks whether testing on Windows
is a goal). Carry them into the cleaned list.

## Appendix B — leave to each copy, and optional

**Leave to each copy** (each depends on the company's environment or policy, but should be written
into the adapting checklist of step 27):

- Nothing in the program limits which tables model-written queries read. The database account is the
  only control; say so beside the database setting, and that returned rows reach the new project.
- A misspelled or unlisted regulation name is accepted and the project's own governance check
  reports no problems.
- The model decides how many queries to write and each costs a further call (200 queries made 204
  calls); usage and cost are not recorded.
- Lower-risk projects receive fewer governance documents (no monitoring plan at the lowest of the
  four levels, no regulatory mapping at either of the two lower ones), and some compliance wording
  needs a compliance reader.
- Generated projects ship no exact version list; a pinned commit-check tool may not install from a
  company mirror; unusual characters in report text can be lost or stop a document rendering.
- Read-only protection has not been tried against most real database servers.
- Under common default permissions, other accounts on the same computer can read saved interviews
  and run files if they can reach the folder.
- The first live Bedrock call in the company's own account; Amazon region list, quota and sign-in
  policy; deployment; the internal package index; contributor sign-off; further security scanning;
  and the other copy-time choices in `docs/planning/enterprise-migration.md`.
- The log-level setting is read and has no effect.

**Optional:**

- An interview that has not reached "enough" after 20 questions is saved as incomplete, and the model
  is never told the limit.
- A saved run file that is cut short or carries unknown fields makes a restart end in a raw error;
  a refused restart hides the saved reason; reusing a run name creates a second project.
- A website-step crash records no location.
- Model failures are reported by a broad error type only. Database discovery can write a token into a
  warning if a gateway echoes request headers — **fix before any move to the newest Anthropic
  library**.
- A mistyped option can print a password or token on the user's own screen; a repository-host
  address that contains one is printed and saved in the run files.
- A GitLab save whose reply cannot be read is sent again and then reported as failed.
- One declared oldest library version is wrong, one library the tests need is not declared, and
  automated installs do not insist on the lock file.
- A generated project's read-me omits what to install first; its ignore file can hide a check folder.
- Later fixes into copies (a short script handles the record-only conflicts); a one-page map of where
  the insurance wording and system names live, or one settings file for them.
- Three minor points found once and not re-tested: installing on Python 3.15 fails with the locked
  versions; a Windows-style line-ending checkout turns 44 tests red; the design document the code
  cites sits among the work records.

