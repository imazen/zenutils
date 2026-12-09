#!/usr/bin/env python3
"""Generate static, width-adaptive Imazen spec-plate SVG badges from docs/zen-crates.tsv.

Produces dark, light, and CSS-adaptive (prefers-color-scheme) SVGs for hosting
at https://www.imazen.io/badges/<crate>{,-dark,-light}.svg.

Two responsive layouts inside every SVG (@media max-width: 540px):
  - Wide (> 540px):
      IMAZEN SUPPORT | UNSAFE FORBIDDEN (100% SAFE RUST) | SEMVER API | LINUX/MAC/WIN (X86/ARM/WASM) | LICENSE (COMMERCIAL-PERMISSIVE ($1+) OR AGPL-3.0)
  - Compact (<= 540px, nested <svg> with tighter padding & larger fonts):
      Same first 4 columns with larger text + tighter padding, and for dual-licensed crates:
      CHOOSE BETWEEN AGPL-3.0 AND / COMMERCIAL-PERMISSIVE ($1+)

Usage:
  scripts/render-spec-badges.py --out DIR [--palette viridian|jade] [--crate NAME] [--tsv PATH]
"""
import argparse
import html
import json
from pathlib import Path

PALETTES = {
    "viridian": {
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
    "jade": {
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
}

TIER_LABELS = {
    1: "TIER 1 · CORE",
    2: "TIER 2 · ACTIVE",
    3: "TIER 3 · BEST-EFFORT",
    4: "TIER 4 · RESEARCH",
}

LICENSE_SPECS = {
    "agpl-commercial": (
        "LICENSE",
        "COMMERCIAL-PERMISSIVE ($1+) OR AGPL-3.0",
        "CHOOSE BETWEEN AGPL-3.0 AND",
        "COMMERCIAL-PERMISSIVE ($1+)",
    ),
    "mit-apache-opt-agpl": (
        "LICENSE",
        "MIT/APACHE · OPT COMMERCIAL ($1+) / AGPL",
        "MIT/APACHE · OPT AGPL-3.0 OR",
        "COMMERCIAL-PERMISSIVE ($1+)",
    ),
    "mit-apache": ("LICENSE", "MIT/APACHE-2.0", "LICENSE", "MIT/APACHE-2.0"),
    "apache": ("LICENSE", "APACHE-2.0", "LICENSE", "APACHE-2.0"),
    "mit": ("LICENSE", "MIT", "LICENSE", "MIT"),
    "bsd": ("LICENSE", "BSD-3-CLAUSE", "LICENSE", "BSD-3-CLAUSE"),
    "mpl": ("LICENSE", "MPL-2.0", "LICENSE", "MPL-2.0"),
    "agpl": ("LICENSE", "AGPL-3.0", "LICENSE", "AGPL-3.0"),
}


def est_width(text: str, font_size: float, tracking: float) -> float:
    return len(text) * (font_size * 0.675 + tracking)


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
    scale = vy / (vy - height)
    x_top_l = vx + (x_bot_l - vx) * scale
    x_top_r = vx + (x_bot_r - vx) * scale
    return f"{x_top_l:.1f},0 {x_top_r:.1f},0 {x_bot_r:.1f},{height} {x_bot_l:.1f},{height}"


def safety_label(qa_set):
    """(label, value, is_safe) for the SAFETY box, or None to omit it.

    Driven by qa flags describing the crate's DEFAULT build:
      forbid  -> #![forbid(unsafe_code)] unconditionally (no feature lifts it)
      safe    -> forbid(unsafe_code) in the default build; opt-in features may lift it
    Only when neither applies, the first matching of:
      c       -> default build compiles or links C/C++
      asm     -> default build assembles hand-written assembly
      unsafe  -> the crate's own default-build code contains unsafe
      (none)  -> no unsafe used, but not compiler-enforced
    nonrust   -> not a Rust crate (corpora, Python, JS): no SAFETY box.
    """
    if "nonrust" in qa_set:
        return None
    if "forbid" in qa_set:
        return ("UNSAFE FORBIDDEN", "100% SAFE RUST", True)
    if "safe" in qa_set:
        return ("DEFAULT SAFETY", "100% SAFE RUST", True)
    if "c" in qa_set:
        return ("SAFETY", "RUST + C(++)", False)
    if "asm" in qa_set:
        return ("SAFETY", "RUST + ASM", False)
    if "unsafe" in qa_set:
        return ("SAFETY", "MIXED-SAFETY RUST", False)
    return ("SAFETY", "UNCHECKED RUST", False)


def build_base_segments(row, palette_key: str):
    pal = PALETTES[palette_key]
    tier = row["tier"]
    tier_val = TIER_LABELS.get(tier, TIER_LABELS[1])
    t_dark_bg, t_dark_lbl, t_light_bg, t_light_fg = pal[f"t{tier}"]
    rays = pal[f"rays_t{tier}"]
    qa_set = set(row["qa"])

    safety = safety_label(qa_set)
    if safety:
        safety_lbl, safety_val, safety_ok = safety
        s_dark_bg, s_dark_lbl, s_light_bg, s_light_fg = pal["safety"]
        if not safety_ok:
            s_dark_bg, s_dark_lbl, s_light_bg, s_light_fg = "#334155", "#cbd5e1", "#e2e8f0", "#334155"

    api_val = row["api"].upper()
    if row["api"] == "settled":
        a_dark_bg, a_dark_lbl, a_light_bg, a_light_fg = pal["api_sett"]
    elif row["api"] == "evolving":
        a_dark_bg, a_dark_lbl, a_light_bg, a_light_fg = pal["api_evol"]
    else:
        a_dark_bg, a_dark_lbl, a_light_bg, a_light_fg = "#44403c", "#d6d3d1", "#e7e5e4", "#44403c"

    explicit_os = [o for o in ("linux", "mac", "win") if o in qa_set]
    if explicit_os:
        os_map = {"linux": "LINUX", "mac": "MAC", "win": "WIN"}
        os_lbl = "/".join(os_map[o] for o in explicit_os)
    else:
        os_lbl = "LINUX/MAC/WIN"

    targets = [t.upper() for t in ("x86", "arm", "wasm") if t in qa_set]
    tgt_val = "/".join(targets) if targets else "ALL ARCHS"
    if explicit_os == ["win"] and targets == ["ARM"]:
        os_lbl = "WINDOWS"
        tgt_val = "ARM64"
    q_dark_bg, q_dark_lbl, q_light_bg, q_light_fg = pal["qa"]

    wl, wv, nl, nv = LICENSE_SPECS.get(
        row["license"], ("LICENSE", row["license"].upper(), "LICENSE", row["license"].upper())
    )

    segs = [
        {
            "w_lbl": "IMAZEN SUPPORT", "w_val": tier_val,
            "n_lbl": "IMAZEN SUPPORT", "n_val": tier_val,
            "dark_bg": t_dark_bg, "dark_lbl": t_dark_lbl, "dark_val": "#ffffff",
            "light_bg": t_light_bg, "light_lbl": t_light_fg, "light_val": t_light_fg,
            "hatch": True,
        },
        {
            "w_lbl": "SEMVER API", "w_val": api_val,
            "n_lbl": "SEMVER API", "n_val": api_val,
            "dark_bg": a_dark_bg, "dark_lbl": a_dark_lbl, "dark_val": "#ffffff",
            "light_bg": a_light_bg, "light_lbl": a_light_fg, "light_val": a_light_fg,
            "hatch": row["api"] == "research",
        },
        {
            "w_lbl": os_lbl, "w_val": tgt_val,
            "n_lbl": os_lbl, "n_val": tgt_val,
            "dark_bg": q_dark_bg, "dark_lbl": q_dark_lbl, "dark_val": "#f8fafc",
            "light_bg": q_light_bg, "light_lbl": q_light_fg, "light_val": "#0f172a",
            "hatch": False,
        },
        {
            "w_lbl": wl, "w_val": wv,
            "n_lbl": nl, "n_val": nv,
            "dark_bg": "#0f172a", "dark_lbl": "#94a3b8", "dark_val": "#93c5fd",
            "light_bg": "#eff6ff", "light_lbl": "#64748b", "light_val": "#1d4ed8",
            "hatch": False,
        },
    ]
    if safety:
        segs.insert(1, {
            "role": "safety",
            "w_lbl": safety_lbl, "w_val": safety_val,
            "n_lbl": safety_lbl, "n_val": safety_val,
            "dark_bg": s_dark_bg, "dark_lbl": s_dark_lbl, "dark_val": "#ffffff",
            "light_bg": s_light_bg, "light_lbl": s_light_fg, "light_val": s_light_fg,
            "hatch": False,
        })
    return segs, rays


def render_layout_body(segs, rays, mode: str, theme: str, clip_id: str, hatch_id: str) -> tuple[int, list[str]]:
    """Render one complete ribbon layout (either 'wide' or 'compact') and return (total_w, svg_lines)."""
    height, radius = 44, 5
    vx, vy = -8.0, 88.0
    stripe_w = 18
    first_slant = 21

    if mode == "wide":
        slant, gap = 14, 2.5
        lbl_fs, lbl_ls = 8.3, 0.75
        val_fs, val_ls = 11.2, 0.2
        pad_mid, pad_end = 20, 26
        lk, vk = "w_lbl", "w_val"
    else:
        slant, gap = 12, 2.0
        lbl_fs, lbl_ls = 9.5, 0.35
        val_fs, val_ls = 12.6, 0.1
        pad_mid, pad_end = 16, 22
        lk, vk = "n_lbl", "n_val"

    widths = []
    for i, s in enumerate(segs):
        w_l = est_width(s[lk], lbl_fs, lbl_ls)
        w_v = est_width(s[vk], val_fs, val_ls)
        pad = pad_end if i == len(segs) - 1 else pad_mid
        widths.append(int(max(w_l, w_v) + pad))

    total_w = int(round(stripe_w + sum(widths) + gap * (len(segs) - 1)))
    is_auto = theme == "auto"
    is_light = theme == "light"

    lines = [
        "  <defs>",
        f'    <clipPath id="{clip_id}"><rect x="0" y="0" width="{total_w}" height="{height}" rx="{radius}" ry="{radius}"/></clipPath>',
        f'    <pattern id="{hatch_id}" width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(35)">',
        '      <line x1="0" y1="0" x2="0" y2="7" stroke="#ffffff" stroke-opacity="0.09" stroke-width="2.2"/>',
        "    </pattern>",
        "  </defs>",
        f'  <g clip-path="url(#{clip_id})" font-family="-apple-system,BlinkMacSystemFont,\'Segoe UI\',Helvetica,Arial,sans-serif">',
    ]
    chassis_attr = 'class="chassis"' if is_auto else f'fill="{"#f8fafc" if is_light else "#0b1320"}"'
    lines.append(f'    <rect x="0" y="0" width="{total_w}" height="{height}" {chassis_attr}/>')

    r1, r2, r3 = rays
    lines.append(f'    <polygon points="{ray_polygon(vx, vy, 1.0, 3.0, height)}" fill="{r1}"/>')
    lines.append(f'    <polygon points="{ray_polygon(vx, vy, 6.0, 8.0, height)}" fill="{r2}"/>')
    lines.append(f'    <polygon points="{ray_polygon(vx, vy, 11.4, 13.5, height)}" fill="{r3}"/>')

    x = float(stripe_w)
    for i, (s, w) in enumerate(zip(segs, widths)):
        lt = x + (first_slant if i == 0 else slant)
        lb = x
        rt = float(total_w) if i == len(segs) - 1 else (x + w + slant)
        rb = float(total_w) if i == len(segs) - 1 else (x + w)
        pts = f"{lt:.1f},0 {rt:.1f},0 {rb:.1f},{height} {lb:.1f},{height}"
        bg_attr = f'class="seg{i}"' if is_auto else f'fill="{s["light_bg"] if is_light else s["dark_bg"]}"'
        lbl_attr = f'class="lbl{i}"' if is_auto else f'fill="{s["light_lbl"] if is_light else s["dark_lbl"]}"'
        val_attr = f'class="val{i}"' if is_auto else f'fill="{s["light_val"] if is_light else s["dark_val"]}"'
        lines.append(f'    <polygon points="{pts}" {bg_attr}/>')
        if s["hatch"] and not is_light:
            lines.append(f'    <polygon points="{pts}" fill="url(#{hatch_id})"/>')
        cx = (lt + lb + rt + rb) / 4.0
        lines.append(
            f'    <text x="{cx:.1f}" y="15.5" {lbl_attr} font-size="{lbl_fs}" font-weight="700" '
            f'text-anchor="middle" letter-spacing="{lbl_ls}">{html.escape(s[lk])}</text>'
        )
        lines.append(
            f'    <text x="{cx:.1f}" y="33.0" {val_attr} font-size="{val_fs}" font-weight="700" '
            f'text-anchor="middle" letter-spacing="{val_ls}">{html.escape(s[vk])}</text>'
        )
        x += w + gap

    if not is_light:
        lines.append(f'    <line x1="0" y1="0.75" x2="{total_w}" y2="0.75" stroke="#ffffff" stroke-opacity="0.14" stroke-width="1.5"/>')
    outline_attr = 'class="outline"' if is_auto else f'stroke="{"#cbd5e1" if is_light else "#334155"}"'
    lines.append(f'    <rect x="0.5" y="0.5" width="{total_w - 1}" height="{height - 1}" rx="{radius - 0.5}" fill="none" {outline_attr} stroke-width="1"/>')
    lines.append("  </g>")
    return total_w, lines


def render_c1(row, theme: str = "dark", palette_key: str = "viridian") -> str:
    segs, rays = build_base_segments(row, palette_key)
    wide_w, wide_lines = render_layout_body(segs, rays, "wide", theme, "pclip", "pHatch")
    comp_w, comp_lines = render_layout_body(segs, rays, "compact", theme, "cclip", "cHatch")
    height = 44
    title = f"{row['name']} — " + " | ".join(
        f"{s['w_lbl']} {s['w_val']}" if s is not segs[-1] else s["w_val"] for s in segs
    )

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {wide_w} {height}" width="{wide_w}" height="{height}" role="img">',
        f"  <title>{html.escape(title)}</title>",
        "  <style>",
    ]
    if theme == "auto":
        parts.append("    .chassis { fill: #0b1320; }")
        parts.append("    .outline { stroke: #334155; }")
        for i, s in enumerate(segs):
            parts.append(f"    .seg{i} {{ fill: {s['dark_bg']}; }} .lbl{i} {{ fill: {s['dark_lbl']}; }} .val{i} {{ fill: {s['dark_val']}; }}")
        parts.append("    @media (prefers-color-scheme: light) {")
        parts.append("      .chassis { fill: #f8fafc; }")
        parts.append("      .outline { stroke: #cbd5e1; }")
        for i, s in enumerate(segs):
            parts.append(f"      .seg{i} {{ fill: {s['light_bg']}; }} .lbl{i} {{ fill: {s['light_lbl']}; }} .val{i} {{ fill: {s['light_val']}; }}")
        parts.append("    }")
    parts.extend([
        "    .compact-layout { display: none; }",
        "    @media (max-width: 540px) {",
        "      .wide-layout { display: none; }",
        "      .compact-layout { display: inline; }",
        "    }",
        "  </style>",
        '  <g class="wide-layout">',
        *wide_lines,
        "  </g>",
        f'  <svg class="compact-layout" width="{wide_w}" height="{height}" viewBox="0 0 {comp_w} {height}" preserveAspectRatio="none">',
        *comp_lines,
        "  </svg>",
        "</svg>",
    ])
    return "\n".join(parts)


def main():
    here = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser(description="Generate Imazen compact width-adaptive SVG spec plates from zen-crates.tsv")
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
