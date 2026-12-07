"""Command-line interface for GeckoGuard."""

from __future__ import annotations

import argparse
import json
import sys

from . import __version__
from .analyzer import GeckoGuardEngine
from .config import log
from .mcp_server import GeckoGuardMcpServer
from .web_server import run_server


def _print_json(data: dict) -> None:
    print(json.dumps(data, indent=2), flush=True)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="geckoguard",
        description="GeckoGuard — Grounded Solana Token Due-Diligence & Swap-Guardrail AI Agent",
    )
    p.add_argument("--version", action="version", version=f"geckoguard {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    # audit
    pa = sub.add_parser("audit", help="Run a grounded Solana token due-diligence audit")
    pa.add_argument("mint", help="Solana mint address or known ticker (e.g. BONK, JUP, WIF, SOL)")
    pa.add_argument("--json", action="store_true", help="Output raw JSON")

    # guard
    pg = sub.add_parser("guard", help="Pre-trade swap guardrail (ALLOW / WARN / BLOCK)")
    pg.add_argument("--in-mint", required=True, help="Input token mint or ticker (e.g. USDC)")
    pg.add_argument("--out-mint", required=True, help="Output token mint or ticker (e.g. JUP)")
    pg.add_argument("--amount-in", required=True, type=float, help="Input token amount")
    pg.add_argument("--quoted-out", required=True, type=float, help="Quoted output token amount")
    pg.add_argument("--max-bps", type=float, default=150.0, help="Max deviation bps (default 150)")
    pg.add_argument("--json", action="store_true", help="Output raw JSON")

    # scout
    ps = sub.add_parser("scout", help="Scout new or trending Solana DEX pools with on-chain checks")
    ps.add_argument("--mode", choices=["new", "trending"], default="trending")
    ps.add_argument("--min-liq", type=float, default=15000.0, help="Minimum pool reserve USD")
    ps.add_argument("--limit", type=int, default=5, help="Max pools to inspect")
    ps.add_argument("--json", action="store_true", help="Output raw JSON")

    # explain
    pe = sub.add_parser("explain", help="Explain why a Solana token moved (grounded in CoinGecko data)")
    pe.add_argument("mint", help="Solana mint address or known ticker")
    pe.add_argument("--json", action="store_true", help="Output raw JSON")

    # wallet
    pw = sub.add_parser("wallet", help="Audit a Solana wallet's SOL + SPL exposure")
    pw.add_argument("address", help="Solana base58 wallet address")
    pw.add_argument("--max-tokens", type=int, default=8)
    pw.add_argument("--json", action="store_true", help="Output raw JSON")

    # mcp
    sub.add_parser("mcp", help="Start the stdio JSON-RPC 2.0 MCP server for AI agents")

    # serve
    pv = sub.add_parser("serve", help="Start the interactive Web Dashboard, REST API, and Blinks server")
    pv.add_argument("--host", default="127.0.0.1")
    pv.add_argument("--port", type=int, default=8787)

    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    engine = GeckoGuardEngine()

    if args.command == "audit":
        log(f"Auditing Solana token: {args.mint}")
        report = engine.audit_token(args.mint)
        if args.json:
            _print_json(report)
        else:
            print(report["memo_markdown"], flush=True)
            if report["risk_flags"]:
                print("\nRisk Flags:", flush=True)
                for f in report["risk_flags"]:
                    print(f"  - [{f['severity']}] {f['title']} (-{f['penalty']}): {f['detail']}", flush=True)
            print("\nProvenance Citations:", flush=True)
            for p in report["provenance"]:
                print(f"  - [{p['fetched_at_utc']}] {p['source']} -> {p['endpoint']}", flush=True)
        return 0

    if args.command == "guard":
        log(f"Evaluating swap guardrail: {args.amount_in} {args.in_mint} -> {args.quoted_out} {args.out_mint}")
        res = engine.check_swap_guardrail(
            args.in_mint, args.out_mint, args.amount_in, args.quoted_out, max_deviation_bps=args.max_bps
        )
        if args.json:
            _print_json(res)
        else:
            print(f"DECISION: {res['decision']}", flush=True)
            print(
                f"Deviation: {res['metrics']['deviation_bps']} bps | "
                f"Expected Out (CoinGecko): {res['output']['expected_amount_at_cg_price']} {res['output']['symbol']} | "
                f"Pool Impact: {res['metrics']['estimated_pool_impact_pct']}%",
                flush=True,
            )
            for r in res["reasons"]:
                print(f"  - {r}", flush=True)
        return 0 if res["decision"] != "BLOCK" else 2

    if args.command == "scout":
        log(f"Scouting {args.mode} Solana pools (min_liq=${args.min_liq:,.0f}, limit={args.limit})")
        res = engine.scout_pools(mode=args.mode, min_liquidity_usd=args.min_liq, limit=args.limit)
        if args.json:
            _print_json(res)
        else:
            print(f"Scanned {res['scanned_count']} {res['mode']} pools -> {res['passed_count']} PASSED, {res['rejected_count']} REJECTED", flush=True)
            for p in res["passed_pools"]:
                print(f"  [PASS] {p['pool_name']} ({p['dex']}) liq=${p['reserve_usd'] or 0:,.0f} mint={p['base_token_mint']}", flush=True)
            for p in res["rejected_pools"]:
                print(f"  [REJECT] {p['pool_name']} ({p['dex']}): {'; '.join(p['rejection_reasons'])}", flush=True)
        return 0

    if args.command == "explain":
        log(f"Explaining price move for: {args.mint}")
        res = engine.explain_move(args.mint)
        if args.json:
            _print_json(res)
        else:
            print(f"{res['name']} ({res['symbol']}): {res['brief']}", flush=True)
        return 0

    if args.command == "wallet":
        log(f"Auditing Solana wallet: {args.address}")
        res = engine.audit_wallet(args.address, max_tokens=args.max_tokens)
        if args.json:
            _print_json(res)
        else:
            print(f"Wallet {res['wallet']} (slot {res['solana_slot']}) | Est. Total: ${res['total_estimated_usd']:,.2f}", flush=True)
            for pos in res["positions_analyzed"]:
                print(f"  - {pos['symbol']}: {pos['amount']} (${pos['value_usd']}) [{pos['risk_note']}]", flush=True)
        return 0

    if args.command == "mcp":
        GeckoGuardMcpServer(engine=engine).serve_stdio()
        return 0

    if args.command == "serve":
        run_server(host=args.host, port=args.port, engine=engine)
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
