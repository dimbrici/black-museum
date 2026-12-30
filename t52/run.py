#!/usr/bin/env python3
"""PAID. run.py DIR PHASE N [TASK,...]: run up to N not-yet-done prompts of order.json[PHASE] (screen|main), only the given tasks. Cap $4. Resumable."""
import json, sys, time, uuid, urllib.error, urllib.request
from pathlib import Path
D = Path(sys.argv[1]); phase = sys.argv[2]; limit = int(sys.argv[3])
CAP, MAX_OUT, THINK = 4.00, 8000, 4000
PRICE = (1.5, 4.5, 0.075, 1.875)  # input, output, cache read, cache write, $ per million
URL = 'https://opencode.ai/inference/go/anthropic/v1/messages'
OUT = D / 'results.jsonl'; (D / 'plans').mkdir(exist_ok=True)
rows = [json.loads(l) for l in OUT.read_text().splitlines()] if OUT.exists() else []
spent = sum(r['usd'] for r in rows)
done = {r['code'] for r in rows if not r.get('error')}
key = json.loads((Path.home() / '.pi/agent/auth.json').read_text())['opencode-go']['key']

def usd(u):
    return sum(u.get(k, 0) * p for k, p in zip(('input_tokens', 'output_tokens', 'cache_read_input_tokens', 'cache_creation_input_tokens'), PRICE)) / 1e6

order = json.loads((D / 'order.json').read_text())
only = sys.argv[4].split(',') if len(sys.argv) > 4 else None
for code in [c for c in order[phase] if c not in done and (not only or order['task'][c] in only)][:limit]:
    text = (D / 'prompts' / f'{code}.txt').read_text()
    for attempt in (1, 2):
        worst = len(text) / 3 * PRICE[3] / 1e6 + MAX_OUT * PRICE[1] / 1e6
        if spent + worst > CAP:
            sys.exit(f'STOP: cap. spent ${spent:.3f}')
        body = dict(model='qwen4-max', max_tokens=MAX_OUT, stream=False, thinking=dict(type='enabled', budget_tokens=THINK),
                    messages=[dict(role='user', content=text)])
        req = urllib.request.Request(URL, json.dumps(body).encode(), {'content-type': 'application/json', 'x-api-key': key,
                                     'anthropic-version': '2023-06-01', 'user-agent': 'plan-test', 'x-opencode-session': str(uuid.uuid5(uuid.NAMESPACE_URL, 't52-' + code))})
        start = time.time()
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                reply = json.load(r)
        except urllib.error.HTTPError as e:
            sys.exit(f'HTTP {e.code} {e.read()[:500]}')
        except (urllib.error.URLError, TimeoutError) as e:
            reply = dict(error=str(e), usage=dict(input_tokens=len(text) // 3, output_tokens=MAX_OUT))
        u = reply.get('usage') or {}
        cost = usd(u) if u else worst
        spent += cost
        answer = ''.join(b.get('text', '') for b in reply.get('content', []) if b.get('type') == 'text')
        err = reply.get('error') or (None if answer.strip() else 'empty answer')
        with OUT.open('a') as f:
            f.write(json.dumps(dict(code=code, usd=cost, usage=u, stop=reply.get('stop_reason'), model=reply.get('model'),
                                    seconds=round(time.time() - start), error=err)) + '\n')
        if not err:
            (D / 'plans' / f'{code}.md').write_text(answer)
            break
    print(code, f'${cost:.4f} total ${spent:.3f}', reply.get('stop_reason'), err or '', flush=True)
