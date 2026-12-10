"""Reconcile regional jumpbox provisioning and access grants."""

import argparse
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile


def load_state(path):
    try:
        with Path(path).open(encoding="utf-8") as handle:
            state = json.load(handle)
    except FileNotFoundError:
        return {}
    if not isinstance(state, dict):
        raise ValueError("Provisioning state must be a JSON object.")
    return state


def save_state(path, state):
    path = Path(path)
    with NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, delete=False
    ) as handle:
        temporary = Path(handle.name)
        try:
            json.dump(state, handle, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def discover_cases(sources, fields):
    """Map configured work-item fields to provisioning inputs."""
    for client, query in sources:
        for item in client.query_work_items(query):
            values = item["fields"]
            case = {name: values.get(field) for name, field in fields.items()}
            if case.get("region") and case.get("tenant_id"):
                yield case


class PipelineExecutor:
    def __init__(self, client, create_pipeline, grant_pipeline):
        self.client = client
        self.create_pipeline = create_pipeline
        self.grant_pipeline = grant_pipeline

    def __call__(self, action):
        operation, region, payload = action
        if operation == "create_jumpbox":
            self.client.run_pipeline(self.create_pipeline, {**payload, "region": region})
        elif operation == "grant_permissions":
            self.client.run_pipeline(
                self.grant_pipeline, {"region": region, "tenant_ids": list(payload)}
            )
        else:
            raise ValueError("Unknown provisioning operation.")


def reconcile(cases, state, executor, *, checkpoint=None, batch_size=15,
              lifetime=timedelta(hours=24), now=None):
    if batch_size < 1 or lifetime <= timedelta(0):
        raise ValueError("Batch size and lifetime must be positive.")
    now = now or datetime.now(timezone.utc)
    by_region = {}
    for case in cases:
        region = case["region"]
        tenant = case["tenant_id"]
        by_region.setdefault(region, {}).setdefault(tenant, case)

    actions = []
    for region, tenants in by_region.items():
        resources = state.get(region)
        if resources is None or datetime.fromisoformat(resources["created_at"]) + lifetime <= now:
            parent = next(iter(tenants.values()))
            action = ("create_jumpbox", region, parent)
            executor(action)
            resources = {"created_at": now.isoformat(), "permissions": [parent["tenant_id"]]}
            state[region] = resources
            if checkpoint is not None:
                checkpoint(state)
            actions.append(action)

        missing = [tenant for tenant in tenants if tenant not in resources["permissions"]]
        for start in range(0, len(missing), batch_size):
            batch = tuple(missing[start:start + batch_size])
            action = ("grant_permissions", region, batch)
            executor(action)
            resources["permissions"].extend(batch)
            if checkpoint is not None:
                checkpoint(state)
            actions.append(action)
    return actions


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, default=Path("tenant_regions.json"))
    args = parser.parse_args()
    cases = [
        {"region": "region-a", "tenant_id": "demo-001"},
        {"region": "region-a", "tenant_id": "demo-002"},
        {"region": "region-b", "tenant_id": "demo-003"},
    ]
    actions = reconcile(
        cases, load_state(args.state), lambda action: None,
        checkpoint=lambda state: save_state(args.state, state),
    )
    print(f"Simulated {len(actions)} provisioning actions.")


if __name__ == "__main__":
    main()
