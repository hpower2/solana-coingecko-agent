"""Built-in REST API, Solana Actions/Blinks endpoint, and Interactive Web Dashboard."""

from __future__ import annotations

import json
import urllib.parse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from . import __version__
from .analyzer import GeckoGuardEngine
from .config import KNOWN_SOLANA_MINTS, log

SOLANA_MAINNET_CAIP2 = "solana:5eykt4UsFv8P8NJdTREpY1vzqKqZKvdp"

DASHBOARD_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width,initial-scale=1" />
  <title>GeckoGuard — Grounded Solana AI Agent (CoinGecko + Solana RPC)</title>
  <style>
    :root {
      --bg: #0b0f17;
      --card: #121926;
      --border: #1f2b3e;
      --text: #e6edf7;
      --muted: #8ea0b8;
      --gecko: #8dc63f;
      --sol: #9945ff;
      --teal: #14f195;
      --warn: #f59e0b;
      --danger: #ef4444;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0; font-family: ui-sans-serif, system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
      background: radial-gradient(circle at top right, rgba(153,69,255,0.14), transparent 38%),
                  radial-gradient(circle at top left, rgba(141,198,63,0.12), transparent 36%), var(--bg);
      color: var(--text); min-height: 100vh;
    }
    .wrap { max-width: 1080px; margin: 0 auto; padding: 28px 20px 64px; }
    header { display: flex; justify-content: space-between; align-items: center; gap: 16px; flex-wrap: wrap; margin-bottom: 24px; }
    .brand { display: flex; align-items: center; gap: 12px; }
    .logo {
      width: 42px; height: 42px; border-radius: 12px;
      background: linear-gradient(135deg, var(--gecko), var(--teal), var(--sol));
      display: grid; place-items: center; font-weight: 800; color: #081018; font-size: 18px;
    }
    h1 { margin: 0; font-size: 22px; letter-spacing: -0.02em; }
    .sub { color: var(--muted); font-size: 13px; margin-top: 2px; }
    .badges { display: flex; gap: 8px; flex-wrap: wrap; }
    .badge {
      font-size: 12px; padding: 5px 10px; border-radius: 999px;
      background: rgba(255,255,255,0.04); border: 1px solid var(--border); color: var(--muted);
    }
    .badge strong { color: var(--teal); }
    .tabs { display: flex; gap: 8px; margin-bottom: 20px; flex-wrap: wrap; }
    .tab {
      padding: 10px 16px; border-radius: 10px; border: 1px solid var(--border);
      background: var(--card); color: var(--muted); cursor: pointer; font-weight: 600; font-size: 14px;
    }
    .tab.active {
      background: linear-gradient(135deg, rgba(141,198,63,0.18), rgba(20,241,149,0.14));
      border-color: var(--gecko); color: var(--text);
    }
    .panel { display: none; }
    .panel.active { display: block; }
    .card {
      background: var(--card); border: 1px solid var(--border); border-radius: 14px;
      padding: 20px; margin-bottom: 16px;
    }
    .row { display: flex; gap: 10px; flex-wrap: wrap; align-items: center; }
    input, select {
      background: #0c121d; border: 1px solid var(--border); color: var(--text);
      padding: 10px 12px; border-radius: 10px; font-size: 14px; outline: none;
    }
    input:focus { border-color: var(--gecko); }
    .grow { flex: 1; min-width: 240px; }
    button.primary {
      background: linear-gradient(135deg, var(--gecko), var(--teal)); color: #071016;
      border: 0; padding: 10px 18px; border-radius: 10px; font-weight: 700; cursor: pointer; font-size: 14px;
    }
    button.chip {
      background: rgba(255,255,255,0.04); color: var(--text); border: 1px solid var(--border);
      padding: 6px 10px; border-radius: 8px; cursor: pointer; font-size: 12px;
    }
    button.chip:hover { border-color: var(--teal); }
    .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 12px; margin-top: 14px; }
    .stat { background: #0c121d; border: 1px solid var(--border); border-radius: 10px; padding: 12px; }
    .stat .k { color: var(--muted); font-size: 12px; }
    .stat .v { font-size: 18px; font-weight: 700; margin-top: 4px; }
    .pill { display: inline-block; padding: 3px 9px; border-radius: 999px; font-size: 12px; font-weight: 700; }
    .pill.ALLOW, .pill.A, .pill.B { background: rgba(20,241,149,0.16); color: var(--teal); }
    .pill.WARN, .pill.C { background: rgba(245,158,11,0.18); color: var(--warn); }
    .pill.BLOCK, .pill.D, .pill.F { background: rgba(239,68,68,0.18); color: var(--danger); }
    .flag { padding: 10px 12px; border-radius: 10px; border: 1px solid var(--border); margin-top: 8px; background: #0c121d; }
    .prov { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12px; color: var(--muted); word-break: break-all; }
    .muted { color: var(--muted); font-size: 13px; }
    pre { background: #0a0f18; border: 1px solid var(--border); padding: 12px; border-radius: 10px; overflow-x: auto; font-size: 12px; }
  </style>
</head>
<body>
  <div class="wrap">
    <header>
      <div class="brand">
        <div class="logo">GG</div>
        <div>
          <h1>GeckoGuard</h1>
          <div class="sub">Grounded Solana Token Due-Diligence &amp; Swap-Guardrail AI Agent</div>
        </div>
      </div>
      <div class="badges">
        <span class="badge">Data: <strong>CoinGecko API + Onchain</strong></span>
        <span class="badge">Chain: <strong>Solana Mainnet RPC</strong></span>
        <span class="badge">Agent: <strong>MCP + Blinks Ready</strong></span>
      </div>
    </header>

    <div class="tabs">
      <button class="tab active" onclick="showTab('audit', this)">1. Token Due-Diligence</button>
      <button class="tab" onclick="showTab('guard', this)">2. Swap Guardrail</button>
      <button class="tab" onclick="showTab('scout', this)">3. New/Trending Pool Scout</button>
    </div>

    <!-- TAB 1: AUDIT -->
    <section id="tab-audit" class="panel active">
      <div class="card">
        <div class="row">
          <input id="auditMint" class="grow" value="BONK" placeholder="Enter Solana mint address or ticker (BONK, JUP, WIF, SOL, USDC)" />
          <button class="primary" onclick="runAudit()">Run Grounded Audit</button>
        </div>
        <div class="row" style="margin-top:10px">
          <span class="muted">Presets:</span>
          <button class="chip" onclick="pickMint('BONK')">BONK</button>
          <button class="chip" onclick="pickMint('JUP')">JUP</button>
          <button class="chip" onclick="pickMint('WIF')">WIF</button>
          <button class="chip" onclick="pickMint('SOL')">SOL</button>
          <button class="chip" onclick="pickMint('USDC')">USDC</button>
        </div>
      </div>
      <div id="auditOut"></div>
    </section>

    <!-- TAB 2: SWAP GUARDRAIL -->
    <section id="tab-guard" class="panel">
      <div class="card">
        <div class="row">
          <input id="gIn" style="width:120px" value="USDC" placeholder="Input" />
          <input id="gOut" style="width:120px" value="JUP" placeholder="Output" />
          <input id="gAmtIn" type="number" step="any" style="width:140px" value="100" placeholder="Amount In" />
          <input id="gAmtOut" type="number" step="any" style="width:160px" value="120" placeholder="Quoted Out" />
          <input id="gBps" type="number" style="width:130px" value="150" placeholder="Max bps" />
          <button class="primary" onclick="runGuard()">Verify Swap Quote</button>
        </div>
        <div class="muted" style="margin-top:8px">
          Compares a proposed Jupiter/DEX swap quote against live CoinGecko reference price, pool depth, and Solana on-chain authorities.
        </div>
      </div>
      <div id="guardOut"></div>
    </section>

    <!-- TAB 3: POOL SCOUT -->
    <section id="tab-scout" class="panel">
      <div class="card">
        <div class="row">
          <select id="sMode">
            <option value="trending">Trending Solana Pools</option>
            <option value="new">Brand-New Solana Pools</option>
          </select>
          <input id="sMinLiq" type="number" value="15000" style="width:160px" placeholder="Min Liquidity USD" />
          <input id="sLimit" type="number" value="5" min="1" max="12" style="width:90px" />
          <button class="primary" onclick="runScout()">Scout &amp; Verify On-Chain</button>
        </div>
      </div>
      <div id="scoutOut"></div>
    </section>
  </div>

<script>
function showTab(name, btn) {
  document.querySelectorAll('.panel').forEach(p => p.classList.remove('active'));
  document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
  document.getElementById('tab-' + name).classList.add('active');
  btn.classList.add('active');
}
function pickMint(m) { document.getElementById('auditMint').value = m; runAudit(); }
function fmtUsd(v) {
  if (v === null || v === undefined) return 'N/A';
  if (v >= 1e9) return '$' + (v/1e9).toFixed(2) + 'B';
  if (v >= 1e6) return '$' + (v/1e6).toFixed(2) + 'M';
  if (v >= 1e3) return '$' + (v/1e3).toFixed(2) + 'K';
  if (v >= 1) return '$' + v.toFixed(4);
  return '$' + v.toFixed(8);
}

async function runAudit() {
  const mint = document.getElementById('auditMint').value.trim();
  const out = document.getElementById('auditOut');
  out.innerHTML = '<div class="card muted">Fetching live CoinGecko API + Solana Mainnet RPC data...</div>';
  try {
    const res = await fetch('/api/audit?mint=' + encodeURIComponent(mint));
    const d = await res.json();
    if (!res.ok) throw new Error(d.error || 'Audit failed');
    const flags = (d.risk_flags || []).map(f =>
      `<div class="flag"><strong>[${f.severity}] ${f.title}</strong> (-${f.penalty})<div class="muted">${f.detail}</div></div>`
    ).join('');
    const prov = (d.provenance || []).map(p =>
      `<div class="prov">• [${p.fetched_at_utc}] ${p.source}: ${p.endpoint}</div>`
    ).join('');
    out.innerHTML = `
      <div class="card">
        <div class="row" style="justify-content:space-between">
          <div><strong>${d.name} (${d.symbol})</strong> <span class="muted">${d.mint}</span></div>
          <div><span class="pill ${d.grade}">Score ${d.safety_score}/100 · Grade ${d.grade} · ${d.verdict}</span></div>
        </div>
        <div class="grid">
          <div class="stat"><div class="k">CoinGecko Price</div><div class="v">${fmtUsd(d.market.price_usd)}</div></div>
          <div class="stat"><div class="k">24h Change</div><div class="v">${d.market.price_change_24h_pct != null ? d.market.price_change_24h_pct.toFixed(2) + '%' : 'N/A'}</div></div>
          <div class="stat"><div class="k">DEX Liquidity</div><div class="v">${fmtUsd(d.market.total_reserve_usd)}</div></div>
          <div class="stat"><div class="k">Top-10 Holders</div><div class="v">${d.onchain.top_10_concentration_pct != null ? d.onchain.top_10_concentration_pct + '%' : 'N/A'}</div></div>
          <div class="stat"><div class="k">Mint Authority</div><div class="v">${d.onchain.mint_authority ? 'ACTIVE' : 'REVOKED'}</div></div>
          <div class="stat"><div class="k">Solana Slot</div><div class="v">${d.onchain.slot ?? 'N/A'}</div></div>
        </div>
        <h3 style="margin-top:18px;font-size:15px">Risk Flags</h3>
        ${flags || '<div class="muted">No risk flags triggered.</div>'}
        <h3 style="margin-top:18px;font-size:15px">Verifiable Data Provenance (${d.provenance.length} citations)</h3>
        ${prov}
      </div>`;
  } catch (e) {
    out.innerHTML = `<div class="card" style="color:var(--danger)">Error: ${e.message}</div>`;
  }
}

async function runGuard() {
  const out = document.getElementById('guardOut');
  out.innerHTML = '<div class="card muted">Checking live CoinGecko prices &amp; Solana on-chain authorities...</div>';
  try {
    const res = await fetch('/api/guardrail', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({
        input_mint: document.getElementById('gIn').value.trim(),
        output_mint: document.getElementById('gOut').value.trim(),
        amount_in: Number(document.getElementById('gAmtIn').value),
        quoted_amount_out: Number(document.getElementById('gAmtOut').value),
        max_deviation_bps: Number(document.getElementById('gBps').value),
      }),
    });
    const d = await res.json();
    if (!res.ok) throw new Error(d.error || 'Guardrail check failed');
    const reasons = (d.reasons || []).map(r => `<div class="flag">${r}</div>`).join('');
    out.innerHTML = `
      <div class="card">
        <div class="row" style="justify-content:space-between">
          <div><strong>${d.input.amount} ${d.input.symbol} → ${d.output.quoted_amount} ${d.output.symbol}</strong></div>
          <div><span class="pill ${d.decision}">${d.decision}</span></div>
        </div>
        <div class="grid">
          <div class="stat"><div class="k">Expected Out (CG Ref)</div><div class="v">${d.output.expected_amount_at_cg_price ?? 'N/A'}</div></div>
          <div class="stat"><div class="k">Deviation</div><div class="v">${d.metrics.deviation_bps != null ? d.metrics.deviation_bps + ' bps' : 'N/A'}</div></div>
          <div class="stat"><div class="k">Pool Impact</div><div class="v">${d.metrics.estimated_pool_impact_pct != null ? d.metrics.estimated_pool_impact_pct + '%' : 'N/A'}</div></div>
          <div class="stat"><div class="k">Trade Size</div><div class="v">${fmtUsd(d.input.value_usd)}</div></div>
        </div>
        <h3 style="margin-top:16px;font-size:15px">Decision Reasons</h3>
        ${reasons}
      </div>`;
  } catch (e) {
    out.innerHTML = `<div class="card" style="color:var(--danger)">Error: ${e.message}</div>`;
  }
}

async function runScout() {
  const out = document.getElementById('scoutOut');
  out.innerHTML = '<div class="card muted">Scanning Solana DEX pools on CoinGecko Onchain + verifying mint authorities via Solana RPC...</div>';
  try {
    const q = new URLSearchParams({
      mode: document.getElementById('sMode').value,
      min_liquidity_usd: document.getElementById('sMinLiq').value,
      limit: document.getElementById('sLimit').value,
    });
    const res = await fetch('/api/scout?' + q.toString());
    const d = await res.json();
    if (!res.ok) throw new Error(d.error || 'Scout failed');
    const passed = (d.passed_pools || []).map(p =>
      `<div class="flag"><span class="pill ALLOW">PASS</span> <strong>${p.pool_name}</strong> (${p.dex}) · Liq ${fmtUsd(p.reserve_usd)} · Vol24h ${fmtUsd(p.volume_24h_usd)}<div class="prov">Mint: ${p.base_token_mint} (slot ${p.solana_slot})</div></div>`
    ).join('');
    const rejected = (d.rejected_pools || []).map(p =>
      `<div class="flag"><span class="pill BLOCK">REJECT</span> <strong>${p.pool_name}</strong> (${p.dex}) · Liq ${fmtUsd(p.reserve_usd)}<div class="muted">${(p.rejection_reasons||[]).join(' | ')}</div></div>`
    ).join('');
    out.innerHTML = `
      <div class="card">
        <div><strong>Scanned ${d.scanned_count} pools</strong> — ${d.passed_count} passed, ${d.rejected_count} filtered out</div>
        <h3 style="margin-top:14px;font-size:15px">Passed Safety Rules</h3>${passed || '<div class="muted">None passed strict rules in this batch.</div>'}
        <h3 style="margin-top:14px;font-size:15px">Filtered Out</h3>${rejected || '<div class="muted">None rejected.</div>'}
      </div>`;
  } catch (e) {
    out.innerHTML = `<div class="card" style="color:var(--danger)">Error: ${e.message}</div>`;
  }
}
</script>
</body>
</html>
"""


def make_handler(engine: GeckoGuardEngine) -> type[BaseHTTPRequestHandler]:
    class GeckoGuardHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            log(f"HTTP {self.address_string()} - {format % args}")

        def _send_json(
            self,
            payload: dict[str, Any],
            status: int = HTTPStatus.OK,
            extra_headers: dict[str, str] | None = None,
        ) -> None:
            raw = json.dumps(payload, indent=2).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header(
                "Access-Control-Allow-Headers",
                "Content-Type, Authorization, Accept-Encoding",
            )
            if extra_headers:
                for k, v in extra_headers.items():
                    self.send_header(k, v)
            self.end_headers()
            self.wfile.write(raw)

        def _send_html(self, html: str, status: int = HTTPStatus.OK) -> None:
            raw = html.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_OPTIONS(self) -> None:
            self._send_json({}, status=HTTPStatus.OK)

        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            qs = urllib.parse.parse_qs(parsed.query)

            if parsed.path in ("/", "/index.html"):
                self._send_html(DASHBOARD_HTML)
                return

            if parsed.path == "/api/health":
                self._send_json(
                    {
                        "status": "ok",
                        "service": "geckoguard",
                        "version": __version__,
                        "coingecko_tier": engine.settings.coingecko_tier,
                        "solana_rpc_url": engine.settings.solana_rpc_url,
                        "known_symbols": sorted(KNOWN_SOLANA_MINTS.keys()),
                    }
                )
                return

            if parsed.path == "/actions.json":
                self._send_json(
                    {
                        "rules": [
                            {"pathPattern": "/api/actions/*", "apiPath": "/api/actions/*"}
                        ]
                    },
                    extra_headers={
                        "X-Action-Version": "2.1.3",
                        "X-Blockchain-Ids": SOLANA_MAINNET_CAIP2,
                    },
                )
                return

            if parsed.path == "/api/actions/audit":
                mint = (qs.get("mint") or ["BONK"])[0]
                try:
                    report = engine.audit_token(mint)
                    self._send_json(
                        {
                            "type": "action",
                            "icon": "https://static.coingecko.com/s/coingecko-logo-8903d34ce19ca4be1c81f0db30e924154750d208683fad7ae6f2ce06c76d0a56.png",
                            "title": f"GeckoGuard Audit: {report['name']} ({report['symbol']})",
                            "description": (
                                f"Safety Score {report['safety_score']}/100 (Grade {report['grade']} - {report['verdict']}). "
                                f"Solana Slot {report['onchain']['slot']}. "
                                f"Mint Auth: {'ACTIVE' if report['onchain']['mint_authority'] else 'REVOKED'}. "
                                f"Grounded by {len(report['provenance'])} live CoinGecko + Solana RPC citations."
                            ),
                            "label": f"Grade {report['grade']} ({report['safety_score']}/100)",
                            "disabled": True,
                            "links": {
                                "actions": [
                                    {
                                        "label": "Audit Another Solana Mint",
                                        "href": "/api/actions/audit?mint={mint}",
                                        "parameters": [
                                            {
                                                "name": "mint",
                                                "label": "Solana mint address or ticker",
                                                "required": True,
                                            }
                                        ],
                                    }
                                ]
                            },
                        },
                        extra_headers={
                            "X-Action-Version": "2.1.3",
                            "X-Blockchain-Ids": SOLANA_MAINNET_CAIP2,
                        },
                    )
                except Exception as exc:
                    self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            if parsed.path == "/api/audit":
                mint = (qs.get("mint") or [""])[0].strip()
                if not mint:
                    self._send_json({"error": "Missing required query param: mint"}, status=HTTPStatus.BAD_REQUEST)
                    return
                try:
                    self._send_json(engine.audit_token(mint))
                except Exception as exc:
                    self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            if parsed.path == "/api/explain":
                mint = (qs.get("mint") or [""])[0].strip()
                if not mint:
                    self._send_json({"error": "Missing required query param: mint"}, status=HTTPStatus.BAD_REQUEST)
                    return
                try:
                    self._send_json(engine.explain_move(mint))
                except Exception as exc:
                    self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            if parsed.path == "/api/scout":
                try:
                    mode = (qs.get("mode") or ["trending"])[0]
                    min_liq = float((qs.get("min_liquidity_usd") or ["15000"])[0])
                    limit = min(15, max(1, int((qs.get("limit") or ["5"])[0])))
                    self._send_json(
                        engine.scout_pools(
                            mode=mode, min_liquidity_usd=min_liq, limit=limit
                        )
                    )
                except Exception as exc:
                    self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            if parsed.path == "/api/wallet":
                address = (qs.get("address") or [""])[0].strip()
                if not address:
                    self._send_json({"error": "Missing required query param: address"}, status=HTTPStatus.BAD_REQUEST)
                    return
                try:
                    self._send_json(engine.audit_wallet(address))
                except Exception as exc:
                    self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            self._send_json({"error": f"Not found: {parsed.path}"}, status=HTTPStatus.NOT_FOUND)

        def do_POST(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path != "/api/guardrail":
                self._send_json({"error": f"Not found: {parsed.path}"}, status=HTTPStatus.NOT_FOUND)
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                result = engine.check_swap_guardrail(
                    str(body["input_mint"]),
                    str(body["output_mint"]),
                    float(body["amount_in"]),
                    float(body["quoted_amount_out"]),
                    max_deviation_bps=float(body.get("max_deviation_bps", 150.0)),
                )
                self._send_json(result)
            except Exception as exc:
                self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)

    return GeckoGuardHandler


def run_server(host: str = "127.0.0.1", port: int = 8787, engine: GeckoGuardEngine | None = None) -> None:
    eng = engine or GeckoGuardEngine()
    server = ThreadingHTTPServer((host, port), make_handler(eng))
    log(f"GeckoGuard Web Dashboard & API listening at http://{host}:{port}")
    log(f"Solana Actions/Blinks endpoint: http://{host}:{port}/api/actions/audit?mint=BONK")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        log("Shutting down GeckoGuard server...")
    finally:
        server.server_close()
