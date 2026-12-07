# Release notes

## Survey Tester Toolkit v0.4.25 (public beta)

7 December 2026.

This is the first public beta of the Survey Tester Toolkit, an agent skill that tests a SurveyCTO form in the browser with made-up respondents and generates made-up data in the wide CSV layout of a SurveyCTO export. It is the public edition (browser testing). The methods and the outputs will change during the beta.

| | |
|---|---|
| Version | 0.4.25 |
| Release ZIP | `survey-tester-toolkit-v0.4.25.zip` |
| SHA-256 | `cb63c2b87b117304193c6d96b892fddab6e56373c99759cbb805da557d4ea7f6` |
| Folder in the ZIP | `survey-tester-toolkit` (74 files and `PACKAGE-FILES.json`, which lists the SHA-256 of each) |
| Licence | Apache License 2.0 for the toolkit's own code; `NOTICE.md` in the skill lists the other components |

### What it needs

- Python 3.9 to 3.13 (3.9 and 3.12 are the tested versions).
- Internet access at first setup, which installs pinned packages into a folder of their own in your user application-data folder: openpyxl 3.1.5, et-xmlfile 2.0.0 and Markdown 3.9; on Python 3.9 also importlib-metadata 8.7.1 and zipp 3.23.1; on Windows also tzdata 2026.6.
- For entries in the web form, a browser the assistant can operate. The toolkit can also open a browser window of its own, which needs Node.js 18 or later, Google Chrome and playwright-core 1.59.1 (installed at setup). Python alone is enough for reports from the form definition and for generating data.
- The SurveyCTO agent skill, which the toolkit consults for how SurveyCTO forms behave.

### In this version

- The skill is named `survey-tester-toolkit`, and the ZIP unpacks to a folder of that name.
- The toolkit's own code is licensed under the Apache License 2.0.
- A form whose field name, list name, choice value or form ID has stray spaces, tabs or line breaks around it is now read, and the report can say which rows carry them. Before, the first such field name stopped the reading of the form.

### Known not to work yet

- **Windows.** Browser testing and offline generation were used on Windows 11 in beta testing, with the upload and the download done by hand. The toolkit's own browser window and recovery after an interruption are not yet confirmed on Windows.
- **Linux** is not tested.
- **Managed computers.** An organization may limit PowerShell or block installers. The toolkit's own browser window has not yet been tried on a managed Windows computer.
- **Fields the browser cannot fill.** A field that takes only a live photo, signature, recording, GPS reading or sensor value cannot be entered; the toolkit says so and offers a choice. Camera scanning of barcodes is not tested.
- **SurveyCTO Collect.** Only web forms are tested; behaviour that exists only in Collect on a mobile device is outside this version.
