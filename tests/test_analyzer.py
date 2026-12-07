"""Unit tests for GeckoGuardEngine (deterministic, offline mocked clients)."""

from __future__ import annotations

import unittest

from geckoguard.analyzer import GeckoGuardEngine
from geckoguard.coingecko import CoinGeckoMarketData, DexPoolSnapshot
from geckoguard.config import KNOWN_SOLANA_MINTS
from geckoguard.http_client import ProvenanceRecord
from geckoguard.solana_rpc import HolderEntry, SolanaMintState, SolanaWalletSnapshot, WalletTokenHolding


def _prov(src: str, ep: str) -> ProvenanceRecord:
    return ProvenanceRecord(source=src, endpoint=ep, fetched_at_utc="2026-12-07T00:00:00Z")


class FakeCoinGecko:
    def __init__(self, market_map: dict[str, CoinGeckoMarketData], pools: list[DexPoolSnapshot] | None = None):
        self.market_map = market_map
        self.pools = pools or []

    def fetch_unified_token_market_data(self, mint: str, *, include_contract_meta: bool = True) -> CoinGeckoMarketData:
        return self.market_map[mint]

    def get_trending_solana_pools(self, *, page: int = 1):
        return self.pools, _prov("CoinGecko Onchain", "https://api.geckoterminal.com/trending")

    def get_new_solana_pools(self, *, page: int = 1):
        return self.pools, _prov("CoinGecko Onchain", "https://api.geckoterminal.com/new")


class FakeSolana:
    def __init__(self, mint_map: dict[str, SolanaMintState], wallet_map: dict[str, SolanaWalletSnapshot] | None = None):
        self.mint_map = mint_map
        self.wallet_map = wallet_map or {}

    def inspect_mint(self, mint: str, *, include_largest_accounts: bool = True) -> SolanaMintState:
        return self.mint_map[mint]

    def inspect_wallet(self, wallet: str) -> SolanaWalletSnapshot:
        return self.wallet_map[wallet]


