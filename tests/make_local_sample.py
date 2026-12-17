"""Build the sample map with local model steps.

Takes the v5.2 sample map (made-up studio data), writes a made-up local model log in the exact format local.py writes,
runs filemap.add_local_log on it (the same code the real map uses), and puts the result back into a copy of the map,
built with the current viewer. Nothing here touches real files.

    python tests/make_local_sample.py SAMPLE_INDEX_HTML OUT_DIR
"""
import hashlib, json, os, re, shutil, sys, tempfile
from datetime import timezone, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'map'))
import filemap as fm  # noqa: E402

fm.TZ = timezone(timedelta(hours=-5))
ANS = r'C:\Users\you\Documents\Claude Archive\Local model log\answers'
DOCS = r'C:\Users\you\Documents'
MODEL = 'Qwen4-35B-A3B (UD-IQ4_XS)'

# Made-up jobs. Each answer is what the local model "wrote"; each check is what Claude recorded after reading it.
JOBS = [
    dict(id='20261201-163340-a1c9e2', time='2026-12-01T16:33:40Z', job='summarize',
         task='Summarize the field notes: places, dates, species.',
         inputs=[r'C:\Users\you\AppData\Local\Temp\claude\field-recorder\notes.csv'],
         answer='Two recordings, both at North marsh.\n\n- Nov 30: reed warbler (marsh-1.wav)\n- Dec 1: sedge warbler and wren (marsh-2.wav)\n',
         check=dict(time='2026-12-01T16:35:10Z', result='passed', session='studio-af985e9b')),
    dict(id='20261205-151205-7f30bd', time='2026-12-05T15:12:05Z', job='extract',
         task='List each day with its hours and the hours past 10.',
         inputs=[DOCS + r'\invoice-kit\days.csv'],
         answer='| Date | Job | Hours | Past 10 |\n|---|---|---|---|\n| Nov 2 | Load-in | 10 | 0 |\n| Nov 3 | Show | 12 | 2 |\n| Nov 4 | Load-out | 10 | 0 |\n',
         check=dict(time='2026-12-05T15:14:30Z', result='fixed', session='studio-bd75b430',
                    note='Load-out was 9 hours, not 10. Fixed before the invoice used it.')),
    dict(id='20261208-144012-c4d81a', time='2026-12-08T14:40:12Z', job='summarize',
         task='Say what the studio home page and its hero script do, in plain words.',
         inputs=[DOCS + r'\studio-site\index.html', DOCS + r'\studio-site\hero.py'],
         answer='A one-page site with a menu of five sections and a contact form that sends to the studio inbox.\n',
         check=dict(time='2026-12-08T14:41:40Z', result='rejected', session='studio-89b41681',
                    note='The page has no menu and no form. Claude read the page itself instead.')),
    dict(id='20261210-150120-5b2e77', time='2026-12-10T15:01:20Z', job='sort',
         task='Sort the ideas by the project each one belongs to.',
         inputs=[DOCS + r'\notes\ideas.md'],
         answer='- Lumen: seed-head screensaver; Lottie stickers from the loader\n- Field recordings: spectrogram posters\n- Models: print the bracket in green PLA\n',
         check=dict(time='2026-12-10T15:02:05Z', result='passed', session='studio-e60f3672')),
    dict(id='20261210-151540-e09a3c', time='2026-12-10T15:15:40Z', job='extract',
         task='List the functions in the invoice script and what each returns.',
         inputs=[DOCS + r'\invoice-kit\make_invoice.py'],
         answer='- line_total(hours): the day rate plus overtime past 10 hours at 1.5x\n- total(rows): the sum of line_total for every row\n',
         check=None),
    dict(id='20261214-153010-2c7d1e', time='2026-12-14T15:30:10Z', job='summarize',
         task='Summarize the field notes: places, dates, species.',
         inputs=[r'C:\Users\you\AppData\Local\Temp\claude\field-recorder\notes.csv'],
         answer='Two recordings at North marsh.\n\n- Nov 30: reed warbler (marsh-1.wav)\n- Dec 1: sedge warbler and wren (marsh-2.wav)\n',
         check=dict(time='2026-12-14T15:31:00Z', result='passed', session='studio-af985e9b')),
    dict(id='20261215-141500-8a41f0', time='2026-12-15T14:15:00Z', job='extract',
         task='List each day with its hours and the hours past 10.',
         inputs=[DOCS + r'\invoice-kit\days.csv'],
         answer='| Date | Job | Hours | Past 10 |\n|---|---|---|---|\n| Nov 2 | Load-in | 10 | 0 |\n| Nov 3 | Show | 12 | 2 |\n| Nov 4 | Load-out | 9 | 0 |\n',
         check=dict(time='2026-12-15T14:16:10Z', result='passed', session='studio-bd75b430')),
    dict(id='20261216-160200-d93b57', time='2026-12-16T16:02:00Z', job='summarize',
         task='Say what the studio home page and its hero script do, in plain words.',
         inputs=[DOCS + r'\studio-site\index.html', DOCS + r'\studio-site\hero.py'],
         answer='One page with a full-screen hero. hero.py draws the seed-head animation behind the studio name.\n',
         check=dict(time='2026-12-16T16:03:20Z', result='passed', session='studio-89b41681')),
]

