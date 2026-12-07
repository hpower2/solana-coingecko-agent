# Superteam Earn Submission Brief — Long Tail: AI Agents with Coingecko Data

- **Track:** `Long Tail: AI Agents with Coingecko Data`
- **Track URL:** `https://earn.superteam.fun/listing/long-tail-ai-agents-with-coingecko-data`
- **Prize Pool:** `$6,250 USDC` (1st: $3,000, 2nd: $2,000, 3rd: $1,250) + 5x 1-year CoinGecko API Plans ($27,310 total track value; $31,250 USDC across all 5 hackathon tracks)
- **Deadline:** Dec 15, 2026 (`2026-12-15T23:59:59Z`)

---

## Ready-to-Paste Form Answers

### 1. Public GitHub repository
`https://github.com/hpower2/solana-coingecko-agent`

### 2. Project name and one-line pitch
**GeckoGuard** — A zero-hallucination, citation-backed Solana AI Agent (MCP Server + CLI + Web Dashboard + Blinks API) that combines CoinGecko market/onchain data with live Solana Mainnet RPC for token due-diligence, pre-trade swap guardrails (`ALLOW`/`WARN`/`BLOCK`), and autonomous new-pool rug scouting.

### 3. What role does Coingecko API play in your project?
CoinGecko API is the core data backbone powering every decision in GeckoGuard across both the CoinGecko REST API v3 (`/simple/token_price/solana`, `/coins/solana/contract/{mint}`) and CoinGecko Onchain / GeckoTerminal API v2 (`/networks/solana/tokens/{mint}?include=top_pools`, `/new_pools`, `/trending_pools`):
- **Token Due-Diligence:** Pulls aggregated CEX+DEX reference price, market cap, FDV, 24h volume, ATH drawdown, sector categories, and live Solana DEX pool reserves to compute Liquidity-to-FDV ratios and cross-source price divergence (in bps).
- **Pre-Trade Swap Guardrail:** Uses live CoinGecko reference prices and DEX pool depth to compare any proposed Solana swap quote and `ALLOW`, `WARN`, or `BLOCK` trades before an AI agent signs them.
- **Autonomous Pool Scout & Move Explainer:** Continuously screens new/trending Solana long-tail pools and synthesizes 1h/24h/7d price deltas and 24h buy/sell order flow.
- **Full Provenance Grounding:** Every API call's exact endpoint URL and UTC timestamp is attached to every output so zero numbers are invented. Supports zero-config public access out of the box and auto-upgrades when `COINGECKO_API_KEY` (Demo/Analyst/Pro) is set.

### 4. How does your project use Solana?
GeckoGuard connects directly to **Solana Mainnet JSON-RPC** (`getAccountInfo`, `getTokenLargestAccounts`, `getTokenAccountsByOwner`, `getBalance`) and implements **Solana Actions / Blinks v2.1.3**:
- **Live SPL / Token-2022 Security Inspection:** Reads live on-chain `mintAuthority`, `freezeAuthority`, supply, decimals, and Token-2022 program ownership anchored to the exact Solana Mainnet slot.
- **On-Chain Holder Concentration:** Computes Top-10 and largest-holder supply share directly from `getTokenLargestAccounts`.
- **Swap Guardrail Protection:** Blocks agent trades into tokens with active freeze authorities or non-existent mints on Solana mainnet.
- **Wallet Risk Scanning:** Reads live SOL + SPL/Token-2022 balances for any Solana wallet and flags thin-liquidity long-tail exposure.
- **Solana Actions / Blinks:** Serves `/actions.json` and `/api/actions/audit?mint=...` with `X-Action-Version: 2.1.3` and `X-Blockchain-Ids: solana:5eykt4UsFv8P8NJdTREpY1vzqKqZKvdp`.

### 5. 3-Minute Demo Video Script (Checklist)
1. **0:00–0:30 (Problem):** Show how AI agents hallucinate token metrics or get sandwiched/honeypotted on long-tail Solana tokens.
2. **0:30–1:15 (CLI + Provenance):** Run `python3 -u -m geckoguard audit BONK` and highlight live CoinGecko price, DEX liquidity, Solana Mainnet slot, revoked mint/freeze authority, top-10 concentration, and exact API/RPC provenance citations.
3. **1:15–2:00 (Swap Guardrail):** Run `python3 -u -m geckoguard guard --in-mint USDC --out-mint JUP --amount-in 100 --quoted-out 10 --max-bps 150` showing an instant `BLOCK` verdict on a bad quote, then a fair quote returning `ALLOW`.
4. **2:00–2:45 (Web Dashboard + Pool Scout + MCP):** Open `http://127.0.0.1:8787`, click **Scout & Verify On-Chain** on Trending/New Solana pools, and show the 5 tools registered over `geckoguard mcp` + `/api/actions/audit?mint=BONK` Blinks JSON.
5. **2:45–3:00 (Wrap):** Zero dependencies, 100% automated tests passing, open-source MIT repo ready to plug into any Solana AI agent today.
