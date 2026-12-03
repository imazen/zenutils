#!/usr/bin/env python3
"""Generate static Imazen spec-plate SVG badges from docs/zen-crates.tsv.

Produces dark, light, and CSS-adaptive (prefers-color-scheme) SVGs for hosting
at https://www.imazen.io/badges/<crate>{,-dark,-light}.svg.

Usage:
  scripts/render-spec-badges.py --out DIR [--palette jade|peacock|malachite|viridian|lagoon|sapphire] [--crate NAME] [--tsv PATH]
"""
import argparse
import html
import json
from pathlib import Path

# Bold, sophisticated artistic palettes — all green-to-go on Imazen-Supported,
# uniform calm blue license shading (C1 zenjxl-decoder style), WCAG-AA+ contrast.
PALETTES = {
    "jade": {
        "name": "1. Mineral Jade & Deep Cerulean (Default)",
        "t1": ("#046c4e", "#a7f3d0", "#d1fae5", "#064e3b"),
        "t2": ("#0c4a6e", "#bae6fd", "#e0f2fe", "#0c4a6e"),
        "t3": ("#475569", "#cbd5e1", "#f1f5f9", "#334155"),
        "t4": ("#57534e", "#d6d3d1", "#f5f5f4", "#44403c"),
        "safety": ("#0c4a6e", "#bae6fd", "#e0f2fe", "#075985"),
        "api_evol": ("#1e3a8a", "#bfdbfe", "#dbeafe", "#1e3a8a"),
        "api_sett": ("#046c4e", "#a7f3d0", "#d1fae5", "#065f46"),
        "qa": ("#172033", "#94a3b8", "#f1f5f9", "#334155"),
        "rays_t1": ("#16a34a", "#0891b2", "#60a5fa"),
        "rays_t2": ("#0891b2", "#3b82f6", "#60a5fa"),
        "rays_t3": ("#64748b", "#94a3b8", "#60a5fa"),
        "rays_t4": ("#78716c", "#a8a29e", "#57534e"),
    },
    "peacock": {
        "name": "2. Jewel Peacock & Electric Cobalt",
        "t1": ("#059669", "#d1fae5", "#d1fae5", "#065f46"),
        "t2": ("#0284c7", "#e0f2fe", "#e0f2fe", "#075985"),
        "t3": ("#475569", "#cbd5e1", "#f1f5f9", "#334155"),
        "t4": ("#57534e", "#d6d3d1", "#f5f5f4", "#44403c"),
        "safety": ("#0284c7", "#e0f2fe", "#e0f2fe", "#0369a1"),
        "api_evol": ("#1d4ed8", "#dbeafe", "#dbeafe", "#1e40af"),
        "api_sett": ("#047857", "#d1fae5", "#d1fae5", "#065f46"),
        "qa": ("#1e293b", "#94a3b8", "#f1f5f9", "#334155"),
        "rays_t1": ("#34d399", "#22d3ee", "#60a5fa"),
        "rays_t2": ("#22d3ee", "#3b82f6", "#818cf8"),
        "rays_t3": ("#64748b", "#94a3b8", "#38bdf8"),
        "rays_t4": ("#78716c", "#a8a29e", "#57534e"),
    },
    "malachite": {
        "name": "3. Malachite & Royal Amethyst",
        "t1": ("#059669", "#d1fae5", "#d1fae5", "#065f46"),
        "t2": ("#0d9488", "#ccfbf1", "#ccfbf1", "#115e59"),
        "t3": ("#475569", "#cbd5e1", "#f1f5f9", "#334155"),
        "t4": ("#57534e", "#d6d3d1", "#f5f5f4", "#44403c"),
        "safety": ("#0d9488", "#ccfbf1", "#ccfbf1", "#0f766e"),
        "api_evol": ("#4f46e5", "#e0e7ff", "#e0e7ff", "#3730a3"),
        "api_sett": ("#047857", "#d1fae5", "#d1fae5", "#065f46"),
        "qa": ("#251a4a", "#c4b5fd", "#f3e8ff", "#4c1d95"),
        "rays_t1": ("#10b981", "#06b6d4", "#a78bfa"),
        "rays_t2": ("#14b8a6", "#6366f1", "#c084fc"),
        "rays_t3": ("#64748b", "#94a3b8", "#a78bfa"),
        "rays_t4": ("#78716c", "#a8a29e", "#57534e"),
    },
    "viridian": {
        "name": "4. Botanical Viridian & Ultramarine",
        "t1": ("#15803d", "#dcfce7", "#dcfce7", "#14532d"),
        "t2": ("#0369a1", "#e0f2fe", "#e0f2fe", "#0c4a6e"),
        "t3": ("#475569", "#cbd5e1", "#f1f5f9", "#334155"),
        "t4": ("#57534e", "#d6d3d1", "#f5f5f4", "#44403c"),
        "safety": ("#0369a1", "#e0f2fe", "#e0f2fe", "#0c4a6e"),
        "api_evol": ("#3730a3", "#e0e7ff", "#e0e7ff", "#312e81"),
        "api_sett": ("#15803d", "#dcfce7", "#dcfce7", "#14532d"),
        "qa": ("#172554", "#93c5fd", "#eff6ff", "#1e3a8a"),
        "rays_t1": ("#4ade80", "#38bdf8", "#818cf8"),
        "rays_t2": ("#38bdf8", "#6366f1", "#a5b4fc"),
        "rays_t3": ("#64748b", "#94a3b8", "#818cf8"),
        "rays_t4": ("#78716c", "#a8a29e", "#57534e"),
    },
    "lagoon": {
        "name": "5. Luminous Lagoon & Imperial Violet",
        "t1": ("#059669", "#d1fae5", "#d1fae5", "#065f46"),
        "t2": ("#0e7490", "#cffafe", "#cffafe", "#155e75"),
        "t3": ("#475569", "#cbd5e1", "#f1f5f9", "#334155"),
        "t4": ("#57534e", "#d6d3d1", "#f5f5f4", "#44403c"),
        "safety": ("#0e7490", "#cffafe", "#cffafe", "#155e75"),
        "api_evol": ("#6d28d9", "#ede9fe", "#ede9fe", "#5b21b6"),
        "api_sett": ("#047857", "#d1fae5", "#d1fae5", "#065f46"),
        "qa": ("#1e1b4b", "#a5b4fc", "#eef2ff", "#312e81"),
        "rays_t1": ("#34d399", "#2dd4bf", "#c084fc"),
        "rays_t2": ("#2dd4bf", "#818cf8", "#c084fc"),
        "rays_t3": ("#64748b", "#94a3b8", "#c084fc"),
        "rays_t4": ("#78716c", "#a8a29e", "#57534e"),
    },
    "sapphire": {
        "name": "6. Alpine Emerald & Bright Sapphire",
        "t1": ("#047857", "#d1fae5", "#d1fae5", "#064e3b"),
        "t2": ("#0284c7", "#e0f2fe", "#e0f2fe", "#075985"),
        "t3": ("#475569", "#cbd5e1", "#f1f5f9", "#334155"),
        "t4": ("#57534e", "#d6d3d1", "#f5f5f4", "#44403c"),
        "safety": ("#0077b6", "#caf0f8", "#e0f2fe", "#023e8a"),
        "api_evol": ("#2563eb", "#dbeafe", "#dbeafe", "#1d4ed8"),
        "api_sett": ("#059669", "#d1fae5", "#d1fae5", "#065f46"),
        "qa": ("#0f2942", "#90e0ef", "#f0f9ff", "#0c4a6e"),
        "rays_t1": ("#22c55e", "#00b4d8", "#60a5fa"),
        "rays_t2": ("#00b4d8", "#3b82f6", "#93c5fd"),
        "rays_t3": ("#64748b", "#94a3b8", "#60a5fa"),
        "rays_t4": ("#78716c", "#a8a29e", "#57534e"),
    },
}

