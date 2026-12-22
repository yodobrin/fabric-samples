---
title: "Microsoft Fabric CI/CD: From feature branch to production"
date: 2026-12-22
status: preview
tags: [fabric, cicd, deployment-pipelines]
---

# Microsoft Fabric CI/CD: From feature branch to production

Use Fabric Git integration to test a supplied Power BI report change in
isolation. After review, use GitHub Actions or Azure Pipelines to call a
Fabric deployment pipeline and promote only the changed items.

**You need a Microsoft Fabric account and access to a capacity.** Sign in
to [Fabric](https://app.fabric.microsoft.com/) in your practice tenant.
Your first goal is to open **Recall Overview** in Dev and see four total
recalls, three ongoing recalls and no aging card.

**Preview:** Hosted runners, Terraform apply, Fabric
connections, actual reports and both stage deployments still need live proof.
Use only dedicated practice workspaces, never business data. The sample
replaces tables, even in the practice workspace named Production.

## Start here

- **First time?** [Set up the practice environment](SETUP.md). Connect
  the Dev workspace to the protected `dev` branch. Verify the original
  report in Dev, Test and practice Production.
- **Baseline verified?** [Run the change](RUNBOOK.md). Branch out with a
  deployment plan, compare the reports and review the PR checks.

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

The code and synthetic fixture are covered by the MIT license in the
`microsoft/fabric-samples` repository root.

## Maintainer checks

For offline regression testing on an unconfigured copy, see the
[Windows validation guide](windows-validation.md#2-rehearse-locally).
These checks don't verify a Fabric deployment.

---
> 🤖 *Co-edited with AI (GitHub Copilot CLI)*
