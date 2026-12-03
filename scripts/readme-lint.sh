#!/usr/bin/env bash
# Check every zen-native README against docs/readme-conventions.md.
#
#   scripts/readme-lint.sh [ROOT ...]        (default: the dirs above zenutils)
#
# Mechanical checks only — it verifies structure, never judges prose. One line
# per README with the checks it fails, then a summary of which check fails most
# often (that is the one worth a batch fix).
#
#   BADGE     H1/header lacks the flat-square badge row (section 2)
#   NOBRANCH  CI workflow badge omits branch=main/branch=master (section 2)
#   FACTS     no facts/spec line under the intro (section 4a)
#   STATUS    no Status section stating maturity/support tier (section 4b)
#   QUICK     no Quick start section (section 4)
#   LICENSE   no ## License / ## License & Support section
#   RELLIC    relative LICENSE-* link that 404s on crates.io
#   FOOTER    no crosslink footer (section 3)
#   STALE     footer differs from what the registry renders today (section 3)
#   BEHIND    working-tree README differs from origin; fetch before trusting STALE
#   CRATES    no README.crates.md beside a published crate's README (section 1)
#   RDME      Cargo.toml does not point readme= at README.crates.md (section 1)
#   LONG      over 400 lines; depth belongs in docs/ (section 4e)
set -uo pipefail
HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
roots=("$@"); [ ${#roots[@]} -eq 0 ] && roots=("$(cd "$HERE/../.." && pwd)")
declare -A tally
total=0; clean=0; internal=0

for root in "${roots[@]}"; do
  while IFS= read -r readme; do
    case "$readme" in *--*/*|*/target/*|*/node_modules/*|*/_dbg/*|*/retired/*) continue ;; esac
    dir=$(dirname "$readme")
    # zen-native only: must have a Cargo.toml with a package name
    self=$(awk '/^\[package\]/{p=1;next} /^\[/{p=0} p&&/^name *=/{gsub(/.*= *"|"/,"");print;exit}' \
             "$dir/Cargo.toml" 2>/dev/null)
    [ -n "$self" ] || continue
    # Internal crates (publish = false) have no public landing page.
    if grep -qE '^publish *= *false' "$dir/Cargo.toml" 2>/dev/null; then
      internal=$((internal+1)); continue
    fi
    total=$((total+1)); f=()

    head -15 "$readme" | grep -qE 'img\.shields\.io.*flat-square' || f+=(BADGE)
    if head -15 "$readme" | grep -qE 'img\.shields\.io/github/actions/workflow/status/'; then
      head -15 "$readme" | grep -qE 'img\.shields\.io/github/actions/workflow/status/[^)]*branch=(main|master)' || f+=(NOBRANCH)
    fi
    head -30 "$readme" | grep -qEi 'no_std|forbid\(unsafe_code\)|100% safe|MSRV|unsafe|imazen\.io/badges/' || f+=(FACTS)
    grep -qiE '^#+ +status\b' "$readme" || f+=(STATUS)
    grep -qiE '^#+ +(quick ?start|install)' "$readme" || f+=(QUICK)
    grep -qiE '^## +license\b' "$readme" || f+=(LICENSE)
    grep -qE '\]\(LICENSE-[A-Za-z0-9._-]+\)' "$readme" && f+=(RELLIC)
    if grep -qE '^## (Image tech I maintain|Part of the Imazen Ecosystem)' "$readme"; then
      top=$(git -C "$dir" rev-parse --show-toplevel 2>/dev/null)
      behind=0
      if [ -n "$top" ]; then
        db=$(git -C "$top" symbolic-ref --quiet --short refs/remotes/origin/HEAD 2>/dev/null)
        db=${db#origin/}; [ -n "$db" ] || db=main
        rel=${readme#$top/}
        if git -C "$top" cat-file -e "origin/$db:$rel" 2>/dev/null; then
          git -C "$top" show "origin/$db:$rel" 2>/dev/null | cmp -s - "$readme" || behind=1
        fi
      fi
      if [ "$behind" -eq 1 ]; then
        f+=(BEHIND)
      else
        tmp="$readme.lint.tmp"; cp "$readme" "$tmp"
        sh "$HERE/render-crosslink-footer.sh" --self "$self" \
          | sh "$HERE/splice-footer.sh" "$tmp" >/dev/null 2>&1
        cmp -s "$readme" "$tmp" || f+=(STALE)
        rm -f "$tmp"
      fi
    else
      f+=(FOOTER)
    fi
    [ -f "$dir/README.crates.md" ] || f+=(CRATES)
    grep -qE '^readme *= *"README\.crates\.md"' "$dir/Cargo.toml" || f+=(RDME)
    [ "$(grep -c . "$readme")" -gt 400 ] && f+=(LONG)

    if [ ${#f[@]} -eq 0 ]; then clean=$((clean+1)); continue; fi
    for k in "${f[@]}"; do tally[$k]=$(( ${tally[$k]:-0} + 1 )); done
    printf "%-22s %s\n" "$self" "${f[*]}"
  done < <(find "$root" -maxdepth 4 -name 'README.md' -not -path '*/target/*' \
             -not -path '*/node_modules/*' -not -path '*/.git/*' \
             -not -path '*/_dbg/*' -not -path '*/retired/*' 2>/dev/null | sort)
done

echo "---"
printf "%d publishable READMEs checked, %d fully clean (%d internal crates skipped)\n" "$total" "$clean" "$internal"
for k in "${!tally[@]}"; do printf "%6d  %s\n" "${tally[$k]}" "$k"; done | sort -rn
