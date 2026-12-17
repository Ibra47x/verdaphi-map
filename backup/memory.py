#!/usr/bin/env python3
"""Cut, graft and archive parts of the Claude memory.

  core                          list which files are core and which were rejected and replaced
  cut  <text> <package.zip>     pack every file whose path or group name contains <text>
  graft <package.zip>           bring a package back in (adds only, never overwrites)
  dedupe                        store identical backup copies once (hard links, nothing is lost)
  serve                         open the map with Cut, Graft, Archive and Tidy buttons
  archive <folder> [--match text] [--days N] [--release]
                                pack old earlier versions onto a drive, verify them there,
                                and only with --release free the local copies

Packages are ordinary ZIP files with a manifest.json and SHA-256 per item, readable without this tool.
"""
import argparse, contextlib, csv, ctypes, glob, gzip, hashlib, json, os, re, secrets, shutil, subprocess, sys, threading, time, zipfile
from datetime import datetime

ROOT = os.path.join(os.environ['USERPROFILE'], 'Documents', 'Claude Archive')
AUTO = os.path.join(ROOT, 'Auto backup')
MAP = os.path.join(ROOT, 'File life map', 'file-life-map.json')
NO = re.compile(r"\b(no|nope|wrong|bad|garbage|trash|redo|start over|ugly|hate|broken|unacceptable|worse|terrible|not (what|good|right)|doesn'?t work)\b", re.I)
PACKED = {'.zip', '.7z', '.mp4', '.mov', '.mkv', '.webm', '.png', '.jpg', '.jpeg', '.webp', '.mp3', '.flac'}

def L(p):
    p = os.path.abspath(p)
    return p if p.startswith('\\\\') else '\\\\?\\' + p

def sha(stream):
    h = hashlib.sha256()
    for b in iter(lambda: stream.read(1 << 22), b''):
        h.update(b)
    return h.hexdigest()

def file_sha(p):
    with open(L(p), 'rb') as f:
        return sha(f)

def load_map():
    with open(MAP, encoding='utf-8') as f:
        return json.load(f)

def prompts():
    """Your messages per session, in time order."""
    out = {}
    for p in glob.glob(os.path.join(AUTO, 'Latest', 'dot-claude', 'projects', '**', '*.jsonl'), recursive=True):
        with open(L(p), encoding='utf-8', errors='replace') as fh:
            for line in fh:
                if '"user"' not in line:
                    continue
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                c = (r.get('message') or {}).get('content')
                if r.get('type') != 'user' or r.get('isMeta') or r.get('isSidechain'):
                    continue
                if isinstance(c, list):
                    c = ' '.join(b.get('text', '') for b in c if isinstance(b, dict) and b.get('type') == 'text')
                if c and not c.startswith('<') and r.get('timestamp'):
                    out.setdefault(r.get('sessionId'), []).append((r['timestamp'], c))
    for v in out.values():
        v.sort()
    return out

def family(f):
    stem, ext = os.path.splitext(f['name'].lower())
    return f['folder'].lower(), re.sub(r'([_\- .]?(v|ver|r)?\d+|[_\- ](final|new|old|draft))+$', '', stem), ext

def core_status(files, asked):
    """Core = the last version of anything, unless you said no to it and a newer sibling followed."""
    made = [f for f in files if any(e['k'] in ('born', 'edit') for e in f['ev'])]
    fam = {}
    for f in made:
        fam.setdefault(family(f), []).append(f)
    status = {f['id']: 'core' for f in files}
    for f in made:
        last = [e for e in f['ev'] if e['k'] in ('born', 'edit')][-1]
        after = [t for stamp, t in asked.get(last['s'], []) if stamp > last['iso']]
        newer = any(g is not f and min(e['iso'] for e in g['ev']) > last['iso'] for g in fam[family(f)])
        if after and NO.search(after[0][:400]) and newer:
            status[f['id']] = 'replaced'
    return status

