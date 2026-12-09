# zen* README & onboarding conventions

The single source of truth for how every zen-native crate presents itself on
GitHub and crates.io. Apply this to all zen-native published crates (codecs,
processing, metrics, pixels/color, compression, framework, ML, tools). Upstream
forks we don't own (`fax`, `tiff`, `weezl`, `rawloader`, `jxl-oxide`, `rust-rgb`,
`aom-decoder-rs`, `mozjpeg-rs`, `dssim`, `moxcms`) are out of scope — don't inject our conventions
into them.

Tooling lives next to this doc:

- `docs/zen-crates.tsv` — the crate registry with support tiers (`1`–`4`), API semver axis (`settled`/`evolving`/`research`), license, and QA flags.
- `docs/license-templates/` — canonical `## License & Support` blocks (`agpl-commercial.md`, `mit-apache.md`, `mit-apache-optional-agpl.md`).
- `scripts/render-crosslink-footer.sh --self <crate>` — renders the curated Tier 1 + Tier 2 footer (`--all` for all tiers).
- `scripts/render-spec-badges.py --out DIR` — generates static dark/light/CSS-adaptive SVG spec plates for `https://www.imazen.io/badges/<crate>{,-dark,-light}.svg`.
- `scripts/gen-readme-crates.sh <crate-dir>` — regenerates `README.crates.md`.
- `scripts/splice-footer.sh <README>` — splices a rendered footer in place.
- `scripts/check-crosslink-targets.sh` — fails if any linked repo went private,
  archived, or missing (one dead target = a dead link in ~125 READMEs).
- `scripts/readme-drift.sh [ROOT]` — how far each README's prose has fallen
  behind its code, ignoring footer-only commits (§9).

---

## 1. Two files per crate: GitHub vs crates.io

Each crate keeps **two** READMEs:

| File | Surface | Badges | Heavy content |
|------|---------|--------|---------------|
| `README.md` | GitHub repo home | full badge row | benchmarks, images, deep usage |
| `README.crates.md` | crates.io (`readme = "README.crates.md"`) | **none** | trimmed |

`README.crates.md` is **generated** from `README.md` — never hand-edited — so the
split can't drift:

```sh
zenutils/scripts/gen-readme-crates.sh .      # writes ./README.crates.md
```

Set it in `Cargo.toml`:

```toml
[package]
readme = "README.crates.md"
```

Two rules make the generator deterministic:

1. **Mark GitHub-only sections** in `README.md` so they're dropped on crates.io:

   ```markdown
   <!-- crates.io:skip-start -->
   ## Benchmarks
   ...big table / chart images...
   <!-- crates.io:skip-end -->
   ```

2. **All links and images in kept sections must be absolute.** crates.io has no
   repo to resolve `./docs/foo.png` or `[x](src/lib.rs)` against — relative
   targets 404 there. Use `https://github.com/imazen/<crate>/blob/main/...` or
   `https://docs.rs/<crate>`.

Why no badges on crates.io: a crates.io README is **locked to the specific
published version** the reader is viewing, but every badge (CI, crates.io
version, lib.rs, docs.rs) reflects HEAD / latest — so on a version-pinned page
they are at best redundant (version/license/docs already sit in the sidebar) and
at worst misleading (the CI badge for an old version shows a newer commit's
status). Anything not locked to the version being read doesn't belong there. The
GitHub README keeps the full badge row because GitHub always renders HEAD, which
is exactly what those badges describe. Same logic applies to HEAD-only nav (e.g.
a "latest docs site" link) — wrap it in `crates.io:skip` if it would mislead on a
pinned page.

Packaging gotchas (check before changing `Cargo.toml`):

- If `[package]` has an `include = [...]` whitelist, replace `"/README.md"` with
  `"/README.crates.md"` so the registry README actually ships. If it uses
  `exclude` instead (or neither), nothing to change — both READMEs ship and the
  `readme` field picks which one crates.io renders.
- **If `lib.rs` does `include_str!("../README.md")`** (common for README doctests
  or `#![doc = include_str!(...)]`), README.md must stay in the published tarball
  — keep it in `include` (add `README.crates.md` alongside it; don't replace).
  Removing it breaks the docs.rs build.

---

## 2. Repo Icon, Live Badges & Spec Plate

### 2a. Per-repo icon (`assets/icon.svg`)

Each Tier 1 / Tier 2 repo carries its own 32×32 SVG logo at `assets/icon.svg`
(or root `icon.svg`). Always reference the **authoritative `imazen` URL** so
forks, crates.io, lib.rs, and docs.rs never break:

```markdown
# <img src="https://raw.githubusercontent.com/imazen/<repo>/main/assets/icon.svg" width="32" height="32" align="absmiddle" alt=""> <crate>
```

### 2b. Live status badges

**Always `?style=flat-square`.** Route every live badge through shields.io (or
native service SVG with `?style=flat-square`) for consistent height. **Always
pin `branch=main` (or `branch=master`)** on GitHub Actions workflow status
badges so PR/topic branch runs don't turn the main README red (matches
`zen-release-check`). The `docs.rs` badge MUST link to `/latest/`:

