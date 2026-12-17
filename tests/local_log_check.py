"""Checks that the map reads a local model's job log: made-up transcripts plus a made-up log, through the whole pipeline.
usage: python tests/local_log_check.py   (needs the map's Python libraries)"""
import json, os, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); FM = os.path.join(HERE, '..', 'map', 'filemap.py')
T = tempfile.mkdtemp(prefix='vlocal-'); os.makedirs(os.path.join(T, 'tx')); LOGD = os.path.join(T, 'Local model log'); os.makedirs(LOGD)
DOCS = 'C:\\Users\\you\\Documents'
NOTES = DOCS + '\\Gigs\\call notes.md'; CSV = DOCS + '\\Gigs\\jobs.csv'
ANS1 = DOCS + '\\Claude Archive\\Local model log\\answers\\20261217-150210-a1b2c3 summarize.md'
ANS2 = DOCS + '\\Claude Archive\\Local model log\\answers\\20261217-150530-d4e5f6 extract.md'
S = 'sess-local-1'
RD = DOCS + '\\Claude Archive\\Local model log\\rules\\extract'
R1 = RD + '\\versions\\v0001 2026-12-17 145900.md'; R2 = RD + '\\versions\\v0002 2026-12-17 151000.md'
RF = RD + '\\refused\\2026-12-17 150800 refused.md'
def rec(t, kind, content, **kw):
    return json.dumps({'type': kind, 'timestamp': t, 'sessionId': S, 'cwd': DOCS, 'message': {'role': kind, 'content': content}, **kw})
tx = [
    rec('2026-12-17T15:00:00Z', 'user', 'Write up the venue call and have the local model pull out the decisions'),
    rec('2026-12-17T15:01:00Z', 'assistant', [{'type': 'tool_use', 'id': 'w1', 'name': 'Write', 'input': {'file_path': NOTES, 'content': '# Call\nLED wall stage left.\n'}}]),
    rec('2026-12-17T15:01:01Z', 'user', [{'type': 'tool_result', 'tool_use_id': 'w1', 'content': 'ok'}]),
    rec('2026-12-17T15:01:30Z', 'assistant', [{'type': 'tool_use', 'id': 'w2', 'name': 'Write', 'input': {'file_path': CSV, 'content': 'date,total\n2026-11-03,600\n'}}]),
    rec('2026-12-17T15:01:31Z', 'user', [{'type': 'tool_result', 'tool_use_id': 'w2', 'content': 'ok'}]),
    rec('2026-12-17T15:03:00Z', 'assistant', [{'type': 'tool_use', 'id': 'r1', 'name': 'Read', 'input': {'file_path': ANS1}}]),
    rec('2026-12-17T15:03:01Z', 'user', [{'type': 'tool_result', 'tool_use_id': 'r1', 'content': '- LED wall stage left'}]),
]
open(os.path.join(T, 'tx', S + '.jsonl'), 'w').write('\n'.join(tx) + '\n')
log = [
    {'v': 1, 'type': 'job', 'id': '20261217-150210-a1b2c3', 'time': '2026-12-17T15:02:10Z', 'agent': 'local.py', 'model': 'Qwen4-35B-A3B UD-IQ4_XS',
     'job': 'summarize', 'inputs': [{'path': NOTES, 'sha256': 'ab' * 32, 'bytes': 31}], 'answer': ANS1, 'answer_sha256': 'cd' * 32, 'seconds': 6.2},
    {'v': 1, 'type': 'check', 'job': '20261217-150210-a1b2c3', 'time': '2026-12-17T15:03:20Z', 'result': 'passed', 'by': 'Claude', 'note': 'All three decisions, nothing made up.'},
    {'v': 1, 'type': 'job', 'id': '20261217-150530-d4e5f6', 'time': '2026-12-17T15:05:30Z', 'agent': 'local.py', 'model': 'Qwen4-35B-A3B UD-IQ4_XS',
     'job': 'extract', 'inputs': [{'path': CSV}, {'path': NOTES}], 'answer': ANS2},
    {'v': 1, 'type': 'check', 'job': '20261217-150530-d4e5f6', 'time': '2026-12-17T15:06:00Z', 'result': 'rejected', 'session': S, 'note': 'Added a job that is not in the file.'},
    # the learning loop: starting rules, a refused change, the change Claude kept, a lesson with no change, a test run
    {'v': 1, 'type': 'rules', 'job_type': 'extract', 'time': '2026-12-17T14:59:00Z', 'status': 'adopted', 'rules_version': 1, 'file': R1, 'from_jobs': [],
     'reason': 'Starting rules, written by Claude'},
    {'v': 1, 'type': 'rules', 'job_type': 'extract', 'time': '2026-12-17T15:08:00Z', 'status': 'refused', 'file': RF, 'from_jobs': ['20261217-150530-d4e5f6'],
     'reason': 'Only copy rows that are in the file', 'eval': {'passed': 2, 'total': 4, 'before': 3}},
    {'v': 1, 'type': 'rules', 'job_type': 'extract', 'time': '2026-12-17T15:10:00Z', 'status': 'adopted', 'rules_version': 2, 'file': R2,
     'from_jobs': ['20261217-150530-d4e5f6'], 'reason': 'Never add a row the file does not have', 'eval': {'passed': 4, 'total': 4, 'before': 3}},
    {'v': 1, 'type': 'eval', 'job_type': 'extract', 'time': '2026-12-17T15:11:00Z', 'rules_version': 2, 'passed': 4, 'total': 4},
    {'v': 1, 'type': 'lesson', 'job_type': 'summarize', 'time': '2026-12-17T15:04:00Z', 'changed': False, 'from_jobs': ['20261217-150210-a1b2c3'],
     'reason': 'Passed as it was'},
    # broken loop lines: no job type, a test run with no counts, a time that is not a time
    {'v': 1, 'type': 'rules', 'time': '2026-12-17T15:12:00Z', 'file': R2},
    {'v': 1, 'type': 'eval', 'job_type': 'extract', 'time': '2026-12-17T15:12:00Z', 'passed': 'all'},
    {'v': 1, 'type': 'rules', 'job_type': 'extract', 'time': 'soon', 'file': R2},
]
with open(os.path.join(LOGD, 'jobs-2026-12.jsonl'), 'w') as fh:
    fh.write('\n'.join(json.dumps(x) for x in log) + '\nthis line is not json\n')
