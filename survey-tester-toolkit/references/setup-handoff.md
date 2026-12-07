# Shared setup handoff

Use `scripts/setup_handoff.py` with the selected runtime Python. It validates local receipts, manages
one durable target journal, and connects browser cases and export files to existing run components.
The live workflow is model-directed through a capable host's visible UI. The helper does not
control a browser, infer a permission from a login, or make network requests.

## Receipt and evidence

Write a private setup request JSON with these fields. Use `check REQUEST` to normalize it.
Keep the request and evidence outside the return pack. Use a project-relative evidence pointer such
as `evidence/owner-target.md`, pointing to origin and dated confirmation/read-back without sensitive
material. Every claim is `{"value": ..., "source": ..., "evidence": ...}`. Sources are
`observed`, `user_confirmed`, `inferred`, and `unknown`. Unknown uses null value and evidence.

- `route` is either `browser_assisted` or `user_prepared_link`.

- `environment` is `invented` for loopback fixtures or `live` for an authorized SurveyCTO origin.

- `target` contains the origin and form ID. Put a visible group name in `target.group_path` as a list of labels and copy that list to the `identity.group_path` claim. Use `group_id` only for a known numeric ID. Keep any group display name and verified group path in the private evidence.
- `form_url` is a top-level field. Copy the supplied link unchanged, including the ordinary empty `?caseid=`. If absent, say the link is absent. Browser-assisted setup can continue with the observed target and version. A tester-supplied-link route needs the link: until it arrives, `check` reports `link_not_supplied_yet`, which is expected while the plan awaits approval. Fill in `form_url` and `target.origin` once the link arrives and check again. Keep credentials and session values out of the receipt.

- For a single link use one private request. If different cases will open different links, use the shared scope and case-to-request map in the two-household example below. Keep the complete link, case IDs and mapping in the private plan evidence.
- For each query parameter, consult the SurveyCTO skill, relevant documentation and form to establish its effect. For example, with `caseid` inspect the case field, attached lookup and publishing rules. Name the selected case privately and describe what submitting would update. Include the effects in the one approval. Ask only about unresolved effects. In `parameter_notes` map parameter names to plain-language explanations suitable for the owner. Keep the full link and query assignments private. In the private request, list names whose values identify a person, case or record under `identifying_parameters`, for example `["caseid", "household_ref"]`. The caseid parameter is identifying by default, including for older requests. An ordinary language setting such as lang=en need not be marked. Describe short numeric identifiers with their label (for example “case ID 1”) in notes.

- `identity` contains claims for `origin`, `form_id`, `group_id`, `prepared_version`, and
  `deployed_version`. Read the prepared version from the deployment copy. Browser-assisted requires
  directly observed deployment evidence. For a user-prepared link, confirmation from the form owner may
  establish identity/version for a scoped run. A version mismatch is a warning. Bind results and
  attempts to the deployed version with its basis. A tester-supplied link can proceed with an unknown version. Recheck an observed change and keep each attempt bound to its own version. Resolve a different form or group with the tester. No workbook-to-compiled XML comparison is needed.

- `access` is either `authenticated_browser` or `anonymous_link`.

- Set `authorization` only after the tester approves the scope. Point it to the dated approval record. During planning leave it unset. Before approval, check validates all other fields and returns `authorization: pending`. Reserve and write require the approval reference. A draft plan path cannot demonstrate approval. `scope` includes exact `cases` IDs, `attempts_per_case`,
  the planned number of no-save `rehearsals` and the `submissions` cap, `changes` keyed by operation with approved details, and
  `export` (`none`, `console_test_only`, `user_test_only`). Describe links,
  prepared-file hashes, dataset changes and publishing effects in the plan. Keep submissions at zero
  unless explicitly authorized. Every request in a phase carries the same phase total in `scope.submissions`. A change to a setting names its temporary Boolean value.

In a revision, entries rise in two ways only. For named cases: set `attempts_for_case`, as `{"P1": 2}`, with an approval record that names each case. For every case: raise `attempts_per_case` and put `Approved total entries for every case: 2`, with the approved total, on a line of its own in the record.

