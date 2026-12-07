# Model-directed browser cases

The Browser route is **model-directed**: inspect the page, enter prepared answers through its interface and note actions and observations. No field type needs a predefined action, handler, `enumerator` exception or new driver.

Keep the approved target, profile facts, fixed inputs, deliberate refusals and omissions, and endpoint. Answer through the visible form as the respondent would. For needed routine answers, read the inventory's constraint, relevance and choice filter, choose coherently and note why. Ordinary navigation stays within the case; an applicable early ending can be its endpoint.

## Inspect unfamiliar controls and dependencies

At intake, consult the SurveyCTO skill and inventory datasets, lookups, media and plug-ins. Keep full appearances in the field map. `routes.plugin_dependencies(fields)` lists custom bundles, including those following search tokens. Resolve `custom-<name>` against the supplied `<name>.fieldplugin.zip`. Read its manifest, template and script as needed, without running them, for supported types and behavior. Resolve appearance parameters against choices, lookups and form logic. Identify the visible input, received answer code or text, and metadata used by calculations such as `plug-in-metadata()`. Record the expected saved field or indexed path, distinguishing inspected facts from uncertainty.

Add filenames and hashes to the attachment/deployment plan and record dataset dependencies through normal setup. Name missing files and affected checks; continue independent approved paths. When needed, verify an existing deployment's attachments through the approved route.

Plan the respondent’s applicable path, including controls before later questions or closing screens. Pass fields in `case.path_fields` and appearances in the field map to `routes.assess`. Inspect and operate controls in the tester’s configured browser within scope. Read options, distinguish labels from stored codes and check the page response. Note inaccessible interactions and continue independent cases.

Keep display, interaction, page response and saved values separate. Record literal text entered in secondary boxes; compare calculated storage fields. Inspect the authorized export or filtered read-back and match rows independently to cases. Name omitted or unavailable values and unresolved claims. Use the evidence stages the researcher’s question needs. Skipping a widget option establishes only that baseline; persistence needs an entered value and an attributable saved record.

When testing order, consult the SurveyCTO skill about shuffling choices, questions or groups. Record the visible sequence or an attributable screenshot/trace, its case, field/group, repeat instance and visit, and whether it was complete. Configuration alone leaves displayed order unobserved. One sequence establishes only that respondent’s view. Routine cases need no order capture.

Preserve a refusal’s message and input, question or stage. Establish its cause from the form, filters, rules or authorized diagnostics; otherwise leave it open and label suggested causes as hypotheses.

## Prepare the brief (offline)

Each browser case gets one brief, built straight from `cases/case-inputs.csv`, whose header starts with `case_id,field_path,value,relevance`. No YAML, probe folder or job file sits in between. The order is: check the case inputs, reserve, check the bound brief, start.

