"""Hybrid RPC tests (2026-12-05): Helius primary + public fallback.

Covers endpoint selection from the environment, per-call failover
(primary failure -> fallback succeeds; both fail -> None with a
bounded attempt count), key scrubbing in error strings, per-client
signature-cap selection, and the pre-launchpad UNKNOWN wording.
No network: urlopen is mocked. The "key" below is a dummy string.
"""

import json
import os
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from unittest import mock

from tailscout.creator_client import CreatorClient
from tailscout.holders_client import HoldersClient
from tailscout.launch_client import LaunchClient, LaunchData
from tailscout.rpc_config import (HELIUS_RPC_BASE, LABEL_HELIUS,
                                  LABEL_PUBLIC, PUBLIC_RPC_URL, HybridRpc,
                                  helius_api_key, resolve_rpc_url,
                                  rpc_endpoints, sig_cap)
from tailscout.rules import UNKNOWN, evaluate

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
MINT = "9D45aLoVt6eVoRq7119kKp28Msg7AQh8E7T7VRZJpump"
DUMMY_KEY = "dummy-test-key-123"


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


class TestEndpointSelection(unittest.TestCase):
    def test_keyless_is_public_only(self):
        eps = rpc_endpoints(environ={})
        self.assertEqual(len(eps), 1)
        self.assertEqual(eps[0].url, PUBLIC_RPC_URL)
        self.assertEqual(eps[0].label, LABEL_PUBLIC)
        self.assertFalse(eps[0].is_helius)
        self.assertEqual(eps[0].sig_cap, 3000)

    def test_key_gives_helius_primary_public_fallback(self):
        eps = rpc_endpoints(environ={"HELIUS_API_KEY": DUMMY_KEY})
        self.assertEqual(len(eps), 2)
        self.assertTrue(eps[0].url.startswith(HELIUS_RPC_BASE))
        self.assertIn("api-key=" + DUMMY_KEY, eps[0].url)
        self.assertEqual(eps[0].label, LABEL_HELIUS)
        self.assertEqual(eps[0].sig_cap, 10000)
        self.assertEqual(eps[1].url, PUBLIC_RPC_URL)
        self.assertEqual(eps[1].label, LABEL_PUBLIC)

    def test_explicit_url_replaces_chain(self):
        eps = rpc_endpoints(rpc_url="https://example.invalid/rpc",
                            environ={"HELIUS_API_KEY": DUMMY_KEY})
        self.assertEqual(len(eps), 1)
        self.assertEqual(eps[0].url, "https://example.invalid/rpc")

    def test_resolve_rpc_url_compat(self):
        url, is_helius = resolve_rpc_url(environ={})
        self.assertEqual((url, is_helius), (PUBLIC_RPC_URL, False))
        url, is_helius = resolve_rpc_url(
            environ={"HELIUS_API_KEY": DUMMY_KEY})
        self.assertTrue(is_helius)
        self.assertTrue(url.startswith(HELIUS_RPC_BASE))

    def test_key_whitespace_and_empty(self):
        self.assertEqual(helius_api_key({"HELIUS_API_KEY": "  "}), "")
        self.assertEqual(helius_api_key({}), "")

    def test_sig_cap(self):
        self.assertEqual(sig_cap(True), 10000)
        self.assertEqual(sig_cap(False), 3000)


class TestHybridFailover(unittest.TestCase):
    def make_rpc(self, **kw):
        kw.setdefault("environ", {"HELIUS_API_KEY": DUMMY_KEY})
        kw.setdefault("min_interval", 0)
        kw.setdefault("sleep_fn", lambda s: None)
        return HybridRpc(**kw)

    def test_primary_success_labels_helius(self):
        calls = []

        def fake(req, timeout=None):
            calls.append(req.full_url)
            return FakeResp(ok_body())

        with mock.patch("urllib.request.urlopen", fake):
            rpc = self.make_rpc(retries=2)
            out = rpc.call("getSlot", [])
        self.assertEqual(out, {"value": 7})
        self.assertEqual(rpc.last_source, LABEL_HELIUS)
        self.assertEqual(len(calls), 1)
        self.assertIn("helius", calls[0])

    def test_primary_failure_falls_back_to_public(self):
        calls = []

        def fake(req, timeout=None):
            calls.append(req.full_url)
            if "helius" in req.full_url:
                raise urllib.error.URLError("connection refused")
            return FakeResp(ok_body())

        with mock.patch("urllib.request.urlopen", fake):
            rpc = self.make_rpc(retries=2)
            out = rpc.call("getSlot", [])
        self.assertEqual(out, {"value": 7})
        self.assertEqual(rpc.last_source, LABEL_PUBLIC)
        self.assertEqual(len(calls), 2)

    def test_both_fail_returns_none_bounded_attempts(self):
        calls = []

        def fake(req, timeout=None):
            calls.append(req.full_url)
            raise urllib.error.URLError("down")

        with mock.patch("urllib.request.urlopen", fake):
            rpc = self.make_rpc(retries=2)
            out = rpc.call("getSlot", [])
        self.assertIsNone(out)
        # Shared bounded budget: retries x endpoints, no open loop.
        self.assertEqual(len(calls), 4)
        self.assertIsNotNone(rpc.last_error)
        self.assertIsNone(rpc.last_source)

    def test_http_429_on_primary_falls_back(self):
        def fake(req, timeout=None):
            if "helius" in req.full_url:
                raise urllib.error.HTTPError(
                    req.full_url, 429, "Too Many Requests", {}, None)
            return FakeResp(ok_body())

        with mock.patch("urllib.request.urlopen", fake):
            rpc = self.make_rpc(retries=1)
            out = rpc.call("getSlot", [])
        self.assertEqual(out, {"value": 7})
        self.assertEqual(rpc.last_source, LABEL_PUBLIC)

    def test_key_scrubbed_from_error(self):
        def fake(req, timeout=None):
            raise urllib.error.URLError(f"failed for key {DUMMY_KEY}")

        with mock.patch("urllib.request.urlopen", fake):
            rpc = self.make_rpc(retries=1)
            rpc.call("getSlot", [])
        self.assertNotIn(DUMMY_KEY, rpc.last_error or "")
        self.assertIn("***", rpc.last_error or "")

    def test_rpc_error_non_429_returns_none(self):
        def fake(req, timeout=None):
            return FakeResp({"jsonrpc": "2.0", "id": 1,
                             "error": {"code": -32602,
                                       "message": "invalid params"}})

        with mock.patch("urllib.request.urlopen", fake):
            rpc = self.make_rpc(retries=3)
            out = rpc.call("getSlot", [])
        self.assertIsNone(out)
        self.assertIn("-32602", rpc.last_error or "")


