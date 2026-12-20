# Add an Ongoing 90+ Days card

Start from the committed, configured baseline in your private repository.
Complete [setup](../SETUP.md) and [branch out in Fabric](../RUNBOOK.md)
**before** running these commands. Use Bash or PowerShell at the sample
root with the virtual environment active.

```text
git fetch origin
git switch --track origin/feature/aged-recalls
python examples/apply-change.py
git diff --stat -- workspace
python scripts/validate-package.py --configured
python -m unittest discover -s tests -p test_change.py
python scripts/check-data.py --enhanced
```

The script edits five items in `workspace/` only. `NB_Gold_Publish` counts
Silver recalls where `is_ongoing` is true and the difference between
`as_of_date` and `recall_initiation_date` is at least 90 days. Missing dates
do not count. `Caldova_Gold` and `NB_Bootstrap_Warehouse` add a nullable
`aged_recall_count` column. `Caldova_Recall_Model` sums it in Direct Lake.
`Caldova_Drug_Recall_Overview` shows the measure in the third card.

## Try the boundary failure

In `workspace/NB_Gold_Publish.Notebook/notebook-content.py`, change `>= 90`
to `> 90` and rerun `python scripts/check-data.py --enhanced`. Expect a
failure: recall A started on October 2, exactly 90 days before December 31,
2024. Restore `>= 90` and run the same check again. With the supplied data
and default date, expect **2** in dev (A and D) and **1** in test (A).

Commit and push the five edits to the branch created by Fabric branch-out.
Sync only the isolated feature workspace. Verify its model reads the feature
Warehouse before refresh. Never commit a feature connection to `main`.
Run `NB_Bootstrap_Warehouse` before `PL_Orchestrate_Recall_Medallion`.
The bootstrap adds the column if missing; Gold publication fills it and the
pipeline refreshes the model. Open **Recall Overview** with no filters and
check the card. The local tests check bindings and layout, not Fabric
deployment or report rendering.

---
> 🤖 *Co-edited with AI (GitHub Copilot CLI)*
