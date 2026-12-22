---
title: Add an Ongoing 90+ Days card
date: 2026-12-22
status: preview
tags: [fabric, cicd, power-bi]
---

# Add an Ongoing 90+ Days card

Start from the committed, configured baseline in your private repository.
Complete [setup](../SETUP.md) and [branch out in Fabric](../RUNBOOK.md)
**before** running these commands. Use Bash or PowerShell at the root of
your private clone. Start with a clean working tree.

```console
git fetch origin
git switch --track origin/feature/aged-recalls
python examples/apply-change.py
git diff --stat -- workspace
```

Check that the diff contains only the Warehouse, the bootstrap and Gold
notebooks, the semantic model and the report. These items move together.
Don't include a workspace-specific connection or a variable library edit.

```console
git add -u -- workspace
git diff --cached --name-only
```

If only the five expected files are staged, commit and push:

```console
git commit -m "Add the Ongoing 90+ Days card"
git push
```

Sync only the isolated feature workspace. Verify its model reads the feature
Warehouse before refresh. Never commit a feature connection to `dev`.
Run `NB_Bootstrap_Warehouse` before `PL_Orchestrate_Recall_Medallion`.
The bootstrap adds the column if missing; Gold publication fills it and the
pipeline refreshes the model. Open `Caldova_Drug_Recall_Overview` and
check the card on the **Recall Overview** page with no filters.
Return to the [release guide](../RUNBOOK.md) to review
the results and open the pull request.

---
> 🤖 *Co-edited with AI (GitHub Copilot CLI)*
