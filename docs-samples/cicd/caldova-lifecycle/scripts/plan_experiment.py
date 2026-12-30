"""Preflight the existing Test plan and collect action evidence without starting jobs."""

from base64 import b64decode
from datetime import datetime, timezone
import json
import time
from uuid import UUID

import yaml
from scope_check import ROOT, solution


def part(client, path, name):
    payload = client.call(path + "/getDefinition", {}, result=True)
    entry, = [row for row in payload["definition"]["parts"] if row["path"] == name]
    if entry["payloadType"] != "InlineBase64":
        raise ValueError(f"Can't inspect {name}.")
    return b64decode(entry["payload"], validate=True)


def prepare(client, workspace, items, plan_id):
    root = f"workspaces/{workspace}/"
    plan = root + "deploymentPlans/" + str(UUID(plan_id))
    library = root + "variableLibraries/" + items["VL_Caldova.VariableLibrary"]["itemId"]
    if client.call(library)["properties"]["activeValueSetName"] != "test":
        raise ValueError("Activate the test value set before attaching the Test plan.")
    expected = yaml.safe_load((ROOT / "examples/test-plan.yml").read_bytes())
    group, = expected["groups"]
    process, validate = group["postActions"]
    paths = []
    for key, reference in [(solution.GOLD, group),
                           ("PL_Orchestrate_Recall_Medallion.DataPipeline", process["job"]),
                           ("NB_Validate_Environment.Notebook", validate["job"])]:
        path = root + "items/" + items[key]["itemId"]
        platform = json.loads(part(client, path, ".platform"))
        logical_id = UUID(platform["config"]["logicalId"])
        if not logical_id.int:
            raise ValueError(f"Missing Test logical ID for {key}.")
        reference["logicalId"] = str(logical_id)
        if key != solution.GOLD:
            paths.append(path + "/jobs/instances")
    if yaml.safe_load(part(client, plan, "plan.yml")) != expected:
        raise ValueError("The Test plan must match the reviewed group, actions, order and parameters.")
    pending = {}
    for path in paths:
        jobs = list(client.pages(path))
        if any(job["status"] not in ("Completed", "Failed", "Cancelled", "Deduped") for job in jobs):
            raise ValueError("A Test job may be running. Check Monitor before deploying.")
        pending[path] = {job["id"] for job in jobs}
    return pending


def completed_jobs(client, pending):
    def utc(value):
        stamp = datetime.fromisoformat(value)
        return stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)

    # Job history can lag deployment completion. Re-read both items, never start jobs.
    deadline = min(client.deadline, time.monotonic() + 120)
    seen = {}
    while True:
        jobs = []
        for path, known in pending.items():
            fresh = [row for row in client.pages(path) if row["id"] not in known]
            if not fresh:
                continue
            job = fresh[0]
            if (len(fresh) != 1 or seen.setdefault(path, job["id"]) != job["id"]
                    or job["itemId"] != path.split("/")[-3]):
                raise ValueError("Ambiguous Test action history. Check Monitor; don't rerun.")
            if job["status"] == "Completed":
                jobs.append(job)
            elif job["status"] not in ("NotStarted", "InProgress"):
                raise ValueError(f"Test job {job['id']}: {job['status']}. Inspect Monitor.")
        if len(jobs) == 2:
            break
        if time.monotonic() + 10 > deadline:
            raise TimeoutError("Missing completed Test jobs. Check Monitor; don't rerun the deployment.")
        time.sleep(10)
    process, validate = jobs
    if utc(process["endTimeUtc"]) > utc(validate["startTimeUtc"]):
        raise ValueError("Validation started before processing finished.")
    return [job["id"] for job in jobs]