# The learning loop: each job type's rules, written by Claude, changed after a corrected answer, and tested on every case.
RULES = r'C:\Users\you\Documents\Claude Archive\Local model log\rules'
def _rules(job, v, lessons):
    body = (f'# Rules for {job}\n\n## Instructions\n'
            + ('Report only what the files say. Copy every number exactly; never round or add one up.\n' if job == 'extract'
               else 'Say what the files hold in plain words. Name each place, date and thing exactly as the file does.\n')
            + '\n## Lessons\n' + ''.join(f'- {x}\n' for x in lessons) + f'\n<!-- version {v} -->\n')
    return body
LOOP = [
    dict(type='rules', job_type='summarize', time='2026-12-01T16:30:00Z', status='adopted', rules_version=1, from_jobs=[],
         reason='Starting rules, written by Claude', file=RULES + r'\summarize\versions\v0001 2026-12-01 163000.md',
         text=_rules('summarize', 1, [])),
    dict(type='rules', job_type='extract', time='2026-12-05T15:10:00Z', status='adopted', rules_version=1, from_jobs=[],
         reason='Starting rules, written by Claude', file=RULES + r'\extract\versions\v0001 2026-12-05 151000.md',
         text=_rules('extract', 1, [])),
    dict(type='rules', job_type='extract', time='2026-12-05T15:20:00Z', status='adopted', rules_version=2, from_jobs=['20261205-151205-7f30bd'],
         reason='Hours come from the file row by row; a day the file gives as 9 hours stays 9', eval=dict(passed=3, total=3, before=2),
         file=RULES + r'\extract\versions\v0002 2026-12-05 152000.md',
         text=_rules('extract', 2, ['Hours come from the file row by row. A day the file gives as 9 hours stays 9.'])),
    dict(type='rules', job_type='summarize', time='2026-12-08T14:50:00Z', status='refused', from_jobs=['20261208-144012-c4d81a'],
         reason='Keep summaries to one sentence', eval=dict(passed=2, total=4, before=3),
         file=RULES + r'\summarize\refused\2026-12-08 145000 refused.md',
         text=_rules('summarize', 2, ['Keep summaries to one sentence.'])),
    dict(type='rules', job_type='summarize', time='2026-12-08T15:00:00Z', status='adopted', rules_version=2, from_jobs=['20261208-144012-c4d81a'],
         reason='Describe only what is in the files; a page with no menu or form gets neither', eval=dict(passed=4, total=4, before=3),
         file=RULES + r'\summarize\versions\v0002 2026-12-08 150000.md',
         text=_rules('summarize', 2, ['Describe only what is in the files. If a part (a menu, a form) is not there, do not name it.'])),
    dict(type='eval', job_type='summarize', time='2026-12-09T14:00:00Z', rules_version=2, passed=4, total=4),
    dict(type='eval', job_type='extract', time='2026-12-11T14:00:00Z', rules_version=2, passed=3, total=3),
]


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def write_log(d):
    """Write the log exactly as local.py would: one job line per job, one check line per check."""
    lines = []
    for j in JOBS:
        ans_path = f"{ANS}\\{j['id']} {j['job']}.md"
        lines.append({'v': 1, 'type': 'job', 'id': j['id'], 'time': j['time'], 'agent': 'local.py', 'model': MODEL,
                      'model_file': 'Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf', 'job': j['job'], 'task': j['task'],
                      'inputs': [{'path': p, 'sha256': sha(p), 'bytes': 100} for p in j['inputs']],
                      'answer': ans_path, 'answer_sha256': sha(j['answer']), 'seconds': 6.4,
                      'tokens_in': 900, 'tokens_out': 120, 'thinking': False, 'finish': 'stop', 'gpu': {'vram_mb': 19800, 'temp_c': 66}})
        j['answer_path'] = ans_path
        if j['check']:
            c = j['check']
            lines.append({'v': 1, 'type': 'check', 'job': j['id'], 'time': c['time'], 'result': c['result'], 'by': 'Claude',
                          'note': c.get('note', ''), 'session': c['session']})
    for r in LOOP:
        lines.append({'v': 1, **{k: v for k, v in r.items() if k != 'text'}})
    with open(os.path.join(d, 'jobs-2026-12.jsonl'), 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(json.dumps(x) for x in lines) + '\n')


