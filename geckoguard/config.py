"""Configuration and well-known Solana token mint registry."""

from __future__ import annotations

import datetime
import os
import sys
from dataclasses import dataclass


def log(msg: str, *, stream=None) -> None:
    """Emit a timestamped, immediately flushed log line."""
    ts = datetime.datetime.now().strftime("%H:%M:%S")
    target = stream if stream is not None else sys.stderr
    print(f"[{ts}] {msg}", file=target, flush=True)


# Well-known Solana token mints for convenient symbol resolution & demo presets
KNOWN_SOLANA_MINTS: dict[str, dict[str, str]] = {
    "SOL": {
        "mint": "So11111111111111111111111111111111111111112",
        "name": "Wrapped SOL",
        "coingecko_id": "solana",
    },
    "USDC": {
        "mint": "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v",
        "name": "USD Coin",
        "coingecko_id": "usd-coin",
    },
    "USDT": {
        "mint": "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB",
        "name": "Tether",
        "coingecko_id": "tether",
    },
    "BONK": {
        "mint": "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263",
        "name": "Bonk",
        "coingecko_id": "bonk",
    },
    "JUP": {
        "mint": "JUPyiwrYJFskUPiHa7hkeR8VUtAeFoSYbKedZNsDvCN",
        "name": "Jupiter",
        "coingecko_id": "jupiter-exchange-solana",
    },
    "WIF": {
        "mint": "EKpQGSJtjMFqKZ9KQanSqYXRcF8fBopzLHYxdM65zcjm",
        "name": "dogwifhat",
        "coingecko_id": "dogwifcoin",
    },
    "RAY": {
        "mint": "4k3Dyjzvzp8eMZWUXbBCjEvwSkkk59S5iCNLY3QrkX6R",
        "name": "Raydium",
        "coingecko_id": "raydium",
    },
    "PYTH": {
        "mint": "HZ1JovNiVvGrGNiiYvEozEVgZ58xaU3RKwX8eACQBCt3",
        "name": "Pyth Network",
        "coingecko_id": "pyth-network",
    },
    "JTO": {
        "mint": "jtojtomepa8beP8AuQc6eXt5FriJwfFMwQx2v2f9mCL",
        "name": "Jito",
        "coingecko_id": "jito-governance-token",
    },
    "PENGU": {
        "mint": "2zMMhcVQEXDtdEjfvsFS7S7D5oUodfJHE8vd1gnBouau",
        "name": "Pudgy Penguins",
        "coingecko_id": "pudgy-penguins",
    },
}

SPL_TOKEN_PROGRAM_ID = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"
TOKEN_2022_PROGRAM_ID = "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb"


def resolve_mint(mint_or_symbol: str) -> str:
    """Resolve a known ticker symbol (e.g. BONK, JUP) to its Solana mint address."""
    cleaned = mint_or_symbol.strip()
    upper = cleaned.upper()
    if upper in KNOWN_SOLANA_MINTS:
        return KNOWN_SOLANA_MINTS[upper]["mint"]
    return cleaned


@dataclass(frozen=True)
class Settings:
    coingecko_api_key: str = ""
    coingecko_tier: str = "public"  # public | demo | pro
    solana_rpc_url: str = "https://api.mainnet-beta.solana.com"
    http_timeout_sec: float = 15.0
    cache_ttl_sec: float = 30.0
    max_retries: int = 3

    @classmethod
    def from_env(cls) -> "Settings":
        api_key = os.getenv("COINGECKO_API_KEY", "").strip()
        tier = os.getenv("COINGECKO_TIER", "").strip().lower()
        if not tier:
            tier = "demo" if api_key else "public"
        return cls(
            coingecko_api_key=api_key,
            coingecko_tier=tier,
            solana_rpc_url=os.getenv(
                "SOLANA_RPC_URL", "https://api.mainnet-beta.solana.com"
            ).strip(),
            http_timeout_sec=float(os.getenv("GECKOGUARD_TIMEOUT", "15")),
            cache_ttl_sec=float(os.getenv("GECKOGUARD_CACHE_TTL", "30")),
            max_retries=int(os.getenv("GECKOGUARD_MAX_RETRIES", "3")),
        )

    @property
    def coingecko_base_url(self) -> str:
        if self.coingecko_tier == "pro" and self.coingecko_api_key:
            return "https://pro-api.coingecko.com/api/v3"
        return "https://api.coingecko.com/api/v3"

    @property
    def coingecko_onchain_base_url(self) -> str:
        if self.coingecko_tier == "pro" and self.coingecko_api_key:
            return "https://pro-api.coingecko.com/api/v3/onchain"
        return "https://api.geckoterminal.com/api/v2"
