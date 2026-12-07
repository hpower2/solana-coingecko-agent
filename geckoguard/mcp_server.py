"""Standard Model Context Protocol (MCP) stdio JSON-RPC 2.0 server for GeckoGuard.

Exposes 5 grounded CoinGecko + Solana tools directly to Claude Desktop, Cursor,
Codex, OpenClaw, and any MCP-compatible AI agent host.
"""

from __future__ import annotations

import json
import sys
from typing import Any

from . import __version__
from .analyzer import GeckoGuardEngine
from .config import log

MCP_PROTOCOL_VERSION = "2024-11-05"

TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "audit_solana_token",
        "description": (
            "Run a grounded Solana token due-diligence audit combining live CoinGecko market "
            "data, CoinGecko Onchain DEX pools, and Solana Mainnet RPC inspection (mint/freeze "
            "authorities, top-10 holder concentration, safety score 0-100, and source citations)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "mint": {
                    "type": "string",
                    "description": "Solana token mint address or known ticker (e.g. BONK, JUP, WIF, or base58 mint).",
                }
            },
            "required": ["mint"],
        },
    },
    {
        "name": "check_swap_guardrail",
        "description": (
            "Pre-trade price-check guardrail for AI trading agents. Compares a proposed Solana "
            "DEX/Jupiter swap quote against live CoinGecko reference prices, pool liquidity depth, "
            "and on-chain mint/freeze authority, returning ALLOW, WARN, or BLOCK."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "input_mint": {"type": "string", "description": "Input token mint or ticker (e.g. USDC, SOL)."},
                "output_mint": {"type": "string", "description": "Output token mint or ticker (e.g. BONK, JUP)."},
                "amount_in": {"type": "number", "description": "UI amount of input token being sold."},
                "quoted_amount_out": {"type": "number", "description": "Quoted UI amount of output token."},
                "max_deviation_bps": {
                    "type": "number",
                    "description": "Maximum allowed unfavorable deviation in basis points (default: 150).",
                    "default": 150,
                },
            },
            "required": ["input_mint", "output_mint", "amount_in", "quoted_amount_out"],
        },
    },
    {
        "name": "scout_new_solana_pools",
        "description": (
            "Autonomously scan new or trending Solana DEX pools from CoinGecko Onchain API, "
            "cross-check Solana Mainnet mint/freeze authorities via RPC, and filter out rug risks."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "mode": {
                    "type": "string",
                    "enum": ["new", "trending"],
                    "default": "trending",
                    "description": "Scan 'new' or 'trending' Solana DEX pools.",
                },
                "min_liquidity_usd": {
                    "type": "number",
                    "default": 15000,
                    "description": "Minimum DEX pool reserve in USD.",
                },
                "require_revoked_mint": {"type": "boolean", "default": True},
                "limit": {"type": "integer", "default": 5, "minimum": 1, "maximum": 15},
            },
        },
    },
    {
        "name": "explain_token_move",
        "description": (
            "Answer 'Why did this Solana token move?' using live CoinGecko 1h/24h/7d price "
            "deltas, DEX buy/sell order flow, volume-to-liquidity turnover, and sector tags."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "mint": {
                    "type": "string",
                    "description": "Solana token mint address or known ticker (e.g. BONK, JUP, SOL).",
                }
            },
            "required": ["mint"],
        },
    },
    {
        "name": "get_solana_wallet_risk",
        "description": (
            "Inspect a Solana wallet's live SOL and SPL token holdings via Solana RPC, value "
            "positions with CoinGecko prices, and flag thin-liquidity long-tail token exposure."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "wallet_address": {"type": "string", "description": "Base58 Solana wallet public key."},
                "max_tokens": {"type": "integer", "default": 8, "minimum": 1, "maximum": 20},
            },
            "required": ["wallet_address"],
        },
    },
]


class GeckoGuardMcpServer:
    """Stateless JSON-RPC 2.0 MCP server handler."""

    def __init__(self, engine: GeckoGuardEngine | None = None) -> None:
        self.engine = engine or GeckoGuardEngine()

    def handle_request(self, req: dict[str, Any]) -> dict[str, Any] | None:
        req_id = req.get("id")
        method = req.get("method", "")
        params = req.get("params") or {}

        # Notifications have no id and require no response
        if method.startswith("notifications/"):
            return None

        if method == "initialize":
            return self._ok(
                req_id,
                {
                    "protocolVersion": MCP_PROTOCOL_VERSION,
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {"name": "geckoguard-solana-mcp", "version": __version__},
                },
            )

        if method == "ping":
            return self._ok(req_id, {})

        if method == "tools/list":
            return self._ok(req_id, {"tools": TOOL_DEFINITIONS})

        if method == "tools/call":
            name = params.get("name", "")
            args = params.get("arguments") or {}
            try:
                result = self._dispatch_tool(name, args)
                return self._ok(
                    req_id,
                    {
                        "content": [
                            {"type": "text", "text": json.dumps(result, indent=2)}
                        ],
                        "isError": False,
                    },
                )
            except Exception as exc:
                return self._ok(
                    req_id,
                    {
                        "content": [{"type": "text", "text": f"Tool error ({name}): {exc}"}],
                        "isError": True,
                    },
                )

        return self._err(req_id, -32601, f"Method not found: {method}")

    def _dispatch_tool(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        if name == "audit_solana_token":
            return self.engine.audit_token(str(args["mint"]))
        if name == "check_swap_guardrail":
            return self.engine.check_swap_guardrail(
                str(args["input_mint"]),
                str(args["output_mint"]),
                float(args["amount_in"]),
                float(args["quoted_amount_out"]),
                max_deviation_bps=float(args.get("max_deviation_bps", 150.0)),
            )
        if name == "scout_new_solana_pools":
            return self.engine.scout_pools(
                mode=str(args.get("mode", "trending")),
                min_liquidity_usd=float(args.get("min_liquidity_usd", 15000.0)),
                require_revoked_mint=bool(args.get("require_revoked_mint", True)),
                limit=int(args.get("limit", 5)),
            )
        if name == "explain_token_move":
            return self.engine.explain_move(str(args["mint"]))
        if name == "get_solana_wallet_risk":
            return self.engine.audit_wallet(
                str(args["wallet_address"]),
                max_tokens=int(args.get("max_tokens", 8)),
            )
        raise ValueError(f"Unknown tool: {name}")

    @staticmethod
    def _ok(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": req_id, "result": result}

    @staticmethod
    def _err(req_id: Any, code: int, message: str) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}

    def serve_stdio(self) -> None:
        """Run the MCP server loop over stdin/stdout (newline-delimited JSON-RPC)."""
        log("GeckoGuard MCP server started (stdio JSON-RPC 2.0)")
        for raw_line in sys.stdin:
            line = raw_line.strip()
            if not line:
                continue
            try:
                req = json.loads(line)
            except json.JSONDecodeError as exc:
                resp = self._err(None, -32700, f"Parse error: {exc}")
                print(json.dumps(resp), flush=True)
                continue
            resp = self.handle_request(req)
            if resp is not None:
                print(json.dumps(resp), flush=True)


def main() -> None:
    GeckoGuardMcpServer().serve_stdio()


if __name__ == "__main__":
    main()
