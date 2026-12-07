# GeckoGuard — Grounded Solana AI Agent for Token Due-Diligence & Swap Guardrails

> Built for **Long Tail: CoinGecko API Hackathon on Solana** — **Track: AI Agents with CoinGecko Data**

**GeckoGuard** is a zero-hallucination, citation-backed AI agent toolkit (**MCP Server + CLI + Live Web Dashboard + Solana Actions/Blinks API**) that combines **CoinGecko REST API + CoinGecko Onchain (GeckoTerminal)** with **live Solana Mainnet RPC** to protect traders and autonomous trading agents across Solana's long tail of tokens.

Every single number produced by GeckoGuard is strictly derived from live API/RPC responses and paired with a **machine-verifiable provenance citation** (exact endpoint URL, UTC timestamp, and Solana Mainnet slot).

---

## Architecture

```mermaid
flowchart LR
    Agent["AI Agent / LLM Host\n(Claude, Cursor, OpenClaw)"] -->|MCP JSON-RPC 2.0 stdio| MCP["geckoguard-mcp"]
    User["Trader / Judge"] -->|HTTP / Browser| Web["Interactive Web Dashboard\n+ Solana Actions/Blinks API"]
    CLI["Terminal / CI"] -->|CLI| Core

    MCP --> Core["GeckoGuard Grounded Engine"]
    Web --> Core

    Core --> CG["CoinGecko REST API v3\n(simple/token_price, coins/solana/contract)"]
    Core --> GT["CoinGecko Onchain (GeckoTerminal) v2\n(tokens, top_pools, new_pools, trending_pools)"]
    Core --> SOL["Solana Mainnet JSON-RPC\n(getAccountInfo, getTokenLargestAccounts,\ngetTokenAccountsByOwner, getBalance)"]

    Core --> Out["Verifiable Output\n• 0-100 Safety Score + Grade\n• ALLOW / WARN / BLOCK Guardrail\n• Exact API/RPC Provenance Citations"]
```

---

## Why GeckoGuard?

Autonomous Solana agents face two lethal failure modes on long-tail tokens:
1. **Hallucinated or stale token research:** LLMs fabricate market caps, miss active SPL mint/freeze authorities, or ignore thin DEX liquidity.
2. **Bad swap execution & rug pools:** Trading agents blindly sign Jupiter/DEX quotes without verifying whether the quoted price deviates sharply from CoinGecko's reference market price or whether the output mint has an active freeze authority.

**GeckoGuard solves both in one composable package:**
1. **Token Due-Diligence Agent (`audit_solana_token`)**: Combines CoinGecko CEX+DEX reference prices, CoinGecko Onchain pool liquidity, and Solana Mainnet RPC (`mintAuthority`, `freezeAuthority`, Token-2022 detection, top-10 holder concentration) into a 0–100 safety score, risk flags, and citation-backed memo.
2. **Pre-Trade Swap Guardrail (`check_swap_guardrail`)**: Compares any proposed swap quote (`input_mint`, `output_mint`, `amount_in`, `quoted_amount_out`) against live CoinGecko prices, pool reserve depth, and output mint authorities — returning `ALLOW`, `WARN`, or `BLOCK` with basis-point deviation (`bps`).
3. **Autonomous New/Trending Pool Scout (`scout_new_solana_pools`)**: Screens live Solana DEX pools from CoinGecko Onchain API and cross-verifies on-chain mint & freeze authorities via Solana RPC, filtering out rugs with explicit reasons.
4. **"Why Did It Move?" Market Explainer (`explain_token_move`)**: Synthesizes 1h/24h/7d CoinGecko price deltas, top DEX pool buy/sell order flow, volume-to-liquidity turnover, ATH drawdown, and sector tags — zero invented narratives.
5. **Solana Wallet Risk Scanner (`get_solana_wallet_risk`)**: Reads live SOL + SPL balances via Solana RPC, values them with CoinGecko prices, and flags exposure to thin-liquidity long-tail tokens.
6. **Solana Actions / Blinks Compatible (`/api/actions/audit`)**: Returns Solana Actions v2.1.3 metadata headers (`X-Action-Version`, `X-Blockchain-Ids`) so Blinks clients can unfurl live token safety grades.

