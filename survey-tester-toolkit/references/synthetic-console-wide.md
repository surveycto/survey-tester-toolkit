# SurveyCTO server-console wide CSV

Use supplied Export-tab options when available. For console times use the local zone of the computer that would download the file. Establish its IANA name as described in [generation planning](synthetic-generation.md) and save it in the plan. Use an explicit IANA export timezone independently of the synthetic collection clock. Keep evidence for each option and use the following conventions for the all-fields wide form-submission CSV.

- Use UTF-8 without BOM, commas with minimal double-quote escaping, LF record separators, and no terminal newline in the demonstrated profile.

- Put SubmissionDate first, stored form fields in form order, then instanceID, formdef_version and KEY. Omit display-only notes. Preserve stored calculations and applicable metadata. Use equal synthetic UUIDs for instanceID and KEY and preserve them on reruns.

- Keep full field paths in the layout inventory. Flatten ordinary groups and append one-based repeat indices outermost first. Emit repeat instances in order. Derive width for each nested block from this export's population at that parent index.

- For repeats with a literal or calculated XLSForm repeat_count, emit group_count immediately before that repeat's value block. Append enclosing repeat indices to the count header. Count actual generated instances. Leave the count blank for a skipped repeat or absent enclosing parent. Represent an applicable empty instance list as 0. This last rule is a model convention pending a matching fixed-zero console record. Omit the count column for user-controlled repeats in this layout.

- For the all-fields form-submission CSV, keep space-separated select-multiple codes in the main field and emit field_code indicators in choice order. A minus sign in a choice code is written as an underscore, so a list of 1, 2, -91 gives `symptoms_1`, `symptoms_2`, `symptoms__91`, and `symptoms__91_1` in the first instance of a repeat (seen in one SurveyCTO Desktop wide export from 2021; not yet confirmed on a current server download). A shown field with no selection has an empty main cell and zero for every indicator. An irrelevant field or absent repeat position has empty cells throughout. Keep lookup values as stored codes.

- The date and time layout follows the settings of the device the export is downloaded on. Use the layout read from the tester's reference export, passed to the helper as a pattern. Layouts seen so far, as examples: MMM d, yyyy h:mm:ss AM/PM (en-US, the helper's default), d MMM yyyy, h:mm:ss AM/PM, and dd-MMM-yyyy HH:mm:ss. Convert aware datetime instants to the export zone and render them without a zone suffix. Preserve seconds. Record any unexpected live value difference without changing the frozen answers or weakening the comparison.

- Check the export against original matched bytes when available. Qualify any route, form feature, or output option outside the matched evidence. Keep server keys and metadata private. Keep Stata execution separate from CSV structure checks.

## Evidence for these conventions

One test compared five cases with matched all-fields wide CSV exports of approved submissions in en-US and Africa/Lusaka. It showed count columns for coded repeats and no count column for user-controlled follow-ups. Browser entry differed by 11–58 seconds in four active cases. The cause remains open.

A random-question-order test matched two submissions to the console’s all-fields wide CSV (en-US, Africa/Lusaka). One respondent selected a single option, and one saw the question and advanced without selecting any. The repeated question’s irrelevant positions had empty indicators in both rows. Apply this evidence to form-submission exports using that layout. For downloads of published server datasets, use the mapped dataset columns.