- `settings_baseline` maps relevant settings to claims. Keys are `anonymous_access`, `start_over`,
  and `incomplete_finalization`. `restoration_owner` is `user` in the link route and `operator`
  otherwise. `datasets` maps every required dataset to its status claim (`ready`, `ready_for_read` for lookup access only, `missing`,
  `scope_revision_required`, or unknown). Take the required dataset list from local inputs.

## Example tester-supplied link with two approved submissions

```json
{
  "environment": "invented",
  "route": "user_prepared_link",
  "target": {
    "origin": "http://127.0.0.1:29081",
    "form_id": "test_clinic",
    "group_path": [
      "Example group"
    ]
  },
  "form_url": "http://127.0.0.1:29081/collect/test_clinic?caseid=",
  "identity": {
    "origin": {
      "value": "http://127.0.0.1:29081",
      "source": "user_confirmed",
      "evidence": "evidence/target.md"
    },
    "form_id": {
      "value": "test_clinic",
      "source": "user_confirmed",
      "evidence": "evidence/target.md"
    },
    "group_path": {
      "value": [
        "Example group"
      ],
      "source": "user_confirmed",
      "evidence": "evidence/target.md"
    },
    "prepared_version": {
      "value": "12",
      "source": "user_confirmed",
      "evidence": "evidence/target.md"
    },
    "deployed_version": {
      "value": "12",
      "source": "user_confirmed",
      "evidence": "evidence/target.md"
    },
    "group_id": {
      "value": null,
      "source": "unknown",
      "evidence": null
    }
  },
  "access": "authenticated_browser",
  "authorization": "evidence/tester-approval.md",
  "scope": {
    "cases": [
      "C1",
      "C2"
    ],
    "submission_cases": [
      "C1",
      "C2"
    ],
    "submission_retry": "never",
    "attempts_per_case": 1,
    "rehearsals": 0,
    "submissions": 2,
    "changes": {},
    "export": "user_test_only"
  },
  "datasets": {},
  "settings_baseline": {},
  "restoration_owner": "user"
}
```

### Two households with different links in one approved plan

Use one run, one journal and one ledger. Include the **full** scope in both requests, with the same two cases, budget, approval reference and `scope.case_links` table. The private plan or its appendix lists each case, the corresponding request filename, the link fingerprint and what submitting would update. The fingerprint is SHA-256 of the exact UTF-8 URL, including the original query string. Reserve each case with its mapped request. A single-link plan needs no mapping table.

The example below supplies the shared request for one invented phase. Recompute the fingerprints from the actual links when adapting the example. During planning leave the authorization pointer unset until the tester approves.

`browser-private/request-C1.json`

```json
{
  "environment": "invented",
  "route": "user_prepared_link",
  "target": {"origin": "http://127.0.0.1:29081", "form_id": "test_clinic", "group_path": ["Example group"]},
  "form_url": "http://127.0.0.1:29081/collect/test_clinic?caseid=demo-north",
  "identity": {"origin": {"value": "http://127.0.0.1:29081", "source": "user_confirmed", "evidence": "evidence/target.md"}, "form_id": {"value": "test_clinic", "source": "user_confirmed", "evidence": "evidence/target.md"}, "group_path": {"value": ["Example group"], "source": "user_confirmed", "evidence": "evidence/target.md"}, "prepared_version": {"value": "12", "source": "user_confirmed", "evidence": "evidence/target.md"}, "deployed_version": {"value": "12", "source": "user_confirmed", "evidence": "evidence/target.md"}, "group_id": {"value": null, "source": "unknown", "evidence": null}},
  "access": "authenticated_browser",
  "authorization": "evidence/tester-approval.md",
  "scope": {"cases": ["C1", "C2"], "submission_cases": ["C1", "C2"], "submission_retry": "never", "attempts_per_case": 1, "rehearsals": 0, "submissions": 2, "changes": {}, "export": "user_test_only", "case_links": {"C1": {"request": "browser-private/request-C1.json", "sha256": "5e62e90b396c6d0e73fa8e8b700348a904332ea351e2e48dcb96498ef344868c"}, "C2": {"request": "browser-private/request-C2.json", "sha256": "3d4ae42a3d0455870914ac4a8d81da1ae22fa3fa95056b250e0d17262bf7c0e7"}}},
  "datasets": {},
  "settings_baseline": {},
  "restoration_owner": "user",
  "parameter_notes": {"caseid": "Opens the allocated household case."}
}
```