TIER_LABELS = {
    1: "TIER 1 · CORE",
    2: "TIER 2 · ACTIVE",
    3: "TIER 3 · BEST-EFFORT",
    4: "TIER 4 · RESEARCH",
}

LICENSE_LABELS = {
    "agpl-commercial": "COMMERCIAL-PERMISSIVE ($1+) OR AGPL-3.0",
    "mit-apache-opt-agpl": "MIT/APACHE · OPT COMMERCIAL-PERMISSIVE ($1+) OR AGPL-3.0",
    "mit-apache": "MIT OR APACHE-2.0",
    "apache": "APACHE-2.0",
    "mit": "MIT",
    "bsd": "BSD-3-CLAUSE",
    "mpl": "MPL-2.0",
    "agpl": "AGPL-3.0",
}


def est_width(text: str, font_size: float, tracking: float = 0.25) -> float:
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


def ray_polygon(vx: float, vy: float, x_bot_l: float, x_bot_r: float, height: float) -> str:
    """Compute a crisp diverging light-ray trapezoid radiating from virtual vertex (vx, vy) below y=height."""
    scale = vy / (vy - height)
    x_top_l = vx + (x_bot_l - vx) * scale
    x_top_r = vx + (x_bot_r - vx) * scale
    return f"{x_top_l:.1f},0 {x_top_r:.1f},0 {x_bot_r:.1f},{height} {x_bot_l:.1f},{height}"


