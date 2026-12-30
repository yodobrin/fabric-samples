---
title: Fix the Ongoing 90+ Days calculation in Preview
date: 2026-12-30
status: preview
tags: [fabric, cicd, power-bi]
---

# Fix the Ongoing 90+ Days calculation in Preview

Complete the [setup rehearsal](../SETUP.md#5-rehearse-through-test)
and [branch out in Fabric](../RUNBOOK.md).
Keep the unfiltered Dev report open. As of December 31, 2024, recall D
has been ongoing for 91 days and A for exactly 90. Why does **Ongoing
90+ Days** count only one of them?

## Check which Warehouse Preview reads

In Preview, open **Source control** and refresh. Why is the semantic
model **Uncommitted** before you've edited anything?

The report refers to a model by relative path. That reference follows
the model into Preview. The model's `DatabaseQuery` uses a SQL server
and a Warehouse ID instead. A Warehouse named `Caldova_Gold` in each
workspace doesn't make their addresses interchangeable.

The plan populates Preview's Warehouse. After the model deploys, the
sample notebook `NB_Configure_Preview_Source` looks up that Warehouse
in the current workspace. It updates the model and checks the saved
definition and Automatic SQL connection. The notebook changes the source,
not Git sync or a refresh. Git still contains Dev's address.

1. In **Monitor**, check that the source notebook succeeded. In **Lineage
   view**, follow the report to Preview's `Caldova_Recall_Model`.
2. Review the model under **Changes**. Only the SQL address in
   `definition/expressions.tmdl` should differ. Don't undo the change:
   that would point Preview back to Dev.
3. From your local clone root, [check the live report](../README.md#python-command-guide)
   against Preview's model and Warehouse:

   ```console
   python scripts/verify-report.py Preview
   ```

   If you applied Terraform inside the clone, append
   `--from-terraform infra/terraform`. Expect `PASS` for Preview, not Dev.
4. In `VL_Caldova`, check that **Default** starts on October 1, 2024.
   The data pipeline passes the active window to Bronze. The plan's
   standalone Bronze action uses matching defaults. The library controls
   which reports enter the calculation, not the model's SQL address.

**Stop before refresh** if the action failed, you can't verify the local
source, or other changes appear. Matching totals don't prove isolation.
Open the notebook run in **Monitor**. A name error means the workspace
name doesn't end in ` Preview`. A connection error means the notebook
couldn't verify a single Automatic SQL connection against `DatabaseQuery`.
Have the operator check the workspace name, model permissions and
connection. Don't overwrite a custom binding or retry a pending update.
After the operator resolves the cause, rerun the source notebook only
in Preview and repeat the checks above.

If everything matches, refresh the Preview semantic model. Wait for
completion in refresh history. Reopen `Caldova_Drug_Recall_Overview`
without filters. Expect **3 ongoing** and **1 aged**, just like Dev.

## Include day 90

The **Ongoing 90+ Days** measure sums `aged_recall_count`. Follow that
column to `NB_Gold_Publish` in Preview. Under **The monthly aggregate**,
find `# Ongoing 90+ Days`. The comparison `> 90` excludes A. Change only
`> 90` to `>= 90` and save the notebook. Don't edit the report.

Run `NB_Gold_Publish` in Preview with its defaults. It replaces the
practice summary from the existing Silver data. When it finishes, run
this query in Preview's `Caldova_Gold`:

```sql
SELECT SUM(ongoing_recall_count) AS ongoing, SUM(aged_recall_count) AS aged
FROM dbo.monthly_recall_summary;
```

Expect **3** and **2**. Refresh Preview's model separately and reopen
the unfiltered report. Compare the cards:

| Card | Dev | Preview |
|---|---:|---:|
| Ongoing recalls | 3 | 3 |
| Ongoing 90+ Days | 1 | 2 |

A now counts alongside D. B has been open for 89 days. C's latest status
is closed. If SQL shows 2 but the card shows 1, check the model's source,
refresh history and report filters before editing the calculation again.

## Share the calculation, not the connection

In **Source control** > **Changes**, review both items. A teammate needs
the corrected rule, not the address of your Warehouse. Select **only**
`NB_Gold_Publish` and commit. The notebook should now be **Synced** and
the model should still be **Uncommitted**.

In your private clone, check the starting commit and the proposed change:

```console
git fetch origin
git rev-parse origin/dev
git log --oneline origin/dev..origin/feature/aged-recalls
git diff origin/dev...origin/feature/aged-recalls
```

Expect the starting commit you saved from `dev`, one business commit and one changed
line in `workspace/NB_Gold_Publish.Notebook/notebook-content.py`.
Stop if the base moved or any model, report or setup change appears in
the history. Don't commit an address and then revert it. The address
would remain in Git history.

From the clean clone, add the day-90 case outside the Fabric workspace:

```console
git switch --track origin/feature/aged-recalls
python examples/prepare-fix.py
git --no-pager diff -- tests/solution.json
```

Review the new test for recall A, `target: production`, `state: feature`,
and the expected cards: Dev **3 and 2**, Test and Production **2 and 1**.
Then add the test to the same PR:

```console
git add tests/solution.json
git commit -m "Test the day-90 boundary and request production promotion"
git push origin feature/aged-recalls
git fetch origin
git --no-pager diff origin/dev...origin/feature/aged-recalls
```

Expect two commits and only the Gold notebook and test file in the diff.

If the model shows **Conflict**, another author might have changed a
different file in the same model. Preserve your notebook work and review
the incoming change with the model owner. Don't blindly accept either
version. Use a short-lived Preview for this exercise.

Return to the [release guide](../RUNBOOK.md) to open the pull request.

---
> 🤖 *Co-edited with AI (GitHub Copilot CLI)*
