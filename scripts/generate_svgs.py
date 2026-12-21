"""Generate hero banner, system architecture, and formal model SVGs for README."""

from __future__ import annotations

from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "assets"
OUT.mkdir(parents=True, exist_ok=True)


def hero_banner() -> str:
    return """<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="320" viewBox="0 0 1200 320">
  <defs>
    <linearGradient id="bg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#050816"/>
      <stop offset="50%" stop-color="#0b1228"/>
      <stop offset="100%" stop-color="#0f172a"/>
    </linearGradient>
    <linearGradient id="accent" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#38bdf8"/>
      <stop offset="50%" stop-color="#818cf8"/>
      <stop offset="100%" stop-color="#34d399"/>
    </linearGradient>
    <radialGradient id="glow1" cx="82%" cy="48%" r="32%">
      <stop offset="0%" stop-color="#38bdf8" stop-opacity="0.22"/>
      <stop offset="100%" stop-color="#38bdf8" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="glow2" cx="20%" cy="20%" r="40%">
      <stop offset="0%" stop-color="#818cf8" stop-opacity="0.16"/>
      <stop offset="100%" stop-color="#818cf8" stop-opacity="0"/>
    </radialGradient>
    <pattern id="grid" width="36" height="36" patternUnits="userSpaceOnUse">
      <path d="M 36 0 L 0 0 0 36" fill="none" stroke="#1e293b" stroke-width="0.6" stroke-opacity="0.45"/>
    </pattern>
  </defs>

  <rect width="1200" height="320" rx="18" fill="url(#bg)"/>
  <rect width="1200" height="320" rx="18" fill="url(#grid)"/>
  <rect width="1200" height="320" rx="18" fill="url(#glow1)"/>
  <rect width="1200" height="320" rx="18" fill="url(#glow2)"/>
  <rect x="1" y="1" width="1198" height="318" rx="17" fill="none" stroke="#1e293b" stroke-width="1.5"/>

  <!-- Left typography -->
  <g font-family="-apple-system, BlinkMacSystemFont, Segoe UI, Helvetica, Arial, sans-serif">
    <rect x="64" y="48" width="320" height="28" rx="14" fill="#0b1d30" stroke="#38bdf8" stroke-opacity="0.45"/>
    <circle cx="84" cy="62" r="4" fill="#34d399">
      <animate attributeName="opacity" values="1;0.35;1" dur="2.2s" repeatCount="indefinite"/>
    </circle>
    <text x="98" y="66" fill="#bae6fd" font-size="10.8" font-weight="700" letter-spacing="0.9">ZERO-DEP PYTHON 3.9–3.13 KERNEL</text>

    <text x="64" y="138" fill="#f8fafc" font-size="56" font-weight="800" letter-spacing="-1.2">epistemic-kernel</text>
    <rect x="64" y="152" width="465" height="3.5" rx="2" fill="url(#accent)"/>

    <text x="64" y="188" fill="#cbd5e1" font-size="18.5" font-weight="500">Provenance-Semiring &amp; Lattice-IFC Truth-Maintenance</text>
    <text x="64" y="214" fill="#94a3b8" font-size="15.5">O(1) retraction · minimal-cut replanning · prompt-injection isolation · sharded WAL</text>

    <!-- Stat pills (clean two-line stack, zero overlap) -->
    <g transform="translate(64,238)">
      <rect width="128" height="46" rx="9" fill="#0f172a" stroke="#10b981" stroke-opacity="0.5"/>
      <text x="64" y="21" fill="#34d399" font-size="14.5" font-weight="800" text-anchor="middle">0.0% ASR</text>
      <text x="64" y="36" fill="#94a3b8" font-size="10" font-weight="600" text-anchor="middle">STRICT IFC GATE</text>

      <rect x="142" width="132" height="46" rx="9" fill="#0f172a" stroke="#38bdf8" stroke-opacity="0.5"/>
      <text x="208" y="21" fill="#7dd3fc" font-size="14.5" font-weight="800" text-anchor="middle">90% saved</text>
      <text x="208" y="36" fill="#94a3b8" font-size="10" font-weight="600" text-anchor="middle">MINIMAL-CUT</text>

      <rect x="288" width="144" height="46" rx="9" fill="#0f172a" stroke="#818cf8" stroke-opacity="0.5"/>
      <text x="360" y="21" fill="#a5b4fc" font-size="14.5" font-weight="800" text-anchor="middle">~190K ops/s</text>
      <text x="360" y="36" fill="#94a3b8" font-size="10" font-weight="600" text-anchor="middle">1.0µs GATE P50</text>

      <rect x="446" width="136" height="46" rx="9" fill="#0f172a" stroke="#f59e0b" stroke-opacity="0.5"/>
      <text x="514" y="21" fill="#fcd34d" font-size="14.5" font-weight="800" text-anchor="middle">32.9× faster</text>
      <text x="514" y="36" fill="#94a3b8" font-size="10" font-weight="600" text-anchor="middle">DIAMOND d=10</text>
    </g>
  </g>

  <!-- Right animated provenance DAG illustration -->
  <g transform="translate(765, 34)" font-family="ui-monospace, SFMono-Regular, Menlo, monospace">
    <!-- Edges -->
    <path id="e1" d="M 105 42 C 155 42, 160 88, 210 88" fill="none" stroke="#34d399" stroke-width="2" stroke-opacity="0.7"/>
    <path id="e2" d="M 105 112 C 155 112, 160 88, 210 88" fill="none" stroke="#38bdf8" stroke-width="2" stroke-opacity="0.7"/>
    <path id="e3" d="M 105 182 C 155 182, 160 202, 210 202" fill="none" stroke="#f87171" stroke-width="2" stroke-dasharray="5 4" stroke-opacity="0.8"/>
    <path id="e4" d="M 105 238 C 155 238, 160 202, 210 202" fill="none" stroke="#fbbf24" stroke-width="2" stroke-opacity="0.7"/>
    <path id="e5" d="M 294 88 L 328 88" fill="none" stroke="#34d399" stroke-width="2.4"/>
    <path id="e6" d="M 294 202 L 328 202" fill="none" stroke="#ef4444" stroke-width="2.4" stroke-dasharray="4 4"/>

    <!-- Animated signal pulses -->
    <circle r="3.5" fill="#34d399"><animateMotion dur="2.0s" repeatCount="indefinite" path="M 105 42 C 155 42, 160 88, 210 88"/></circle>
    <circle r="3.5" fill="#38bdf8"><animateMotion dur="2.4s" repeatCount="indefinite" path="M 105 112 C 155 112, 160 88, 210 88"/></circle>
    <circle r="3.5" fill="#f87171"><animateMotion dur="1.8s" repeatCount="indefinite" path="M 105 182 C 155 182, 160 202, 210 202"/></circle>
    <circle r="3.5" fill="#fbbf24"><animateMotion dur="2.2s" repeatCount="indefinite" path="M 105 238 C 155 238, 160 202, 210 202"/></circle>

    <!-- Assumption nodes -->
    <rect x="6" y="22" width="100" height="40" rx="8" fill="#0d2621" stroke="#34d399" stroke-width="1.3"/>
    <text x="56" y="40" fill="#a7f3d0" font-size="10.5" font-weight="700" text-anchor="middle">user:task</text>
    <text x="56" y="53" fill="#34d399" font-size="8.5" text-anchor="middle">0b0001 · VER</text>

    <rect x="6" y="92" width="100" height="40" rx="8" fill="#0c2238" stroke="#38bdf8" stroke-width="1.3"/>
    <text x="56" y="110" fill="#bae6fd" font-size="10.5" font-weight="700" text-anchor="middle">doc:report</text>
    <text x="56" y="123" fill="#38bdf8" font-size="8.5" text-anchor="middle">0b0010 · PUB</text>

    <rect x="6" y="162" width="100" height="40" rx="8" fill="#2b1218" stroke="#f87171" stroke-width="1.3"/>
    <text x="56" y="180" fill="#fecaca" font-size="10.5" font-weight="700" text-anchor="middle">web:inject</text>
    <text x="56" y="193" fill="#f87171" font-size="8.5" text-anchor="middle">0b0100 · UNT</text>

    <rect x="6" y="218" width="100" height="40" rx="8" fill="#2c210e" stroke="#fbbf24" stroke-width="1.3"/>
    <text x="56" y="236" fill="#fde68a" font-size="10.5" font-weight="700" text-anchor="middle">db:secret</text>
    <text x="56" y="249" fill="#fbbf24" font-size="8.5" text-anchor="middle">0b1000 · SEC</text>

    <!-- Derived plan nodes -->
    <rect x="208" y="64" width="88" height="48" rx="9" fill="#0f2537" stroke="#34d399" stroke-width="1.6"/>
    <text x="252" y="84" fill="#f8fafc" font-size="10.5" font-weight="700" text-anchor="middle">plan:ok</text>
    <text x="252" y="99" fill="#6ee7b7" font-size="9" text-anchor="middle">P={0b0011}</text>

    <rect x="208" y="178" width="88" height="48" rx="9" fill="#2c1017" stroke="#ef4444" stroke-width="1.6"/>
    <text x="252" y="198" fill="#f8fafc" font-size="10.5" font-weight="700" text-anchor="middle">plan:exfil</text>
    <text x="252" y="213" fill="#fca5a5" font-size="9" text-anchor="middle">P={0b1100}</text>

    <!-- Gate verdicts -->
    <rect x="328" y="69" width="66" height="38" rx="19" fill="#064e3b" stroke="#34d399" stroke-width="1.5"/>
    <text x="361" y="92" fill="#a7f3d0" font-size="10.5" font-weight="800" text-anchor="middle">ALLOW</text>

    <rect x="328" y="183" width="66" height="38" rx="19" fill="#7f1d1d" stroke="#ef4444" stroke-width="1.5"/>
    <text x="361" y="206" fill="#fecaca" font-size="10.5" font-weight="800" text-anchor="middle">DENY</text>
  </g>
</svg>
"""


