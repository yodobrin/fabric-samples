# Caldova lifecycle sample

This repo is intended as an example or learning tool.

The Caldova lifecycle sample is a complete Microsoft Fabric solution for learning
Git integration, Deployment Plans, environment-specific configuration, and
promotion across development, test, and production workspaces.

The solution processes pharmaceutical recall data through Bronze, Silver, and
Gold layers. It then exposes the curated data through a Direct Lake semantic
model and Power BI report.

> [!IMPORTANT]
> This package is being prepared for the Microsoft Fabric application lifecycle
> tutorial. The clean-workspace deployment flow and deterministic input contract
> must be validated before the sample is considered release-ready.

## What the sample demonstrates

- Portable Fabric item definitions stored in Git.
- Ordered deployment with a Fabric Deployment Plan.
- Centralized runtime configuration in a Variable Library.
- Warehouse schema bootstrap after item creation.
- Bronze, Silver, and Gold data processing.
- Target-local semantic model discovery and refresh.
- Automated environment validation.
- A report bound to the included semantic model by relative path.

## Included items

| Area | Items |
|---|---|
| Storage | `Caldova_Bronze`, `Caldova_Silver`, `Caldova_Gold` |
| Shared runtime | `NB_Common` |
| Data processing | `NB_Bronze_Ingest`, `NB_Silver_Transform`, `NB_Gold_Publish` |
| Deployment and validation | `NB_Bootstrap_Warehouse`, `NB_Validate_Environment` |
| Presentation | `Caldova_Recall_Model`, `Caldova_Drug_Recall_Overview`, `NB_Refresh_Caldova_Model` |
| Orchestration | `PL_Orchestrate_Recall_Medallion`, `PL_Refresh_Caldova_Insights` |
| Configuration | `VL_Caldova` |
| Deployment Plans | `baseline`, `bronze-silver-gold-semantic` |

The package contains 17 Fabric items. The `workspace` folder contains 14
portable base items. The `templates/presentation` folder contains the semantic
model, report, and full Deployment Plan, which require target-specific semantic
model binding before they are copied into `workspace`.

## Prerequisites

- A Microsoft Fabric capacity.
- Permission to create a Fabric workspace and connect it to Git.
- Workspace Admin permission for Git operations.
- Access to a Git provider supported by Fabric Git integration.
- The Deployment Plan tenant setting enabled if you want to use the included
  plans.

## Prepare the sample

1. Copy the contents of this sample to a folder in your own Git repository.
2. Connect a Fabric development workspace to the repository and the `workspace`
   directory.
3. Update the workspace from Git to create the 14 portable base items.
4. Get the physical item ID and SQL endpoint for the `Caldova_Gold` Warehouse
   created in the development workspace.
5. Run the presentation configuration script:

   ```bash
   python3 scripts/configure-presentation.py \
     --warehouse-id <Caldova_Gold-item-id> \
     --warehouse-sql-endpoint <Caldova_Gold-SQL-endpoint>
   ```

6. Commit the three folders that the script adds to `workspace`.
7. Update the Fabric workspace from Git again to create the semantic model,
   report, and full Deployment Plan.
8. Run the completed Deployment Plan or use the manual orchestration path.

Do not run `PL_Orchestrate_Recall_Medallion` before step 7. Its final activity
refreshes the semantic model, which does not exist after the base sync.

## Configure target-local bindings

Fabric item definitions must not contain identifiers from the workspace where
the sample was authored. The base package therefore uses portable logical
references. Target-bound presentation items remain in a template folder until
the development workspace and Warehouse exist.

The `DatabaseQuery` expression in
`templates/presentation/Caldova_Recall_Model.SemanticModel/definition/expressions.tmdl`
contains these placeholders:

```text
REPLACE_WITH_TARGET_WAREHOUSE_SQL_ENDPOINT
REPLACE_WITH_TARGET_WAREHOUSE_ID
```

`configure-presentation.py` replaces them with the target Warehouse SQL endpoint
and physical Warehouse item GUID before it copies the presentation items into
`workspace`.

The report uses a relative-path dataset reference, so it remains bound to
`Caldova_Recall_Model` after the semantic model is created.

## Run the solution

The manual pipeline sequence is:

1. Create or update the Fabric item definitions.
2. Run `NB_Bootstrap_Warehouse`.
3. Run `PL_Orchestrate_Recall_Medallion`.
4. Run `NB_Validate_Environment`.

`PL_Orchestrate_Recall_Medallion` runs Bronze, Silver, and Gold processing, then
refreshes the semantic model. `PL_Refresh_Caldova_Insights` can rerun Gold
publication and model refresh without rerunning Bronze and Silver.

The `bronze-silver-gold-semantic` Deployment Plan provides an alternative
notebook-level path across Bronze, Silver, Gold, semantic model, and report
groups. The `baseline` plan contains only the medallion processing and
validation groups.

## Expected results

The last validated source workspace produced:

| Layer | Expected result |
|---|---:|
| Bronze | 658 rows |
| Silver accepted | 657 rows |
| Silver rejected | 1 row |
| Gold summary | 98 rows |

`NB_Validate_Environment` reported 18 passes, 0 mismatches, and 0 errors in that
workspace.

> [!NOTE]
> The Bronze notebook currently reads the public openFDA API. A live response can
> change, and the frozen OneLake fallback is not yet included in this package.
> These row counts are validation evidence, not yet a reproducible public sample
> contract.

## Validate the package

Validate the reusable public template before running the configuration script:

```bash
python3 scripts/validate-package.py
```

After configuring the presentation items in a private or access-controlled
target repository, validate the generated workspace before committing:

```bash
python3 scripts/validate-package.py --configured
```

The validator checks the base and template inventories, JSON syntax, known
private identifiers, and portable binding conventions.

## Data and security

- Do not add source-authoring workspace IDs, item IDs, tenant IDs, connection
  IDs, credentials, or access tokens to the reusable public template.
- The configured semantic model contains the target development Warehouse ID
  and endpoint. Commit that generated definition only to the private or
  access-controlled repository used for the tutorial.
- The sample does not contain customer data.
- The release package will include a deterministic public-safe input contract
  before final publication.

## License

This sample is covered by the license in the root of the
`microsoft/fabric-samples` repository.
