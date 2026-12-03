#!/usr/bin/env python3
"""Audit non-dev production dependencies and emit a README Production Supply Chain block.

Usage:
  scripts/audit-prod-deps.py [CRATE_DIR] [--package NAME] [--strict]

Inspects non-dev ([dependencies]) via `cargo metadata`, classifies them into:
  - Imazen-maintained crates
  - Audited foundational external crates (with trust rationale)
  - Unvetted / review-needed external crates
  - Banned crates (exits nonzero if any appear in prod deps!)
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

BANNED_CRATES = {
    "wide": "use archmage + magetypes + magemath",
    "multiversion": "use archmage #[attune]",
    "multiversed": "archived; use archmage #[attune]",
    "packed_simd": "unmaintained/nightly; use archmage + magetypes",
    "packed_simd_2": "unmaintained/nightly; use archmage + magetypes",
    "simdeez": "unmaintained/unsound; use archmage + magetypes",
    "faster": "unmaintained; use archmage + magetypes",
    "errat": "archived; use whereat",
    "failure": "deprecated/unmaintained; use whereat + typed errors",
    "error-chain": "unmaintained; use whereat + typed errors",
    "atty": "RUSTSEC-2021-0145 unsound; use std::io::IsTerminal",
    "lazy_static": "unmaintained; use std::sync::OnceLock/LazyLock",
    "once_cell": "unnecessary on MSRV 1.85; use std::sync::OnceLock/LazyLock",
    "num_cpus": "unnecessary; use std::thread::available_parallelism",
    "fxhash": "unmaintained; use rustc-hash or zenhash",
    "serde_yaml": "archived/deprecated",
    "dotenv": "unmaintained; use dotenvy",
    "users": "RUSTSEC-2023-0046 unmaintained",
    "tempdir": "deprecated; use tempfile",
    "owning_ref": "RUSTSEC-2022-0040 unsound",
    "instant": "unmaintained; use std::time or web-time",
    "mach": "unmaintained; use mach2",
    "net2": "deprecated; use socket2",
    "ansi_term": "unmaintained",
    "yaml-rust": "unmaintained",
    "derivative": "unmaintained",
    "structopt": "superseded by clap",
    "imagequant": "GPL-3.0; use zenquant",
    "flate2": "dogfood zenflate in prod deps",
    "miniz_oxide": "dogfood zenflate in prod deps",
    "fdeflate": "dogfood zenflate in prod deps",
    "fast_image_resize": "dogfood zenresize in prod deps",
}

TRUSTED_EXTERNAL = {
    "bytemuck": "widely audited POD/zeroable casting & fallible heap allocs (Lokathor); minimal surface, no_std",
    "bytemuck_derive": "proc-macro companion for bytemuck POD derives (compile-time only)",
    "libm": "Rust-lang maintained pure-Rust math library (no_std)",
    "crc32fast": "widely audited SIMD CRC32; small, pinned surface",
    "simd-adler32": "small SIMD Adler-32 checksum implementation",
    "cfg-if": "rust-lang zero-logic conditional compilation macro",
    "bitflags": "rust-lang maintained bitfield macro (no_std)",
    "rgb": "lightweight pixel-struct interchange (kornelski)",
    "imgref": "lightweight 2D strided slice wrapper (kornelski)",
    "rayon": "standard Rust work-stealing data parallelism (opt-in parallel feature)",
    "thiserror": "dtolnay compile-time Error derive macro (zero runtime code)",
    "proc-macro2": "dtolnay proc-macro infrastructure (compile-time only)",
    "quote": "dtolnay proc-macro quasiquoting (compile-time only)",
    "syn": "dtolnay Rust syntax parser (compile-time only)",
    "unicode-ident": "dtolnay Unicode identifier table for syn (compile-time only)",
    "rustversion": "dtolnay compile-time rustc version detection macro (compile-time only)",
    "safe_unaligned_simd": "minimal safe wrapper over core::arch unaligned SIMD loads/stores (no_std)",
    "serde": "standard Rust serialization framework (opt-in feature)",
    "libc": "rust-lang FFI bindings (audited platform layer)",
    "num-traits": "rust-num numeric trait abstractions (no_std)",
    "smallvec": "Servo-maintained stack-allocated small vectors (audited unsafe)",
    "arrayvec": "bluss fixed-capacity stack vectors (audited unsafe, no_std)",
    "hashbrown": "rust-lang SwissTable HashMap backing std",
}


def load_imazen_names(tsv_path: Path) -> set[str]:
    names = set()
    if tsv_path.exists():
        for line in tsv_path.read_text().splitlines():
            if line and not line.startswith("#"):
                names.add(line.split("\t")[0].strip())
    return names


def main():
    here = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser(description="Audit non-dev production deps and emit README supply-chain block.")
    ap.add_argument("crate_dir", nargs="?", default=".", type=Path)
    ap.add_argument("--package", "-p", help="Specific package name in a workspace")
    ap.add_argument("--strict", action="store_true", help="Exit nonzero on unvetted external deps too")
    args = ap.parse_args()

    manifest_path = (args.crate_dir / "Cargo.toml").resolve()
    if not manifest_path.exists():
        sys.exit(f"Cargo.toml not found: {manifest_path}")

    cmd = ["cargo", "metadata", "--format-version", "1", "--manifest-path", str(manifest_path)]
    try:
        raw = subprocess.check_output(cmd + ["--offline"], text=True, stderr=subprocess.DEVNULL)
    except subprocess.CalledProcessError:
        raw = subprocess.check_output(cmd, text=True)
    meta = json.loads(raw)
    pkgs = {p["id"]: p for p in meta["packages"]}
    resolve_nodes = {n["id"]: n for n in meta["resolve"]["nodes"]}

    # Pick target package
    root_id = meta["resolve"].get("root")
    if args.package:
        matches = [p["id"] for p in meta["packages"] if p["name"] == args.package]
        if not matches:
            sys.exit(f"package not found: {args.package}")
        root_id = matches[0]
    elif not root_id:
        # Workspace root: match Cargo.toml dir or first workspace member
        root_id = meta["workspace_members"][0]

    # BFS over normal (non-dev, non-build) dependencies
    visited = set()
    queue = [root_id]
    direct_normal = set()
    while queue:
        cur = queue.pop(0)
        node = resolve_nodes.get(cur)
        if not node:
            continue
        for dep in node.get("deps", []):
            kinds = [dk.get("kind") for dk in dep.get("dep_kinds", [])]
            # kind == None means normal ([dependencies])
            if None in kinds:
                did = dep["pkg"]
                if cur == root_id:
                    direct_normal.add(did)
                if did not in visited and did != root_id:
                    visited.add(did)
                    queue.append(did)

    imazen_names = load_imazen_names(here.parent / "docs" / "zen-crates.tsv")
    imazen_deps, trusted_deps, unvetted_deps, banned_found = [], [], [], []

    for did in sorted(visited, key=lambda i: pkgs[i]["name"]):
        p = pkgs[did]
        name = p["name"]
        repo = (p.get("repository") or "").lower()
        ver = p["version"]
        is_direct = did in direct_normal
        tag = f"`{name}`" + ("" if is_direct else " *(transitive)*")

        if name in BANNED_CRATES:
            banned_found.append((name, ver, BANNED_CRATES[name]))
        elif name in imazen_names or "github.com/imazen/" in repo or "github.com/lilith/" in repo:
            imazen_deps.append((name, ver, is_direct))
        elif name in TRUSTED_EXTERNAL:
            trusted_deps.append((name, ver, is_direct, TRUSTED_EXTERNAL[name]))
        else:
            unvetted_deps.append((name, ver, is_direct, p.get("license") or "unknown"))

    root_name = pkgs[root_id]["name"]
    total = len(visited)
    print(f"### Production Supply Chain (`{root_name}`)\n")
    print(f"Non-dev (`[dependencies]`) graph: **{total} crates** ({len(direct_normal)} direct, {total - len(direct_normal)} transitive) — dev/test/bench dependencies excluded.\n")

    if imazen_deps:
        direct_im = [f"`{n}`" for n, _, d in imazen_deps if d]
        trans_im = [f"`{n}`" for n, _, d in imazen_deps if not d]
        parts = []
        if direct_im:
            parts.append(", ".join(direct_im))
        if trans_im:
            parts.append(f"transitive: {', '.join(trans_im)}")
        print(f"- **Imazen-maintained ({len(imazen_deps)}):** {'; '.join(parts)} — maintained in-house under the same security, semver, and `#![forbid(unsafe_code)]` standards.")

    if trusted_deps:
        print(f"- **Audited external ({len(trusted_deps)}):**")
        for n, v, d, why in trusted_deps:
            scope = "" if d else " *(transitive)*"
            print(f"  - `{n}` {v}{scope}: {why}.")

    if unvetted_deps:
        print(f"- **Needs explicit trust note / review ({len(unvetted_deps)}):**")
        for n, v, d, lic in unvetted_deps:
            scope = "" if d else " *(transitive)*"
            print(f"  - `{n}` {v}{scope} (`{lic}`) — document why this crate is trusted or replace it.")

    if banned_found:
        print(f"\n**BANNED CRATES IN PROD DEPS ({len(banned_found)}):**", file=sys.stderr)
        for n, v, reason in banned_found:
            print(f"  - {n} {v}: {reason}", file=sys.stderr)
        sys.exit(2)

    if args.strict and unvetted_deps:
        sys.exit(1)


if __name__ == "__main__":
    main()
