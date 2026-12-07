# Component pins and verification

`edition.json` names the edition.


## Package integrity

Identity is the file bytes: `PACKAGE-FILES.json` lists the SHA-256 of every packaged file and setup checks it.

Standard packages are not vendored: `runtime/requirements.lock` (hashed, installed with `--require-hashes`) and `runtime/node/package-lock.json` (`playwright-core` 1.59.1 with integrity hash, installed with `npm ci`).
