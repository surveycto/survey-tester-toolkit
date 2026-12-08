# How the Survey Tester Toolkit works

The [README](README.md) describes what the toolkit gives you. This page describes how it gets there, in the order a test runs.

## Respondent profiles

Claude generates profiles of hypothetical respondents the study could encounter, each selected to probe a point where the form may fail to capture their circumstances: large rosters in repeat groups, respondents at eligibility boundaries, or uncommon combinations of answers. It first reviews the form definition and ranks its risks. Survey teams can set the focus of a test or supply profiles of their own.

## Expected pathways from the questionnaire

For each profile, Claude records the answers the respondent would give and the path those answers should produce: which fields should be relevant and which values should satisfy their constraints. Where a questionnaire or study documents are supplied, these expectations are derived from them before the form's expressions are examined, so that the form is not tested against itself. Without them, expectations are inferred from the form's own wording, and the report says so.

## Guided browser test submissions

With the survey team's approval, Claude enters a sample of profiles in the form's web form and records its behavior. SurveyCTO's form engine evaluates relevance, constraints and calculations as it would in the field, and the resulting test submissions are valid SurveyCTO data. The team approves the test plan in advance, including the number of submissions, and signs in to the server itself.

## Verification of saved data

After test submissions, the team downloads an export of the test data and Claude compares it with the values entered, to identify values that were lost or saved differently from what was intended.

## Findings reports

Differences between the expected pathway and the form's behavior are the findings. The report opens with a summary, then lists suggested corrections in order of importance, each referenced to a field name and its row in the form definition. It distinguishes decisions that only the survey team can make, states what passed, and states what was not tested. The survey team determines whether each fault lies in the form definition, the questionnaire or the simulation.

For example, a finding can come from any of the three sources:

- **The form definition**. The questionnaire asks the livestock module of every household that owns animals. In the form, the relevance expression for that module looks for a code of 1, but the choice list codes "yes" as 2, so the module is skipped for every owner. The fix goes in the form definition.
- **The questionnaire**. The questionnaire skips the employment module for respondents under 16, while the study design defines working age as 15 and over. The form follows the questionnaire exactly, so 15-year-olds are never asked about work. The fix goes in the questionnaire, and then in the form.
- **The simulation**. Claude creates a farmer with 25 plots and reports that the constraint capping plots at 10 rejects a real answer. The study samples only smallholders, so no respondent could report 25 plots. The profile was the problem, so the finding is withdrawn.

## Synthetic data

Claude plans synthetic records from the form definition, generates a dataset in the wide CSV format of a SurveyCTO data export, and checks its structure. Teams can use it to prepare cleaning, high-frequency checks and analysis code before fieldwork.

## Run records

Each run records the toolkit version, whether the deployed form's ID and version matched the copy prepared for the test, and the time taken at each stage, so that runs can be compared and a form can be retested after corrections.
