#!/usr/bin/env python3
"""Generate static Imazen spec-plate SVG badges from docs/zen-crates.tsv.

Produces dark, light, and CSS-adaptive (prefers-color-scheme) SVGs for hosting
at https://www.imazen.io/badges/<crate>{,-dark,-light}.svg.

Usage:
  scripts/render-spec-badges.py --out DIR [--style c1|c2|b] [--crate NAME] [--tsv PATH]
"""
import argparse
import html
import json
from pathlib import Path

TIER_META = {
    1: ("TIER 1 · CORE", "#3730a3", "#c7d2fe", "#eef2ff", "#312e81", ("#6366f1", "#14b8a6", "#f59e0b")),
    2: ("TIER 2 · ACTIVE", "#0369a1", "#bae6fd", "#e0f2fe", "#0c4a6e", ("#0ea5e9", "#14b8a6", "#f59e0b")),
    3: ("TIER 3 · BEST-EFFORT", "#475569", "#cbd5e1", "#f1f5f9", "#334155", ("#64748b", "#94a3b8", "#f59e0b")),
    4: ("TIER 4 · RESEARCH", "#57534e", "#d6d3d1", "#f5f5f4", "#44403c", ("#78716c", "#a8a29e", "#57534e")),
}

LICENSE_META = {
    "agpl-commercial": ("AGPL-3.0 · COMMERCIAL PERMISSIVE ($1+)", "#fbbf24", "#92400e", "#fef3c7"),
    "mit-apache-opt-agpl": ("MIT/APACHE · OPT AGPL / COMM ($1+)", "#fbbf24", "#92400e", "#fef3c7"),
    "mit-apache": ("MIT OR APACHE-2.0", "#93c5fd", "#1d4ed8", "#eff6ff"),
    "apache": ("APACHE-2.0", "#93c5fd", "#1d4ed8", "#eff6ff"),
    "mit": ("MIT", "#93c5fd", "#1d4ed8", "#eff6ff"),
    "bsd": ("BSD-3-CLAUSE", "#93c5fd", "#1d4ed8", "#eff6ff"),
    "mpl": ("MPL-2.0", "#93c5fd", "#1d4ed8", "#eff6ff"),
    "agpl": ("AGPL-3.0", "#fca5a5", "#991b1b", "#fee2e2"),
}


def est_width(text: str, font_size: float, tracking: float = 0.25) -> float:
    """Conservative pixel width estimate for bold sans-serif uppercase labels."""
    return len(text) * (font_size * 0.64 + tracking)


def parse_registry(tsv_path: Path):
    rows = []
    for raw in tsv_path.read_text().splitlines():
        if not raw or raw.startswith("#"):
            continue
        cols = raw.split("\t")
        if len(cols) < 4:
            continue
        name, grp, repo, summary = cols[:4]
        tier = int(cols[4]) if len(cols) >= 5 and cols[4].isdigit() else 1
        api = cols[5].strip().lower() if len(cols) >= 6 else "evolving"
        lic = cols[6].strip().lower() if len(cols) >= 7 else "mit-apache"
        qa = [x.strip().lower() for x in cols[7].split(",") if x.strip()] if len(cols) >= 8 else []
        rows.append({
            "name": name,
            "group": grp,
            "repo": repo,
            "summary": summary,
            "tier": tier,
            "api": api,
            "license": lic,
            "qa": qa,
        })
    return rows