Create `browser-private/request-C2.json` from C1 and change only `form_url` to `http://127.0.0.1:29081/collect/test_clinic?caseid=demo-south`.

Open the journal once with the C1 request after approval. For C1 reserve with `browser-private/request-C1.json` and its current receipt. For C2 use `browser-private/request-C2.json` and its current receipt. Both commands use the same run's `attempts.jsonl`. Each reserved attempt retains its link fingerprint and parameter names.

## Use the receipt

In the commands below, `REQUEST` is the private setup request, `RUN` the run folder and `LEDGER` that run's `attempts.jsonl` (`RUN/attempts.jsonl`). `CURRENT` is the saved output of `check` for a fresh observation of the target: copy the request, put in the values just observed, and run `check CURRENT_REQUEST --out CURRENT.json`. A hand-written note is not a `CURRENT` file. On a tester-supplied link `--current` can be left out, and the request is used until a newer observation exists.

- Use `open REQUEST --run RUN` once after approval to own a target for either browser setup route.
At approval, `open` and `revise` record the table hash from `--cases CASE_INPUTS` (default `RUN/cases/case-inputs.csv`). Independently of setup, after approval of the complete table use `run_record.py approve-cases --run RUN --approval RUN_RELATIVE_FILE [--case-inputs TABLE]`. A new approval uses a new record. Browser-assisted setup requires `open`; a tester-supplied link can open on first `reserve`.
In an invented lab
  pass `--fixture-state DIR` on all journal commands.
Production state is shared across installations.
Markers outlive a stopped process. No-client development support is POSIX.
Unknown group does not
  bypass target markers in other groups on that server.

- Before a write issue `before-write REQUEST --run RUN --action ACTION`. For a change approved only on a condition
  (`"when"` in the scope, described below), pass the current observed claim as well:
  `before-write REQUEST --run RUN --action ACTION --result CLAIM.json`. Re-read via the console or
  record a dated user confirmation where allowed. Use `record-write REQUEST --run RUN --action ACTION --result CLAIM.json`
  for applied/unchanged. A settings read-back includes a Boolean `setting_value` next to the claim, so this journal records Start over only as on or off: if it is on for logged-in users only, leave it as it is, keep it out of the request and tell the tester it stays in their hands.
  A readable deployment receipt is required for an applied upload. Never issue a final write
  control if the journal refused. An ambiguous action stays pending. Resume only for investigation
  and restoration. Use `setup_handoff.py revise REQUEST --run RUN` to record an amendment. A new submission case, higher cap, different case link, new or changed write, or another `export` label needs the tester's recorded approval. After an amendment to `export` alone, saves made before it stay in the export that is compared.


- Before and after each case take a fresh target/version check where observable. For an owner-confirmed
  link record the current basis and reuse the confirmation until a different form or version appears, the browser requests sign-in, or the tester reports redeployment. When the change is visible, read the available evidence first. For an approved save, include `--mode submission` on the reserve command below. Omitting it reserves a rehearsal. Use `reserve REQUEST
  --current CURRENT --run RUN --ledger LEDGER --cases CASE_INPUTS --case ID --out BRIEF.json` to reserve the attempt and save its bound Browser brief to a new UTF-8 file (the folder is created if needed). For a test of a fixed-answer change,
  pass `--navigation NAVIGATION.json` with the list described in [Browser execution](browser-execution.md).
  For both browser setup routes, the [Browser submission and evidence workflow](browser-exchange.md)
  adds an explicit list of submission cases, retry `never`, a separate submission ceiling and the tester’s approval.
  A tester-supplied link supports either access kind. Report whether identity was observed or owner-confirmed.

- Fill in the form as in [Browser execution](browser-execution.md), keeping your own notes. Use the approved same-origin host context to open the brief URL
  directly.
Before page inspection or any action
  ensure the tab is still at the expected origin; check again after navigation. For sign-in, give the browser to the tester, wait for explicit hand-back and then check the target again. Keep the sign-in screen and credentials out of notes and evidence.

