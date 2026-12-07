# Report for the form owner

The reader is a researcher or form owner, not a software tester. They need to know what happened, what it means for their form, and whether they need to do anything.

Put **Summary** immediately below the report title and navigation. Start with one sentence that states what the tested cases establish and the highest-impact change or decision, if any. Then give the actions the owner can take, with links to the findings and profiles. Name any significant question the testing team still needs to check. Include enough about the tested scope to interpret the verdict. Put deployment details, timings and the longer account of how the tests ran under Coverage / Evidence or History. State an incomplete check plainly and leave its outcome open. Use question labels in the opening, with technical identities and repeat instances in the evidence.

## Evaluate evidence and report

Collect evidence in proportion to the claim.
When the conclusion depends on the entry method, displayed enumerator identity or signed-in browser, observe and record that detail privately.
Otherwise proceed with the evidence the case needs.
Use the report guidance to explain unresolved evidence and your judgment to the owner.

Trace intended case input, prepared or adapted input, evidence of actual delivery, observed form response and any matched saved value.
Keep raw values and distinct evidence for each link.
If exact delivery or attribution is uncertain, limit the finding to what is established.
Distinguish tool conversion/refusal before delivery, browser input restrictions, page validation and attributable server refusals.
Attribute observations to the exact field and repeat instance.
Separate field display, validated advancement, reaching the end, submission, and saved values verified through matched readback.
Represent unknown session disposition explicitly.
When best-effort discard is requested, report that the request was made and leave final disposition unverified unless independent evidence establishes it.
An absent trace item, blank saved field or count snapshot has limited explanatory power.
State actual capture coverage, including endpoint/method filters, and record the timestamp and scope of count and settings snapshots.
Compare the observation separately with the independent study expectation and coded prediction.
See report and evidence guidance for comparison details.
Classify differences before acting: possible form defect, prediction or input issue, execution failure, uncertain study intent or insufficient evidence.

Produce a researcher-facing Markdown report and equivalent standalone HTML using the installed layout and report guidance. Order the full Findings by consequence, then group confirmations under “What passed in the tested cases.” Keep original finding IDs and two-way profile links. Write each finding as set out under "Each finding answers the owner's questions" below.

Name the route (Browser) on every attempt and link each live finding to its route-specific observations.
For a finding established from documents alone, cite the file and exact sheet/cell or section in `source_reference` (`file` and `location`) and keep the interview count unchanged.
Check numerical claims against the full observation sequence, including repeated positions, instead of a shortened label or narrative.
Identify evidence of displayed controls, closing text and previous values before describing what a respondent saw.

Use the reconciled counts in both report formats; generate them with `scripts/report_counts.py`, which keeps cases, attempts, route executions and submissions apart and names each case not attempted or attempted without reaching the form.
Show a case the tester entered as tester-entered, in its profile and in the counts.
When a packaged script could not run and the session did its part by hand, list those parts (what, and how it was done) in one place in the report, under History, and repeat the same list in any note sent with the return pack. Check that the two agree before sending.
Preserve original evidence privately.
Make separate, labelled redacted copies of evidence only when the tester asks, and record their provenance.
Scan evidence and report copies with `scripts/privacy_scan.py`, which reports categories and line numbers without printing matches; owner-only permissions are not redaction.

Keep the assistance history with `scripts/assistance.py`, which separates setup states, user choices, approvals and scope revisions, operator errors, package defects and execution failures, and lists records that conflict instead of picking one. Design captures to exclude secrets, and restrict access if unexpected sensitive material appears.

When an optional compiled-definition diagnostic is in scope, use owner-supplied compiled XML and retain it privately with its hash for local reuse; leave retention off when the diagnostic is not needed.
Each version and edition has its own runtime. Installations using the same package home share unresolved write and access records for each target. Before sending a return ZIP, run `handover.py verify-return --run RUN`.
For a claim about closing notes, ask whether a respondent could have seen that text where the check stopped: a note shown only after Finish is not observed by a rehearsal that stopped before it. Structured `.findings.json`
and `.observations.json` sidecars are picked up by the renderer; supply `--workbook` to
validate coded-rule citations. Capture entry method or displayed enumerator identity when
the case makes that claim, rather than treating an entered value as display evidence.

## Deployment and version line

Take the deployment sentence from the identity receipt (`deployment_identity.report_summary(receipt)`):

