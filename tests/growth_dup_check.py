"""Checks that the map can grow when many files share one spot on the learned map (files with the same short text).
Before the fix the seed spacing came out as zero there and the next build never finished.
usage: python tests/growth_dup_check.py   (needs the map's Python libraries)"""
import json, os, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); FM = os.path.join(HERE, '..', 'map', 'filemap.py')
T = tempfile.mkdtemp(prefix='vgrow-'); D = 'C:\\Users\\you\\Documents'
def session(path, S, day, names):
    L = []
    for k, p in enumerate(names):
        L.append(json.dumps({'type': 'assistant', 'timestamp': f'2026-12-{day}T15:{k + 1:02d}:00Z', 'sessionId': S, 'cwd': D,
                             'message': {'role': 'assistant', 'content': [{'type': 'tool_use', 'id': f'{S}{k}', 'name': 'Write', 'input': {'file_path': p, 'content': 'x\n'}}]}}))
        L.append(json.dumps({'type': 'user', 'timestamp': f'2026-12-{day}T15:{k + 1:02d}:01Z', 'sessionId': S, 'cwd': D,
                             'message': {'role': 'user', 'content': [{'type': 'tool_result', 'tool_use_id': f'{S}{k}', 'content': 'ok'}]}}))
    os.makedirs(os.path.dirname(path), exist_ok=True); open(path, 'w').write('\n'.join(L) + '\n')
for i, top in enumerate(['Gigs', 'Studio', 'Invoices', 'Notes']):
    session(os.path.join(T, 'tx', f's{i}.jsonl'), f's{i}', 10 + i, [f'{D}\\{top}\\{top.lower()} part {k}.md' for k in range(12)])
def build(n):
    r = subprocess.run([sys.executable, FM, '--transcripts', os.path.join(T, 'tx', '*.jsonl'), '--out', os.path.join(T, f'map{n}'),
                        '--no-previews', '--tz-offset', '-5', '--state', os.path.join(T, 'shape.json')], capture_output=True, text=True, timeout=180)
    return r.returncode, json.load(open(os.path.join(T, f'map{n}', 'file-life-map.json'))) if r.returncode == 0 else None
fails = 0
def ok(c, what):
    global fails; print(('PASS ' if c else 'FAIL ') + what); fails += 0 if c else 1
rc, A = build(1); ok(rc == 0, 'first build')
session(os.path.join(T, 'tx', 's9.jsonl'), 's9', 16, [f'{D}\\Gigs\\gigs extra {k}.md' for k in range(3)])
try:
    rc, B = build(2)
except subprocess.TimeoutExpired:
    rc, B = 'timed out', None
ok(rc == 0 and B['ml']['mode'].startswith('growth'), f'second build finishes in growth mode ({rc})')
if B:
    a = {f['id']: f for f in A['files']}
    ok(all(a[f['id']]['posSun'] == f['posSun'] and a[f['id']]['pos'] == f['pos'] for f in B['files'] if f['id'] in a), 'old files keep their exact place')
    ok(len({tuple(f['posSun']) for f in B['files']}) == len(B['files']), 'every file has its own spot in the sunflower view')
print(f'\n{"all passed" if not fails else f"{fails} failed"}  ({T})')
sys.exit(1 if fails else 0)