```markdown
[![CI](https://img.shields.io/github/actions/workflow/status/imazen/<repo>/ci.yml?branch=main&style=flat-square&label=CI)](https://github.com/imazen/<repo>/actions/workflows/ci.yml)
[![crates.io](https://img.shields.io/crates/v/<crate>?style=flat-square)](https://crates.io/crates/<crate>)
[![docs.rs](https://img.shields.io/docsrs/<crate>/latest?style=flat-square)](https://docs.rs/<crate>/latest/<crate_ident>/)
[![deps.rs](https://deps.rs/crate/<crate>/latest/status.svg?style=flat-square)](https://deps.rs/crate/<crate>)
[![MSRV](https://img.shields.io/badge/MSRV-<ver>-52525b?style=flat-square)](Cargo.toml)
```

**Verification & security badges** (include each one that is active for the repo):
- **Fuzzed** (for continuously fuzzed repos; kept here rather than in the spec plate):
  `[![fuzzing](https://img.shields.io/badge/fuzzing-continuous-0f766e?style=flat-square)](#license--support)`
- **Code coverage** (always ship `docs/templates/codecov.yml` with `comment: false` so Codecov never spams PRs):
  `[![codecov](https://img.shields.io/codecov/c/github/imazen/<repo>/main?style=flat-square)](https://codecov.io/gh/imazen/<repo>)`
- **OpenSSF Scorecard** (when `scorecard.yml` is enabled):
  `[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/imazen/<repo>/badge?style=flat-square)](https://scorecard.dev/viewer/?uri=github.com/imazen/<repo>)`
- **Codacy** (when enabled for Rust SAST/SCA):
  `[![Codacy Badge](https://app.codacy.com/project/badge/Grade/<project-id>)](https://app.codacy.com/gh/imazen/<repo>/dashboard)`

**Adoption badges** (add once a crate has significant dependents / downloads):
- `[![crates.io dependents](https://img.shields.io/crates/dependents/<crate>?style=flat-square)](https://crates.io/crates/<crate>/reverse_dependencies)`
- `[![crates.io downloads](https://img.shields.io/crates/d/<crate>?style=flat-square)](https://crates.io/crates/<crate>)`

**`CHANGELOG.md` header badge** (tracks unreleased commits since last tag):
- `[![commits since latest release](https://img.shields.io/github/commits-since/imazen/<repo>/latest?style=flat-square)](https://github.com/imazen/<repo>/releases)`

### 2c. Imazen spec plate (`https://www.imazen.io/badges/<crate>.svg`)

Right under the live badges, embed the static spec plate generated by
`scripts/render-spec-badges.py` (default palette: **Botanical Viridian &
Ultramarine**, `--palette viridian`) from `docs/zen-crates.tsv`
(`IMAZEN-SUPPORTED` Tier 1–4, a two-line SAFETY box, `API · SEMVER`,
`OS & TARGETS`, and `LICENSE` with `COMMERCIAL-PERMISSIVE ($1+) OR AGPL-3.0`).

The SAFETY box describes the crate's **default build**, from the registry's
safety flags: `UNSAFE FORBIDDEN / 100% SAFE RUST` (unconditional
`#![forbid(unsafe_code)]`), `DEFAULT SAFETY / 100% SAFE RUST` (forbidden unless
an opt-in feature lifts it), otherwise `SAFETY / RUST + C(++)`, `RUST + ASM`,
`MIXED-SAFETY RUST` (own code uses `unsafe`) or `UNCHECKED RUST` (no `unsafe`,
but not compiler-enforced). Non-Rust repos get no SAFETY box. Never claim
"pure Rust" for a crate whose default build compiles C, C++ or assembly:

```html
<a href="#license--support">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://www.imazen.io/badges/<crate>-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="https://www.imazen.io/badges/<crate>-light.svg">
    <img alt="Imazen-Supported spec plate" src="https://www.imazen.io/badges/<crate>.svg">
  </picture>
</a>
```

