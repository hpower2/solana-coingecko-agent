"""Live end-to-end integration tests hitting real CoinGecko API + Solana Mainnet RPC."""

from __future__ import annotations

import os
import unittest

from geckoguard.analyzer import GeckoGuardEngine
from geckoguard.config import log


@unittest.skipIf(os.getenv("GECKOGUARD_OFFLINE") == "1", "Skipping live integration tests in offline mode")
class TestLiveCoinGeckoSolanaIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.engine = GeckoGuardEngine()

    def test_live_audit_bonk(self) -> None:
        log("LIVE TEST: Auditing BONK via CoinGecko API + Solana Mainnet RPC...")
        rep = self.engine.audit_token("BONK")
        self.assertEqual(rep["symbol"].upper(), "BONK")
        self.assertTrue(rep["onchain"]["exists"])
        self.assertIsNone(rep["onchain"]["mint_authority"])
        self.assertIsNone(rep["onchain"]["freeze_authority"])
        self.assertIsNotNone(rep["onchain"]["slot"])
        self.assertGreater(rep["market"]["price_usd"] or 0, 0)
        self.assertGreater(rep["market"]["total_reserve_usd"] or 0, 100_000)
        self.assertGreaterEqual(len(rep["provenance"]), 3)
        log(f"LIVE BONK audit passed: score={rep['safety_score']}/100 grade={rep['grade']} slot={rep['onchain']['slot']}")

    def test_live_swap_guardrail_blocks_bad_quote(self) -> None:
        log("LIVE TEST: Verifying live swap guardrail blocks terrible quote...")
        # Selling 100 USDC for 1 JUP (way below real market value) must BLOCK
        res = self.engine.check_swap_guardrail("USDC", "JUP", 100.0, 1.0, max_deviation_bps=150.0)
        self.assertEqual(res["decision"], "BLOCK")
        self.assertGreater(res["metrics"]["deviation_bps"], 500)
        self.assertGreaterEqual(len(res["provenance"]), 2)
        log(f"LIVE guardrail passed: decision={res['decision']} deviation_bps={res['metrics']['deviation_bps']}")

    def test_live_pool_scout_trending(self) -> None:
        log("LIVE TEST: Scouting live trending Solana DEX pools...")
        res = self.engine.scout_pools(mode="trending", min_liquidity_usd=10_000, limit=3)
        self.assertEqual(res["scanned_count"], 3)
        self.assertEqual(res["passed_count"] + res["rejected_count"], 3)
        self.assertGreaterEqual(len(res["provenance"]), 2)
        log(f"LIVE pool scout passed: scanned={res['scanned_count']} passed={res['passed_count']} rejected={res['rejected_count']}")

    def test_live_explain_move_jup(self) -> None:
        log("LIVE TEST: Explaining live JUP move...")
        res = self.engine.explain_move("JUP")
        self.assertGreater(res["price_usd"] or 0, 0)
        self.assertGreaterEqual(len(res["grounded_signals"]), 1)
        log(f"LIVE explain passed: {res['brief'][:140]}...")


if __name__ == "__main__":
    unittest.main()