out = os.path.join(T, 'map')
r = subprocess.run([sys.executable, FM, '--transcripts', os.path.join(T, 'tx', '*.jsonl'), '--local-log', LOGD, '--out', out, '--no-previews', '--tz-offset', '-5'],
                   capture_output=True, text=True)
if r.returncode:
    print(r.stdout[-2000:], r.stderr[-4000:]); sys.exit(1)
summary = json.loads(r.stdout[r.stdout.index('{'):])
D = json.load(open(os.path.join(out, 'file-life-map.json'), encoding='utf-8'))
F = {f['path']: f for f in D['files']}
fails = 0
def ok(c, what):
    global fails; print(('PASS ' if c else 'FAIL ') + what); fails += 0 if c else 1
ok(summary['local_jobs'] == 2 and summary['local_checks'] == 2, 'both jobs and both checks read; the broken line is skipped')
n = F[NOTES]['ev']; ks = [e['k'] for e in n]
ok(ks.count('local') == 2 and all(e['src'] == 'Local model' for e in n if e['k'] == 'local'), 'the notes file shows both local jobs that read it')
e1 = [e for e in n if e['k'] == 'local' and e['job'].endswith('a1b2c3')][0]
ok(e1['to'] == ANS1 and e1['check'] == 'passed' and e1['model'].startswith('Qwen4'), 'its step names the answer, the model and the check')
a1 = F[ANS1]; ak = [e['k'] for e in a1['ev']]
ok(a1.get('localOnly') is False, 'an answer Claude read keeps its Claude story too')
ok('local' in ak and 'checked' in ak, 'the answer shows the local model writing it and Claude checking it')
chk = [e for e in a1['ev'] if e['k'] == 'checked'][0]
ok(chk['s'] == S, 'the check is tied to the Claude session that read the answer (found by time, the log gave no session)')
ok('All three decisions' in chk['what'], 'the check keeps Claude\'s note')
a2 = F[ANS2]
ok(a2['localOnly'] and any(e['k'] == 'checkfail' and e['s'] == S for e in a2['ev']), 'a rejected answer shows as thrown out, in the session the log names')
ok(any(e['k'] == 'local' and e.get('inputs') and len(e['inputs']) == 2 for e in a2['ev']), 'an answer from two files lists both')
ok(any(g.startswith('Written by a local model') for g in a2['gaps']), 'answers no transcript names say a local model wrote them')
ids = {f['id']: f['path'] for f in D['files']}
lk = [(ids[e['a']], ids[e['b']]) for e in D['edges'] if e['kind'] == 'local']
ok(any({NOTES, ANS1} == set(p) for p in lk) and any({CSV, ANS2} == set(p) for p in lk), 'the map links each input to the answer it fed')
sess = [s for s in D['sessions'] if s['id'] == S]
ok(bool(sess), 'the Claude session is on the map')
html = open(os.path.join(out, 'File life map.html'), encoding='utf-8').read() if os.path.exists(os.path.join(out, 'File life map.html')) else ''
# the learning loop on the map
r2e = F[R2]['ev']
ok(any(e['k'] == 'rules' and 'version 2' in e['what'] and 'from 1 answer Claude corrected' in e['what'] and '4 cases: 4 passed (3 before)' in e['what'] for e in r2e),
   'a rules version says which version, how many corrected answers taught it, and how it tested')
