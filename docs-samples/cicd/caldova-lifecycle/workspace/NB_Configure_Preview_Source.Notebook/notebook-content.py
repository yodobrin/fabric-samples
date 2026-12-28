# Fabric notebook source

# METADATA ********************

# META {
# META   "kernel_info": {
# META     "name": "synapse_pyspark"
# META   }
# META }

# MARKDOWN ********************

# # Configure the Preview model before refresh
# Run as a post-action of the semantic model in the branch-out plan only.
# The SQL address belongs to this workspace. Leave the model out of the commit.

# CELL ********************

import base64
import re
import time
from urllib.parse import quote
from uuid import UUID

import requests

workspace = str(UUID(notebookutils.runtime.context["currentWorkspaceId"]))
api = "https://api.fabric.microsoft.com/v1/"
root = f"workspaces/{workspace}/"
headers = {
    "Authorization": "Bearer " + notebookutils.credentials.getToken("https://api.fabric.microsoft.com"),
    "x-ms-fabric-skill": "semantic-model-authoring",
}


def call(path, body=None):
    response = requests.request("GET" if body is None else "POST", api + path,
                                headers=headers, json=body, timeout=60, allow_redirects=False)
    if response.status_code == 202:
        operation = "operations/" + str(UUID(response.headers["x-ms-operation-id"]))
        for _ in range(60):
            time.sleep(max(2, int(response.headers.get("Retry-After", 5))))
            response = requests.get(api + operation, headers=headers, timeout=45,
                                    allow_redirects=False)
            response.raise_for_status()
            result = response.json()
            if result["status"] == "Succeeded":
                return None if path.endswith("/updateDefinition") else call(operation + "/result")
            if result["status"] not in ("Running", "NotStarted"):
                raise RuntimeError(path, result.get("error", {}).get("errorCode"))
        raise TimeoutError(f"Check operation {operation} before retrying.")
    if response.status_code not in (200, 204):
        raise RuntimeError(path, response.status_code, response.reason)
    return response.json() if response.content else None


def item(kind, name):
    path = root + "items?type=" + kind
    page = call(path)
    rows = page["value"]
    while page.get("continuationToken"):
        page = call(path + "&continuationToken=" + quote(page["continuationToken"], safe=""))
        rows.extend(page["value"])
    matches = [r for r in rows if r["displayName"] == name and r["type"] == kind]
    if len(matches) != 1:
        raise RuntimeError(f"Expected exactly one {name} in Preview.")
    return str(UUID(matches[0]["id"]))


def definition(model_path):
    parts = call(model_path + "/getDefinition?format=TMDL", {})["definition"]["parts"]
    files = {p["path"]: base64.b64decode(p["payload"], validate=True) for p in parts}
    if len(files) != len(parts):
        raise RuntimeError("Duplicate model definition parts.")
    files.pop(".platform", None)
    return files


def connection(model):
    result = call(root + "items/" + model + "/connections")
    if result.get("continuationToken") or len(result["value"]) != 1:
        raise RuntimeError("Expected one model connection.")
    ref = result["value"][0]
    if ref["connectivityType"] != "Automatic" or ref["connectionDetails"]["type"] != "SQL":
        raise RuntimeError("Expected an Automatic SQL connection in Preview.")
    return ref["connectionDetails"]["path"].lower()


def configure():
    if not call(root[:-1])["displayName"].endswith(" Preview"):
        raise RuntimeError("Use the sample workspace named '<prefix> Preview' only.")
    gold = item("Warehouse", "Caldova_Gold")
    model = item("SemanticModel", "Caldova_Recall_Model")
    host = call(root + "warehouses/" + gold)["properties"]["connectionString"]
    host = host.lower().removeprefix("tcp:").split(",")[0]
    if not re.fullmatch(r"[a-z0-9.-]+\.datawarehouse\.fabric\.microsoft\.com", host):
        raise RuntimeError("Unexpected Warehouse endpoint.")

    model_path = root + "semanticModels/" + model
    files = definition(model_path)
    path = "definition/expressions.tmdl"
    match = re.fullmatch(
        rb'(\s*expression\s+DatabaseQuery\s*=\s*let\s+database\s*=\s*Sql\.Database\(")'
        rb'([a-zA-Z0-9.-]+)(",\s*")([a-fA-F0-9-]+)("\)\s*in\s+database\s*)',
        files[path].removeprefix(b"\xef\xbb\xbf"),
    )
    if not match:
        raise RuntimeError("Expected the sample DatabaseQuery expression.")
    source = match[2].decode().lower() + ";" + str(UUID(match[4].decode()))
    if connection(model) != source:
        raise RuntimeError("The model and Automatic connection disagree. Don't refresh.")
    target = host + ";" + gold
    if source != target:
        files[path] = files[path].replace(match[0], match[1] + host.encode() + match[3]
                                         + gold.encode() + match[5])
        call(model_path + "/updateDefinition", {"definition": {"format": "TMDL", "parts": [
            {"path": k, "payload": base64.b64encode(v).decode(), "payloadType": "InlineBase64"}
            for k, v in files.items()]}})
    if definition(model_path) != files:
        raise RuntimeError("Saved model differs from the expected source-only edit.")
    for _ in range(12):
        if connection(model) == target:
            print("Model definition and Automatic SQL connection both verified local before refresh.")
            return
        time.sleep(5)
    raise RuntimeError("Automatic SQL connection didn't follow the model. Don't refresh.")


configure()

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