GitHub switches `-dark.svg` / `-light.svg` with the reader's GitHub theme;
crates.io, lib.rs, and docs.rs fall back cleanly to `<crate>.svg` (which uses
`@media (prefers-color-scheme: light)` internally with a dark default).

**crates.io `README.crates.md`:** the generator strips the live badge row
(leaving `# crate-name`), while the absolute-URL spec plate and icon work across
GitHub, crates.io, lib.rs, and docs.rs.

---

## 3. Crosslink footer

Every README ends with the same footer, rendered from the registry so it never
goes stale:

```sh
zenutils/scripts/render-crosslink-footer.sh --self <crate> >> README.md
# or splice over an old footer:
zenutils/scripts/render-crosslink-footer.sh --self <crate> | zenutils/scripts/splice-footer.sh README.md
```

It renders a `## Part of the Imazen Ecosystem` section: a curated two-column
table covering **Tier 1 + Tier 2** crates (Codecs / Internals & compression /
Processing & color / Pipeline, metrics & ML / Rust foundations / Products &
catalog), plus direct links to `https://www.imazen.io/open-source` (full 80+
crate catalog including Tier 3/4) and `https://www.imazen.io/pricing` (All
Products Pack). `--self <crate>` bolds the current crate (no self-link) and
omits its own link-def. Use `--all` only when rendering the full catalog.
`splice-footer.sh` seamlessly replaces both the legacy `## Image tech I maintain`
heading and `## Part of the Imazen Ecosystem`. When the family gains or loses a
crate, edit `docs/zen-crates.tsv` and re-render footers and spec plates. See
`docs/crosslink-footer.md` for the current rendered block.

**Before re-rendering, run `scripts/check-crosslink-targets.sh`.** The footer is
copied into every README, so a target that went private or archived is not one
broken link — it is one broken link per README. The registry's repo column is the
repo a crate *ships from*, which is often not a repo of the same name (several
crates were consolidated into `zenextras`, `zenpipe`, `zenavif`, and `zenanalyze`),
so never infer the URL from the crate name.

Hub crates (`zencodec`, `zencodecs`, `zenpipe`) may additionally carry a
format-specific table higher up; the rendered footer is still required.

---

## 4. README skeleton

A reader arrives with three questions and abandons the page if the first screen
doesn't answer them: **what is this, should I use it, how do I start.** Answer
them in that order, above the fold, before anything else.

```
# <crate> <badges>

<ONE sentence: what it does and for whom. No history, no motivation.>

<Facts line — the go/no-go data (see §4a).>

## Quick start
```toml
[dependencies]
<crate> = "X.Y.Z"        # full version, never truncated
```
```rust
// the ONE-SHOT path — the core job in one call (see §5)
```

## Status
<maturity label + what is NOT supported (see §4b) + link to CHANGELOG>

## <features / usage / API highlights>

<!-- crates.io:skip-start -->
## Benchmarks
<repro link + key chart; full methodology in benchmarks/>
<!-- crates.io:skip-end -->

## License & Support
<canonical block from docs/license-templates/ — Commercial permissive ($1+) before AGPL-3.0, always absolute GitHub LICENSE URLs>

### Production Supply Chain
<non-dev [dependencies] breakdown generated/checked via scripts/audit-prod-deps.py: Imazen-maintained vs audited external deps and why we trust (or flag caveats on) each>

## Part of the Imazen Ecosystem    <- rendered footer (always last)
```

Ordering rule: **decision data before depth.** Anything a reader needs in order
to decide whether to keep reading goes above the first `##` after Quick start.
Anything they only need after committing (feature-flag matrices, per-format
tables, tuning knobs) goes below, or in `docs/`.

### 4a. The facts line

Right under the intro sentence, one compact row of the facts that decide
adoption. Keep it to what is true and checkable — omit a field rather than guess:

