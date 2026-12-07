"""Grounded Solana Due-Diligence, Swap-Guardrail, Pool-Scout, and Wallet-Risk Engine.

Every numeric claim is derived strictly from live CoinGecko API + Solana Mainnet RPC
responses and paired with a machine-verifiable provenance record.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from .coingecko import CoinGeckoClient, CoinGeckoMarketData, DexPoolSnapshot
from .config import KNOWN_SOLANA_MINTS, Settings, resolve_mint
from .http_client import ProvenanceRecord
from .solana_rpc import SolanaMintState, SolanaRpcClient


def _fmt_usd(val: float | None) -> str:
    if val is None:
        return "N/A"
    if val >= 1_000_000_000:
        return f"${val / 1_000_000_000:.2f}B"
    if val >= 1_000_000:
        return f"${val / 1_000_000:.2f}M"
    if val >= 1_000:
        return f"${val / 1_000:.2f}K"
    if val >= 1:
        return f"${val:.4f}"
    return f"${val:.8f}"


def _fmt_pct(val: float | None) -> str:
    if val is None:
        return "N/A"
    sign = "+" if val > 0 else ""
    return f"{sign}{val:.2f}%"


@dataclass
class RiskFlag:
    code: str
    severity: str  # CRITICAL | HIGH | MEDIUM | LOW | INFO
    title: str
    detail: str
    penalty: int


class GeckoGuardEngine:
    """Core autonomous analysis engine backed by CoinGecko API + Solana Mainnet RPC."""

    def __init__(
        self,
        settings: Settings | None = None,
        coingecko: CoinGeckoClient | None = None,
        solana: SolanaRpcClient | None = None,
    ) -> None:
        self.settings = settings or Settings.from_env()
        self.cg = coingecko or CoinGeckoClient(settings=self.settings)
        self.sol = solana or SolanaRpcClient(settings=self.settings)

    # ------------------------------------------------------------------ #
    # 1. Grounded Token Due-Diligence Audit
    # ------------------------------------------------------------------ #
    def audit_token(
        self, mint_or_symbol: str, *, include_contract_meta: bool = True
    ) -> dict[str, Any]:
        mint = resolve_mint(mint_or_symbol)
        market = self.cg.fetch_unified_token_market_data(
            mint, include_contract_meta=include_contract_meta
        )
        chain = self.sol.inspect_mint(mint, include_largest_accounts=True)
        return self._score_and_build_audit(mint, market, chain)

    def _score_and_build_audit(
        self,
        mint: str,
        market: CoinGeckoMarketData,
        chain: SolanaMintState,
    ) -> dict[str, Any]:
        flags: list[RiskFlag] = []
        score = 100

        is_known_stable = mint in (
            KNOWN_SOLANA_MINTS["USDC"]["mint"],
            KNOWN_SOLANA_MINTS["USDT"]["mint"],
        )

        # On-chain existence
        if not chain.exists:
            flags.append(
                RiskFlag(
                    code="MINT_NOT_FOUND",
                    severity="CRITICAL",
                    title="Mint account not found on Solana mainnet",
                    detail=f"getAccountInfo returned null for {mint}.",
                    penalty=60,
                )
            )
        else:
            # Mint authority check
            if chain.mint_authority is not None:
                penalty = 5 if is_known_stable else 28
                sev = "INFO" if is_known_stable else "HIGH"
                flags.append(
                    RiskFlag(
                        code="MINT_AUTHORITY_ACTIVE",
                        severity=sev,
                        title="Active Mint Authority",
                        detail=(
                            f"Mint authority is active ({chain.mint_authority}). "
                            + (
                                "Expected for regulated fiat-backed stablecoin."
                                if is_known_stable
                                else "Issuer can mint unlimited supply at any time."
                            )
                        ),
                        penalty=penalty,
                    )
                )
            else:
                flags.append(
                    RiskFlag(
                        code="MINT_AUTHORITY_REVOKED",
                        severity="INFO",
                        title="Mint Authority Revoked",
                        detail="On-chain mintAuthority is null (fixed supply).",
                        penalty=0,
                    )
                )

            # Freeze authority check
            if chain.freeze_authority is not None:
                penalty = 5 if is_known_stable else 22
                sev = "INFO" if is_known_stable else "HIGH"
                flags.append(
                    RiskFlag(
                        code="FREEZE_AUTHORITY_ACTIVE",
                        severity=sev,
                        title="Active Freeze Authority",
                        detail=(
                            f"Freeze authority is active ({chain.freeze_authority}). "
                            + (
                                "Standard compliance control for regulated stablecoin."
                                if is_known_stable
                                else "Issuer can freeze holder token accounts (honeypot risk)."
                            )
                        ),
                        penalty=penalty,
                    )
                )

            # Token-2022 note
            if chain.is_token_2022:
                flags.append(
                    RiskFlag(
                        code="TOKEN_2022_PROGRAM",
                        severity="INFO",
                        title="SPL Token-2022 Program",
                        detail="Token uses Token-2022; verify transfer fees or permanent delegate extensions.",
                        penalty=3,
                    )
                )

            # Holder concentration check
            if chain.top_10_concentration_pct is not None:
                if chain.top_10_concentration_pct >= 70.0 and not is_known_stable:
                    flags.append(
                        RiskFlag(
                            code="EXTREME_HOLDER_CONCENTRATION",
                            severity="HIGH",
                            title="Extreme Top-10 Holder Concentration",
                            detail=f"Top 10 accounts hold {chain.top_10_concentration_pct:.2f}% of supply (largest: {chain.largest_holder_pct:.2f}%).",
                            penalty=20,
                        )
                    )
                elif chain.top_10_concentration_pct >= 40.0 and not is_known_stable:
                    flags.append(
                        RiskFlag(
                            code="MODERATE_HOLDER_CONCENTRATION",
                            severity="MEDIUM",
                            title="Elevated Top-10 Holder Concentration",
                            detail=f"Top 10 accounts hold {chain.top_10_concentration_pct:.2f}% of supply (largest: {chain.largest_holder_pct:.2f}%).",
                            penalty=10,
                        )
                    )

        # Liquidity depth check (from CoinGecko Onchain)
        reserve = market.total_reserve_usd
        if reserve is None:
            flags.append(
                RiskFlag(
                    code="NO_DEX_LIQUIDITY_DATA",
                    severity="HIGH",
                    title="No Indexed Solana DEX Liquidity",
                    detail="CoinGecko Onchain returned no active Solana DEX liquidity pools for this mint.",
                    penalty=25,
                )
            )
        elif reserve < 10_000:
            flags.append(
                RiskFlag(
                    code="CRITICAL_THIN_LIQUIDITY",
                    severity="CRITICAL",
                    title="Critically Thin DEX Liquidity",
                    detail=f"Total indexed Solana DEX liquidity is only {_fmt_usd(reserve)} (< $10K).",
                    penalty=30,
                )
            )
        elif reserve < 100_000:
            flags.append(
                RiskFlag(
                    code="LOW_LIQUIDITY",
                    severity="MEDIUM",
                    title="Low DEX Liquidity",
                    detail=f"Total indexed Solana DEX liquidity is {_fmt_usd(reserve)} (< $100K).",
                    penalty=12,
                )
            )

        # Liquidity-to-FDV ratio
        liq_fdv_ratio: float | None = None
        if reserve and market.fdv_usd and market.fdv_usd > 0:
            liq_fdv_ratio = round((reserve / market.fdv_usd) * 100.0, 3)
            if liq_fdv_ratio < 0.5 and reserve < 5_000_000:
                flags.append(
                    RiskFlag(
                        code="THIN_LIQUIDITY_TO_FDV",
                        severity="MEDIUM",
                        title="Low Liquidity-to-FDV Ratio",
                        detail=f"DEX liquidity is {liq_fdv_ratio:.2f}% of FDV ({_fmt_usd(reserve)} vs {_fmt_usd(market.fdv_usd)}).",
                        penalty=10,
                    )
                )

        # Cross-source price divergence (CoinGecko CEX+DEX reference vs on-chain pool price)
        price_divergence_bps: float | None = None
        if market.price_usd and market.onchain_price_usd and market.price_usd > 0:
            price_divergence_bps = round(
                abs(market.onchain_price_usd - market.price_usd) / market.price_usd * 10_000,
                1,
            )
            if price_divergence_bps > 300:
                flags.append(
                    RiskFlag(
                        code="PRICE_DIVERGENCE",
                        severity="HIGH",
                        title="On-Chain vs Reference Price Divergence",
                        detail=f"On-chain price ({_fmt_usd(market.onchain_price_usd)}) diverges from CoinGecko reference ({_fmt_usd(market.price_usd)}) by {price_divergence_bps:.1f} bps.",
                        penalty=15,
                    )
                )

        for f in flags:
            score -= f.penalty
        score = max(0, min(100, score))

        if score >= 85:
            grade, verdict = "A", "LOW_RISK"
        elif score >= 70:
            grade, verdict = "B", "MODERATE_LOW_RISK"
        elif score >= 50:
            grade, verdict = "C", "ELEVATED_RISK"
        elif score >= 30:
            grade, verdict = "D", "HIGH_RISK"
        else:
            grade, verdict = "F", "CRITICAL_RISK"

        all_prov = [asdict(p) for p in (market.provenance + chain.provenance)]

        symbol = market.symbol or mint[:6]
        name = market.name or "Unknown Token"
        memo_lines = [
            f"### GeckoGuard Grounded Audit: {name} ({symbol})",
            f"- **Safety Score:** {score}/100 (Grade **{grade}** — `{verdict}`)",
            f"- **Solana Mint:** `{mint}` (Mainnet Slot: `{chain.slot}`)",
            f"- **Price (CoinGecko):** {_fmt_usd(market.price_usd)} | **24h Change:** {_fmt_pct(market.price_change_24h_pct)} | **24h Vol:** {_fmt_usd(market.volume_24h_usd)}",
            f"- **Market Cap / FDV:** {_fmt_usd(market.market_cap_usd)} / {_fmt_usd(market.fdv_usd)} | **DEX Liquidity:** {_fmt_usd(market.total_reserve_usd)}",
            f"- **On-Chain Authorities:** Mint=`{'REVOKED' if chain.mint_authority is None else chain.mint_authority}` | Freeze=`{'REVOKED' if chain.freeze_authority is None else chain.freeze_authority}`",
            f"- **Top-10 Holder Share:** {f'{chain.top_10_concentration_pct:.2f}%' if chain.top_10_concentration_pct is not None else 'N/A'} (Largest: {f'{chain.largest_holder_pct:.2f}%' if chain.largest_holder_pct is not None else 'N/A'})",
            f"- **Verified Sources:** {len(all_prov)} live API/RPC citations attached.",
        ]

        return {
            "mint": mint,
            "symbol": symbol,
            "name": name,
            "coingecko_id": market.coingecko_id,
            "safety_score": score,
            "grade": grade,
            "verdict": verdict,
            "market": {
                "price_usd": market.price_usd,
                "onchain_price_usd": market.onchain_price_usd,
                "price_divergence_bps": price_divergence_bps,
                "market_cap_usd": market.market_cap_usd,
                "fdv_usd": market.fdv_usd,
                "volume_24h_usd": market.volume_24h_usd,
                "total_reserve_usd": market.total_reserve_usd,
                "liquidity_to_fdv_pct": liq_fdv_ratio,
                "price_change_1h_pct": market.price_change_1h_pct,
                "price_change_24h_pct": market.price_change_24h_pct,
                "price_change_7d_pct": market.price_change_7d_pct,
                "ath_usd": market.ath_usd,
                "ath_change_pct": market.ath_change_pct,
                "market_cap_rank": market.market_cap_rank,
                "categories": market.categories,
                "top_pools": [asdict(p) for p in market.top_pools[:5]],
            },
            "onchain": {
                "slot": chain.slot,
                "exists": chain.exists,
                "program_id": chain.program_id,
                "is_token_2022": chain.is_token_2022,
                "decimals": chain.decimals,
                "supply_ui": chain.supply_ui,
                "mint_authority": chain.mint_authority,
                "freeze_authority": chain.freeze_authority,
                "top_10_concentration_pct": chain.top_10_concentration_pct,
                "largest_holder_pct": chain.largest_holder_pct,
                "top_holders": [asdict(h) for h in chain.top_holders[:5]],
            },
            "risk_flags": [asdict(f) for f in flags],
            "warnings": market.warnings + chain.warnings,
            "memo_markdown": "\n".join(memo_lines),
            "provenance": all_prov,
        }

    # ------------------------------------------------------------------ #
    # 2. Pre-Trade Swap Guardrail for AI Trading Agents
    # ------------------------------------------------------------------ #
    def check_swap_guardrail(
        self,
        input_mint_or_symbol: str,
        output_mint_or_symbol: str,
        amount_in: float,
        quoted_amount_out: float,
        *,
        max_deviation_bps: float = 150.0,
        max_pool_impact_pct: float = 2.0,
    ) -> dict[str, Any]:
        """Compare a proposed Solana swap quote against live CoinGecko prices & pool depth.

        Returns ALLOW, WARN, or BLOCK so autonomous trading agents never get sandwiched
        or execute into spoofed/illiquid pools.
        """
        if amount_in <= 0 or quoted_amount_out <= 0:
            raise ValueError("amount_in and quoted_amount_out must be positive numbers.")

        in_mint = resolve_mint(input_mint_or_symbol)
        out_mint = resolve_mint(output_mint_or_symbol)

        in_mkt = self.cg.fetch_unified_token_market_data(in_mint, include_contract_meta=False)
        out_mkt = self.cg.fetch_unified_token_market_data(out_mint, include_contract_meta=False)
        out_chain = self.sol.inspect_mint(out_mint, include_largest_accounts=False)

        in_price = in_mkt.price_usd or in_mkt.onchain_price_usd
        out_price = out_mkt.price_usd or out_mkt.onchain_price_usd

        reasons: list[str] = []
        decision = "ALLOW"

        if not in_price or not out_price or in_price <= 0 or out_price <= 0:
            decision = "BLOCK"
            reasons.append("Missing live CoinGecko reference price for input or output token.")
            expected_out = None
            deviation_bps = None
            trade_usd = None
        else:
            trade_usd = amount_in * in_price
            quoted_out_usd = quoted_amount_out * out_price
            expected_out = trade_usd / out_price
            # Positive deviation_bps = user receives LESS than fair CoinGecko value (worse execution)
            deviation_bps = round(((expected_out - quoted_amount_out) / expected_out) * 10_000, 2)

            if deviation_bps > max_deviation_bps * 2:
                decision = "BLOCK"
                reasons.append(
                    f"Severe unfavorable price gap: quote is {deviation_bps:.1f} bps worse than CoinGecko reference (hard block > {max_deviation_bps * 2:.0f} bps)."
                )
            elif deviation_bps > max_deviation_bps:
                decision = "WARN"
                reasons.append(
                    f"Elevated slippage/price gap: quote is {deviation_bps:.1f} bps worse than CoinGecko reference (threshold: {max_deviation_bps:.0f} bps)."
                )
            elif deviation_bps < -500:
                decision = "WARN"
                reasons.append(
                    f"Suspiciously favorable quote ({deviation_bps:.1f} bps vs CoinGecko): verify token mint authenticity and stale oracle risk."
                )

        # Pool depth / price impact check
        pool_impact_pct: float | None = None
        if trade_usd and out_mkt.total_reserve_usd and out_mkt.total_reserve_usd > 0:
            pool_impact_pct = round((trade_usd / out_mkt.total_reserve_usd) * 100.0, 4)
            if pool_impact_pct > max_pool_impact_pct * 2.5:
                decision = "BLOCK"
                reasons.append(
                    f"Trade size ({_fmt_usd(trade_usd)}) is {pool_impact_pct:.2f}% of total DEX reserve ({_fmt_usd(out_mkt.total_reserve_usd)})."
                )
            elif pool_impact_pct > max_pool_impact_pct and decision == "ALLOW":
                decision = "WARN"
                reasons.append(
                    f"Trade size ({_fmt_usd(trade_usd)}) is {pool_impact_pct:.2f}% of total DEX reserve ({_fmt_usd(out_mkt.total_reserve_usd)})."
                )

        # Output token on-chain authority check
        is_out_stable = out_mint in (
            KNOWN_SOLANA_MINTS["USDC"]["mint"],
            KNOWN_SOLANA_MINTS["USDT"]["mint"],
        )
        if not out_chain.exists:
            decision = "BLOCK"
            reasons.append("Output token mint does not exist on Solana mainnet.")
        elif out_chain.freeze_authority and not is_out_stable:
            decision = "BLOCK"
            reasons.append(
                f"Output token has ACTIVE freeze authority ({out_chain.freeze_authority}) — honeypot risk."
            )
        elif out_chain.mint_authority and not is_out_stable and decision == "ALLOW":
            decision = "WARN"
            reasons.append(
                f"Output token has ACTIVE mint authority ({out_chain.mint_authority}) — supply inflation risk."
            )

        if not reasons:
            reasons.append(
                f"Quote is within {max_deviation_bps:.0f} bps of CoinGecko reference price and output mint passed on-chain authority checks."
            )

        prov = [asdict(p) for p in (in_mkt.provenance + out_mkt.provenance + out_chain.provenance)]

        return {
            "decision": decision,
            "input": {
                "mint": in_mint,
                "symbol": in_mkt.symbol or input_mint_or_symbol,
                "amount": amount_in,
                "reference_price_usd": in_price,
                "value_usd": round(trade_usd, 4) if trade_usd is not None else None,
            },
            "output": {
                "mint": out_mint,
                "symbol": out_mkt.symbol or output_mint_or_symbol,
                "quoted_amount": quoted_amount_out,
                "expected_amount_at_cg_price": round(expected_out, 8) if expected_out is not None else None,
                "reference_price_usd": out_price,
                "quoted_value_usd": round(quoted_amount_out * out_price, 4) if out_price else None,
                "total_reserve_usd": out_mkt.total_reserve_usd,
                "mint_authority": out_chain.mint_authority,
                "freeze_authority": out_chain.freeze_authority,
                "solana_slot": out_chain.slot,
            },
            "metrics": {
                "deviation_bps": deviation_bps,
                "max_deviation_bps": max_deviation_bps,
                "estimated_pool_impact_pct": pool_impact_pct,
                "max_pool_impact_pct": max_pool_impact_pct,
            },
            "reasons": reasons,
            "provenance": prov,
        }

    # ------------------------------------------------------------------ #
    # 3. Autonomous New / Trending Solana Pool Scout
    # ------------------------------------------------------------------ #
    def scout_pools(
        self,
        *,
        mode: str = "trending",
        min_liquidity_usd: float = 15_000.0,
        require_revoked_mint: bool = True,
        require_revoked_freeze: bool = True,
        limit: int = 6,
    ) -> dict[str, Any]:
        """Screen live Solana DEX pools from CoinGecko Onchain API against on-chain safety rules."""
        if mode == "new":
            pools, prov = self.cg.get_new_solana_pools(page=1)
        else:
            pools, prov = self.cg.get_trending_solana_pools(page=1)

        provenance: list[ProvenanceRecord] = [prov]
        passed: list[dict[str, Any]] = []
        rejected: list[dict[str, Any]] = []

        checked = 0
        for pool in pools:
            if checked >= limit:
                break
            if not pool.base_token_mint:
                continue
            checked += 1

            reasons: list[str] = []
            liq = pool.reserve_usd or 0.0
            if liq < min_liquidity_usd:
                reasons.append(f"Liquidity {_fmt_usd(liq)} < minimum {_fmt_usd(min_liquidity_usd)}")

            # Verify on-chain authorities via Solana RPC
            chain = self.sol.inspect_mint(pool.base_token_mint, include_largest_accounts=False)
            provenance.extend(chain.provenance)

            if not chain.exists:
                reasons.append("Base token mint not found on Solana RPC")
            else:
                if require_revoked_mint and chain.mint_authority is not None:
                    reasons.append(f"Mint authority still active ({chain.mint_authority[:8]}...)")
                if require_revoked_freeze and chain.freeze_authority is not None:
                    reasons.append(f"Freeze authority still active ({chain.freeze_authority[:8]}...)")

            entry = {
                "pool_name": pool.name,
                "dex": pool.dex,
                "pool_address": pool.pool_address,
                "base_token_mint": pool.base_token_mint,
                "price_usd": pool.price_usd,
                "reserve_usd": pool.reserve_usd,
                "volume_24h_usd": pool.volume_24h_usd,
                "price_change_1h_pct": pool.price_change_1h_pct,
                "price_change_24h_pct": pool.price_change_24h_pct,
                "buys_24h": pool.buys_24h,
                "sells_24h": pool.sells_24h,
                "mint_authority_revoked": chain.mint_authority is None if chain.exists else False,
                "freeze_authority_revoked": chain.freeze_authority is None if chain.exists else False,
                "solana_slot": chain.slot,
            }
            if reasons:
                entry["rejection_reasons"] = reasons
                rejected.append(entry)
            else:
                passed.append(entry)

        return {
            "mode": mode,
            "rules": {
                "min_liquidity_usd": min_liquidity_usd,
                "require_revoked_mint": require_revoked_mint,
                "require_revoked_freeze": require_revoked_freeze,
            },
            "scanned_count": checked,
            "passed_count": len(passed),
            "rejected_count": len(rejected),
            "passed_pools": passed,
            "rejected_pools": rejected,
            "provenance": [asdict(p) for p in provenance],
        }

    # ------------------------------------------------------------------ #
    # 4. "Why Did It Move?" Grounded Market Explainer
    # ------------------------------------------------------------------ #
    def explain_move(self, mint_or_symbol: str) -> dict[str, Any]:
        """Produce a strictly data-grounded explanation of recent Solana token price movement."""
        mint = resolve_mint(mint_or_symbol)
        market = self.cg.fetch_unified_token_market_data(mint, include_contract_meta=True)

        signals: list[str] = []
        c24 = market.price_change_24h_pct
        c1 = market.price_change_1h_pct
        c7 = market.price_change_7d_pct

        if c24 is not None:
            direction = "rallied" if c24 > 0 else "pulled back"
            magnitude = "sharply" if abs(c24) >= 10 else ("moderately" if abs(c24) >= 3 else "slightly")
            signals.append(
                f"Price {direction} {magnitude} ({_fmt_pct(c24)} over 24h; 1h: {_fmt_pct(c1)}; 7d: {_fmt_pct(c7)})."
            )

        if market.volume_24h_usd and market.total_reserve_usd and market.total_reserve_usd > 0:
            turnover = market.volume_24h_usd / market.total_reserve_usd
            signals.append(
                f"24h volume ({_fmt_usd(market.volume_24h_usd)}) is {turnover:.2f}x total Solana DEX liquidity ({_fmt_usd(market.total_reserve_usd)}), indicating {'heavy' if turnover >= 2 else 'normal'} trading velocity."
            )

        if market.top_pools:
            lead = market.top_pools[0]
            if lead.buys_24h is not None and lead.sells_24h is not None and (lead.buys_24h + lead.sells_24h) > 0:
                buy_ratio = (lead.buys_24h / (lead.buys_24h + lead.sells_24h)) * 100.0
                signals.append(
                    f"Lead DEX pool ({lead.name} on {lead.dex}) recorded {lead.buys_24h:,} buys vs {lead.sells_24h:,} sells in 24h ({buy_ratio:.1f}% buy-side order flow)."
                )

        if market.ath_usd and market.ath_change_pct is not None:
            signals.append(
                f"Currently trading {_fmt_pct(market.ath_change_pct)} from its CoinGecko ATH of {_fmt_usd(market.ath_usd)}."
            )

        if market.categories:
            signals.append(f"CoinGecko sector exposure: {', '.join(market.categories[:4])}.")

        if not signals:
            signals.append("Insufficient live market data returned by CoinGecko for this mint.")

        return {
            "mint": mint,
            "symbol": market.symbol or mint[:6],
            "name": market.name or "Unknown Token",
            "price_usd": market.price_usd,
            "price_change_1h_pct": c1,
            "price_change_24h_pct": c24,
            "price_change_7d_pct": c7,
            "volume_24h_usd": market.volume_24h_usd,
            "total_reserve_usd": market.total_reserve_usd,
            "categories": market.categories,
            "grounded_signals": signals,
            "brief": " ".join(signals),
            "provenance": [asdict(p) for p in market.provenance],
        }

    # ------------------------------------------------------------------ #
    # 5. Solana Wallet Portfolio & Long-Tail Risk Scan
    # ------------------------------------------------------------------ #
    def audit_wallet(self, wallet_address: str, *, max_tokens: int = 8) -> dict[str, Any]:
        """Inspect a Solana wallet's live SOL + SPL holdings and flag risky long-tail exposure."""
        snap = self.sol.inspect_wallet(wallet_address)
        provenance = list(snap.provenance)

        # Value native SOL
        sol_mint = KNOWN_SOLANA_MINTS["SOL"]["mint"]
        sol_mkt = self.cg.fetch_unified_token_market_data(sol_mint, include_contract_meta=False)
        provenance.extend(sol_mkt.provenance)
        sol_price = sol_mkt.price_usd or sol_mkt.onchain_price_usd or 0.0
        sol_val_usd = round(snap.sol_balance * sol_price, 2)

        positions: list[dict[str, Any]] = [
            {
                "mint": sol_mint,
                "symbol": "SOL",
                "amount": snap.sol_balance,
                "price_usd": sol_price,
                "value_usd": sol_val_usd,
                "risk_note": "Native Solana asset",
            }
        ]
        flagged_exposure_usd = 0.0

        for h in snap.spl_holdings[:max_tokens]:
            mkt = self.cg.fetch_unified_token_market_data(h.mint, include_contract_meta=False)
            provenance.extend(mkt.provenance)
            price = mkt.price_usd or mkt.onchain_price_usd
            val = round(h.ui_amount * price, 2) if price else None

            risk_notes: list[str] = []
            if mkt.total_reserve_usd is None or mkt.total_reserve_usd < 10_000:
                risk_notes.append("Thin/unindexed DEX liquidity")
            if val is None:
                risk_notes.append("Unpriced long-tail token")

            if risk_notes and val:
                flagged_exposure_usd += val

            positions.append(
                {
                    "mint": h.mint,
                    "symbol": mkt.symbol or h.mint[:6],
                    "amount": round(h.ui_amount, 6),
                    "price_usd": price,
                    "value_usd": val,
                    "dex_liquidity_usd": mkt.total_reserve_usd,
                    "risk_note": "; ".join(risk_notes) if risk_notes else "OK",
                }
            )

        total_usd = round(sum(p["value_usd"] or 0.0 for p in positions), 2)

        return {
            "wallet": wallet_address,
            "solana_slot": snap.slot,
            "total_estimated_usd": total_usd,
            "flagged_long_tail_usd": round(flagged_exposure_usd, 2),
            "spl_token_count": len(snap.spl_holdings),
            "positions_analyzed": positions,
            "warnings": snap.warnings,
            "provenance": [asdict(p) for p in provenance],
        }
