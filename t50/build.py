#!/usr/bin/env python3
"""build.py TASKS_DIR PLANNER_MD LESSONS_JSON OUT: OUT/prompts/<code>.txt, OUT/order.json, OUT/key.json."""
import json, random, sys
from pathlib import Path
tasks, planner, lessons, out = map(Path, sys.argv[1:])
L = json.loads(lessons.read_text())
BUGS = {'H1': ['b8', 'b9'], 'H8': ['b4'], 'H9': ['b1', 'b2', 'b3'], 'H13': ['b5', 'b6', 'b7']}
rng = random.Random(20261231)
jobs = [(t, 'screen', n) for t in BUGS for n in range(4)] + [(t, s, n) for t in BUGS for s in ('without', 'with') for n in range(8)]
codes = rng.sample(range(100, 1000), len(jobs))
key = {}
(out / 'prompts').mkdir(parents=True, exist_ok=True)
for code, (task, side, n) in zip(codes, jobs):
    d = next(tasks.glob(task + '-*'))
    root = d / 'environment' / 'repo'
    files = sorted(p for p in root.rglob('*') if p.is_file() and p.suffix in ('.py', '.md') and '__pycache__' not in p.parts)
    text = ('Your role:\n\n' + planner.read_text() + '\n\n---\n\nThis is one call: you cannot run commands or open files, and there is nobody to ask. '
            'The whole repository is below. Write the plan for the task as your reply: an objective, then the contract as numbered rows, '
            'each with a claim (a sentence that could be proved false) and its evidence, then short steps for the coder. '
            'Do not quote these instructions or any list of lessons in the plan.\n')
    if side == 'with':
        text += '\n## Lessons learned in this repository\n' + ''.join(f'- {L[b]}\n' for b in BUGS[task])
    text += '\n## Task\n\n' + (d / 'instruction.md').read_text().strip() + '\n\n## Repository\n'
    for f in files:
        text += f'\n### {f.relative_to(root)}\n\n```\n{f.read_text()}\n```\n'
    key[str(code)] = dict(task=task, side=side, n=n)
    (out / 'prompts' / f'{code}.txt').write_text(text)
screen = [c for c, k in key.items() if k['side'] == 'screen']
main = [c for c, k in key.items() if k['side'] != 'screen']
rng.shuffle(screen); rng.shuffle(main)
(out / 'order.json').write_text(json.dumps(dict(screen=screen, main=main, task={c: k['task'] for c, k in key.items()})))
(out / 'key.json').write_text(json.dumps(key, indent=1))
