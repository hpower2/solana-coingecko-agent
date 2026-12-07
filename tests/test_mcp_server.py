"""Tests for the GeckoGuard Model Context Protocol (MCP) JSON-RPC 2.0 server."""

from __future__ import annotations

import json
import unittest

from geckoguard.analyzer import GeckoGuardEngine
from geckoguard.coingecko import CoinGeckoMarketData
from geckoguard.config import KNOWN_SOLANA_MINTS
from geckoguard.mcp_server import GeckoGuardMcpServer, MCP_PROTOCOL_VERSION
from geckoguard.solana_rpc import SolanaMintState

from tests.test_analyzer import FakeCoinGecko, FakeSolana


class TestMcpServer(unittest.TestCase):
    def setUp(self) -> None:
        bonk = KNOWN_SOLANA_MINTS["BONK"]["mint"]
        mkt = CoinGeckoMarketData(
            mint=bonk, symbol="BONK", name="Bonk", price_usd=0.00002, total_reserve_usd=10_000_000
        )
        chain = SolanaMintState(mint=bonk, slot=478000123, exists=True, mint_authority=None, freeze_authority=None)
        engine = GeckoGuardEngine(coingecko=FakeCoinGecko({bonk: mkt}), solana=FakeSolana({bonk: chain}))
        self.mcp = GeckoGuardMcpServer(engine=engine)

    def test_initialize_and_list_tools(self) -> None:
        init_resp = self.mcp.handle_request({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        self.assertIsNotNone(init_resp)
        self.assertEqual(init_resp["result"]["protocolVersion"], MCP_PROTOCOL_VERSION)
        self.assertEqual(init_resp["result"]["serverInfo"]["name"], "geckoguard-solana-mcp")

        list_resp = self.mcp.handle_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        tools = list_resp["result"]["tools"]
        names = {t["name"] for t in tools}
        self.assertEqual(
            names,
            {
                "audit_solana_token",
                "check_swap_guardrail",
                "scout_new_solana_pools",
                "explain_token_move",
                "get_solana_wallet_risk",
            },
        )

    def test_call_audit_tool(self) -> None:
        resp = self.mcp.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "audit_solana_token", "arguments": {"mint": "BONK"}},
            }
        )
        self.assertFalse(resp["result"]["isError"])
        payload = json.loads(resp["result"]["content"][0]["text"])
        self.assertEqual(payload["symbol"], "BONK")
        self.assertEqual(payload["grade"], "A")

    def test_notification_returns_none_and_unknown_method_errors(self) -> None:
        self.assertIsNone(self.mcp.handle_request({"jsonrpc": "2.0", "method": "notifications/initialized"}))
        err = self.mcp.handle_request({"jsonrpc": "2.0", "id": 9, "method": "nonexistent/method"})
        self.assertEqual(err["error"]["code"], -32601)


if __name__ == "__main__":
    unittest.main()
