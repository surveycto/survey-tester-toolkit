# Plan, deploy and accept a deployment

Read the user request and target configuration before choosing a route. A source workbook ID is local metadata. A proposed new test ID is a distinct name whose availability is unverified in offline work. An existing deployment is an explicit target whose identity is verified by authorized read-back. Preserve all three labels in preparation and evidence. Honor an explicit new request, including one in the supplied configuration. Ask one question if new versus existing is materially ambiguous. Never infer an existing deployment from the workbook ID or prior activity.

## Choose and prepare the deployment

Read the request and selected setup route first.
Use the [setup guide](setup-routes.md) and its ownership and evidence rules.
Distinguish the **source workbook ID**, the **proposed new test ID** and an **explicit existing target requiring live binding verification**.
A workbook ID is evidence only about the source file.
Honor explicit new deployment requests.
Ask one concise question if the choice is material and ambiguous.
For a new deployment propose a distinct ID under the agreed naming convention and label its availability unverified.
Follow deployment preparation and acceptance to preserve the inputs, produce and check the copy, record the prepared version and its source, and plan a no-overwrite, single-upload and read-back route through the approved console workflow.
Deployment is accepted by **identity and version** (`scripts/deployment_identity.py`): intended server, group and form ID, the prepared copy's version, and the form ID and version read back from the deployed form.
A change of target or a possible upload with no known outcome requires reconciliation. Record a version change on the same target and continue the remaining approved cases.

A known, stable version difference found before testing is a recorded warning.
Continue within the authorized scope, bind every attempt to the observed deployed version, and report "Prepared version X; tested deployed version Y." Do not require workbook-to-compiled-XML equivalence or remote byte equality.
The definition comparison (`verify_definition.py`) is an optional diagnostic only.
Before uploading the exact copy, run `deployment_identity.py check-prepared-version`; use the [setup journal](setup-handoff.md) for upload intent and read-back, and `deployment.py further-edit` for an approved correction receipt.
Dataset readiness is a separate item: identify lookup expressions and enumerator fields/calculations, inspect the named dataset through the authorized console, distinguish missing from inaccessible data, and plan creation, initial records and the form link separately.
An enumerator dependency does not by itself name the dataset.

## New test ID and deployment copy

- Use the configured prefix/pattern, target server and group to propose a distinct test ID. Mark it **availability unverified**. Hash the original workbook, expectation sources and every attachment (media, external choice or lookup files, plug-ins) for provenance. List missing resources and dependencies explicitly.
- Prepare a separate copy of the supplied workbook. Define only the intended edits. For an ordinary ID-only edit use `"<runtime python>" "<skill>/scripts/deployment.py" SOURCE COPY NEW_ID PREFIX [--attachment FILE ...]`. Keep the original workbook. The copy records the ID edit, its hash and any numeric timestamp written for an uncached version formula.
- **Resolve the intended version** of the exact copy with `deployment_identity.py expected --server S --group-id G --form-id ID --copy COPY [--copy-manifest copy-manifest.json]`. A literal version is used as written. Use a numeric cached formula result if present. For a formula without a saved result, prepare the copy with a numeric yymmddhhmm timestamp and record the change. A blank or missing version is valid. Tell the tester once that the server will show no version and that a later update of this form can be difficult. Bind the attempt to the observed or stated version and identify an observed blank explicitly. Ask for a revised workbook to add rows or columns.

## Check and diagnose the exact workbook

Consult the SurveyCTO skill early and apply its relevant existing local or already-authorized checker. Record the checker, version, workbook hash, findings, and unknowns. Read the actual settings and other relevant workbook or attachment evidence when the general check leaves a specific question open.

For the Catfish regression, use `deployment_identity.py check-prepared-version COPY`. It reuses the existing identity reader to inspect the recorded literal or cached formula result and flags a value above the numeric limit observed in the console. A missing or nonnumeric saved result stays unknown. This check does not recalculate the workbook or establish overall deployability.

