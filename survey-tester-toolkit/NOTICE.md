# Survey Tester Toolkit: notice

**Survey Tester Toolkit v0.4.25, public edition (browser testing), a public beta: an agent skill for testing a SurveyCTO form in the browser with made-up respondents and for generating made-up data.**

The toolkit's own scripts, references and report assets are licensed under the [Apache License 2.0](LICENSE.txt). Copyright 2026 Dobility, Inc. (SurveyCTO)

This edition includes browser profile testing and synthetic data generation. `PACKAGE-FILES.json` hashes every delivered file.

Bundled unchanged: tomli 2.5.0 (MIT, licence in `scripts/tomli/LICENSE`), which reads configuration on Python 3.9 and 3.10.

Installed into the isolated runtime from pinned hashes (not vendored): openpyxl 3.1.5 and et-xmlfile 2.0.0 (MIT); Markdown 3.9 (BSD-3-Clause); on Python 3.9 importlib-metadata 8.7.1 (Apache-2.0) and zipp 3.23.1 (MIT); tzdata 2026.6 on Windows (Apache-2.0); playwright-core 1.59.1 (Apache-2.0). Python, Node.js and Chrome retain their own terms and must be available on the test computer.