def cmd_core(a):
    files = load_map()['files']
    st = core_status(files, prompts())
    out = os.path.join(ROOT, 'core.tsv')
    with open(out, 'w', encoding='utf-8', newline='') as f:
        w = csv.writer(f, delimiter='\t')
        w.writerow(['status', 'path'])
        w.writerows((st[x['id']], x['path']) for x in files)
    print(f"{sum(v == 'core' for v in st.values())} core, {sum(v == 'replaced' for v in st.values())} rejected and replaced. List: {out}")

def versions(f):
    """(role, local path) for every copy of this file that exists here."""
    latest = [e['copyAt'] for e in f['ev'] if e['k'] == 'backup' and e.get('copyAt')]
    now = latest[-1] if latest else f['path']
    found = [('latest', now)]
    found += [('earlier', e['keptAt']) for e in f['ev'] if e.get('keptAt')]
    found += [('earlier', e['copyAt']) for e in f['ev'] if e['k'] == 'version' and e.get('copyAt')]
    seen = set()
    for role, p in found:
        if not os.path.isfile(L(p)) and os.path.isfile(L(p + '.gz')):
            p += '.gz'
        if p not in seen and os.path.isfile(L(p)):
            seen.add(p)
            yield role, p

def write_package(path, items, extra):
    """items: [(source path, name inside, record)]. Written, then read back and verified."""
    if os.path.exists(path):
        sys.exit(f'{path} already exists. Choose a new name.')
    part = path + '.partial'
    records = []
    with zipfile.ZipFile(L(part), 'w', allowZip64=True) as z:
        for src, arc, rec in items:
            kind = zipfile.ZIP_STORED if os.path.splitext(src)[1].lower() in PACKED else zipfile.ZIP_DEFLATED
            with open(L(src), 'rb') as f:
                data_hash = hashlib.sha256()
                info = zipfile.ZipInfo(arc, time.localtime(max(os.path.getmtime(L(src)), 315532800))[:6])
                info.compress_type = kind
                with z.open(info, 'w', force_zip64=True) as out:
                    for b in iter(lambda: f.read(1 << 22), b''):
                        data_hash.update(b)
                        out.write(b)
            records.append({**rec, 'name': arc, 'sha256': data_hash.hexdigest()})
        z.writestr('manifest.json', json.dumps({'made': datetime.now().astimezone().isoformat(), **extra, 'items': records}, indent=1))
    with zipfile.ZipFile(L(part)) as z:
        for r in records:
            with z.open(r['name']) as f:
                if sha(f) != r['sha256']:
                    sys.exit(f"Verification failed for {r['name']}. The unfinished package is {part}")
    os.rename(L(part), L(path))
    return records

def cmd_cut(a):
    data = load_map()
    groups = {c['id']: c['name'] for c in data['communities']}
    q = a.text.lower()
    picked = [f for f in data['files'] if q in f['path'].lower() or q in groups.get(f['community'], '').lower()]
    st = core_status(data['files'], prompts())
    items = []
    for f in picked:
        for n, (role, p) in enumerate(versions(f)):
            items.append((p, f"files/{f['id']}/{n}/{f['name']}" + ('.gz' if p.endswith('.gz') else ''), {'original': f['path'], 'role': role, 'status': st[f['id']], 'history': f['ev'] if n == 0 else []}))
    if not items:
        sys.exit(f'Nothing with a copy on this computer matches "{a.text}".')
    recs = write_package(a.package, items, {'branch': a.text})
    print(f'Cut {len(picked)} files ({len(recs)} copies) into {a.package}. Verified. Nothing here was changed.')

