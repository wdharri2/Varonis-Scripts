import ssl
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from io import StringIO
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch
from urllib.error import HTTPError

import IPDB_multiple_IPs_shareable as reputation
import api_transport
import extract_tenant_ids
from Openjumpbox import PipelineExecutor, discover_cases, load_state, reconcile, save_state
from assign import RegionalAssignment, assign_cases, collect_cases, update_devops
from close_note_corrections import normalize
from devops_client import DevOpsClient
from domain import extract as extract_hosts


class ProvisioningTests(unittest.TestCase):
    def test_checkpoint_partial_failure_and_expiry(self):
        now = datetime(2025, 1, 1, tzinfo=timezone.utc)
        cases = [{"region": "demo", "tenant_id": str(n)} for n in range(4)]
        actions = []

        def fail_later(action):
            if len(actions) == 2:
                raise RuntimeError("Synthetic failure")
            actions.append(action)

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "state.json"
            checkpoint = lambda state: save_state(path, state)
            with self.assertRaises(RuntimeError):
                reconcile(cases, {}, fail_later, batch_size=1, now=now, checkpoint=checkpoint)
            state = load_state(path)
            self.assertEqual(state["demo"]["permissions"], ["0", "1"])
            retry = reconcile(cases, state, actions.append, now=now, checkpoint=checkpoint)
            self.assertEqual(retry, [("grant_permissions", "demo", ("2", "3"))])
            self.assertEqual(reconcile(cases, state, actions.append, now=now), [])
            later = reconcile(cases, state, actions.append, now=now + timedelta(days=1))
            self.assertEqual(later[0][0], "create_jumpbox")

    def test_discovery_and_pipeline_adapter(self):
        client = Mock()
        client.query_work_items.return_value = [{"fields": {"r": "region-a", "t": "demo-1"}}]
        cases = discover_cases([(client, "synthetic query")], {"region": "r", "tenant_id": "t"})
        reconcile(cases, {}, PipelineExecutor(client, 1, 2))
        client.run_pipeline.assert_called_once_with(1, {"region": "region-a", "tenant_id": "demo-1"})

    def test_corrupt_state_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "state.json"
            path.write_text("{", encoding="utf-8")
            with self.assertRaises(ValueError):
                load_state(path)


class AssignmentTests(unittest.TestCase):
    def test_concurrency_age_customer_and_revision(self):
        now = datetime(2025, 1, 1, 12, tzinfo=timezone.utc)
        base = {"state": "New", "customer": "sample", "revision": 3}
        cases = [
            dict(base, id=1, region="a", created_at="2025-01-01T11:00:00Z"),
            dict(base, id=2, region="b", created_at="2025-01-01T11:59:00Z"),
            dict(base, id=3, region="a", created_at="2025-01-01T11:59:00Z"),
            dict(base, id=4, region="a", created_at="2025-01-01T11:00:00Z", customer="other"),
            dict(base, id=5, region="b", state="Closed"),
        ]
        clients = {"a": Mock(), "b": Mock()}
        barrier = threading.Barrier(2, timeout=5)
        for client in clients.values():
            client.assign.side_effect = lambda *args: barrier.wait()
        result = assign_cases(
            cases + [cases[0]],
            {"a": RegionalAssignment("analyst-a", timedelta(minutes=5), frozenset({"sample"})),
             "b": "analyst-b"},
            update=update_devops(clients), now=now,
        )
        self.assertEqual([case["id"] for case in result], [1, 2])
        clients["a"].assign.assert_called_once_with(1, 3, "analyst-a", "Under Investigation")
        self.assertEqual(cases[0]["state"], "New")

    @patch.dict("os.environ", {"DEMO_DEVOPS_CREDENTIAL": "mock-value"}, clear=True)
    def test_devops_requests(self):
        transport = Mock(side_effect=[
            {"workItems": [{"id": 5}]},
            {"id": 5, "rev": 3, "fields": {
                "System.State": "New", "System.CreatedDate": "2025-01-01T11:00:00Z",
                "DemoRegion": "region-a",
            }},
            {},
        ])
        client = DevOpsClient("demo-org", "demo project", "DEMO_DEVOPS_CREDENTIAL", transport=transport)
        cases = collect_cases(client, "synthetic query", region_field="DemoRegion",
                              customer_field="DemoCustomer", tenant_field="DemoTenant")
        assign_cases(cases, {"region-a": "analyst"}, update=update_devops({"region-a": client}))
        query, get_item, update = transport.call_args_list
        self.assertIn("/demo-org/demo%20project/", query.args[0])
        self.assertEqual(query.kwargs["body"], {"query": "synthetic query"})
        self.assertEqual(get_item.kwargs["method"], "GET")
        self.assertEqual(update.kwargs["method"], "PATCH")
        self.assertEqual(update.kwargs["body"][0], {"op": "test", "path": "/rev", "value": 3})