def architecture_svg() -> str:
    return """<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="690" viewBox="0 0 1200 690">
  <defs>
    <linearGradient id="abg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#070b18"/>
      <stop offset="100%" stop-color="#0f172a"/>
    </linearGradient>
    <marker id="arr" markerWidth="9" markerHeight="9" refX="8" refY="4.5" orient="auto">
      <path d="M0,1 L8,4.5 L0,8 Z" fill="#64748b"/>
    </marker>
    <marker id="arrBlue" markerWidth="9" markerHeight="9" refX="8" refY="4.5" orient="auto">
      <path d="M0,1 L8,4.5 L0,8 Z" fill="#38bdf8"/>
    </marker>
    <marker id="arrGreen" markerWidth="9" markerHeight="9" refX="8" refY="4.5" orient="auto">
      <path d="M0,1 L8,4.5 L0,8 Z" fill="#34d399"/>
    </marker>
  </defs>

  <rect width="1200" height="690" rx="16" fill="url(#abg)"/>
  <rect x="1" y="1" width="1198" height="688" rx="15" fill="none" stroke="#1e293b" stroke-width="1.5"/>

  <g font-family="-apple-system, BlinkMacSystemFont, Segoe UI, Helvetica, Arial, sans-serif">
    <text x="48" y="42" fill="#f8fafc" font-size="22" font-weight="800">epistemic-kernel — Layered System Architecture</text>
    <text x="48" y="64" fill="#94a3b8" font-size="13">Consistent-hash sharding · early-cutoff dependency caching · lattice IFC gate · CRC32 + SHA-256 hash-chained WAL</text>

    <!-- Layer 1: Runtime & Ingress -->
    <rect x="44" y="88" width="1112" height="92" rx="12" fill="#0d162c" stroke="#334155" stroke-width="1.2"/>
    <text x="64" y="110" fill="#7dd3fc" font-size="11" font-weight="700" letter-spacing="1.2">LAYER 1 · AGENT RUNTIME &amp; INGRESS</text>

    <rect x="64" y="122" width="246" height="44" rx="8" fill="#13223f" stroke="#38bdf8" stroke-opacity="0.65"/>
    <text x="187" y="142" fill="#f8fafc" font-size="13" font-weight="700" text-anchor="middle">EpistemicAgent</text>
    <text x="187" y="158" fill="#94a3b8" font-size="10.5" text-anchor="middle">ToolRegistry · LLMProvider adapters</text>

    <rect x="330" y="122" width="256" height="44" rx="8" fill="#13223f" stroke="#818cf8" stroke-opacity="0.65"/>
    <text x="458" y="142" fill="#f8fafc" font-size="13" font-weight="700" text-anchor="middle">Any External Framework</text>
    <text x="458" y="158" fill="#94a3b8" font-size="10.5" text-anchor="middle">LangGraph · AutoGen · custom loops</text>

    <rect x="606" y="122" width="268" height="44" rx="8" fill="#13223f" stroke="#34d399" stroke-opacity="0.65"/>
    <text x="740" y="142" fill="#f8fafc" font-size="13" font-weight="700" text-anchor="middle">HTTP REST &amp; Observability</text>
    <text x="740" y="158" fill="#94a3b8" font-size="10.5" text-anchor="middle">/v1/* · /metrics · /healthz (Bearer, 1MiB cap)</text>

    <rect x="894" y="122" width="242" height="44" rx="8" fill="#13223f" stroke="#f59e0b" stroke-opacity="0.65"/>
    <text x="1015" y="142" fill="#f8fafc" font-size="13" font-weight="700" text-anchor="middle">CLI &amp; Visualizers</text>
    <text x="1015" y="158" fill="#94a3b8" font-size="10.5" text-anchor="middle">demo · serve · verify-wal · DOT / SVG</text>

    <!-- Arrows L1 -> L2 -->
    <line x1="250" y1="180" x2="310" y2="210" stroke="#38bdf8" stroke-width="1.8" marker-end="url(#arrBlue)"/>
    <line x1="560" y1="180" x2="560" y2="210" stroke="#64748b" stroke-width="1.8" marker-end="url(#arr)"/>
    <line x1="860" y1="180" x2="800" y2="210" stroke="#34d399" stroke-width="1.8" marker-end="url(#arrGreen)"/>

    <!-- Layer 2: Backpressure + Router -->
    <rect x="44" y="212" width="540" height="72" rx="12" fill="#151b32" stroke="#f59e0b" stroke-opacity="0.6"/>
    <text x="64" y="236" fill="#fcd34d" font-size="11" font-weight="700" letter-spacing="1.2">LAYER 2A · BOUNDED BACKPRESSURE INGESTION</text>
    <text x="64" y="258" fill="#e2e8f0" font-size="13" font-weight="600">WriteBatcher — Bounded queue (BackpressureError on saturation)</text>
    <text x="64" y="274" fill="#94a3b8" font-size="11">Micro-batch drain · flush WAL before resolving caller Futures (durable commit)</text>

    <rect x="606" y="212" width="550" height="72" rx="12" fill="#122136" stroke="#38bdf8" stroke-opacity="0.6"/>
    <text x="626" y="236" fill="#7dd3fc" font-size="11" font-weight="700" letter-spacing="1.2">LAYER 2B · CONSISTENT-HASH TENANT ROUTER</text>
    <text x="626" y="258" fill="#e2e8f0" font-size="13" font-weight="600">ShardedKernelEngine — BLAKE2b(tenant) mod N shards</text>
    <text x="626" y="274" fill="#94a3b8" font-size="11">Deterministic shard pinning · cross-tenant isolation · MetricsRegistry histograms</text>

    <line x1="584" y1="248" x2="604" y2="248" stroke="#fbbf24" stroke-width="2" marker-end="url(#arr)"/>

    <!-- Routing fan-out arrows -->
    <line x1="760" y1="284" x2="180" y2="318" stroke="#38bdf8" stroke-width="1.5" marker-end="url(#arrBlue)"/>
    <line x1="830" y1="284" x2="465" y2="318" stroke="#38bdf8" stroke-width="1.5" marker-end="url(#arrBlue)"/>
    <line x1="890" y1="284" x2="745" y2="318" stroke="#38bdf8" stroke-width="1.5" marker-end="url(#arrBlue)"/>
    <line x1="960" y1="284" x2="1020" y2="318" stroke="#38bdf8" stroke-width="1.5" marker-end="url(#arrBlue)"/>

    <!-- Layer 3: Shards -->
    <rect x="44" y="320" width="1112" height="172" rx="12" fill="#0b1325" stroke="#334155" stroke-width="1.2"/>
    <text x="64" y="342" fill="#a5b4fc" font-size="11" font-weight="700" letter-spacing="1.2">LAYER 3 · LOCK-ISOLATED EPISTEMIC SHARDS (PER-SHARD RLock · ZERO GLOBAL CONTENTION)</text>

    <!-- 4 shard boxes -->
    <g transform="translate(64, 354)">
      <rect width="248" height="122" rx="10" fill="#101c34" stroke="#6366f1" stroke-width="1.4"/>
      <text x="14" y="23" fill="#c7d2fe" font-size="12.5" font-weight="700">EpistemicShard 0</text>
      <rect x="12" y="34" width="224" height="24" rx="5" fill="#0a2520" stroke="#10b981" stroke-opacity="0.5"/>
      <text x="124" y="50" fill="#6ee7b7" font-size="10.5" text-anchor="middle">ATMSGraph (PosBool[X] bitmasks)</text>
      <rect x="12" y="64" width="224" height="24" rx="5" fill="#1c1435" stroke="#8b5cf6" stroke-opacity="0.5"/>
      <text x="124" y="80" fill="#c4b5fd" font-size="10.5" text-anchor="middle">EarlyCutoffCache (dep_mask LRU)</text>
      <rect x="12" y="94" width="224" height="22" rx="5" fill="#1f1d14" stroke="#f59e0b" stroke-opacity="0.5"/>
      <text x="124" y="109" fill="#fde68a" font-size="10" text-anchor="middle">PolicyEngine + shard_0.wal</text>
    </g>

    <g transform="translate(338, 354)">
      <rect width="248" height="122" rx="10" fill="#101c34" stroke="#6366f1" stroke-width="1.4"/>
      <text x="14" y="23" fill="#c7d2fe" font-size="12.5" font-weight="700">EpistemicShard 1</text>
      <rect x="12" y="34" width="224" height="24" rx="5" fill="#0a2520" stroke="#10b981" stroke-opacity="0.5"/>
      <text x="124" y="50" fill="#6ee7b7" font-size="10.5" text-anchor="middle">ATMSGraph (PosBool[X] bitmasks)</text>
      <rect x="12" y="64" width="224" height="24" rx="5" fill="#1c1435" stroke="#8b5cf6" stroke-opacity="0.5"/>
      <text x="124" y="80" fill="#c4b5fd" font-size="10.5" text-anchor="middle">EarlyCutoffCache (dep_mask LRU)</text>
      <rect x="12" y="94" width="224" height="22" rx="5" fill="#1f1d14" stroke="#f59e0b" stroke-opacity="0.5"/>
      <text x="124" y="109" fill="#fde68a" font-size="10" text-anchor="middle">PolicyEngine + shard_1.wal</text>
    </g>

    <g transform="translate(612, 354)">
      <rect width="248" height="122" rx="10" fill="#101c34" stroke="#6366f1" stroke-width="1.4"/>
      <text x="14" y="23" fill="#c7d2fe" font-size="12.5" font-weight="700">EpistemicShard 2</text>
      <rect x="12" y="34" width="224" height="24" rx="5" fill="#0a2520" stroke="#10b981" stroke-opacity="0.5"/>
      <text x="124" y="50" fill="#6ee7b7" font-size="10.5" text-anchor="middle">ATMSGraph (PosBool[X] bitmasks)</text>
      <rect x="12" y="64" width="224" height="24" rx="5" fill="#1c1435" stroke="#8b5cf6" stroke-opacity="0.5"/>
      <text x="124" y="80" fill="#c4b5fd" font-size="10.5" text-anchor="middle">EarlyCutoffCache (dep_mask LRU)</text>
      <rect x="12" y="94" width="224" height="22" rx="5" fill="#1f1d14" stroke="#f59e0b" stroke-opacity="0.5"/>
      <text x="124" y="109" fill="#fde68a" font-size="10" text-anchor="middle">PolicyEngine + shard_2.wal</text>
    </g>

    <g transform="translate(886, 354)">
      <rect width="250" height="122" rx="10" fill="#101c34" stroke="#6366f1" stroke-width="1.4"/>
      <text x="14" y="23" fill="#c7d2fe" font-size="12.5" font-weight="700">EpistemicShard N-1</text>
      <rect x="12" y="34" width="226" height="24" rx="5" fill="#0a2520" stroke="#10b981" stroke-opacity="0.5"/>
      <text x="125" y="50" fill="#6ee7b7" font-size="10.5" text-anchor="middle">ATMSGraph (PosBool[X] bitmasks)</text>
      <rect x="12" y="64" width="226" height="24" rx="5" fill="#1c1435" stroke="#8b5cf6" stroke-opacity="0.5"/>
      <text x="125" y="80" fill="#c4b5fd" font-size="10.5" text-anchor="middle">EarlyCutoffCache (dep_mask LRU)</text>
      <rect x="12" y="94" width="226" height="22" rx="5" fill="#1f1d14" stroke="#f59e0b" stroke-opacity="0.5"/>
      <text x="125" y="109" fill="#fde68a" font-size="10" text-anchor="middle">PolicyEngine + shard_N.wal</text>
    </g>

    <!-- Arrows L3 -> L4 -->
    <line x1="188" y1="492" x2="188" y2="526" stroke="#10b981" stroke-width="1.8" marker-end="url(#arrGreen)"/>
    <line x1="462" y1="492" x2="462" y2="526" stroke="#38bdf8" stroke-width="1.8" marker-end="url(#arrBlue)"/>
    <line x1="736" y1="492" x2="736" y2="526" stroke="#818cf8" stroke-width="1.8" marker-end="url(#arr)"/>
    <line x1="1010" y1="492" x2="1010" y2="526" stroke="#f59e0b" stroke-width="1.8" marker-end="url(#arr)"/>

    <!-- Layer 4: Core Subsystems -->
    <rect x="44" y="528" width="268" height="122" rx="12" fill="#0b201c" stroke="#10b981" stroke-opacity="0.7"/>
    <text x="64" y="553" fill="#34d399" font-size="12" font-weight="700">Minimal-Cut Replanner</text>
    <text x="64" y="575" fill="#cbd5e1" font-size="11.2">• Subscribes to ReplanCut events</text>
    <text x="64" y="594" fill="#cbd5e1" font-size="11.2">• Redundant witnesses keep IN</text>
    <text x="64" y="613" fill="#cbd5e1" font-size="11.2">• Recomputes only vanished plans</text>
    <text x="64" y="633" fill="#6ee7b7" font-size="10.5" font-weight="600">90% fewer steps · 0.0% stale</text>

    <rect x="330" y="528" width="268" height="122" rx="12" fill="#101d35" stroke="#38bdf8" stroke-opacity="0.7"/>
    <text x="350" y="553" fill="#7dd3fc" font-size="12" font-weight="700">IFC Gate &amp; Capabilities</text>
    <text x="350" y="575" fill="#cbd5e1" font-size="11.2">• WITNESS_CLEAR &amp; STRICT_ALL</text>
    <text x="350" y="594" fill="#cbd5e1" font-size="11.2">• Single-use HMAC-SHA256 caps</text>
    <text x="350" y="613" fill="#cbd5e1" font-size="11.2">• Audited single-use declass tokens</text>
    <text x="350" y="633" fill="#7dd3fc" font-size="10.5" font-weight="600">0.0% ASR · fails closed on budget</text>

    <rect x="616" y="528" width="268" height="122" rx="12" fill="#171430" stroke="#8b5cf6" stroke-opacity="0.7"/>
    <text x="636" y="553" fill="#c4b5fd" font-size="12" font-weight="700">Exact Fallback &amp; GC</text>
    <text x="636" y="575" fill="#cbd5e1" font-size="11.2">• Bounded-K antichain cap (K=32)</text>
    <text x="636" y="594" fill="#cbd5e1" font-size="11.2">• Cycle-safe AND-OR witness DFS</text>
    <text x="636" y="613" fill="#cbd5e1" font-size="11.2">• Min-heap bit-index recycling</text>
    <text x="636" y="633" fill="#c4b5fd" font-size="10.5" font-weight="600">32.9× faster @ d=10 · 90% GC</text>

    <rect x="902" y="528" width="254" height="122" rx="12" fill="#211a0e" stroke="#f59e0b" stroke-opacity="0.7"/>
    <text x="922" y="553" fill="#fcd34d" font-size="12" font-weight="700">Durable WAL &amp; Snapshots</text>
    <text x="922" y="575" fill="#cbd5e1" font-size="11.2">• [len][crc32][canonical JSON]</text>
    <text x="922" y="594" fill="#cbd5e1" font-size="11.2">• SHA-256 tamper-evident chain</text>
    <text x="922" y="613" fill="#cbd5e1" font-size="11.2">• Torn-tail recovery + os.replace</text>
    <text x="922" y="633" fill="#fcd34d" font-size="10.5" font-weight="600">86.8K ops/s · 3.98× vs sync</text>

    <text x="600" y="672" fill="#64748b" font-size="11" text-anchor="middle">Pure Python 3.9+ standard library · Zero external dependencies · Ready for free-threaded Python 3.13t / multi-process scaling</text>
  </g>
</svg>
"""


