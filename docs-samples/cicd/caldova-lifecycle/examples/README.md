---
title: Add an Ongoing 90+ Days card
date: 2026-12-24
status: preview
tags: [fabric, cicd, power-bi]
---

# Add an Ongoing 90+ Days card

Complete [setup](../SETUP.md) and [branch out in Fabric](../RUNBOOK.md).
Use Bash or PowerShell at the root of your clean private clone.

## Isolate Preview before you refresh

In Preview, check that `VL_Caldova` uses **Default** (October 1) and
that the pipeline uses Preview's notebooks and storage. In **Lineage view**,
follow the report to Preview's model. Compare `DatabaseQuery` with the SQL
host and item ID of Preview's `Caldova_Gold`. The plan can finish while
the model still reads Dev.

```console
git fetch origin
git switch --track origin/preview/owner
git rev-parse HEAD origin/dev
```

Both IDs must match the recorded `CALDOVA_BASE`. If the expression still
reads Dev, substitute Preview's values below. Run this as one command:

```console
python scripts/configure-presentation.py --preview-source-only --warehouse-id "<id>" --warehouse-sql-endpoint "<host>"
git diff
```

Only the source in `expressions.tmdl` should change. If so, commit this
setup separately, push and select **Update from Git** in Preview only:

```console
git commit -am "Use the Preview Warehouse in Preview only"
git push
```

After each sync, check the report link, expression and active SQL connection
under **Gateway and cloud connections**. Both server and database must
match Preview. Stop if you can't verify them. Refresh the local model and
open **Recall Overview** without filters. Expect three ongoing recalls
and no aging card. Matching totals alone don't prove isolation.

## Answer the analyst's question

1. In Fabric, open `NB_Gold_Publish` in Preview. Under **The monthly
   aggregate**, find `Tutorial: Ongoing 90+ Days`. Remove the `# ` prefix
   from `F.sum(` through `).alias("aged_recall_count"),` inside `.agg()`.
   Keep the heading commented. Save the notebook.
2. Run `PL_Orchestrate_Recall_Medallion`. Check that the refresh succeeds.
   In Preview's Warehouse, run:

   ```sql
   SELECT SUM(ongoing_recall_count) AS ongoing, SUM(aged_recall_count) AS aged
   FROM dbo.monthly_recall_summary;
   ```

   Expect **3** and **2**. Recall A counts at exactly 90 days. D also
   qualifies. B is too recent and C's latest status is closed.
3. Open `Caldova_Drug_Recall_Overview` and switch from **Viewing** to
   **Editing**. Select **Ongoing recalls**. Use **Copy** and **Paste**
   on the ribbon. On the copy, select **Ongoing 90+ Days** and clear
   **Ongoing Recalls**. Under **Format visual** > **General** >
   **Properties** > **Position**, set **Horizontal** to `524` and
   **Vertical** to `72`. Save, reopen and compare both cards with SQL.
   Dev should still have the original report.
4. In Preview's **Source control**, review and commit the Gold notebook
   and report together. The calculation feeds the existing measure and
   the new card displays it. Don't include setup changes.

## Prepare the pull request

Keep Fabric on `preview/owner`. Fetch the commit you just made:

```console
git fetch origin
git log -1 --stat origin/preview/owner
git rev-parse origin/dev
```

Check the author commit ID and confirm Dev hasn't moved from `CALDOVA_BASE`.
Use the author commit ID below, not the setup commit.

```console
git switch -c feature/aged-recalls origin/dev
git cherry-pick "<author-commit>"
git rev-list --parents -1 HEAD
git diff --stat origin/dev HEAD
git diff --name-only HEAD origin/preview/owner
```

The only parent must be the verified Dev commit. Against Dev, expect
the calculation and one new `visual.json`. Against Preview, expect only
`expressions.tmdl` if you changed the binding, otherwise no difference.
Stop if anything else changed. Never merge Preview and then revert its
source: the address would remain in history.

```console
git push -u origin feature/aged-recalls
```

Return to the [release guide](../RUNBOOK.md) to open the pull request.

---
> 🤖 *Co-edited with AI (GitHub Copilot CLI)*