def build_segments(row, palette_key: str):
    pal = PALETTES[palette_key]
    tier = row["tier"]
    tier_val = TIER_LABELS.get(tier, TIER_LABELS[1])
    t_dark_bg, t_dark_lbl, t_light_bg, t_light_fg = pal[f"t{tier}"]
    rays = pal[f"rays_t{tier}"]
    qa_set = set(row["qa"])

    if "safe" in qa_set and "no_std" in qa_set:
        safety_val = "100% SAFE RUST · NO_STD"
    elif "safe" in qa_set:
        safety_val = "100% SAFE RUST"
    elif "no_std" in qa_set:
        safety_val = "NO_STD RUST"
    else:
        safety_val = "PURE RUST"

    s_dark_bg, s_dark_lbl, s_light_bg, s_light_fg = pal["safety"]
    if "safe" not in qa_set:
        s_dark_bg, s_dark_lbl, s_light_bg, s_light_fg = "#334155", "#cbd5e1", "#e2e8f0", "#334155"

    api_lbl = "API · SEMVER" if ("semver" in qa_set or row["api"] in ("settled", "evolving")) else "API"
    api_val = row["api"].upper()
    if row["api"] == "settled":
        a_dark_bg, a_dark_lbl, a_light_bg, a_light_fg = pal["api_sett"]
    elif row["api"] == "evolving":
        a_dark_bg, a_dark_lbl, a_light_bg, a_light_fg = pal["api_evol"]
    else:
        a_dark_bg, a_dark_lbl, a_light_bg, a_light_fg = "#44403c", "#d6d3d1", "#e7e5e4", "#44403c"

    # OS & Targets cell (fuzzing moves to a dedicated standard badge button)
    explicit_os = [o for o in ("linux", "mac", "win") if o in qa_set]
    if explicit_os:
        os_names = {"linux": "LINUX", "mac": "MAC", "win": "WIN"}
        os_part = "/".join(os_names[o] for o in explicit_os)
    elif "x86" in qa_set or "arm" in qa_set:
        os_part = "LINUX/MAC/WIN"
    else:
        os_part = ""
    targets = [t.upper() for t in ("x86", "arm", "wasm") if t in qa_set]
    tgt_part = "/".join(targets)
    if os_part and tgt_part:
        qa_val = f"{os_part} · {tgt_part}"
    else:
        qa_val = os_part or tgt_part or "CROSS-PLATFORM"
    q_dark_bg, q_dark_lbl, q_light_bg, q_light_fg = pal["qa"]

    lic_val = LICENSE_LABELS.get(row["license"], row["license"].upper())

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
            "hatch": True,
        },
        {
            "lbl": "SAFETY",
            "val": safety_val,
            "dark_bg": s_dark_bg,
            "dark_lbl": s_dark_lbl,
            "dark_val": "#ffffff",
            "light_bg": s_light_bg,
            "light_lbl": s_light_fg,
            "light_val": s_light_fg,
            "hatch": False,
        },
        {
            "lbl": api_lbl,
            "val": api_val,
            "dark_bg": a_dark_bg,
            "dark_lbl": a_dark_lbl,
            "dark_val": "#ffffff",
            "light_bg": a_light_bg,
            "light_lbl": a_light_fg,
            "light_val": a_light_fg,
            "hatch": row["api"] == "research",
        },
        {
            "lbl": "OS & TARGETS",
            "val": qa_val,
            "dark_bg": q_dark_bg,
            "dark_lbl": q_dark_lbl,
            "dark_val": "#f8fafc",
            "light_bg": q_light_bg,
            "light_lbl": q_light_fg,
            "light_val": "#0f172a",
            "hatch": False,
        },
        {
            "lbl": "LICENSE",
            "val": lic_val,
            "dark_bg": "#0f172a",
            "dark_lbl": "#94a3b8",
            "dark_val": "#93c5fd",
            "light_bg": "#eff6ff",
            "light_lbl": "#64748b",
            "light_val": "#1d4ed8",
            "hatch": False,
        },
    ]

    for s in segs:
        w_lbl = est_width(s["lbl"], 8.3, 0.9)
        w_val = est_width(s["val"], 11.3, 0.25)
        s["w"] = int(max(w_lbl, w_val) + 36)
    return segs, rays


