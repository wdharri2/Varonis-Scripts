# Security Automation Utilities

I built these Python utilities at Varonis to automate recurring security operations tasks. Varonis explicitly granted me permission to share these scripts publicly as part of my professional portfolio.

The tools cover regional investigation triage, temporary analyst access, IP reputation enrichment, and investigation artifact processing. They illustrate bounded concurrency for case assignment, revision-checked updates in Azure DevOps, and checkpointed provisioning that can resume after a partial failure. The repository documents the historical workflows and provides synthetic demonstrations that run locally.

## Publication and Usage

This repository is published with explicit permission from Varonis as part of my professional engineering portfolio. This publication grants no additional license for commercial use, modification, or redistribution. Applicable intellectual property rights remain with their respective owners.

## Architecture

| Component | Workflow |
| --- | --- |
| `Openjumpbox.py` | Maps work-item fields to provisioning inputs and reconciles them against persisted regional state. The first tenant establishes a regional jumpbox and receives initial access. Remaining tenants receive access in bounded batches. Old state becomes eligible for reprovisioning after a configurable interval. |
| `assign.py` | Processes regions in a bounded thread pool. Workers filter new cases by age and an optional customer filter. A caller-supplied schedule provides regional assignees. Optional polling supports a caller-owned stop signal. |
| `devops_client.py` | Queries Azure DevOps work items over REST, submits pipeline runs, and patches case ownership and state. JSON Patch tests the item revision to reduce conflicting updates. Organization, project, queries, field mappings, and pipeline IDs come from the caller. |
| `IPDB_multiple_IPs_shareable.py` | Validates IPs and queries AbuseIPDB and VirusTotal independently. Results are JSON lines and one provider can succeed when another fails. |
| `close_note_corrections.py`, `domain.py`, `extract_tenant_ids.py` | Normalize analyst text, extract hostnames from a selected CSV column, and deduplicate and batch identifiers. |

The original tools combined Azure DevOps and pipeline automation with local operator shortcuts and organization-specific integrations. The portfolio version retains the orchestration behind injectable adapters and supplies synthetic command-line examples for provisioning and assignment. The demonstrations avoid DevOps network calls. Operational use would require adapting field mappings, queries, and pipeline inputs for a separate environment.

## Run locally

Requires Python 3.10 or later. The examples and tests use the standard library.

```sh
python3 Openjumpbox.py --state tenant_regions.json
python3 assign.py
printf '%s\n' 'Synthetic case 12 34 reported "unusual behaviour".' | python3 close_note_corrections.py
python3 domain.py hosts.csv --header --column 1
python3 extract_tenant_ids.py identifiers.csv --column tenant_id --batch-size 15
```

The CSV examples expect local input. Hostname extraction supports `--last-label` for the original final-label output. Identifier extraction preserves its input unless you pass `--delete-input`. It deletes the input only after successful extraction and output.

For a live public IP reputation lookup, set `ABUSEIPDB_API_KEY` and/or `VIRUSTOTAL_API_KEY` in your environment and pass approved addresses to `python3 IPDB_multiple_IPs_shareable.py ADDRESS`. The command sends those addresses to the configured providers. Use `--timeout` to adjust the request timeout. The HTTPS transport verifies certificates and hostnames, rejects redirects, and omits request data from transport errors.

The DevOps adapter takes the name of an environment variable containing a token. Its clients and transport can be injected independently of the CLI demonstrations. The provisioning demo uses atomic JSON replacement and checkpoints each accepted operation. Give each run exclusive access to its state file. A crash between a successful API submission and a durable checkpoint can require manual reconciliation. A run ID confirms pipeline submission. Completion and actual resource state require verification in the target system. Expiry makes a region eligible for a new request and does not revoke older resources.

## Testing and limitations

```sh
python3 -m compileall -q .
python3 -m unittest discover -v
```

Tests use synthetic records, temporary files, and mocked HTTP. Operational integrations depend on the receiving platform's field definitions, pipeline parameters, permissions, and API behavior. Assignment batches can partially succeed. Re-query current work items before retrying to obtain fresh state and revisions.

## Security sanitization

Repository history and current examples were sanitized to remove historical credentials, customer and tenant records, investigation details, internal URLs and identifiers, and workstation paths. Operational inputs now come from caller configuration, environment variables, or synthetic examples. Local data files, state, and common secret files are ignored by Git.
