#!/usr/bin/env python3
"""check-leaks.py — static Rust memory & resource leak screening.

Advisory by default (exit 0). Scans tracked `.rs` files in a repository for
the five leak classes that `#![forbid(unsafe_code)]` does not prevent:

  EXPLICIT_LEAK        mem::forget, Box/Vec/String::leak, ManuallyDrop::new,
                       Box/Rc/Arc::into_raw (notes whether an explicit
                       #[allow(clippy::...)] justification is present)
  UNBOUNDED_STATIC     mutable global/thread-local container (Mutex/RwLock/
                       RefCell/DashMap wrapping HashMap/BTreeMap/HashSet/Vec/
                       VecDeque/SlotMap/Slab) without an obvious cap/eviction
  RC_CYCLE_CANDIDATE   Rc<RefCell/Mutex/RwLock/Cell<...>> potential reference
                       cycle
  ARC_CYCLE_CANDIDATE  Arc<Mutex/RwLock<...>> in struct/type definitions
                       (informational; review for self-referential graphs)
  UNJOINED_THREAD      std::thread::spawn / Builder::spawn whose JoinHandle is
                       discarded or never joined in the file, or cached global
                       rayon::ThreadPool
  SLOTMAP_NO_REMOVE    crate uses SlotMap/Slab with .insert() and zero
                       .remove()/.clear()/.retain()/.drain() callers, or
                       defines a container .free() method with zero callers

Comments, string literals, and `#[cfg(test)]` blocks are parsed cleanly so doc
mentions never trigger false positives and prod vs test sites stay distinct.

Usage:
  check-leaks.py [ROOT]                 advisory report (exit 0 always)
  check-leaks.py --root ROOT --strict   exit 1 on unallowed prod findings
  check-leaks.py ROOT --quiet           hide test, allowed, and info findings
  check-leaks.py ROOT --prod-only       skip test files and #[cfg(test)] blocks
  check-leaks.py ROOT --json            machine-readable JSON output
"""
import argparse
import collections
import json
import os
import re
import subprocess
import sys

SKIP_DIRS = {
    ".git", ".jj", "target", "node_modules", "vendor",
    "__pycache__", ".cargo", "dist", "build", ".quality-kit",
}

TEST_DIR_PARTS = {"tests", "benches", "examples", "fuzz"}

# High-signal classes that fail `--strict` when in prod and not explicitly allowed.
STRICT_CLASSES = {
    "EXPLICIT_LEAK",
    "UNBOUNDED_STATIC",
    "UNJOINED_THREAD",
    "SLOTMAP_NO_REMOVE",
    "RC_CYCLE_CANDIDATE",
}

# Explicit leak APIs: (regex, canonical label)
EXPLICIT_LEAK_PATTERNS = [
    (re.compile(r"\b(?:(?:std|core)::)?mem::forget\b"), "mem::forget"),
    (re.compile(r"\b(?:(?:std|alloc)::boxed::)?Box::leak\b"), "Box::leak"),
    (re.compile(r"\b(?:(?:std|alloc)::vec::)?Vec::leak\b"), "Vec::leak"),
    (re.compile(r"\b(?:(?:std|alloc)::string::)?String::leak\b"), "String::leak"),
    (re.compile(r"\b(?:(?:std|core)::mem::)?ManuallyDrop::new\b"), "ManuallyDrop::new"),
    (re.compile(r"\b(?:(?:std|alloc)::boxed::)?Box::into_raw\b"), "Box::into_raw"),
    (re.compile(r"\b(?:(?:std|alloc)::rc::)?Rc::into_raw\b"), "Rc::into_raw"),
    (re.compile(r"\b(?:(?:std|alloc)::sync::)?Arc::into_raw\b"), "Arc::into_raw"),
]
IMPORTED_FORGET_RE = re.compile(
    r"\buse\s+(?:std|core)::mem::(?:\{[^}]*\bforget\b[^}]*\}|forget\b)"
)
BARE_FORGET_RE = re.compile(r"(?<![.\w:])forget\s*\(")

