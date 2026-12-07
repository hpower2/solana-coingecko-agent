"""CoinGecko REST API & CoinGecko Onchain (GeckoTerminal) client.

Supports zero-config public access out of the box and automatically upgrades
to CoinGecko Demo or Pro/Analyst endpoints when COINGECKO_API_KEY is set.
"""

from __future__ import annotations

import urllib.parse
from dataclasses import dataclass, field
from typing import Any

from .config import Settings
from .http_client import HttpClientError, ProvenanceRecord, ResilientHttpClient


def _to_float(val: Any) -> float | None:
    if val is None or val == "":
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


@dataclass
class DexPoolSnapshot:
    pool_address: str
    name: str
    dex: str
    base_token_mint: str
    quote_token_mint: str
    price_usd: float | None
    reserve_usd: float | None
    volume_24h_usd: float | None
    price_change_1h_pct: float | None
    price_change_24h_pct: float | None
    buys_24h: int | None
    sells_24h: int | None
    pool_created_at: str | None


@dataclass
class CoinGeckoMarketData:
    mint: str
    symbol: str | None = None
    name: str | None = None
    coingecko_id: str | None = None
    price_usd: float | None = None
    onchain_price_usd: float | None = None
    market_cap_usd: float | None = None
    fdv_usd: float | None = None
    volume_24h_usd: float | None = None
    total_reserve_usd: float | None = None
    price_change_1h_pct: float | None = None
    price_change_24h_pct: float | None = None
    price_change_7d_pct: float | None = None
    ath_usd: float | None = None
    ath_change_pct: float | None = None
    market_cap_rank: int | None = None
    categories: list[str] = field(default_factory=list)
    top_pools: list[DexPoolSnapshot] = field(default_factory=list)
    provenance: list[ProvenanceRecord] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


