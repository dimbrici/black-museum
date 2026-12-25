#!/usr/bin/env python3
"""Render a framework tree (Markdown skills, workflows, role docs, helpers) with uml-viewer.

uml-viewer scans code (TypeScript, Python, Rust, Zig). This framework is mostly prose, so this
adds one scanner, "framework", and hands the result to uml-viewer's own build():

  module  = one skill directory (SKILL.md plus references/templates), or one other file
  id      = <component>.<name>; component is the skill's `metadata.scope` (or `layer`) when declared,
            otherwise the file's directory under the root (skills, workflows, agents|roles, helpers)
  members = level-2 Markdown headings, YAML top-level keys, shell/Python functions,
            exported TypeScript/JavaScript functions and constants, and the files folded
            into a skill directory
  code     = a .ts/.mjs file is a module like any other; a doc beside it with the same name
            (watch.md next to watch.ts) joins the same module, and a `lib/` folder nests
            under its parent (ext/lib/store.mjs is ext.lib.store)
  edge    = a literal reference to another module: its file name, `skills/<name>`,
            a back-ticked skill name, an entry of a role card's `skills:` list, or a role card
            named by id (a back-ticked role id followed by "role card"), a Python
            import of a scanned file, or a relative
            import or `new URL("./x", import.meta.url)` in code. A file name that two
            modules share (ledger.ts beside lib/ledger.ts) is ambiguous and is no reference

Usage:
  python3 <sketch-design>/md_uml.py ROOT --uml-viewer DIR --policy P.json --out O.html [--ir IR.json] [--title T]
      [--include DIR ...]   walk only these folders under ROOT
"""

import argparse
import ast
import os
import re
import sys

EXTS = (".md", ".yaml", ".yml", ".sh", ".py", ".ts", ".mjs")
CODE_EXTS = (".ts", ".mjs")
NESTED_DIRS = ("templates", "legacy", "lib")
SKIP_FILES = {"LICENSE", "README.md", "PROVENANCE.md"}


def front_matter(text):
    m = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
    return m.group(1) if m else ""


def fm_value(fm, key):
    m = re.search(rf"^\s*{re.escape(key)}:\s*(\S.*)$", fm, re.MULTILINE)
    return m.group(1).strip().strip("'\"") if m else None


def fm_list(fm, key):
    m = re.search(rf"^{re.escape(key)}:\s*\n((?:\s+-\s+.*\n?)+)", fm + "\n", re.MULTILINE)
    if not m:
        return []
    return [re.sub(r"\s+#.*$", "", ln.split("-", 1)[1]).strip().split("#")[0].strip()
            for ln in m.group(1).splitlines() if ln.strip()]


ROLE_CARD_RE = re.compile(r"((?:`[\w-]+`(?:,\s*|\s+and\s+|,\s+and\s+)?)+)\s+role cards?\b")


def role_refs(text):
    """Role ids a text points at as role cards: back-ticked ids, listed, then "role card(s)"."""
    ids = set()
    for m in ROLE_CARD_RE.finditer(text):
        ids.update(re.findall(r"`([\w-]+)`", m.group(1)))
    return ids


def role_ids(name, text):
    """Ids a role card answers to: its file name, its front-matter `role:`, a "role named `x`"."""
    ids = {name}
    role = fm_value(front_matter(text), "role")
    if role:
        ids.add(role)
    ids.update(re.findall(r"role named `([\w-]+)`", text))
    return ids


def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def members(rel, text):
    ops = []
    for i, ln in enumerate(text.splitlines(), 1):
        if rel.endswith(".md"):
            m = re.match(r"^##\s+(.+?)\s*$", ln)
            kind = "function"
        elif rel.endswith((".yaml", ".yml")):
            m = re.match(r"^([A-Za-z_][\w-]*):", ln)
            kind = "const"
        elif rel.endswith(CODE_EXTS):
            m = re.match(r"^export\s+(?:async\s+)?(?:function\*?|const|let|class)\s+([A-Za-z_$][\w$]*)", ln)
            kind = "function"
        elif rel.endswith(".sh"):
            m = re.match(r"^([A-Za-z_][\w-]*)\s*\(\)\s*\{", ln)
            kind = "function"
        else:
            m = re.match(r"^def\s+([A-Za-z_]\w*)", ln)
            kind = "function"
        if m:
            ops.append({"name": m.group(1), "line": i, "kind": kind})
    return ops


class _Result:
    def __init__(self):
        self.classes = []
        self.sources = {}
        self.edges = []

    def edge(self, src, dst):
        self.edges.append((src, dst))