def render_c1(row, theme: str = "dark", palette_key: str = "viridian") -> str:
    """Style C1 with thinner, wider-angle diverging left rays, green-to-go tiers, uniform blue license shading."""
    segs, rays = build_segments(row, palette_key)
    height, slant, gap, radius = 44, 15, 3, 5

    # Closer virtual vertex (-8, 88) creates dramatic angular fan & wider spread from bottom to top:
    # scale = 88 / (88 - 44) = 2.0 (x_top = vx + 2*(x_bot - vx))
    # Ray 1 (steep):   bot [1.0..3.0]   -> top [10.0..14.0]  (dx = +9..+11)
    # Ray 2 (mid):     bot [6.2..8.3]   -> top [20.4..24.6]  (dx = +14.2..+16.3)
    # Ray 3 (swept):   bot [11.8..14.0] -> top [31.6..36.0]  (dx = +19.8..+22.0)
    # First segment starts right after Ray 3 with matching crisp angle: lb=18, lt=18+22=40!
    vx, vy = -8.0, 88.0
    stripe_w = 19
    first_slant = 22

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
            "    .chassis { fill: #0b1320; }",
            "    .outline { stroke: #334155; }",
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
        '      <line x1="0" y1="0" x2="0" y2="7" stroke="#ffffff" stroke-opacity="0.09" stroke-width="2.2"/>',
        '    </pattern>',
        '  </defs>',
        '  <g clip-path="url(#pclip)" font-family="-apple-system,BlinkMacSystemFont,\'Segoe UI\',Helvetica,Arial,sans-serif">',
    ])

    chassis_attr = 'class="chassis"' if is_auto else f'fill="{"#f8fafc" if is_light else "#0b1320"}"'
    parts.append(f'    <rect x="0" y="0" width="{total_w}" height="{height}" {chassis_attr}/>')

    # Three thin, boldly diverging rays radiating upward from (-8, 88)
    r1, r2, r3 = rays
    parts.append(f'    <polygon points="{ray_polygon(vx, vy, 1.0, 3.0, height)}" fill="{r1}"/>')
    parts.append(f'    <polygon points="{ray_polygon(vx, vy, 6.2, 8.3, height)}" fill="{r2}"/>')
    parts.append(f'    <polygon points="{ray_polygon(vx, vy, 11.8, 14.0, height)}" fill="{r3}"/>')

    x = stripe_w
    for i, s in enumerate(segs):
        w = s["w"]
        lt = x + (first_slant if i == 0 else slant)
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

    if not is_light:
        parts.append(f'    <line x1="0" y1="0.75" x2="{total_w}" y2="0.75" stroke="#ffffff" stroke-opacity="0.14" stroke-width="1.5"/>')
    outline_attr = 'class="outline"' if is_auto else f'stroke="{"#cbd5e1" if is_light else "#334155"}"'
    parts.append(f'    <rect x="0.5" y="0.5" width="{total_w - 1}" height="{height - 1}" rx="{radius - 0.5}" fill="none" {outline_attr} stroke-width="1"/>')
    parts.append('  </g>')
    parts.append('</svg>')
    return "\n".join(parts)


def main():
    here = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser(description="Generate Imazen static SVG spec plates from zen-crates.tsv")
    ap.add_argument("--tsv", type=Path, default=here.parent / "docs" / "zen-crates.tsv")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--palette", choices=list(PALETTES.keys()), default="viridian")
    ap.add_argument("--crate", help="Render only one crate")
    args = ap.parse_args()

    rows = parse_registry(args.tsv)
    if args.crate:
        rows = [r for r in rows if r["name"] == args.crate]
        if not rows:
            raise SystemExit(f"crate not found in registry: {args.crate}")

    args.out.mkdir(parents=True, exist_ok=True)
    manifest = {}
    for row in rows:
        name = row["name"]
        (args.out / f"{name}.svg").write_text(render_c1(row, "auto", args.palette))
        (args.out / f"{name}-dark.svg").write_text(render_c1(row, "dark", args.palette))
        (args.out / f"{name}-light.svg").write_text(render_c1(row, "light", args.palette))
        manifest[name] = {
            "tier": row["tier"],
            "api": row["api"],
            "license": row["license"],
            "qa": row["qa"],
            "repo": row["repo"],
            "palette": args.palette,
            "svg": f"{name}.svg",
            "svg_dark": f"{name}-dark.svg",
            "svg_light": f"{name}-light.svg",
        }
    (args.out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"rendered {len(rows)} crates ({len(rows) * 3} SVGs, palette={args.palette}) -> {args.out}")


if __name__ == "__main__":
    main()