def cmd_graft(a):
    name = os.path.splitext(os.path.basename(a.package))[0]
    dest = os.path.join(ROOT, 'Grafted', name)
    added = same = 0
    rows = []
    with zipfile.ZipFile(L(a.package)) as z:
        man = json.loads(z.read('manifest.json'))
        for r in man['items']:
            parts = r['name'].split('/')
            if '..' in parts or os.path.isabs(r['name']) or ':' in r['name'] or '\\' in r['name']:
                sys.exit(f"Unsafe name in package: {r['name']}")
            target = os.path.join(dest, *parts)
            if os.path.exists(L(target)):
                if file_sha(target) == r['sha256']:
                    same += 1
                    continue
                stem, ext = os.path.splitext(target)
                target = f"{stem} (from package {r['sha256'][:8]}){ext}"
            os.makedirs(L(os.path.dirname(target)), exist_ok=True)
            with z.open(r['name']) as src, open(L(target), 'xb') as out:
                h = hashlib.sha256()
                for b in iter(lambda: src.read(1 << 22), b''):
                    h.update(b)
                    out.write(b)
            if h.hexdigest() != r['sha256']:
                sys.exit(f'Damaged item: {r["name"]} (written to {target})')
            added += 1
            if r.get('role') == 'latest':
                rows.append([datetime.now().astimezone().isoformat(timespec='seconds'), 'grafted', r['original'], target, 'NEW',
                             str(os.path.getsize(L(target))), r['sha256'].upper(), '', 'OK'])
    if rows:
        tsv = os.path.join(AUTO, '_logs', 'copies.tsv')
        os.makedirs(os.path.dirname(tsv), exist_ok=True)
        new = not os.path.exists(tsv)
        with open(tsv, 'a', encoding='utf-8', newline='') as f:
            if new:
                f.write('when\tsource\toriginal\tbackup\tkind\tbytes\tsha256\tkept\tstatus\r\n')
            f.writelines('\t'.join(x) + '\r\n' for x in rows)
    print(f'Grafted {added} copies into {dest} ({same} were already there). They join the map at the next update.')

@contextlib.contextmanager
def backup_lock():
    """The same lock the backup holds, so nothing is changed under a running copy."""
    k = ctypes.windll.kernel32
    k.CreateMutexW.restype = ctypes.c_void_p
    h = ctypes.c_void_p(k.CreateMutexW(None, False, 'Local\\ClaudeWorkBackup'))
    if k.WaitForSingleObject(h, 900000) not in (0, 0x80):
        sys.exit('A backup is still running. Try again in a few minutes.')
    try:
        yield
    finally:
        k.ReleaseMutex(h)
        k.CloseHandle(h)

def my_documents():
    """The Windows Documents folder, also when OneDrive has moved it (the backup script asks Windows the same way)."""
    try:
        buf = ctypes.create_unicode_buffer(260)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0 and buf.value:
            return buf.value
    except (AttributeError, OSError):
        pass
    return os.path.join(os.path.expanduser('~'), 'Documents')

def ticks(ns):
    return ns // 100 + 621355968000000000      # the same count the backup script uses

def load_dates():
    """Newest copies that share storage keep their own original date here: copy -> (original size|date, shared date)."""
    out = {}
    try:
        with open(os.path.join(ROOT, 'linked-dates.tsv'), encoding='utf-8') as f:
            for line in f:
                c = line.rstrip('\n').split('\t')
                if len(c) == 3:
                    out[c[0]] = (c[1], c[2])
    except OSError:
        pass
    return out

def earlier_items(days):
    base = os.path.join(AUTO, 'Earlier versions')
    cut = time.time() - days * 86400
    for d in sorted(os.listdir(base)) if os.path.isdir(base) else []:
        try:
            when = datetime.strptime(d, '%Y-%m-%d %H.%M.%S').timestamp()
        except ValueError:
            continue
        if when > cut:
            continue
        for r, _, fs in os.walk(L(os.path.join(base, d))):
            for f in fs:
                p = os.path.join(r, f)[4:]
                yield p, os.path.relpath(p, base).replace('\\', '/'), {'copy': p, 'free': True}

def branch_items(match):
    """Every copy of the files matching a path or group name. Latest copies can be freed only for files that are not core."""
    data = load_map()
    groups = {c['id']: c['name'] for c in data['communities']}
    q = match.lower()
    st = core_status(data['files'], prompts())
    backup = os.path.abspath(AUTO).lower() + os.sep
    for f in data['files']:
        if q in f['path'].lower() or q in groups.get(f['community'], '').lower():
            for n, (role, p) in enumerate(versions(f)):
                inside = os.path.abspath(p).lower().startswith(backup)   # only the backup's own copies are ever freed
                free = inside and (role == 'earlier' or st[f['id']] == 'replaced')
                yield p, f"files/{f['id']}/{n}/{f['name']}" + ('.gz' if p.endswith('.gz') else ''), {'copy': p, 'original': f['path'], 'role': role, 'status': st[f['id']], 'free': free}

