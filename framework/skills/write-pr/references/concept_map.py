#!/usr/bin/env python3
"""Build a PR concept map, or check every mermaid block in a PR body.

  python3 concept_map.py map.json > map.md     # build the <details> block
  python3 concept_map.py --check body.md       # lint + render every mermaid block

map.json:
  {"central": "span",
   "links": [["span", "trace"], ["span", "parent link"], ["span", "span file format"]],
   "risks": {"span file format": ["Are we reinventing the wheel?", "#are-we-reinventing-the-wheel",
                                  "a second format beside OTLP"]}}

Node ids are generated (n1, n2, ...), so a term can never collide with a mermaid
keyword such as `end`, and never starts with `o` or `x` (read as an edge head).
"""
import json
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

MAX_NODES, MAX_LABEL = 8, 22
RESERVED = {"end", "graph", "flowchart", "subgraph", "style", "class", "classdef", "click",
            "linkstyle", "default", "direction", "call", "href", "interpolate"}
STYLE = """  classDef idea fill:#e6e6e6,stroke:#333,stroke-width:2px,color:#000
  classDef central fill:#9ecbff,stroke:#0b4f9c,stroke-width:4px,color:#000
  classDef risk fill:#f4b6b6,stroke:#b00,stroke-width:3px,color:#000"""


def build(spec):
    central, links, risks = spec["central"], spec["links"], spec.get("risks", {})
    terms = []
    for a, b in links:
        for t in (a, b):
            if t not in terms:
                terms.append(t)
    problems = []
    if central not in terms:
        problems.append(f"central term {central!r} is in no link")
    if len(terms) > MAX_NODES:
        problems.append(f"{len(terms)} terms; keep it to {MAX_NODES} or fewer")
    for t in terms:
        if len(t) > MAX_LABEL:
            problems.append(f"label {t!r} is {len(t)} chars; circles grow with the label, keep <= {MAX_LABEL}")
    for r, v in risks.items():
        if r not in terms:
            problems.append(f"risk {r!r} is in no link")
        if len(v) != 3 or not v[1].startswith("#"):
            problems.append(f"risk {r!r} needs [section title, '#anchor', why]")
    if problems:
        sys.exit("concept map not built:\n  " + "\n  ".join(problems))
    ids = {t: f"n{i}" for i, t in enumerate(terms, 1)}
    label = lambda t: ("⚠ " + t if t in risks else t).replace('"', "'")
    lines = ["graph LR"]
    seen = set()
    for a, b in links:
        def node(t):
            if t in seen:
                return ids[t]
            seen.add(t)
            return f'{ids[t]}(("{label(t)}"))'
        lines.append(f"  {node(a)} --- {node(b)}")
    lines.append(STYLE)
    groups = {"central": [central], "risk": [t for t in terms if t in risks and t != central]}
    groups["idea"] = [t for t in terms if t not in groups["central"] + groups["risk"]]
    if central in risks:  # a critical central term stays red, with the blue border
        groups["risk"].append(central)
    for cls, ts in groups.items():
        if ts:
            lines.append(f"  class {','.join(ids[t] for t in ts)} {cls}")
    out = ["<details><summary>Concept map</summary>", "", "```mermaid", *lines, "```", ""]
    out.append(f"Blue is the central concept ({central}). Red ⚠ marks where issues may be:")
    out.append("")
    for r, (title, anchor, why) in risks.items():
        out.append(f"- ⚠ {r}: {why}. See [{title}]({anchor}).")
    out += ["", "</details>"]
    return "\n".join(out)


def check(path):
    text = pathlib.Path(path).read_text()
    blocks = re.findall(r"^```mermaid\n(.*?)^```", text, re.DOTALL | re.MULTILINE)
    bad = 0
    for i, src in enumerate(blocks, 1):
        ids = re.findall(r"(?:^|---|-->|==>|-\.->|&)\s*([A-Za-z_][\w-]*)\s*(?=[\[\(\{>]|-|$)", src, re.MULTILINE)
        for word in ids:
            if word.lower() in RESERVED:
                print(f"block {i}: node id {word!r} is a mermaid keyword"); bad += 1
        for m in re.findall(r"(?:---|-->)([ox]\w+)", src):
            print(f"block {i}: '{m}' right after a link reads as an o/x edge head; add a space"); bad += 1
    mmdc = shutil.which("mmdc")
    cmd = [mmdc] if mmdc else (["npx", "-y", "@mermaid-js/mermaid-cli@11"] if shutil.which("npx") else None)
    if not cmd:
        print("no mmdc or npx: keyword lint only, render not checked")
    else:
        with tempfile.TemporaryDirectory() as d:
            cfg = pathlib.Path(d, "p.json")
            chrome = next((p for p in ["/opt/pw-browsers/chromium"] if pathlib.Path(p).exists()), None)
            cfg.write_text(json.dumps({"args": ["--no-sandbox"], **({"executablePath": chrome} if chrome else {})}))
            for i, src in enumerate(blocks, 1):
                src_f, png = pathlib.Path(d, f"{i}.mmd"), pathlib.Path(d, f"{i}.svg")
                src_f.write_text(src)
                r = subprocess.run(cmd + ["-q", "-p", str(cfg), "-i", str(src_f), "-o", str(png)],
                                   check=False, capture_output=True, text=True)
                if r.returncode:
                    err = next((l for l in r.stderr.splitlines() if "Error" in l or "Expecting" in l), r.stderr[-300:])
                    print(f"block {i}: does not render: {err}"); bad += 1
    print(f"{len(blocks)} mermaid blocks, {bad} problems")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--check":
        check(sys.argv[2])
    elif len(sys.argv) == 2:
        print(build(json.loads(pathlib.Path(sys.argv[1]).read_text())))
    else:
        sys.exit(__doc__)