def build_segments(row):
    tier = row["tier"]
    tier_val, t_dark_bg, t_dark_lbl, t_light_bg, t_light_fg, stripes = TIER_META.get(tier, TIER_META[1])
    qa_set = set(row["qa"])

    # Safety cell
    safety_val = "100% SAFE RUST" if "safe" in qa_set else "PURE RUST"
    if "no_std" in qa_set and "safe" not in qa_set:
        safety_val = "NO_STD RUST"

    # API · SEMVER cell
    api_lbl = "API · SEMVER" if ("semver" in qa_set or row["api"] in ("settled", "evolving")) else "API"
    api_val = row["api"].upper()
    if row["api"] == "settled":
        api_dark_bg, api_dark_lbl = "#15803d", "#bbf7d0"
        api_light_bg, api_light_fg = "#dcfce7", "#166534"
    elif row["api"] == "evolving":
        api_dark_bg, api_dark_lbl = "#1e40af", "#bfdbfe"
        api_light_bg, api_light_fg = "#dbeafe", "#1e3a8a"
    else:
        api_dark_bg, api_dark_lbl = "#44403c", "#d6d3d1"
        api_light_bg, api_light_fg = "#e7e5e4", "#44403c"

    # QA & Targets cell
    qa_tokens = []
    if "fuzz" in qa_set:
        qa_tokens.append("FUZZED")
    if "no_std" in qa_set:
        qa_tokens.append("NO_STD")
    targets = [t.upper() for t in ("x86", "arm", "wasm") if t in qa_set]
    if targets:
        qa_tokens.append("/".join(targets))
    qa_val = " · ".join(qa_tokens) if qa_tokens else "TESTED"

    # License cell
    lic_val, lic_dark_val, lic_light_val, lic_light_bg = LICENSE_META.get(
        row["license"], (row["license"].upper(), "#93c5fd", "#1d4ed8", "#eff6ff")
    )

    segs = [
        {
            "lbl": "IMAZEN-SUPPORTED",
            "val": tier_val,
            "dark_bg": t_dark_bg,
            "dark_lbl": t_dark_lbl,
            "dark_val": "#ffffff",
            "light_bg": t_light_bg,
            "light_lbl": t_light_fg,
            "light_val": t_light_fg,
            "accent": stripes[0],
            "hatch": True,
        },
        {
            "lbl": "SAFETY",
            "val": safety_val,
            "dark_bg": "#0f766e" if "safe" in qa_set else "#334155",
            "dark_lbl": "#99f6e4" if "safe" in qa_set else "#cbd5e1",
            "dark_val": "#ffffff",
            "light_bg": "#ccfbf1" if "safe" in qa_set else "#e2e8f0",
            "light_lbl": "#115e59" if "safe" in qa_set else "#334155",
            "light_val": "#134e4a" if "safe" in qa_set else "#1e293b",
            "accent": "#14b8a6",
            "hatch": False,
        },
        {
            "lbl": api_lbl,
            "val": api_val,
            "dark_bg": api_dark_bg,
            "dark_lbl": api_dark_lbl,
            "dark_val": "#ffffff",
            "light_bg": api_light_bg,
            "light_lbl": api_light_fg,
            "light_val": api_light_fg,
            "accent": "#3b82f6",
            "hatch": row["api"] == "research",
        },
        {
            "lbl": "QA & TARGETS",
            "val": qa_val,
            "dark_bg": "#1e293b",
            "dark_lbl": "#94a3b8",
            "dark_val": "#f8fafc",
            "light_bg": "#f1f5f9",
            "light_lbl": "#475569",
            "light_val": "#0f172a",
            "accent": "#64748b",
            "hatch": False,
        },
        {
            "lbl": "LICENSE",
            "val": lic_val,
            "dark_bg": "#18181b" if "commercial" in row["license"] else "#0f172a",
            "dark_lbl": "#a1a1aa",
            "dark_val": lic_dark_val,
            "light_bg": lic_light_bg,
            "light_lbl": "#64748b",
            "light_val": lic_light_val,
            "accent": "#f59e0b" if "commercial" in row["license"] else "#3b82f6",
            "hatch": False,
        },
    ]

    for s in segs:
        w_lbl = est_width(s["lbl"], 8.3, 0.9)
        w_val = est_width(s["val"], 11.3, 0.25)
        s["w"] = int(max(w_lbl, w_val) + 34)
    return segs, stripes


