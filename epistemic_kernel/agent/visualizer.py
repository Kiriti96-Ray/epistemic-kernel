"""Self-contained ASCII, Graphviz DOT, and SVG generators for DAGs & benchmark charts."""

from __future__ import annotations

import html
from typing import Dict, List, Sequence, Tuple


def render_ascii(graph_export: Dict[str, object]) -> str:
    """Render a compact terminal summary of the provenance DAG."""
    lines = [
        f"Epistemic DAG (epoch={graph_export['epoch']}, nodes={graph_export['node_count']}, "
        f"edges={graph_export['edge_count']}, nogoods={graph_export['nogood_count']})"
    ]
    for node in graph_export["nodes"]:  # type: ignore[union-attr]
        status = "IN " if node["live"] else "OUT"
        trunc = " [TRUNC]" if node["truncated"] else ""
        lines.append(f"  [{status}] ({node['kind']:<10}) {node['key']}  m={node['monomials']}{trunc}")
    for edge in graph_export["edges"]:  # type: ignore[union-attr]
        rule = f" [{edge['rule']}]" if edge["rule"] else ""
        lines.append(f"    {edge['from']} --> {edge['to']}{rule}")
    return "\n".join(lines)


def render_dot(graph_export: Dict[str, object]) -> str:
    """Render Graphviz DOT format colored by live status and node kind."""
    lines = ["digraph EpistemicDAG {", "  rankdir=LR;", '  node [shape=box, style="rounded,filled", fontname="Helvetica"];']
    for node in graph_export["nodes"]:  # type: ignore[union-attr]
        fill = "#d1fae5" if node["live"] else "#fee2e2"
        if node["kind"] == "plan":
            fill = "#dbeafe" if node["live"] else "#fecaca"
        label = str(node["key"]).replace('"', '\\"')
        lines.append(f'  "{label}" [fillcolor="{fill}", label="{label}\\n({node["kind"]})"];')
    for edge in graph_export["edges"]:  # type: ignore[union-attr]
        src = str(edge["from"]).replace('"', '\\"')
        dst = str(edge["to"]).replace('"', '\\"')
        lines.append(f'  "{src}" -> "{dst}";')
    lines.append("}")
    return "\n".join(lines)


def render_grouped_bar_svg(
    title: str,
    subtitle: str,
    categories: Sequence[str],
    series: Sequence[Tuple[str, Sequence[float], str]],
    *,
    y_label: str = "",
    value_fmt: str = "{:.1f}",
    width: int = 760,
    height: int = 380,
) -> str:
    """Render a crisp, publication-grade grouped bar chart in pure SVG."""
    margin_l, margin_r, margin_t, margin_b = 72, 28, 76, 72
    plot_w = width - margin_l - margin_r
    plot_h = height - margin_t - margin_b

    max_val = max((v for _, vals, _ in series for v in vals), default=1.0)
    max_val = max(max_val * 1.15, 1e-6)

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" style="font-family: -apple-system, BlinkMacSystemFont, Segoe UI, Helvetica, Arial, sans-serif; background:#0f172a; border-radius:12px;">',
        f'<text x="{margin_l}" y="30" fill="#f8fafc" font-size="16" font-weight="700">{html.escape(title)}</text>',
        f'<text x="{margin_l}" y="49" fill="#94a3b8" font-size="12">{html.escape(subtitle)}</text>',
    ]

    # Gridlines & Y ticks
    ticks = 5
    for i in range(ticks + 1):
        val = max_val * (i / ticks)
        y = margin_t + plot_h - (val / max_val) * plot_h
        parts.append(f'<line x1="{margin_l}" y1="{y:.1f}" x2="{width - margin_r}" y2="{y:.1f}" stroke="#1e293b" stroke-width="1"/>')
        parts.append(f'<text x="{margin_l - 10}" y="{y + 4:.1f}" fill="#94a3b8" font-size="11" text-anchor="end">{value_fmt.format(val)}</text>')

    if y_label:
        parts.append(
            f'<text x="20" y="{margin_t + plot_h / 2:.1f}" fill="#94a3b8" font-size="11" text-anchor="middle" transform="rotate(-90 20 {margin_t + plot_h / 2:.1f})">{html.escape(y_label)}</text>'
        )

    n_cat = max(1, len(categories))
    n_ser = max(1, len(series))
    group_w = plot_w / n_cat
    inner_w = group_w * 0.72
    bar_w = inner_w / n_ser

    for ci, cat in enumerate(categories):
        gx = margin_l + ci * group_w + (group_w - inner_w) / 2
        for si, (_, vals, color) in enumerate(series):
            val = vals[ci]
            bh = max(1.0, (val / max_val) * plot_h) if val > 0 else 0.0
            bx = gx + si * bar_w + 1
            by = margin_t + plot_h - bh
            parts.append(
                f'<rect x="{bx:.1f}" y="{by:.1f}" width="{max(2.0, bar_w - 2):.1f}" height="{bh:.1f}" rx="3" fill="{color}"/>'
            )
            parts.append(
                f'<text x="{bx + (bar_w - 2) / 2:.1f}" y="{by - 5:.1f}" fill="#e2e8f0" font-size="10" text-anchor="middle">{value_fmt.format(val)}</text>'
            )
        cx = margin_l + ci * group_w + group_w / 2
        parts.append(
            f'<text x="{cx:.1f}" y="{margin_t + plot_h + 22}" fill="#cbd5e1" font-size="11" text-anchor="middle">{html.escape(cat)}</text>'
        )

    # Legend
    lx = margin_l
    ly = height - 22
    for name, _, color in series:
        parts.append(f'<rect x="{lx}" y="{ly - 9}" width="11" height="11" rx="2" fill="{color}"/>')
        parts.append(f'<text x="{lx + 16}" y="{ly}" fill="#cbd5e1" font-size="11">{html.escape(name)}</text>')
        lx += 24 + len(name) * 6.8

    parts.append("</svg>")
    return "\n".join(parts)