1. **Check the case inputs** offline: `"<runtime python>" "<skill>/scripts/check_inputs.py" cases/case-inputs.csv`.
2. **Reserve** the case once the plan is approved. `setup_handoff.py reserve ... --case P1 --out browser/P1/brief.json` ([shared setup handoff](setup-handoff.md#use-the-receipt)) records the attempt and writes the brief bound to it, with the attempt ID and the bound target.
3. **Check the bound brief**: `"<runtime python>" "<skill>/scripts/browser_session.py" check-brief browser/P1/brief.json`. An invalid brief exits unsuccessfully and names the affected property or array index.
4. **Start** the case as in [Run one case](#run-one-case-after-authorization).

For an offline rehearsal with no reservation, the same brief can be built on its own; `--attempt` then takes a label of your choice, since nothing was reserved:

`"<runtime python>" "<skill>/scripts/browser_session.py" brief-from-csv --case-inputs cases/case-inputs.csv --workbook FORM.xlsx --case P1 --attempt P1-rehearsal --url <form URL> --origin live --out browser/P1/brief.json`

`--workbook` lets the brief name enumerator fields and notes shown only after finalization. Without it, an empty list of such notes can mean the workbook has none or that it was not read. If row 1 of the survey sheet lacks a `type` or `name` heading, the brief's `finalization_note_inventory` says `not_read`: read that as unknown, not as no closing notes. An approved `further-edit` that adds the heading, then a rebuilt brief, gives a normal inventory. Optional columns in `case-inputs.csv`: `instance` (repeat instance, required whenever a field is prepared for more than one instance), `intent` (`answer`, `intended_refusal`, `deliberate_blank` or `untouched_default`), `label` (label hint) and `order`. Put the bound target (`server`, `form_id`, observed deployed `version`) in the brief's `target`. Use `relevance: routine` for a prepared routine value that may vary. Use `allowed_navigation` to specify a test that changes a fixed answer, including a further value tried at the same question.

For planned changes to fixed answers, use a JSON array of objects. Each needs an `action` and a prepared
`field` path. Use `instance` where the same field occurs in multiple repeat members. An authorized
`change_answer` also needs the exact `new_value`. A `back` step returns to a specified field.

```json
[
  {"action": "back", "field": "roster/age", "instance": "2"},
  {"action": "change_answer", "field": "roster/age", "instance": "2", "new_value": "8"}
]
```

Ordinary navigation needs no list; the list itself is passed to `reserve` with `--navigation NAVIGATION.json`.

Expectations do **not** go in the brief. Keep the study expectation, the inferred expectation and the coded prediction in the case ledger (`expectations_ref` points there), so the observation is noted before it is compared.

## Run one case (after authorization)

For browser-assisted and user-prepared setup, use the tester’s configured browser and the [shared setup receipt and journal](setup-routes.md).

Your own notes are the record of an interview. Fill in the form, of any length, without stopping to run a command for each answer. When the interview ends, write a short summary of that case in your own words, in a file inside the run such as `notes/P1.md`: which case, and whether it was a rehearsal or a save; how far it got; anything the form refused, with the message; anything entered differently from the plan, and why; what the closing screen showed; and how the interview was discarded. The report is written from these summaries. Attach the summary to the reserved attempt with `setup_handoff.py record REQUEST --current CURRENT --run RUN --ledger RUN/attempts.jsonl --case P1 --outcome end_reached --summary notes/P1.md --discard start_over_used` (`--current` can be left out on a tester-supplied link; the other outcome words are `refusal_observed`, `stopped_unavailable_control` and `form_not_reached`; `record` also works after `close`). A rehearsal therefore needs two commands: `reserve` before it and `record` after it.

The commands around a save stay: `reserve` with `--mode submission`, `browser_exchange.py begin` before the press, `observe` with what the page showed, and at the end of the phase `phase-export` and `close` ([submission workflow](browser-exchange.md)). A save writes a record to the tester's server and cannot be undone. The intent recorded before the press is a stored marker, so a session that is interrupted cannot press Save twice. That is at most five commands per saved case, whatever the length of the form.

1. **Verify target and scope.** Validate and reserve through the shared setup handoff before starting the case.

2. **Inspect the page** with the available browser tools. The commands `snapshot`, `ax`, `focus` and `press` below belong to the optional packaged browser. With a Python-only install, use the equivalent inspection, focus and keyboard tools in your configured browser. When using the packaged browser:
   - `snapshot` lists headings, labels, legends and controls in the page, its open shadow roots and its same-origin frames (refs like `f1.3`). Each control carries its state (`checked`, `aria-checked`, `aria-selected`, `focused`) and, inside a question group, the group's label and `group_ref`. Embedded frames from other origins are listed under `frames_not_read`, and a custom element whose contents the page cannot read is flagged with a `note`.
   - `ax` reads the accessibility tree of the page and every embedded frame, including content the page DOM cannot reach. Its ids (`x1:42`) work with `focus --ax`.
   - A screenshot shows what the person filling the form would see. If a question in the screenshot is missing from the snapshot, use `ax`, or the keyboard with screenshots to confirm focus.

3. **Identify the question and the answer**: the field, its label, and for repeats the instance (for example "Member 2 of 3"). Same-label questions in different questions or instances are told apart by their group or instance, never by label alone.

4. **Consult SurveyCTO guidance when the interaction is unfamiliar** (for example an enumerator list, a likert scale, a date-time picker or a field plug-in). Invoke the SurveyCTO skill by name and use its references, then the official documentation, and keep the consultation in the [knowledge log](knowledge.md).

5. **Enter the prepared value through the interface**: click, type, choose, use the keyboard, or use the widget the page offers. On every host, prefer controls found by their label or element reference over positions on the screen. When the planned answer replaces what a box already holds, inspect the box, replace the whole value (select all, then type) and read it back. With the packaged tool, target by `--ref`, by exact `--text`, or by `--role` and exact `--name`, adding `--within <group_ref>` when the same label appears in more than one question. A target that matches more than one element is refused (`element_ambiguous`): inspect again rather than guess. A click on a radio, checkbox, option or tab is reported as `selection_confirmed`; if the control does not show the selection, the tool returns `selection_not_confirmed` and the value has not been entered. For a control reached only through `ax`, use `focus --ax <id>`, then `press` (Space, Enter or arrows), then confirm the state with `ax` or a screenshot. Keep the prepared and actually entered values when they differ. A coherent routine answer may vary; a fixed fact, deliberate refusal, blank or default may not.

6. **Observe the effect** before moving on: a message, the next question, a value that was cleared or changed. After the page changes (a new screen, a message, an opened list), look at it again before acting on it; never batch actions past a page change.

7. Continue until the brief's endpoint or a genuine stop, then write the case summary.
Resolve writes through the shared setup journal.
Report restoration separately from the case result.

Some things met in real web form runs, as examples to watch for; the SurveyCTO skill describes how web forms behave. After Next, the next question's box can appear a moment later, and a search list may not open on the first click, so look for the box or open list before typing and read the displayed choice before moving on. In a signed-in web form the final control may read "Save Form and Exit" with a "Mark as finalized" box: a save with the box ticked is the submission, and thank-you notes appear only after it. A time picker may not respond until the page has finished loading. The review list can show time answers shifted by the computer's UTC offset although the saved values are right, so read a time back on its question screen and in the export. After a validation message, the options move down the page. If a page changes the clipboard during clicks (seen on one host; others may not), tell the tester once, briefly, and never paste a clipboard value you have not checked.

### The rules, with examples

- **Age 18 refused is a result.** Note the refusal and its message. Changing it to 19 would hide the planned boundary result. When the plan also tries an accepted value at the same question, that value is a planned `change_answer` in the brief; note what the form did with each value.

- **A deliberate blank stays blank.** Leave it and press the form's own Next. Note a refusal message if shown, or what changed on screen if the form advances.

- **Enumerators and other lists with an "Add new" option.** Select an existing entry from the list, or type an existing ID, and check the identity the page then displays before continuing. Use the supporting enumerator file when two people share a name. Controls such as "Add new enumerator" create or change data: leave them untouched unless the brief authorizes them, and if keyboard focus passes over one, do not activate it.

- **Navigate and inspect.** Use ordinary page controls as needed. Use the form's own "Go to" list only where the answers it skips do not matter to what follows, and mark the screens skipped as not exercised. For a multiline note, read it as displayed, save the visible wording or formatting if it is under test, and inspect the adjacent or following controls. Match a question through its context, repeat instance and visible cues.

- **Finish / Submit.** For a rehearsal, stop before the final control and note that Finish was not pressed. For an authorized Browser submission,
  identify the actual final control on the fresh snapshot and use the
  [submission evidence workflow](browser-exchange.md) before activating it.
  Use the ordinary browser action once and inspect the result.
  If recording the evidence fails, correct the local record from what you observed. Do not
  repeat the browser action to satisfy a tool: a second press could save a second record.

- **Ambiguous or unavailable control.** If you cannot tell which control carries the answer, stop honestly and note the question and why. If the question is on screen but the prepared choice is not among its options, note what you inspected: the question as shown, the options seen, and whether you read every option (snapshot or `ax`, scrolled to the end) or only part of them. The case then ends as `stopped_unavailable_control`. If you tried to enter the prepared value and the page did not confirm it, note what you saw. These are case results, not infrastructure failures, and not form defects until compared with the expectation. Never substitute a different answer or an offered alternative: the case would then test something other than what was planned.

- **Interrupted context.** Keep what you noted so far.
Check the attempt ledger and reacquire the existing context if it is recoverable.
Inspect the current form and repeat before acting.
If recovery is impossible, note it as a tool failure and carry the surviving observations forward.
Continue independent eligible cases.
If a save may have occurred, reconcile the submissions view or scoped evidence first.
Do not repeat it: a repeated save cannot be undone.

- **Secrets.** Never copy credentials, cookies, tokens or session values into notes or evidence. Describe them instead.

### Keep the five kinds of statement apart

1. **Study expectation** (documented, or inferred from wording), from the ledger, never from the page.
2. **Coded prediction** from the form's rules.
3. **Browser observation**, from the case summary and any evidence files.
4. **Independently checked**: anything confirmed by a second source, such as a matched export or an independent screen record.
5. **Saved data**: only from attributable submitted records, through a returned key or independently distinguishing evidence.

## Keep the execution record as you work

The journal's `reserve` writes each attempt to `attempts.jsonl` before it is dispatched; on resume it carries completed attempts forward, never repeats them, and keeps a possible save pending. Resume authorized work after an unfinished rehearsal when nothing shows a save.
Use the [setup journal](setup-handoff.md) to distinguish setup, authenticated checks, interviews, submissions and readback.
Record failed setup checks, but report expected first-install states (not configured, runtime missing, group pending) as setup states, not failures.
Apply retry allowances to their authorized routes only.

Keep the accounting terms apart: a **case** is a planned test with its expectation; an **attempt** is one execution of it or a variant, including a failed start; an attempt may or may not open a server **interview session** (a locally rejected value may still have an opened interview, and a warm-up continuation belongs to its opening).
Reaching an end screen is not a **submission**; a discard request or Start over is not a confirmed **disposition**. When the records cannot settle a count, report the known count and the uncertainty. If authentication fails during an already-started case, retain that attempt and classify the failure as authentication. If a planned case attempt reaches only login, record it as `form_not_reached`, with the form observation still unavailable. Link a shared observation to the attempts that produced it without adding another attempt. Leave unattempted work explicit.

Case summaries record prepared and actual inputs, adaptations and reasons, endpoints, save outcomes and uncertainty, and supporting evidence.
Record substitutions such as tracing names and the assertions they change. Keep the assistance history (configuration and access decisions, help received, local script fixes, manual intervention) with `assistance.py` as it occurs, and keep failed and stopped attempts in the history.

When a case stops, establish where, whether a write was possible, and explanations consistent with evidence. Unclear or dismissed replies leave decisions open. Within scope, choose the least costly observation that distinguishes explanations. For a generic final refusal, inspect that interview’s validation summary (such as **Validate form**) if available. Record the exact field, message, attempt and observer; compare workbook expressions and inputs. Keep an unexplained cause unresolved. Check an alternative before proposing repairs; confirm a suspected cause with one case before spending more: one household-survey test had nine refusals on a guessed cause. In corrected copies or reruns, retain the original finding/run, authorized change and revised evidence. Continue independent approved work once access returns and possible writes are isolated. Retries, writes and form changes must fit the agreed scope.

## Browser hosts and tools

Use the tester’s configured browser, with its navigation, file tools and ways of capturing evidence.
Protect the credential entry and reuse the signed-in context.
When a specific capability is missing, choose another [supported route](#when-a-browser-route-fails) that preserves the case and sign-in protections, and record which one handled the task. Never write or run a script to drive a browser.
If the site requires the tester to sign in again, requires a decision beyond scope, or no authorized tool can recover the needed context, say exactly what input is needed.

Inspect the current page.
If it offers an identifiable prior rehearsal, resume that case or discard the rehearsal only when its identity, no-save status and the approved scope support that action.
Reconcile any possible save before repeating a write.
Keep the restoration read-back and continue independently eligible cases.

Local evidence from the invented lab (`origin: invented`) is **simulated**.
It shows that the workflow and its protections operate.
It does not establish SurveyCTO browser compatibility.

The earlier scripted driver and its field-type planner are not part of v0.4.5 (they remain only in the preserved v0.4.4 release).

Generate the report and handover below the writable run directory. For example,
`handover.py start-here --run run --report run/report.md --case-inputs inputs/case-inputs.csv`
puts its rendered case table and start pages inside `run`. The original input can be read-only.

Build the brief with the workbook or a field map that includes appearances, and read where the interview stopped before interpreting notes shown only after finalization. On "Is this you?", confirm only a matching prepared enumerator;
otherwise choose No, select the prepared identity, then check the displayed identity again.

At the first interview, note whether the link asked for sign-in and whether the Options menu offers Start over. If this first authorised opening is refused for access (for example "Access denied"), say so and ask the tester to check which account the browser is signed in to and whether that account's team can open the form. Clear responses applies to the current page. If Start over is missing, ask the tester once:

> Start over is not offered on this form. In the form's web settings, 'allow start over' can be on, on for logged-in users only, or off. Can you switch it on for this test? (If the link opens without sign-in, it needs to be fully on.) Otherwise I will run the cases that are submitted first and leave the rehearsals that stop part-way until the end.

On a tester-supplied link, leave this console change to the tester and mention in the plan that they may want to restore the setting afterwards. If a draft resumes, say so once, clear the previous answers on every page before entering the next case (Start over where offered, otherwise Clear responses on each page in turn, including groups and repeats reached by the earlier answers), and report that record’s start time and duration as invalid.

When Start over, a language switch, a removed repeat or an observed clearing resets a field, note that event first. Re-enter its planned value if the control requires it again. If a required question appears where a blank was unspecified or the plan predicted it would be hidden, enter a coherent routine answer and note the reason, preserving the original prediction. In a submission case, note the save action and the visible outcome separately. Start over and the in-page discard confirmation do not verify removal on the server.

In this edition, use the configured browser or the packaged browser host and the private reserved brief. For a barcode prompt, type the approved value if the page presents a text field. Note random draws as observed. For GPS, photo, audio, signature or sensors inspect the actual control; the host upload operation can attach a supplied local file. A tester-requested page-level helper, including a location override in this approved browser, is allowed. If the control still cannot be filled, note what was shown. Continue past an optional field. If it is required, use [fields the browser cannot fill](#fields-the-browser-cannot-fill).

Observed 1 Dec 2026 in the supplied probe, on web forms 2.86.0 with the packaged browser host in an anonymous access window:

| Control | Supported on that host/page | Limit |
|---|---|---|
| Multi-line text | Two lines read back with a line break; Enter added a line without advancing | This control only |
| Field-list label and `list-nolabel` rows | Header had no radio buttons; Good for Soil and Fair for Water showed selected | Saved values untested |
| Enumerator by roster name | Bwalya Sample showed selected | The stored code was not read |
| Image file | Upload to the file input showed a PNG thumbnail | Opening a chooser from "Select image" was not established |
| Audio recording | No recording control was offered, only file selection | Recording unavailable on this page; microphone capture was not tested |

Nothing was submitted. Camera capture and audio-file upload were not tested. These observations concern that host and page, not every browser.

A rehearsal never presses any control that saves a form, including Save Form and Exit. On a redirect immediately after an approved save, record privately only the destination host; read and do nothing on the new site, which is outside the approved target. If the form's closing note specifies that redirect, classify it as reported success and reconcile the stored record later. Otherwise the save is uncertain.

For the optional packaged browser use the packaged host with the approved browser brief; its `tabs` output can name a redirect destination without reading its contents. The host defaults to an hour and accepts a planned lifetime up to 24 hours.

## When a browser route fails

Offer only these, and only those usable on this computer:

- another supported route: a browser already connected to the assistant, or the packaged window;
- entry by hand, with the [entry sheet](#cases-the-tester-enters);
- [finishing without the browser](reporting.md#finish-a-profile-test-without-the-browser);
- pausing, with the plan and cases kept.

Never offer, write or run a browser-driving script, and never offer any other substitute for a packaged component, even if the tester suggests it or a driver library is installed. Word the choices by the [option rule](../SKILL.md#inputs-and-wording). For example:

- **Finish without the web form**: The assistant writes the report from the plan and the form's rules, with every finding marked as not tested in the web form. You then give your feedback and prepare the return pack as normal.
- **Enter the cases by hand, if the form opens in another browser**: If your own browser can open the form, you enter them in it from an entry sheet. Nothing so far shows that it can, so try the form's link there first. You tell the assistant what the screen showed.
- **Pause**: Everything is kept in the run folder. You continue later, and you can give your feedback and prepare a return pack now.

### The stop message

Every stop in the browser stage ends with one message and a choice for the tester. That covers a browser that is not there, a link that the check before opening does not accept, a form that cannot be opened or does not load, a sign-in that is not completed, a packaged window that will not start, and a browser that stops responding part-way through the cases.

1. If a case was open, record its attempt first (as never begun when nothing was opened), so that the count is right.
2. Run `run_record.py stop --run RUN --cause CAUSE --route ROUTE --usable ...`, with `--detail "..."` for the technical detail and `--assistant` for the name the tester knows you by if it was not given at readiness. `--cause` is `no_browser`, `network_refused`, `link_not_accepted`, `form_did_not_load`, `sign_in_not_completed`, `window_did_not_start`, `browser_stopped_responding` or `other`. `--route` is the route that stopped. `--usable` names only the other routes that can really be used here now.
3. Give the tester the message it prints, in its words or plainer ones. It has three parts, in this order: what happened, and whether anything was entered or submitted; what is not affected (the plan, the profiles and the prepared cases are kept, and the test can still be completed); and the ways forward, as choices. Keep status codes, addresses, proxy and allowed-list words, tool names and internal names out of the chat. They are in the record, and the message points to it in one line.
4. Offer the choices it lists and no others, with the host's own way of offering choices when it has one. Finishing without the web form is always among them once a plan exists. Then wait. A stop is never the last word in the chat, and you never choose for the tester.
5. When they answer, run `run_record.py choice --run RUN KEY` and follow its `next`.

When some cases were already entered or submitted, the message says how many. Their results are kept, the choices apply to the remaining cases only (with none left, only finish and pause), and no stop ever leads to entering or submitting a case again. A possible save is reconciled first, as always. The commands keep the stop, its cause, the choices offered and the choice made in `browser-stage-stops.jsonl`, the attempt record of the stop beside `attempts.jsonl`. The run details and the return pack take them from there.

### One refusal is enough

When the network, a proxy or a list of allowed sites refuses the form's server, stop the browser stage at once with `--cause network_refused`. Do not try the same address from anywhere else: not from a shell, not with another tool, not from another environment or the tester's computer. Do not look for a way around the block. The plan's retry allowance does not cover a refusal by the network. Another supported route is a choice for the tester to make, never something to try on your own.

Try again only when the tester asks, and only after `run_record.py retry --run RUN --route ROUTE` answers `allowed_once`: that is once for each route. Never tell the tester to change network or allowed-site settings as a step in the run. The message already says, in one sentence, that this is set by the application or their organisation. Record it as a setup stop, never as a form finding.

## Fields the browser cannot fill

When a case reaches a required field that this browser cannot fill (a photo that must be taken live, a location, a signature, a recording or anything similar), tell the tester which question it is and what the page showed, and offer the choice. Find out first what this host offers for acting in the tester's own browser; offer Chrome only when it offers something, and do not install or prescribe a driver for it. Word the options by the [option rule](../SKILL.md), for example:

- **Continue in Chrome**: The assistant opens the form in your own Chrome and enters the answers. You allow camera or location when Chrome asks, and take the photo or sign if the page needs a person. The assistant asks before opening it.
- **Enter this case by hand**: The assistant gives you an entry sheet with every value. You enter the case in any browser, up to the point its sheet says.
- **Leave this question untested**: The assistant records the case as stopped there and goes on with the others.

The choice moves the same approved case to another way of entering it. It adds no case and no save. Check what a partly entered interview would leave behind, and begin the case again cleanly. The choices here and the [supported routes](#when-a-browser-route-fails) are the only ones. If neither way is possible, or the tester prefers it, record the question as not fillable and finish the case as a browser coverage limit, naming the question. A missing device capability is never a form finding.

## Cases the tester enters

Before the tester starts, give an entry sheet for that case, in the chat and saved in the run folder (for example `notes/P1-entry-sheet.md`). List the questions in form order, each with the question as shown and the exact value to type or select. Mark every value a later case depends on (for example `0711000001` **must match, P2 uses it**), and say in one sentence why those must match (“P2 checks whether the form notices the same phone number, so it only tests that if the number is typed exactly as marked”). Say which questions to leave blank. A photo, signature or recording can be any sample only where its content does not matter to the case; otherwise say what it must show. End every sheet with that case's approved action: a rehearsal says to stop before Save and tell you where they stopped; an approved submission says to stop on the last page, tell you, and press Save once when you answer.

Reserve the case before the tester starts. For a save, wait until they say only Save is left, then run `browser_exchange.py begin` with `"entered_by": "tester", "at_save": true` and tell them to press Save once (use `assistant_and_tester` in each of these commands when the assistant entered part of it). When they answer, record what they saw with `observe`, then the case with `setup_handoff.py record ... --entered-by tester`. Say in the report's profile that the tester entered it.

If they have already saved, do not run `begin`: run `observe` with `"entered_by": "tester"`.

However soon they answer, when they were ready and when they replied do not say which row is theirs. `phase-export` lists the candidate rows and leaves the case open as `save_moment_not_established`. (Where the assistant pressed Save itself, pass `"saved_by": "assistant"` to `begin`; that save can be matched by time.) Ask which record is theirs, by its key or by something noted apart from the answers, such as the save time they read in the submissions view, and pass the key with their statement as [`tester_bindings`](browser-exchange.md#end-of-phase-export). A lone row, or one that resembles the planned answers, is not evidence, and a save time counts only when the tester observed it apart from this export and it fits one row. If a case was matched by time before the tester's part was known, `record --attempt ID --entered-by ...` reopens it; the earlier match stays in the history. Until then P1 stays unresolved: hold the cases that depend on it and go on with the others.

Read the saved record back by the existing route (the tester's CSV, the console export or the edition's read-back; [one export partway through the phase](browser-exchange.md#end-of-phase-export) is fine) and compare it with the prepared values before any dependent case runs. Tell the tester about each difference in a marked value. Then:

- Use the saved values in the dependent case when its situation stays intact. Keep the original prepared values and note the adjustment, the saved value and the reason in that case's inputs and summary.
- Otherwise offer the tester to enter the case again. That is another save on their server, so it needs their approval as a revision of the plan and its own case ID.

If the record cannot be read back, hold the dependent case or report that its situation was not established. Never run the dependent case as though the values matched.

A case the tester only rehearses leaves no record: mark what they report as the tester's observation.

## Optional step recorder

`browser_session.py start/step/finish` keeps a step-by-step record of one case. Nothing later in the workflow needs it.
It may be worth using when the tester asks for step-by-step evidence of a particular case, or when a case turns on exactly how one control behaved.

- `browser_session.py start --brief ... --session browser/P1/<attempt>/` opens the record (owner-only folder). Use `step --help` for the action names and options. For verbatim text, `step` accepts `--observation-file FILE` or `--note-file FILE`; give `-` to read UTF-8 from standard input.

- The recorder protects fixed test values and repeat identity. Give the field as the brief gives it; an on-screen label such as "Member 2" given with `--instance` is kept as `instance_label` and never replaces the index. Record `--reached-by snapshot|ax|screenshot|keyboard` and `--entered-by pointer|keyboard|form_input|script|tester` where the method matters to a claim.

- A step written after the action takes `--retrospective` and cites the surviving evidence; `--corrects N` appends a correction to an earlier step. Recording times are not measured action times. Never repeat a browser action just to fix a record.

- Record an end screen with `observe --at-form-end`. A mid-form endpoint finishes as `stopped_at_endpoint`. Start over or a discard confirmation after `finish` goes in with `browser_session.py disposition --session DIR --action start_over`.

- `finish --outcome ...` writes `result.json`, which gives each prepared answer one status (`entered`, `rejected`, `left_blank`, `default_untouched`, `choice_not_found`, `outcome_uncertain`, `not_reached`, `not_observed`, `observed_only` or `identity_unresolved`) and a `choice_check` saying whether the inspection was `complete`, `incomplete` or `not_recorded`. Only a complete inspection sets `absence_established`; otherwise the choice may exist where it was not read, and the report must say so. Report these as recorded observations, not as independent checks. If `unresolved_entries` is not empty, report each one with its diagnostic; never edit the step record or the result.

- Attach it with `setup_handoff.py record ... --session SESSION`.
