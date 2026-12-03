#!/usr/bin/env python3
"""Live-probe README badges across Tier 1 + Tier 2 crates so we NEVER add broken or unflattering badges.

Usage:
  scripts/probe-badges.py [--tsv PATH] [--max-tier 2] [--json OUT.json] [--md OUT.md]

Probes per crate/repo (concurrently):
  - GitHub default branch, CI workflow filename, and latest release tag
  - CI badge (shields.io) -> checks status text is 'passing'
  - crates.io API -> published version, downloads (>= 10_000 for downloads badge), reverse deps (>= 10 for dependents badge)
  - docs.rs/latest -> checks badge SVG is 'passing' (not failing / 404)
  - deps.rs -> checks badge SVG is 'up to date' (not outdated / insecure / unknown)
  - codecov -> checks badge SVG has numeric percentage >= 60% (not unknown)
  - OpenSSF Scorecard -> checks API score >= 6.0 (not 404)
"""
import argparse
import concurrent.futures
import json
import re
import subprocess
import urllib.error
import urllib.request
from pathlib import Path

UA = "imazen-badge-prober/1.0 (https://github.com/imazen/zenutils)"


def http_get(url: str, timeout: float = 10.0) -> tuple[int, str]:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", errors="ignore")
    except urllib.error.HTTPError as e:
        return e.code, ""
    except Exception as e:
        return 0, str(e)


def parse_registry(tsv_path: Path, max_tier: int):
    rows = []
    for raw in tsv_path.read_text().splitlines():
        if not raw or raw.startswith("#"):
            continue
        cols = raw.split("\t")
        if len(cols) < 4:
            continue
        tier = int(cols[4]) if len(cols) >= 5 and cols[4].isdigit() else 1
        if tier > max_tier:
            continue
        rows.append({
            "name": cols[0],
            "group": cols[1],
            "repo": cols[2],
            "slug": cols[2].replace("https://github.com/", "").strip("/"),
            "tier": tier,
            "api": cols[5] if len(cols) >= 6 else "evolving",
            "license": cols[6] if len(cols) >= 7 else "mit-apache",
            "qa": [x.strip() for x in cols[7].split(",") if x.strip()] if len(cols) >= 8 else [],
        })
    return rows


def gh_repo_info(slug: str) -> dict:
    """Query default branch, workflows, and latest release via gh api."""
    out = {"default_branch": "main", "ci_workflow": None, "latest_release": None}
    try:
        r = subprocess.check_output(
            ["gh", "api", f"repos/{slug}", "--jq", ".default_branch"],
            text=True, stderr=subprocess.DEVNULL, timeout=10,
        ).strip()
        if r:
            out["default_branch"] = r
    except Exception:
        pass
    try:
        wfs = subprocess.check_output(
            ["gh", "api", f"repos/{slug}/actions/workflows", "--jq", ".workflows[] | select(.state==\"active\") | .path"],
            text=True, stderr=subprocess.DEVNULL, timeout=10,
        ).splitlines()
        names = [Path(w).name for w in wfs if w.strip()]
        for pref in ("ci.yml", "ci.yaml", "CI.yml", "rust.yml", "test.yml"):
            if pref in names:
                out["ci_workflow"] = pref
                break
        if not out["ci_workflow"]:
            non_aux = [n for n in names if not any(k in n.lower() for k in ("scorecard", "codeql", "coverage", "release", "pages", "publish", "fuzz"))]
            if non_aux:
                out["ci_workflow"] = non_aux[0]
    except Exception:
        pass
    try:
        rel = subprocess.check_output(
            ["gh", "api", f"repos/{slug}/releases/latest", "--jq", ".tag_name"],
            text=True, stderr=subprocess.DEVNULL, timeout=10,
        ).strip()
        if rel:
            out["latest_release"] = rel
    except Exception:
        pass
    return out


