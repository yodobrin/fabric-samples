"""Require a successful hosted checkpoint for the immediate parent in this installation."""

from hashlib import sha256
import os
from pathlib import Path
from urllib.parse import urlsplit


def marker(commit, anchor, pipeline, workspaces):
    installation = "|".join([anchor, pipeline, *workspaces])
    return f"verified-{commit}-{sha256(installation.encode()).hexdigest()[:16]}"


def record(commit, anchor, pipeline, workspaces):
    name = marker(commit, anchor, pipeline, workspaces)
    Path("checkpoint.txt").write_text(name + "\n")
    if os.getenv("GITHUB_ACTIONS") == "true":
        with open(os.environ["GITHUB_OUTPUT"], "a") as output:
            print(f"checkpoint={name}", file=output)
    else:
        print(f"##vso[task.setvariable variable=checkpoint]{name}")


def previous_run(parent, anchor, pipeline, workspaces):
    import requests

    env = os.environ
    expected = marker(parent, anchor, pipeline, workspaces)
    baseline = parent == anchor

    def get(path, **params):
        response = requests.get(root + path, params=params, timeout=30, allow_redirects=False,
                                headers={"Authorization": "Bearer " + env["CALDOVA_HISTORY_TOKEN"]})
        if response.status_code != 200:
            raise RuntimeError(f"Can't read release history (HTTP {response.status_code}). "
                               "Check Actions read or Azure Pipelines View builds access.")
        return response.json()

    if env.get("GITHUB_ACTIONS") == "true":
        root = f"https://api.github.com/repos/{env['GITHUB_REPOSITORY']}/actions/"
        event = "workflow_dispatch" if baseline else "push"
        runs = get("workflows/release.yml/runs", branch="dev", head_sha=parent,
                   event=event, per_page=100 if baseline else 1)["workflow_runs"]
        for run in runs:
            if run["head_sha"] == parent and run["conclusion"] == "success":
                artifacts = get(f"runs/{run['id']}/artifacts", per_page=100)["artifacts"]
                if any(a["name"] == expected and not a["expired"] for a in artifacts):
                    return run["id"]
    elif env.get("TF_BUILD", "").lower() == "true":
        url = urlsplit(env["SYSTEM_COLLECTIONURI"])
        if url.scheme != "https" or not (url.hostname == "dev.azure.com"
                                         or (url.hostname or "").endswith(".visualstudio.com")):
            raise ValueError("Expected an Azure DevOps Services collection.")
        root = env["SYSTEM_COLLECTIONURI"].rstrip("/") + f"/{env['SYSTEM_TEAMPROJECTID']}/_apis/build/"
        rows = get("builds", definitions=env["SYSTEM_DEFINITIONID"], branchName="refs/heads/dev",
                   reasonFilter="manual" if baseline else "individualCI",
                   queryOrder="queueTimeDescending", **{"$top": 100, "api-version": "7.1"})["value"]
        for run in rows:
            if run["sourceVersion"] != parent:
                continue
            if run.get("result") == "succeeded" and run["status"] == "completed":
                artifacts = get(f"builds/{run['id']}/artifacts", **{"api-version": "7.1"})["value"]
                if any(a["name"] == expected for a in artifacts):
                    return run["id"]
            # Setup also queues ConfigureGit. Never skip a newer actual release.
            if not baseline:
                break
    raise ValueError(f"No successful release checkpoint for {parent}. Check the previous run, "
                     "artifact retention and installation settings. Don't advance CALDOVA_BASE.")