```markdown
`no_std` + `alloc` · `#![forbid(unsafe_code)]` · MSRV 1.85 · x86-64 / aarch64 / wasm32 SIMD · AGPL-3.0 or commercial
```

MSRV must be the version CI actually pins. If nothing enforces it, say
"MSRV: not pinned" rather than printing a number nobody tests.

### 4b. Status and scope honesty

Every README carries a maturity label from this fixed vocabulary, so the reader
never has to infer it from the version number:

| Label | Means |
|---|---|
| **Research / pre-0.1** | API changes without notice; not published, or published for coordination only |
| **Preview** | published, API still moving; breaking changes in minor bumps |
| **Stable** | breaking changes only on a leading-digit bump; `cargo semver-checks` gated |
| **Maintenance** | no new features; fixes and security only |

Then state what it does **not** do. A short "Not supported" list is worth more
reader-trust than any feature list, and it is the section most often missing.
Cover: formats/variants not handled, platforms not tested, known precision or
conformance gaps, and anything the crate deliberately delegates elsewhere.

Never soften a gap into a feature. If a code path is simplified, say which parts
are simplified — the same standard the repo applies to status reporting.

### 4c. Positioning without shade

Comparisons to other projects are allowed and useful; disparagement is not.
Frame every difference as **our requirement**, not their deficiency: "this crate
targets X because we need Y" — never "unlike A, which can't…". Credit upstream
work plainly. A comparison table is fine when every row is measured and the
methodology link is right there (§6); a table of adjectives is not.

### 4d. Images, diagrams, and links

- Every image needs real alt text describing the content, not `![diagram]`.
- Diagrams must be legible on **both** GitHub themes — a dark-mode-invisible SVG
  is a broken image for half the readers. Vendor a theme-safe SVG, or supply
  `<picture>` with `prefers-color-scheme` sources.
- Links and images in crates.io-visible sections must be **absolute** (§1).
- Prefer a small diagram that shows the real data flow over a large one that
  shows the marketing story.

### 4e. Length

Past roughly 400 lines a README stops being read and starts being scrolled past.
When a section outgrows that, move the depth into `docs/<topic>.md` and leave a
one-line pointer. The README's job is to get someone to a working call and an
informed decision — not to be the manual.

---

## 5. One-shot onboarding functions

Every crate exposes a top-level free function that does its **core job in one
call**, with sane defaults, for someone who hasn't read the docs. It's purely
additive — the builder/config path stays as the power API.

Naming:

| Kind | Signature shape | Example |
|------|-----------------|---------|
| Encoder | `encode_<fmt>(pixels, w, h) -> Result<Vec<u8>>` | `zenpng::encode_rgba8(&rgba, w, h)?` |
| Encoder w/ quality | `encode_<fmt>_quality(pixels, w, h, q) -> Result<Vec<u8>>` | `zenjpeg::encode_rgb8_quality(&rgb, w, h, 85)?` |
| Decoder | `decode_rgba8(bytes) -> Result<(Vec<u8>, u32, u32)>` | `zengif::decode_rgba8(bytes)?` |
| Transform | `<verb>_rgba8(src, sw, sh, ...) -> Result<Vec<u8>>` | `zenresize::resize_rgba8(&src, sw, sh, dw, dh)?` |
| Metric | `<noun>(ref, dist, w, h) -> Result<f64>` | `fast_ssim2::score(&r, &d, w, h)?` |

Rules:
- Additive only — no signature changes to existing items (`cargo semver-checks`
  must stay clean for a patch/minor bump).
- Gate behind whatever features the crate already needs (`encode`, `std`, …).
- Carry a **doctest** that is the literal copy-paste in the README Quick start.
- Default to the most common pixel format (RGBA8, or the crate's natural unit);
  the builder path covers everything else.
- Honor the strided-buffer rule for multi-row ops — the one-shot may assume tight
  packing, but it must call the strided-correct primitive underneath.

---

## 6. Fair-benchmark docs

Benchmarks that compare against other crates/codecs live in
`benchmarks/<topic>_<YYYY-MM-DD>.md`, are committed, and **must be reproducible
from the file alone**. See `~/work/claudehints/topics/benchmarking.md` for the
integrity rules (no faked names, no `-C target-cpu=native`, no Kodak/gradient
overfit). New benches use **zenbench**, not criterion.

Every benchmark markdown MUST contain:

1. **Environment** — CPU model, RAM, OS, `rustc -V`, build profile. Built
   **without** `-C target-cpu=native` (runtime SIMD dispatch is what ships).
2. **Exact repro for this repo**
   ```sh
   git clone https://github.com/imazen/<repo> && cd <repo>
   git checkout <full-commit-sha>      # the commit these numbers came from
   <exact run command, e.g. cargo run --release -p <bench> -- ...>
   ```
3. **Exact repro for every competitor** — crate + pinned version, or
   `git clone <url> && git checkout <sha>` + build command. Pin the commit; never
   "latest".
4. **Threading mode, stated explicitly** — single-thread (`RAYON_NUM_THREADS=1`
   / feature off) vs N-thread, and the thread count. Never compare single-thread
   A against multi-thread B. Show both modes when a crate offers both.
5. **IO is excluded from the timed region** — load corpus bytes/pixels into RAM
   *before* the measured loop; decode from `&[u8]`, encode into `Vec<u8>`; no
   file open/read/write inside the timed closure. Consume the output (hash/sum)
   so it isn't optimized away.
6. **Apples-to-apples inputs** — same images, same dimensions, same pixel format,
   same quality/effort target across all contenders; say so.
7. **The right chart** (see §7) plus a one-line statement of the decision it
   supports.

zenbench output modes to use:

| Want | Mode |
|------|------|
| sorted throughput bar chart in the terminal | zenbench CLI (`sort_by_speed`) |
| self-contained SVG report | `--format=html` (`to_html()`) |
| standalone SVG charts | `charts` feature (charts-rs) |
| embeddable chart image URLs | `quickchart` module |
| paired A/B delta with CI | zenbench's paired-difference stats |

(zenbench does not produce violin/PDF/regression plots itself — for those, export the
raw per-call samples and plot them with your tool of choice.)

---

## 7. Choosing the chart (for developer decisions)

| Question a developer is asking | Chart | Notes |
|--------------------------------|-------|-------|
| "Which is fastest?" | horizontal **bar**, sorted by throughput (MP/s or MB/s) | one bar per contender; separate series for 1-thread vs N-thread |
| "Speed vs quality/size (codecs)?" | **RD / Pareto scatter**: x = bpp or bytes, y = SSIMULACRA2 / butteraugli / zensim | one line per codec swept across quality; show the frontier |
| "Is the A/B delta real / how noisy?" | **violin** or PDF of per-call times; or paired-difference CI | distribution beats a single mean |
| "How does it scale with image size?" | **line/grouped bar**, x = pixels (log) | fit `total = α + β·pixels`; report intercept (fixed overhead) AND slope |
| "Memory?" | reported from heaptrack / `time -v`, never extrapolated | measure each size |

Avoid pie charts, 3D, and dual-axis plots — they obscure the comparison.

---

## 8. Keeping the README from drifting

READMEs rot silently, because the thing that changes is the code, not the file.
The footer rollout makes this invisible to `git log README.md`: every README gets
a fresh commit date while its prose is untouched. `scripts/readme-drift.sh`
hashes only the text *above* the footer, so it reports the last time the README
actually said something new, plus what has landed since.

```sh
zenutils/scripts/readme-drift.sh ~/work/zen        # worst-first
```

Read the `RSFILES` column first: a high count of changed `.rs` files against an
old `BODY_LAST` means the README is describing an API that has moved. `COMMITS`
alone is noisy (releases, CI, lockfiles); changed source files are the signal.

**The gate: reconcile the README at release time, not "later".** Before tagging,
diff the CHANGELOG entries added since `BODY_LAST` against the README body and
fix what no longer matches. That is already a checklist item below; the drift
script is how you find the crates where it was skipped.

Two failure modes this catches, both observed in this tree:

- A README that never mentions a subsystem the repo grew. Grep the README for
  every crate name under `crates/` and every top-level module — a zero hit for
  something that ships is a gap, not a style choice.
- A published crate that never adopted the conventions at all: no badge row, no
  `README.crates.md`, no footer. Those don't show as drift because there is
  nothing to drift from. `scripts/check-crosslink-targets.sh` plus a `grep -L`
  for the footer heading finds them.

Do not "fix" drift by deleting the stale claim and leaving nothing. Replace it
with what is true now, or move it to `docs/` — a shrinking README that stops
answering the reader's three questions is a regression, not cleanup.

---

## 9. Per-crate checklist

- [ ] H1 badge row matches §2 (flat-square, correct order, no `branch=`).
- [ ] One-sentence intro + facts line (§4a) + **Quick start** using the one-shot
      fn (§5) — all on the first screen.
- [ ] **Status** section: maturity label + an explicit "Not supported" list (§4b).
- [ ] No disparagement of other projects; comparisons framed as our needs (§4c).
- [ ] Images carry real alt text and render on both GitHub themes (§4d).
- [ ] One-shot fn added (additive), feature-gated, with a doctest.
- [ ] Body reflects the **current** API — reconciled against CHANGELOG entries and
      GitHub releases since the last README overhaul (docs lie; trace source).
- [ ] Benchmarks (if any) follow §6 and link to `benchmarks/…md`; heavy tables
      wrapped in `crates.io:skip` markers.
- [ ] Crosslink footer rendered with `--self` (§3), placed last, and
      `check-crosslink-targets.sh` is clean.
- [ ] `readme-drift.sh` shows no unexplained gap for this crate (§8).
- [ ] `README.crates.md` regenerated; `readme = "README.crates.md"` in Cargo.toml.
- [ ] `cargo semver-checks` clean for the intended bump.