def render_line_svg(
    title: str,
    subtitle: str,
    x_labels: Sequence[str],
    series: Sequence[Tuple[str, Sequence[float], str]],
    *,
    y_label: str = "",
    value_fmt: str = "{:.0f}",
    width: int = 760,
    height: int = 360,
) -> str:
    """Render a crisp multi-series SVG line chart."""
    margin_l, margin_r, margin_t, margin_b = 76, 30, 74, 72
    plot_w = width - margin_l - margin_r
    plot_h = height - margin_t - margin_b
    max_val = max((v for _, vals, _ in series for v in vals), default=1.0)
    max_val = max(max_val * 1.15, 1e-6)

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" style="font-family: -apple-system, BlinkMacSystemFont, Segoe UI, Helvetica, Arial, sans-serif; background:#0f172a; border-radius:12px;">',
        f'<text x="{margin_l}" y="30" fill="#f8fafc" font-size="16" font-weight="700">{html.escape(title)}</text>',
        f'<text x="{margin_l}" y="49" fill="#94a3b8" font-size="12">{html.escape(subtitle)}</text>',
    ]
    for i in range(6):
        val = max_val * (i / 5)
        y = margin_t + plot_h - (val / max_val) * plot_h
        parts.append(f'<line x1="{margin_l}" y1="{y:.1f}" x2="{width - margin_r}" y2="{y:.1f}" stroke="#1e293b" stroke-width="1"/>')
        parts.append(f'<text x="{margin_l - 10}" y="{y + 4:.1f}" fill="#94a3b8" font-size="11" text-anchor="end">{value_fmt.format(val)}</text>')

    if y_label:
        parts.append(
            f'<text x="20" y="{margin_t + plot_h / 2:.1f}" fill="#94a3b8" font-size="11" text-anchor="middle" transform="rotate(-90 20 {margin_t + plot_h / 2:.1f})">{html.escape(y_label)}</text>'
        )

    n = max(1, len(x_labels))
    xs = [margin_l + (plot_w * i / max(1, n - 1)) if n > 1 else margin_l + plot_w / 2 for i in range(n)]
    for i, xl in enumerate(x_labels):
        parts.append(f'<text x="{xs[i]:.1f}" y="{margin_t + plot_h + 22}" fill="#cbd5e1" font-size="11" text-anchor="middle">{html.escape(xl)}</text>')

    for _, vals, color in series:
        pts = [
            f"{xs[i]:.1f},{margin_t + plot_h - (vals[i] / max_val) * plot_h:.1f}"
            for i in range(len(vals))
        ]
        parts.append(f'<polyline fill="none" stroke="{color}" stroke-width="2.5" points="{" ".join(pts)}"/>')
        for i, v in enumerate(vals):
            py = margin_t + plot_h - (v / max_val) * plot_h
            parts.append(f'<circle cx="{xs[i]:.1f}" cy="{py:.1f}" r="4" fill="{color}"/>')

    lx = margin_l
    ly = height - 22
    for name, _, color in series:
        parts.append(f'<rect x="{lx}" y="{ly - 9}" width="11" height="11" rx="2" fill="{color}"/>')
        parts.append(f'<text x="{lx + 16}" y="{ly}" fill="#cbd5e1" font-size="11">{html.escape(name)}</text>')
        lx += 24 + len(name) * 6.8

    parts.append("</svg>")
    return "\n".join(parts)