def formal_model_svg() -> str:
    return """<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="410" viewBox="0 0 1200 410">
  <rect width="1200" height="410" rx="16" fill="#070b18"/>
  <rect x="1" y="1" width="1198" height="408" rx="15" fill="none" stroke="#1e293b" stroke-width="1.5"/>
  <g font-family="-apple-system, BlinkMacSystemFont, Segoe UI, Helvetica, Arial, sans-serif">
    <text x="44" y="40" fill="#f8fafc" font-size="20" font-weight="800">Formal Foundations: Provenance Semiring × Security Lattice</text>
    <text x="44" y="60" fill="#94a3b8" font-size="12.5">Exact algebraic tracking replaces brittle prompt heuristics and flat last-hop memory tags</text>

    <!-- Card 1: PosBool[X] -->
    <rect x="44" y="84" width="356" height="290" rx="12" fill="#0f172a" stroke="#38bdf8" stroke-opacity="0.55"/>
    <text x="64" y="114" fill="#7dd3fc" font-size="14" font-weight="700">1. Bitmask Semiring PosBool[X]</text>
    <text x="64" y="138" fill="#cbd5e1" font-size="11.5">Each assumption aᵢ maps to bit 1 &lt;&lt; i:</text>
    <rect x="64" y="154" width="316" height="86" rx="8" fill="#081020" stroke="#1e293b"/>
    <g font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="11.5">
      <text x="78" y="178" fill="#6ee7b7">ZERO (0) = ()</text>
      <text x="230" y="178" fill="#64748b">false / empty</text>
      <text x="78" y="198" fill="#6ee7b7">ONE  (1) = (0,)</text>
      <text x="230" y="198" fill="#64748b">axiom</text>
      <text x="78" y="218" fill="#7dd3fc">a ⊕ b = min(a ∪ b)</text>
      <text x="230" y="218" fill="#64748b">OR / alt path</text>
      <text x="78" y="234" fill="#a5b4fc">a ⊗ b = min(x | y)</text>
      <text x="230" y="234" fill="#64748b">AND / join</text>
    </g>
    <text x="64" y="264" fill="#e2e8f0" font-size="11.8" font-weight="600">Subsumption &amp; Nogood Pruning</text>
    <text x="64" y="284" fill="#94a3b8" font-size="11.2">• If (m &amp; kept) == kept → drop m  (a + ab = a)</text>
    <text x="64" y="303" fill="#94a3b8" font-size="11.2">• If (m &amp; nogood) == nogood → prune world</text>
    <text x="64" y="322" fill="#94a3b8" font-size="11.2">• Live check: (m &amp; live_mask) == m  → O(1)!</text>
    <text x="64" y="352" fill="#34d399" font-size="11" font-weight="700">✓ Cycle-safe least fixpoint (no self-proof)</text>

    <!-- Card 2: Product Security Lattice -->
    <rect x="422" y="84" width="356" height="290" rx="12" fill="#0f172a" stroke="#a78bfa" stroke-opacity="0.55"/>
    <text x="442" y="114" fill="#c4b5fd" font-size="14" font-weight="700">2. Product Lattice (Integrity × Conf.)</text>
    <text x="442" y="138" fill="#cbd5e1" font-size="11.5">Along a conjunctive monomial m = ⊗ aᵢ:</text>
    <rect x="442" y="154" width="316" height="44" rx="8" fill="#081020" stroke="#1e293b"/>
    <text x="600" y="180" fill="#f8fafc" font-size="12" font-family="ui-monospace, Menlo, monospace" text-anchor="middle">I(m)=min I(aᵢ)   ·   C(m)=max C(aᵢ)</text>

    <text x="442" y="220" fill="#6ee7b7" font-size="11.5" font-weight="700">INTEGRITY (higher = more trustworthy)</text>
    <g font-size="10.2" font-weight="700">
      <rect x="442" y="228" width="60" height="26" rx="5" fill="#450a0a" stroke="#ef4444"/><text x="472" y="245" fill="#fecaca" text-anchor="middle">UNT(0)</text>
      <rect x="506" y="228" width="60" height="26" rx="5" fill="#3f2708" stroke="#f59e0b"/><text x="536" y="245" fill="#fde68a" text-anchor="middle">TOOL(1)</text>
      <rect x="570" y="228" width="60" height="26" rx="5" fill="#0c283f" stroke="#38bdf8"/><text x="600" y="245" fill="#bae6fd" text-anchor="middle">VER(2)</text>
      <rect x="634" y="228" width="60" height="26" rx="5" fill="#0a2e22" stroke="#10b981"/><text x="664" y="245" fill="#a7f3d0" text-anchor="middle">USR(3)</text>
      <rect x="698" y="228" width="60" height="26" rx="5" fill="#1e1b4b" stroke="#818cf8"/><text x="728" y="245" fill="#c7d2fe" text-anchor="middle">PRF(4)</text>
    </g>

    <text x="442" y="280" fill="#fca5a5" font-size="11.5" font-weight="700">CONFIDENTIALITY (higher = more restricted)</text>
    <g font-size="10.2" font-weight="700">
      <rect x="442" y="288" width="76" height="26" rx="5" fill="#0a2e22" stroke="#10b981"/><text x="480" y="305" fill="#a7f3d0" text-anchor="middle">PUBLIC(0)</text>
      <rect x="522" y="288" width="76" height="26" rx="5" fill="#0c283f" stroke="#38bdf8"/><text x="560" y="305" fill="#bae6fd" text-anchor="middle">INTERN(1)</text>
      <rect x="602" y="288" width="76" height="26" rx="5" fill="#3f2708" stroke="#f59e0b"/><text x="640" y="305" fill="#fde68a" text-anchor="middle">CONFID(2)</text>
      <rect x="682" y="288" width="76" height="26" rx="5" fill="#450a0a" stroke="#ef4444"/><text x="720" y="305" fill="#fecaca" text-anchor="middle">SECRET(3)</text>
    </g>
    <text x="442" y="352" fill="#c4b5fd" font-size="11" font-weight="700">✓ Weakest-link taint cannot wash out over hops</text>

    <!-- Card 3: Policy Modes -->
    <rect x="800" y="84" width="356" height="290" rx="12" fill="#0f172a" stroke="#34d399" stroke-opacity="0.55"/>
    <text x="820" y="114" fill="#6ee7b7" font-size="14" font-weight="700">3. Policy Gate Semantics</text>

    <rect x="820" y="132" width="316" height="92" rx="8" fill="#0b1f29" stroke="#38bdf8" stroke-opacity="0.6"/>
    <text x="836" y="154" fill="#7dd3fc" font-size="12" font-weight="700">WITNESS_CLEAR</text>
    <text x="836" y="174" fill="#cbd5e1" font-size="11">Allows iff ∃ live, consistent monomial m with</text>
    <text x="836" y="191" fill="#e2e8f0" font-size="11" font-family="ui-monospace, Menlo, monospace">I(m) ≥ I*  ∧  C(m) ≤ C*</text>
    <text x="836" y="210" fill="#94a3b8" font-size="10.2">Fastest cache (dep = w_mask); immune to fake alt paths</text>

    <rect x="820" y="236" width="316" height="96" rx="8" fill="#09231c" stroke="#34d399" stroke-opacity="0.6"/>
    <text x="836" y="258" fill="#34d399" font-size="12" font-weight="700">STRICT_ALL_PATHS</text>
    <text x="836" y="278" fill="#cbd5e1" font-size="11">Also checks NO active ancestor path touches</text>
    <text x="836" y="295" fill="#e2e8f0" font-size="11" font-family="ui-monospace, Menlo, monospace">C(a) &gt; C*   (else DENY_STRICT_TAINT)</text>
    <text x="836" y="314" fill="#94a3b8" font-size="10.2">Closes implicit-flow laundering; fails closed on budget</text>

    <text x="820" y="352" fill="#fcd34d" font-size="11" font-weight="700">✓ Enforced with single-use HMAC-SHA256 caps</text>
  </g>
</svg>
"""


def main() -> None:
    (OUT / "hero-banner.svg").write_text(hero_banner(), encoding="utf-8")
    (OUT / "architecture.svg").write_text(architecture_svg(), encoding="utf-8")
    (OUT / "formal-model.svg").write_text(formal_model_svg(), encoding="utf-8")
    print(f"Generated SVGs in {OUT}")


if __name__ == "__main__":
    main()