ALLOW_LEAK_RE = re.compile(
    r"#!?\[\s*allow\s*\([^)]*"
    r"(?:clippy::mem_forget|clippy::disallowed_methods|mem_forget|disallowed_methods)"
    r"[^)]*\)\s*\]"
)

MUT_WRAPPER_RE = re.compile(r"\b(?:Mutex|RwLock|RefCell|DashMap)\b")
GROWABLE_CONT_RE = re.compile(
    r"\b(?:HashMap|BTreeMap|HashSet|BTreeSet|VecDeque|Vec|SlotMap|HopSlotMap|"
    r"DenseSlotMap|SecondaryMap|Slab|DashMap|IndexMap)\b"
)
BOUNDED_HINT_RE = re.compile(
    r"\b(?:LruCache|Lru|Bounded|RingBuffer|RingBuf|MAX_[A-Z0-9_]+|"
    r"CACHE_CAP|CACHE_LIMIT|CACHE_SIZE|MAX_ENTRIES|MAX_CACHE)\b"
)
EVICTION_CALL_RE = re.compile(
    r"\.(?:remove|clear|retain|drain|pop_front|pop_back|pop|truncate|evict|shrink_to)\s*\("
)

RC_CYCLE_RE = re.compile(
    r"\b(?:(?:std|alloc)::rc::)?Rc\s*<\s*(?:[A-Za-z0-9_:]+::)?(?:RefCell|Mutex|RwLock|Cell)\s*<"
)
ARC_CYCLE_RE = re.compile(
    r"\b(?:(?:std|alloc)::sync::)?Arc\s*<\s*(?:[A-Za-z0-9_:]+::)?(?:Mutex|RwLock)\s*<"
)

THREAD_SPAWN_RE = re.compile(
    r"\b(?:(?:std::)?thread::spawn\s*\(|thread::Builder::new\s*\(\))"
)
BUILDER_SPAWN_RE = re.compile(r"\.spawn\s*\(")
JOIN_CALL_RE = re.compile(r"\.join\s*\(|JoinHandle")
DISCARD_SPAWN_RE = re.compile(
    r"^\s*(?:let\s+_\s*=\s*)?(?:(?:std::)?thread::spawn\s*\()"
)
CACHED_POOL_RE = re.compile(
    r"\b(?:ThreadPoolBuilder|rayon::ThreadPool)\b"
)
STATIC_SYNC_RE = re.compile(
    r"(?<!')\bstatic\b|\b(?:OnceLock|LazyLock|Lazy<|OnceCell|lazy_static!|thread_local!)"
)

SLOTMAP_TYPE_RE = re.compile(
    r"\b(?:SlotMap|HopSlotMap|DenseSlotMap|Slab)\s*<"
)
SLOTMAP_INSERT_RE = re.compile(r"\.insert(?:_with_key)?\s*\(")
SLOTMAP_REMOVE_RE = re.compile(
    r"\.(?:remove|clear|retain|drain|take|free)\s*\("
)
STRUCT_DEF_RE = re.compile(r"\bstruct\s+([A-Z][A-Za-z0-9_]*)\b")
REMOVAL_METHOD_DEF_RE = re.compile(
    r"\bfn\s+(free|remove|clear|retain|drain|take)\s*\(\s*&mut\s+self\b"
)

CFG_TEST_RE = re.compile(r"#\s*\[\s*cfg\s*\(\s*(?:test|all\([^)]*\btest\b[^)]*\))\s*\)\s*\]")


def repo_root(path):
    try:
        p = subprocess.run(
            ["git", "-C", path, "rev-parse", "--show-toplevel"],
            capture_output=True, text=True, timeout=10,
        )
        if p.returncode == 0 and p.stdout.strip():
            return os.path.abspath(p.stdout.strip())
    except Exception:
        pass
    return os.path.abspath(path)


