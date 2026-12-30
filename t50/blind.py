#!/usr/bin/env python3
"""blind.py RUN_DIR NAME CODE...: copy the named plans into RUN_DIR/NAME with blind tasks.json."""
import json, sys
from pathlib import Path
run = Path(sys.argv[1]); out = run / sys.argv[2]; out.mkdir(exist_ok=True)
task = json.loads((Path(__file__).parent / 'order.json').read_text())['task']
codes = [c for c in sys.argv[3:] if (run / 'plans' / f'{c}.md').exists()]
for c in codes:
    (out / f'{c}.md').write_text((run / 'plans' / f'{c}.md').read_text())
(out / 'tasks.json').write_text(json.dumps({c: task[c] for c in codes}))
print(len(codes), 'plans blinded')
