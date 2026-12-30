"""Verify readiness or promote reviewed items in live Fabric.

The hosted workflow runs `python scripts/release.py baseline` to check the
seeded workspaces without deploying. The `test` target deploys the selection
in release.json, processes Test data and writes test-receipt.json. After
approval, `production` rechecks that receipt and promotes from Test.
Only the hosted Test-only rehearsal should deploy during setup.
"""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import time
from urllib.parse import unquote, urlsplit
from uuid import UUID

import release_history
from scope_check import MODEL, reviewed, solution

FABRIC = "https://api.fabric.microsoft.com/v1/"
POWER_BI = "https://api.powerbi.com/v1.0/myorg/"
WAREHOUSE = "Caldova_Gold.Warehouse"
BOOTSTRAP = "NB_Bootstrap_Warehouse.Notebook"
GOLD = solution.GOLD
REPORT = solution.REPORT
FLOW = "PL_Orchestrate_Recall_Medallion.DataPipeline"
VALIDATOR = "NB_Validate_Environment.Notebook"
REQUIRED = {
    WAREHOUSE, BOOTSTRAP, MODEL, REPORT, GOLD,
    FLOW, VALIDATOR, "VL_Caldova.VariableLibrary", "Caldova_Bronze.Lakehouse",
    "Caldova_Silver.Lakehouse", "NB_Common.Notebook", "NB_Bronze_Ingest.Notebook",
    "NB_Silver_Transform.Notebook", "NB_Refresh_Caldova_Model.Notebook",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def git_error(response, operation):
    # Don't print the provider message, connection details or workspace URL.
    try:
        payload = response.json()
    except ValueError:
        payload = {}
    if not isinstance(payload, dict):
        payload = {}
    error = payload.get("error")
    if not isinstance(error, dict):
        error = payload
    details = []
    code = error.get("errorCode")
    if isinstance(code, str) and re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]{0,99}", code):
        details.append(code)
    request_id = (error.get("requestId") or payload.get("requestId") or response.headers.get("RequestId")
                  or response.headers.get("x-ms-request-id"))
    if isinstance(request_id, str) and re.fullmatch(
            r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", request_id):
        details.append(f"requestId={request_id}")
    reason = f"HTTP {response.status_code}" if response.status_code >= 400 else "operation failed"
    diagnostic = ", ".join(details) or "no diagnostic code returned"
    message = (f"Fabric Git {operation}: {reason} ({diagnostic}). Check the runner's "
               "Dev Git connection and repository read access. See SETUP.md.")
    return PermissionError(message) if response.status_code in (401, 403) else RuntimeError(message)


def runner_credential():
    from azure.identity import AzureCliCredential, AzurePipelinesCredential, ClientAssertionCredential

    # A long run may need a new assertion for either Fabric or Power BI.
    env = os.environ
    if env.get("GITHUB_ACTIONS") == "true":
        import requests

        def assertion():
            response = requests.get(
                env["ACTIONS_ID_TOKEN_REQUEST_URL"],
                params={"audience": "api://AzureADTokenExchange"},
                headers={"Authorization": "Bearer " + env["ACTIONS_ID_TOKEN_REQUEST_TOKEN"]},
                timeout=30, allow_redirects=False,
            )
            require(response.status_code == 200, f"GitHub OIDC failed: HTTP {response.status_code}")
            return response.json()["value"]

        return ClientAssertionCredential(env["AZURE_TENANT_ID"], env["AZURE_CLIENT_ID"], assertion)
    if env.get("TF_BUILD", "").lower() == "true":
        return AzurePipelinesCredential(
            tenant_id=env["AZURESUBSCRIPTION_TENANT_ID"],
            client_id=env["AZURESUBSCRIPTION_CLIENT_ID"],
            service_connection_id=env["AZURESUBSCRIPTION_SERVICE_CONNECTION_ID"],
            system_access_token=env["SYSTEM_ACCESSTOKEN"],
        )
    return AzureCliCredential()


class Client:
    def __init__(self):
        import requests

        self.credential = runner_credential()
        self.session = requests.Session()
        self.deadline = time.monotonic() + 5400

    def wait(self, response):
        delay = max(1, int(response.headers.get("Retry-After", 10)))
        if time.monotonic() + delay > self.deadline:
            raise TimeoutError("Check run history before retrying. Operation may still be running.")
        time.sleep(delay)

    def request(self, path, body=None, *, power_bi=False, git_operation=None, method=None):
        base = POWER_BI if power_bi else FABRIC
        scope = ("https://analysis.windows.net/powerbi/api" if power_bi
                 else "https://api.fabric.microsoft.com") + "/.default"
        while True:
            headers = {"Authorization": "Bearer " + self.credential.get_token(scope).token}
            if not power_bi:
                headers["x-ms-fabric-skill"] = ("git-integration-operations-cli" if git_operation
                                                else "deployment-pipelines-authoring-cli")
            response = self.session.request(
                method or ("GET" if body is None else "POST"), base + path, json=body,
                headers=headers, timeout=60, allow_redirects=False,
            )
            if response.status_code != 429:
                if git_operation and response.status_code >= 400:
                    raise git_error(response, git_operation)
                if response.status_code in (401, 403):
                    raise PermissionError(
                        f"HTTP {response.status_code} at {path}. Check runner identity, pipeline "
                        "Admin, workspace roles, Git connection and model permissions."
                    )
                response.raise_for_status()
                require(response.status_code in (200, 202), f"Unexpected HTTP {response.status_code}")
                return response
            self.wait(response)

    def call(self, path, body=None, *, result=False):
        git_operation = path.rsplit("/", 1)[-1] if path.endswith(("/git/status", "/git/myGitCredentials")) else None
        response = self.request(path, body, git_operation=git_operation)
        if response.status_code == 200:
            return response.json() if response.content else {}
        poll = "operations/" + str(UUID(response.headers["x-ms-operation-id"]))
        print(f"Waiting for Fabric Git {git_operation}" if git_operation else f"Waiting for {poll}", flush=True)
        while True:
            self.wait(response)
            response = self.request(poll, git_operation=git_operation)
            data = response.json()
            status = data["status"]
            if status == "Succeeded":
                if result:
                    return self.request(poll + "/result", git_operation=git_operation).json()
                return {"status": status, "operationId": poll.split("/")[-1]}
            if git_operation and status not in ("NotStarted", "Running"):
                raise git_error(response, git_operation)
            error = data.get("error") or {}
            require(status in ("NotStarted", "Running"),
                    f"{poll}: {status} ({error.get('errorCode', 'see operation history')})")

    def pages(self, path):
        page = path
        while True:
            data = self.call(page)
            yield from data["value"]
            if not data.get("continuationToken"):
                break
            uri = data["continuationUri"]
            require(uri.startswith(FABRIC + path + "?"), "Unexpected continuation URL")
            page = uri[len(FABRIC):]

    def job(self, workspace, item, kind, *, parameters=None):
        path = f"workspaces/{workspace}/items/{item}/jobs/"
        body = {"executionData": {"parameters": parameters}} if parameters else {}
        response = self.request(path + kind + "/instances", body)
        # Get Item Job Instance, unlike Run On Demand Item Job, omits the job type.
        job_id = str(UUID(urlsplit(response.headers["Location"]).path.rstrip("/").split("/")[-1]))
        print(f"{kind} job: {job_id}", flush=True)
        while True:
            self.wait(response)
            response = self.request(path + "instances/" + job_id)
            data = response.json()
            status = data["status"]
            if status == "Completed":
                return job_id
            error = data.get("failureReason") or {}
            require(status in ("NotStarted", "InProgress"),
                    f"Job {job_id}: {status} ({error.get('errorCode', 'see job history')})")


def repo_path(url, *, pipeline=False):
    parsed = urlsplit(url)
    legacy = re.fullmatch(r"([a-z0-9-]+)\.visualstudio\.com", parsed.hostname or "") if pipeline else None
    require(parsed.scheme == "https" and (parsed.hostname == "dev.azure.com" or legacy)
            and not parsed.password and not parsed.query and not parsed.fragment
            and parsed.port in (None, 443), "Expected an Azure Repos HTTPS URL.")
    parts = tuple(unquote(part).casefold() for part in parsed.path.strip("/").split("/"))
    if legacy:
        if len(parts) == 4 and parts[0] == "defaultcollection":
            parts = parts[1:]
        parts = (legacy[1], *parts)
    require(len(parts) == 4 and parts[2] == "_git" and all(parts), "Check the Azure Repos path.")
    return parts


def configure_git(client, workspace, head):
    env = os.environ
    require(env.get("TF_BUILD", "").lower() == "true" and not env.get("GITHUB_ACTIONS")
            and env.get("BUILD_REASON") == "Manual" and env.get("BUILD_SOURCEBRANCH") == "refs/heads/dev"
            and env.get("CALDOVA_ENABLED", "").lower() == "false" and env.get("BUILD_SOURCEVERSION") == head,
            "Use a manual Azure Pipelines run on dev with releases disabled.")
    connection_id = str(UUID(env["CALDOVA_GIT_CONNECTION_ID"]))
    repo_id = str(UUID(env["BUILD_REPOSITORY_ID"]))
    repo = repo_path(env["BUILD_REPOSITORY_URI"], pipeline=True)
    dev = client.call(f"workspaces/{workspace}/git/connection")
    details = dev["gitProviderDetails"]
    require(dev["gitConnectionState"] == "ConnectedAndInitialized"
            and details["gitProviderType"] == "AzureDevOps" and details["branchName"] == "dev"
            and details["directoryName"].strip("/") == "workspace"
            and (details["organizationName"].casefold(), details["projectName"].casefold(),
                 "_git", details["repositoryName"].casefold()) == repo,
            "Dev must already track this repository on dev at /workspace.")
    connection = client.call(f"connections/{connection_id}")
    require(connection["id"].lower() == connection_id
            and connection["displayName"] == f"Caldova Git Reader {repo_id}"
            and connection["connectivityType"] == "ShareableCloud"
            and connection["credentialDetails"]["credentialType"] == "ServicePrincipal"
            and connection["connectionDetails"]["type"] == "AzureDevOpsSourceControl"
            and repo_path(connection["connectionDetails"]["path"]) == repo,
            "Use the Terraform Git reader connection for this repository.")
    path = f"workspaces/{workspace}/git/myGitCredentials"
    expected = {"source": "ConfiguredConnection", "connectionId": connection_id}
    current = client.call(path)
    if current.get("source") == "None":
        client.request(path, expected, method="PATCH", git_operation="myGitCredentials")
        current = client.call(path)
    require(current.get("source") == expected["source"]
            and current.get("connectionId", "").lower() == connection_id,
            "The release app doesn't have the expected Git connection. Stop and review it.")
    verify_dev(client, workspace, head, setup=True)
    print("Git reader verified for the release app. No deployment requested.")


def same_workspace_tree(previous, commit):
    if not all(isinstance(ref, str) and re.fullmatch(r"[0-9a-f]{40}", ref)
               for ref in (previous, commit)):
        return False
    history = subprocess.run(["git", "merge-base", "--is-ancestor", previous, commit],
                             stderr=subprocess.PIPE)
    if history.returncode:
        return False

    def tree(ref):
        return subprocess.check_output(["git", "ls-tree", ref, "--", "workspace"], text=True)

    original = tree(previous)
    return original.startswith("040000 tree ") and original == tree(commit)


def verify_dev(client, workspace, commit, *, setup=False):
    status = client.call(f"workspaces/{workspace}/git/status", result=True)
    require(status["remoteCommitHash"] == commit, "Remote moved. Review the newer run.")
    require(status["changes"] == [], "Dev isn't clean. Review changes in Fabric before releasing.")
    previous = status["workspaceHead"]
    if previous != commit and setup:
        details = client.call(f"workspaces/{workspace}/git/connection")["gitProviderDetails"]
        require(details["branchName"] == "dev" and details["directoryName"].strip("/") == "workspace",
                "Check that Dev tracks the dev branch at /workspace.")
        require(same_workspace_tree(previous, commit),
                "Can't verify identical /workspace content. Review Dev changes and Git history.")
        print(f"Dev at {previous} matches /workspace at {commit} with no pending changes.", flush=True)
        return
    require(previous == commit,
            "Dev isn't at the reviewed commit. Have the operator review and Update from Git in Dev.")
    print(f"Dev and the remote branch match {commit} with no pending changes.", flush=True)


def inventory(client, pipeline, stage):
    items = {}
    for row in client.pages(f"{pipeline}/stages/{stage['id']}/items"):
        key = row["itemDisplayName"] + "." + row["itemType"]
        if key in REQUIRED:
            require(key not in items, f"Ambiguous item: {key}")
            items[key] = row
    require(REQUIRED <= items.keys(), f"Missing baseline items: {sorted(REQUIRED - items.keys())}")
    return items


def check_pairs(before, after):
    for key in REQUIRED:
        require(before[key].get("targetItemId") == after[key]["itemId"] and
                after[key].get("sourceItemId") == before[key]["itemId"],
                f"Check stage pairing for {key}.")


def deployment(source, target, before, after, manifest):
    selected = manifest["items"]
    require(selected and selected == sorted(set(selected)) and set(selected) <= {GOLD, REPORT},
            "Missing, duplicate or unsupported release selection.")
    check_pairs(before, after)
    return {
        "sourceStageId": source["id"], "targetStageId": target["id"],
        "note": "Caldova: " + manifest["commit"],
        "items": [{"sourceItemId": before[key]["itemId"], "itemType": before[key]["itemType"]}
                  for key in manifest["items"]],
    }


def check_bindings(client, workspace, items):
    warehouse = items[WAREHOUSE]["itemId"]
    model = items[MODEL]["itemId"]
    group = f"groups/{workspace}/"
    report = client.request(group + "reports/" + items[REPORT]["itemId"], power_bi=True).json()
    require(report["datasetId"] == model, "Report points outside the target model.")
    endpoint = client.call(f"workspaces/{workspace}/warehouses/{warehouse}")["properties"]["connectionString"]
    datasets = group + f"datasets/{model}/"
    sources = client.request(datasets + "datasources", power_bi=True).json()["value"]
    require(len(sources) == 1, "Expected exactly one Warehouse connection.")
    connection = sources[0]["connectionDetails"]
    host = endpoint.lower().removeprefix("tcp:").split(",")[0].split(":")[0]
    require(connection["server"].lower() == host and connection["database"].lower() == warehouse.lower(),
            "Verify the target SQL endpoint and Warehouse ID before refresh.")
    return datasets


def verify_cards(client, datasets, stage, expected=None):
    data = client.request(datasets + "executeQueries", {"queries": [{"query": solution.QUERY}],
                          "serializerSettings": {"includeNulls": True}},
                          power_bi=True).json()
    result, = data["results"]
    table, = result["tables"]
    require(not any("error" in part for part in (data, result, table)) and len(table["rows"]) == 1,
            f"{stage}: couldn't query the model.")
    actual = table["rows"][0]
    require(set(actual) == {"[Open]", "[Aged]"} and all(type(n) is int for n in actual.values()),
            f"{stage}: missing or invalid model results.")
    if expected is None:
        print(f"{stage} baseline: {actual}")
    else:
        print(f"{stage}: expected={expected}, actual={actual}")
        require(actual == expected, f"{stage}: Expected model results: {expected}. Got {actual}.")
    return actual


def stamp(items):
    # Deployment metadata detects another deployment, not arbitrary portal edits.
    return {key: [row["itemId"], row.get("lastDeploymentTime")] for key, row in items.items()}


def stages_for(client, pipeline, workspaces):
    stages = sorted(client.pages(pipeline + "/stages"), key=lambda s: s["order"])
    require([s["displayName"] for s in stages] == ["Dev", "Test", "Production"]
            and [s["workspaceId"] for s in stages] == workspaces and len(set(workspaces)) == 3,
            "Check the practice pipeline assignments against Terraform outputs.")
    return stages


def baseline_check(client, pipeline, workspaces, head):
    stages = stages_for(client, pipeline, workspaces)
    if os.getenv("GITHUB_ACTIONS") == "true" or os.getenv("TF_BUILD", "").lower() == "true":
        credentials = client.call(f"workspaces/{workspaces[0]}/git/myGitCredentials")
        require(credentials.get("source") == "ConfiguredConnection" and credentials.get("connectionId"),
                "The runner needs a configured Git connection in Dev. "
                "Set My Git Credentials as the release app, not the operator. See SETUP.md.")
    verify_dev(client, workspaces[0], head, setup=True)
    previous = None
    for stage in stages:
        items = inventory(client, pipeline, stage)
        if previous:
            check_pairs(previous, items)
        datasets = check_bindings(client, stage["workspaceId"], items)
        verify_cards(client, datasets, stage["displayName"])
        previous = items


def promote(client, pipeline, workspaces, manifest, production, receipt):
    plan = manifest.get("testPlan")
    require(manifest["target"] in ("test", "production") and
            (not production or (manifest["target"] == "production" and not plan)),
            "This release stops after Test.")
    stages = stages_for(client, pipeline, workspaces)
    source, target = stages[1:] if production else stages[:2]
    before = inventory(client, pipeline, source)
    after = inventory(client, pipeline, target)
    body = deployment(source, target, before, after, manifest)
    expected = manifest["expected"]
    workspace = target["workspaceId"]
    if not production:
        verify_dev(client, source["workspaceId"], manifest["commit"])
        datasets = check_bindings(client, source["workspaceId"], before)
        verify_cards(client, datasets, "Dev", expected["Dev"])
    else:
        require(receipt["manifest"] == manifest and receipt["pipeline"] == pipeline and
                receipt["workspaces"] == workspaces and receipt["tested"] == stamp(before),
                "Test has changed or the receipt is for another run. Retest.")
        datasets = check_bindings(client, source["workspaceId"], before)
        require(verify_cards(client, datasets, "Test", expected["Test"]) == receipt["cards"],
                "Test results changed.")
    check_bindings(client, workspace, after)
    path = pipeline + "/deploy"
    if plan:
        import plan_experiment
        require(manifest["target"] == "test" and manifest["items"] == [GOLD]
                and manifest["state"] == "feature", "Unsupported Test plan selection.")
        pending = plan_experiment.prepare(client, workspace, after, plan)
        body["options"] = {"deploymentPlan": {"itemId": plan, "referenceType": "ByItemId"}}
        path += "?beta=true"
    if not production:
        verify_dev(client, source["workspaceId"], manifest["commit"])
    print(f"Promoting to {target['displayName']}: {manifest['items']}", flush=True)
    operation = client.call(path, body)
    require(operation.get("status") == "Succeeded", "Deployment did not succeed.")
    if not production:
        verify_dev(client, source["workspaceId"], manifest["commit"])
    current = inventory(client, pipeline, target)
    require(all(current[k]["itemId"] == after[k]["itemId"] for k in REQUIRED),
            "Target items changed identity. Check the baseline.")
    check_pairs(before, current)
    require(all(current[k].get("lastDeploymentTime") and
                current[k]["lastDeploymentTime"] != after[k].get("lastDeploymentTime")
                for k in manifest["items"]), "Missing fresh deployment evidence. Inspect stage history.")
    require(all(current[k].get("lastDeploymentTime") == after[k].get("lastDeploymentTime")
                for k in REQUIRED - set(manifest["items"])), "Unexpected deployment outside the selection.")
    datasets = check_bindings(client, workspace, current)
    if plan:
        jobs = plan_experiment.completed_jobs(client, pending)
    else:
        jobs = [
            client.job(workspace, current[FLOW]["itemId"], "Pipeline"),
            client.job(workspace, current[VALIDATOR]["itemId"], "RunNotebook",
                       parameters={"EXPECTED_STATE": {"type": "string", "value": manifest["state"]}}),
        ]
    stage = target["displayName"]
    cards = verify_cards(client, datasets, stage, expected[stage])
    result = {"manifest": manifest, "pipeline": pipeline, "workspaces": workspaces,
              "operation": operation.get("operationId") or operation.get("id"),
              "tested": stamp(current), "jobs": jobs, "cards": cards}
    if plan:
        require(result["operation"], "Missing deployment operation ID. Inspect the Test history.")
        result["actionEvidence"] = "Requires manual correlation"
        print("Test model matched. Confirm the job IDs against the deployment plan action history.")
    else:
        print(f"{target['displayName']} verified: {cards}")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", choices=["configure-git", "baseline", "test", "production"])
    args = parser.parse_args()
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    pipeline = "deploymentPipelines/" + str(UUID(os.environ["CALDOVA_PIPELINE_ID"]))
    workspaces = [str(UUID(os.environ[f"CALDOVA_{name}_ID"])) for name in ("DEV", "TEST", "PROD")]
    if args.target == "configure-git":
        configure_git(Client(), workspaces[0], head)
        return
    anchor = os.environ["CALDOVA_BASE"]
    if args.target == "baseline":
        require(head == anchor and os.environ["CALDOVA_ENABLED"].lower() == "false",
                "Run the manual baseline on the initial dev commit with releases disabled.")
        baseline_check(Client(), pipeline, workspaces, head)
        release_history.record(head, anchor, pipeline, workspaces)
        return
    manifest = json.loads(Path("release.json").read_text())
    require(manifest == reviewed(anchor, release=True), "Wrong revision, solution tests or item set.")
    production = args.target == "production"
    path = Path("test-receipt.json")
    receipt = json.loads(path.read_text()) if production else None
    if not production:
        prior = release_history.previous_run(manifest["parent"], anchor, pipeline, workspaces)
        print(f"Verified parent in run {prior}.")
    result = promote(Client(), pipeline, workspaces, manifest, production, receipt)
    if not production:
        path.write_text(json.dumps(result, indent=2) + "\n")
    if not manifest.get("testPlan") and (production or manifest["target"] == "test"):
        release_history.record(head, anchor, pipeline, workspaces)


if __name__ == "__main__":
    main()