class ReputationTests(unittest.TestCase):
    @patch.dict("os.environ", {}, clear=True)
    @patch.object(reputation, "request_json")
    def test_missing_credentials_and_invalid_ip(self, request):
        for address in ("192.0.2.1", "invalid", "fe80::1%demo"):
            with self.assertRaises(ValueError):
                reputation.lookup(address)
        request.assert_not_called()

    @patch.dict("os.environ", {
        "ABUSEIPDB_API_KEY": "mock-abuse", "VIRUSTOTAL_API_KEY": "mock-vt",
    }, clear=True)
    @patch.object(reputation, "request_json")
    def test_headers_and_partial_success(self, request):
        request.side_effect = [api_transport.ApiError("HTTP 429"), {"data": {}}]
        result = reputation.lookup("2001:db8::1", timeout=4)
        self.assertEqual(result["abuseipdb"], {"error": "HTTP 429"})
        self.assertEqual(result["virustotal"], {"data": {}})
        for call, header, key in zip(
            request.call_args_list, ("Key", "x-apikey"), ("mock-abuse", "mock-vt")
        ):
            self.assertNotIn(key, call.args[0])
            self.assertEqual(call.args[1][header], key)
            self.assertEqual(call.kwargs["timeout"], 4)

    @patch.object(api_transport, "build_opener")
    def test_verified_tls_and_redirect_policy(self, build_opener):
        opener = build_opener.return_value
        opener.open.return_value.__enter__.return_value = StringIO('{"data": {}}')
        self.assertEqual(api_transport.request_json("https://example.com", {}, timeout=3), {"data": {}})
        https_handler, redirects = build_opener.call_args.args
        self.assertEqual(https_handler._context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(https_handler._context.check_hostname)
        self.assertIsNone(redirects.redirect_request(None, None, 302, "", {}, "https://example.org"))
        self.assertEqual(opener.open.call_args.kwargs["timeout"], 3)

    @patch.object(api_transport, "build_opener")
    def test_http_error_omits_response_and_credentials(self, build_opener):
        response = MagicMock()
        build_opener.return_value.open.side_effect = HTTPError(
            "https://example.com/private", 403, "private details", {}, response
        )
        with self.assertRaisesRegex(api_transport.ApiError, "^HTTP 403$"):
            api_transport.request_json("https://example.com", {"Key": "mock-value"})
        response.close.assert_called_once()


class LocalUtilitiesTests(unittest.TestCase):
    def test_csv_normalization_and_opt_in_removal(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "input.csv"
            path.write_text(" TENANT_ID ,tenant_id\n 1,2\n2,\n3\n", encoding="utf-8")
            with patch("sys.argv", ["extract", str(path), "--batch-size", "2"]):
                with patch("sys.stdout", new_callable=StringIO) as output:
                    extract_tenant_ids.main()
            self.assertEqual(output.getvalue(), "1,2\n3\n")
            self.assertTrue(path.exists())
            with patch("sys.argv", ["extract", str(path), "--delete-input", "--batch-size", "0"]):
                with patch("sys.stderr", new_callable=StringIO), self.assertRaises(SystemExit):
                    extract_tenant_ids.main()
            self.assertTrue(path.exists())
            with patch("sys.argv", ["extract", str(path), "--delete-input"]):
                with patch("sys.stdout", new_callable=StringIO):
                    extract_tenant_ids.main()
            self.assertFalse(path.exists())

    def test_hostname_and_text(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "hosts.csv"
            path.write_text("id,host\n1,https://Example.COM./path\n2,example.com\n", encoding="utf-8")
            self.assertEqual(extract_hosts(path, column=2, header=True), ["example.com"])
            self.assertEqual(extract_hosts(path, column=2, header=True, last_label=True), ["com"])
        self.assertEqual(normalize('Synthetic case 12 34: "behaviour"'), "Synthetic case 1234: 'behavior'")


if __name__ == "__main__":
    unittest.main()