def list_rs_files(root):
    """Return sorted repo-relative paths of tracked .rs files (or walk fallback)."""
    files = []
    try:
        p = subprocess.run(
            ["git", "-C", root, "ls-files", "*.rs"],
            capture_output=True, text=True, timeout=15,
        )
        if p.returncode == 0 and p.stdout.strip():
            for rel in p.stdout.splitlines():
                rel = rel.strip()
                if not rel:
                    continue
                parts = rel.replace("\\", "/").split("/")
                if any(part in SKIP_DIRS for part in parts):
                    continue
                full = os.path.join(root, rel)
                if os.path.isfile(full):
                    files.append(rel)
            if files:
                return sorted(set(files))
    except Exception:
        pass

    for base, dirs, fnames in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for f in fnames:
            if f.endswith(".rs"):
                rel = os.path.relpath(os.path.join(base, f), root)
                files.append(rel)
    return sorted(files)


def is_test_path(rel):
    parts = rel.replace("\\", "/").split("/")
    if any(p in TEST_DIR_PARTS for p in parts[:-1]):
        return True
    name = parts[-1]
    if name.endswith("_test.rs") or name.endswith("_tests.rs") or name == "tests.rs":
        return True
    return False


def strip_rust_comments_and_strings(src):
    """Replace Rust comments and string/char literals with spaces, preserving newlines.

    Preserves line count 1:1 so every regex match maps to the exact 1-based line.
    """
    out = []
    i = 0
    n = len(src)
    while i < n:
        ch = src[i]
        # Line comment
        if ch == "/" and i + 1 < n and src[i + 1] == "/":
            while i < n and src[i] != "\n":
                out.append(" ")
                i += 1
            continue
        # Nested block comment
        if ch == "/" and i + 1 < n and src[i + 1] == "*":
            depth = 1
            out.append("  ")
            i += 2
            while i < n and depth > 0:
                if src[i] == "/" and i + 1 < n and src[i + 1] == "*":
                    depth += 1
                    out.append("  ")
                    i += 2
                elif src[i] == "*" and i + 1 < n and src[i + 1] == "/":
                    depth -= 1
                    out.append("  ")
                    i += 2
                elif src[i] == "\n":
                    out.append("\n")
                    i += 1
                else:
                    out.append(" ")
                    i += 1
            continue
        # Raw string: r"...", r#"..."#, br#"..."#, cr#"..."#
        if ch in ("r", "b", "c"):
            j = i
            if ch in ("b", "c") and j + 1 < n and src[j + 1] == "r":
                j += 1
            if src[j] == "r":
                k = j + 1
                hashes = 0
                while k < n and src[k] == "#":
                    hashes += 1
                    k += 1
                if k < n and src[k] == '"':
                    # Only treat as raw string if not preceded by identifier char
                    if i == 0 or not (src[i - 1].isalnum() or src[i - 1] == "_"):
                        end_delim = '"' + ("#" * hashes)
                        out.append(" " * (k + 1 - i))
                        i = k + 1
                        while i < n:
                            if src.startswith(end_delim, i):
                                out.append(" " * len(end_delim))
                                i += len(end_delim)
                                break
                            out.append("\n" if src[i] == "\n" else " ")
                            i += 1
                        continue
            # Byte/c string: b"...", c"..."
            if ch in ("b", "c") and i + 1 < n and src[i + 1] == '"':
                if i == 0 or not (src[i - 1].isalnum() or src[i - 1] == "_"):
                    out.append("  ")
                    i += 2
                    while i < n:
                        if src[i] == "\\" and i + 1 < n:
                            out.append("\n" if src[i + 1] == "\n" else "  ")
                            i += 2
                        elif src[i] == '"':
                            out.append(" ")
                            i += 1
                            break
                        elif src[i] == "\n":
                            out.append("\n")
                            i += 1
                        else:
                            out.append(" ")
                            i += 1
                    continue
        # Regular string literal
        if ch == '"':
            out.append(" ")
            i += 1
            while i < n:
                if src[i] == "\\" and i + 1 < n:
                    if src[i + 1] == "\n":
                        out.append(" \n")
                    else:
                        out.append("  ")
                    i += 2
                elif src[i] == '"':
                    out.append(" ")
                    i += 1
                    break
                elif src[i] == "\n":
                    out.append("\n")
                    i += 1
                else:
                    out.append(" ")
                    i += 1
            continue
        # Char literal (avoid lifetimes like `'a` or `'static`)
        if ch == "'":
            if i + 2 < n and src[i + 1] == "\\":
                # Escaped char literal like `'\''` or `'\x7f'` or `'\u{...}'`
                k = i + 2
                while k < n and k < i + 12 and src[k] not in ("'", "\n"):
                    k += 1
                if k < n and src[k] == "'":
                    out.append(" " * (k + 1 - i))
                    i = k + 1
                    continue
            elif i + 2 < n and src[i + 2] == "'" and src[i + 1] != "\n":
                out.append("   ")
                i += 3
                continue
        out.append(ch)
        i += 1
    return "".join(out)


