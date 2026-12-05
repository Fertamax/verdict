"""Helius connector-mode tests (2026-12-06).

Connector mode is an explicit opt-in (HELIUS_VIA_CONNECTOR=1)
for Muse local runs: HybridRpc primary calls go through the
custom.helius connector helper subprocess, which applies the
Secure Vault surrogate itself. No key exists in this process.
Covers mode selection, helper-missing safety, per-call fallback
to the public RPC, surrogate scrubbing, keyless default, and
client cap wiring. No network, no real helper: the runner is
injected.
"""

import json
import os
import tempfile
import unittest
import urllib.error
from unittest import mock

from tailscout.launch_client import LaunchClient
from tailscout.rpc_config import (CONNECTOR_URL, LABEL_HELIUS,
                                  LABEL_PUBLIC, PUBLIC_RPC_URL,
                                  HybridRpc, connector_mode,
                                  rpc_endpoints)


class FakeResp:
    def __init__(self, body: dict):
        self._body = json.dumps(body).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self._body


def ok_body(result=None):
    return {"jsonrpc": "2.0", "id": 1,
            "result": {"value": 7} if result is None else result}


def helper_env(tmp: str) -> dict:
    path = os.path.join(tmp, "helius_rpc.py")
    with open(path, "w") as fh:
        fh.write("# test double, never executed\n")
    return {"HELIUS_VIA_CONNECTOR": "1",
            "HELIUS_CONNECTOR_HELPER": path}


