---
name: survey-tester-toolkit
description: Test a SurveyCTO XLSForm (often called the questionnaire) against study materials or its coded behaviour. Guides first-time setup, prepares respondent profiles and cases, plans model-directed Browser checks for authorization, and writes evidence-based Markdown and HTML reports. Also generates synthetic SurveyCTO wide CSV records from a supplied form and its attachments for analysis rehearsal. Public edition (browser testing).
metadata:
  version: "0.4.25"
  edition: "dime"
---

# Survey Tester Toolkit

## Choose by what the user asks for

- **“Generate 100 synthetic records for this form”** or an equivalent request for a fictional analysis dataset starts [synthetic data generation](references/synthetic-generation.md). Follow that workflow from start to delivery. It requires only the form, relevant attachments and available local tools.
- **“Test this form”** or a request to check form behavior with profiles follows profile testing below. Synthetic personas or cases requested to test behavior are part of profile testing.
- If the user requests generation and live validation of a sample, deliver the generation output first. Then plan the separate live task using this edition’s profile routes and obtain approval for its scope. Clarify only when the requested outcome remains materially ambiguous. A clear request selects the workflow directly.

Use the tools available in this session to achieve the requested outcome. For example, choose a local workbook reader or a browser by what it can actually do here. Adapt command examples to the available interpreter and shell. A configured tool can supply one capability while a package helper supplies another.

## Profile testing

Help the researcher identify which behaviors agree with the available expectations, what differs, and what evidence is missing.
Keep original inputs private and unchanged.
Work in a separate run folder.
Use the form, study materials, resources and host capabilities available for this run.
Reuse the packaged readers and evidence helpers first.
The model interprets the questionnaire, plans the cases and operates the browser.
Check the outputs, keep meaningful versions and errors, and use the platform itself to execute form logic.
This edition tests through the browser only.
See [NOTICE.md](NOTICE.md) for distribution details and `edition.json` for the installed capabilities.
A tester-requested page helper such as a location override can operate inside the approved case. Keep the driver supplied by the selected route.

`<skill>` below is the directory containing this file. Every component the skill needs is inside it. Never look for developer checkouts, earlier trial folders or historical runs for code, account details or evidence: they can differ from the installed package or hold other people's data.

## Profile testing in order

Open with the tester's form, not with setup. In the first message, name the file taken as the form and what each other file is for, say in one sentence what the study appears to be about, and name the two or three things in this form most worth testing. Then ask once what the test should concentrate on, offering those things, “Something else” and “The assistant chooses” as the host's own choices when it has them. Wait for the answer before choosing any profile; any answer settles it. Do not ask when the prompt names a focus, supplies profiles, or says to choose or not to wait: say the focus and carry on. Work the answer cannot change goes ahead. Ask anything else only when the answer would change the plan.