def cmd_archive(a):
    with backup_lock():
        items = list(branch_items(a.match) if a.match else earlier_items(a.days))
        if not items:
            print('Nothing to archive.')
            return
        os.makedirs(a.folder, exist_ok=True)
        label = re.sub(r'[^\w .-]+', '_', a.match) if a.match else 'earlier-versions'
        pkg = os.path.join(a.folder, f'{label} {datetime.now():%Y-%m-%d %H.%M.%S}.zip')
        recs = write_package(pkg, items, {'kind': 'archive', 'branch': a.match})
        print(f'Packed {len(recs)} copies ({os.path.getsize(L(pkg)) / 1e6:.1f} MB) into {pkg}. Read back and verified.')
        if not a.release:
            print('Nothing was freed. Choose release to free the space.')
            return
        freed = count = 0
        dates = load_dates()
        for r in recs:
            p = r['copy']
            if not r.get('free') or not os.path.exists(L(p)) or file_sha(p) != r['sha256']:
                continue
            st = os.stat(L(p))
            if st.st_nlink == 1:
                freed += st.st_size
            sig = f'{st.st_size}|{ticks(st.st_mtime_ns)}'
            if p in dates and dates[p][1] == str(ticks(st.st_mtime_ns)):
                sig = dates[p][0]
            with open(os.path.join(ROOT, 'released.tsv'), 'a', encoding='utf-8') as f:
                f.write(f"{p}\t{sig}\t{pkg}\t{r['sha256']}\n")
            os.remove(L(p))
            count += 1
        print(f'Released {count} copies, freed {freed / 1e6:.1f} MB. Core latest copies and your original files were kept. Record: {os.path.join(ROOT, "released.tsv")}')

def dedupe():
    """Make identical copies inside the backup share storage. Newest copies also need the same date; verified first."""
    cache_path = os.path.join(AUTO, '_logs', 'hashes.json')
    try:
        with open(cache_path, encoding='utf-8') as f:
            cache = json.load(f)
    except (OSError, ValueError):
        cache = {}
    groups = {}
    for top in ('Latest', 'Earlier versions'):
        for r, _, fs in os.walk(L(os.path.join(AUTO, top))):
            for f in fs:
                p = os.path.join(r, f)
                st = os.stat(p)
                if st.st_size >= 65536:
                    groups.setdefault(st.st_size, []).append((p, st.st_mtime_ns, top == 'Latest'))
    linked = saved = 0
    dates = load_dates()
    os.makedirs(ROOT, exist_ok=True)
    for size, paths in groups.items():
        if len(paths) < 2:
            continue
        keep = {}
        for p, mtime, newest in paths:
            key = f'{p}|{size}|{mtime}'
            h = cache.get(key) or cache.setdefault(key, file_sha(p))
            if h not in keep:
                keep[h] = p
                continue
            first = keep[h]
            if os.path.samefile(first, p):
                continue
            if file_sha(p) != file_sha(first):      # never trust the cache for a change
                continue
            tmp = p + '.link-partial'
            try:
                os.link(first, tmp)
                if newest:   # remember its own date BEFORE sharing, so the next backup does not copy it again
                    plain = p[4:]
                    own = os.stat(p).st_mtime_ns
                    old = dates.get(plain)
                    sig = old[0] if old and old[1] == str(ticks(own)) else f'{size}|{ticks(own)}'
                    with open(os.path.join(ROOT, 'linked-dates.tsv'), 'a', encoding='utf-8') as f:
                        f.write(f'{plain}\t{sig}\t{ticks(os.stat(first).st_mtime_ns)}\n')
                os.replace(tmp, p)
                linked += 1
                saved += size
            except OSError:
                if os.path.exists(tmp):
                    os.remove(tmp)
                keep[h] = p
    os.makedirs(os.path.dirname(cache_path), exist_ok=True)
    with open(cache_path + '.tmp', 'w', encoding='utf-8') as f:
        json.dump(cache, f)
    os.replace(cache_path + '.tmp', cache_path)
    return f'{linked} identical copies now stored once, {saved / 1e9:.2f} GB saved.'