def render_c1(row, theme: str = "dark") -> str:
    """Style C1: Two-track angled spec plate + Style D left diagonal racing stripes."""
    segs, stripes = build_segments(row)
    height, slant, gap, radius, stripe_w = 44, 12, 3, 5, 34
    total_w = stripe_w + sum(s["w"] for s in segs) + gap * (len(segs) - 1)
    title = f"{row['name']} — {segs[0]['lbl']} {segs[0]['val']} | {segs[1]['val']} | {segs[2]['lbl']} {segs[2]['val']} | {segs[4]['val']}"

    is_auto = theme == "auto"
    is_light = theme == "light"

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total_w} {height}" width="{total_w}" height="{height}" role="img">',
        f'  <title>{html.escape(title)}</title>',
    ]
    if is_auto:
        css = [
            "  <style>",
            f"    .chassis {{ fill: #0f172a; }}",
            f"    .outline {{ stroke: #334155; }}",
        ]
        for i, s in enumerate(segs):
            css.append(f"    .seg{i} {{ fill: {s['dark_bg']}; }} .lbl{i} {{ fill: {s['dark_lbl']}; }} .val{i} {{ fill: {s['dark_val']}; }}")
        css.append("    @media (prefers-color-scheme: light) {")
        css.append("      .chassis { fill: #f8fafc; }")
        css.append("      .outline { stroke: #cbd5e1; }")
        for i, s in enumerate(segs):
            css.append(f"      .seg{i} {{ fill: {s['light_bg']}; }} .lbl{i} {{ fill: {s['light_lbl']}; }} .val{i} {{ fill: {s['light_val']}; }}")
        css.append("    }")
        css.append("  </style>")
        parts.extend(css)

    parts.extend([
        '  <defs>',
        f'    <clipPath id="pclip"><rect x="0" y="0" width="{total_w}" height="{height}" rx="{radius}" ry="{radius}"/></clipPath>',
        '    <pattern id="pHatch" width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(35)">',
        '      <line x1="0" y1="0" x2="0" y2="7" stroke="#ffffff" stroke-opacity="0.10" stroke-width="2.2"/>',
        '    </pattern>',
        '  </defs>',
        '  <g clip-path="url(#pclip)" font-family="-apple-system,BlinkMacSystemFont,\'Segoe UI\',Helvetica,Arial,sans-serif">',
    ])

    chassis_attr = 'class="chassis"' if is_auto else f'fill="{"#f8fafc" if is_light else "#0f172a"}"'
    parts.append(f'    <rect x="0" y="0" width="{total_w}" height="{height}" {chassis_attr}/>')
    c1, c2, c3 = stripes
    parts.append(f'    <polygon points="0,0 14,0 2,{height} 0,{height}" fill="{c1}"/>')
    parts.append(f'    <polygon points="18,0 28,0 16,{height} 6,{height}" fill="{c2}"/>')
    parts.append(f'    <polygon points="32,0 40,0 28,{height} 20,{height}" fill="{c3}"/>')

    x = stripe_w
    for i, s in enumerate(segs):
        w = s["w"]
        lt = x + slant
        lb = x
        rt = total_w if i == len(segs) - 1 else (x + w + slant)
        rb = total_w if i == len(segs) - 1 else (x + w)
        pts = f"{lt},0 {rt},0 {rb},{height} {lb},{height}"
        bg_attr = f'class="seg{i}"' if is_auto else f'fill="{s["light_bg"] if is_light else s["dark_bg"]}"'
        lbl_attr = f'class="lbl{i}"' if is_auto else f'fill="{s["light_lbl"] if is_light else s["dark_lbl"]}"'
        val_attr = f'class="val{i}"' if is_auto else f'fill="{s["light_val"] if is_light else s["dark_val"]}"'
        parts.append(f'    <polygon points="{pts}" {bg_attr}/>')
        if s["hatch"] and not is_light:
            parts.append(f'    <polygon points="{pts}" fill="url(#pHatch)"/>')
        cx = (lt + lb + rt + rb) / 4.0
        parts.append(
            f'    <text x="{cx:.1f}" y="15.5" {lbl_attr} font-size="8.3" font-weight="700" '
            f'text-anchor="middle" letter-spacing="0.9">{html.escape(s["lbl"])}</text>'
        )
        parts.append(
            f'    <text x="{cx:.1f}" y="32.5" {val_attr} font-size="11.3" font-weight="700" '
            f'text-anchor="middle" letter-spacing="0.2">{html.escape(s["val"])}</text>'
        )
        x += w + gap

    outline_attr = 'class="outline"' if is_auto else f'stroke="{"#cbd5e1" if is_light else "#334155"}"'
    parts.append(f'    <rect x="0.5" y="0.5" width="{total_w - 1}" height="{height - 1}" rx="{radius - 0.5}" fill="none" {outline_attr} stroke-width="1"/>')
    parts.append('  </g>')
    parts.append('</svg>')
    return "\n".join(parts)


