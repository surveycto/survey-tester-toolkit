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

- Profile selection. Beta testers found the results more useful when the survey team named priority modules, outcomes or situations.
- Throughput. A test that includes browser submissions currently takes about 45 to 90 minutes, most of it spent completing the web form.
- Consistency between runs. Repeated runs on the same form do not find identical sets of problems, and we are measuring how much they differ.

### Planned

- An express mode that fills every field with values that satisfy its constraints, fast enough to run on each version of a form.
- Greater reliance on simulated data, with browser submissions reserved for questions that depend on how SurveyCTO's form engine behaves.

Feedback from beta users will determine our priorities. See [Contributing and feedback](#contributing-and-feedback).

## Features

- **Respondent profiles.** Claude generates profiles of hypothetical respondents the study could encounter, each selected to probe a point where the form may fail to capture their circumstances: large rosters in repeat groups, respondents at eligibility boundaries, or uncommon combinations of answers. It first reads the form definition and names the areas most worth testing. Survey teams can set the focus of a test or supply profiles of their own.
- **Expected pathways from the questionnaire.** For each profile, Claude records the answers the respondent would give and the path those answers should produce: which fields should be relevant and which values should satisfy their constraints. Where a questionnaire or study documents are supplied, these expectations are derived from them before the form's expressions are examined, so that the form is not tested against itself.
- **Guided browser test submissions.** With the survey team's approval, Claude enters a sample of profiles in the form's web form and records its behavior. SurveyCTO's form engine evaluates relevance, constraints and calculations as it would in the field, and the resulting test submissions are valid SurveyCTO data. The team approves the test plan in advance, including the number of submissions, and signs in to the server itself.
- **Verification of saved data.** After test submissions, the team downloads an export of the test data and Claude compares it with the values entered, to identify values that were lost or saved differently from what was intended.
- **Findings reports.** Differences between the expected pathway and the form's behavior are the findings. The report opens with a summary, then lists suggested corrections in order of importance, each referenced to a field name and its row in the form definition. It distinguishes decisions that only the survey team can make, states what passed, and states what was not tested. The survey team determines whether each fault lies in the form definition, the questionnaire or the simulation.
- **Synthetic data.** Claude plans synthetic records from the form definition, generates a dataset in the wide CSV format of a SurveyCTO data export, and checks its structure. Teams can use it to prepare cleaning, high-frequency checks and analysis code before fieldwork.
- **Run records.** Each report records the toolkit version, whether the deployed form matched the copy prepared for the test, and the time taken at each stage, so that runs can be compared and a form can be retested after corrections.

## Getting started

### Requirements

- The [Claude desktop app](https://claude.ai/download), with access to Claude Code.
- The [SurveyCTO agent skill](https://github.com/surveycto/surveycto-agent-skill).
- Python 3.9 to 3.13. Claude checks for this during setup.
- Internet access during the first setup. Claude tells you what it will install, then installs a small set of pinned Python packages into a folder of their own, outside your project.
- For web form entries, a browser that Claude can control, such as the desktop app's built-in browser. The toolkit can also open a browser window of its own, which needs Google Chrome and Node.js 18 or later. Without a browser, the report is derived from the form definition alone.
- A SurveyCTO server on which you can deploy a form for testing.

### Inputs

- The form definition: the exact `.xlsx` file you deployed, with its attachments, such as pre-load CSV files, media and field plug-ins.
- The questionnaire, where available. This is the reference against which the form is tested. Without it, Claude can only infer the researchers' intent from the form definition itself.
- Study documents, such as the study design or enumerator training manual, where available.
- The modules, outcomes or situations of greatest concern. Claude asks for these if they are not provided.

### Running a first test

1. Download the latest ZIP from the [Releases](https://github.com/surveycto/survey-tester-toolkit/releases) page and unzip it. It holds one folder, `survey-tester-toolkit`, which is the skill.
2. Deploy the form in a test group on your server. Replace any pre-loaded data, whether attached CSV files or server datasets, with fictitious records.
3. Create a working folder for the test, and copy the `survey-tester-toolkit` folder into its `.claude/skills/` folder, beside the SurveyCTO agent skill. Install the skill per project rather than globally, so that each test starts from a clean state.
4. Copy the form definition, its attachments and any study documents into the working folder. Add nothing else, as Claude reads every file in the folder.
5. In the Claude desktop app, start a Claude Code session in that folder on your own computer, not in the cloud, and enter:

```
Use /survey-tester-toolkit to test the form in this folder. Use the other files here as its attachments and study documents. I've deployed this form, unchanged, in my test group. Don't open the web form until I approve the plan.
```

6. On first use, Claude checks the computer, tells you what the toolkit needs and installs it.
7. Claude identifies the files it will use, summarizes what the study appears to be about, names the areas most worth testing, and asks where to focus. It then proposes a test plan for your approval.
8. Review the report, beginning with the summary.

To generate synthetic data:

```
Generate synthetic records for this form as a SurveyCTO wide CSV export. Tell me which situations the records cover.
```

Unless a number is specified, the first run produces 20 records.

To try the toolkit before using a form of your own, the [`example`](example) folder holds a short household form, its pre-load CSV file and its paper questionnaire. All of its data is fictitious.

### Data protection and approvals

- Use fictitious data only. No real respondent data should enter a test.
- Never give Claude a password. If the server requires a sign-in, complete it yourself in the browser.
- If the browser cannot run or an installation is blocked, choose one of the options Claude presents. Do not install additional software or accept a workaround.

## Built with DIME

The Survey Tester Toolkit was developed by SurveyCTO in collaboration with the World Bank's [Development Impact Evaluation (DIME)](https://www.worldbank.org/en/research/dime) department [TO CONFIRM with Roshni: the name they prefer, here and in the second paragraph of this page. The linked page is now titled "Development Impact Group"]. DIME's research teams field large, complex surveys in many countries, and the collaboration began from a problem we share with them.

High-quality survey data depends on well-designed questions and on accurate programming of the form. Field pilots are expensive and logistically complex, and are often administered to respondents who differ from the population of interest, so much of the testing of a form takes place at a desk. Desk testing is feasible for every survey, but it is difficult to do systematically. Testers are primed by what they expect the form to do and tend to follow its primary path, so less common branches receive little scrutiny, and the errors in them emerge during fieldwork, where they cost interviews and rework.

Large language models offer a way to augment that review. Simulated respondents can be chosen for circumstances that test the form's assumptions, and a model can judge whether the form's behavior matches what the questionnaire intends, while SurveyCTO's form engine determines what the form actually does. DIME researchers tested early versions of the toolkit on forms they had designed and fielded, and their assessments of the findings shaped how it selects respondent profiles and reports its results. We are grateful for their contributions. [TO CONFIRM with Roshni: names, if they would like to be named.]

The toolkit is applicable to any SurveyCTO form.

## Limitations

- The toolkit has been developed and tested primarily in the Claude desktop app on macOS and Windows 11. It may work in other environments that support agent skills, but we have not tested them.
- On a managed computer, security settings can block the browser or the installation the toolkit needs. The report is then derived from the form definition alone.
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

The toolkit's own code is released under the [Apache License 2.0](LICENSE). Components installed during setup retain their own licenses, which the skill's `NOTICE.md` lists.

Developed by [SurveyCTO](https://www.surveycto.com).