def compute_test_lines(stripped_lines, file_is_test):
    """Return a list of bools marking whether each 0-based line is in test scope."""
    n = len(stripped_lines)
    if file_is_test:
        return [True] * n
    is_test = [False] * n
    depth = 0
    pending_cfg_test = False
    test_start_depth = None

    for idx, line in enumerate(stripped_lines):
        if test_start_depth is not None:
            is_test[idx] = True
            depth += line.count("{") - line.count("}")
            if depth <= test_start_depth:
                test_start_depth = None
            continue

        if CFG_TEST_RE.search(line):
            pending_cfg_test = True
            is_test[idx] = True
            # Check if item opens on the same line
            opens = line.count("{")
            closes = line.count("}")
            if opens > closes:
                test_start_depth = depth
                depth += opens - closes
                pending_cfg_test = False
            elif ";" in line and opens == 0:
                pending_cfg_test = False
            continue

        if pending_cfg_test:
            is_test[idx] = True
            stripped = line.strip()
            opens = line.count("{")
            closes = line.count("}")
            if opens > 0:
                if opens > closes:
                    test_start_depth = depth
                depth += opens - closes
                pending_cfg_test = False
            elif ";" in stripped:
                # e.g., `#[cfg(test)] mod tests;` or `#[cfg(test)] use ...;`
                pending_cfg_test = False
            else:
                depth += opens - closes
            continue

        depth += line.count("{") - line.count("}")
    return is_test


def has_nearby_allow(raw_lines, line_idx, file_has_crate_allow):
    if file_has_crate_allow:
        return True
    # Scan up to 15 lines above for #[allow(clippy::mem_forget / disallowed_methods)]
    start = max(0, line_idx - 15)
    for j in range(line_idx, start - 1, -1):
        if ALLOW_LEAK_RE.search(raw_lines[j]):
            return True
    return False


def nearest_crate_dir(root, rel):
    cur = os.path.dirname(os.path.join(root, rel))
    root_abs = os.path.abspath(root)
    while True:
        if os.path.isfile(os.path.join(cur, "Cargo.toml")):
            return os.path.relpath(cur, root_abs)
        if os.path.abspath(cur) == root_abs or os.path.dirname(cur) == cur:
            return "."
        cur = os.path.dirname(cur)