def render_c2(row, theme: str = "dark") -> str:
    """Style C2: Swiss monochrome dark/light chassis + colored top bars + left diagonal stripes."""
    segs, stripes = build_segments(row)
    height, slant, radius, stripe_w = 46, 12, 5, 38
    total_w = stripe_w + sum(s["w"] for s in segs)
    title = f"{row['name']} — {segs[0]['lbl']} {segs[0]['val']} | {segs[1]['val']} | {segs[2]['lbl']} {segs[2]['val']} | {segs[4]['val']}"

    is_auto = theme == "auto"
    is_light = theme == "light"

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total_w} {height}" width="{total_w}" height="{height}" role="img">',
        f'  <title>{html.escape(title)}</title>',
    ]
    if is_auto:
        parts.extend([
            "  <style>",
            "    .bg { fill: #111827; } .cap { fill: #1e1b4b; } .div { stroke: #374151; } .capdiv { stroke: #4f46e5; } .out { stroke: #334155; }",
            "    .lbl { fill: #94a3b8; } .lbl0 { fill: #a5b4fc; } .lbl1 { fill: #5eead4; } .lbl2 { fill: #93c5fd; }",
            "    .val { fill: #f8fafc; } .vlic { fill: #fde68a; }",
            "    @media (prefers-color-scheme: light) {",
            "      .bg { fill: #f8fafc; } .cap { fill: #eef2ff; } .div { stroke: #cbd5e1; } .capdiv { stroke: #818cf8; } .out { stroke: #cbd5e1; }",
            "      .lbl { fill: #475569; } .lbl0 { fill: #4338ca; } .lbl1 { fill: #0f766e; } .lbl2 { fill: #1d4ed8; }",
            "      .val { fill: #0f172a; } .vlic { fill: #92400e; }",
            "    }",
            "  </style>",
        ])

    parts.extend([
        '  <defs>',
        f'    <clipPath id="sclip"><rect x="0" y="0" width="{total_w}" height="{height}" rx="{radius}" ry="{radius}"/></clipPath>',
        '  </defs>',
        '  <g clip-path="url(#sclip)" font-family="-apple-system,BlinkMacSystemFont,\'Segoe UI\',Helvetica,Arial,sans-serif">',
    ])

    bg_attr = 'class="bg"' if is_auto else f'fill="{"#f8fafc" if is_light else "#111827"}"'
    cap_attr = 'class="cap"' if is_auto else f'fill="{"#eef2ff" if is_light else "#1e1b4b"}"'
    div_attr = 'class="div"' if is_auto else f'stroke="{"#cbd5e1" if is_light else "#374151"}"'
    capdiv_attr = 'class="capdiv"' if is_auto else f'stroke="{"#818cf8" if is_light else "#4f46e5"}"'
    out_attr = 'class="out"' if is_auto else f'stroke="{"#cbd5e1" if is_light else "#334155"}"'

    parts.append(f'    <rect x="0" y="0" width="{total_w}" height="{height}" {bg_attr}/>')
    c1, c2, c3 = stripes
    parts.append(f'    <polygon points="0,0 14,0 2,{height} 0,{height}" fill="{c1}"/>')
    parts.append(f'    <polygon points="18,0 28,0 16,{height} 6,{height}" fill="{c2}"/>')
    parts.append(f'    <polygon points="32,0 40,0 28,{height} 20,{height}" fill="{c3}"/>')

    x = stripe_w
    for i, s in enumerate(segs):
        w = s["w"]
        lt = x + slant
        lb = x
        rt = total_w if i == len(segs) - 1 else (x + w + slant)
        rb = total_w if i == len(segs) - 1 else (x + w)
        if i == len(segs) - 1:
            parts.append(f'    <polygon points="{lt},0 {rt},0 {rb},{height} {lb},{height}" {cap_attr}/>')
            parts.append(f'    <line x1="{lt}" y1="0" x2="{lb}" y2="{height}" {capdiv_attr} stroke-width="1.4"/>')
        elif i > 0:
            parts.append(f'    <line x1="{lt}" y1="4" x2="{lb}" y2="{height - 4}" {div_attr} stroke-width="1.2"/>')
        # Colored top accent strip
        parts.append(f'    <polygon points="{lt + 2},0 {rt - 2},0 {rt - 3},3 {lt + 1},3" fill="{s["accent"]}"/>')

        cx = (lt + lb + rt + rb) / 4.0
        if is_auto:
            lcls = f"lbl{i}" if i in (0, 1, 2) else "lbl"
            vcls = "vlic" if i == len(segs) - 1 else "val"
            lattr = f'class="{lcls}"'
            vattr = f'class="{vcls}"'
        else:
            if is_light:
                lc = {0: "#4338ca", 1: "#0f766e", 2: "#1d4ed8"}.get(i, "#475569")
                vc = s["light_val"] if i == len(segs) - 1 else "#0f172a"
            else:
                lc = {0: "#a5b4fc", 1: "#5eead4", 2: "#93c5fd"}.get(i, "#94a3b8")
                vc = s["dark_val"] if i == len(segs) - 1 else "#f8fafc"
            lattr = f'fill="{lc}"'
            vattr = f'fill="{vc}"'
        parts.append(
            f'    <text x="{cx:.1f}" y="16.5" {lattr} font-size="8.3" font-weight="700" '
            f'text-anchor="middle" letter-spacing="0.9">{html.escape(s["lbl"])}</text>'
        )
        parts.append(
            f'    <text x="{cx:.1f}" y="34" {vattr} font-size="11.3" font-weight="700" '
            f'text-anchor="middle" letter-spacing="0.2">{html.escape(s["val"])}</text>'
        )
        x += w

    parts.append(f'    <rect x="0.5" y="0.5" width="{total_w - 1}" height="{height - 1}" rx="{radius - 0.5}" fill="none" {out_attr} stroke-width="1"/>')
    parts.append('  </g>')
    parts.append('</svg>')
    return "\n".join(parts)