class TestConnectorModeSelection(unittest.TestCase):
    def test_flag_off_is_off(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = helper_env(tmp)
            env["HELIUS_VIA_CONNECTOR"] = ""
            self.assertFalse(connector_mode(env))

    def test_flag_on_helper_missing_is_off(self):
        env = {"HELIUS_VIA_CONNECTOR": "1",
               "HELIUS_CONNECTOR_HELPER": "/nonexistent/helius_rpc.py"}
        self.assertFalse(connector_mode(env))

    def test_flag_on_helper_present_is_on(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertTrue(connector_mode(helper_env(tmp)))

    def test_connector_chain(self):
        with tempfile.TemporaryDirectory() as tmp:
            eps = rpc_endpoints(environ=helper_env(tmp))
        self.assertEqual(len(eps), 2)
        self.assertEqual(eps[0].url, CONNECTOR_URL)
        self.assertEqual(eps[0].label, LABEL_HELIUS)
        self.assertTrue(eps[0].is_helius)
        self.assertTrue(eps[0].via_connector)
        self.assertEqual(eps[0].sig_cap, 10000)
        self.assertEqual(eps[1].url, PUBLIC_RPC_URL)
        self.assertEqual(eps[1].label, LABEL_PUBLIC)
        self.assertFalse(eps[1].via_connector)

    def test_explicit_url_overrides_connector(self):
        with tempfile.TemporaryDirectory() as tmp:
            eps = rpc_endpoints(rpc_url="https://example.invalid/rpc",
                                environ=helper_env(tmp))
        self.assertEqual(len(eps), 1)
        self.assertFalse(eps[0].via_connector)

    def test_keyless_default_unchanged(self):
        eps = rpc_endpoints(environ={})
        self.assertEqual(len(eps), 1)
        self.assertEqual(eps[0].url, PUBLIC_RPC_URL)
        rpc = HybridRpc(environ={}, min_interval=0,
                        sleep_fn=lambda s: None)
        self.assertFalse(rpc.using_helius)
        self.assertEqual(rpc.url, PUBLIC_RPC_URL)


class TestConnectorTransport(unittest.TestCase):
    def make_rpc(self, runner, retries=2):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        return HybridRpc(environ=helper_env(self._tmp.name),
                         min_interval=0, retries=retries,
                         sleep_fn=lambda s: None,
                         connector_runner=runner)

    def test_connector_success_labels_helius(self):
        seen = []

        def runner(payload, timeout):
            seen.append(json.loads(payload))
            return json.dumps({"status": 200, "body": ok_body()})

        def no_http(req, timeout=None):
            raise AssertionError("urlopen must not run")

        with mock.patch("urllib.request.urlopen", no_http):
            rpc = self.make_rpc(runner)
            out = rpc.call("getSlot", [])
        self.assertEqual(out, {"value": 7})
        self.assertEqual(rpc.last_source, LABEL_HELIUS)
        self.assertTrue(rpc.using_helius)
        self.assertEqual(seen[0]["method"], "getSlot")

    def test_connector_failure_falls_back_to_public(self):
        def runner(payload, timeout):
            raise OSError("helper down")

        def fake(req, timeout=None):
            return FakeResp(ok_body())

        with mock.patch("urllib.request.urlopen", fake):
            rpc = self.make_rpc(runner)
            out = rpc.call("getSlot", [])
        self.assertEqual(out, {"value": 7})
        self.assertEqual(rpc.last_source, LABEL_PUBLIC)

    def test_connector_http_error_falls_back(self):
        def runner(payload, timeout):
            return json.dumps({"status": 503, "body": {}})

        def fake(req, timeout=None):
            return FakeResp(ok_body())

        with mock.patch("urllib.request.urlopen", fake):
            rpc = self.make_rpc(runner)
            out = rpc.call("getSlot", [])
        self.assertEqual(out, {"value": 7})
        self.assertEqual(rpc.last_source, LABEL_PUBLIC)

    def test_connector_rpc_error_non_429_returns_none(self):
        def runner(payload, timeout):
            return json.dumps({"status": 200, "body": {
                "jsonrpc": "2.0", "id": 1,
                "error": {"code": -32602, "message": "invalid"}}})

        rpc = self.make_rpc(runner, retries=3)
        self.assertIsNone(rpc.call("getSlot", []))
        self.assertIn("-32602", rpc.last_error or "")

    def test_connector_429_falls_back(self):
        def runner(payload, timeout):
            return json.dumps({"status": 200, "body": {
                "jsonrpc": "2.0", "id": 1,
                "error": {"code": 429, "message": "slow down"}}})

        def fake(req, timeout=None):
            return FakeResp(ok_body())

        with mock.patch("urllib.request.urlopen", fake):
            rpc = self.make_rpc(runner, retries=1)
            out = rpc.call("getSlot", [])
        self.assertEqual(out, {"value": 7})
        self.assertEqual(rpc.last_source, LABEL_PUBLIC)

    def test_surrogate_scrubbed_from_error(self):
        def runner(payload, timeout):
            raise OSError("auth failed for hsurr:abc123XYZ")

        def fake(req, timeout=None):
            raise urllib.error.URLError("down")

        with mock.patch("urllib.request.urlopen", fake):
            rpc = self.make_rpc(runner, retries=1)
            rpc.call("getSlot", [])
        self.assertNotIn("hsurr:", rpc.last_error or "")

    def test_both_paths_fail_bounded(self):
        calls = []

        def runner(payload, timeout):
            calls.append("connector")
            raise OSError("down")

        def fake(req, timeout=None):
            calls.append("http")
            raise urllib.error.URLError("down")

        with mock.patch("urllib.request.urlopen", fake):
            rpc = self.make_rpc(runner, retries=2)
            self.assertIsNone(rpc.call("getSlot", []))
        self.assertEqual(len(calls), 4)  # retries x endpoints


class TestClientCapsConnector(unittest.TestCase):
    def test_launch_client_caps_follow_connector(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, helper_env(tmp),
                                 clear=True):
                c = LaunchClient(min_interval=0, rpc_min_interval=0)
        self.assertEqual(c.rpc_url, CONNECTOR_URL)
        self.assertEqual(c.max_sig_pages, 100)


if __name__ == "__main__":
    unittest.main()