def main(src, out):
    html = open(src, encoding='utf-8').read()
    m = re.search(r'<script type="application/json" id="data">(.*?)</script>', html, re.S)
    D = json.loads(m.group(1).replace('<\\/', '</'))
    sessions = {s['id']: s for s in D['sessions']}

    # The map's files, in the form the pipeline uses (times in UTC, as in the transcripts).
    files = [{'id': f['id'], 'path': f['path'], 'name': f['name'], 'folder': f['folder'], 'gaps': list(f['gaps']), 'text': f['path'],
              'state': f['state'], 'ev': [{'t': e['iso'], 'k': e['k'], 's': e['s'], 'src': e['src'], 'what': e['what'],
                                           'exact': e['exact'], '_old': e} for e in f['ev']], '_old': f} for f in D['files']]
    with tempfile.TemporaryDirectory() as logdir:
        write_log(logdir)
        links = fm.add_local_log(files, sessions, logdir)

    by_path = {f['path'].lower(): f for f in files}
    out_files = []
    previews = dict(D['previews'])
    assets = []
    for f in files:
        old = f.get('_old')
        evs = []
        for i, e in enumerate(f['ev']):
            if '_old' in e:
                x = dict(e['_old']); x['i'] = i
            else:
                d, t = fm.to_et(e['t'])
                x = {'i': i, 'd': d, 't': t, 'iso': e['t'], 'k': e['k'], 's': e['s'], 'what': e['what'], 'src': e['src'], 'exact': e['exact']}
                for kk in ('from', 'to', 'sha', 'job', 'model', 'check', 'inputs'):
                    if kk in e: x[kk] = e[kk]
            evs.append(x)
        if old:
            nf = dict(old); nf['ev'] = evs; nf['gaps'] = f['gaps']
            if nf.get('pv'):   # keep each preview on the same step after new steps were added
                remap = {j: next(k for k, x in enumerate(evs) if x is not None and x.get('iso') == old['ev'][j]['iso'] and x['k'] == old['ev'][j]['k']) for j in range(len(old['ev']))}
                nf['pv'] = [dict(p, ei=remap[p['ei']]) for p in old['pv']]
        elif any(r['file'].lower() == f['path'].lower() for r in LOOP if 'file' in r):
            # A rules version: placed beside the answer that taught it, or the first answer of its job type.
            r = next(r for r in LOOP if r.get('file', '').lower() == f['path'].lower())
            job = next((j for j in JOBS if j['id'] in r['from_jobs']), None) or next(j for j in JOBS if j['job'] == r['job_type'])
            first = by_path[job['inputs'][0].lower()]['_old']
            k = int(hashlib.sha1(f['path'].encode()).hexdigest()[:6], 16)
            off = [((k >> s) % 97 - 48) / 600 for s in (0, 7, 14)]
            nf = {'id': f['id'], 'path': f['path'], 'name': f['name'], 'folder': f['folder'], 'state': f['state'], 'gaps': f['gaps'],
                  'community': first['community'], 'sub': first.get('sub', 0), 'ks': 0,
                  'pos': [round(a + b, 4) for a, b in zip(first['pos'], off)],
                  'posSun': [round(a + b, 4) for a, b in zip(first['posSun'], off)], 'similar': [], 'ev': evs,
                  'backupOnly': False, 'localOnly': False}
            h = hashlib.sha1(r['text'].encode()).hexdigest()[:16]
            body = r['text'].rstrip('\n').split('\n')
            previews[h] = {'kind': 'text', 'm': {'bytes': len(r['text'].encode()), 'lines': len(body), 'head': body[:40]},
                           'a': {'text': f'previews/{h[:2]}/{h}/text.js'}}
            assets.append((h, r['text']))
            nf['pv'] = [{'ei': next(i for i, x in enumerate(evs) if x['k'] in ('rules', 'rulesrefused')), 'h': h, 'from': 'disk', 'now': True, 'at': f['path']}]
        else:
            # An answer the local model wrote: placed next to the first file it read, in that file's group.
            job = next(j for j in JOBS if j['answer_path'].lower() == f['path'].lower())
            first = by_path[job['inputs'][0].lower()]['_old']
            k = int(hashlib.sha1(f['path'].encode()).hexdigest()[:6], 16)
            off = [((k >> s) % 97 - 48) / 900 for s in (0, 7, 14)]
            nf = {'id': f['id'], 'path': f['path'], 'name': f['name'], 'folder': f['folder'], 'state': f['state'], 'gaps': f['gaps'],
                  'community': first['community'], 'sub': first.get('sub', 0), 'ks': 0,
                  'pos': [round(a + b, 4) for a, b in zip(first['pos'], off)],
                  'posSun': [round(a + b, 4) for a, b in zip(first['posSun'], off)], 'similar': [], 'ev': evs,
                  'backupOnly': False, 'localOnly': True}
            h = hashlib.sha1(job['answer'].encode()).hexdigest()[:16]
            body = job['answer'].rstrip('\n').split('\n')
            previews[h] = {'kind': 'text', 'm': {'bytes': len(job['answer'].encode()), 'lines': len(body), 'head': body[:40]},
                           'a': {'text': f'previews/{h[:2]}/{h}/text.js'}}
            assets.append((h, job['answer']))
            nf['pv'] = [{'ei': next(i for i, x in enumerate(evs) if x['k'] == 'local'), 'h': h, 'from': 'disk', 'now': True, 'at': f['path']}]
        out_files.append(nf)

    ids = {f['path'].lower(): f['id'] for f in files}
    edges = list(D['edges'])
    for a, b, kind in links:
        edges.append({'a': ids[a], 'b': ids[b], 'kind': kind, 'w': 1.0})
    for f in files:   # Claude's check ties the answer to the session that checked it
        for e in f['ev']:
            if e['k'] in ('checked', 'checkfail') and e['s'] in sessions:
                edges.append({'a': f['id'], 'b': 's:' + e['s'], 'kind': 'touched', 'w': 1.0})

    D.update(files=out_files, edges=edges, previews=previews)
    if fm.LOCAL_QUALITY:
        D['localQuality'] = fm.LOCAL_QUALITY
    for c in D['communities']:
        c['size'] = sum(1 for f in out_files if f['community'] == c['id'])

    # Build with the current viewer.
    os.makedirs(out, exist_ok=True)
    src_dir = os.path.dirname(src)
    if os.path.isdir(os.path.join(src_dir, 'previews')):
        shutil.copytree(os.path.join(src_dir, 'previews'), os.path.join(out, 'previews'), dirs_exist_ok=True)
    for h, text in assets:
        p = os.path.join(out, 'previews', h[:2], h); os.makedirs(p, exist_ok=True)
        with open(os.path.join(p, 'text.js'), 'w', encoding='utf-8') as fh:
            fh.write('window.__vpv&&__vpv("T",' + json.dumps(text) + ');\n')
    dj = os.path.join(out, 'data.json')
    with open(dj, 'w', encoding='utf-8') as fh:
        json.dump(D, fh)
    vs = os.path.join(ROOT, 'viewer-src')
    rc = os.system(f'cd "{vs}" && python3 assemble.py shell.html bundle.js "{dj}" "{os.path.join(out, "index.html")}"')
    os.remove(dj)
    print('local jobs', fm.LOCAL_NOTE['jobs'], 'checks', fm.LOCAL_NOTE['checks'], 'new files', sum(1 for f in out_files if f.get('localOnly')), 'links', len(links), 'rules changes', fm.LOCAL_NOTE['rules_changes'])
    return rc


if __name__ == '__main__':
    sys.exit(1 if main(sys.argv[1], sys.argv[2]) else 0)