- When the interview ends, use `record REQUEST --current CURRENT --run RUN --ledger LEDGER --case ID --outcome OUTCOME
  --summary notes/ID.md [--discard start_over_used|not_requested]` to attach your case summary to its reserved
  attempt (`--current` can be left out on a tester-supplied link; `--attempt ID` can replace `--case`; `--session SESSION` attaches an optional recorder folder instead). A relative `--summary` path is read from the run folder, so `notes/ID.md` means `RUN/notes/ID.md`.
  Include `--fixture-state DIR` when rehearsing locally, as for `reserve`. Keep the summary and any
  evidence under the run. A note never settles an uncertain save, and `form_not_reached` on an attempt with a save is refused.
  `close` lists attempts with no recorded outcome under `outcome_not_recorded`. A failed read-back or changed identity limits attribution and stops
  recording a verified outcome. Keep the original attempt and evidence. If the form has no supported
  Start over or abandon control, record that limitation. Browser shutdown establishes local cleanup.
  Server-side discard remains unverified.

- Use `restore REQUEST --run RUN --action SETTING --result CLAIM.json` with the baseline-matching
  read-back. Then `close REQUEST --run RUN`. On unresolved state preserve the marker and record
  the remaining restoration work. An interrupted run may regain its own journal only using its
  recorded scope and run directory.

- Use `compare-export REQUEST --ledger LEDGER --result SPEC.json` to compare a private test-only
  CSV. The spec provides `parent`, `repeats`, and existing `retrieval.compare` `expectations`.
  Match the parent CSV by confirmed KEY and check the recorded form version where present. Keep unrelated rows private and list their positions. A duplicate or missing key leaves that case open while other unique matches can proceed. For indexed or nested repeats use the [browser export comparison](browser-exchange.md): join each child to its immediate PARENT_KEY and read the instance from its full KEY path.

- Use `report REQUEST` to write the setup section for the existing Markdown and HTML report.
  Add the restoration and saved-value results, and their limits. In the common run JSON for
  `report_counts.py`, use the latest state of each attempt from the ledger (combine the reservation
  and outcome lines by `attempt_id`). Link route observations and findings to the case summaries, or to recorder results where a recorder was used.
  Use the shared renderer and the return pack.

Once the phase export has been checked, or when the approved scope excludes export, close can preserve reported submissions without an attributable row as unreconciled. Keep them in the report as reported saves with unknown stored values. A possible save that still lacks a known outcome needs reconciliation first.

### Recover a browser run
Run check to list any open marker paths for this form. Open again with the same run directory to resume. Its private run ID survives moving the directory. If the owner abandoned it, record the tester's decision and run `setup_handoff.py release REQUEST --run NEW_RUN --result confirmation.json`. The result contains `{"value":"transfer","source":"user_confirmed","evidence":"owner.md"}`. Keep the source run for its evidence. The new canonical ledger carries forward all old submissions, open attempts and restoration duties. Reconcile a pending setting or deployment write before transfer.

A reservation that never reached begin can be resolved with `setup_handoff.py never-began REQUEST --run RUN --result evidence.json`, supplying its attempt_id and run-relative evidence. A possible save remains pending. For an abandoned settings window read back the form settings in the console, confirm the baseline and record it with `setup_handoff.py recover-restoration REQUEST --run RUN --result claim.json` (value restored, observed or user_confirmed, and an evidence file). This only releases markers for that form. Use the original journal and its restore command for settings changed in that journal.

For unresolved datasets, include the case dependencies from the workbook plan, for example `"case_dependencies":{"C1":["staff_roster"],"C2":[]}`. An unresolved roster affects C1 only. A lookup CSV already deployed on the tester’s link is an attachment: record what appears in the case. If the plan does not establish case dependencies, note the uncertainty for each case. An existing dataset in another group may be ready_for_read. Publishing or writing into another group stays outside scope. Use case IDs composed of letters, numbers, underscores and hyphens. When a form is redeployed under the same target, bind each later attempt to the current version and report each version separately.

The standard routes plan in `plan/plan-data.json` supplies case-specific dependencies when the request omits them.

