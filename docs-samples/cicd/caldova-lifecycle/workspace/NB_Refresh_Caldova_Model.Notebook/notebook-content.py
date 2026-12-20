# Fabric notebook source

# METADATA ********************

# META {
# META   "kernel_info": {
# META     "name": "synapse_pyspark"
# META   }
# META }

# MARKDOWN ********************

# # NB_Refresh_Caldova_Model
# Refreshes the Caldova semantic model using the identity executing this notebook.
# No Fabric cloud connection or workspace identity is required.

# CELL ********************

import json
import time
from urllib.parse import urlparse

import sempy.fabric as fabric

# Resolve workspace and semantic model at runtime instead of hard-coding IDs.

# Use the current notebook's workspace as the Fabric workspace
workspace_id = notebookutils.runtime.context["currentWorkspaceId"]

# Name of the semantic model to refresh (change this if needed, but avoid IDs)
SEMANTIC_MODEL_NAME = "Caldova_Recall_Model"

client = fabric.PowerBIRestClient()

# Look up the semantic model ID in the current workspace by name
datasets_response = client.get(f"/v1.0/myorg/groups/{workspace_id}/datasets")
datasets_response.raise_for_status()
datasets = datasets_response.json().get("value", [])

semantic_model_id = None
for ds in datasets:
    if ds.get("name") == SEMANTIC_MODEL_NAME:
        semantic_model_id = ds.get("id")
        break

if not semantic_model_id:
    raise RuntimeError(
        f"Semantic model named '{SEMANTIC_MODEL_NAME}' not found in workspace {workspace_id}."
    )

REFRESH_PATH = (
    f"/v1.0/myorg/groups/{workspace_id}/datasets/"
    f"{semantic_model_id}/refreshes"
)

started = client.post(
    REFRESH_PATH,
    json={
        "type": "Full",
        "commitMode": "transactional",
        "maxParallelism": 2,
        "retryCount": 1,
    },
)
if started.status_code not in (200, 202):
    raise RuntimeError(
        "Semantic model refresh request failed: "
        f"HTTP {started.status_code} {started.text}"
    )

location = started.headers.get("Location") or started.headers.get("location")
request_id = (
    urlparse(location).path.rstrip("/").rsplit("/", 1)[-1]
    if location
    else None
)
if not request_id:
    request_id = (
        started.headers.get("RequestId")
        or started.headers.get("requestId")
        or started.headers.get("x-ms-request-id")
    )
if not request_id:
    raise RuntimeError(
        "Semantic model refresh was accepted but returned no request ID."
    )

deadline = time.time() + 600
while time.time() < deadline:
    response = client.get(f"{REFRESH_PATH}/{request_id}")
    response.raise_for_status()
    refresh = response.json()
    status = refresh.get("status")
    if status == "Completed":
        print(json.dumps(refresh, indent=2))
        break
    if status in ("Failed", "Cancelled", "Disabled"):
        raise RuntimeError(
            "Semantic model refresh did not complete: "
            f"{json.dumps(refresh, indent=2)}"
        )
    time.sleep(5)
else:
    raise TimeoutError(
        f"Semantic model refresh {request_id} did not complete within 10 minutes."
    )


# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
