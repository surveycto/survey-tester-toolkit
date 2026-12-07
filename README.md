# Survey Tester Toolkit

The Survey Tester Toolkit is an agent skill for Claude that tests whether a SurveyCTO form definition behaves as its questionnaire intends. SurveyCTO validates a form definition when it is deployed, yet a valid form can still be wrong: a relevance expression can hide fields the analysis depends on, and a constraint can reject legitimate responses. The toolkit generates atypical but plausible respondent profiles, derives from the questionnaire the path each respondent should take through the form, and tests that expectation against the form's behavior. Survey teams receive a findings report, ranked by importance and referenced to fields in the form definition, with suggested corrections. The toolkit also generates synthetic data in the format of a SurveyCTO data export.

The toolkit was developed in collaboration with the World Bank's [Development Impact Evaluation (DIME)](#built-with-dime) department and is now available as a [public beta](#beta-status).

[Getting started](#getting-started) · [Features](#features) · [Feedback](#contributing-and-feedback)

## Beta status

The toolkit can be used on fielded and in-development forms today. Its methods and outputs will continue to change over the course of the beta.

### Available now

- Testing a form with respondent profiles, including entering and submitting a sample of profiles through the web form, in the Claude desktop app on macOS and Windows 11.
- Findings reports with suggested corrections.
- Reports derived from the form definition alone when no browser is available.
- Synthetic data in the wide CSV format of a SurveyCTO data export.

### Under development

- Profile selection. Results improve markedly when the survey team specifies priority modules, outcomes or situations.
- Throughput. A test that includes browser submissions currently takes about 45 to 90 minutes, most of it spent completing the web form.
- Consistency between runs, which we have not yet measured.

### Planned

- An express mode that fills every field with values that satisfy its constraints, fast enough to run on each version of a form.
- Greater reliance on simulated data, with browser submissions reserved for questions that depend on how SurveyCTO's form engine behaves.

Feedback from beta users will determine our priorities. See [Contributing and feedback](#contributing-and-feedback).

## Features

- **Respondent profiles.** Claude generates profiles of hypothetical respondents the study could encounter, each selected to probe a point where the form may fail to capture their circumstances: large rosters in repeat groups, respondents at eligibility boundaries, or uncommon combinations of answers. It first reviews the form definition and ranks its risks. Survey teams can set the focus of a test or supply profiles of their own.
- **Expected pathways from the questionnaire.** For each profile, Claude records the answers the respondent would give and the path those answers should produce: which fields should be relevant and which values should satisfy their constraints. These expectations are derived from the questionnaire and study documents before the form's expressions are examined, so that the form is never tested against itself.
- **Guided browser test submissions.** With the survey team's approval, Claude enters a sample of profiles in the form's web form and records its behavior. SurveyCTO's form engine evaluates relevance, constraints and calculations as it would in the field, and the resulting test submissions are valid SurveyCTO data. The team approves the test plan in advance, including the number of submissions, and signs in to the server itself.
- **Verification of saved data.** After test submissions, Claude compares the exported data with the values entered, to identify values that were lost or saved differently from what was intended.
- **Findings reports.** Differences between the expected pathway and the form's behavior are the findings. The report opens with a summary, then lists suggested corrections in order of importance, each referenced to a field name and its row in the form definition. It distinguishes decisions that only the survey team can make, states what passed, and states what was not tested. The survey team determines whether each fault lies in the form definition, the questionnaire or the simulation.
- **Synthetic data.** Claude plans synthetic records from the form definition, generates a dataset in the wide CSV format of a SurveyCTO data export, and checks its structure. Teams can use it to prepare cleaning, high-frequency checks and analysis code before fieldwork.
- **Run records.** Each report records the toolkit version, the form version tested and the time taken at each stage, so that runs can be compared and a form can be retested after corrections.

## Getting started

### Requirements

- The [Claude desktop app](https://claude.ai/download), with access to Claude Code.
- The [SurveyCTO agent skill](https://github.com/surveycto/surveycto-agent-skill).
- Python 3.9 to 3.13. Claude checks for this during setup.
- A SurveyCTO server on which you can deploy a form for testing.

### Inputs

- The form definition: the exact `.xlsx` file you deployed, with its attachments, such as pre-load CSV files, media and field plug-ins.
- The questionnaire, where available. This is the reference against which the form is tested. Without it, Claude can only infer the researchers' intent from the form definition itself.
- Study documents, such as the study design or enumerator training manual, where available.
- The modules, outcomes or situations of greatest concern. Claude asks for these if they are not provided.

### Running a first test

1. Download the latest ZIP from the [Releases](https://github.com/surveycto/survey-tester-toolkit/releases) page and unzip it. It contains one folder, `survey-tester-toolkit`, which is the skill.
2. Deploy the form in a test group on your server. Replace any pre-loaded data, whether attached CSV files or server datasets, with fictitious records.
3. Create a working folder for the test, and copy the `survey-tester-toolkit` folder into its `.claude/skills/` folder. Install the skill per project rather than globally, so that each test starts from a clean state.
4. Copy the form definition, its attachments and any study documents into the folder. Add nothing else, as Claude reads every file in the folder.
5. In the Claude desktop app, start a Claude Code session in that folder on your own computer, not in the cloud, and enter:

```
Use /survey-tester-toolkit to test the form in this folder. Use the other files here as its attachments and study documents. I've deployed this form, unchanged, in my test group. Don't open the web form until I approve the plan.
```

6. Claude identifies the files it will use, summarizes what the study appears to be about, names the areas most worth testing, and asks where to focus. It then proposes a test plan for your approval.
7. Review the report, beginning with the summary.

To generate synthetic data:

```
Generate synthetic records for this form as a SurveyCTO wide CSV export. Tell me which situations the records cover.
```

Unless a number is specified, the first run produces 20 records.

### Data protection and approvals

- Use fictitious data only. No real respondent data should enter a test.
- Never give Claude a password. If the server requires a sign-in, complete it yourself in the browser.
- If the browser cannot run or an installation is blocked, choose one of the options Claude presents. Do not install additional software or accept a workaround.

## Built with DIME

The Survey Tester Toolkit was developed by SurveyCTO in collaboration with the World Bank's [Development Impact Evaluation (DIME)](https://www.worldbank.org/en/research/dime) department. DIME's research teams field large, complex surveys in many countries, and the collaboration began from a problem we share with them.

High-quality survey data depends on well-designed questions and on accurate programming of the form. Field pilots are expensive and logistically complex, and are often administered to respondents who differ from the population of interest, so much of the testing of a form takes place at a desk. Desk testing is feasible for every survey, but it is difficult to do systematically. Testers are primed by what they expect the form to do and tend to follow its primary path, so less common branches receive little scrutiny, and the errors in them emerge during fieldwork, where they cost interviews and rework.

Large language models offer a way to augment that review. Simulated respondents can be chosen for circumstances that test the form's assumptions, and a model can judge whether the form's behavior matches what the questionnaire intends, while SurveyCTO's form engine determines what the form actually does. DIME researchers tested early versions of the toolkit on forms they had designed and fielded, and their assessments of the findings shaped how it selects respondent profiles and reports its results. We are grateful for their contributions.

The toolkit is applicable to any SurveyCTO form.

## Limitations

- The toolkit has been developed and tested primarily in the Claude desktop app on macOS and Windows 11. It may work in other environments that support agent skills, but we have not tested them.
- Only web forms are tested, not SurveyCTO Collect on a mobile device.
- Simulated respondents interpret every question as intended, so the toolkit cannot assess comprehension problems or interview length.
- Respondents answer from the form's choice lists, so a true answer that matches none of the choices goes undetected. Choice lists warrant separate review, particularly for self-administered surveys.
- Reports produced without a browser predict the form's behavior from its expressions. Those findings have not been verified in the web form.
- Results depend on the profiles selected and may vary between runs. A report without findings applies only to the cases tested.
- The toolkit complements expert review and field piloting. It reduces the programming errors a pilot must catch, but a pilot remains necessary to test real respondents, translations, interview length and logistics.

## Contributing and feedback

To suggest an improvement or report a problem, please [open a GitHub issue](https://github.com/surveycto/survey-tester-toolkit/issues).

If you would like to take part in testing during the beta, write to us at [support@surveycto.com](mailto:support@surveycto.com), and we will send you our testing instructions.

## License

The toolkit's own code is released under the [Apache License 2.0](LICENSE). Components installed during setup retain their own licenses.

Developed by [SurveyCTO](https://www.surveycto.com).