def probe_one(row: dict, repo_cache: dict) -> dict:
    crate = row["name"]
    slug = row["slug"]
    rinfo = repo_cache[slug]
    branch = rinfo["default_branch"]
    ci_wf = rinfo["ci_workflow"]

    ok = {}
    bad = {}

    # 1. CI badge
    if ci_wf:
        ci_url = f"https://img.shields.io/github/actions/workflow/status/{slug}/{ci_wf}?branch={branch}&style=flat-square&label=CI"
        code, body = http_get(ci_url)
        low = body.lower()
        if code == 200 and "passing" in low and "failing" not in low:
            ok["ci"] = {"workflow": ci_wf, "branch": branch, "url": ci_url}
        else:
            m = re.findall(r"<title>([^<]+)</title>", body)
            reason = m[0] if m else f"HTTP {code}"
            bad["ci"] = f"{ci_wf} ({branch}): {reason}"
    else:
        bad["ci"] = "no active CI workflow found"

    # 2. crates.io (version, downloads, dependents)
    if row["group"] != "products":
        code, body = http_get(f"https://crates.io/api/v1/crates/{crate}")
        if code == 200 and body:
            try:
                data = json.loads(body)
                c = data.get("crate", {})
                ver = c.get("max_stable_version") or c.get("max_version") or c.get("newest_version")
                dls = int(c.get("downloads") or 0)
                if ver:
                    ok["crates_io"] = {"version": ver, "downloads": dls}
                    if dls >= 10000:
                        ok["downloads"] = dls
                    else:
                        bad["downloads"] = f"low ({dls:,} < 10,000)"
                else:
                    bad["crates_io"] = "no version"
            except Exception as e:
                bad["crates_io"] = f"parse error: {e}"
        else:
            bad["crates_io"] = f"not published (HTTP {code})"

        # Reverse dependents count
        if "crates_io" in ok:
            code_r, body_r = http_get(f"https://crates.io/api/v1/crates/{crate}/reverse_dependencies?per_page=1")
            if code_r == 200 and body_r:
                try:
                    rev = int(json.loads(body_r).get("meta", {}).get("total") or 0)
                    if rev >= 10:
                        ok["dependents"] = rev
                    else:
                        bad["dependents"] = f"low ({rev} < 10)"
                except Exception:
                    bad["dependents"] = "parse error"
            else:
                bad["dependents"] = f"HTTP {code_r}"

        # 3. docs.rs/latest
        if "crates_io" in ok:
            d_url = f"https://img.shields.io/docsrs/{crate}/latest?style=flat-square"
            code, body = http_get(d_url)
            low = body.lower()
            if code == 200 and "passing" in low:
                ok["docs_rs"] = True
            else:
                m = re.findall(r"<title>([^<]+)</title>", body)
                bad["docs_rs"] = m[0] if m else f"HTTP {code}"

        # 4. deps.rs
        if "crates_io" in ok:
            dep_url = f"https://deps.rs/crate/{crate}/latest/status.svg?style=flat-square"
            code, body = http_get(dep_url, timeout=12.0)
            low = body.lower()
            if code == 200 and "up to date" in low:
                ok["deps_rs"] = True
            else:
                if "outdated" in low:
                    bad["deps_rs"] = "outdated dependencies"
                elif "insecure" in low:
                    bad["deps_rs"] = "insecure dependency reported"
                elif "unknown" in low:
                    bad["deps_rs"] = "unknown status"
                else:
                    bad["deps_rs"] = f"HTTP {code} / non-passing"

    # 5. Codecov
    cc_url = f"https://img.shields.io/codecov/c/github/{slug}/{branch}?style=flat-square"
    code, body = http_get(cc_url)
    m_pct = re.search(r"(\d+(?:\.\d+)?)%", body)
    if code == 200 and m_pct and float(m_pct.group(1)) >= 60.0:
        ok["codecov"] = float(m_pct.group(1))
    else:
        pct_txt = f"{m_pct.group(1)}% (<60%)" if m_pct else "unknown/not configured"
        bad["codecov"] = pct_txt

    # 6. OpenSSF Scorecard
    sc_code, sc_body = http_get(f"https://api.scorecard.dev/projects/github.com/{slug}")
    if sc_code == 200 and sc_body:
        try:
            score = float(json.loads(sc_body).get("score") or 0.0)
            if score >= 6.0:
                ok["scorecard"] = score
            else:
                bad["scorecard"] = f"low score ({score:.1f} < 6.0)"
        except Exception:
            bad["scorecard"] = "parse error"
    else:
        bad["scorecard"] = f"not indexed (HTTP {sc_code})"

    # 7. GitHub release (for CHANGELOG commits-since-latest-release badge)
    if rinfo["latest_release"]:
        ok["latest_release"] = rinfo["latest_release"]
    else:
        bad["latest_release"] = "no GitHub Release published"

    return {
        "name": crate,
        "slug": slug,
        "tier": row["tier"],
        "branch": branch,
        "ok": ok,
        "bad": bad,
    }


