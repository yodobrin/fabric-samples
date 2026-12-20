---
title: Release a change to the Caldova recall report
date: 2026-12-20
status: preview
tags: [fabric, cicd, deployment-pipelines]
---

# Release a change to the Caldova recall report

Caldova's operations team can see how many recalls are open. They need to
know how many have been open **at least 90 days**. Add the measure and report
card, catch a boundary error, and promote the fix through disposable Fabric
workspaces. Choose GitHub Actions or Azure Pipelines. The checks, selection,
Fabric calls and expected business result are the same.

**Preview:** Rehearse locally first. Hosted runners, Terraform apply, Fabric
connections, actual reports and both stage deployments still need live proof.
Use only dedicated practice workspaces, never business data. The sample
replaces tables, even in the practice workspace named Production.

## Try the change without a tenant

Start in the directory containing this README. Use Bash, Git, Python 3.11
and Java 17. Install dependencies once. No Fabric sign-in is required.

```bash
python3.11 -m venv .venv
source .venv/bin/activate
java -version
python -m pip install -r requirements-ci.txt
python scripts/ci.py
python examples/rehearse.py
```

The first check validates the package, logical references and sample tests.
It runs the actual notebook **transformation cells** in local Spark. The
second command makes a temporary Git repo, configures a fictional Warehouse,
applies the change, proves that `> 90` fails, restores `>= 90` and prepares
the five-item manifest. It leaves your checkout unchanged. Test output from
simulated promotions is not a Fabric deployment.

## What to expect

The sample uses fictional reports as of December 31, 2024. Silver rejects one
malformed row and keeps the latest report for each recall. A is exactly 90
days old. B is 89. C was closed by a later report. D is open but appears
only in the October window. The window filters **report date**; age uses
**initiation date**.

| Check | Dev and feature | Test and Production |
|---|---:|---:|
| `VL_Caldova` start | Oct 1 | Nov 1 |
| Bronze reports including reject | 6 | 5 |
| Silver accepted / rejected | 4 / 1 | 3 / 1 |
| Gold monthly groups | 3 | 2 |
| Total Recalls | 4 | 3 |
| Ongoing Recalls | 3 | 2 |
| Ongoing 90+ Days (after change) | 2 | 1 |

All windows end before January 1, 2025. A green job alone isn't the result:
open **Recall Overview** with no filters and compare the cards to this table.

## How the solution fits together

The [inventory](sample-manifest.json) lists 14 portable items in `workspace/`
and three [presentation templates](templates/presentation/) that become part
of the workspace after the Dev Warehouse exists.

| Component | Responsibility |
|---|---|
| Bronze and Silver Lakehouses | Store reports, distinct recalls and rejects |
| `Caldova_Gold` Warehouse | Serve the grouped summary to Direct Lake |
| Seven notebooks | Resolve items, bootstrap, transform, refresh and verify |
| Two data pipelines | Run the full load or republish Gold and refresh |
| `VL_Caldova` | Supply the active reporting window and record cap |
| Two Deployment Plans | Order initial setup and branch-out actions |
| Semantic model and report | Define measures and display the recall overview |

A Deployment Plan orders work **inside** a workspace. The medallion data
pipeline loads data and refreshes the model. The Fabric deployment pipeline
copies definitions **between** workspaces. It doesn't copy their data.

## Run in Fabric

Follow the [practice run guide](RUNBOOK.md) in order. Start with an empty
private repository containing this directory's **contents at its root**,
including `.github`, `.gitignore` and all `.platform` files. Keep the MIT
license with your copy. The workflows won't run from a nested sample folder.
Do not put configured definitions, state, credentials or receipts back into
the public sample.

1. [Create the practice infrastructure](infra/terraform/README.md) and import
   the baseline into Dev. Seed and verify Test and Production.
2. [Make the change](examples/README.md) in a feature branch and workspace.
3. Merge through a checked PR. Review Test before allowing promotion.

The code and synthetic fixture are covered by the MIT license in the
`microsoft/fabric-samples` repository root.

---
> 🤖 *Co-edited with AI (GitHub Copilot CLI)*
