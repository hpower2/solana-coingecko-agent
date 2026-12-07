"""Tests for GeckoGuard HTTP REST API, Web Dashboard, and Solana Actions/Blinks."""

from __future__ import annotations

import json
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer

from geckoguard.analyzer import GeckoGuardEngine
from geckoguard.coingecko import CoinGeckoMarketData
from geckoguard.config import KNOWN_SOLANA_MINTS
from geckoguard.solana_rpc import SolanaMintState
from geckoguard.web_server import SOLANA_MAINNET_CAIP2, make_handler

from tests.test_analyzer import FakeCoinGecko, FakeSolana


class TestWebServerAndBlinks(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        bonk = KNOWN_SOLANA_MINTS["BONK"]["mint"]
        usdc = KNOWN_SOLANA_MINTS["USDC"]["mint"]
        mkts = {
            bonk: CoinGeckoMarketData(mint=bonk, symbol="BONK", name="Bonk", price_usd=0.00002, total_reserve_usd=10_000_000),
            usdc: CoinGeckoMarketData(mint=usdc, symbol="USDC", name="USD Coin", price_usd=1.0, total_reserve_usd=500_000_000),
        }
        chains = {
            bonk: SolanaMintState(mint=bonk, slot=478000555, exists=True, mint_authority=None, freeze_authority=None),
            usdc: SolanaMintState(mint=usdc, slot=478000555, exists=True, mint_authority="Circle", freeze_authority="Circle"),
        }
        engine = GeckoGuardEngine(coingecko=FakeCoinGecko(mkts), solana=FakeSolana(chains))
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(engine))
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()

    def _get(self, path: str):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}", timeout=5) as resp:
            return resp.status, dict(resp.headers), resp.read().decode("utf-8")

    def test_dashboard_and_health(self) -> None:
        st, _, html = self._get("/")
        self.assertEqual(st, 200)
        self.assertIn("GeckoGuard", html)

        st, _, body = self._get("/api/health")
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(body)["status"], "ok")

    def test_audit_and_guardrail_endpoints(self) -> None:
        st, _, body = self._get("/api/audit?mint=BONK")
        self.assertEqual(st, 200)
        data = json.loads(body)
        self.assertEqual(data["symbol"], "BONK")
        self.assertEqual(data["grade"], "A")

        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/api/guardrail",
            data=json.dumps(
                {"input_mint": "USDC", "output_mint": "BONK", "amount_in": 10, "quoted_amount_out": 500000}
            ).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            g = json.loads(resp.read().decode("utf-8"))
        self.assertEqual(g["decision"], "ALLOW")

    def test_solana_actions_blinks_compliance(self) -> None:
        st, headers, body = self._get("/actions.json")
        self.assertEqual(st, 200)
        self.assertEqual(headers.get("X-Action-Version"), "2.1.3")
        self.assertEqual(headers.get("X-Blockchain-Ids"), SOLANA_MAINNET_CAIP2)
        self.assertIn("rules", json.loads(body))

        st, headers, body = self._get("/api/actions/audit?mint=BONK")
        self.assertEqual(st, 200)
        self.assertEqual(headers.get("X-Action-Version"), "2.1.3")
        action = json.loads(body)
        self.assertEqual(action["type"], "action")
        self.assertIn("BONK", action["title"])


if __name__ == "__main__":
    unittest.main()
