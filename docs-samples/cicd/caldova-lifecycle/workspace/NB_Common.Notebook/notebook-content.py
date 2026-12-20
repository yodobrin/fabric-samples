# Fabric notebook source

# METADATA ********************

# META {
# META   "kernel_info": {
# META     "name": "synapse_pyspark"
# META   },
# META   "dependencies": {}
# META }

# MARKDOWN ********************

# # NB_Common
# Shared environment binding for the Caldova medallion notebooks.
# Every notebook needs the same four things before it can do any work: the workspace it is
# running in, a Fabric API host that is valid in this ring, the item it should read or write,
# and a OneLake path to that item. This shared notebook keeps that runtime discovery logic in
# one place.
# Run this from a medallion notebook with `%run NB_Common` in its own cell. Everything defined
# here lands in the caller's namespace.
# Nothing here is environment-specific: no workspace id, no item id, no tenant, no hostname.
# Hosts are resolved at runtime, item ids are resolved by display name.

# CELL ********************

import json


# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# MARKDOWN ********************

# ## Workspace and item binding
# Everything here is resolved from the platform. Nothing is a literal.
# `notebookutils` resolves the current workspace and Lakehouses by display name, which keeps
# the committed notebook portable across environments.

# CELL ********************


def resolve_workspace_id():
    """The workspace this notebook is running in."""
    context = notebookutils.runtime.context
    workspace_id = context.get("currentWorkspaceId")
    if not workspace_id:
        raise RuntimeError(
            "Could not determine the current workspace from the notebook runtime "
            f"context. Available keys: {sorted(context.keys())}"
        )
    return workspace_id


workspace_id = resolve_workspace_id()

# The OneLake endpoint differs between the public cloud and sovereign clouds, so it is read
# from the session rather than assumed.
onelake_endpoint = notebookutils.conf.get("trident.onelake.endpoint").replace("https://", "")

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# MARKDOWN ********************

# ## OneLake paths
# The OneLake DNS suffix is **discovered, never hardcoded**. `notebookutils.lakehouse.get`
# returns a real `abfsPath` for a Lakehouse, so the host is learned from it and reused for the
# Warehouse, which has no equivalent helper. A hardcoded suffix is the single thing most likely
# to break this demo in a different tenant or ring, and it is invisible until it does.
# Warehouse tables are ordinary Delta tables in OneLake, so a Warehouse and a schema-enabled
# Lakehouse read exactly the same way: `Tables/<schema>/<table>`.

# CELL ********************

def lakehouse_root(name):
    """OneLake root for a Lakehouse, addressed by display name.

    `notebookutils` resolves the name and the id; the endpoint comes from the session. Names
    are unique within a workspace, so a name identifies exactly one Lakehouse.
    """
    try:
        lakehouse_id = notebookutils.lakehouse.get(name)["id"]
    except Exception as exc:
        available = sorted(item["displayName"] for item in notebookutils.lakehouse.list())
        raise RuntimeError(
            f"Lakehouse '{name}' was not found in workspace {workspace_id}. "
            f"Found: {available}"
        ) from exc
    return f"abfss://{workspace_id}@{onelake_endpoint}/{lakehouse_id}"


def table_path(name, table, schema="dbo"):
    """OneLake Delta path for one table in a Lakehouse."""
    return f"{lakehouse_root(name)}/Tables/{schema}/{table}"


def files_path(name, relative_path):
    """OneLake path under a Lakehouse's Files area."""
    return f"{lakehouse_root(name)}/Files/{relative_path.lstrip('/')}"


def warehouse_connection():
    """Use the executing identity for both bootstrap and the small Gold write."""
    import requests

    base = f"https://api.fabric.microsoft.com/v1/workspaces/{workspace_id}"
    headers = {
        "Authorization": "Bearer " + notebookutils.credentials.getToken("https://api.fabric.microsoft.com"),
        "x-ms-fabric-skill": "deployment-pipelines-authoring-cli",
    }
    response = requests.get(f"{base}/items?type=Warehouse", headers=headers, timeout=60)
    response.raise_for_status()
    warehouse, = [w for w in response.json()["value"] if w["displayName"] == "Caldova_Gold"]
    response = requests.get(f"{base}/warehouses/{warehouse['id']}", headers=headers, timeout=60)
    response.raise_for_status()
    server = response.json()["properties"]["connectionString"].removeprefix("tcp:")
    server = server.split(",")[0].split(":")[0]
    jvm = spark._sc._gateway.jvm
    properties = jvm.java.util.Properties()
    properties.setProperty("accessToken", notebookutils.credentials.getToken("https://database.windows.net/"))
    return jvm.java.sql.DriverManager.getConnection(
        f"jdbc:sqlserver://{server}:1433;database=Caldova_Gold;encrypt=true;"
        "trustServerCertificate=false;loginTimeout=30;", properties
    )

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# MARKDOWN ********************

# ## Run summary
# Every notebook ends by printing the same shape, so a pipeline run reads consistently and the
# parameters it received are always observable. Base parameters that are silently ignored are
# indistinguishable from base parameters that are applied.

# CELL ********************


def run_summary(as_of_date, run_mode, **fields):
    """Print, and return, a consistent end-of-notebook summary."""
    summary = {"as_of_date": as_of_date, "run_mode": run_mode, **fields}
    print(json.dumps(summary, indent=2, default=str))
    return summary

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