def squeeze(p):
    """Replace one backup copy with a verified .gz of itself, if that saves at least a tenth. Returns bytes saved."""
    src = L(p); gz = src + '.gz'; tmp = gz + '.partial'
    st = os.stat(src)
    if st.st_size < 4096 or os.path.splitext(p)[1].lower() in PACKED | {'.gz'} or os.path.exists(gz):
        return 0
    h = hashlib.sha256()
    with open(src, 'rb') as f, open(tmp, 'wb') as raw:
        with gzip.GzipFile(filename='', mode='wb', fileobj=raw, mtime=0) as out:
            for b in iter(lambda: f.read(1 << 22), b''):
                h.update(b)
                out.write(b)
    with gzip.open(tmp) as f:
        ok = sha(f) == h.hexdigest()
    size = os.path.getsize(tmp)
    after = os.stat(src)
    if not ok or size > st.st_size * 0.9 or (after.st_size, after.st_mtime_ns) != (st.st_size, st.st_mtime_ns):
        os.remove(tmp)
        return 0
    os.utime(tmp, ns=(st.st_atime_ns, st.st_mtime_ns))
    os.replace(tmp, gz)
    os.remove(src)
    return st.st_size - size

def compress():
    """Everything that has been superseded is compressed. The final version of each file is never touched."""
    saved = count = 0
    # every older version; a copy that shares storage with a newest copy is left alone
    inside = {}
    for p, _, _ in earlier_items(0):
        st = os.stat(L(p))
        inside.setdefault(st.st_ino, [st.st_nlink, []])[1].append(p)
    for links, paths in inside.values():
        if links > len(paths):
            continue
        for p in paths:
            got = squeeze(p)
            if got:
                count += 1
                saved += got if links == 1 else got // links
    # backup copies of work you rejected and then replaced
    if os.path.exists(MAP):
        data = load_map()
        st_map = core_status(data['files'], prompts())
        backup = os.path.abspath(AUTO).lower() + os.sep
        dates = load_dates()
        for f in data['files']:
            if st_map[f['id']] != 'replaced':
                continue
            for role, p in versions(f):
                if role != 'latest' or not os.path.abspath(p).lower().startswith(backup) or p.endswith('.gz') or os.stat(L(p)).st_nlink > 1:
                    continue
                st = os.stat(L(p))
                sig = f'{st.st_size}|{ticks(st.st_mtime_ns)}'
                if p in dates and dates[p][1] == str(ticks(st.st_mtime_ns)):
                    sig = dates[p][0]
                got = squeeze(p)
                if got:
                    with open(os.path.join(ROOT, 'released.tsv'), 'a', encoding='utf-8') as out:
                        out.write(f"{p}\t{sig}\tcompressed\t-\n")
                    count += 1
                    saved += got
    return f'{count} old versions compressed, {saved / 1e9:.2f} GB saved.'

def cmd_compress(a):
    with contextlib.nullcontext() if a.inside_backup else backup_lock():
        print(compress())

def cmd_restore(a):
    src = a.file if a.file.endswith('.gz') else a.file + '.gz'
    out = a.to or src[:-3]
    with gzip.open(L(src)) as f, open(L(out), 'xb') as w:     # never overwrites
        for b in iter(lambda: f.read(1 << 22), b''):
            w.write(b)
    print(f'Restored to {out}. The compressed copy was kept.')

def cmd_dedupe(a):
    with contextlib.nullcontext() if a.inside_backup else backup_lock():
        print(dedupe())

PICK = """import sys, tkinter as tk
from tkinter import filedialog as d
r = tk.Tk(); r.withdraw(); r.attributes('-topmost', True)
k = sys.argv[1]
print(d.askdirectory() if k == 'folder' else d.askopenfilename(filetypes=[('Branch package', '*.zip')]) if k == 'open'
      else d.asksaveasfilename(defaultextension='.zip', filetypes=[('Branch package', '*.zip')]))
"""

