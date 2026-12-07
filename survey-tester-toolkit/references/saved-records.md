# Submitted records and saved values

## Keep the stages apart

| Stage | What establishes it | What it does not establish |
| --- | --- | --- |
| Answers sent for validation | The answers request in the trace or step log | That the form accepted them, or anything saved |
| Interview reached its end | The end screen in screen evidence | A submission |
| Confirmed submission | The server's confirmation, with the instance ID | What was saved |
| Submitted record retrieved | The record fetched by that instance ID | Values not compared |
| Saved value compared | A named field in the retrieved record compared with an expectation | Other fields in the same record |

A browser rehearsal never submits, so it never establishes saved values.
Write it plainly: "The answer passed on screen, but this run did not submit it, so we have not checked what would be saved."

## Submitted records and saved values

Keep five things apart: answers sent for validation, an interview reaching its end, a confirmed submission, a submitted record retrieved from SurveyCTO, and individual saved values compared with expectations. A probe or browser rehearsal never establishes saved values. With zero submissions say plainly that there are no new completed test records to retrieve, and never export existing server data to fill the report, because those records are outside the approved test scope. When the plan includes submissions, include matched read-back in the same proposed scope.

Which command reads a browser phase's CSV back:

| The export you have | Command |
| --- | --- |
| The phase's own export, while its journal is still open | `browser_exchange.py phase-export PLAN CURRENT RUN ORIGIN --spec SPEC.json`, export details on stdin |
| An export received after the phase closed | `browser_exchange.py supplied-export PLAN CURRENT RUN ORIGIN --spec SPEC.json`, export details on stdin |

PLAN is the approved setup request, CURRENT the current one (often the same file), RUN the run folder and ORIGIN the target's origin. Both commands take the same stdin JSON and the same `SPEC.json`, for example `{"expectations":{"P1":[{"field":"age","expected":"20","basis":"coded_prediction"}]}}`. Phase export, journal open:

```
python3 scripts/browser_exchange.py phase-export runs/r1/browser-private/request.json runs/r1/browser-private/request.json runs/r1 https://example.surveycto.com --spec runs/r1/browser-private/checks.json < runs/r1/browser-private/phase-export.json
```

with `phase-export.json` holding `{"file":"browser-private/phase1.csv","sha256":"SHA256_OF_THE_CSV","scope_evidence":"evidence/scope.md","observed_export_target":{"origin":"https://example.surveycto.com","form_id":"test_clinic","group_path":["Example group"],"version":"12"},"timezone":"Africa/Lusaka","timezone_basis":"stated"}`. An export the tester sends after closure:

```
python3 scripts/browser_exchange.py supplied-export runs/r1/browser-private/request.json runs/r1/browser-private/request.json runs/r1 https://example.surveycto.com --spec runs/r1/browser-private/checks.json < runs/r1/browser-private/supplied.json
```

