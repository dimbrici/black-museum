#!/usr/bin/env python3
"""blind.py RUN_DIR: copy RUN_DIR/plans into RUN_DIR/blind with the asked questions removed, and write blind/tasks.json."""
import json, re, sys
from pathlib import Path
run = Path(sys.argv[1]); out = run / 'blind'; out.mkdir(exist_ok=True)
Q = ['If it fails or half finishes, what is left', 'Can something saved or agreed be lost', 'What may this judge, change or approve',
     'Which other part must agree', 'What else runs at the same time, and when is it safe', 'Questions worth asking in this repository']
tasks = {}
for p in sorted((run / 'plans').glob('*.md')):
    title = re.search(r'## Task\s+(# .+)', (run / 'prompts' / f'{p.stem}.txt').read_text()).group(1)
    tasks[p.stem] = next(f.stem for f in Path(__file__).parent.glob('cases/*.md') if f.read_text().startswith(title))
    text = p.read_text()
    for q in Q:
        text = re.sub(re.escape(q) + r'\??', '', text, flags=re.I)
    (out / p.name).write_text(text)
(out / 'tasks.json').write_text(json.dumps(tasks))
print(len(tasks), 'plans blinded')