def make_server(port=0, idle=90):
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    here = os.path.dirname(os.path.abspath(__file__))
    token = secrets.token_hex(16)
    state = {'seen': time.time(), 'busy': 0}
    one = threading.Lock()

    def command(body):
        kind = body.get('action')
        text = str(body.get('text') or '').strip()
        path = str(body.get('path') or '').strip().strip('"')
        me = [sys.executable, os.path.abspath(__file__)]
        if kind == 'cut' and text and path:
            return me + ['cut', text, path]
        if kind == 'graft' and path:
            return me + ['graft', path]
        if kind == 'archive' and path:
            return me + ['archive', path] + (['--match', text] if text else ['--days', str(int(body.get('days', 30)))]) + (['--release'] if body.get('release') is True else [])
        if kind == 'compress':
            return me + ['compress']
        if kind == 'dedupe':
            return me + ['dedupe']
        if kind == 'core':
            return me + ['core']
        if kind in ('update', 'tidy'):
            # The same build the backup script runs: same shape file, same previews cache, same local model log.
            mr = os.path.join(ROOT, 'File life map')
            out = os.path.join(mr, '_tidying')
            py = os.path.join(here, 'map', 'venv', 'Scripts', 'python.exe')
            return [py if os.path.exists(py) else sys.executable, os.path.join(here, 'map', 'filemap.py'), '--backup-root', AUTO,
                    '--viewer', os.path.join(here, 'map', 'viewer.html'), '--out', out,
                    '--state', os.path.join(here, 'map', 'shape.json'),
                    '--previews', os.path.join(mr, 'previews'),
                    '--local-log', os.path.join(my_documents(), 'Claude Archive', 'Local model log')] + (['--regroup'] if kind == 'tidy' else [])
        return None

    def rebuild(cmd):
        # Held under the backup's lock for the whole build, so a backup run and the button never write the
        # shape file or the previews at the same time. The map being replaced is kept, as the backup script does.
        mr = os.path.join(ROOT, 'File life map')
        out = os.path.join(mr, '_tidying')
        names = ('File life map.html', 'file-life-map.json', 'file-life-map.graphml')
        with backup_lock():
            if os.path.isdir(out):
                shutil.rmtree(out)          # this button's own unfinished build, nothing of yours
            os.makedirs(out)
            try:
                r = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace',
                                   env={**os.environ, 'PYTHONUTF8': '1'}, creationflags=0x08000000, timeout=20 * 60)
            except subprocess.TimeoutExpired:
                return False, 'The build ran over 20 minutes and was stopped. The map is unchanged.'
            if r.returncode != 0 or not all(os.path.exists(os.path.join(out, n)) for n in names):
                return False, ((r.stderr or r.stdout).strip()[-700:] or 'The build did not finish.') + ' The map is unchanged.'
            for n in names:
                cur = os.path.join(mr, n)
                if os.path.exists(cur):
                    keep = os.path.join(mr, 'Earlier maps', datetime.fromtimestamp(os.path.getmtime(cur)).strftime('%Y-%m-%d'))
                    os.makedirs(keep, exist_ok=True)
                    shutil.copy2(cur, os.path.join(keep, n))
                os.replace(os.path.join(out, n), cur)
            shutil.rmtree(out)
        return True, 'Map updated. Reload the page to see it.'

    def run(body):
        cmd = command(body)
        if not cmd:
            return False, 'Fill in the box first.'
        if body.get('action') in ('update', 'tidy'):
            return rebuild(cmd)
        r = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace', env={**os.environ, 'PYTHONUTF8': '1'}, creationflags=0x08000000)
        out = (r.stdout if r.returncode == 0 else (r.stderr or r.stdout)).strip()
        return r.returncode == 0, out[-700:]

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def send(self, code, body, kind='application/json'):
            self.send_response(code)
            self.send_header('Content-Type', kind + '; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(body)

        def ours(self):
            return self.headers.get('Host') in (f'127.0.0.1:{self.server.server_port}', f'localhost:{self.server.server_port}')

        def serve_file(self, root, rel):
            """Read-only: a file that really lies inside `root`. No '..', no absolute paths, no drive letters, no symlink out."""
            import mimetypes
            from urllib.parse import unquote
            rel = unquote(rel)
            if not rel or '\x00' in rel or '\\' in rel or rel.startswith('/') or ':' in rel or any(p in ('', '.', '..') for p in rel.split('/')):
                return self.send(404, b'{}')
            base = os.path.realpath(root)
            full = os.path.realpath(os.path.join(base, *rel.split('/')))
            try:
                inside = os.path.commonpath([base, full]) == base
            except ValueError:
                inside = False
            if not inside or not os.path.isfile(full):
                return self.send(404, b'{}')
            size = os.path.getsize(full)
            kind = {'.webp': 'image/webp', '.js': 'text/javascript', '.mp4': 'video/mp4', '.webm': 'video/webm', '.json': 'application/json'}.get(os.path.splitext(full)[1].lower()) or mimetypes.guess_type(full)[0] or 'application/octet-stream'
            start, end, code = 0, size - 1, 200
            rng = self.headers.get('Range')
            if rng and rng.startswith('bytes=') and size:
                a, _, b = rng[6:].split(',')[0].partition('-')
                try:
                    start = int(a) if a else max(0, size - int(b))
                    end = min(int(b), size - 1) if (a and b) else size - 1
                    code = 206
                except ValueError:
                    start, end, code = 0, size - 1, 200
                if start > end or start >= size:
                    self.send_response(416); self.send_header('Content-Range', f'bytes */{size}'); self.end_headers(); return
            self.send_response(code)
            self.send_header('Content-Type', kind)
            self.send_header('Content-Length', str(end - start + 1 if size else 0))
            self.send_header('Accept-Ranges', 'bytes')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Cache-Control', 'no-store')
            if code == 206:
                self.send_header('Content-Range', f'bytes {start}-{end}/{size}')
            self.end_headers()
            if size:
                with open(full, 'rb') as f:
                    f.seek(start); left = end - start + 1
                    while left > 0:
                        chunk = f.read(min(1 << 20, left))
                        if not chunk:
                            break
                        try:
                            self.wfile.write(chunk)
                        except OSError:
                            break
                        left -= len(chunk)

        def do_GET(self):
            route = self.path.split('?')[0]
            if not self.ours():
                return self.send(404, b'{}')
            if route.startswith('/previews/'):      # the map's preview pictures: File life map\previews only
                state['seen'] = time.time()
                return self.serve_file(os.path.join(ROOT, 'File life map', 'previews'), route[len('/previews/'):])
            if route.startswith('/backup/'):        # "Open the original" for a copy kept in Auto backup: that folder only
                state['seen'] = time.time()
                return self.serve_file(AUTO, route[len('/backup/'):])
            if route != '/':
                return self.send(404, b'{}')
            state['seen'] = time.time()
            with open(os.path.join(ROOT, 'File life map', 'File life map.html'), 'rb') as f:
                page = f.read()
            # The map is built to be opened from disk (file://). Served from here (http) a browser blocks file:// links,
            # so for this page only (the file on disk is not changed): a copy kept in Auto backup is pointed at /backup/...
            # (served read-only below), and any other file:// address is set aside so nothing tries a blocked link.
            from urllib.parse import quote
            mine = ('file:///' + quote(os.path.realpath(AUTO).replace('\\', '/'), safe='/:') + '/').encode()
            page = page.replace(b'"url": "' + mine, b'"url": "/backup/')
            page = page.replace(b'"url": "file:///', b'"u0": "file:///')
            page = page.replace(b'location.protocol==="file:"', b'!0', 1)
            with open(os.path.join(here, 'map', 'actions.js'), encoding='utf-8') as f:
                # a page on http can't open file:// links, so a link to a copy in Auto backup is pointed at this server instead
                js = (f'<script>window.__token="{token}";window.__auto={json.dumps(os.path.realpath(AUTO).replace(chr(92), "/"))};\n'
                      'document.addEventListener("click",function(e){var a=e.target.closest&&e.target.closest("a.ex-open");if(!a)return;'
                      'var h=a.getAttribute("href")||"";if(h.indexOf("file:///")!==0)return;var p;try{p=decodeURIComponent(h.slice(8)).replace(/\\\\/g,"/")}catch(x){return}'
                      'var b=window.__auto.replace(/\\/+$/,"").toLowerCase()+"/";if(p.toLowerCase().indexOf(b)!==0)return;'
                      'a.setAttribute("href","/backup/"+p.slice(b.length).split("/").map(encodeURIComponent).join("/"))},true);\n'
                      + f.read() + '</script>').encode()
            i = page.rfind(b'</body>')
            self.send(200, page[:i] + js + page[i:] if i >= 0 else page + js, 'text/html')

        def do_POST(self):
            if not self.ours() or self.headers.get('X-Token') != token:
                return self.send(403, b'{}')
            state['seen'] = time.time()
            try:
                body = json.loads(self.rfile.read(min(int(self.headers.get('Content-Length', 0)), 65536)) or b'{}')
                if self.path == '/ping':
                    ok, msg = True, ''
                elif self.path == '/pick' and body.get('kind') in ('folder', 'open', 'save'):
                    r = subprocess.run([sys.executable, '-c', PICK, body['kind']], capture_output=True, text=True, encoding='utf-8', env={**os.environ, 'PYTHONUTF8': '1'})
                    ok, msg = True, r.stdout.strip()
                elif self.path == '/run':
                    if not one.acquire(blocking=False):
                        ok, msg = False, 'Another task is still running.'
                    else:
                        state['busy'] += 1
                        try:
                            ok, msg = run(body)
                        finally:
                            state['busy'] -= 1
                            state['seen'] = time.time()
                            one.release()
                else:
                    return self.send(404, b'{}')
            except Exception as e:
                ok, msg = False, str(e)
            self.send(200, json.dumps({'ok': ok, 'message': msg}).encode())

    server = ThreadingHTTPServer(('127.0.0.1', port), Handler)

    def watch():   # closes itself once the page has gone: nothing stays running
        while True:
            time.sleep(5)
            if not state['busy'] and time.time() - state['seen'] > idle:
                server.shutdown()
                return
    threading.Thread(target=watch, daemon=True).start()
    return server, token

def cmd_serve(a):
    server, _ = make_server(a.port, a.idle)
    url = f'http://127.0.0.1:{server.server_port}/'
    print(f'Memory map open at {url}. This closes by itself after you close the page.', flush=True)
    if not a.no_browser:
        os.startfile(url)
    server.serve_forever()

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = ap.add_subparsers(dest='cmd', required=True)
    s.add_parser('core').set_defaults(fn=cmd_core)
    p = s.add_parser('cut'); p.add_argument('text'); p.add_argument('package'); p.set_defaults(fn=cmd_cut)
    p = s.add_parser('graft'); p.add_argument('package'); p.set_defaults(fn=cmd_graft)
    p = s.add_parser('archive'); p.add_argument('folder'); p.add_argument('--match'); p.add_argument('--days', type=int, default=30); p.add_argument('--release', action='store_true'); p.set_defaults(fn=cmd_archive)
    p = s.add_parser('compress'); p.add_argument('--inside-backup', action='store_true'); p.set_defaults(fn=cmd_compress)
    p = s.add_parser('restore'); p.add_argument('file'); p.add_argument('--to'); p.set_defaults(fn=cmd_restore)
    p = s.add_parser('dedupe'); p.add_argument('--inside-backup', action='store_true'); p.set_defaults(fn=cmd_dedupe)
    p = s.add_parser('serve'); p.add_argument('--port', type=int, default=0); p.add_argument('--idle', type=int, default=90); p.add_argument('--no-browser', action='store_true'); p.set_defaults(fn=cmd_serve)
    a = ap.parse_args()
    a.fn(a)

if __name__ == '__main__':
    main()