Restoration responsibility follows the route. Omit settings_baseline and datasets when empty. Several identity claims may cite the same confirmation in a run-relative file, including a filename with spaces. If the tester changed a setting and will keep or restore it, close with a result containing `{"left_to_owner":{"anonymous_access":{"source":"user_confirmed","value":"left_to_owner","evidence":"notes/owner decision.md"}}}`. A tool-changed setting still requires restoration.

In a signed-in plan, one approval can cover switching a setting only if needed and restoring its observed baseline. Use `"anonymous_access":{"when":"off","value":true}`. A dataset example is `"dataset":{"when":"missing","dataset":"orchard_roster"}` together with the approved dataset details. For a dataset, the `--result` claim given to `before-write` also names the dataset beside its claim. Proceed with the write only on a pending entry. A condition_not_met receipt records unchanged and requires no restoration.

Use study documents already supplied and the submission count already requested when preparing the one approval. Offer an upload for further diagnosis only when a material question remains after local reading, and explain what it would answer.

### Resolving setup diagnostics

| Diagnostic | Next action |
|---|---|
| `authorization_record_required` | Record the tester’s approval of this plan in a run-relative file and identify it in authorization. Use check to validate a draft. |
| `unknown_setup_route`, `unknown_access`, `invalid_client_access`, `client_route_not_selected`, `client_route_not_included`, `use_existing_client_guard`, `submission_setup_not_supported` | Choose an included route. For browser submissions use browser-assisted setup or the tester’s collect link. |
| `invalid_link_control_character`, `unexpected_link_whitespace`, `unexpected_url`, `unexpected_origin`, `target_must_be_origin`, `fixture_requires_loopback`, `wrong_form_link`, `form_url_absent`, `wrong_link_origin`, `form_access_changed` | Check the stated server origin and the exact approved form link, including its query. Obtain the correct link before opening the interview. |
| `invalid_group_id`, `invalid_form_id`, `invalid_group_path`, `deployment_identity_needs_resolution`, `identity_changed_during_execution`, `deployment_readback_unavailable`, `deployment_readback_required`, `wrong_target` | Compare the requested form and group with current deployment evidence. Record what was observed or owner-confirmed and use the right target. |
| `invalid_claim_source`, `claim_needs_value_and_evidence_ref` | State observed, user_confirmed, inferred or unknown. For a known value give its private run-relative evidence file. |
| `invalid_browser_mode`, `invalid_submission_cap`, `invalid_attempt_budget`, `invalid_case_cap`, `invalid_case_scope`, `invalid_dataset_status`, `invalid_case_dataset_dependencies`, `unknown_export_method`, `unknown_write_scope` | Correct the named field in the request using the example in setup-handoff.md and recheck the request. |
| `case_links_need_a_private_request_and_exact_link_hash_for_every_case`, `case_requires_its_approved_private_request`, `different_links_require_approved_scope_case_links`, `parameter_notes_must_be_an_object_of_names_and_text` | Check each case’s private request, exact link hash and the explanation keyed by each parameter name. |
| `write_not_authorized`, `setup_scope_revision_required`, `scope_expansion_needs_new_approval`, `explicit_submission_scope_required`, `case_not_authorized`, `case_not_approved_for_submission`, `submission_budget_is_zero`, `export_requires_submission_scope`, `export_not_authorized` | Use an already approved case or action. For a new write or a higher submission budget, record tester approval and revise the plan. |
| `link_owner_prepares_deployment_before_handoff` | Ask the form owner to prepare the link or use the signed-in browser setup route for an approved deployment. |
| `link_route_export_is_user_operated` | Ask the owner for the existing wide CSV download and use supplied-export. |
| `restoration_owner_required`, `invalid_settings_baseline`, `temporary_setting_needs_baseline`, `browser_setting_needs_readback`, `settings_change_needs_exact_value`, `conditional_write_needs_current_readback`, `conditional_setting_needs_boolean_readback`, `settings_baseline_changed` | Read the current setting, record it as true (on) or false (off) with its evidence, and compare it to the authorized change and restoration owner. If Start over is on for logged-in users only, this journal cannot record it: leave it as it is, take it out of the request, and tell the tester that this setting stays in their hands. |
| `conditional_dataset_needs_name_and_missing_condition`, `conditional_dataset_readback_must_name_dataset_and_availability`, `dataset_scope_resolution_required_for_this_case` | Verify readiness of the case’s named dataset. Continue eligible cases while the affected case awaits the dataset. |
| `submission_reconciliation_required`, `submission_retry_not_permitted`, `submission_budget_exhausted`, `submission_scope_unresolved`, `submission_cannot_be_discarded_after_begin`, `never_began_needs_evidence_and_no_pending_save` | Read the existing attempt and export before considering another submission. A possible save consumes its slot until reconciled. Continue independent no-save work. |
| `unresolved_prior_attempt`, `case_already_completed`, `route_budget_exhausted`, `route_not_authorized`, `authorization_reference_required` | Read the case and mode in the existing ledger, preserve its evidence and select an eligible approved case. |
| `run_relative_field_map_required`, `case_inputs_required`, `browser_session_required`, `run_current_target_and_ledger_required`, `private_run_directory_required`, `submission_requires_canonical_ledger` | Supply the private run folder, case inputs or session requested. Use that run’s attempts.jsonl for submission evidence. `run_current_target_and_ledger_required` and `case_inputs_required` name each missing option. |
| `missing_setup_field` with `"file": "--current"` | The `CURRENT` file is not a full observation. Pass the saved output of `check` for the fresh observation, as described under Use the receipt. |
| `browser_steps_changed`, `invalid_browser_result`, `invalid_browser_outcome`, `result_not_bound_to_reserved_case`, `browser_result_must_be_inside_run` | Locate the original session inside this run. Check its case, mode, version, authorization and saved recorder files before attaching its result. |
| `live_state_override_forbidden`, `isolated_fixture_state_required` | For a local rehearsal use an invented target with its own private fixture-state directory. A live plan uses the configured home. |
| `setup_handoff_not_open` | Run setup_handoff.py open REQUEST --run RUN once after approval, in the original run and home folder (add --fixture-state DIR in a local rehearsal), then repeat this command. Only a tester-supplied link opens by itself, on its first reserve. |
| `brief_file_exists`, `brief_folder_not_writable`, `brief_file_unavailable` | Give --out a new file name in a folder you can write to. |
| `rehearsal_total_reached` | The message gives both numbers and the steps. Ask the tester whether to approve more. |
| `write_already_attempted_or_unresolved`, `write_outcome_unresolved`, `no_pending_write` | If the console clearly refused the upload, record `refused`; if read-back confirms no change, record `unchanged`. Correct the copy and ask for approval to retry this upload. Point `authorization` to that new decision file, run `revise`, then `before-write` for the same deploy or update. Keep a possible write pending until read-back resolves it. |
| `setting_readback_required`, `setting_readback_differs`, `restoration_unresolved`, `confirm_restoration_with_target_readback`, `no_temporary_setting_to_restore`, `owner_setting_requires_tester_confirmation` | Check the actual setting against the recorded baseline and record restoration. For a tester-changed link setting the owner may explicitly retain responsibility. |
| `transfer_needs_tester_confirmation` | Record tester confirmation in the new run, then release the previous journal to it with the confirmation file. |
| `export_version_unverified`, `invalid_export_header`, `invalid_export_row`, `export_contains_unrelated_or_unkeyed_records`, `duplicate_export_parent` | Inspect the CSV header, version and candidate keys. Match attributable rows, retain unresolved rows privately and record what remains open. |
| `repeat_mapping_required`, `invalid_repeat_mapping`, `repeat_join_unverified`, `duplicate_repeat_ordinal`, `repeat_ordinals_incomplete` | Identify the repeat file, parent key and instance position in the original export, then repeat the comparison. |
| `unknown_journal_action` | Choose a listed setup command with --help and the request’s original run. |

Ownership and revision messages include the original marker or the decision needed in the private output. A malformed request names the missing field, file or JSON location.

If Save was pressed by mistake during a rehearsal, run `browser_exchange.py observe` for that attempt with what the page showed; it records the save after the fact against the same attempt. It counts against the cap. Reserve `never-began` for an attempt with no recorded answers or save.

For a wider scope, a changed link or access method, or any change of export scope, preserve a fresh approval file. Review an export included in any earlier approval before closing.