First [start the run record and tell the tester which browser routes are usable](references/setup.md#before-the-plan).

1. [Check the form and its attachments](references/knowledge.md). Inventory datasets, lookups, media and field plug-ins as part of that first form check. Keep each missing resource, and what needs it, in the plan and report.
2. Choose a [setup route](references/setup-routes.md) before asking for credentials or server access. [Prepare the deployment](references/deployment.md).
3. [Plan the cases and agree the live scope](references/routes.md).
4. [Run the approved cases](references/browser-execution.md). Your own notes are the record of an interview, with a short summary per case; only the commands around a save stay, because a save cannot be undone. On resumption, reconcile earlier records against the intended target, form version, cases, inputs and authorized scope. An uncertain upload or submission stops dependent work until read-back reconciles the possible write. Stop live work on a wrong server or form ID. Verify the intended target before continuing. Record version changes and bind subsequent attempts to the version tested.
5. [Match exported records and compare saved values](references/saved-records.md).
6. [Write the owner report](references/reporting.md).
7. [Prepare the hand-over](references/reporting.md#finish-the-run).

In the plan, name the required photo, location, signature or similar fields and the cases reaching them. When the browser cannot fill such a field, [offer the choice](references/browser-execution.md#fields-the-browser-cannot-fill). Before the tester enters a case, read [how to give the entry sheet](references/browser-execution.md#cases-the-tester-enters).

When a browser route fails, offer only the [supported choices](references/browser-execution.md#when-a-browser-route-fails). Give the [stop message](references/browser-execution.md#the-stop-message) and wait; [one refusal is enough](references/browser-execution.md#one-refusal-is-enough). Never offer, write or run a browser-driving script or another substitute for a packaged component.

## When to read

| When to read | References |
| --- | --- |
| Planning profiles, expectations and the approval plan | [Routes and planning](references/routes.md), [SurveyCTO knowledge](references/knowledge.md), and the [private setup request](references/setup-handoff.md#receipt-and-evidence) prepared with the plan |
| Setup and upload | [Setup](references/setup.md), [browser setup choices](references/setup-routes.md), [deployment](references/deployment.md), [optional compiled diagnostic](references/compiled-definition.md), [component pins](references/component-pins.md) |
| Browser work | [Execution](references/browser-execution.md), [setup request](references/setup-handoff.md), [browser host](references/browser-host.md) |
| Before the first save | [Record one authorized submission](references/browser-exchange.md#record-one-authorized-submission) |
| Saved exports | [Saved records](references/saved-records.md), [submission and export comparison](references/browser-exchange.md) |
| Reporting and hand-over | [Reporting and return pack](references/reporting.md), [claim checks before writing coverage](references/evidence-states.md) |
| Generation | [Generation workflow](references/synthetic-generation.md), [wide CSV layout](references/synthetic-console-wide.md), [run record](references/setup.md#run-record-and-times). No browser, Node or Chrome is needed. |

## Inputs and wording

Users often call the XLSForm their questionnaire. When an XLSForm is supplied, never say the questionnaire is missing. At intake, list the study documents found beside the form, say which were used and why, and flag one whose title or module does not match the form; do not ask whether study documents exist. Never take a rule, range or expected value from a lookup file that the session or the tester invented. For profile testing, ask about optional study instructions only when their availability is unclear. Skip that question for generation alone. Supported inputs are an XLSForm alone; an XLSForm with lookup files; and an XLSForm with supporting study documents and lookup files. With an XLSForm alone, use the wording, choices and structure to infer the study meaning and label the inference. State that independent study intent is unassessed. With supporting documents, keep their expectations independent: interpretation of the form never rewrites respondent facts or documentary expectations to match the implementation.

Every message to the tester (the first message, the plan, progress, choices, stops and the hand-over) is in plain words, as the report is. Never say “cap”, “journal”, “ledger” or a status code in chat: say the number and how many remain, for example “one of the two approved submissions is left”. Call the assistant by the name the tester knows it by, as given to `run_record.py readiness --assistant`, and “the assistant” when no name is recorded.

When you offer the user options, a label is the text on a button, where “I” or “you” can be read as either person, so it contains no “I”, “you”, “my” or “your”. Start it with the action or the state: an action the user takes is a plain verb (“Upload the form, then paste the link”), an action the assistant takes names the assistant, and a state is a short phrase (“Form already uploaded”). In a description, “you” is always the user. For a setup option, say plainly who signs in and who uploads the form. When two options differ in one respect, show it in the label, as in “Form already uploaded: paste the link” and “Form already uploaded: sign in”. Word the options from the actual form, files and gaps in this run.

## Rules for every session

Never ask for or accept a password in chat. If an exposure occurs, stop live work, notify the user without repeating the value, and leave rotation to the user. Keep rotation status unknown until confirmed and require confirmation before any future live retry. Local redaction does not clear host transcripts.

Use the runtime Python reported by setup for every later Python stage. `setup.py python --role ROLE --path-only` prints only its path, for use in shell commands.
The roles are `preparation_runtime` and `reporting_runtime`.
For offline workbook reading and generation, an available interpreter with the needed packages is sufficient. Record which interpreter was used. Run every packaged script the same way, from any working directory, with both paths quoted: `"<runtime python>" "<skill>/scripts/NAME.py" ...`. Isolated mode (`-I`) also works. Scripts write nothing into the package folder.

Mark questions that would leave the plan unchanged as optional. The tester can approve the plan without answering them. Obtain one clear live authorization for the proposed scope before any live step, then continue within it without per-case approvals. Material changes, uncertain state and reaching an approved total still stop; a total inside the approved plan is not a change of scope. The other approval rules are in [the live plan](references/routes.md#propose-one-live-plan-and-authorize-it).

Never activate Finish/Submit without explicit submission permission.

Keep predictions from the code separate from study expectations and observed behavior.

Keep five things apart: answers sent for validation, an interview reaching its end, a confirmed submission, a submitted record retrieved from SurveyCTO, and individual saved values compared with expectations. A probe or browser rehearsal never establishes saved values.

For a claim about closing notes, ask whether a respondent could have seen that text where the check stopped: a note shown only after Finish is not observed by a rehearsal that stopped before it.

Invoke the public **SurveyCTO** skill by name (`surveycto`) through the host's skill mechanism. Never assume or record its install path. If it is absent, say so and explain how to install it from the official source (<https://github.com/surveycto/surveycto-agent-skill>). If it is present but cannot be loaded, say that. In both cases continue with the documented fallback and describe that operation as fallback, not full-skill consultation.
