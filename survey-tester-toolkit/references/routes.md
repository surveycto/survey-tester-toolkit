# Route selection

## Set expectations and prepare cases

Identify whom the study is about, their real situations, and what the researcher wants to learn. Record the form identity/version, independent questionnaire or study guidance, and any lookup data, media or plug-ins. Use the SurveyCTO skill to interpret unfamiliar form structures. Keep test-designer instructions and answer keys out of the materials used to derive expectations, including any delegated context. If they were seen, disclose that exposure and re-derive from the study materials where possible. For independent expectations, use fresh subagents when useful and supported. Supply only the study materials needed for the worker's task. Keep coded logic and technical conclusions out of worker context. Preserve optional worker provenance privately under `knowledge-private/expectation-worker/` using `knowledge.py worker`; it never enters the return pack. Preserve sources, worker prompts and replies and disclose actual separation of context and file access. If no independent specification exists, label expectations as form-derived or documentation-derived and state that study intent is unassessed.

At intake, identify the files and attachments only. When a paper questionnaire or other study document is supplied, write down what it expects for each candidate case, with the passage it comes from, before reading the coded rule for that question. Where the document is silent or unclear, leave the expectation open. Then run the form checker and read the coded rules, and keep what they show apart from the expectations. If a coded rule was seen before its expectation was written, say so in the plan. With no study document, expectations are form-derived, as now.

Choose the set before writing any profile. List the ways this form is most likely to block an interview or save a misleading answer. Read its skips, limits, lookups, repeats and wording to find them, and rank them by what each would cost in the field. Give every case one of those risks to test, and say in the plan what could go wrong, who it would affect and what observation would settle it. A focus the tester names, and any profiles the tester supplies, come first. Unless the tester asks otherwise, one case walks a full typical interview from start to finish, because a set made only of early exits and limit checks leaves most of the form unvisited. Test a limit just below, at and above its value only where that limit is one of the ranked risks. In the plan, give one line on why this set was chosen and name the highest-ranked risk it leaves out.

Write each respondent profile so a reader can follow it: who the respondent is, the situation it tests, the facts that matter to that situation (fixed), and the expected outcome with its basis (study requirement, expectation inferred from wording or context, or prediction from the coded rules; keep the three apart and never present an inferred expectation as a documented requirement). State the question the case answers and its valid endpoint. For example, fix an under-five child’s age and allow a coherent household size, or stop an absent-farmer or non-grower case at its applicable end. Routine supporting answers that do not bear on the scenario may be generated efficiently, provided they do not change the scenario, bypass the intended test or overwrite its expectations; say which answers were routine. Read each field's constraint, relevance and choice filter, which the inventory lists, when choosing a filler answer: in one household-survey test, routine filler answers caused refusals twice.

The skill can produce many profiles; when the request sets a number of profiles or browser checks, treat it as the limit for this run, say in the report that the run was a bounded trial, and list the situations left uncovered.
Write the prepared answers for every case to one table (`cases/case-inputs.csv`, one row per case and field, starting with this exact CSV header: `case_id,field_path,value,relevance` (`scenario` or `routine`); add `instance` for repeated fields and `intent` (`intended_refusal`, `deliberate_blank`, `untouched_default`) where it applies).
One interview can try several values at one question, for example a refused value and then an accepted one; both live runs did this. Put the first value in the table, with intent `intended_refusal` when the form should refuse it, and each further value as a `change_answer` entry in the brief's `allowed_navigation` ([browser execution](browser-execution.md#prepare-the-brief-offline)). `check_inputs.py` says the same, with the entry filled in, when it finds a second row for one case, field and instance.
Use this table directly for browser briefs, and avoid extra intermediate formats.
Before any live use, check that each profile has the inputs its intended path needs with `routes.check_profile_inputs(...)`.
It reports missing required inputs on the intended path and keeps deliberate omissions and planned untouched defaults distinct.
Mark routine values as `routine` and keep material values fixed.
In browser execution, note routine answers chosen for relevant questions and what actually happened to defaults and blanks.
Validate every session-generated input file and script with `scripts/check_inputs.py` (syntax, schema, credential-like text, developer paths).