Use these evidence rules for the console:

- **A clear refusal with a reason.** Preserve the useful redacted message and its evidence reference. Address the evidenced cause within scope. Keep the refused attempt and obtain approval for any new write that the current scope does not cover.
- **A refusal without an identified cause.** Retain the original outcome and choose relevant local or already-approved diagnostic reads. For example, check the exact copy, attachments, settings, workbook findings or a redacted validation message in the console. Label proposed causes as hypotheses until evidence resolves them.
- **A lost response after a possible write.** Keep the write unresolved. Use authorized reads to check whether the target already exists, its group and deployed version, and any other distinguishing evidence needed to attribute it to the attempt. An empty or inconclusive view alone does not justify another attempt. Reconcile before any further write dependent on this one. Continue independent approved work.

For browser observations, `deployment_identity.py diagnose-upload OBSERVATION.json` locally projects an observation into these outcomes.
Supply `outcome` (`refused` or `interrupted`), a redacted `evidence` reference, and `redacted_reason` if the site identified one.
Do not treat a generic error following a possible write as proof of refusal.
Never automatically retry a write.

The local preparation command saves its binding beside the new workbook as `OUTPUT.manifest.json`, and still prints the same JSON. Use `--manifest PATH` to put it elsewhere in the run. Keep the binding for the exact bytes used. For a further authorized edit, keep the former copy and receipt, record the predecessor and resulting hashes, the changed cells, the reason and the approval. Use the existing verification steps on the final copy. Changes to encryption or the submission destination require a specific decision before preparing or deploying that variant.

## Datasets are a separate readiness item

Server datasets the form reads (from `pulldata()`/`search()` and the supporting files) are checked separately from deployment identity.
List them, check their availability with an authorized read, use the approved conditional creation step for missing ones, then record the resulting dataset IDs and any version or row-count information.
Keep that status apart in the setup receipt.
Creating datasets after the user approves is an **authorized workflow adaptation**, not an authorization failure.
Dataset status never changes the deployment gate, and the gate never changes dataset status.

## After explicit live authorization: upload once, then accept by identity and version

- Establish exclusivity through the setup journal.
Get a fresh console inventory and deployed ID list.
Confirm the exact server, group and proposed ID.
For a new deployment, do not upload if the proposed ID exists or its absence cannot be established. Use another form ID only if that exact ID is in the approved plan; otherwise ask the tester to approve one. Only an approved higher-version correction to the same run’s own verified test copy may update an existing form.
Recheck the unchanged copy, attachment manifest and write scope just before upload.
- Reserve upload intent in the setup journal before using the final upload control once.
Record its outcome.
An uncertain outcome stops dependent work until reconciled through already authorized reads.
An acknowledgement does not establish the deployment by itself.
- Read back the deployed form ID and version through the console, or record dated owner confirmation for a tester-supplied link.
Record the source and evidence in the setup receipt.

The gate's results:

| Situation | Result | What to do |
| --- | --- | --- |
| Server, group, form ID and version all match | `verified` | Continue. Report: "deployed form identity and version verified." |
| Server, group and form ID match; the deployed version is readable and stable but differs from the prepared copy | `verified_with_version_warning` | Continue within the already authorized scope with no new approval. Bind every later attempt and result to the **observed deployed** version. Report "Prepared version X; tested deployed version Y." |
| Wrong server, group or form ID; form missing or not deployed | `stopped` | Stop with the diagnostic. Do not test. |
| Deployed version unreadable, or console and file versions disagree | `stopped` (`deployed_version_unverifiable`) | Stop. |
| Upload outcome uncertain, or stopped before sending | `stopped` | Stop. No automatic retry. |

For a version warning, keep the prepared version, expectations, inputs and the read-back exactly as recorded. Never edit the copy, the expectations or the receipt to match the server. Results describe the deployed version. Findings about the supplied workbook or questionnaire keep that distinction in the report.