with `supplied.json` holding the same fields for the later file (`"file":"browser-private/tester-export.csv"` and its own `sha256`). Add `"source":"surveycto_desktop"` for a Desktop export. The [browser exchange](browser-exchange.md#end-of-phase-export) describes each field.
For both browser setup options use [Browser submission, matched retrieval and console export](browser-exchange.md).
For a tester-supplied link, use the tester’s CSV when they supply it. For a signed-in browser, use the console export or its download handoff. Record the source of the supplied CSV and its export settings.
Consult the SurveyCTO skill for that route and its export settings, then inspect actual headers, values and types.
Set a comparison mapping only where the evidence supports it.
If a field remains ambiguous, complete other comparisons and ask only for the specific setting or encoding that would settle that field.
Bind each row independently of the answers being checked, using observed run scope for any unkeyed row.
If a tester supplies an existing scoped CSV after closure, use [the offline report update](browser-exchange.md#update-the-owner-report-after-closure) to compare first and then revise the owner’s verdict and affected evidence without reopening the browser, running cases again, or asking for another export.
A saved-value comparison made outside the package, for example by the tester in a spreadsheet, is named with `report_counts.py build --outside-comparison "..."`: the counts show it as done outside the package, not counted, never as 0.

## Zero submissions

No retrieval is needed and no call is made.

Say: "No test interview was submitted, so there are no new completed test records to retrieve." Never export existing server data to fill a report.

## Scoped export read-back

1. Put submissions **and** record read-back in the original proposed scope, with the read-back retry allowance.
2. Use the [browser export handoff](browser-exchange.md). Preserve its origin and export settings privately.
3. Record each submission's instance ID when it is confirmed (`browser_exchange.py observe` with `confirmed` and `instance_id`, or the route's own runner).
4. Use the [browser export comparison](browser-exchange.md) on only the authorized test records. If the approved form already holds other submissions, keep the export private, identify the relevant rows independently, and compare only those.
5. Match observed keys using `retrieval.match`. A save reported without a record ID stays `reported` until a returned ID or independent evidence identifies its row: its recorded save interval and order in the phase export, or the tester's own statement of its key. Keep ambiguous rows open. An answer under test cannot establish row identity.
6. Preserve the raw export privately with retrieval time, target, scope, interface, format and SHA-256.
7. Keep repeat rows linked to their parent record and instance number (`retrieval.repeat_rows`).
8. Compare selected saved values (`retrieval.compare`) separately against the study expectation and the coded prediction.
Each comparison names its record, instance ID and field.
Confirming a few fields does not verify the whole record.
9. Link each saved-value finding to its record and field.
Keep saved-data findings separate from screen observations.
10. A record that goes in a return pack goes in as given, with the pack's sharing note.

A retrieval failure never triggers another interview or submission (`retrieval.after_failure`): the submission stays recorded, saved-value checks become pending or unavailable, and a bounded read-back retry is possible only within the approved read-back allowance.

## Interpret multiple-choice answers from the source you have

Both comparisons (`retrieval.py compare` and `browser_exchange.py compare`) read SurveyCTO's wide layout without a mapping. With the form given, a check names only its field and instance number (`index`, a list for nested repeats). A repeat answer is found in its flat column, with one-based instance numbers outermost first: `name_1`, or `name_1_2` for the second inner instance in the first outer one. For a `select_multiple` check with the form's full `choice_codes`, the per-choice columns are found by the same rule with the code before the instance numbers: `crops_3_1` is code 3 in the first instance, and a minus sign is written as `_`, so code -91 is `symptoms__91`. In those columns `1` reads as selected and `0` as unselected, and the result says `"mapping_source": "surveycto_wide_layout"`. Any other value leaves the answer unverified. When the base answer is also present it decides, and a column that disagrees with it is kept as a disagreement. Set `choice_columns` only for a different encoding.

Record the source and settings of the supplied console or Desktop CSV. Use Desktop's own settings and layout. Compare the actual header and cell values with the form's choice codes. For example, a console base value `5 4 2` may represent three selected codes. Use `kind: "select_multiple"` for the comparison. Set `column` to override the base column and `separator` if the observed separator differs from the default space.

For per-option columns, use `choice_columns` to map each choice code to its exact `column` and arrays of literal `selected_values` and `unselected_values`. Include an empty string only if a present empty cell has that meaning in this source. Leave a mapping unverified when you cannot establish it. Never infer another encoding from the names alone. Agreement with the base answer across the sample can establish a 0/1 column, including an option observed only as zero. If only some columns are mapped, compare the base answer and describe the uncovered options. When both representations are present, compare them and retain any disagreement. Preserve the difference between an absent column, a present blank and a zero. Use indexed repeat fields in their parent and instance context. See the [offline report update](browser-exchange.md#update-the-owner-report-after-closure) to finish from retained browser evidence.

If a field remains ambiguous, complete the comparisons with established mappings. State the field and the exact missing setting, indicator encoding or other detail needed to resolve it.

Record whether the export holds choice codes or labels; for labels, use the form's labels. With the form given (`--form FORM.xlsx` for `retrieval.py compare`, `"form"` in the `browser_exchange.py` spec), the comparison takes each field's repeat and type from it and reads the server's date and time layouts (`Nov 28, 2026`, `Nov 28, 2026 8:52:07 PM`) against an ISO expected value; give `format` only for another layout. A date is the day written, never moved to another zone. A date-and-time is compared as a moment: give `timezone` on a check for the zone the tester entered it in (or write it with its offset) and, for a CSV export, `export_timezone` (or `timezone` in the `browser_exchange.py` export input) for the zone the export wrote its times in. Neither stands in for the other; a zone not known leaves the check unverified, never different. A time of day follows the same rules: 09:30 entered at `+02:00` matches 7:30:00 AM saved in UTC. Without a date, a zone with daylight saving has no single offset, so give the offset (`+02:00`) instead.

The comparison does not call two values different when one is the other written another way. It marks the check `unverified` (`saved_unverified`) with `written_differently` (`saved_begins_with_prepared`, `prepared_begins_with_saved`, `same_number_when_read` or `same_minute_when_read`) and shows `expected` and `saved` side by side. You judge whether they are the same answer. For example, a `time` answer entered as 09:15 was saved as 09:15:34: check with the SurveyCTO skill why, then decide. The same applies when one instant appears in two layouts. Clear differences such as `4` and `45` stay differences.

For a month-year answer, consult the SurveyCTO skill and inspect the field appearance, the respondent’s entry precision and the source format. If the evidence establishes a month-year answer, specify `kind: "month_year"`, the expected value as `YYYY-MM`, and the exact stored `format` (for example `%Y-%m-%d` when this source represents the answer with a first-of-month date). Compare the year and month and preserve the raw value. Leave an unfamiliar format unverified. For a day-precision question, retain the day in the comparison.

Use `retrieval.py expectations --case-inputs FILE --field-map FILE --basis
coded_prediction|study_expectation --out NEWFILE` to project entered fields without
retyping them. The `--basis` option also accepts a JSON object or JSON file mapping case IDs to their respective bases.
The local `retrieval.py compare` input is a wide CSV export whose rows carry the returned record keys; for a browser phase's CSV use the commands in the table at the top of this page.
The model chooses the basis from the profile's actual source; form-derived
expectations must not be labelled study requirements. Add calculated expectations
separately with their real workbook reference. `choice_columns_from_sample` only
proposes indicator mappings with observed selected and unselected encodings. Confirm the
proposal against preserved records; an absent indicator alone does not prove unselected.

Use the tester’s scoped export through the [browser comparison](browser-exchange.md).

`retrieval.py compare --records RECORDS.json|EXPORT.csv --attempts attempts.jsonl --expectations
FILE [--form FORM.xlsx] --out NEWFILE` matches keys and compares only specified fields; the counts read its result from the run folder and name its source; under `browser/`, `setup/` or `return/`, name it with `--comparison`. Existing evidence
is never overwritten. Long-main export parent checks may finish while repeat checks
remain `not_in_this_file`; neither a match nor a saved value establishes a screen view.

For a multiple-choice field the comparison still cannot read, inspect the exact header
and values in the private matched row. Show the relevant column names and values to
the model locally. No single column does not mean the answer was never saved. Propose
a mapping from this export and the workbook codes, state its basis and assign any unresolved encoding to the testing team for verification. Keep unrelated saved checks and report this field as unresolved.

For indicator-only exports, include all workbook choice codes in `choice_codes`. A partial indicator mapping leaves an answer unverified unless the base answer is present. Interpret ambiguous numeric dates from the recorded export settings or independent examples.