def scan_file(root, rel):
    full = os.path.join(root, rel)
    try:
        with open(full, encoding="utf-8", errors="replace") as fh:
            raw = fh.read()
    except OSError:
        return [], {}

    raw_lines = raw.splitlines()
    stripped = strip_rust_comments_and_strings(raw)
    stripped_lines = stripped.splitlines()
    if len(stripped_lines) < len(raw_lines):
        stripped_lines.extend([""] * (len(raw_lines) - len(stripped_lines)))

    file_is_test = is_test_path(rel)
    test_mask = compute_test_lines(stripped_lines, file_is_test)
    file_has_crate_allow = bool(
        re.search(
            r"#!\[\s*allow\s*\([^)]*(?:clippy::mem_forget|clippy::disallowed_methods)",
            stripped,
        )
    )
    imports_forget = bool(IMPORTED_FORGET_RE.search(stripped))
    file_has_eviction = bool(EVICTION_CALL_RE.search(stripped))
    file_has_bounded_hint = bool(BOUNDED_HINT_RE.search(stripped))
    file_has_join = bool(JOIN_CALL_RE.search(stripped))

    findings = []

    def add(kind, line_idx, symbol, detail, allowed=False, severity="warn"):
        scope = "test" if test_mask[line_idx] else "prod"
        snippet = raw_lines[line_idx].strip()[:120]
        findings.append({
            "kind": kind,
            "severity": severity,
            "scope": scope,
            "file": rel,
            "line": line_idx + 1,
            "symbol": symbol,
            "allowed": allowed,
            "detail": detail,
            "snippet": snippet,
        })

    # 1. Explicit leak APIs
    for idx, line in enumerate(stripped_lines):
        for pat, label in EXPLICIT_LEAK_PATTERNS:
            if pat.search(line):
                allowed = has_nearby_allow(raw_lines, idx, file_has_crate_allow)
                add(
                    "EXPLICIT_LEAK",
                    idx,
                    label,
                    f"explicit leak API `{label}`"
                    + (" (allowed)" if allowed else " (no #[allow])"),
                    allowed=allowed,
                    severity="info" if allowed else "warn",
                )
        if imports_forget and BARE_FORGET_RE.search(line):
            # Avoid double-counting `mem::forget`
            if "mem::forget" not in line and not line.strip().startswith("use "):
                allowed = has_nearby_allow(raw_lines, idx, file_has_crate_allow)
                add(
                    "EXPLICIT_LEAK",
                    idx,
                    "mem::forget",
                    "explicit leak API `forget(...)` (imported)"
                    + (" (allowed)" if allowed else " (no #[allow])"),
                    allowed=allowed,
                    severity="info" if allowed else "warn",
                )

    # 2. Unbounded statics & thread_local! mutable containers
    i = 0
    n = len(stripped_lines)
    while i < n:
        line = stripped_lines[i]
        m_static = re.search(r"\bstatic\s+(?:mut\s+)?([A-Z0-9_a-z]+)\b", line)
        m_tl = re.search(r"\bthread_local!\s*\{", line)
        if m_static or m_tl:
            start = i
            # Gather statement block up to ';' or matching '}' (max 20 lines)
            buf = [line]
            end = i
            if m_tl:
                depth = line.count("{") - line.count("}")
                while end + 1 < n and depth > 0 and (end - start) < 25:
                    end += 1
                    buf.append(stripped_lines[end])
                    depth += stripped_lines[end].count("{") - stripped_lines[end].count("}")
            else:
                while end + 1 < n and ";" not in stripped_lines[end] and (end - start) < 12:
                    end += 1
                    buf.append(stripped_lines[end])
            chunk = " ".join(buf)
            if MUT_WRAPPER_RE.search(chunk) and GROWABLE_CONT_RE.search(chunk):
                if not BOUNDED_HINT_RE.search(chunk):
                    sym = m_static.group(1) if m_static else "thread_local!"
                    if not (file_has_bounded_hint and file_has_eviction):
                        detail = (
                            f"mutable static/thread_local container `{sym}` "
                            + ("(eviction present in file; verify cap)"
                               if file_has_eviction
                               else "(no cap or eviction found in file)")
                        )
                        add(
                            "UNBOUNDED_STATIC",
                            start,
                            sym,
                            detail,
                            allowed=False,
                            severity="info" if file_has_eviction else "warn",
                        )
            i = end + 1
            continue
        i += 1

    # 3. Rc / Arc + interior mutability cycle candidates
    in_type_def = False
    type_depth = 0
    for idx, line in enumerate(stripped_lines):
        if RC_CYCLE_RE.search(line):
            add(
                "RC_CYCLE_CANDIDATE",
                idx,
                "Rc<RefCell/Mutex>",
                "Rc with interior mutability (potential reference cycle)",
                severity="warn",
            )
        if re.search(r"\b(?:struct|enum|type)\s+[A-Za-z_]\w*", line):
            in_type_def = True
            type_depth = 0
        if in_type_def:
            if ARC_CYCLE_RE.search(line):
                add(
                    "ARC_CYCLE_CANDIDATE",
                    idx,
                    "Arc<Mutex/RwLock>",
                    "Arc with interior mutability in type definition (review for cycles)",
                    severity="info",
                )
            type_depth += line.count("{") - line.count("}")
            if (type_depth <= 0 and ("}" in line or ";" in line)):
                in_type_def = False

    # 4. Unjoined threads / cached global rayon::ThreadPool
    for idx, line in enumerate(stripped_lines):
        if THREAD_SPAWN_RE.search(line):
            if DISCARD_SPAWN_RE.search(line) or not file_has_join:
                add(
                    "UNJOINED_THREAD",
                    idx,
                    "thread::spawn",
                    "thread spawn with discarded or unjoined JoinHandle in file",
                    severity="warn",
                )
        if CACHED_POOL_RE.search(line):
            # Look in a small window around this line for static/OnceLock/LazyLock
            win_start = max(0, idx - 6)
            win_end = min(n, idx + 4)
            window = "\n".join(stripped_lines[win_start:win_end])
            if STATIC_SYNC_RE.search(window):
                add(
                    "UNJOINED_THREAD",
                    idx,
                    "rayon::ThreadPool",
                    "global/cached rayon ThreadPool (lives for process lifetime)",
                    severity="warn",
                )

    # 5. Crate-level SlotMap/Slab container analysis (prod lines only)
    prod_lines = [
        (idx + 1, line)
        for idx, (line, is_t) in enumerate(zip(stripped_lines, test_mask))
        if not is_t
    ]
    prod_text = "\n".join(line for _, line in prod_lines)
    slotmap_lines = [
        ln for ln, line in prod_lines if SLOTMAP_TYPE_RE.search(line)
    ]

    # Identify wrapper structs whose body directly holds a SlotMap/Slab field
    # and the removal methods defined in `impl <Struct>`.
    slotmap_wrappers = {}
    cur_struct = None
    cur_struct_line = 0
    cur_depth = 0
    for ln, line in prod_lines:
        m_st = STRUCT_DEF_RE.search(line)
        if m_st and "{" in line:
            cur_struct = m_st.group(1)
            cur_struct_line = ln
            cur_depth = line.count("{") - line.count("}")
            if SLOTMAP_TYPE_RE.search(line):
                slotmap_wrappers[cur_struct] = {
                    "file": rel,
                    "line": cur_struct_line,
                    "methods": set(),
                }
            if cur_depth <= 0:
                cur_struct = None
            continue
        if cur_struct is not None:
            if SLOTMAP_TYPE_RE.search(line):
                slotmap_wrappers.setdefault(
                    cur_struct,
                    {"file": rel, "line": cur_struct_line, "methods": set()},
                )
            cur_depth += line.count("{") - line.count("}")
            if cur_depth <= 0:
                cur_struct = None

    if slotmap_wrappers:
        cur_impl = None
        impl_depth = 0
        for _, line in prod_lines:
            if cur_impl is None:
                for sname in slotmap_wrappers:
                    if re.search(rf"\bimpl\b[^{{]*\b{re.escape(sname)}\b", line):
                        if "{" in line:
                            cur_impl = sname
                            impl_depth = line.count("{") - line.count("}")
                            break
            else:
                m_rm = REMOVAL_METHOD_DEF_RE.search(line)
                if m_rm:
                    slotmap_wrappers[cur_impl]["methods"].add(m_rm.group(1))
                impl_depth += line.count("{") - line.count("}")
                if impl_depth <= 0:
                    cur_impl = None

    crate_stats = {
        "slotmap_lines": [(rel, ln) for ln in slotmap_lines],
        "has_insert": bool(SLOTMAP_INSERT_RE.search(prod_text)),
        "has_remove": bool(SLOTMAP_REMOVE_RE.search(prod_text)),
        "slotmap_wrappers": slotmap_wrappers,
        "prod_lines": [(rel, ln, line) for ln, line in prod_lines],
    }
    return findings, crate_stats