class CoinGeckoClient:
    """Unified client for CoinGecko REST v3 and CoinGecko Onchain / GeckoTerminal v2."""

    def __init__(
        self,
        settings: Settings | None = None,
        http: ResilientHttpClient | None = None,
    ) -> None:
        self.settings = settings or Settings.from_env()
        self.http = http or ResilientHttpClient(
            timeout_sec=self.settings.http_timeout_sec,
            cache_ttl_sec=self.settings.cache_ttl_sec,
            max_retries=self.settings.max_retries,
        )

    def _cg_headers(self) -> dict[str, str]:
        if not self.settings.coingecko_api_key:
            return {}
        if self.settings.coingecko_tier == "pro":
            return {"x-cg-pro-api-key": self.settings.coingecko_api_key}
        return {"x-cg-demo-api-key": self.settings.coingecko_api_key}

    def _onchain_headers(self) -> dict[str, str]:
        if self.settings.coingecko_tier == "pro" and self.settings.coingecko_api_key:
            return {"x-cg-pro-api-key": self.settings.coingecko_api_key}
        return {}

    def get_simple_token_price(
        self, mint: str
    ) -> tuple[dict[str, Any] | None, ProvenanceRecord | None]:
        """Fetch CoinGecko reference price, 24h volume, 24h change, and market cap."""
        qs = urllib.parse.urlencode(
            {
                "contract_addresses": mint,
                "vs_currencies": "usd",
                "include_24hr_change": "true",
                "include_24hr_vol": "true",
                "include_market_cap": "true",
            }
        )
        url = f"{self.settings.coingecko_base_url}/simple/token_price/solana?{qs}"
        try:
            data, prov = self.http.get_json(
                url, source="CoinGecko REST API", headers=self._cg_headers()
            )
            if isinstance(data, dict):
                # CoinGecko returns exact-case or lowercase keys depending on chain
                hit = data.get(mint) or data.get(mint.lower())
                return hit, prov
            return None, prov
        except HttpClientError:
            return None, None

    def get_coin_contract_metadata(
        self, mint: str
    ) -> tuple[dict[str, Any] | None, ProvenanceRecord | None]:
        """Fetch CoinGecko full contract metadata (categories, rank, ATH, 7d change)."""
        url = f"{self.settings.coingecko_base_url}/coins/solana/contract/{urllib.parse.quote(mint)}"
        try:
            data, prov = self.http.get_json(
                url, source="CoinGecko REST API", headers=self._cg_headers()
            )
            if isinstance(data, dict) and data.get("id"):
                return data, prov
            return None, prov
        except HttpClientError:
            return None, None

    def get_onchain_token(
        self, mint: str
    ) -> tuple[dict[str, Any] | None, ProvenanceRecord | None]:
        """Fetch CoinGecko Onchain / GeckoTerminal long-tail token + top DEX pools."""
        url = (
            f"{self.settings.coingecko_onchain_base_url}/networks/solana/tokens/"
            f"{urllib.parse.quote(mint)}?include=top_pools"
        )
        try:
            data, prov = self.http.get_json(
                url,
                source="CoinGecko Onchain (GeckoTerminal) API",
                headers=self._onchain_headers(),
            )
            if isinstance(data, dict) and data.get("data"):
                return data, prov
            return None, prov
        except HttpClientError:
            return None, None

    def get_new_solana_pools(
        self, *, page: int = 1
    ) -> tuple[list[DexPoolSnapshot], ProvenanceRecord]:
        """Fetch brand-new Solana DEX pools from CoinGecko Onchain API."""
        url = f"{self.settings.coingecko_onchain_base_url}/networks/solana/new_pools?page={page}"
        data, prov = self.http.get_json(
            url,
            source="CoinGecko Onchain (GeckoTerminal) API",
            headers=self._onchain_headers(),
        )
        pools = [self._parse_pool_item(item) for item in data.get("data", [])]
        return pools, prov

    def get_trending_solana_pools(
        self, *, page: int = 1
    ) -> tuple[list[DexPoolSnapshot], ProvenanceRecord]:
        """Fetch trending Solana DEX pools from CoinGecko Onchain API."""
        url = f"{self.settings.coingecko_onchain_base_url}/networks/solana/trending_pools?page={page}"
        data, prov = self.http.get_json(
            url,
            source="CoinGecko Onchain (GeckoTerminal) API",
            headers=self._onchain_headers(),
        )
        pools = [self._parse_pool_item(item) for item in data.get("data", [])]
        return pools, prov

    def _parse_pool_item(self, item: dict[str, Any]) -> DexPoolSnapshot:
        attrs = item.get("attributes") or {}
        rels = item.get("relationships") or {}
        base_id = ((rels.get("base_token") or {}).get("data") or {}).get("id", "")
        quote_id = ((rels.get("quote_token") or {}).get("data") or {}).get("id", "")
        dex_id = ((rels.get("dex") or {}).get("data") or {}).get("id", "unknown")

        base_mint = base_id.split("solana_", 1)[-1] if "solana_" in base_id else base_id
        quote_mint = quote_id.split("solana_", 1)[-1] if "solana_" in quote_id else quote_id

        price_changes = attrs.get("price_change_percentage") or {}
        vol = attrs.get("volume_usd") or {}
        txns_24h = (attrs.get("transactions") or {}).get("h24") or {}

        return DexPoolSnapshot(
            pool_address=attrs.get("address") or item.get("id", ""),
            name=attrs.get("name") or "Unknown Pool",
            dex=dex_id,
            base_token_mint=base_mint,
            quote_token_mint=quote_mint,
            price_usd=_to_float(attrs.get("base_token_price_usd")),
            reserve_usd=_to_float(attrs.get("reserve_in_usd")),
            volume_24h_usd=_to_float(vol.get("h24")),
            price_change_1h_pct=_to_float(price_changes.get("h1")),
            price_change_24h_pct=_to_float(price_changes.get("h24")),
            buys_24h=txns_24h.get("buys"),
            sells_24h=txns_24h.get("sells"),
            pool_created_at=attrs.get("pool_created_at"),
        )

    def fetch_unified_token_market_data(
        self, mint: str, *, include_contract_meta: bool = True
    ) -> CoinGeckoMarketData:
        """Aggregate CoinGecko REST + Onchain (GeckoTerminal) data with full provenance."""
        out = CoinGeckoMarketData(mint=mint)

        # 1. CoinGecko Onchain (covers ALL 51M+ long-tail Solana tokens even if unlisted on main CG)
        gt_data, gt_prov = self.get_onchain_token(mint)
        if gt_prov:
            out.provenance.append(gt_prov)
        if gt_data:
            attrs = (gt_data.get("data") or {}).get("attributes") or {}
            out.symbol = attrs.get("symbol") or out.symbol
            out.name = attrs.get("name") or out.name
            out.coingecko_id = attrs.get("coingecko_coin_id") or out.coingecko_id
            out.onchain_price_usd = _to_float(attrs.get("price_usd"))
            out.price_usd = out.onchain_price_usd
            out.fdv_usd = _to_float(attrs.get("fdv_usd"))
            out.market_cap_usd = _to_float(attrs.get("market_cap_usd"))
            out.total_reserve_usd = _to_float(attrs.get("total_reserve_in_usd"))
            vol_usd = attrs.get("volume_usd") or {}
            out.volume_24h_usd = _to_float(vol_usd.get("h24"))

            included = gt_data.get("included") or []
            for inc in included:
                if inc.get("type") == "pool":
                    out.top_pools.append(self._parse_pool_item(inc))
            out.top_pools.sort(key=lambda p: p.reserve_usd or 0.0, reverse=True)
            if out.top_pools:
                out.price_change_1h_pct = out.top_pools[0].price_change_1h_pct
                out.price_change_24h_pct = out.top_pools[0].price_change_24h_pct
        else:
            out.warnings.append("Token not indexed on CoinGecko Onchain (GeckoTerminal) pools.")

        # 2. CoinGecko Simple Token Price (aggregated CEX+DEX reference price)
        simple, simple_prov = self.get_simple_token_price(mint)
        if simple_prov:
            out.provenance.append(simple_prov)
        if simple:
            cg_price = _to_float(simple.get("usd"))
            if cg_price is not None:
                out.price_usd = cg_price
            if simple.get("usd_market_cap") is not None:
                out.market_cap_usd = _to_float(simple.get("usd_market_cap"))
            if simple.get("usd_24h_vol") is not None:
                out.volume_24h_usd = _to_float(simple.get("usd_24h_vol"))
            if simple.get("usd_24h_change") is not None:
                out.price_change_24h_pct = _to_float(simple.get("usd_24h_change"))

        # 3. Optional full CoinGecko contract metadata (categories, ATH, rank, 7d change)
        if include_contract_meta:
            meta, meta_prov = self.get_coin_contract_metadata(mint)
            if meta_prov:
                out.provenance.append(meta_prov)
            if meta:
                out.coingecko_id = meta.get("id") or out.coingecko_id
                out.name = meta.get("name") or out.name
                out.symbol = (meta.get("symbol") or "").upper() or out.symbol
                out.market_cap_rank = meta.get("market_cap_rank")
                out.categories = [c for c in (meta.get("categories") or []) if isinstance(c, str)][:6]
                mdata = meta.get("market_data") or {}
                out.ath_usd = _to_float((mdata.get("ath") or {}).get("usd"))
                out.ath_change_pct = _to_float((mdata.get("ath_change_percentage") or {}).get("usd"))
                out.price_change_7d_pct = _to_float(mdata.get("price_change_percentage_7d"))

        return out
