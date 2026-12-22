# Add an Ongoing 90+ Days card

Start from the committed, configured baseline in your private repository.
Complete [setup](../SETUP.md) and [branch out in Fabric](../RUNBOOK.md)
**before** running these commands. Use Bash or PowerShell at the root of
your private clone. Start with a clean working tree.

```text
git fetch origin
git switch --track origin/feature/aged-recalls
python examples/apply-change.py
git diff --stat -- workspace
```

Check that the diff contains only the Warehouse, the bootstrap and Gold
notebooks, the semantic model and the report. These items move together.
Don't include a workspace-specific connection or a variable library edit.

```text
git add -u -- workspace
git diff --cached --name-only
git commit -m "Add the Ongoing 90+ Days card"
git push
```

Sync only the isolated feature workspace. Verify its model reads the feature
Warehouse before refresh. Never commit a feature connection to `dev`.
Run `NB_Bootstrap_Warehouse` before `PL_Orchestrate_Recall_Medallion`.
The bootstrap adds the column if missing; Gold publication fills it and the
pipeline refreshes the model. Open **Recall Overview** with no filters and
check the card. Return to the [release guide](../RUNBOOK.md) to review
the results and open the pull request.

---
> 🤖 *Co-edited with AI (GitHub Copilot CLI)*