def main():
    here = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser()
    ap.add_argument("--tsv", type=Path, default=here.parent / "docs" / "zen-crates.tsv")
    ap.add_argument("--max-tier", type=int, default=2)
    ap.add_argument("--json", type=Path)
    ap.add_argument("--md", type=Path)
    args = ap.parse_args()

    rows = parse_registry(args.tsv, args.max_tier)
    slugs = sorted({r["slug"] for r in rows})
    print(f"Probing {len(rows)} crates across {len(slugs)} repos...", flush=True)

    repo_cache = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as ex:
        futs = {ex.submit(gh_repo_info, s): s for s in slugs}
        for f in concurrent.futures.as_completed(futs):
            s = futs[f]
            repo_cache[s] = f.result()

    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as ex:
        futs = [ex.submit(probe_one, r, repo_cache) for r in rows]
        for f in concurrent.futures.as_completed(futs):
            results.append(f.result())

    results.sort(key=lambda x: (x["tier"], x["name"]))

    if args.json:
        args.json.write_text(json.dumps(results, indent=2) + "\n")

    lines = [
        "# Live Badge Audit & Troubleshooting List (Tier 1 & Tier 2)",
        "",
        "Generated by `scripts/probe-badges.py`. Badges that failed, returned 404/unknown, or showed unflattering values (CI non-passing, docs.rs failing, deps.rs outdated/insecure, Codecov <60%/unknown, OpenSSF Scorecard <6.0/unindexed, downloads <10k, dependents <10, no GitHub release) were **omitted** from PRs and logged here for follow-up.",
        "",
        "| Crate | Tier | Green Badges Added | Skipped / Needs Troubleshooting |",
        "|---|---|---|---|",
    ]
    for r in results:
        oks = []
        if "ci" in r["ok"]: oks.append(f"CI({r['ok']['ci']['workflow']})")
        if "crates_io" in r["ok"]: oks.append(f"crates.io({r['ok']['crates_io']['version']})")
        if "docs_rs" in r["ok"]: oks.append("docs.rs")
        if "deps_rs" in r["ok"]: oks.append("deps.rs")
        if "codecov" in r["ok"]: oks.append(f"codecov({r['ok']['codecov']:.0f}%)")
        if "scorecard" in r["ok"]: oks.append(f"scorecard({r['ok']['scorecard']:.1f})")
        if "downloads" in r["ok"]: oks.append(f"dl({r['ok']['downloads']:,})")
        if "dependents" in r["ok"]: oks.append(f"deps({r['ok']['dependents']})")
        if "latest_release" in r["ok"]: oks.append(f"rel({r['ok']['latest_release']})")
        bads = [f"{k}: {v}" for k, v in r["bad"].items()]
        lines.append(f"| `{r['name']}` | T{r['tier']} | {', '.join(oks) or '—'} | {'; '.join(bads) or '—'} |")

    md_text = "\n".join(lines) + "\n"
    if args.md:
        args.md.write_text(md_text)
    print(f"Done. Probed {len(results)} crates.")
    # Quick summary counts
    for key in ("ci", "crates_io", "docs_rs", "deps_rs", "codecov", "scorecard", "downloads", "dependents", "latest_release"):
        n_ok = sum(1 for r in results if key in r["ok"])
        n_bad = sum(1 for r in results if key in r["bad"])
        print(f"  {key:15s}: {n_ok:2d} green, {n_bad:2d} skipped/troubleshoot")


if __name__ == "__main__":
    main()
