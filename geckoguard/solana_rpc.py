"""Live Solana Mainnet JSON-RPC client for SPL Token / Token-2022 & wallet inspection."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .config import SPL_TOKEN_PROGRAM_ID, TOKEN_2022_PROGRAM_ID, Settings
from .http_client import HttpClientError, ProvenanceRecord, ResilientHttpClient


@dataclass
class HolderEntry:
    address: str
    ui_amount: float
    share_pct: float


@dataclass
class SolanaMintState:
    mint: str
    slot: int | None = None
    exists: bool = False
    program_id: str | None = None
    is_token_2022: bool = False
    decimals: int | None = None
    supply_raw: int | None = None
    supply_ui: float | None = None
    mint_authority: str | None = None
    freeze_authority: str | None = None
    top_holders: list[HolderEntry] = field(default_factory=list)
    top_10_concentration_pct: float | None = None
    largest_holder_pct: float | None = None
    provenance: list[ProvenanceRecord] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass
class WalletTokenHolding:
    mint: str
    ui_amount: float
    decimals: int


@dataclass
class SolanaWalletSnapshot:
    wallet: str
    slot: int | None = None
    sol_balance: float = 0.0
    spl_holdings: list[WalletTokenHolding] = field(default_factory=list)
    provenance: list[ProvenanceRecord] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


class SolanaRpcClient:
    """Zero-dependency Solana JSON-RPC client (read-only, zero on-chain spend)."""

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

    def _rpc(self, method: str, params: list[Any]) -> tuple[dict[str, Any], ProvenanceRecord]:
        payload = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        data, prov = self.http.post_json(
            self.settings.solana_rpc_url,
            payload,
            source="Solana Mainnet RPC",
        )
        if isinstance(data, dict) and data.get("error"):
            raise HttpClientError(f"Solana RPC error ({method}): {data['error']}", url=self.settings.solana_rpc_url)
        return data, prov

    def inspect_mint(self, mint: str, *, include_largest_accounts: bool = True) -> SolanaMintState:
        """Read live SPL / Token-2022 mint authorities, supply, and top-holder concentration."""
        state = SolanaMintState(mint=mint)
        try:
            resp, prov = self._rpc("getAccountInfo", [mint, {"encoding": "jsonParsed"}])
            state.provenance.append(prov)
        except HttpClientError as exc:
            state.warnings.append(f"Solana RPC getAccountInfo failed: {exc}")
            return state

        result = resp.get("result") or {}
        state.slot = (result.get("context") or {}).get("slot")
        val = result.get("value")
        if not val:
            state.warnings.append("Mint account not found on Solana mainnet.")
            return state

        state.exists = True
        state.program_id = val.get("owner")
        state.is_token_2022 = state.program_id == TOKEN_2022_PROGRAM_ID

        parsed = (val.get("data") or {}).get("parsed") or {}
        info = parsed.get("info") or {}
        decimals = info.get("decimals")
        supply_str = info.get("supply")
        state.decimals = int(decimals) if decimals is not None else None
        if supply_str is not None and state.decimals is not None:
            state.supply_raw = int(supply_str)
            state.supply_ui = state.supply_raw / (10**state.decimals)
        state.mint_authority = info.get("mintAuthority")
        state.freeze_authority = info.get("freezeAuthority")

        if include_largest_accounts and state.supply_ui and state.supply_ui > 0:
            try:
                la_resp, la_prov = self._rpc("getTokenLargestAccounts", [mint])
                state.provenance.append(la_prov)
                accounts = (la_resp.get("result") or {}).get("value") or []
                holders: list[HolderEntry] = []
                for acc in accounts[:10]:
                    ui_amt = acc.get("uiAmount")
                    if ui_amt is None:
                        amt_raw = acc.get("amount")
                        if amt_raw is not None and state.decimals is not None:
                            ui_amt = int(amt_raw) / (10**state.decimals)
                        else:
                            ui_amt = 0.0
                    pct = (float(ui_amt) / state.supply_ui) * 100.0
                    holders.append(
                        HolderEntry(
                            address=acc.get("address", ""),
                            ui_amount=float(ui_amt),
                            share_pct=round(pct, 4),
                        )
                    )
                state.top_holders = holders
                if holders:
                    state.largest_holder_pct = round(holders[0].share_pct, 2)
                    state.top_10_concentration_pct = round(
                        min(100.0, sum(h.share_pct for h in holders)), 2
                    )
            except HttpClientError as exc:
                state.warnings.append(f"getTokenLargestAccounts unavailable: {exc}")

        return state

    def inspect_wallet(self, wallet: str) -> SolanaWalletSnapshot:
        """Read live SOL balance and non-zero SPL token holdings for a Solana wallet."""
        snap = SolanaWalletSnapshot(wallet=wallet)
        try:
            bal_resp, bal_prov = self._rpc("getBalance", [wallet])
            snap.provenance.append(bal_prov)
            res = bal_resp.get("result") or {}
            snap.slot = (res.get("context") or {}).get("slot")
            snap.sol_balance = round(float(res.get("value", 0)) / 1e9, 6)
        except HttpClientError as exc:
            snap.warnings.append(f"getBalance failed: {exc}")
            return snap

        for program_id in (SPL_TOKEN_PROGRAM_ID, TOKEN_2022_PROGRAM_ID):
            try:
                tok_resp, tok_prov = self._rpc(
                    "getTokenAccountsByOwner",
                    [wallet, {"programId": program_id}, {"encoding": "jsonParsed"}],
                )
                snap.provenance.append(tok_prov)
                for item in (tok_resp.get("result") or {}).get("value") or []:
                    info = (((item.get("account") or {}).get("data") or {}).get("parsed") or {}).get("info") or {}
                    ta = info.get("tokenAmount") or {}
                    ui_amt = float(ta.get("uiAmount") or 0.0)
                    if ui_amt > 0:
                        snap.spl_holdings.append(
                            WalletTokenHolding(
                                mint=info.get("mint", ""),
                                ui_amount=ui_amt,
                                decimals=int(ta.get("decimals") or 0),
                            )
                        )
            except HttpClientError as exc:
                snap.warnings.append(f"getTokenAccountsByOwner ({program_id[:6]}..) failed: {exc}")

        return snap