- **During execution** the deployment must stay the bound one.
Call `deployment_identity.check_stable(receipt, fresh_readback)` before each attempt batch and after it.
Use the version returned by the fresh read when reserving the next attempt.
Read the version and relevant attachments in the approved browser before and after the case.
If the target changes, stop the affected operation. If the same form changes version, keep earlier evidence with its version, record the new version before the next attempt and report both.
- The receipt says what it is. It confirms the deployed form identity and version. It is **not** an independent verification of every compiled rule, attachment or file byte. It does not compare the workbook with the compiled XML, and remote byte equality is not required. Keep local hashes for provenance, input preservation and package integrity.
- The detailed workbook-to-compiled-XML comparison (`verify_definition.py`, see [compiled-definition](compiled-definition.md)) is an **optional diagnostic**. Run it only when a specific question needs it, never as a readiness gate or an owner action.

- Record web collection availability, anonymous access, the “allow start over” setting (on, on for logged-in users only, or off), incomplete-finalization switches and counts. On a signed-in setup route, if the approved plan changes Start over, name the setting to apply and the original setting to restore; the shared setup journal records Start over only as on or off, so leave a setting that is on for logged-in users only as it is and tell the tester it stays in their hands. On a tester-supplied link the tester controls this setting.
Read actual settings after deployment, since defaults may differ.
Name which settings the plan needs, which can be changed, who restores them, and the intended final state.
If the observed settings differ from the approved baseline, stop before enablement unless the exact adjustment was separately authorized and verified.
Restore and read back temporary settings with the setup journal.

### Console upload and read-back

Check the exact deployment copy with `deployment_identity.py check-prepared-version COPY`.
The inspection reports an above-limit version. Resolve it before a routine upload.
Reserve `expect_refusal: version_limit` for a planned test of that refusal. Do not replace a version formula without an approved literal correction.

Use the approved console workflow and the setup journal for intent and outcome. An uncertain write blocks another write until read-back is reconciled. An absence at one moment is not proof that a timed-out write can safely be retried.

For a correction, use `deployment.py further-edit --copy COPY --manifest MANIFEST
--edits EDITS.json --out NEWCOPY --reason TEXT --authorization PLAN_REFERENCE`.
EDITS is a list of `{sheet, cell, value}`; replacing a formula also requires
`replace_formula: true`. All other workbook members are preserved. The new receipt
links the predecessor hash, exact changes and resulting hash. Keep the original attempts bound to their versions. Add any new rows or columns through a revised workbook supplied by the tester.

Diagnostics keep HTTP status and application response code when available. A recognized
validation refusal, an unexplained refusal and an uncertain write remain distinct.
Raw server text is never copied into the diagnostic. A separately relayed console
message must retain its source; it cannot reconstruct an upload response that was lost.

Dataset creation, requested roster availability and the form link are separate steps.
A link or matching row count cannot verify the roster.
Inspect requested unique records and their supplied values through the authorized console; record what is available at read-back time without implying browser display or saved enumerator identity.

### Shared upload state and recovery

After an uncertain console action, continue offline planning/reporting, authorized read-back and independent targets. A single absent-form read does not establish non-creation. Show the target, copy, attempt, read-back and residual duplicate risk. The possible upload stays pending until read-back reconciles it: offer to wait or to continue independent work, and offer no second upload before then.

A conclusive upload refusal records SurveyCTO's validation message in the private run.
Use it to explain the affected field or workbook change. A definite refusal wrote nothing: once
the cause is addressed, a corrected upload follows the approval rule for a new write above. A timeout
or interrupted write is not a refusal: it stays pending until read-back reconciles it.


For a browser correction to a test copy this run deployed, obtain approval naming the higher version in `scope.changes.update`. Reserve `before-write --action update`, then record the applied version from console read-back. If preparation materialized a version, give its number and source in the report.