def scan_repo(root):
    files = list_rs_files(root)
    all_findings = []
    crates = collections.defaultdict(lambda: {
        "slotmap_lines": [],
        "has_insert": False,
        "has_remove": False,
        "slotmap_wrappers": {},
        "prod_lines": [],
    })

    for rel in files:
        f_list, st = scan_file(root, rel)
        all_findings.extend(f_list)
        cdir = nearest_crate_dir(root, rel)
        c = crates[cdir]
        c["slotmap_lines"].extend(st.get("slotmap_lines", []))
        c["has_insert"] = c["has_insert"] or st.get("has_insert", False)
        c["has_remove"] = c["has_remove"] or st.get("has_remove", False)
        for sname, info in st.get("slotmap_wrappers", {}).items():
            existing = c["slotmap_wrappers"].setdefault(
                sname,
                {"file": info["file"], "line": info["line"], "methods": set()},
            )
            existing["methods"].update(info["methods"])
        c["prod_lines"].extend(st.get("prod_lines", []))

    for cdir, c in sorted(crates.items()):
        if c["slotmap_lines"] and c["has_insert"] and not c["has_remove"]:
            rel, ln = c["slotmap_lines"][0]
            all_findings.append({
                "kind": "SLOTMAP_NO_REMOVE",
                "severity": "warn",
                "scope": "prod",
                "file": rel,
                "line": ln,
                "symbol": "SlotMap/Slab",
                "allowed": False,
                "detail": (
                    f"crate `{cdir}` inserts into SlotMap/Slab with zero "
                    f".remove()/.clear()/.retain()/.drain()/.free() callers"
                ),
                "snippet": "",
            })
            continue

        # Check each SlotMap/Slab wrapper struct for dead/missing removal callers
        for sname, info in sorted(c["slotmap_wrappers"].items()):
            methods = sorted(info["methods"])
            if not methods:
                all_findings.append({
                    "kind": "SLOTMAP_NO_REMOVE",
                    "severity": "warn",
                    "scope": "prod",
                    "file": info["file"],
                    "line": info["line"],
                    "symbol": sname,
                    "allowed": False,
                    "detail": (
                        f"SlotMap/Slab wrapper `{sname}` defines no "
                        f"remove/free/clear/retain/drain method"
                    ),
                    "snippet": "",
                })
                continue

            # Collect field names / accessor tokens associated with `sname`
            field_hints = set()
            field_re = re.compile(
                rf"\b([a-z][a-z0-9_]*)\s*:\s*[^,\n;]*\b{re.escape(sname)}\b"
            )
            accessor_re = re.compile(
                rf"\bfn\s+([a-z][a-z0-9_]*)\s*\([^)]*\)\s*->[^{{]*\b{re.escape(sname)}\b"
            )
            for _, _, line in c["prod_lines"]:
                for m in field_re.finditer(line):
                    field_hints.add(m.group(1))
                for m in accessor_re.finditer(line):
                    field_hints.add(m.group(1))

            # Look for calls to any removal method outside the wrapper's own file
            # (or on an associated field/accessor anywhere in the crate).
            meth_re = re.compile(
                r"\.(?:" + "|".join(re.escape(m) for m in methods) + r")\s*\("
            )
            caller_found = False
            hint_re = (
                re.compile(r"\b(?:" + "|".join(re.escape(h) for h in field_hints) + r")\b")
                if field_hints else None
            )
            by_file = collections.defaultdict(list)
            for frel, fln, fline in c["prod_lines"]:
                by_file[frel].append((fln, fline))
            for frel, flines in by_file.items():
                if frel == info["file"]:
                    continue
                for idx_l, (_, fline) in enumerate(flines):
                    if meth_re.search(fline):
                        if hint_re is None:
                            caller_found = True
                            break
                        # Check surrounding 8 lines for the field/accessor hint
                        ctx = "\n".join(
                            flines[j][1]
                            for j in range(max(0, idx_l - 8), min(len(flines), idx_l + 2))
                        )
                        if hint_re.search(ctx):
                            caller_found = True
                            break
                if caller_found:
                    break

            if not caller_found:
                all_findings.append({
                    "kind": "SLOTMAP_NO_REMOVE",
                    "severity": "warn",
                    "scope": "prod",
                    "file": info["file"],
                    "line": info["line"],
                    "symbol": f"{sname}::{methods[0]}",
                    "allowed": False,
                    "detail": (
                        f"SlotMap/Slab wrapper `{sname}` defines "
                        f"`{'/'.join(methods)}` with zero callers found in crate `{cdir}`"
                    ),
                    "snippet": "",
                })

    all_findings.sort(key=lambda x: (x["scope"] != "prod", x["kind"], x["file"], x["line"]))
    return files, all_findings