---

## Quickstart (Zero External Dependencies — Runs in <5 Seconds)

Requires **Python 3.10+**. Works out of the box with **zero API key** using CoinGecko Public + CoinGecko Onchain APIs, and automatically upgrades to Demo/Pro/Analyst endpoints when `COINGECKO_API_KEY` is set.

```bash
git clone https://github.com/hpower2/solana-coingecko-agent.git
cd solana-coingecko-agent

# 1. Run a live grounded Solana token due-diligence audit (CLI)
python3 -u -m geckoguard audit BONK

# 2. Test the pre-trade swap guardrail (detects a bad quote and BLOCKs it)
python3 -u -m geckoguard guard --in-mint USDC --out-mint JUP --amount-in 100 --quoted-out 10 --max-bps 150

# 3. Scout trending Solana pools and verify mint/freeze authorities on Solana Mainnet
python3 -u -m geckoguard scout --mode trending --min-liq 15000 --limit 5

# 4. Explain why a token moved
python3 -u -m geckoguard explain JUP

# 5. Launch the interactive Web Dashboard + REST API + Solana Actions/Blinks server
python3 -u -m geckoguard serve --port 8787
# Open http://127.0.0.1:8787 in your browser
```

### Optional: Use Your CoinGecko Analyst / Pro / Demo API Key

Never commit API keys! Pass them via environment variables:

```bash
export COINGECKO_API_KEY="your-key-here"
export COINGECKO_TIER="pro"   # or "demo"
export SOLANA_RPC_URL="https://api.mainnet-beta.solana.com"
```

---

## Connect to Claude Desktop / Cursor / OpenClaw (MCP Server)

Add GeckoGuard as a local stdio MCP server:

```json
{
  "mcpServers": {
    "geckoguard": {
      "command": "python3",
      "args": ["-u", "-m", "geckoguard", "mcp"],
      "cwd": "/path/to/solana-coingecko-agent",
      "env": {
        "COINGECKO_TIER": "public"
      }
    }
  }
}
```

Exposed MCP tools:
- `audit_solana_token`
- `check_swap_guardrail`
- `scout_new_solana_pools`
- `explain_token_move`
- `get_solana_wallet_risk`

---

## REST & Solana Actions / Blinks Endpoints

When running `python3 -u -m geckoguard serve --port 8787`:

| Endpoint | Method | Description |
|---|---|---|
| `/` | `GET` | Interactive dark-mode Web Dashboard (Audit, Swap Guardrail, Pool Scout) |
| `/api/health` | `GET` | Service status, CoinGecko tier, Solana RPC URL |
| `/api/audit?mint=BONK` | `GET` | Grounded token audit JSON + provenance citations |
| `/api/guardrail` | `POST` | Pre-trade swap guardrail (`ALLOW` / `WARN` / `BLOCK`) |
| `/api/scout?mode=trending&limit=5` | `GET` | Live Solana DEX pool scout with on-chain authority checks |
| `/api/explain?mint=JUP` | `GET` | Grounded "Why did it move?" brief |
| `/api/wallet?address=<pubkey>` | `GET` | Live Solana wallet portfolio & long-tail risk audit |
| `/actions.json` | `GET` | Solana Actions/Blinks rules manifest |
| `/api/actions/audit?mint=BONK` | `GET` | Solana Actions v2.1.3 metadata card for token safety grade |

---

## Running the Automated Test Suite

```bash
# Run all unit, MCP protocol, HTTP/Blinks, and live CoinGecko+Solana integration tests
python3 -u -m unittest discover -s tests -v
```

---

## License

MIT License — see [LICENSE](LICENSE).