IMPORT_RE = re.compile(
    r"""(?:\bfrom\s+|\bimport\s*\(\s*|\bimport\s+|new\s+URL\(\s*)["'](\.{1,2}/[^"']+)["']""")


CODE_TOKEN_RE = re.compile(
    r"""("(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|`(?:\\.|[^`\\])*`)|//[^\n]*|/\*.*?\*/""", re.DOTALL)


def strip_comments(text):
    """Code with its // and /* */ comments removed and its strings kept.

    In code, a comment that names another file is a note, not a dependency; a string
    that names it (an import, a path handed to spawn) is one. Prose files keep all text.
    """
    return CODE_TOKEN_RE.sub(lambda m: m.group(1) or "", text)


def import_targets(rel, text):
    """Repository-relative paths that a code file imports or resolves with a relative URL."""
    here = os.path.dirname(rel)
    return {os.path.normpath(os.path.join(here, spec)).replace(os.sep, "/")
            for spec in IMPORT_RE.findall(text)}


def python_imports(text):
    """(dots, dotted name, may be a name of the package itself) of each import, at any depth."""
    try:
        tree = ast.parse(text.removeprefix("\ufeff"))
    except (SyntaxError, ValueError):
        return
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield 0, alias.name, False
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if base:
                yield node.level, base, False
            for alias in node.names:  # `from package import module`
                yield node.level, f"{base}.{alias.name}".lstrip("."), not base


def python_target(rel, dots, name, of_package, python_files):
    """The scanned file an import names: beside the importer, else the only one of that name."""
    here = os.path.dirname(rel)
    for _ in range(dots - 1):
        here = os.path.dirname(here)
    path = os.path.join(here, *name.split(".")).replace(os.sep, "/")
    candidates = [path + ".py", path + "/__init__.py"]
    if of_package:  # `from . import X`, where the package itself defines X
        candidates.append(os.path.join(here, "__init__.py").replace(os.sep, "/"))
    for candidate in candidates:
        if candidate in python_files:
            return candidate
    if dots or name.split(".")[0] in getattr(sys, "stdlib_module_names", ()):  # 3.10+
        return None
    suffix = "/" + name.replace(".", "/") + ".py"
    found = [f for f in python_files if ("/" + f).endswith(suffix)]
    return found[0] if len(found) == 1 else None


class _Walker:
    def __init__(self, root, include=None):
        self.root = os.path.abspath(root)
        self.include = include

    def files(self, exts):
        starts = [os.path.join(self.root, d) for d in self.include] if self.include else [self.root]
        for start in starts:
            yield from self._walk(start, exts)

    def _walk(self, start, exts):
        for dirpath, dirnames, filenames in os.walk(start):
            dirnames.sort()
            for fn in sorted(filenames):
                if fn.endswith(exts):
                    absf = os.path.join(dirpath, fn)
                    yield absf, os.path.relpath(absf, self.root)


