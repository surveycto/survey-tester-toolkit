# Guided setup

The package is self-contained. `edition.json` says which edition is installed and which routes it contains; `PACKAGE-FILES.json` lists every file with its SHA-256 and records the package version.
The browser tools and local readers are in `<skill>/scripts`.
Standard packages are installed once into an isolated runtime from the locks in `<skill>/runtime`.
Never search for developer checkouts, trial folders, earlier runs or hand-written configuration.

## Keep credentials and server activity separate

Separate local inspection, public knowledge queries, file uploads to a remote inspection service and activity against the configured study server, and respect the authorization applicable to each.
Keep credentials, cookies and tokens out of outputs, prompts, logs, captures and generated files.
Sign-in happens privately with capture suspended until hand-back.
Use the [browser host safeguards](browser-host.md).
If an exposure occurs, stop live work, notify the user without repeating the value, and leave rotation to the user.
Keep rotation status unknown until confirmed and require confirmation before any future live retry.
Local redaction does not clear host transcripts.

## Start here

Prepare the form, its assets and expectations. Choose a [setup route](setup-routes.md) before asking for credentials or server access:

- **Browser-assisted setup** is the default. Use the tester’s configured browser. Suspend sensitive capture for sign-in, wait for hand-back and inspect the actual page. Continue within the approved scope. If a step is unavailable, use another [supported route](browser-execution.md#when-a-browser-route-fails) that preserves the approved scope, private sign-in and interview identity, such as the [packaged desktop host](browser-host.md). For a blocked download, an existing scoped CSV may finish the report.
- **User-prepared link** uses the supplied deployment and its scoped identity and settings evidence. Keep observed facts separate from owner-confirmed facts.

For either browser setup route use the [shared handoff](setup-handoff.md) and the same case notes, attempt ledger and report.
The journal coordinates sessions sharing the target state and remembers uncertain actions across restarts.
Let it reserve the operation before a possible write.
If busy or interrupted, inspect the existing evidence and continue independent work; a fresh browser does not resolve a possible save.
Check the local installation with `"<setup python>" "<skill>/scripts/setup.py" check --project "<project>" --no-launch` if the desktop browser is launched separately.
No saved account or connection file is required for an approved tester-supplied link, including explicitly approved submissions.
Offline preparation can proceed while live authorization is pending.

## Before the plan

At setup, before writing the plan, find out which browser routes are usable on this computer and tell the tester in a sentence or two. In order of preference:

1. **A browser already connected to the assistant.** Look at the browser tools this session has and whether one can open and operate a page. When one can, use it, and do not ask the tester to install Node.js or Chrome.
2. **The packaged window**, when `setup.py check` gives `browser_routes.packaged_window` as `usable`. On Windows run `setup.py browser-host folder-check PROJECT` as well.
3. **Entry by hand**: the tester enters each case from an entry sheet.
4. **None**: say so now. The profile test can still [finish without the browser](reporting.md#finish-a-profile-test-without-the-browser).

When no browser is connected, find out what the application the tester is using offers for browsing, and explain in plain words what they can switch on there. Say that this avoids installing anything. Describe what this host actually offers; if you cannot tell, say that, and ask whether its settings mention a built-in browser or browser control. Offer the packaged window, and anything it would need installed, only after that.

Then run `run_record.py readiness --run RUN --usable ...`, naming the routes that are usable here now (`connected_browser`, `packaged_window`, `by_hand`; leave `--usable` out when none is), with `--assistant` for the name the tester knows you by. It records the answer. When no browser can be driven from this session it prints the message to give the tester before the plan: what the situation is, that nothing was entered or submitted, that the test can be completed without the web form step and what that produces, and the choices. Give it in its words or plainer ones, after explaining what they can switch on. The tester chooses whether to carry on or to set up a browser first. Wait for the answer, never choose for them, and record it with `run_record.py choice --run RUN finish` (or `by_hand`, `fix_browser`). When they carry on with no browser, `browser_route` is `none`, and the plan then says that the cases will not be run in the web form unless a route becomes available.

**Where the session is running.** Look at what the host reported to this session about its own environment: on the tester's computer, or in a cloud or remote environment, with or without a link to the tester's computer. Record it at `run_record.py start` (or `details`) with `--location testers_computer` or `--location cloud_or_remote`, and `--location-from reported_by_host`. Use only what the host reports, or what the tester has already said (`stated_by_tester`). Never work it out from an operating system, a folder, a product name or a menu path, never guess, and do not ask the tester: what is not known is written as "not recorded". When the session is known not to be on the tester's computer, the command prints a notice. Give it to the tester before the plan, in one or two plain sentences: such a session may not be able to open the form's website, a new session on their own computer avoids that, and the test can otherwise be completed without the web form step. Then carry on with what they choose. It is a notice, never a block.

The plan states which route the cases will use: put `browser_route` (`connected_browser`, `packaged_window`, `by_hand` or `none`) in CAPABILITIES.json and the plan shows it. If the route fails later, [offer only the supported choices](browser-execution.md#when-a-browser-route-fails).

## Run record and times

At setup run `run_record.py start --run RUN` once. First look at what this session was already told about itself: the application it runs in, and the model and effort in use. Add `--host`, `--model` and `--effort` for what that gives, and `--location` for [where the session runs](#before-the-plan), each with where it came from (`--host-from`, `--model-from`, `--effort-from`: `reported_by_host`, `stated_by_tester` or `stated_by_model`). Leave out what is not known (`details` with the same options fills a gap later): it is written as "not recorded". Never guess and do not stop to ask the tester. When a session goes on with an earlier run folder, add `--continued` and give the stage it starts in with `--stage`. Add `--repeats "..."` only if the tester says this run repeats an earlier one.

At each stage boundary run one stamp: `run_record.py stage --run RUN planning`, then `browser`, `comparison`, `report` and `return_pack` (for generation: `write_generator`, `generate`, `check_file`), and `end` after the last one. Run it before the work of that stage begins, not when its files are written. Each stamp ends the stage before it. Around every question that the tester must answer or a step they must do, run `run_record.py wait --run RUN plan_approval` (or `sign_in`, `export`, `entry_by_hand`, `other`) and `run_record.py resume --run RUN` as the first command when they answer. These are separate figures in the report, so working time and elapsed time can both be given.

Stamps come from the computer's clock when the command runs. Never estimate one or add it afterwards; a missing one is written as "not recorded". Timing never pauses or changes a run: if a stamp fails, go on.

## What the user supplies and what setup resolves

| The user supplies | Setup resolves |
| --- | --- |
| The XLSForm and any lookup files or study documents | Package components, relative to the installed package (it can be moved) |
| SurveyCTO server name | The isolated runtime: Python packages and `playwright-core` from hashed locks |
| Optional: test-form naming preference (default prefix `test_`) | Shared target state for the setup journal |
| Approval to install standard software if missing | Readiness by capability, with the next action for each gap |

Ask only for the left-hand column, in ordinary words, and only what is missing. Use documented defaults for everything else.

## Steps

Use the tools available here to verify the ZIP’s SHA-256 against the supplied checksum (hexadecimal case does not matter), extract the skill, and copy any project inputs. Use absolute, quoted paths in the examples. `<skill>` is this skill's directory and `<project>` the user's project folder.

Find Python 3.9 or later with the tools available on this system, and use what is there without asking for a newer one. If several interpreters are installed, prefer a tested version (3.9 or 3.12). If there is no Python at all, or none from 3.9 on, recommend 3.12 and ask the tester before installing anything, from the sources [below](#where-software-comes-from). Substitute its path for `<setup python>` below. Setup uses that interpreter and reports its path and version.

1. **Check.** `"<setup python>" "<skill>/scripts/setup.py" check --project "<project>"`. Add `--no-launch` to skip the local headless Chrome launch.
2. **Install** when `runtime_not_installed` (or an installation category) is reported.
Say what will happen: locked packages are downloaded from PyPI and npm into `runtimes/` inside the user's application-data folder for this package, nothing global changes.
Then run `"<setup python>" "<skill>/scripts/setup.py" install`.
Setup installs and checks the Python runtime first. If the optional packaged browser cannot be installed, the ready Python tools and configured browser remain available. Use `--skip-browser` to omit the packaged launcher. Install Node and Chrome only if you need that launcher.

### Where software comes from

Software comes from the default registries (PyPI and npm for the locked packages, and the publisher's own installer for Python, Node.js or Chrome), or from a mirror or cache that the tester's organisation provides: pass it with `setup.py install --wheelhouse DIR --npm-cache DIR`, or use the organisation's proxy and certificate settings (for example HTTPS_PROXY, PIP_CERT and NODE_EXTRA_CA_CERTS) with TLS verification left on. Never use a third-party mirror, a portable download or anything that needs administrator rights. When installation is blocked (the registry cannot be reached, an administrator prompt appears, or a policy refuses the installer), do not look for another way to install. Say in one sentence what is blocked. Before the plan, record the routes that work without it with `run_record.py readiness`; once the browser stage has begun, use `run_record.py stop --cause window_did_not_start --route packaged_window`. Give the tester the message it prints and its choices, and wait for their answer. The tester or their IT may install the software themselves. Carry on with the work that does not need it.
3. **Re-check** and continue.
Report setup status by capability.
Prepare cases, profiles, plans and offline reports while anything live remains pending.

## Local runtime setup

Follow guided setup. In short:

1. Run `"<setup python>" "<skill>/scripts/setup.py" check --project "<project>"`. It reports readiness by capability and the next action for each gap, with categories `missing_software`, `installation`, `configuration`, `component_integrity`, `blocked_state` and `execution`. Local checks never read credentials or contact a server.
2. If the runtime is missing, tell the user in one sentence what will be installed and where (locked Python packages and `playwright-core` into an isolated runtime in their user application-data folder; no global changes), then run `setup.py install`. If Python is missing or unsupported, relay the reported installation advice. Relay the advice for Node or Chrome only when no browser is connected to the assistant and the tester wants the packaged window. Continue the work that does not need them.
3. Use the runtime Python reported by setup for every later Python stage. `setup.py python --role ROLE --path-only` prints only its path, for use in shell commands. For offline workbook reading and generation, an available interpreter with the needed packages is sufficient. Record which interpreter was used. Run every packaged script the same way, from any working directory, with both paths quoted: `"<runtime python>" "<skill>/scripts/NAME.py" ...`. Isolated mode (`-I`) also works. Scripts write nothing into the package folder.
Never ask for or accept a password in chat. Sign-in is private in the browser.

Readiness is separate per capability: case preparation, reporting, browser preparation and browser execution.
Missing live setup never blocks offline preparation.
An unresolved access marker in the shared state blocks browser launches for that target from every project until it is resolved.

## Readiness categories

| Category | Meaning | Typical action |
| --- | --- | --- |
| `missing_software` | A required component is missing; check which capability is affected | Install the named software from an [allowed source](#where-software-comes-from), then `setup.py install` |
| `installation` | The isolated runtime is incomplete or failed to install | Read the install log; rerun `setup.py install --reinstall` |
| `component_integrity` | A vendored file differs from the package inventory | Reinstall the package from the verified ZIP |
| `blocked_state` | An unresolved access marker for this target | Resolve the earlier window's restoration before any browser launch |
| `execution` | A local probe or Chrome launch failed (for example host sandbox restrictions) | Fix the host restriction; never treat it as authentication |

Local readiness never reads credentials. Sign-in takes place privately in the approved browser.

Each check also has `kind`: `setup_state` for expected first-install states (`configuration_required`, `runtime_not_installed`, `playwright_not_installed`, `account_profile_unavailable`, `group_selection_pending` and similar) and `failure` for everything else. Report setup states as steps still to do, not as failures; the check result lists them under `setup_states` and `failures`.

## Capabilities

`setup.py check` and `discover.py` report readiness by capability. Browser preparation remains available without a browser launch.

For browser-assisted setup, the local check can see the packaged launcher. The agent can see the browser tools offered by its own host. Resolve `configured_browser: check_via_host` from the capabilities needed by the proposed case, before the plan and without opening the study server. Pass the observed result to route planning. The plan says what is known now (a browser can be driven from here) and what is not yet known (whether it can open the form's website), which is first seen after approval.

## Locations and overrides

- Per-user home: `SCTO_SFC_HOME`, else the platform default (macOS `~/Library/Application Support/surveycto-study-form-check`, Linux `$XDG_DATA_HOME/surveycto-study-form-check`, Windows `%LOCALAPPDATA%\surveycto-study-form-check`).
It holds `runtimes/` and `state/`.
- The browser setup journal retains unresolved writes and restoration evidence for the target across runs.

## Carry the runtime forward

Use `setup.py python --role preparation_runtime|reporting_runtime` (or `discover.py --python-for ROLE`) to obtain the runtime interpreter; check the exit status and quote the path.
The default output is JSON (`python` key); add `--path-only` to print only the path for shell use.
Use the configured runtime for live commands. An available Python may handle offline workbook reading and generation; disclose its version.

Use the setup receipt to bind target and version, recording observed and owner-confirmed claims separately. No saved account is needed.

## Platform status

The release checks run on Apple silicon macOS.
On Windows 11, browser profile testing and synthetic generation were used in beta testing, with manual upload and download.
The toolkit's own browser window and interruption recovery are not yet confirmed on Windows.
A route excluded from the installed edition is reported as `not_included`.
The runtime includes Windows timezone dependencies.


### Installing on a managed computer

An organization may limit PowerShell or block installers. The packaged window's [folder check](browser-host.md#the-folder-check-on-windows) is written to run under PowerShell Constrained Language Mode and, where it cannot run at all, testing continues with a note. This has not yet been tried on a managed Windows computer.

Python preparation and reporting install first. The configured host browser works without Node or the packaged browser. Use `setup.py install --skip-browser` for a Python-only installation. If the packaged browser dependency cannot install, continue using the Python runtime and configured host browser.

Use `SCTO_SFC_HOME` for a writable private application-data directory. Keep that directory consistent when resuming a run. On a managed network the [sources above](#where-software-comes-from) apply: ask IT for the approved certificate file or dependency cache if the default installer cannot connect.