Problems found this way are operator or preparation issues, never form findings.

Map respondent facts to technical inputs such as choice codes, field/group paths, repeat identity, language and client. Preserve the study expectation when it conflicts with the code. Keep deliberate invalid values and specify what evidence would establish their receipt and refusal. Keep unresolved mappings, missing facts and ambiguities visible. Label additional technical probes by their source. Use actual study requirements for the expected outcomes and leave unspecified limits or handling open. Keep predictions from the code separate from study expectations and observed behavior.

Trace each proposed case from the first visible screen to the question it tests. Read intervening controls, filters, defaults, repeats and their attachments from the workbook. Use the installed SurveyCTO references for unfamiliar behavior. Group any missing inputs that the tester can supply. Use the approved case facts and expectation sources directly when preparing inputs and saved-value comparisons. Preserve the facts defining the respondent. Choose coherent routine details and disclose material assumptions. Ask for a missing detail when choosing it could change the branch, expected outcome or research question, and preserve deliberate blanks and untouched defaults separately. If the screen differs from the prepared order, follow the actual screen and record the difference.

## Propose one live plan and authorize it

For a tester-supplied link, put the handoff in the approval plan itself. For example, “After the last planned submission, download one wide CSV for this phase. I’ll match each reported save by its privately recorded save time and order, an independently recorded key, or your explicit attribution. You do not need to check a count or download anything between reported saves.” A profile answer (even an invented name), its expected value, or a generated row's key cannot establish which live submission it was. Leave uncertain saves and ambiguous matches open. A later generated-sample phase has its own approval and export. Prepare the [private setup request](setup-handoff.md) alongside the plan and leave its authorization unset until approval. Until the tester sends the link, `check` reports `link_not_supplied_yet`; that is expected, and the request is completed once the link arrives.

In signed-in set-up the account may have no data pages, so it may show no submissions view or export. Ask in the plan for the tester's own export of the test form after the last save; it covers that case, and saves are then matched by save time in that one export, as on a tester's link.

For each distinct link, map the corresponding private request to its planned cases. Establish the effect of every parameter from the SurveyCTO skill, its documentation and the workbook. For a case-management link include the selected case and publishing effects in the approval. Keep parameter values private.

Choose the setup route by who deployed the form and supplied the link. A tester-supplied link stays user-prepared even when the browser is signed in. No anonymous-access window or Start over setting change is needed solely for that browser. Record whether access is signed in or anonymous and whether identity is observed or owner-confirmed; a record saved while signed in carries that account's name, so say so in the plan.