- When everything matches: "Deployed form identity and version verified." Add that this is not an independent verification of every compiled rule or file byte.
- When the stable deployed version differed from the prepared copy: "Prepared version X; tested deployed version Y." Say that the results describe the deployed version Y. Where a finding concerns the supplied workbook or questionnaire, say whether the difference could matter. Never relabel the tested version as the prepared one.

Never list optional definition-comparison rows as owner actions or form findings. If that diagnostic was run, explain its rows in the technical appendix as checker output. Datasets have their own line: which were found, which were created with the user's approval, and their identities.

## Each finding answers the owner's questions

Give each finding a heading with its stable ID, the question label, and the field name with its row in the form, for example "F3: Age of respondent (`age`, survey row 42)", so the owner can find it in the workbook; with no single field, name the sheet and row. In a findings file put the same in `question`, and give the coded rule's `source_reference` the field and row, for example `{"file":"FORM.xlsx","location":"survey!42","field":"age"}`; with `--workbook` the renderer checks that the field is on that row. For any actionable finding, identify the affected profile or case, the expected result and its source, the observed result, and the resulting change or decision.
Name the evidence method (Browser, matched saved record, or form inspection) and link it.
Keep earlier IDs and anchors when reordering.

- **What we found:** in plain words, in this order: the form rule and where it is (field and row); the general condition it creates, worded as a prediction for everyone it covers ("would have to give a reason"), never as something saved or seen; then the case that showed it, in the observed sentence (what was entered and what the form did). For example: "The choices for `school_level` (survey row 136) are filtered by age, so no respondent under 13 can choose secondary school. In case C4 (age 12), secondary school was not offered."
- **What this means:** the consequence for the form, limited to what was tested.
- **Your action:** an exact change or decision, or "No action needed for the behaviour tested."
- **Still to check:** what the testing team has not yet verified, and how they would.

Responsibilities:

| Form owner | Testing team or tool |
| --- | --- |
| Clarify intended eligibility, wording, limits or interview flow | Verify that files on the server match the files supplied |
| Approve a substantive form change | Test values or paths not yet tried |
| Confirm which lookup file or study rule is authoritative, when genuinely ambiguous | Investigate incomplete evidence |
| | Resolve execution or reporting failures |

Never hand the owner a technical verification gap they cannot assess ("confirm the evidence is sufficient"). Only mention a limit that exists in the supplied form or documents; never carry a limit over from an earlier report.

Write in ordinary words; keep technical terms for the evidence appendix (an H2 such as "Evidence and method", or `<details>` blocks). Examples:

| Instead of | Write |
| --- | --- |
| "Exact remote attachment bytes were not available." | "The lookup worked in the tested examples. We did not verify that the lookup file on the server is identical to the file you supplied." |
| "Retain these exit paths in regression coverage." | "No change is needed. When you next revise the form, check these ways of ending the interview again: [name each one]." |
| "The boundary was not exercised." | "We did not test values at the limit, so this run does not establish whether the limit works. The testing team should check values just below, at and above it." |
| "Final disposition unverified." | "The test interviews were discarded after each check. We could not confirm from the server that each one was removed; none was submitted." |

For saved data: "We retrieved the submitted test record and confirmed that SurveyCTO saved [value]", or "The answer passed on screen, but this run did not submit it, so we have not checked what would be saved." See [saved records](saved-records.md).

Before writing that a case was saved or compared, bind its save to its record with `browser_exchange.py phase-export` or `browser_exchange.py supplied-export`; a comparison made by hand does not.

Run `"<runtime python>" "<skill>/scripts/owner_language.py" report.md --out language.json` before publishing. It prints a short summary (tester jargon in the owner part, findings missing their labels, cases called saved without a confirmed save) and keeps the detail in that file.

Before writing coverage or profile summaries, run the [claim reconciliation](evidence-states.md) against the original case and event records.

## What to look at, by question