class TestClientWiring(unittest.TestCase):
    def test_launch_client_caps_follow_primary(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            c = LaunchClient(min_interval=0, rpc_min_interval=0)
            self.assertEqual(c.rpc_url, PUBLIC_RPC_URL)
            self.assertEqual(c.max_sig_pages, 30)
        with mock.patch.dict(os.environ,
                             {"HELIUS_API_KEY": DUMMY_KEY}):
            c = LaunchClient(min_interval=0, rpc_min_interval=0)
            self.assertTrue(c.rpc_url.startswith(HELIUS_RPC_BASE))
            self.assertEqual(c.max_sig_pages, 100)

    def test_creator_client_caps_follow_primary(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            c = CreatorClient(min_interval=0, rpc_min_interval=0)
            self.assertEqual(c.max_sig_pages, 3)
        with mock.patch.dict(os.environ,
                             {"HELIUS_API_KEY": DUMMY_KEY}):
            c = CreatorClient(min_interval=0, rpc_min_interval=0)
            self.assertEqual(c.max_sig_pages, 10)

    def test_holders_client_routing(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            c = HoldersClient(min_interval=0)
            self.assertEqual(c.rpc_url, PUBLIC_RPC_URL)
        with mock.patch.dict(os.environ,
                             {"HELIUS_API_KEY": DUMMY_KEY}):
            c = HoldersClient(min_interval=0)
            self.assertTrue(c.rpc_url.startswith(HELIUS_RPC_BASE))

    def test_launch_client_failover_and_via_label(self):
        def fake(req, timeout=None):
            if "helius" in req.full_url:
                raise urllib.error.URLError("down")
            return FakeResp(ok_body({"value": {"uiAmount": 5.0}}))

        with mock.patch.dict(os.environ,
                             {"HELIUS_API_KEY": DUMMY_KEY}):
            c = LaunchClient(min_interval=0, rpc_min_interval=0,
                             retries=1)
            with mock.patch("urllib.request.urlopen", fake):
                out = c._rpc("getTokenSupply", [MINT])
        self.assertEqual(out, {"value": {"uiAmount": 5.0}})
        self.assertEqual(c._rpc_via(), " via " + LABEL_PUBLIC)


def pool(**over):
    base = {
        "address": "PoolAddr1111111111111111111111111111111111",
        "name": "TEST / SOL",
        "reserve_in_usd": "50000",
        "volume_usd": {"h24": "5000"},
        "pool_created_at": (NOW - timedelta(hours=30)).strftime(
            "%Y-%m-%dT%H:%M:%SZ"),
        "transactions": {"h24": {"buys": 120, "sells": 100}},
    }
    base.update(over)
    return base


def info(**over):
    base = {
        "address": MINT,
        "symbol": "TEST",
        "mint_authority": None,
        "freeze_authority": None,
        "holders": {"distribution_percentage": {"top_10": "10"}},
        "developer_holding_percentage": "1",
    }
    base.update(over)
    return base


class TestPreLaunchpadWording(unittest.TestCase):
    def test_no_launchpad_wording_names_pre_launchpad_tokens(self):
        data = LaunchData(mint=MINT, source="pumpdata-launch",
                          note="not a pump.fun launch")
        v = evaluate(pool(), info(), now=NOW, launch=data)
        for rule in ("dev_already_sold", "bundle_still_held"):
            hits = [(r.status, r.reason) for r in v.results
                    if r.rule == rule]
            self.assertEqual(len(hits), 1)
            st, reason = hits[0]
            self.assertEqual(st, UNKNOWN)
            self.assertIn("before launchpad records existed", reason)
            self.assertIn("no launch record on any launchpad", reason)
            self.assertIn("no pump.fun launch record", reason)


if __name__ == "__main__":
    unittest.main()
