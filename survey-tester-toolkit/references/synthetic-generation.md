# Generate synthetic records

Generate coherent fictional records from the supplied form and its attachments for analysis rehearsal. Use the requested positive integer count. Work in the user's project and keep originals intact. If a dependency is missing, continue with representative fictional values and document the assumption and what remains unconfirmed.

## Local prerequisites

Generation needs no browser, Node or Chrome. Keep the [run record and times](setup.md#run-record-and-times) with the generation stages. If a workbook reader is missing, use the local-only install, `setup.py install --skip-browser`. Explain only the supported Python and locked packages this needs.

## Interpret the form

Invoke the public **SurveyCTO** knowledge skill by name if available. Consult its local guidance on the form features at hand. Record the references used and any gap in guidance. Use local workbook and attachment readers. The host model reads supplied materials and may process them through its provider. Keep workbooks and attachments out of remote workbook tools, upload services, and SurveyCTO unless the user separately requests and approves that transfer. This workflow needs no server setup, account, browser, deployment or live approval.

Read the survey, choices, settings and relevant attachments. Follow the coded form and choose coherent, varied fictional inputs at the requested scale. Resolve ancestor relevance before generating descendants. Use allowed stored choices, apply lookup filters before selection, evaluate dependent calculations, and preserve the identity and order of each repeat member.

Before generating any record, show the tester a short plan: how many records, the mix of routes through the form, how repeats are sized, which calculations are modelled and which are not, and the time zone and language assumed. When the study's real frequencies are not supplied, choose a mix that exercises the analysis and label it as a coverage choice, not a description of the study population. Model the calculations this form needs, and no more. Where an expression cannot be modelled, name it and the fields it leaves unresolved. With no number from the tester, the first run produces 20 records: say so in one line of the plan, and that they can ask for more once they have looked at these. Do not ask for a number. Cover the form's main routes. The mix must add up to the number of records; name any remainder and omitted routes. Afterwards, report the mix actually produced. Add one effort line: Most of the time goes into writing and checking the generator for this form; that work does not shrink with fewer records, while the records themselves take seconds.

Testers observed these on the server on 1 Dec 2026 (web forms 2.86.0); the supplied probe records the results and limits:

- `regex(., '[0-9]{3}')`: `123`: accepted; `1234`: refused with the form's own constraint message; saved `123`. Observed 1 Dec 2026; the default message was not tested.
- A quoted `'a  b'` saved `a b`; `concat('ID:', '  ', '1')` saved `ID: 1`. Observed 1 Dec 2026. The compiled definition already had one space; the web form's treatment of two spaces was not measured.
- `sum(${amount})` over 5, a blank and 3: 8; the second amount stayed blank. Observed 1 Dec 2026.
- `selected-at(${crops}, 2)` with `maize beans` selected: blank. Observed 1 Dec 2026.
- `${x} = ''` with `${x}` blank or not shown: true (`if(..., 1, 0)` saved 1 in each case). Observed 1 Dec 2026.
- `sum(${amount})` with no repeat entries: 0. Observed 1 Dec 2026 with the probe's `amt2` field and repeat count 0.

Keep runtime-dependent, randomized, metadata and plug-in fields explicit in the plan. Note each record's interview language in the plan as a choice, because `choice-label()` output and plug-in values depend on it. Distinguish modeled behavior, representative synthetic values, and unresolved behavior.

Use neutral invented effects: vary respondents and branches without systematic effects such as rising blank rates later in interviews. For a requested effect, record assumptions and parameters in the plan and label it simulated in the summary.

In the 1 Dec 2026 probe, `username` saved the signed-in account username (an email address), or `anonymousUser` for anonymous access. Imitate that access mode with fictional account metadata.

Keep metadata consistent with the stated collection model: assign the same device and enumerator consistently, and if interviews are sequential per device, check that their intervals do not overlap, with `check_sequential_interviews` in the optional helper or an equivalent check for the unit and fields in your plan.

## Plan and check repeats

Build the group and repeat tree in workbook order with `form_tree`, retaining every boundary row, even unnamed closing rows. Read count and relevance from the opening node. Close the innermost block even when its closing row repeats the opening name; attribute children by nesting. Verify expected counts independently from workbook opening rows: a name-indexed table can select a closing row and lose the count.

For an unnamed opening, consult the SurveyCTO reference and any supplied compiled definition or matched export for its identity. Workbook-only rehearsal uses a positional key for children. Disclose the unnamed opening; verify any coded count and disclose its omitted header until the export name is known.

Resolve ancestor and repeat relevance for each record and parent instance. A skipped repeat contributes no entries and is omitted from the structured parent.

- For an applicable fixed or answer-driven repeat, follow the workbook's count, including zero. A household size of four produces four members. Represent applicable zero as an empty list.
- For a genuinely open-ended repeat, use the researcher's requested count or range within the form's constraints. With no request, generate three entries per applicable parent, subject to those constraints. Disclose the default and any adjustment in the generation note.
- Generate the controls the form actually uses. If an “Add another?” answer follows each entry, three entries require Yes → Yes → No. For a repeat managed by an add button, add no answer column for it.
- If the count expression is contradictory or unresolved, identify the expression and its consequence. Label any generated scenario with its assumption. The three-entry default does not apply to an unresolved coded count.

Use the shared `../scripts/synthetic_repeats.py` helper; `resolve_repeat_count` applies literal, answer-driven and open-ended counts. Supply the form-specific calculation and relevance logic. Preserve the structured entries or reproduce them deterministically for verification, and include the helper and `synthetic_console_wide.py` in the reproduction bundle.

Calculate expected counts independently from workbook rules and controlling answers or saved open-ended choices. Pass the check to `check_repeat_counts(tree, interviews, expected_count)`. Its callback receives the record, parent, repeat path, one-based parent indices and workbook node. Never derive expectations from actual lists, filled CSV cells, count columns or header widths. Check every applicable and skipped repeat at every parent. Treat every diagnostic as a failure. Report each failure with the record key, repeat path, parent indices and expected and observed counts. Balanced totals do not excuse wrong nested counts.

After checking structured counts, use `verify_wide_projection` to compare the saved CSV with the ordered entries: repeat order, parents, emitted counts and unused slots. Preserve zero versus skipped. Repeat label columns appear only for indices reached by an exported record under that parent. Blank optional answers can belong to real entries; wide columns can outnumber a row's entries.

## Assign dataset and personnel identities

Use the shared `../scripts/synthetic_identity.py` helper and copy it into the reproduction bundle. Freeze a JSON plan with the material generation choices, output count, and seed. If no seed was requested, use the helper’s `DEFAULT_SEED` (0). Use `dataset_namespace(original_workbook_path, seed, resolved_plan, inputs=...)` and `record_key(namespace, one_based_index)`. Use path-free plan values and stable logical names for byte-hashed lookup inputs. Exclude machine paths, wall-clock run timestamps, source personnel values and generated IDs from the plan passed to the helper. Include choices that change the dataset, such as route frequencies, collection date and repeat limits. Save the namespace in `generation-manifest.json` as `namespace` and record the wide CSV filename and SHA-256 under `outputs_sha256`. Set both `KEY` and `instanceID` from the resulting key and reuse it for any parent references. Derive any child keys from their parent and repeat path/index. Keep the console columns and `uuid:` format.

Fictionalize all enumerator names, IDs and related account identifiers by default, including metadata. Read field types, labels, expressions and lookup links. An `enumerator` field and `enumerator-id()` or `enumerator-name()` are direct evidence. A differently named question can also select an interviewer through `search()`, a static choice list or a lookup key. Trace the selection to `pulldata()`, `choice-label()`, aliases, repeats, filters and assignments. Treat a location, crop, asset or other non-personnel code as ordinary data even when it is attached in the same way. Inspect each roster's columns and use meaning and relationships to choose which ones to change.

Use `fictional_roster(namespace, rows, id_column, label_column, ...)` on the personnel rows. It returns copies with fictional pairs. Use the resulting roster in generation and dependent calculations, with the same pair wherever that enumerator appears, including combined display fields and companion datasets. For numeric or constrained codes use `numeric_ids=True` for numeric equivalence and supply ordered `id_candidates` valid for the form, using the value representation expected downstream. If a filter uses an account column, identify it via `account_columns` and preserve assignment membership using fictional accounts. Keep ordinary filter attributes intact. Check related tables, roster membership, formats and hard-coded constraints. For a real source roster, preserve the original and produce a separate fictional working lookup, with consistent references. When a fixed list cannot admit disjoint codes, model and disclose a fictional working list and its local validation assumptions, or leave that path unmodeled and explain the limitation. Never silently reuse source codes or violate the coded constraints.

Keep personnel sources and original-to-fictional mappings private. Export only the fictional roster; use it for reproducibility where possible. Shareable data, notes, labels, examples and reproduction files must contain no source personnel names, IDs or crosswalk. Report aggregate overlap counts and exceptions without identities. Check working-roster membership, one-to-one ID/label consistency, zero overlap with original personnel names and IDs, and unrelated lookup values against their source.

## Render, verify and hand over

The 1 Dec 2026 probe deployed a name clash without a warning: the wide CSV had two `name_1` columns, holding `top` for the top-level question and `inner` for `name` in repeat `people`, round 1. Preserve column positions when inspecting such an export.

Use the [console-wide conventions](synthetic-console-wide.md) and record which are documented, matched export observations, or generation choices. The shipped optional helper at `../scripts/synthetic_console_wide.py` uses only Python's standard library. Copy the exact helper into the reproduction bundle if used. It flattens a survey tree and structured interview records. The generator must resolve constraints, relevance, calculations and supported field types before calling it.

For the helper, pass ordered survey row dictionaries to `form_tree`, and give `project` the tree, mapping of choice-list names to ordered stored codes, iterable of interviews and explicit export timezone. Ordinary groups share their enclosing record. Use dictionaries inside ordered repeat lists. Omit irrelevant fields and repeats. For a shown select-multiple left unanswered, include the field key with None or an empty string. In the independent CSV check, use the form’s relevance and repeat position to distinguish shown-but-empty from irrelevant, since both have an empty main cell. An applicable empty repeat is an empty list. Use calendar `date` objects for dates and aware `datetime` objects for datetime, start, end and SubmissionDate. Include the matching dataset-scoped synthetic instanceID and KEY, and the formdef_version metadata. Pre-resolve types, dynamic indicator choices and export exceptions if the helper cannot represent them. `project` returns layout and rows for `write_csv`. The helper writes whatever layout it is given: pass strftime patterns as `date_layout` and `datetime_layout` (for example `datetime_layout="%d-%b-%Y %H:%M:%S"`); left out, it writes its en-US default. Platform flags such as `%-d` do not work on Windows.

Save a resolved plan, seed, input identities and checksums, export locale and timezone, generation script, settings and needed support code. Include relative references to the original workbook and attachments or authorized local copies. Include the command and dependencies needed for a byte-identical regeneration without a second model planning step. Keep the helpers it uses beside the generator script and have the script put its own folder (from `__file__`) first on the import path before importing them, because the return pack puts the generator's files in one folder. Let the rerun command take the workbook, each attachment and the output folder as options (`--workbook`, `--attachment`, `--out`). For a generator that travels in a return pack, write the summary's rebuild command as run from the return pack's `generator/` folder, with the form at `../form/form.xlsx` and attachments under `../form/attachments/`, so one pack is built. A seed alone does not preserve generation decisions.

Give the user a reproduction command that runs in their environment and from a fresh checkout. It can rebuild into a temporary directory and compare each delivered artifact with the regenerated bytes. Name the differing artifact and exit unsuccessfully for a CSV or inventory mismatch, even if structural checks passed. A generated console CSV imitates a download. Consult the SurveyCTO skill about export times: the server keeps times in UTC and the console writes them in the downloader’s local zone. Use the requested zone or the one established for the reference download. If this computer represents the downloader, resolve its configured IANA zone name with the tools available. Save the IANA name and how it was established in the plan. On reproduction use the saved zone even on a different computer. Render each instant with that zone's rules for its date. If the chosen Python cannot load the name through `zoneinfo.ZoneInfo`, try the package runtime with its timezone data or include the data in the reproduction dependencies. An offset observed today does not identify a timezone.

Check the saved CSV independently against the coded form and assets. Confirm exact row count, unique keys, header ordering, applicable and skipped paths, representative relationship checks, realized repeat widths, date and time formatting, and blank cells. The date and time layout and zone follow the settings of the device the export is downloaded on, and no list of layouts is complete. Choose the layout to imitate from the tester's export of the form when there is one, reading its values yourself. Otherwise state the assumed layout in the generation plan and note. Compare with preserved matched console files where available. Reserve exact compatibility claims for the tested form, context and observations. See the [matched console observations](synthetic-console-wide.md#evidence-for-these-conventions) for repeat layout, choice indicators and recorded time differences. Preserve each instant's seconds.

Deliver a clearly named `synthetic_<form>_wide.csv` and a short summary with the row and column counts read from the finished file with `synthetic_console_wide.csv_shape(path)`, paths and edges covered, significant assumptions, verified checks and unresolved claims. Count cases as main cases and short variants, as [reporting](reporting.md#profiles-and-test-cases) defines them, with the numbers from the counts table. Keep synthetic provenance out of the CSV columns and visible in the filename and summary. Say that the records and representative metadata were generated for rehearsal. Link the reproduction files. Stata execution or live form behavior needs its own evidence.

## Confirm a generated sample by submission

When a tester asks for generated data and a test-only form is available, offer an optional confirmation of a few generated records. Deliver the generated file even when confirmation is unavailable or not wanted, labelled **not confirmed by submission**.

Choose a few existing generated records covering different branches, and say why each was chosen. Enter exactly their generated answers. Do not create new profiles, choose routine substitutes, repair a refused answer while entering it, or change an answer to make the case pass. Preserve the refusal and establish what was delivered to which deployed form before diagnosing the cause. A confirmed refusal of the generated record as specified is a generation finding. Offer to skip that record and continue the other approved records. Preserve its language and entry conditions. Keep the refused attempt and original generation output; a corrected generation and another live attempt need to fit the agreed scope.

Plan the existing Browser workflow before opening the form: target and deployed version, setup route, chosen rows and cases, the total number of entries and of submissions, no retries, private sign-in if needed, and the tester's export for matching, which may contain earlier test rows. Obtain one approval for that whole scope. A tester-supplied link supports submissions through [setup handoff](setup-handoff.md), including an empty `?caseid=`; identity may be observed or owner-confirmed, and the report says which. Keep an uncertain submission unresolved until reconciled before another is attempted. Follow [submission and export evidence](browser-exchange.md). Do not invent an ID or match a row from the answers being checked.

Use the local `synthetic_sample.py` helper optionally. It makes no server requests and does not decide branches or infer relevance. Prepare a JSON specification from the actual form and generation layout:

```json
{
  "records": [
    {"row_number": 1, "case_id": "G1"},
    {"row_number": 22, "case_id": "G2", "not_shown": ["services"]},
    {"row_number": 77, "case_id": "G3"}
  ],
  "entry_fields": [
    {"column": "age", "field_path": "respondent_age"},
    {"column": "services", "field_path": "services"}
  ],
  "not_confirmed": {
    "randomised_fields": [],
    "gps": [],
    "media": []
  }
}
```

These names and row numbers are examples. `entry_fields` maps each editable answer's generated column to the form field path, with an optional `instance` for repeats. Use the base answer column for a multiple-choice question, not its derived indicators. Include only respondent-entered fields: calculations are compared after saving, never typed. Blank generated answers remain blank; follow actual relevance instead of forcing hidden controls. Keep the generated answer; enter that same value in the rendering the control accepts, including a date picker, and record the rendering used. List repeat columns beyond each record's realised count under that record's `absent_instances` to omit their entry rows. If the deployed form requires a real enumerator, the tester names the entry to use in the approval; put the private column-to-value mapping in `enumerator_overrides` in the local spec. Only a cell whose entered value differs from the generated one is marked private, left out of the comparison and listed under `not_confirmed.enumerator`. A lookup the tester says is made up is compared like any other column; put the tester's own words on where each lookup came from as the spec's `lookup_provenance`, carried beside the comparison. Leave the real identity out of the report, the fictional CSV and materials for sharing.

Run `synthetic_sample.py prepare --generated GENERATED.csv --spec SAMPLE.json --out NEW_SAMPLE_DIRECTORY` with the runtime Python. It writes `cases/case-inputs.csv` and `sample-manifest.json`, binding chosen rows and exact inputs to the generated file hash. Check the CSV with the existing input checker. Use the same case table for the Browser cases and the shared attempt record.

For each selected row, list under `not_shown` the blank entry columns that the workbook and generated path show were hidden: “expected hidden, nothing to enter,” kept in the brief so an unexpected appearance can be noted. Use `deliberate_blank` for a known visible question deliberately left blank. A blank with neither designation carries `unspecified_blank`; inspect its relevance before interpreting it.

For a submission brief, use [the shared setup receipt](setup-handoff.md) and its reserve command with the case table, case ID and submission mode. The standalone brief-from-csv command creates a rehearsal. Keep the same table and the authorization for this run. Match actual record keys independently of the values under review.

For the separately approved sample, use the [phase export command](browser-exchange.md) and reuse its CSV for comparison.

After the export arrives, read its actual headers, settings and values. This local command records the raw differences and row associations:

```
synthetic_sample.py compare --generated GENERATED.csv --manifest NEW_SAMPLE_DIRECTORY/sample-manifest.json --export TEST_ONLY_EXPORT.csv --attempts RUN/attempts.jsonl --setup APPROVED_REQUEST.json --out NEW_COMPARISON.json
```

Pass `--setup` for each approved private request in a multi-link sample; without it, attribution stays unverified. Use `--export-key COLUMN` or `--delimiter ";"` to match the export. The private JSON and Markdown retain original cell strings, unique columns, row associations, other rows and attribution uncertainty. `missing_record` means no exported row matches a confirmed key; `ambiguous_record` means multiple rows or submissions share a key. Keep those cases open. Candidate values cannot establish identity, nor can a key alone tie another run's attempt to this sample. The helper gives no verdict.

Consult the SurveyCTO skill about export settings for server and review fields, versions, dates, numbers, select-multiples and repeats. Identify fields from the original form and generation plan; check repeat parents and indices. Reuse the [saved-record comparison and its mappings](saved-records.md) for select-multiples and month-year values.

For each difference, record the cells, interpretation and evidence:

- **Expected live or server value.** Examples include submission and interview times, keys, devices, review fields and the deployed version. Establish their role from the form and export. A study answer called `duration` is still an answer.
- **Equivalent answer, different representation.** Examples include 83 and 83.0 for a numeric field, an independently established date format, a `time` saved with seconds the answer did not have, or an unordered set of chosen codes. A difference the comparison can read both ways carries `written_differently` (and `read_with` for dates); pass `--time-format` for a layout it does not try itself. It does not judge whether they are the same answer: you do, with the SurveyCTO skill. Text identifiers and repeat positions can have different meanings.
- **Different answer or calculation.** When the data came from the same form, attributable record and delivered inputs, this is a generation finding. Identify the affected generated value or interpretation of the form and what needs correcting.

Omit `--attempts` to inspect raw differences only. If a supplied setup fails a recheck, the summary records the reason and retains the comparison. A matched sample is not proof of the whole file. If the evidence cannot distinguish these readings, leave the interpretation open and say what would settle it. Identify columns that occur in only one file and whether an absent comparable answer leaves a check open. An extra export row belongs to its own submission. Keep the count of confirmed submissions separate from attributable matched rows and value evidence. Report remaining limits for randomised fields, GPS and media. Deliver a summary with the generated data and reproduction materials.