def main():
    here = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser(description="Generate Imazen static SVG spec plates from zen-crates.tsv")
    ap.add_argument("--tsv", type=Path, default=here.parent / "docs" / "zen-crates.tsv")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--style", choices=["c1", "c2"], default="c1")
    ap.add_argument("--crate", help="Render only one crate")
    args = ap.parse_args()

    rows = parse_registry(args.tsv)
    if args.crate:
        rows = [r for r in rows if r["name"] == args.crate]
        if not rows:
            raise SystemExit(f"crate not found in registry: {args.crate}")

    args.out.mkdir(parents=True, exist_ok=True)
    renderer = render_c1 if args.style == "c1" else render_c2
    manifest = {}
    for row in rows:
        name = row["name"]
        (args.out / f"{name}.svg").write_text(renderer(row, "auto"))
        (args.out / f"{name}-dark.svg").write_text(renderer(row, "dark"))
        (args.out / f"{name}-light.svg").write_text(renderer(row, "light"))
        manifest[name] = {
            "tier": row["tier"],
            "api": row["api"],
            "license": row["license"],
            "qa": row["qa"],
            "repo": row["repo"],
            "svg": f"{name}.svg",
            "svg_dark": f"{name}-dark.svg",
            "svg_light": f"{name}-light.svg",
        }
    (args.out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"rendered {len(rows)} crates ({len(rows) * 3} SVGs, style={args.style}) -> {args.out}")


if __name__ == "__main__":
    main()