class TestGeckoGuardAnalyzer(unittest.TestCase):
    def test_clean_token_gets_grade_a(self) -> None:
        mint = KNOWN_SOLANA_MINTS["BONK"]["mint"]
        mkt = CoinGeckoMarketData(
            mint=mint,
            symbol="BONK",
            name="Bonk",
            price_usd=0.00002,
            onchain_price_usd=0.00002005,
            market_cap_usd=1_500_000_000,
            fdv_usd=1_700_000_000,
            volume_24h_usd=95_000_000,
            total_reserve_usd=25_000_000,
            price_change_24h_pct=4.5,
            provenance=[_prov("CoinGecko", "https://api.coingecko.com/mock")],
        )
        chain = SolanaMintState(
            mint=mint,
            slot=478000000,
            exists=True,
            decimals=5,
            supply_ui=88_000_000_000_000,
            mint_authority=None,
            freeze_authority=None,
            top_10_concentration_pct=18.5,
            largest_holder_pct=5.2,
            top_holders=[HolderEntry("holder1", 4_500_000_000_000, 5.2)],
            provenance=[_prov("Solana RPC", "https://api.mainnet-beta.solana.com#getAccountInfo")],
        )
        eng = GeckoGuardEngine(coingecko=FakeCoinGecko({mint: mkt}), solana=FakeSolana({mint: chain}))
        rep = eng.audit_token("BONK")
        self.assertEqual(rep["grade"], "A")
        self.assertEqual(rep["verdict"], "LOW_RISK")
        self.assertGreaterEqual(rep["safety_score"], 95)
        self.assertEqual(len(rep["provenance"]), 2)
        self.assertIn("Bonk (BONK)", rep["memo_markdown"])

    def test_rug_token_gets_grade_f(self) -> None:
        mint = "RugMint111111111111111111111111111111111111"
        mkt = CoinGeckoMarketData(
            mint=mint,
            symbol="RUG",
            name="Sketchy Rug",
            price_usd=1.0,
            onchain_price_usd=1.2,  # 2000 bps divergence
            fdv_usd=50_000_000,
            total_reserve_usd=2_500,  # critically thin
            provenance=[_prov("CoinGecko", "https://api.geckoterminal.com/mock")],
        )
        chain = SolanaMintState(
            mint=mint,
            slot=478000001,
            exists=True,
            decimals=6,
            supply_ui=50_000_000,
            mint_authority="AttackerMintAuth111",
            freeze_authority="AttackerFreezeAuth111",
            top_10_concentration_pct=88.0,
            largest_holder_pct=55.0,
            provenance=[_prov("Solana RPC", "https://api.mainnet-beta.solana.com#getAccountInfo")],
        )
        eng = GeckoGuardEngine(coingecko=FakeCoinGecko({mint: mkt}), solana=FakeSolana({mint: chain}))
        rep = eng.audit_token(mint)
        self.assertEqual(rep["grade"], "F")
        self.assertEqual(rep["verdict"], "CRITICAL_RISK")
        self.assertLessEqual(rep["safety_score"], 20)
        codes = {f["code"] for f in rep["risk_flags"]}
        self.assertIn("MINT_AUTHORITY_ACTIVE", codes)
        self.assertIn("FREEZE_AUTHORITY_ACTIVE", codes)
        self.assertIn("CRITICAL_THIN_LIQUIDITY", codes)
        self.assertIn("EXTREME_HOLDER_CONCENTRATION", codes)
        self.assertIn("PRICE_DIVERGENCE", codes)

    def test_swap_guardrail_allow_warn_block(self) -> None:
        usdc = KNOWN_SOLANA_MINTS["USDC"]["mint"]
        jup = KNOWN_SOLANA_MINTS["JUP"]["mint"]
        mkts = {
            usdc: CoinGeckoMarketData(mint=usdc, symbol="USDC", price_usd=1.0, total_reserve_usd=500_000_000),
            jup: CoinGeckoMarketData(mint=jup, symbol="JUP", price_usd=0.80, total_reserve_usd=20_000_000),
        }
        chains = {
            jup: SolanaMintState(mint=jup, slot=478000010, exists=True, mint_authority=None, freeze_authority=None)
        }
        eng = GeckoGuardEngine(coingecko=FakeCoinGecko(mkts), solana=FakeSolana(chains))

        # 100 USDC -> expected 125 JUP. Quoted 124.5 JUP = 40 bps -> ALLOW
        r_allow = eng.check_swap_guardrail("USDC", "JUP", 100.0, 124.5, max_deviation_bps=150.0)
        self.assertEqual(r_allow["decision"], "ALLOW")
        self.assertAlmostEqual(r_allow["metrics"]["deviation_bps"], 40.0, places=1)

        # Quoted 122.0 JUP = 240 bps -> WARN (>150 and <=300)
        r_warn = eng.check_swap_guardrail("USDC", "JUP", 100.0, 122.0, max_deviation_bps=150.0)
        self.assertEqual(r_warn["decision"], "WARN")

        # Quoted 100.0 JUP = 2000 bps -> BLOCK (>300)
        r_block = eng.check_swap_guardrail("USDC", "JUP", 100.0, 100.0, max_deviation_bps=150.0)
        self.assertEqual(r_block["decision"], "BLOCK")

    def test_swap_guardrail_blocks_freeze_authority_honeypot(self) -> None:
        usdc = KNOWN_SOLANA_MINTS["USDC"]["mint"]
        hp = "HoneypotMint1111111111111111111111111111111"
        mkts = {
            usdc: CoinGeckoMarketData(mint=usdc, symbol="USDC", price_usd=1.0, total_reserve_usd=500_000_000),
            hp: CoinGeckoMarketData(mint=hp, symbol="HONEY", price_usd=1.0, total_reserve_usd=500_000),
        }
        chains = {
            hp: SolanaMintState(mint=hp, slot=478000011, exists=True, mint_authority=None, freeze_authority="EvilFreeze111")
        }
        eng = GeckoGuardEngine(coingecko=FakeCoinGecko(mkts), solana=FakeSolana(chains))
        res = eng.check_swap_guardrail("USDC", hp, 50.0, 50.0)
        self.assertEqual(res["decision"], "BLOCK")
        self.assertTrue(any("freeze authority" in r.lower() for r in res["reasons"]))

    def test_pool_scout_filters_bad_pools(self) -> None:
        good_mint = "GoodMint11111111111111111111111111111111111"
        bad_mint = "BadMint111111111111111111111111111111111111"
        pools = [
            DexPoolSnapshot("p1", "GOOD/SOL", "raydium", good_mint, "sol", 0.1, 80_000, 120_000, 5.0, 12.0, 200, 100, None),
            DexPoolSnapshot("p2", "BAD/SOL", "pump", bad_mint, "sol", 0.01, 5_000, 1_000, -10.0, -50.0, 10, 40, None),
        ]
        chains = {
            good_mint: SolanaMintState(mint=good_mint, slot=100, exists=True, mint_authority=None, freeze_authority=None),
            bad_mint: SolanaMintState(mint=bad_mint, slot=100, exists=True, mint_authority="MintAuth999", freeze_authority=None),
        }
        eng = GeckoGuardEngine(coingecko=FakeCoinGecko({}, pools=pools), solana=FakeSolana(chains))
        res = eng.scout_pools(mode="new", min_liquidity_usd=15_000, limit=5)
        self.assertEqual(res["passed_count"], 1)
        self.assertEqual(res["rejected_count"], 1)
        self.assertEqual(res["passed_pools"][0]["base_token_mint"], good_mint)
        self.assertEqual(len(res["rejected_pools"][0]["rejection_reasons"]), 2)

    def test_explain_move_and_wallet_audit(self) -> None:
        sol = KNOWN_SOLANA_MINTS["SOL"]["mint"]
        jup = KNOWN_SOLANA_MINTS["JUP"]["mint"]
        pool = DexPoolSnapshot("p1", "JUP/USDC", "orca", jup, "usdc", 0.85, 5_000_000, 15_000_000, 2.5, 14.2, 1800, 900, None)
        mkts = {
            sol: CoinGeckoMarketData(mint=sol, symbol="SOL", price_usd=180.0, total_reserve_usd=100_000_000),
            jup: CoinGeckoMarketData(
                mint=jup, symbol="JUP", name="Jupiter", price_usd=0.85,
                volume_24h_usd=15_000_000, total_reserve_usd=5_000_000,
                price_change_1h_pct=2.5, price_change_24h_pct=14.2, price_change_7d_pct=22.0,
                ath_usd=2.0, ath_change_pct=-57.5, categories=["Solana Ecosystem", "DEX"],
                top_pools=[pool],
            ),
        }
        wallet_snap = SolanaWalletSnapshot(
            wallet="DemoWallet111", slot=478000099, sol_balance=2.5,
            spl_holdings=[WalletTokenHolding(mint=jup, ui_amount=1000.0, decimals=6)],
        )
        eng = GeckoGuardEngine(coingecko=FakeCoinGecko(mkts), solana=FakeSolana({}, wallet_map={"DemoWallet111": wallet_snap}))

        exp = eng.explain_move("JUP")
        self.assertIn("rallied sharply", exp["brief"])
        self.assertIn("buy-side order flow", exp["brief"])

        wal = eng.audit_wallet("DemoWallet111")
        self.assertEqual(wal["total_estimated_usd"], 1300.0)
        self.assertEqual(len(wal["positions_analyzed"]), 2)


if __name__ == "__main__":
    unittest.main()