Keep the Findings navigation linked to the full list. Lead with confirmed issues that could block fieldwork or compromise the answers, then other supported changes and decisions. Rank them by study consequence. Group confirmations under **What passed in the tested cases** and link each check and its underlying evidence. Keep checks the team still owes visible even when another part of the same finding passed. Use a short action table linking each finding to the exact supporting profiles and evidence. State the question, status, expectation and its source, observation, suggested next action and who should act. Statuses: **Change the form** only for a supported conflict with a documented requirement that the finding cites (a study document or the tester's own statement); **Your decision** for something only the owner can settle, including any finding with no documented requirement behind it; **No action needed for the behaviour tested**; **Testing team to check** for a verification gap; **Testing problem** for a tool or execution failure. A match to the coded form can still be a conflict with the questionnaire. Treat a supported expected refusal as successful enforcement. Avoid arbitrary limits or findings inferred from aggregate outcomes.

Set `expectation.source_kind` to `study_document` (cite `source.file` and `source.location`), `tester_statement` (quote the tester in `source`), or `inferred_from_form`. The assistant states the kind; the tool never guesses from the words. Missing or inferred kinds warn on **Change the form**.

Give each item a stable ID. In expandable details link respondent facts, independent expectation, coded prediction, prepared and actually delivered values, route/attempt, attributable response, matched saved values where available, and caveats. Use the same links in reverse from profile to finding and unresolved question.

Before drafting an observed claim, bind it to the specific prepared case and trace. Reconcile a delivered answer with its recorded display, transition, refusal or matched value. An accepted answer establishes the exercised direction only. Describe a rejected alternative only when a case actually delivered that alternative and recorded its refusal. A prepared choice the page did not show (`choice_not_found`) is an observation of what was inspected, not a refusal and not an unreached question: name the question and repeat instance, the options seen and how complete the inspection was. If the inspection was incomplete or not recorded, say the choice may exist where it was not read. Call it a form problem only after comparing it with the questionnaire or the coded choice list. Count each prepared answer once, under its single status: a rejected answer is not also an entered one. When a rule appears in the source alone, label it a coded prediction. Search the relevant case set before claiming some option, lookup row or condition was unexercised. If the record cannot establish the full coverage, state only the narrower verified observation. Audit every opening conclusion against the same standards as its expanded details.

Write the observed sentence once per finding and reuse it verbatim in its action-table row and detail. Reuse the same qualification wherever the fact appears, including the opening. Keep coded predictions and action proposals out of that observed sentence. Read each observed sentence next to its exact case/attempt source before publishing. Words such as “only”, “always”, “rejected”, “hidden” and “all other options untested” carry stronger claims than a single recorded outcome. If evidence is incomplete, use the specific inputs and outcome actually located, leaving remaining coverage unknown.

## Profiles and test cases

Link prominently from the opening. Show why the set was chosen, the branches, limits and combinations selected, and what was left out. Retain each original profile description, rationale, assumptions and linked decisions with the plan. In the report display stable ID, readable situation, relevant facts, purpose, type, status and outcome. Use two words for cases, with the same numbers in the report, the counts and the generation notes: a **main case** is one respondent scenario from a profile; a **short variant** is a main case with one or a few answers changed to check one rule, named with its main case as `variant_of` in the counts and with the changed answer. Name technical probes separately. If the evidence preserves a technical row only, label any description derived from it and say what narrative or individual rationale is missing. Preserve conflicting records and show the source used for each claim.

Expand to provide source description, fixed facts, deliberate omissions and permitted blanks, assumptions, study expectations, coded predictions, prepared values, adaptations, attributable delivered values, exact repeat instances, route outcomes/attempt IDs and any matched saved checks. Give each preserved case a reachable detail and show links in both directions. Summarize families in the overview when helpful, while keeping individual variants reachable with their changed input and observed result. Keep held, excluded and unattempted work visible. Do not infer an independent respondent from a repeated run, a variant or a technical row. Keep base profiles, variants, logical cases, actual attempts, assessed assertions and saved records as distinct counts.

## How far to trust this

Before publishing either format, reconcile the report limits against the run history and final-state records. For deployment bytes, expectation-worker isolation and transient-session disposition, state the specific recorded result or that verification is missing. A settings or count snapshot cannot stand in for session disposition.

- Separate questionnaire-derived expectations from code and describe how they were obtained. One coordinator's reading order is distinct from isolated expectation work.
- State the observation method and coverage. Distinguish display, an observed transition supporting a relevance conclusion, no appearance in a defined trace, and insufficient evidence. Canary passes cover the captured path. An omission, export blank or unchecked assertion supplies no universal hiddenness claim.
- Separate local hashes, deployed identity and version, attachment-name inventory, any matched remote bytes and behavioral lookup observations. Successful lookup supplies behavioral evidence. Identity verification is not byte or rule verification.
- Bind saved-value assertions to an authoritative submission when available and exact fields and repeat instances. Name exclusions and why. Preserve distinct blank, zero, false, null and omitted values. State normalization. Best-effort discard and administrative counts leave transient-session disposition unverified.

- Link to coverage, evidence and [run history](setup-handoff.md) from the opening.
Keep operational steps and safe setup/authentication failures there, unless they limit an opening finding.
Scope settings and count snapshots to their times.
Preserve unresolved restoration independently of interview outcome.

## Presentation and review

Use one substantive account for Markdown and HTML. Keep the HTML local and readable without JavaScript. Use semantic headings, anchor navigation, mobile-readable tables, keyboard-operable details, visible focus and print views with the substantive detail available. Validate links or mark missing evidence. Keep secrets, session files and raw authentication diagnostics out of output. Render desktop and narrow layouts and inspect the first screen, expanded evidence and print.

Provide a small draft review format with stable finding, profile or question ID, decision and reason. Include who should act. Draft responses do not update the form, profile, finding, scope or verdict.

## Use the installed report layout

Write the substantive report once as Markdown, then use the installed `scripts/render_report.py` and embedded assets for the HTML. Use one H1 with the report title, an explicit `## Summary {#summary}` immediately after the title, and add `{#findings}`, `{#profiles}`, `{#coverage}` and `{#history}` to the corresponding H2 headings for navigation. Put limitations and evidence under Coverage or reachable linked headings. Put stable finding and profile anchors in both formats, including reverse links from each supported profile. Keep evidence paths relative to the report directory, or use exact absolute local paths when preserving evidence elsewhere. The style assets contain no data. Keep the Markdown and HTML in the same directory so their evidence references resolve together.

Invoke the resolved local Python with absolute script, input and output paths. Check the local `markdown` import first. Example arguments are `/absolute/report.md /absolute/report.html --subtitle "Recorded routes and version"`. The renderer places an explicit Summary first, and moves any preceding run details to Coverage / Evidence for older drafts. It retains anchors and uses the installed top navigation. It replaces HTML atomically after generation. Use a new output or record the actual input and successful invocation and verify the fresh output. After incorporating later evidence, keep earlier report files and update the existing START_HERE links to the latest Markdown and HTML pair. The supplied-CSV update refreshes generated report and profile links automatically. A retained HTML file after failed regeneration is stale evidence. Render at desktop and narrow sizes from the intended absolute HTML path, check keyboard navigation and local links, and review print output including limitations. Record a host limitation when the browser cannot launch and keep structural checks separate.

Before publishing, check the run history against each recorded failure. Include saved operation IDs and the outcome for local configuration, import, verification, browser setup, rendering and regeneration stops when present. Retain recorded configuration assistance and authorization as distinct events. Attribute who provided assistance only when supported by a direct record of the handoff. If a derived ledger alone names a person, state that the ledger records the assistance and leave attribution qualified. Describe a new offline test configuration as a local fixture if one was supplied.

## Make the route unmistakable

- Every attempt names its route: **Browser**, and its mode (probe, rehearsal or submission).

- Link each interview finding to its route-specific observations. For a document-only finding, cite the input and its cell or section as the finding’s `source_reference` in the counts input. Describe the implication for fieldwork separately from anything observed in an interview.

- Generate the summary counts with `"<runtime python>" "<skill>/scripts/report_counts.py" RUN.json --markdown counts.md` and include the block under Coverage. It separates planned and unique executed cases, attempts per route (including failed starts), route executions that reached the form, and submissions (confirmed, requested-unconfirmed, uncertain). Read the listed record problems and qualify each affected conclusion. You can write RUN.json from your case summaries; `report_counts.py --help` gives its shape, including the record key (`instance_id`) a saved-value observation needs. A count the records cannot settle shows as "not counted" with the reason: report it that way, not as zero.

- Keep conflicting observations together in the disagreement table so the owner can see the evidence for each.

- Keep prepared, delivered, observed, assessed, record-retrieved and saved-value-compared claims separate.

- Distinguish a tool's local refusal (the value never reached SurveyCTO), a page refusal (no answers request was sent), and a server refusal (an answers request was sent and refused). If the evidence does not separate page from server, say so. A value that was typed and refused says nothing about other untested values (for example `4.5` says nothing about `abc`).

- Record planned and actual inputs when they differ, with the reason and whether the change was explicitly authorized, within the approved purpose, or not established by the record. Never rewrite the original plan.

- Report cases, attempts, interview sessions, warm-up continuations, submissions and dispositions separately ([setup journal](setup-handoff.md)); with uncertain counts give the known number and the uncertainty.

## Knowledge sources and setup history

Include the consultation record from `knowledge.py summary --log LOG` (MCP, local skill references, fallbacks, declined uploads). When every search in the run came back empty or unavailable, say that the knowledge source was not available, so the reader knows the SurveyCTO skill's references were used instead. Under History, record setup failures, assistance received, unattempted cases and interruptions separately from form findings. A setup or credential problem is never a form finding.

## Form-only runs

With an XLSForm alone, label every expectation form-derived and state in the opening that study intent was not assessed. Word each finding as a question for the owner, with the status **Your decision** ("Is it intended that respondents under 13 cannot choose secondary school?"), unless it cites a documented requirement. With supporting study documents, show the independent study expectation and the coded prediction side by side; where they conflict, the conflict is the finding, and the study expectation is not rewritten to match the form.

When later evidence changes a saved-answer finding, revise the Summary, the affected finding and profile links, and any affected count before publishing. For a supplied CSV, use the two-pass [offline report update](browser-exchange.md#update-the-owner-report-after-closure). Keep the original linked in History.

For browser coverage, distinguish observed questions, recorded entries, explicitly unreached questions and gaps in the record. A rejected recording operation does not prove that the form refused the answer. Report displayed order only from the attributable visit and name any unseen portion. If the page advanced with a blank answer, report that interaction. Claim a saved blank only when the field is present and blank in a matched saved record.

### Sharing policy

A return pack carries the tester's files as given. The person sharing it decides whether anything in it is real or private; the pack does not guess. It removes passwords, tokens and cookies only from the session's own files, never packs saved sign-in state, connection files or browser profiles, and keeps user names and home-folder paths out of the run details and its own README and manifest. It masks nothing else: no names of any kind, email addresses, servers, groups or record keys. Console screenshots can show the signed-in account and
stay private. Included file links are resolved from their original location; omitted
private evidence is labelled beside the reference, without a broken clickable link.

### Findings that preserve the evidence boundary

Keep expectation and its source, coded rule and workbook coordinate, actual observation,
route, case/attempt and exact supporting step together for every owner action. The model
interprets the questionnaire and writes the finding; `render_report.py --findings FILE
--observations FILE` renders that structure into the existing Findings section or an
`<!-- owner-findings -->` marker. A workbook-only finding says that respondent effects
remain unverified. Do not turn a predicted effect of duplicate codes into an observed one.

A case endpoint may be mid-form. Reaching it does not establish the form end. No
eligibility explanation before Save is a useful browser observation; post-save thank-you
text remains unobserved until it is actually displayed. Do not describe its absence from
a rehearsal that never saves. A value entered, a value displayed after navigation and a
value verified in a saved record are separate claims, each requiring its own evidence.
The same applies to Start over requested, discard confirmed in the page, and server-side
removal. None implies the next. Record the control method when it affects the claim.

Browser observations
are needed for a displayed prefill/default claim. Saved-value comparisons cannot supply
missing screen observations.

Build accounting with `report_counts.py build --run RUN --out NEW_RUN.json
[--comparison CURRENT_COMPARISON] [--sample-comparison SAMPLE_COMPARISON.json] [--cases CASES.json] [--findings FINDINGS.json] [--outside-comparison "..."]`.
The planned cases are those in the case inputs and in the approved setup scope; `--cases` replaces that list, so give every planned case, later variants included.
A `retrieval.py compare` result in the run is counted with its source, each source on its own; under `browser/`, `setup/` or `return/` only when named with `--comparison`, and one not counted is shown with its reason. Name a saved-value comparison made outside the package with `--outside-comparison`: the counts then show it as done outside the package, not counted, never as 0.
`--out` must be a new file name.
With no attempt in `attempts.jsonl` it returns `valid: false` with `nothing_to_count` and what it looked for, rather than a table of zeros.
It reuses the attempt merger, browser reconciliation and retrieval
matcher. In a generated phase, save the raw comparison as `comparison/sample-comparison.json` inside that run, or specify the file with `--sample-comparison`. The count table gives the selected, confirmed and matched sample records and raw differences before interpretation. Select the current comparison explicitly when multiple revisions exist.

A field result made on a record that is no longer the case's record is excluded without a choice: the replacement record's result is used, or the field counts as unverified until that record is checked. This is tracked for each case, field and expectation basis, so rechecking one expectation leaves the other open. When an export supplied after the run closed holds the row of a known key, the report counts that submission as confirmed and names it; the ledger stays as it was.

A key found in another form version explains why that row is excluded from matched records for the tested version; the note ends once a row known to be of the tested version is matched; a blank or absent version does not end it. Keep independently confirmed submissions in the submission count. If current rechecks conflict, leave their totals undetermined until a comparison is selected. Use the same selection for the owner report (`current_comparison`) and the counts (`--comparison`). Only the selected comparison is counted; results found only in another comparison are named as `checked_outside_chosen_comparison`. When rechecks use different exports, identify the source CSV for each result by its SHA-256.

The table lists the excluded results under History; keep that list in the report's History section and recheck every finding named in `recheck_findings_after_withdrawn_match`. Each
projected observation names its source file hash and row/step/item. Counts of attempts,
interview openings, submissions, matched records, distinct saved fields and comparison
checks remain separate. Stage rows are separate evidence units, not an inferred funnel;
missing earlier-stage evidence warns rather than becoming a screen observation.

### Planning inputs and workbook citations

`routes.py plan --workbook FORM.xlsx --cases CASES.json --capabilities CAPABILITIES.json
--findings FINDINGS.json --out NEW.json` enriches model-planned cases; it does not interpret
relevance or invent respondent effects. CASES is a JSON list, for example
`[{"id":"C1","requested_route":"browser","mode":"rehearsal","inputs":{"age":"20"}}]`.
CAPABILITIES uses discovered readiness, for example `{"browser":"locally_ready"}`.
FINDINGS uses `basis: file_fact`, `prediction` (with a planned `case_id`) or `owner_question`,
and `source_references` such as `{"file":"FORM.xlsx","location":"choices!41","list":"water","code":"1"}`.
The checker rejects blank/formatted-only rows, different workbooks, wrong fields and wrong
choices. Numeric Excel whole numbers normalize to their stored codes; text `08` stays `08`.
Build the cases JSON from the prepared cases. Include `setup_route` for the intended environment
and `path_fields` for the questions traversed, including intervening controls. Each path field
has a `field`, whether it is `required`, and an `instance` where its repeat position matters.
Keep per-instance values in the prepared inputs and case notes. A single field-keyed input does
not establish which repeat received it. Review any plan citation advice alongside the workbook.

### Verify the file at send time

Run `handover.py verify-return --run RUN` and inspect the finished ZIP. Before recommending
a file, check whether new evidence arrived after the report was written. Tell the user which
report the pack holds and what any later export or revision changes. Archive checks cover the exact inspected bytes.

The owner-language check points to wording to review. Fix it or record why it stands. A wording
flag or a newer export is information for the handoff decision.

### Closing-screen claims and structured findings

A statement about what a respondent saw needs an observation from a point in the interview
where it could have been seen. For text that appears only after Finish, say “not observed”
when the rehearsal stopped before Finish. Adding “before Save” does not establish what an applicant was told after finalization. Name the relevant workbook notes and explain where the interview stopped. Distinguish workbook
facts from screen observations. After changing report.md, render again and read the HTML that will be sent.

Use `render_report.py INPUT.md OUTPUT.html --findings FINDINGS.json --observations
OBSERVATIONS.json --workbook FORM.xlsx` for structured evidence. A neighboring
`INPUT.findings.json` is picked up automatically. A marker `<!-- owner-findings -->` or
an empty Findings section accepts generated findings. Existing authored findings stay in place.
Read the diagnostic listing any sidecar IDs left out and integrate them in the source if needed.
The renderer preserves existing Markdown and names a separate rendered companion if needed. For handoff from a template, render to a fresh output stem so its HTML and Markdown travel together in the pack.

### Provenance worth recording

An expectation record lets another reader tell which study materials the interpreter saw,
what it was asked, what it concluded and whether it could see the coded rule. Keep that evidence
privately where available. If independent interpretation was unavailable, explain the basis actually used.
For timing, distinguish a contemporaneous observation from an estimate or a later recorder call.
Give the source and precision you have. An unknown start time can remain unknown.

### Counts and underlying records

Browser entries and observations retain their own step sources.

A unique substantive comparison with attributable attempts (and verified supplied-export
bytes/history where present) is selected automatically; placeholder checks without field
identities cannot displace it.
Identical copies are deduplicated.
With distinct plausible revisions, the build exits 0 with `valid: false`; rerun with `--comparison` pointing to the current revision.
Every observation retains its source.

### Closing-message review

`owner_language.py REPORT --run RUN --out FILE` locates closing-message discussion; FILE holds the
finalization-note inventory's source and completeness, each attempt's progress, and
post-Finish observations by step.
A sentence that says it describes what was seen before Finish raises no advice.
For each statement about what a
respondent saw or was told at the end, does one of these attempts support it?
If not,
write it as what the form's rules predict, or as not observed, and list it as still to
check.
Closing advice gives no wording verdict.
A clean result, including no closing
advice, is not verification of any closing claim.

## Finish a profile test without the browser

Reading the files, building profiles, preparing each case's answers and working out what each should meet need no browser, so when no case can be entered, or the tester prefers it, this is a supported way to finish.

1. Finish the profiles, `cases/case-inputs.csv`, the expectations from the wording and the predictions from the coded rules. Keep the plan in the run folder and, before the report and in the same turn, show the tester the cases in the chat, one line each on what it tests, with the plan's line on why this set was chosen. Say in one line that they can ask for the cases to be changed and the report will be redone, and go on without waiting for an answer.

2. Run `run_record.py without-browser --run RUN --reason "..."` (add `--case-inputs FILE` if the table is elsewhere). It lists the prepared cases as still to run.
3. Start the Summary with “No case was run in SurveyCTO.” Word the verdict to match: what the files show, what the form's rules predict, and what the owner needs to decide. List the prepared cases under **Cases still to run**, with what each would check.
4. Give every finding its basis: **Read from the files**, **Predicted from the form's rules** or **Question for the owner**. In a findings file this is `basis`: `file_fact`, `prediction` or `owner_question`, with a `source_reference`; the renderer shows it. Never describe anything as confirmed, observed or tested.
5. Unless the tester has already said whether the pack should hold the form, ask: “Someone else can run these cases later only if the pack holds the form and its attachments. May the pack include them?” With a yes, pass `--form`, each `--form-attachment` and `--case-inputs`; the pack takes the plan from `plan/plan.md` itself. Pass every attachment the form names. With a no, or when a file is missing or refused, the pack is still made; its README, manifest and START_HERE name each missing file, and the README and manifest say why, which cases the plan traced to it and which may need it from their prepared answers. Tell the tester.

   An answer alone does not show that the question is reached. Names are read from the survey, choices and settings sheets, including local images written into a label; a name the form builds while it runs may not be found.

`render_report.py` refuses a report of a run finished this way when the opening sentence or a finding's basis is missing. The pack's README and manifest say that no case was run and name the cases still to run.

To run the browser stage later, in the same run folder or from the return pack: check the form's fingerprint against the plan and the return manifest, read the plan, profiles and prepared answers, propose the live part for approval, and go on from [running the approved cases](browser-execution.md). From a pack, copy its files into a new run folder first, note in that run which pack they came from, and treat a value removed as a credential as missing rather than guessing it. Once a case has been attempted the report is an ordinary one again: write a new report, and link the earlier one in History.

### After a stop or a pause

A run that stopped or was paused in the browser stage can still give feedback and a return pack. `handover.py return-pack` works before any report exists: give `--report` the path the report would have, with `--plan`, `--case-inputs` and, if the tester agrees, the form. The pack's README and manifest (`browser_stage`) say at the top that the browser stage was not run or was partly run, why, which choices were offered and what the tester chose, so that it can be seen without opening the report. When some cases ran, write the ordinary report with their results and list the other cases as not run in the web form; nothing is entered or submitted again. The run details list each stop.

## Finish the run

Put the run identity and times in the report with `run_record.py stage --run RUN end`, then `run_record.py insert --run RUN --report REPORT.md`, then render. They form a Run details section near the end and stay out of the Summary. The return pack makes its own stamp and carries the same record and figures in its README, its manifest and `run-details/`. In Markdown given to the owner by hand, use the same table.


Finish in this order. First give the tester the report, or the partial report when the run stopped early. Then invite their feedback on the run in one short question, and say they may skip it. Feedback needs no findings to rate: a run with none, or one that stopped, can still be commented on. Save what they say, in their words, to `RUN/feedback.md`. Then build the return pack from what exists, adding `--feedback RUN/feedback.md` when they gave feedback; it goes in the pack as `feedback/feedback.md`.

After the report is written and checked, run `scripts/handover.py start-here --run "<run>" --report "<run>/<report>.html" --case-inputs "<run>/cases/case-inputs.csv" --failures "<assistance or failure record>"` (add `--profiles` only for a separate profiles page; otherwise the report's Profiles section is linked).
It writes `START_HERE.html` and `START_HERE.md` in the run folder, naming the files to open; machine files stay where they are.
Then run `handover.py return-pack` with the same arguments to make one folder under `return/` (a repeat never overwrites: it makes `-r2`, `-r3`, records every pack in `return/RETURN-INDEX.json` and `return/SEND-THIS.md`, and names the newest shareable one canonical in START_HERE; never delete earlier packs) holding the selected shareable files.

The pack can carry the supplied form, its attachments and the generation output alongside the report, profiles, case inputs and assistance record, so that the data can be rebuilt from the pack. For a tester-guide handoff include the supplied XLSForm with `--form FORM.xlsx` and each lookup CSV, `.fieldplugin.zip` bundle or media file with `--form-attachment FILE`; each generated file with `--generated FILE`, with one `--generation-manifest` whose `outputs_sha256` names every file; the generator script, its plan and support files with `--generator FILE`; and the assistance record with `--failures FILE`. Each of these may be repeated. Attachments go to `form/attachments/`, generated files to `generated/` and generator files to `generator/`, each under its own name. A packed generator runs from inside `generator/` with the packed workbook and attachments (`../form/form.xlsx`, `../form/attachments/`) as options.

The supplied form, its attachments and plug-in bundles, the prepared case inputs, generated and generator files and the tester's feedback are copied byte for byte, whatever their text says and whether or not it reads as UTF-8 or parses. In the report, plan, notes and run records a credential-like value is removed; the manifest says what and where, without showing it. The pack does not compare generated keys with other records. The same file given under two options goes in under both. `--known-values`, `--tester-cleared` and `--setup` are no longer used.

When a requested part is left out, the pack is still made: the result's `attention` names each part, why it was left out and what to do, and the manifest, README and `refused_or_missing` list it. Tell the tester what was left out and why. When the packed case table differs from the one the cases were entered from, or lacks a case, the README, manifest and result say so (`case_table`, `cases_without_inputs`); tell the tester. A failure record is read by its content, whatever its file name; unless `--plan` names one, the plan is `plan/plan.md`, or else one Markdown file in `plan/` or the run folder named with the word "plan"; the README names others left out, and `browser-stage-stops.jsonl` is taken from the run folder; a link is not followed, and the README and result say when either is not there.

Use the command's local refusal list to identify omitted files by name. Keep browser storage state, cookie jars and private keys in the private folder. Passwords, authorization headers and tokens are removed from the session's own files. Check the finished archive receipt before sharing.
Shared filenames are neutral.
The command's result gives one sentence, `sharing_note`, and the list of files in the pack, `pack_files`; the same sentence opens the README. Give the tester both as they are. Do not ask about each file and do not judge what is real or private for them.
Only the adjacent passed archive-check receipt with a matching ZIP hash permits a canonical recommendation; otherwise report what blocks it.
Tell the user which file to open first and which single folder or zip to send back.

For a structured finding with no coded rule, use “not coded” or “not applicable”. A workbook cell citation requires the corresponding `--workbook`.

### Cleanup in the console

In the private owner report, list the forms and datasets whose creation this run verified, and the confirmed submissions attributable to each form. Use the setup or deployment journal, dataset read-back, attempt ledger and matched records. Distinguish resources the run reused, uncertain writes, and settings restored. Leave deletion to the tester.

Put a tester’s short handoff note in a Markdown quotation (`> Your note`) immediately below the opening `# Title` line, with a blank line on each side. It then appears above the summary in the HTML and the return pack.