def main():
    ap = argparse.ArgumentParser(
        description="Static Rust leak screening (advisory by default)."
    )
    ap.add_argument("pos_root", nargs="?", default=None, help="Repo root path")
    ap.add_argument("--root", dest="opt_root", default=None, help="Repo root path")
    ap.add_argument("--strict", action="store_true",
                    help="Exit 1 on unallowed prod high-signal findings")
    ap.add_argument("--quiet", action="store_true",
                    help="Hide test-scope, allowed, and informational findings")
    ap.add_argument("--prod-only", action="store_true",
                    help="Exclude test files and #[cfg(test)] blocks")
    ap.add_argument("--json", action="store_true", help="Emit JSON report")
    args = ap.parse_args()

    target = args.opt_root or args.pos_root or "."
    root = repo_root(target)
    files, findings = scan_repo(root)

    if args.prod_only:
        findings = [f for f in findings if f["scope"] == "prod"]

    strict_hits = [
        f for f in findings
        if f["scope"] == "prod"
        and f["kind"] in STRICT_CLASSES
        and not f["allowed"]
        and f["severity"] == "warn"
    ]

    display = findings
    if args.quiet:
        display = [
            f for f in findings
            if f["scope"] == "prod" and not f["allowed"] and f["severity"] != "info"
        ]

    counts = collections.Counter(
        f"{f['scope']}:{f['kind']}" for f in findings
    )

    if args.json:
        payload = {
            "root": root,
            "files_scanned": len(files),
            "strict_hits": len(strict_hits),
            "counts": dict(sorted(counts.items())),
            "findings": display if args.quiet else findings,
        }
        print(json.dumps(payload, indent=2))
    else:
        print(f"check-leaks: scanned {len(files)} .rs file(s) in {root}")
        if not display:
            extra = ""
            if args.quiet and findings:
                extra = f" ({len(findings)} test/allowed/info finding(s) hidden by --quiet)"
            print(f"  clean — 0 actionable prod findings{extra}")
        else:
            by_kind = collections.Counter(f["kind"] for f in display)
            summary_parts = ", ".join(f"{k}={v}" for k, v in sorted(by_kind.items()))
            print(f"  {len(display)} finding(s): {summary_parts}")
            for f in display:
                tag = f"[{f['scope']}/{f['severity']}]"
                print(f"  {tag:12} {f['kind']:20} {f['file']}:{f['line']}  {f['detail']}")
                if f["snippet"]:
                    print(f"               {f['snippet']}")
        print(f"  strict_hits={len(strict_hits)}")

    if args.strict and strict_hits:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
