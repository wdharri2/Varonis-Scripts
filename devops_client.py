"""Configurable Azure DevOps REST adapter for the archived workflows."""

import base64
import os
from urllib.parse import quote, urlencode

from api_transport import ApiError, request_json


class DevOpsClient:
    def __init__(self, organization, project, token_env, *, transport=request_json):
        if not organization or not project or any(
            part in {".", ".."} for part in (organization, project)
        ):
            raise ValueError("Organization and project are required.")
        self.base = "https://dev.azure.com/" + "/".join(
            quote(part, safe="") for part in (organization, project)
        )
        token = os.environ.get(token_env)
        if not token:
            raise ValueError("The configured DevOps token is missing.")
        self.authorization = "Basic " + base64.b64encode(
            (":" + token).encode("utf-8")
        ).decode("ascii")
        self.transport = transport

    def _request(self, route, *, method="GET", body=None, patch=False, **params):
        query = urlencode({"api-version": "7.1", **params})
        return self.transport(
            f"{self.base}/_apis/{route}?{query}",
            {
                "Authorization": self.authorization,
                "Accept": "application/json",
                "Content-Type": (
                    "application/json-patch+json" if patch else "application/json"
                ),
            },
            method=method,
            body=body,
        )

    def query_work_items(self, query):
        result = self._request("wit/wiql", method="POST", body={"query": query})
        for item in result["workItems"]:
            yield self._request(f"wit/workitems/{int(item['id'])}")

    def assign(self, item_id, revision, assignee, state):
        return self._request(
            f"wit/workitems/{int(item_id)}",
            method="PATCH",
            patch=True,
            body=[
                {"op": "test", "path": "/rev", "value": int(revision)},
                {"op": "add", "path": "/fields/System.AssignedTo", "value": assignee},
                {"op": "add", "path": "/fields/System.State", "value": state},
            ],
        )

    def run_pipeline(self, pipeline_id, parameters):
        result = self._request(
            f"pipelines/{int(pipeline_id)}/runs",
            method="POST",
            body={"templateParameters": parameters},
        )
        if not result.get("id"):
            raise ApiError("Pipeline submission returned no run ID.")
        return result["id"]
