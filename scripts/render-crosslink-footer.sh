#!/usr/bin/env sh
# Render the canonical Imazen ecosystem crosslink footer from docs/zen-crates.tsv.
#
# Usage:
#   scripts/render-crosslink-footer.sh [--self CRATE] [--max-tier N] [--all] [--tsv PATH]
#
# --self CRATE   bold the current crate in the list and omit its own link-def
#                (so a crate doesn't self-link in its own footer).
# --max-tier N   include crates with Support Tier <= N (default: 2, curated Tier 1+2).
# --all          shorthand for --max-tier 4 (all active crates in registry).
# --tsv PATH     registry path (default: docs/zen-crates.tsv next to this script).
#
# Emits a Markdown block to stdout: a "## Part of the Imazen Ecosystem" table
# (curated Tier 1 + Tier 2 crates by default), catalog + All Products Pack links,
# profile links, and link-reference definitions.
#
#   scripts/render-crosslink-footer.sh --self zenpng | scripts/splice-footer.sh README.md
set -eu

SELF=""
MAX_TIER=2
HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
TSV="$HERE/../docs/zen-crates.tsv"
while [ $# -gt 0 ]; do
  case "$1" in
    --self)     SELF="$2"; shift 2 ;;
    --max-tier) MAX_TIER="$2"; shift 2 ;;
    --all)      MAX_TIER=4; shift ;;
    --tsv)      TSV="$2"; shift 2 ;;
    -h|--help)  sed -n '2,18p' "$0"; exit 0 ;;
    *) echo "unknown arg: $1" >&2; exit 2 ;;
  esac
done
[ -f "$TSV" ] || { echo "registry not found: $TSV" >&2; exit 1; }

awk -F'\t' -v self="$SELF" -v max_tier="$MAX_TIER" '
  function append_row(row, tok) {
    items[row] = items[row] (items[row]=="" ? "" : SEP) tok
  }
  BEGIN {
    SEP = " \xC2\xB7 "
    row_label["codecs"]      = "**Codecs** \xC2\xB9"
    row_label["internals"]   = "Internals & compression"
    row_label["processing"]  = "Processing & color"
    row_label["pipeline"]    = "Pipeline, metrics & ML"
    row_label["foundations"] = "Rust foundations"
  }
  /^#/ || NF < 3 { next }
  {
    name = $1; grp = $2; repo = $3
    tier = (NF >= 5 && $5 ~ /^[0-9]+$/) ? ($5 + 0) : 1
    if (grp == "products") next
    if (tier > max_tier && name != self) next

    row = ""
    if (grp == "codecs") row = "codecs"
    else if (grp == "internals" || grp == "compression") row = "internals"
    else if (grp == "process" || grp == "color") row = "processing"
    else if (grp == "framework" || grp == "metrics" || grp == "ml" || grp == "corpora") row = "pipeline"
    else if (grp == "tools") row = "foundations"
    else next

    token = (name == self ? "**" name "**" : "[" name "]")
    append_row(row, token)
    if (name != self) defs = defs "[" name "]: " repo "\n"
  }
  END {
    print "## Part of the Imazen Ecosystem"
    print ""
    print "| | |"
    print "|:--|:--|"
    nrows = split("codecs internals processing pipeline foundations", ord, " ")
    for (i = 1; i <= nrows; i++) {
      r = ord[i]
      if (items[r] != "") print "| " row_label[r] " | " items[r] " |"
    }
    print "| Products & catalog | [Imageflow] ([.NET][imageflow-dotnet]" SEP "[Node][imageflow-node]" SEP "[Go][imageflow-go])" SEP "[Imageflow Server]" SEP "[ImageResizer] (C#)" SEP "[All 80+ crates & support tiers](https://www.imazen.io/open-source)" SEP "[All Products Pack](https://www.imazen.io/pricing) |"
    print ""
    print "<sub>\xC2\xB9 100% safe, pure-Rust codecs</sub>"
    print ""
    print "[Imazen Open Source](https://www.imazen.io/open-source)" SEP "[All Products Pack ($1+)](https://www.imazen.io/pricing)" SEP "[@imazen](https://github.com/imazen)" SEP "[@lilith](https://github.com/lilith)" SEP "[lib.rs/~lilith](https://lib.rs/~lilith)"
    print ""
    printf "%s", defs
    print "[Imageflow]: https://github.com/imazen/imageflow"
    print "[Imageflow Server]: https://github.com/imazen/imageflow-dotnet-server"
    print "[ImageResizer]: https://github.com/imazen/resizer"
    print "[imageflow-dotnet]: https://github.com/imazen/imageflow-dotnet"
    print "[imageflow-node]: https://github.com/imazen/imageflow-node"
    print "[imageflow-go]: https://github.com/imazen/imageflow-go"
  }
' "$TSV"
