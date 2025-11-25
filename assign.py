"""Assign eligible investigations concurrently across configured regions."""

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from threading import Event


@dataclass(frozen=True)
class RegionalAssignment:
    assignee: str
    minimum_age: timedelta = timedelta()
    customers: frozenset = frozenset()


def collect_cases(client, query, *, region_field, customer_field, tenant_field):
    for item in client.query_work_items(query):
        fields = item["fields"]
        yield {
            "id": item["id"],
            "revision": item["rev"],
            "region": fields.get(region_field),
            "customer": fields.get(customer_field),
            "tenant_id": fields.get(tenant_field),
            "state": fields["System.State"],
            "created_at": fields["System.CreatedDate"],
        }


def assign_region(region, cases, rule, update, now):
    assignments = []
    for case in cases:
        if case["state"] != "New":
            continue
        if rule.customers and case.get("customer") not in rule.customers:
            continue
        if rule.minimum_age:
            created = datetime.fromisoformat(case["created_at"].replace("Z", "+00:00"))
            if now - created < rule.minimum_age:
                continue
        updated = dict(case, assignee=rule.assignee, state="Under Investigation")
        if update is not None:
            update(region, updated)
        assignments.append(updated)
    return assignments


def assign_cases(cases, regional_assignees, *, update=None, max_workers=8, now=None):
    if not regional_assignees:
        return []
    now = now or datetime.now(timezone.utc)
    grouped = defaultdict(list)
    seen = set()
    for case in cases:
        region = case["region"]
        if region not in regional_assignees:
            continue
        if "id" in case:
            key = (region, case["id"])
            if key in seen:
                continue
            seen.add(key)
        grouped[region].append(case)
    with ThreadPoolExecutor(max_workers=min(max_workers, len(regional_assignees))) as pool:
        tasks = [
            pool.submit(
                assign_region, region, grouped[region],
                RegionalAssignment(rule) if isinstance(rule, str) else rule,
                update, now,
            )
            for region, rule in regional_assignees.items()
        ]
        return [assignment for task in tasks for assignment in task.result()]


def update_devops(clients):
    def update(region, case):
        clients[region].assign(
            case["id"], case["revision"], case["assignee"], case["state"]
        )
    return update


def poll_assignments(fetch_cases, load_schedule, update, *, interval, stop: Event):
    """Run successive assignment cycles with a caller-owned stop signal."""
    if interval <= 0:
        raise ValueError("Polling interval must be positive.")
    while not stop.is_set():
        assign_cases(fetch_cases(), load_schedule(), update=update)
        stop.wait(interval)


if __name__ == "__main__":
    cases = [
        {"id": 1, "region": "region-a", "state": "New"},
        {"id": 2, "region": "region-b", "state": "New"},
    ]
    print(assign_cases(cases, {"region-a": "analyst-a", "region-b": "analyst-b"}))