def scan(root, walker=None, include=None):
    if SCANNERS_DIR:
        sys.path.insert(0, SCANNERS_DIR)
        import scanners  # uml-viewer's own module

        res = scanners.Result()
    else:
        res = _Result()
    if walker is None:
        walker = _Walker(root, include)
    modules = {}  # module id -> {file, texts:[(rel,text)], stereotype}
    tokens = {}   # reference token -> module id
    roles = {}    # role id -> role card module id
    by_path = {}  # repository-relative file path -> module id, for code imports
    ambiguous = set()
    python_files = {}  # repository-relative .py path -> module id

    for absf, rel in walker.files(EXTS):
        rel = rel.replace(os.sep, "/")
        base = os.path.basename(rel)
        if base in SKIP_FILES or any(f"/{d}/" in "/" + rel for d in ("evals", "tests", "test")):
            continue
        with open(absf, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
        parts = rel.split("/")
        if "skills" in parts and parts.index("skills") + 1 < len(parts) - 1:
            k = parts.index("skills")
            skill = parts[k + 1]
            skill_md = os.path.join(root, *parts[:k + 2], "SKILL.md")
            fm = ""
            if os.path.exists(skill_md):
                with open(skill_md, encoding="utf-8") as fh:
                    fm = front_matter(fh.read())
            layer = fm_value(fm, "scope") or fm_value(fm, "layer") or "skills"
            mid = f"{layer}.{skill}"
            mod = modules.setdefault(mid, {"file": "/".join(parts[:k + 2]) + "/SKILL.md",
                                           "texts": [], "stereotype": "skill", "name": skill})
            mod["texts"].append((rel, text))
            if rel.endswith(".py"):
                python_files[rel] = mid
            tokens["skills/" + skill] = mid
            tokens["`" + skill + "`"] = mid
            tokens["`" + skill + "/"] = mid
            tokens["\x00" + skill] = mid  # role-card list entry
            continue
        fm = front_matter(text)
        comp = fm_value(fm, "scope") or fm_value(fm, "layer") or (parts[-2] if len(parts) > 1 else "root")
        sub = parts[-3] if len(parts) > 2 and parts[-3] not in ("framework",) else None
        if sub and comp in NESTED_DIRS:
            comp = sub + "." + comp
        name = slug(os.path.splitext(base)[0].replace("_AGENT", "").replace("_WORKFLOW", ""))
        mid = f"{comp}.{name}"
        stereo = {"agents": "role", "roles": "role", "workflows": "workflow", "helpers": "runtime"}.get(comp.split(".")[0])
        if ".templates" in comp or ".legacy" in comp:
            stereo = "template"
        mod = modules.setdefault(mid, {"file": rel, "texts": [], "stereotype": stereo, "name": name})
        mod["texts"].append((rel, text))
        if rel.endswith(CODE_EXTS):
            mod["file"] = rel  # the code, not its doc, is the module's main file
        by_path[os.path.splitext(rel)[0]] = mid
        by_path[rel] = mid
        if rel.endswith(".py"):
            python_files[rel] = mid
        if tokens.get(base, mid) != mid:
            ambiguous.add(base)
        tokens[base] = mid
        if stereo == "role":
            for rid in role_ids(name, text):
                roles[rid] = mid

    for base in ambiguous:
        del tokens[base]
    tok_re = {t: re.compile(r"(?<![\w-])" + re.escape(t) + r"(?![\w-])") for t in tokens if t[0] != "\x00"}
    for mid, mod in modules.items():
        ops, seen = [], set()
        for rel, text in mod["texts"]:
            if rel != mod["file"]:
                ops.append({"name": rel.split("/", 2)[-1].split("/", 1)[-1], "line": 1, "kind": "const"})
            ops += [o for o in members(rel, text) if rel == mod["file"]]
            res.sources[rel] = text
            if rel.endswith(CODE_EXTS):
                text = strip_comments(text)
            for t, rx in tok_re.items():
                tgt = tokens[t]
                if tgt != mid and tgt not in seen and rx.search(text):
                    seen.add(tgt)
                    res.edge(mid, tgt)
            if rel.endswith(CODE_EXTS):
                for path in import_targets(rel, text):
                    tgt = by_path.get(path) or by_path.get(os.path.splitext(path)[0])
                    if tgt and tgt != mid and tgt not in seen:
                        seen.add(tgt)
                        res.edge(mid, tgt)
            if rel.endswith(".py"):
                for dots, name, of_package in python_imports(text):
                    tgt = python_files.get(python_target(rel, dots, name, of_package, python_files))
                    if tgt and tgt != mid and tgt not in seen:
                        seen.add(tgt)
                        res.edge(mid, tgt)
            for rid in role_refs(text):
                tgt = roles.get(rid)
                if tgt and tgt != mid and tgt not in seen:
                    seen.add(tgt)
                    res.edge(mid, tgt)
            for entry in fm_list(front_matter(text), "skills"):
                tgt = tokens.get("\x00" + entry.split("#")[0].strip())
                if tgt and tgt != mid and tgt not in seen:
                    seen.add(tgt)
                    res.edge(mid, tgt)
        lines = sum(t.count("\n") + 1 for _, t in mod["texts"])
        res.classes.append({"id": mid, "name": mod["name"], "ns": mid, "lang": "framework",
                            "file": mod["file"], "stereotype": mod["stereotype"],
                            "ops": ops, "lines": lines})
    return res


SCANNERS_DIR = None


def main():
    global SCANNERS_DIR
    ap = argparse.ArgumentParser()
    ap.add_argument("root")
    ap.add_argument("--uml-viewer", required=True, help="uml-viewer skill dir (has scripts/uml.py)")
    ap.add_argument("--policy", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--ir")
    ap.add_argument("--title")
    ap.add_argument("--include", action="append", help="walk only this folder under ROOT (repeatable)")
    a = ap.parse_args()
    SCANNERS_DIR = os.path.join(os.path.abspath(a.uml_viewer), "scripts")
    sys.path.insert(0, SCANNERS_DIR)
    import scanners
    import uml
    scanners.SCANNERS["framework"] = lambda root: scan(root, include=a.include)
    uml.build(a.root, os.path.abspath(a.policy), a.out, a.ir, False, True, a.title, ["framework"])


if __name__ == "__main__":
    main()