ok(any(e['k'] == 'tested' and '4 of 4' in e['what'] for e in r2e), 'a later test run shows on the rules version it tested')
ok(any(e['k'] == 'rulesrefused' for e in F[RF]['ev']) and not any(e['k'] == 'rules' for e in F[RF]['ev']), 'a refused change is kept and shown as refused')
ok(not F[R2]['gaps'] and F[R2].get('localOnly') is False, 'rules files are not called unknown or local-only')
ll = [(ids[e['a']], ids[e['b']]) for e in D['edges'] if e['kind'] == 'lesson']
ok((ANS2, R2) in ll or (R2, ANS2) in ll, 'a corrected answer links to the rules it taught')
ok(not any(R1 in p for p in ll), 'the starting rules have no lesson link')
Q = D.get('localQuality', {})
qe = Q.get('extract', {})
ok([v['v'] for v in qe.get('versions', [])] == [1, 2] and qe.get('refused') == 1 and qe.get('tests') == [{'t': '2026-12-17T15:11:00Z', 'v': 2, 'passed': 4, 'total': 4}],
   'the learning card has both extract versions, the refused change and the test run')
ok(qe.get('weeks') and qe['weeks'][0]['rejected'] == 1 and qe['weeks'][0]['from'] == 'Dec 14', 'Claude\'s checks are counted by week')
ok(Q.get('summarize', {}).get('lessons') == 1 and Q['summarize']['weeks'][0]['passed'] == 1, 'a lesson with no change is counted for its job type')
ok(summary.get('local_rules_changes') == 2, 'the summary counts the two adopted rules versions, not the refused one')
ok("Local model" in html and '8DB9F4' in html.upper(), 'the page knows the local model steps and their colour')
ok('learn-open' in html and 'How the local model is learning' in html, 'the page has the learning card')
# with no --local-log, the log beside the backup folder (Claude Archive\Local model log) is found by itself
arch = os.path.join(T, 'Claude Archive'); os.makedirs(os.path.join(arch, 'Auto backup'), exist_ok=True)
import shutil; shutil.copytree(LOGD, os.path.join(arch, 'Local model log'), dirs_exist_ok=True)
r2 = subprocess.run([sys.executable, FM, '--transcripts', os.path.join(T, 'tx', '*.jsonl'), '--backup-root', os.path.join(arch, 'Auto backup'),
                     '--out', os.path.join(T, 'map2'), '--no-previews', '--tz-offset', '-5'], capture_output=True, text=True)
s2 = json.loads(r2.stdout[r2.stdout.index('{'):]) if r2.returncode == 0 and '{' in r2.stdout else {}
ok(s2.get('local_jobs') == 2, 'the log beside the backup folder is found without --local-log')
# a log written by another agent with wrong types in its fields is skipped line by line, never fatal
bad = os.path.join(T, 'badlog'); os.makedirs(bad, exist_ok=True)
with open(os.path.join(bad, 'odd.jsonl'), 'w', encoding='utf-8') as fh:
    for r in [{"type": "job", "id": 1, "time": "2026-12-01T10:00:00Z", "answer": 5, "inputs": [{"path": 7}, "x", None]},
              {"type": "job", "id": "j2", "time": 12345, "inputs": "no"}, {"type": "check", "job": "j2", "time": "bad", "result": ["passed"]},
              {"type": "check", "job": 1, "time": "2026-12-01T11:00:00Z", "result": "PASSED", "note": 42}, [1, 2], 5]:
        fh.write(json.dumps(r) + '\n')
r3 = subprocess.run([sys.executable, FM, '--transcripts', os.path.join(T, 'tx', '*.jsonl'), '--local-log', bad,
                     '--out', os.path.join(T, 'map3'), '--no-previews', '--tz-offset', '-5'], capture_output=True, text=True)
s3 = json.loads(r3.stdout[r3.stdout.index('{'):]) if r3.returncode == 0 and '{' in r3.stdout else {}
ok(s3.get('local_jobs') == 1 and s3.get('local_checks') == 1, 'a log line with wrong field types is skipped, and the map still builds')
print(f'\n{"all passed" if not fails else f"{fails} failed"}  ({out})')
sys.exit(1 if fails else 0)