Build workbook references and enrich the model's cases with `scripts/routes.py plan --workbook FILE --cases CASES.json --capabilities CAPABILITIES.json --out RUN/plan/plan-data.json`.
Reuse its exact rows and cell references in findings.
The model traces relevance and completes `path_fields`; a conservative inventory is not a proven path, and relevance is never inferred in code.
The plan's **Device fields** list gives the required fields that may need a camera, location, signature, audio or similar, as the workbook writes them.
It is a starting list: use the SurveyCTO skill to judge what each appearance requires and look for field plug-ins and other controls that need a device.
Set `capabilities.host_controls` (`file_chooser`, `live_capture`, `drawing`, `location`) to `supported` or `unavailable` from the browser tools this session has. For each case that reaches such a field the plan then says supported, unavailable or not yet known on this host; the tester is [offered a choice](browser-execution.md#fields-the-browser-cannot-fill) when a case gets to one the browser cannot fill.
If another case depends on a value such a case saves, say so in the plan, include its read-back, and allow for the tester entering it a second time.
Include intervening plug-in fields, every route caveat and the named case that operates each widget in the plan the tester approves.

Label each pre-test finding **File fact**, **Prediction to confirm** with a named case, or **Owner question**. When a prediction rests on how SurveyCTO behaves (how a lookup matches keys, when a default is set, what `null` means in an expression), consult the SurveyCTO skill and keep it a prediction until a case shows it; in one test, one report finding rested on how a lookup matched keys. A duplicate code is a workbook fact; its respondent effect needs separate evidence. Ask about unexplained intent rather than guessing it. For a copy change beyond its ID, state the hypothesis being tested and which original rules can no longer be checked on that copy. When the copy tests a suspected cause, run one case on it first and add further cases only once that case shows the cause; in one household-survey test, nine submissions were refused on a guessed cause. Keep unrelated feasible cases moving when another path lacks a resource.

Base authorization on the target and scope in the setup handoff.
After local preflight, propose one reviewable plan suited to the immediate objective.
Keep optional validation, routes, submissions and readback separately identified for a later decision.
Mark unresolved dependencies and operator decisions as pending:

- Source files and expectation basis. Proposed target, deployment ID/version and existing-versus-new form. Any deployment-copy changes, with how the identity/version gate will accept the deployment. Dataset readiness and any dataset writes, as their own items.

- Plan case coverage with `routes.assess(case, capabilities, fields)`.
Pass the selected `case.setup_route` and include the controls the respondent encounters in `case.path_fields`, even when the evidence sought is later in the form.
If the tester’s configured browser can perform the task, set `capabilities.configured_browser` to `ready`; record any specific capability that still needs checking. Until a browser has been seen, which is only after approval, cases show `needs_assessment`; that is expected in the plan the tester approves.
Record its intended interaction, route and mode, whether the packaged route supports it, input conversions and local rejections (for example an out-of-list choice the page cannot accept), what the route can establish and what it cannot.
Keep unsupported requests in the plan as **unsupported** (keep the selected route and driver; a tester-requested helper inside its page is allowed) and split inputs whose alternatives need different paths into variants.
Route and reason for each case or variant (see route selection): Browser, model-directed.
A requested route that is not ready is a proposed scope revision, never a silent substitution; distinguish an unsupported interaction from missing setup.

  Mode (probe, rehearsal or submission) per case, shared observations, a retry allowance (state it exactly, for example "one retry per browser case if the page does not open before any answer is entered").

The submission limit is one number for the whole phase. The plan shows the total number of entries, the total number of submissions permitted, the cases that may submit and any retries, each stated exactly, with no unexplained allowance. A submission is an entry that ends in a save, so submissions are counted inside the entries, never added to them. Cases on every setup route draw on the same limit.
A total inside the approved plan is never a change of scope: work within it goes on without asking again, and only going past it needs a new approval.

If the tester requested submissions, present that scope for approval and omit a rehearsal-only alternative. The number the tester requested is that limit. Default to zero when no submissions were requested and a rehearsal answers the question.
Saved-value claims need an explicitly approved submission and matched readback when no suitable prior observation exists.
For a rehearsal-only plan, list saved values as unverified.
A case can require several interviews or reuse an observation from another.

- For authenticated Browser or prepared links, inspect settings only as needed for the approved task and preserve the configured browser context. List read-only discovery, deployment, each settings change, browser cases, submissions and record read-back separately.

- Separate deployment, read-only binding checks, setting adjustments and restoration, browser windows, submissions and identity readback.
State which are required, optional or outside scope.
Identify settings to read or temporarily change, restoration actions and verification.
Specify checkpoints, stop and recovery boundaries, intended final state, evidence locations and both report formats.
State which browser route the cases will use and why ([before the plan](setup.md#before-the-plan)).
State which actions the proposed live authorization would allow and which are excluded.

Obtain one clear live authorization for the proposed scope before any live step, then continue within it without per-case approvals.
Material changes, uncertain state and reaching an approved total still stop.
Use authorization already given for routine steps within the approved scope.
Make reversible technical choices within that scope and record them.
Ask for missing dependencies, material study decisions or scope changes when they matter. Label any remaining questions optional and let approval stand on its own. A question the tester closes without answering is unanswered, not a no: ask it again in plain text. In one test, a closed question was taken as a refusal of approval.
Apply a more granular approval cadence if the user asks for it.
Stop before server activity in a preparation-only run.
Use the authorized browser route as agreed in the plan.
For browser-assisted cases and prepared-link cases, use the [shared setup handoff](setup-handoff.md) to authorize, reserve and record cases.
A browser authorization does not change the deployment route.
Browser cases are **model-directed** ([browser execution](browser-execution.md)).
Build each brief from `case-inputs.csv`.
Follow the shared handoff for reservation and browser access.
Use the tester’s configured browser and its file chooser, navigation and download tools.
Keep credential capture off during sign-in and retain the handed-back context.
Use the [packaged desktop host](browser-host.md) only for a specific missing capability and record the reason.

Preserve the signed-in browser across the run.
After hand-back, operate the controls you actually find within the task scope.
Before an approved final submission action, record intent using the [submission evidence workflow](browser-exchange.md).
Navigate the visible interface and answer as the profile would.
Keep the facts, test values and expectations fixed, and use coherent routine answers for applicable questions.
Record entry, deliberate blank and untouched default separately.
Consult SurveyCTO when a question type, repeat, lookup or widget is unfamiliar.
Use ordinary navigation as needed and preserve any answer change the test specifically calls for.
A valid early endpoint can complete a case.
Never activate Finish/Submit without explicit submission permission.
Try ordinary ways to locate a control within scope before reporting a stop.
Read multiline notes as displayed and keep their actual text or appearance when it is under test.
Record what was inspected: a prepared choice the page does not show is reported as not found (with how complete the inspection was), never as not reached or as a refusal.

If a required host capability is missing, name it and report the limitation.

On resumption, reconcile earlier records against the intended target, form version, cases, inputs and authorized scope. Carry forward verified completed work and its evidence. Continue eligible pending steps within what remains of the approved totals, with no rerun for evidence already sufficient. A planned and attributable refusal can complete a case. An interruption, missing observation or unknown outcome cannot. If a browser context is lost, inspect the retained steps, attempt history, current session and current page before deciding which action is safe. Reattach to a usable signed-in context where possible. Preserve evidence even if the case cannot resume, then continue independently approved cases. Record where human input was genuinely needed. When reviewing a paused run offline, state which attempts and results carry forward, the next eligible pending action under the existing authorization without a fresh approval, and anything blocked. Keep that decision hypothetical in an offline task. Within the approved scope, repair local scripts when the prior outcome is established. Preserve the failed attempt. Check whether a corrected rerun fits the existing route and the approved totals.

Obtain authorization before adding live attempts, switching routes outside the plan or expanding server actions. For a refusal, preserve the useful redacted reason or record that the cause is unknown. Inspect allowed evidence and label proposed causes as hypotheses. An uncertain upload or submission stops dependent work until read-back reconciles the possible write. Continue independent work within scope. Record best-effort discard with final disposition unverified as an evidence limitation. In the live plan treat uncertain opening, uncertain submission and unresolved access restoration as distinct operational stops. Continue an eligible next step after ordinary best-effort discard. Preserve evidence and reconcile it using only authorized checks. Proceed with a retry only when prior state is established and the retry is in scope. Verify restoration when temporary settings were changed, within authorized scope.

## Select the execution route


- **Browser** operates the actual SurveyCTO interface.
It supports rehearsals and explicitly approved submissions through browser-assisted setup or a tester-supplied link, with authenticated or anonymous access as approved.

"Web form" is not a third route, and there is no local simulator.

Plan from the **packaged versions**, not from what SurveyCTO, a browser or Playwright can do in general. On the Browser route, what the package fixes is the case and its protections, not a list of widgets. A field type is never a reason to reject a browser case before it runs. A missing or unknown field type in the field map is a diagnostic to fix (`not_in_field_map`, `field_type_unknown`), never an invented type. For every planned case call `routes.assess(case, capabilities, fields)` (fields from the form: type, choices, appearance). It records the intended interaction, proposed route and mode, whether the packaged route supports it (`yes`, `no`, `unknown`), input conversions and local rejections, variants, what the route can establish and what it cannot, and a status: `proposed`, `unsupported`, `delivery_not_possible`, `needs_assessment` or `pending_setup`. Keep every requested case in the plan and report; an unsupported case is labelled unsupported and unattempted, never dropped and keep its selected route and driver.

What the packaged versions can and cannot do (from `routes.PACKAGED`):

| Interaction | Browser (model-directed) |
| --- | --- |
| Ordinary and boundary answers | The model enters the prepared value through whatever control the page shows. Any field type the model can identify, with no per-type entry rule |
| Number text in an integer or decimal field | Types the text and records what the page does with it. Typing is not delivery: whether SurveyCTO's server would refuse it is not established unless the request is captured |
| A choice value not offered | Cannot be entered. The model records what it inspected (`choice_missing`) and the case stops honestly (`stopped_unavailable_control`); the answer is reported as `choice_not_found`, not `not_reached` |
| Changing an answer already given, or going back | Ordinary navigation follows the page. Keep any change to a fixed test answer in the plan. |
| Note or label text as displayed | Records label text as drawn, with snapshots or screenshots the model saves at any step |
| Language switching, navigation controls | Use the observed controls within case scope |
| GPS / sensor | Use a tester-requested page location override and record how the value was entered. Otherwise skip optional GPS. For required GPS, [offer the tester the choice](browser-execution.md#fields-the-browser-cannot-fill). |
| Real media selection | Needs assessment: depends on the host tool's ability to attach a file. A field that takes only a live photo, signature or recording: [offer the choice](browser-execution.md#fields-the-browser-cannot-fill) |
| Field plug-ins | Inspect and operate the visible widget in the configured browser, with the bundle and form logic as preparation |
| Finish / Submit | Rehearsals stop before Finish. Explicitly authorized submissions are recorded as in [submission evidence](browser-exchange.md#record-one-authorized-submission). |

This table describes route capabilities, not a closed list of SurveyCTO features. For anything it does not cover, consult the SurveyCTO skill and the component notes, and inspect the visible controls within the approved case and document any gap.

Alternatives at one question (for example `4.5` and then `abc`) can be tried in one interview as described above. Split them into variants, each its own attempt, only when they need a different path through the form.

For every planned case, the underlying `routes.propose(case, capabilities)` gives the route and reason; with the case's interactions and the `capabilities` from `setup.py check`, and record the proposed route and reason in the plan. Defaults:

- Browser for: label and note text as displayed, widget input restrictions and end-screen text.
- Browser for changing an earlier answer, language switching and navigation, when the case specifies them.
- Type a barcode when the page offers a text field, and record camera scanning as untested. Observe the actual random draw. Record Collect-only behaviour as outside browser coverage.

When the requested route is not ready, `propose` returns `scope_revision_required` with `reason_type` `missing_setup` (and any possible revision) or `unsupported_interaction`. Never substitute a route silently: a different route establishes different things, so put the revision to the researcher.

Keep probe, rehearsal and submission modes explicit. Reaching the end screen is not evidence of a saved submission. A saved-value claim needs authorized submission evidence and matched read-back.

Retry allowances are stated exactly in the plan and count inside the phase totals.
`setup_handoff.py reserve` (or the route's own runner) reserves every attempt before it is dispatched, and its outcome is recorded afterwards.
On resume, the attempt record carries completed attempts forward, lists eligible work, keeps a possible save pending and stays within the approved totals. An unfinished rehearsal with no evidence of a save allows further authorized work.

An unfamiliar widget is a question to inspect and consult the SurveyCTO skill about.

Include the respondent’s applicable controls in `case.path_fields` for `routes.assess`. A plug-in on that path can make Browser the proposed route even when the test is about a later field or closing screen. Follow [browser execution](browser-execution.md#inspect-unfamiliar-controls-and-dependencies) to bind the attachment, observe the interaction and identify where to compare the saved value.
