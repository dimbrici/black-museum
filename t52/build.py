#!/usr/bin/env python3
"""build.py TASKS_DIR PLANNER_MD RULES_JSON OUT: OUT/prompts/<code>.txt, OUT/order.json, OUT/key.json."""
import json, random, sys
from pathlib import Path
tasks, planner, rules, out = map(Path, sys.argv[1:])
rng = random.Random(20261232)
R = [r['rule'] for r in json.loads(rules.read_text())]
rng.shuffle(R)
T = ['N1', 'N2', 'N3', 'N4']
jobs = [(t, 'screen', n) for t in T for n in range(4)] + [(t, s, n) for t in T for s in ('without', 'with') for n in range(8)]
codes = rng.sample(range(100, 1000), len(jobs))
key = {}
(out / 'prompts').mkdir(parents=True, exist_ok=True)
for code, (task, side, n) in zip(codes, jobs):
    root = tasks / task / 'repo'
    files = sorted(p for p in root.rglob('*') if p.is_file() and p.suffix in ('.py', '.md') and '__pycache__' not in p.parts)
    text = ('Your role:\n\n' + planner.read_text() + '\n\n---\n\nThis is one call: you cannot run commands or open files, and there is nobody to ask. '
            'The whole repository is below. Write the plan for the task as your reply: an objective, then the contract as numbered rows, '
            'each with a claim (a sentence that could be proved false) and its evidence, then short steps for the coder. '
            'Do not quote these instructions or any list of rules in the plan.\n')
    if side == 'with':
        text += '\n## Rules learned from past work\n' + ''.join(f'- {r}\n' for r in R)
    text += '\n## Task\n\n' + (tasks / task / 'instruction.md').read_text().strip() + '\n\n## Repository\n'
    for f in files:
        text += f'\n### {f.relative_to(root)}\n\n```\n{f.read_text()}\n```\n'
    key[str(code)] = dict(task=task, side=side, n=n)
    (out / 'prompts' / f'{code}.txt').write_text(text)
screen = [c for c, k in key.items() if k['side'] == 'screen']
main = [c for c, k in key.items() if k['side'] != 'screen']
rng.shuffle(screen); rng.shuffle(main)
(out / 'order.json').write_text(json.dumps(dict(screen=screen, main=main, task={c: k['task'] for c, k in key.items()})))
(out / 'key.json').write_text(json.dumps(key, indent=1))
