# SurveyCTO knowledge: MCP first, local fallback

Sources, in order of use for interpretation:

1. **SurveyCTO MCP, credential-free tools** when the host offers them: `get_surveycto_mcp_capabilities`, `kb_search` (knowledge base excerpts with source URLs) and `get_surveycto_primer`. Use them for current feature behaviour, documentation and version notices (the capabilities result also states the current recommended SurveyCTO skill version). No file is sent.
2. **The public SurveyCTO skill**, invoked **by name** (`surveycto`) through the host's skill mechanism, for example the Skill tool or `$surveycto`. Never read it from a hard-coded installation folder, and never record a developer's path as the source. Read the references it exposes for the features in the supplied form. Official source: <https://github.com/surveycto/surveycto-agent-skill>. If it cannot be found, say so and give that source. If it is found but cannot be loaded, record `skill: load_failed`. In both cases continue with the documented fallback (official documentation, MCP knowledge tools, the form) and call that fallback operation, not a full-skill consultation.
3. **The form and study materials themselves**, read locally.

`scripts/knowledge.py` classifies MCP operations and keeps the consultation record:

| Class | MCP tools | Rule |
| --- | --- | --- |
| Credential-free query | `get_surveycto_mcp_capabilities`, `kb_search`, `get_surveycto_primer` | Use freely when relevant. |
| File upload | `start_xlsform_session` | Uploads the workbook to SurveyCTO's assistant service, which keeps the session for about a day. Before uploading, name that destination and get permission unless the user already authorized it. |
| Uploaded-file session | `get_xlsform_summary`, `xls_get_rows`, `xls_get_row`, `xls_apply_patches`, `export_xlsform`, `end_xlsform_session` | Only after a permitted upload. Never patch the user's form for testing, so that the form tested is the one supplied. End the session when done. |
| Study-server access | none in the MCP at the time of release | Use the approved browser session for study-server work. |

"MCP first" means using the relevant MCP capability, not uploading every workbook. Local XLSForm reading usually suffices for case preparation. If the user declines remote inspection, continue locally and disclose the choice. An unavailable or failing MCP is a disclosed fallback, never a blocker.

**An empty search is not "unsupported".** `kb_search` returning no relevant result says nothing about whether SurveyCTO supports a feature. Continue to the SurveyCTO skill references and the official documentation, and record each source actually consulted. Each log entry carries a `next` hint for this. `KnowledgeLog.consultation_status()` reports `full_skill` when a named skill reference answered the question (record its operation as `references:NAME`). Reading the entry page alone is introductory consultation, reported as `fallback`, with any still-unanswered queries.

Use `knowledge.plan(mcp, skill, upload_permission)` (skill: `available`, `missing` or `load_failed`) to state the order and disclosures. Record each consultation with `knowledge.py record --log LOG --source SOURCE --outcome OUTCOME [--operation OP] [--query TEXT] [--version TEXT] [--note TEXT] [--upload-permission not_asked|granted|declined]`, and put the table from `knowledge.py summary --log LOG` in the report's knowledge-sources section. Do not treat MCP answers as automatically correct or fully current: keep the source URL, keep conflicting sources side by side, and list unresolved interpretation questions for the researcher.

For a consultation record, choose the source actually used: `surveycto_mcp`, `surveycto_skill_local`, `surveycto_documentation` or `study_materials`. Outcomes are `answered`, `no_relevant_result`, `unavailable`, `failed`, `declined` or `not_needed`. Correct a rejected record from the original search result; another search is needed only if the evidence is missing.

## Consult SurveyCTO knowledge

An execution client is not the knowledge skill.

At intake, use the attachment inventory in the workbook plan or run `routes.py inventory --workbook FORM.xlsx --out INVENTORY.json`. Supply each separate attachment folder with `--attachment-dir FOLDER`; files beside the workbook are included automatically. Read the media columns (including translated choice media), search lists, calculation lookups and field plug-in appearances. List every named attachment, its workbook reference and whether the supplied folder contains it. Distinguish a missing local file from a resource already on the deployed form or from a server dataset. Resolve any dynamically constructed names from the form and supplied materials. For plug-ins, use the [same browser approach as an unfamiliar enumerator field](browser-execution.md#inspect-unfamiliar-controls-and-dependencies). Identify the expected bundle from the appearance, read its parameters and trace what it records through the form. Carry the needed assets into setup and deployment. For each missing resource, name the action, deployment, language, screen or respondent path that needs it. Keep that gap in the plan and report. On an existing approved deployment, run independent cases whose conclusions can still be observed. If an affected control cannot be used, record where that case stopped. A missing upload attachment can still block a new deployment.

Once the [expectations are written](routes.md#set-expectations-and-prepare-cases), use the SurveyCTO skill’s relevant form-checking guidance and existing checker before designing a second check or proposing a deployment. Start with local checks and use a connected check only when its file handling and scope are already authorized. Record the exact input checked, findings, and areas the checker did not cover. For a specific gap, reuse an existing local check where possible. The [deployment guidance](deployment.md) covers inspecting the cached version on the exact deployment workbook and diagnosing upload failures from either route.
