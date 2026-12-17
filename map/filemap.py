#!/usr/bin/env python3
"""File life map pipeline.

Reads Claude Code transcripts and builds, for every file Claude touched:
  - its life story (born, edited, read, ran, copied, moved, deleted), with the exact change where the
    transcript holds it, and the message of yours that led to each step;
  - a graph of files, sessions and folders, with machine-learned structure:
      * text embeddings of each file's content and context (TF-IDF + truncated SVD / LSA, scikit-learn),
        or a neural sentence model when one is available (sentence-transformers, all-MiniLM-L6-v2);
      * "related" links from cosine similarity of those embeddings (k nearest neighbours);
      * communities found with the Leiden algorithm (leidenalg + python-igraph);
      * node2vec structural embeddings (biased random walks + gensim Word2Vec);
      * a 3D layout from UMAP over both embeddings (umap-learn);
  - exports: GraphML (networkx), a JSON file for the viewer, and the viewer page itself.

Input: Claude Code's local transcript files (~/.claude/projects/**/*.jsonl), or event files exported from
remote sessions (same records, wrapped). Nothing is changed on disk except the output folder.
"""
import argparse, glob, json, math, os, re, sys, hashlib, random, warnings
warnings.filterwarnings('ignore', category=FutureWarning)
warnings.filterwarnings('ignore', message='n_jobs value')
from collections import defaultdict, Counter
from datetime import datetime, timedelta, timezone

HOME_WIN = os.environ.get("USERPROFILE") or os.path.expanduser("~")
USER_NAME = re.split(r"[\\/]", HOME_WIN.rstrip("\\/"))[-1].lower()

# ---------------------------------------------------------------- reading transcripts
def records_from_file(path, session_hint=None):
    """Yield normalized records: {t, kind, session, msg_content, tool_result_struct, synthetic, cwd}."""
    with open(path, encoding='utf-8', errors='replace') as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except Exception:
                continue
            # local Claude Code JSONL: {"type":"user"|"assistant","message":{...},"timestamp":..,"sessionId":..,"toolUseResult":..,"cwd":..}
            kind = r.get('type') or r.get('kind')
            if kind == 'file-history-snapshot' and isinstance(r.get('snapshot'), dict):
                snap = r['snapshot']
                yield {'t': snap.get('timestamp') or r.get('timestamp'), 'kind': 'snapshot',
                       'session': r.get('sessionId') or session_hint or os.path.splitext(os.path.basename(path))[0],
                       'content': snap.get('trackedFileBackups') or {}, 'result': None, 'synthetic': False,
                       'sidechain': False, 'cwd': r.get('cwd'), 'file': path}
                continue
            if kind not in ('user', 'assistant'):
                continue
            msg = r.get('message') or {}
            t = r.get('timestamp') or r.get('created_at')
            yield {
                't': t,
                'kind': kind,
                'session': r.get('sessionId') or r.get('session_id') or session_hint or os.path.splitext(os.path.basename(path))[0],
                'content': msg.get('content'),
                'result': r.get('toolUseResult') if 'toolUseResult' in r else r.get('tool_use_result'),
                'synthetic': bool(r.get('isSynthetic') or r.get('isMeta') or r.get('isCompactSummary')),
                'sidechain': bool(r.get('isSidechain') or r.get('parent_tool_use_id')),
                'cwd': r.get('cwd'),
            }

def tkey(t):
    d = parse_time(t)
    if not d:
        return 0.0
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.timestamp()

def parse_time(t):
    if not t:
        return None
    t = t.replace('Z', '+00:00')
    try:
        return datetime.fromisoformat(t)
    except Exception:
        return None

# ---------------------------------------------------------------- paths
EXT = r"(?:md|txt|ps1|psm1|py|js|mjs|cjs|ts|tsx|jsx|json|jsonl|html|htm|css|csv|xml|yml|yaml|toml|ini|cfg|bat|cmd|sh|blend|blend1|png|jpg|jpeg|gif|webp|svg|mp4|mov|mkv|webm|wav|mp3|flac|exr|hdr|pdf|zip|7z|log|out|glb|gltf|fbx|obj|riv|lottie|apk|exe|dll|sqlite|db|env|lock|rs|go|java|kt|swift|c|cpp|h|hpp|cs|stl|ply|3mf|usdz|usd|abc|psd|tif|tiff|bmp|ico|avif|heic|m4a|aac|ogg|opus|aif|aiff|m4v|avi|srt|vtt|frag|vert|glsl|wgsl|ttf|otf|woff2|docx|xlsx|pptx|ipynb|mid|midi)"
WIN_ABS = re.compile(r"""(?:[A-Za-z]:[\\/]|\\\\)[^"'`|<>*?\r\n]*?\.""" + EXT + r"""\b""", re.I)
GITBASH_ABS = re.compile(r"""(?<![\w:.\\/-])/[a-z]/(?:[^"'`|<>*?\r\n ]|\\ )*?\.""" + EXT + r"""\b""", re.I)
TILDE = re.compile(r"""~[\\/][^"'`|<>*?\r\n]*?\.""" + EXT + r"""\b""", re.I)
QUOTED_REL = re.compile(r"""["']([^"'\r\n<>|*?:]{1,160}\.""" + EXT + r""")["']""", re.I)
BARE_REL = re.compile(r"""(?<![\w./\\-])((?:[\w.-]+[\\/])*[\w.-]+\.""" + EXT + r""")\b""", re.I)
CD = re.compile(r"""(?:^|[\n;&|]\s*)(?:cd|Set-Location|Push-Location|pushd)\s+(?:-Path\s+|-LiteralPath\s+)?["']?([^"'\n;&|]+?)["']?\s*(?=$|[\n;&|])""", re.I)
DOLLARVAR = re.compile(r"""\$([A-Za-z_]\w*)\s*=\s*['"]([^'"\n]+)['"]""")

def norm(p, cwd=None):
    if not p:
        return None
    p = p.strip().strip('"').strip("'").strip()
    if not p or len(p) > 400:
        return None
    if p.startswith('~'):
        p = HOME_WIN + p[1:]
    m = re.match(r'^/([a-zA-Z])/(.*)$', p)
    if m:
        p = m.group(1).upper() + ':\\' + m.group(2)
    p = p.replace('/', '\\')
    p = re.sub(r'\\\\+', r'\\', p) if not p.startswith('\\\\') else p
    if not re.match(r'^[A-Za-z]:\\', p):
        if cwd and re.match(r'^[A-Za-z]:\\', cwd):
            p = cwd.rstrip('\\') + '\\' + p
        else:
            return None
    # collapse . and ..
    parts = []
    for seg in p.split('\\'):
        if seg in ('', '.'):
            continue
        if seg == '..':
            if len(parts) > 1:
                parts.pop()
            continue
        parts.append(seg)
    if not parts:
        return None
    parts[0] = parts[0].upper()
    out = '\\'.join(parts)
    if '$' in out or '{' in out or '%' in out:
        return None
    return out

def key(p):
    return p.lower()

HEREDOC = re.compile(r"""(?:\bcat|\btee(?:\s+-a)?)\s*(>>?)?\s*["']?([^"'\n<>|]+?)["']?\s*<<-?\s*['"]?(\w+)['"]?[^\n]*\n(.*?)\n\3[ \t]*(?=\n|$)""", re.S)
HEREDOC_REV = re.compile(r"""\bcat\s*<<-?\s*['"]?(\w+)['"]?\s*>(>?)\s*["']?([^"'\n<>|]+?)["']?[ \t]*\n(.*?)\n\1[ \t]*(?=\n|$)""", re.S)
JUNK = re.compile(r"""[;*?|<>]|\s-[A-Za-z]|^-|\$|%|\s&\s|&\s""")

def split_segments(cmd):
    """Split a shell line into simple commands on newlines, ; && || (quotes respected, roughly)."""
    segs, cur, q, i = [], [], None, 0
    while i < len(cmd):
        ch = cmd[i]
        if q:
            cur.append(ch)
            if ch == q: q = None
        elif ch in '"\'':
            q = ch; cur.append(ch)
        elif ch in '\n;' or cmd.startswith('&&', i) or cmd.startswith('||', i):
            segs.append(''.join(cur)); cur = []
            if cmd.startswith(('&&', '||'), i): i += 1
        else:
            cur.append(ch)
        i += 1
    segs.append(''.join(cur))
    return [x.strip() for x in segs if x.strip()]

BASHVAR = re.compile(r"""(?:^|[\s;&(])(?:export\s+)?([A-Za-z_]\w*)=(?:"([^"\n]*)"|'([^'\n]*)'|([^\s;&|]+))""")

def _expand(seg, vars_):
    seg = re.sub(r'\$\{([A-Za-z_]\w*)\}', lambda m: vars_.get(m.group(1), m.group(0)), seg)
    return re.sub(r'\$([A-Za-z_]\w*)', lambda m: vars_.get(m.group(1), m.group(0)), seg)

def _args(seg):
    import shlex
    try:
        return shlex.split(seg, posix=True)
    except Exception:
        return seg.split()

def copy_move(seg, here):
    """cp/mv/Copy-Item/Move-Item: [(src, dst, 'copy'|'move')] with dst completed to a file path."""
    a = _args(seg)
    if not a:
        return []
    verb = a[0].lower()
    kind = 'copy' if verb in ('cp', 'copy', 'copy-item', 'cpi') else 'move' if verb in ('mv', 'move', 'move-item', 'mi', 'move-item') else None
    if not kind:
        return []
    srcs, dst, i = [], None, 1
    while i < len(a):
        x = a[i]
        xl = x.lower()
        if xl in ('-destination', '-dest'):
            dst = a[i + 1] if i + 1 < len(a) else None; i += 2; continue
        if xl in ('-path', '-literalpath'):
            if i + 1 < len(a): srcs.append(a[i + 1])
            i += 2; continue
        if x.startswith('-') or x.startswith('/') and len(x) <= 4:
            i += 1; continue
        srcs.append(x); i += 1
    if dst is None and len(srcs) >= 2:
        dst = srcs.pop()
    out = []
    for sp in srcs:
        if any(c in sp for c in '*?$'):
            continue
        S = norm(sp, here); D = norm(dst, here) if dst else None
        if not S or not D:
            continue
        if not re.search(r'\.\w{1,8}$', D.split('\\')[-1]) or (dst or '').endswith(('/', '\\')):
            D = D + '\\' + S.split('\\')[-1]
        if re.search(r'\.' + EXT + r'$', S, re.I):
            out.append((S, D, kind))
    return out

REDIR_NULL = re.compile(r'''(?:(?<=\s)|^)(?:\d|&)?>>?\s*(?:/dev/null|\$null|NUL\b|&\d)''', re.I)


def paths_in_command(cmd, cwd):
    """What a shell command did to files, in order.
    Returns (heredoc_writes [(path, content, append)], actions [(path, role, other)], cwd_after)."""
    bodies = []
    def take(m, rev=False):
        if rev:
            delim, app, path, body = m.group(1), m.group(2), m.group(3), m.group(4)
            app = '>' + app
        else:
            app, path, delim, body = m.group(1), m.group(2), m.group(3), m.group(4)
        if app is None:
            return ' '
        bodies.append((path.strip(), body, app == '>>'))
        return ' \x00HD%d\x00 ' % (len(bodies) - 1)
    stripped = HEREDOC.sub(lambda m: take(m), cmd)
    stripped = HEREDOC_REV.sub(lambda m: take(m, True), stripped)
    # any other heredoc body (python - <<'EOF' ...) is program text: only the files it opens count, read from the body
    progs = []
    def take_prog(m):
        progs.append(m.group(2))
        return ' \x00PG%d\x00 ' % (len(progs) - 1)
    stripped = re.sub(r"""<<-?\s*['"]?(\w+)['"]?[^\n]*\n(.*?)\n\1[ \t]*(?=\n|$)""", take_prog, stripped, flags=re.S)
    vars_ = dict(DOLLARVAR.findall(stripped))
    here = cwd
    out_writes, found = [], []
    for seg in split_segments(stripped):
        for m in BASHVAR.finditer(seg):
            vars_[m.group(1)] = next(g for g in m.groups()[1:] if g is not None)
        for m in DOLLARVAR.finditer(seg):
            vars_[m.group(1)] = m.group(2)
        seg_x = _expand(seg, vars_)
        # redirections (2>/dev/null, 2>&1, >$null, &>NUL) are not files and must never join a path
        seg_x = REDIR_NULL.sub(' ', seg_x)
        for hm in re.finditer(r'\x00HD(\d+)\x00', seg_x):
            path, body, app = bodies[int(hm.group(1))]
            pth = norm(_expand(path, vars_), here)
            if pth:
                out_writes.append((pth, body, app))
        seg_x = re.sub(r'\x00HD\d+\x00', ' ', seg_x)
        for pm in re.finditer(r'\x00PG(\d+)\x00', seg_x):
            for tok, role in program_file_ops(progs[int(pm.group(1))]):
                p = norm(tok, here)
                if p:
                    found.append((p, role, None))
        seg_x = re.sub(r'\x00PG\d+\x00', ' ', seg_x)
        m = re.match(r"""^(?:cd|Set-Location|Push-Location|pushd|sl)\s+(?:-Path\s+|-LiteralPath\s+)?["']?([^"'\n]+?)["']?\s*$""", re.sub(r'\s+\d?>>?\s*\S+', '', seg_x), re.I)
        if m:
            c = norm(m.group(1), here)
            if c and not re.search(r'\.' + EXT + r'$', c, re.I) and not re.search(r'[<>|&]', c):
                here = c
            continue
        cm = copy_move(seg_x, here)
        seen = set()
        for S, D, kind in cm:
            found.append((S, kind, D)); found.append((D, kind + '-dst', S))
            seen.add(key(S)); seen.add(key(D))
        raw = []
        for rx in (WIN_ABS, GITBASH_ABS, TILDE):
            raw += [mm.group(0) for mm in rx.finditer(seg_x)]
        raw += [mm.group(1) for mm in QUOTED_REL.finditer(seg_x)]
        if here:
            for mm in BARE_REL.finditer(seg_x):
                tok = mm.group(1)
                before = seg_x[max(0, mm.start(1) - 1):mm.start(1)]
                after = seg_x[mm.end(1):mm.end(1) + 1]
                if before in (':', '$', '%', '*', '-') or after in ('*',):
                    continue
                if re.search(r'-(?:Filter|Include|Exclude|Name|Pattern)\s+["\']?$', seg_x[:mm.start(1)], re.I):
                    continue
                if tok.lower().startswith(('www.', 'http')) or re.match(r'^[\d.]+$', tok):
                    continue
                raw.append(tok)
        for tok in raw:
            if JUNK.search(tok.strip()) or re.search(r'[<>|]', tok):
                continue
            name = re.split(r'[\\/]', tok.strip())[-1]
            if not re.match(r'^[^.\s][^\\/]*\.\w+$', name) or name.startswith(('-', '.')):
                continue
            p = norm(tok, here)
            if not p or key(p) in seen:
                continue
            seen.add(key(p))
            found.append((p, role_in_command(seg_x, tok), None))
    return out_writes, found, here

PROG_OPEN = re.compile(r"""\bopen\(\s*(?:r|f)?(['"])([^'"\n{}]+?)\1\s*(?:,\s*(?:mode\s*=\s*)?(['"])([rwaxbt+]+)\3)?""")
PROG_PATH = re.compile(r"""\bPath\(\s*(?:r|f)?(['"])([^'"\n{}]+?)\1\s*\)\s*\.\s*(write_text|write_bytes|read_text|read_bytes|unlink|open)\b""")

def program_file_ops(body):
    """Files a script given on stdin (python - <<EOF) opens by a literal name: [(path, 'write'|'read'|'delete')] in order."""
    hits = []
    for m in PROG_OPEN.finditer(body):
        mode = m.group(4) or 'r'
        hits.append((m.start(), m.group(2), 'write' if any(c in mode for c in 'wax+') else 'read'))
    for m in PROG_PATH.finditer(body):
        op = m.group(3)
        hits.append((m.start(), m.group(2), 'write' if op.startswith('write') else 'delete' if op == 'unlink' else 'read'))
    out, last = [], {}
    written = {t.lower() for _, t, r in hits if r == 'write'}
    for _, tok, role in sorted(hits):
        if role == 'read' and tok.lower() in written:
            continue          # a script that reads a file and writes it back changed it: one step, the write
        name = re.split(r'[\\/]', tok.strip())[-1]
        if not re.match(r'^[^.\s][^\\/]*\.\w+$', name):
            continue
        if last.get(tok.lower()) == role:
            continue
        last[tok.lower()] = role
        out.append((tok.strip(), role))
    return out

def role_in_command(cmd, token):
    t = re.escape(token)
    c = cmd
    if re.search(r'\bgit\s+rm\b[^\n;|]*' + t, c, re.I):
        return 'delete'
    if re.search(r'\bgit\s+mv\b[^\n;|]*' + t, c, re.I):
        return 'move'
    if re.search(r'\bgit\s+add\b[^\n;|]*' + t, c, re.I):
        return 'git'
    if re.search(r'(?:Remove-Item|\brm\b|\bdel\b|\berase\b|\brmdir\b)[^\n;|]*' + t, c, re.I):
        return 'delete'
    if re.search(r'(?:Move-Item|\bmv\b|\bmove\b|Rename-Item|\bren\b)[^\n;|]*' + t, c, re.I):
        return 'move'
    if re.search(r'(?:Copy-Item|\bcp\b|\bcopy\b|\brobocopy\b|\bxcopy\b)[^\n;|]*' + t, c, re.I):
        return 'copy'
    if re.search(r'(?:>>?\s*["\']?' + t + r'|Out-File[^\n;|]*' + t + r'|Set-Content[^\n;|]*' + t + r'|Add-Content[^\n;|]*' + t +
                 r'|New-Item[^\n;|]*' + t + r'|\bcat\s*>+\s*["\']?' + t + r'|tee\s+(?:-a\s+)?["\']?' + t + r'|open\([^)]*' + t + r'[^)]*["\']w)', c, re.I):
        return 'write'
    if re.search(r'(?:\bpython3?\b|\bnode\b|\bpowershell\b[^\n]*-File|\bpwsh\b[^\n]*-File|&\s*["\']?|\bbash\b|\bsh\b|\bblender\b[^\n]*(?:-P|--python))\s*["\']?' + t, c, re.I):
        return 'run'
    if re.search(r'(?:Get-Content|\bcat\b|\btype\b|\bhead\b|\btail\b|Select-String|\bgrep\b|Get-FileHash|Test-Path|Get-Item|\bls\b|Get-ChildItem|\bjq\b|\bwc\b|\bopen\(\s*[rf]?["\'])[^\n;|]*' + t, c, re.I):
        return 'read'
    return 'mention'

# ---------------------------------------------------------------- building the story
def text_of(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        out = []
        for b in content:
            if isinstance(b, dict) and b.get('type') == 'text':
                out.append(b.get('text', ''))
        return '\n'.join(out)
    return ''

def is_tool_result(content):
    return isinstance(content, list) and any(isinstance(b, dict) and b.get('type') == 'tool_result' for b in content)

def diff_lines(old, new, limit=60):
    import difflib
    a = (old or '').splitlines(); b = (new or '').splitlines()
    out = []
    for line in difflib.unified_diff(a, b, lineterm='', n=1):
        if line.startswith(('---', '+++')):
            continue
        if line.startswith('@@'):
            out.append([' ', '…']); continue
        out.append([line[0] if line[0] in '+-' else ' ', line[1:][:220]])
        if len(out) >= limit:
            out.append([' ', '… more lines not shown']); break
    return out

def plural(n, w):
    return f'{n} {w}' + ('' if n == 1 else 's')

def short(s, n=260):
    s = re.sub(r'\s+', ' ', s or '').strip()
    return s if len(s) <= n else s[:n - 1].rstrip() + '…'

SYSTEM_PROMPT_PREFIXES = ('<', 'Base directory for this skill', 'This session is being continued', 'A session-scoped', 'Caveat:', '[Request interrupted')

ROLE_KIND = {'git': 'git', 'write': 'edit', 'delete': 'delete', 'move': 'move', 'copy': 'copy', 'run': 'run', 'read': 'read', 'mention': 'mention'}

TXT_KEEP = 512 * 1024   # text kept per step for previews of earlier versions

def build(records, session_meta, exists=None):
    records = [r for r in records if r['t']]
    records.sort(key=lambda r: tkey(r['t']))
    files = {}            # key -> file dict
    content_cache = {}    # key -> last known full text
    tool_uses = {}        # tool_use_id -> (record, block)
    last_prompt = {}      # session -> (text, time)
    session_cwd = {k: v['cwd'] for k, v in session_meta.items() if v.get('cwd')}
    sessions = {}
    turn_files = defaultdict(set)   # (session, prompt time) -> file keys touched in that turn
    links = set()                   # (from key, to key, 'copy'|'move')
    snap_seen = {}

    def file_for(p):
        k = key(p)
        if k not in files:
            files[k] = {'id': 'f' + hashlib.sha1(k.encode()).hexdigest()[:10], 'path': p, 'name': p.split('\\')[-1],
                        'folder': '\\'.join(p.split('\\')[:-1]), 'ev': [], 'text': []}
        return files[k]

    def add(p, kind, rec, what, diff=None, src='Transcript', exact=True, extra_text=None):
        f = file_for(p)
        lp = last_prompt.get(rec['session'])
        ev = {'t': rec['t'], 'k': kind, 's': rec['session'], 'what': what, 'src': src, 'exact': exact}
        if lp:
            ev['why'] = short(lp[0], 300); ev['whyAt'] = lp[1]
            turn_files[(rec['session'], lp[1])].add(key(p))
        if diff:
            ev['diff'] = diff
        # first time we see it: a write is its birth, anything else means it existed before these transcripts
        if not f['ev']:
            if kind in ('edit',) and src == 'Write' or kind == 'born':
                ev['k'] = 'born'
        f['ev'].append(ev)
        if extra_text:
            f['text'].append(extra_text[:4000])
        if lp:
            f['text'].append(lp[0][:600])
        sessions.setdefault(rec['session'], {'id': rec['session'], 'first': rec['t'], 'last': rec['t'], 'prompts': []})
        sessions[rec['session']]['last'] = rec['t']

    for r in records:
        s = r['session']
        sessions.setdefault(s, {'id': s, 'first': r['t'], 'last': r['t'], 'prompts': []})
        sessions[s]['last'] = r['t']
        if r.get('cwd'):
            session_cwd[s] = r['cwd']
        c = r['content']
        if r['kind'] == 'snapshot':
            # Claude Code keeps a copy of each file before it edits it: ~/.claude/file-history/<session>/<name>@v<N>
            hist_dir = None
            if r.get('file'):
                proj = os.path.dirname(r['file'])
                hist_dir = os.path.join(os.path.dirname(os.path.dirname(proj)), 'file-history', r['session'])
            for fp, info in (c or {}).items():
                if not isinstance(info, dict):
                    continue
                pth = norm(fp, session_cwd.get(s))
                if not pth:
                    continue
                k = key(pth)
                ver = info.get('version'); bname = info.get('backupFileName')
                seen_v = snap_seen.setdefault(k, set())
                if (ver, bname) in seen_v:
                    continue
                seen_v.add((ver, bname))
                rr = dict(r); rr['t'] = info.get('backupTime') or r['t']
                where = os.path.join(hist_dir, bname) if (hist_dir and bname) else None
                txt = None
                if where and os.path.exists(where):
                    try:
                        txt = open(where, encoding='utf-8', errors='replace').read()
                    except Exception:
                        txt = None
                if bname:
                    add(pth, 'version', rr, f'Claude Code saved version {ver} of this file before changing it.', None, 'File history', True, txt)
                    files[k]['ev'][-1]['copyAt'] = where
                    if txt is not None and k not in content_cache:
                        content_cache[k] = txt
            continue
        if r['kind'] == 'user':
            if is_tool_result(c):
                for b in c:
                    if not isinstance(b, dict) or b.get('type') != 'tool_result':
                        continue
                    txt = b.get('content')
                    if isinstance(txt, list):
                        txt = '\n'.join(x.get('text', '') for x in txt if isinstance(x, dict))
                    m = re.search(r'Shell cwd was reset to (.+)', txt or '')
                    if m:
                        session_cwd[s] = m.group(1).strip()
                    tu = tool_uses.get(b.get('tool_use_id'))
                    if tu and b.get('is_error'):
                        tu[2]['error'] = short(str(txt), 200)
                continue
            if r['synthetic'] or r['sidechain']:
                continue
            t = text_of(c).strip()
            if not t or t.startswith(SYSTEM_PROMPT_PREFIXES):
                continue
            hide = session_meta.get(s, {}).get('hide_prompts_from')
            if hide and r['t'] >= hide:
                t = '(Your message from this point is not shown in this sample.)'
            last_prompt[s] = (t, r['t'])
            sessions[s]['prompts'].append({'t': r['t'], 'text': short(t, 400)})
            continue
        # assistant
        if not isinstance(c, list):
            continue
        for b in c:
            if not isinstance(b, dict) or b.get('type') != 'tool_use':
                continue
            name, inp = b.get('name'), b.get('input') or {}
            state = {}
            tool_uses[b.get('id')] = (r, b, state)
            cwd = session_cwd.get(s)
            if name == 'Write' and inp.get('file_path'):
                p = norm(inp['file_path'], cwd)
                if not p: continue
                k = key(p); new = inp.get('content', '')
                old = content_cache.get(k)
                first = k not in files
                d = diff_lines(old, new) if old is not None else [['+', l[:220]] for l in new.splitlines()[:40]] + ([[' ', f'… {len(new.splitlines()) - 40} more lines']] if len(new.splitlines()) > 40 else [])
                add(p, 'born' if first else 'edit', r, ('Written by Claude, ' if first else 'Rewritten in full, ') + plural(len(new.splitlines()), 'line') + '.', d, 'Write', True, new)
                content_cache[k] = new
                if len(new) <= TXT_KEEP: files[k]['ev'][-1]['_txt'] = new
            elif name in ('Edit', 'MultiEdit') and inp.get('file_path'):
                p = norm(inp['file_path'], cwd)
                if not p: continue
                k = key(p)
                edits = inp.get('edits') or [{'old_string': inp.get('old_string', ''), 'new_string': inp.get('new_string', ''), 'replace_all': inp.get('replace_all')}]
                d = []
                for e in edits:
                    d += diff_lines(e.get('old_string', ''), e.get('new_string', ''), 40)
                if k in content_cache:
                    txt = content_cache[k]
                    for e in edits:
                        txt = txt.replace(e.get('old_string', ''), e.get('new_string', ''), -1 if e.get('replace_all') else 1)
                    content_cache[k] = txt
                add(p, 'edit', r, f'Edited by Claude: {len(edits)} change{"s" if len(edits) > 1 else ""}.', d, 'Edit', True, ' '.join(e.get('new_string', '') for e in edits))
                if k in content_cache and len(content_cache[k]) <= TXT_KEEP: files[k]['ev'][-1]['_txt'] = content_cache[k]
            elif name == 'NotebookEdit' and inp.get('notebook_path'):
                p = norm(inp['notebook_path'], cwd)
                if p: add(p, 'edit', r, 'Notebook cell edited by Claude.', None, 'NotebookEdit', True, inp.get('new_source', ''))
            elif name == 'Read' and inp.get('file_path'):
                p = norm(inp['file_path'], cwd)
                if p: add(p, 'read', r, 'Read by Claude.', None, 'Read', True)
            elif name in ('Bash', 'PowerShell') and inp.get('command'):
                cmd = inp['command']
                hw, acts, after = paths_in_command(cmd, cwd)
                if after:
                    session_cwd[s] = after
                for p, body, app in hw:
                    k = key(p); old = content_cache.get(k)
                    first = k not in files
                    newtxt = (old or '') + body + '\n' if app and old is not None else body + '\n'
                    if old is not None:
                        d = diff_lines(old, newtxt)
                    else:
                        L = body.splitlines()
                        d = [['+', l[:220]] for l in L[:40]] + ([[' ', f'… {len(L) - 40} more lines']] if len(L) > 40 else [])
                    what = ('Written by Claude through a command, ' if first else ('Added to by Claude through a command, ' if app else 'Rewritten in full by Claude through a command, ')) + plural(len(body.splitlines()), 'line') + '.'
                    add(p, 'born' if first and not app else 'edit', r, what, d, name, True, body)
                    content_cache[k] = newtxt
                    if len(newtxt) <= TXT_KEEP: files[k]['ev'][-1]['_txt'] = newtxt
                for p, role, other in acts:
                    if role in ('copy-dst', 'move-dst'):
                        verb = 'Copied here from ' if role == 'copy-dst' else 'Moved here from '
                        add(p, 'copy' if role == 'copy-dst' else 'move', r, verb + other + '.', [[' ', l[:220]] for l in cmd.splitlines()[:14]], name, False, None)
                        f = files[key(p)]; f['ev'][-1]['from'] = other
                        if len(f['ev']) == 1:
                            f['ev'][-1]['k'] = 'born'
                        links.add((key(other), key(p), role[:4]))
                        continue
                    if role in ('copy', 'move') and other:
                        add(p, role, r, ('Copied to ' if role == 'copy' else 'Moved to ') + other + '.', [[' ', l[:220]] for l in cmd.splitlines()[:14]], name, False, None)
                        files[key(p)]['ev'][-1]['to'] = other
                        continue
                    kind = ROLE_KIND[role]
                    what = {'edit': 'Written or changed by a command.', 'delete': 'Deleted by a command.', 'move': 'Moved or renamed by a command.',
                            'copy': 'Copied by a command.', 'run': 'Run as a script.', 'read': 'Read or checked by a command.',
                            'mention': 'Named in a command.', 'git': 'Added to git (staged for a commit).'}[kind]
                    L = cmd.splitlines()
                    add(p, kind, r, what, [[' ', l[:220]] for l in L[:14]] + ([[' ', '…']] if len(L) > 14 else []),
                        name, False, None)
    # finish files
    out = []
    for k, f in files.items():
        evs = f['ev']
        made_by_command = False
        if not evs or all(e['k'] == 'mention' for e in evs):
            # a file only named in commands is kept when it is on disk now: one of those commands most likely made it
            if not (evs and exists and exists(f['path'])):
                continue
            made_by_command = True
        gaps = []
        if made_by_command:
            gaps.append('Only named in commands Claude ran. It is on disk now, so one of those commands most likely made it.')
        if evs[0]['k'] != 'born' and not made_by_command:
            gaps.append('Made before these transcripts, or by a program or by hand. Its birth is not in what I read.')
        if any(not e['exact'] and e['k'] == 'edit' for e in evs):
            gaps.append('Some steps were done by shell commands. The command is shown, but the exact lines changed were not recorded.')
        if not any('why' in e for e in evs):
            gaps.append('No message of yours came before these steps in the transcript, so the reason is not recorded.')
        moved = evs[-1]['k'] == 'move' and evs[-1].get('to')
        if moved:
            gaps.append('Its last step moved it away. Its story goes on at the new place, linked below.')
        elif not any(e['k'] == 'delete' for e in evs):
            gaps.append('No deletion is recorded. Whether it still exists today is not in the transcripts.')
        p = f['path'].lower()
        risk = '\\temp\\' in p or '\\scratchpad\\' in p or '\\appdata\\local\\temp' in p
        deleted = evs[-1]['k'] == 'delete'
        state = 'gone' if deleted else 'moved' if moved else 'risk' if risk else 'safe' if ('\\documents\\' in p or '\\.claude\\' in p) else 'other'
        out.append({**{x: f[x] for x in ('id', 'path', 'name', 'folder')}, 'ev': evs, 'gaps': gaps, 'state': state, 'text': ' '.join(f['text'])[:20000]})
    keep = {f['path'].lower() for f in out}
    lk = [(a, b, k) for a, b, k in links if a in keep and b in keep]
    return out, sessions, turn_files, lk

# ---------------------------------------------------------------- backup copies
SCRATCH_SOURCES = ('temp-claude', 'temp-skdl', 'cowork-scratch')
BACKUP_NOTE = {'not_drawn': 0}

def add_backups(files, backup_root, max_new=2500):
    """Read the backup's own record of every copy it made (_logs/copies.tsv) and add each copy to the
    story of the file it came from. Files that no transcript names, found in Claude's scratch folders,
    are added too, so work made by programs and renders is on the map as well."""
    tsv = os.path.join(backup_root, '_logs', 'copies.tsv')
    if not os.path.exists(tsv):
        return 0
    by_key = {f['path'].lower(): f for f in files}
    added = 0; n = 0; not_drawn = set()
    with open(tsv, encoding='utf-8-sig', errors='replace') as fh:
        header = fh.readline().rstrip('\r\n').split('\t')
        for line in fh:
            row = dict(zip(header, line.rstrip('\r\n').split('\t')))
            orig = norm(row.get('original', ''))
            if not orig:
                continue
            n += 1
            k = orig.lower()
            f = by_key.get(k)
            if f is None:
                if not row.get('source', '').startswith(SCRATCH_SOURCES):
                    continue
                if added >= max_new:
                    not_drawn.add(k)
                    continue
                f = {'id': 'f' + hashlib.sha1(k.encode()).hexdigest()[:10], 'path': orig, 'name': orig.split('\\')[-1],
                     'folder': '\\'.join(orig.split('\\')[:-1]), 'ev': [], 'text': orig, 'gaps': [], 'state': 'risk', 'backupOnly': True}
                files.append(f); by_key[k] = f; added += 1
            first = not any(e['k'] in ('backup', 'backupfail') for e in f['ev'])
            status = row.get('status', '')
            ok = status.startswith('OK')
            if ok:
                what = ('Copied to the backup' if row.get('kind') == 'NEW' else 'Newer version copied to the backup') + \
                       ', and the copy was checked byte for byte.'
                if 'still being written' in status:
                    what += ' The original was still being written, so the next run copies the newer one.'
            else:
                why = re.sub(r'^NOT COPIED \((.*)\), next run tries again$', r'\1', status)
                why = re.sub(r', next run tries again$', '', why)
                what = 'The backup tried to copy it and could not (' + why + '). The next run tries again.'
            ev = {'t': row.get('when'), 'k': 'backup' if ok else 'backupfail', 's': 'backup', 'src': 'Backup', 'exact': True, 'what': what, 'ok': ok}
            if ok:
                ev['copyAt'] = row.get('backup')
                ev['sha'] = row.get('sha256') or None
            if row.get('kept'):
                ev['what'] += ' The version before it was kept.'
                ev['keptAt'] = row.get('kept')
            if f.get('backupOnly') and first:
                ev['what'] = 'First seen by the backup. ' + ev['what']
            f['ev'].append(ev)
    for f in files:
        f['ev'].sort(key=lambda e: tkey(e['t']))
        if any(e['k'] == 'backup' and e.get('ok') for e in f['ev']):
            f['state'] = 'backedup' if f['state'] in ('risk', 'other', 'safe') else f['state']
            f['gaps'] = [g for g in f['gaps'] if not g.startswith('No deletion')]
            f['gaps'].append("The backup holds a copy, so the file can't be lost even if the original goes.")
        elif any(e['k'] == 'backupfail' for e in f['ev']):
            f['gaps'].append('The backup has not managed to copy it yet. Each run tries again.')
        if f.get('backupOnly'):
            f['gaps'] = ['No Claude transcript names this file. It was made by a program, a render or a script Claude ran, and the backup found it in Claude\'s working folders.'] + [g for g in f['gaps'] if not g.startswith('No Claude')]
    BACKUP_NOTE['not_drawn'] = len(not_drawn)
    return n

# ---------------------------------------------------------------- local model jobs
LOCAL_NOTE = {'jobs': 0, 'checks': 0, 'bad_lines': 0, 'rules_changes': 0}
LOCAL_QUALITY = {}   # per job type: rules versions, test runs and Claude's checks over time (the viewer's quality card)
LOCAL_RESULT = {'passed': 'passed', 'fixed': 'fixed', 'rejected': 'rejected'}

def _clean_local(r):
    """Keep one log record only in the shape the map expects; anything else becomes a counted bad line.
    Another agent may write this log, so a wrong type in one field must never stop the map from building."""
    def text(v):
        return v.strip() if isinstance(v, str) and v.strip() else None
    def ident(v):
        return str(v) if isinstance(v, int) and not isinstance(v, bool) else text(v)
    kind = r.get('type', 'job')
    t = text(r.get('time'))
    if not t or parse_time(t) is None:
        return None
    if kind == 'job':
        jid = ident(r.get('id'))
        if not jid:
            return None
        ins = r.get('inputs') if isinstance(r.get('inputs'), list) else []
        ins = [{'path': text(i['path']), **({'sha256': i['sha256']} if text(i.get('sha256')) else {})}
               for i in ins if isinstance(i, dict) and text(i.get('path'))]
        out = {'type': 'job', 'id': jid, 'time': t, 'inputs': ins}
        for k in ('answer', 'answer_sha256', 'model', 'job'):
            if text(r.get(k)): out[k] = text(r[k])
        return out
    if kind == 'check':
        jid = ident(r.get('job'))
        if not jid:
            return None
        out = {'type': 'check', 'job': jid, 'time': t}
        for k in ('result', 'note', 'session'):
            if text(r.get(k)): out[k] = text(r[k])
        return out
    def count(v):
        return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else None
    jt = text(r.get('job_type'))
    if kind in ('rules', 'lesson', 'eval'):
        if not jt:
            return None
        out = {'type': kind, 'time': t, 'job_type': jt}
        for k in ('status', 'reason', 'file'):
            if text(r.get(k)): out[k] = text(r[k])
        for k in ('rules_version', 'passed', 'total'):
            if count(r.get(k)) is not None: out[k] = r[k]
        fj = r.get('from_jobs') if isinstance(r.get('from_jobs'), list) else []
        out['from_jobs'] = [x for x in (ident(v) for v in fj) if x]
        ev = r.get('eval') if isinstance(r.get('eval'), dict) else {}
        e = {k: ev[k] for k in ('passed', 'total', 'before') if count(ev.get(k)) is not None}
        if text(ev.get('skipped')): e['skipped'] = text(ev['skipped'])
        if e: out['eval'] = e
        if kind == 'eval' and (out.get('passed') is None or out.get('total') is None):
            return None
        return out
    return None

def read_local_log(log_dir):
    """Read every *.jsonl file in the local model's log folder. Each line is one record:
    {"type": "job", ...} when a local model finished a job, {"type": "check", ...} when Claude checked the answer,
    {"type": "rules" | "lesson" | "eval", ...} when a job type's rules changed, a lesson needed no change, or the rules were tested.
    The format is open (docs/local-agents.md), so any local agent can write it. Lines that don't parse are counted, not fatal."""
    jobs, checks, loop = {}, [], []
    for path in sorted(glob.glob(os.path.join(log_dir, '*.jsonl'))):
        with open(path, encoding='utf-8-sig', errors='replace') as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    r = json.loads(line)
                except ValueError:
                    LOCAL_NOTE['bad_lines'] += 1
                    continue
                if not isinstance(r, dict):
                    LOCAL_NOTE['bad_lines'] += 1
                    continue
                r = _clean_local(r)
                kind = r.get('type') if r else None
                if kind == 'job':
                    jobs[r['id']] = r
                elif kind == 'check':
                    checks.append(r)
                elif kind in ('rules', 'lesson', 'eval'):
                    loop.append(r)
                else:
                    LOCAL_NOTE['bad_lines'] += 1
    latest = {}   # a job checked twice keeps its newest check
    for c in sorted(checks, key=lambda c: tkey(c['time'])):
        latest[str(c['job'])] = c
    return jobs, latest, sorted(loop, key=lambda r: tkey(r['time']))

def add_local_log(files, sessions, log_dir):
    """Add each local model job to the story of every file it read and of the answer it wrote, and add Claude's check
    of that answer as its own step, tied to the Claude session that made it. Returns new links (input -> answer)."""
    if not log_dir or not os.path.isdir(log_dir):
        return []
    jobs, checks, loop = read_local_log(log_dir)
    by_key = {f['path'].lower(): f for f in files}
    new_links = set()

    def file_at(p, made_by_local=False, rules=False):
        p = norm(p)
        if not p:
            return None
        k = p.lower()
        f = by_key.get(k)
        if f is None:
            risk = '\\temp\\' in k or '\\scratchpad\\' in k or '\\appdata\\local\\temp' in k   # the same rule as build()
            f = {'id': 'f' + hashlib.sha1(k.encode()).hexdigest()[:10], 'path': p, 'name': p.split('\\')[-1],
                 'folder': '\\'.join(p.split('\\')[:-1]), 'ev': [], 'text': p,
                 'gaps': [] if (made_by_local or rules) else ['Only the local model log names this file. Its birth is not in what I read.'],
                 'state': 'risk' if risk else 'safe' if ('\\documents\\' in k or '\\.claude\\' in k) else 'other', 'localOnly': made_by_local}
            files.append(f); by_key[k] = f
        return f

    def nearest_session(c, keys):
        """The Claude session that checked the answer: the one the check names, else the one that touched the answer or
        its inputs closest in time to the check (within two hours)."""
        sid = c.get('session')
        if sid and sid in sessions:
            return sid
        t = tkey(c['time']); best, bd = None, 7200
        for k in keys:
            f = by_key.get(k)
            for e in (f['ev'] if f else []):
                if e.get('s') in sessions and abs(tkey(e['t']) - t) < bd:
                    best, bd = e['s'], abs(tkey(e['t']) - t)
        return best

    for jid, j in sorted(jobs.items(), key=lambda kv: tkey(kv[1]['time'])):
        model = str(j.get('model') or 'a local model')
        what_job = str(j.get('job') or 'job')
        a_job = ('an ' if what_job[:1].lower() in 'aeiou' else 'a ') + what_job
        inputs = [i for i in (j.get('inputs') or []) if isinstance(i, dict) and i.get('path')]
        ans = file_at(j['answer'], True) if j.get('answer') else None
        c = checks.get(jid)
        result = LOCAL_RESULT.get(str(c.get('result', '')).lower()) if c else None
        verdict = {'passed': 'Claude checked the answer and it passed.', 'fixed': 'Claude checked the answer and fixed it before using it.',
                   'rejected': 'Claude checked the answer and threw it out.'}.get(result, 'Not checked by Claude yet.')
        in_files = []
        for i in inputs:
            f = file_at(i['path'])
            if not f:
                continue
            in_files.append(f)
            ev = {'t': j['time'], 'k': 'local', 's': 'local', 'src': 'Local model', 'exact': True, 'job': jid, 'model': model,
                  'what': f'{model} read this for {a_job} job. {verdict}', 'check': result or 'pending'}
            if i.get('sha256'): ev['sha'] = i['sha256']
            if ans: ev['to'] = ans['path']; new_links.add((f['path'].lower(), ans['path'].lower(), 'local'))
            f['ev'].append(ev)
        if ans:
            ev = {'t': j['time'], 'k': 'local', 's': 'local', 'src': 'Local model', 'exact': True, 'job': jid, 'model': model,
                  'what': f'{model} wrote this answer for {a_job} job' + (f' from {len(in_files)} file{"s" if len(in_files) != 1 else ""}.' if in_files else '.'),
                  'check': result or 'pending'}
            if len(in_files) == 1: ev['from'] = in_files[0]['path']
            elif in_files: ev['inputs'] = [f['path'] for f in in_files]
            if j.get('answer_sha256'): ev['sha'] = j['answer_sha256']
            ans['ev'].append(ev)
        LOCAL_NOTE['jobs'] += 1
        if c and result:
            keys = [x['path'].lower() for x in in_files] + ([ans['path'].lower()] if ans else [])
            sid = nearest_session(c, keys)
            note = str(c.get('note') or '').strip()
            cev = {'t': c['time'], 'k': 'checkfail' if result == 'rejected' else 'checked', 's': sid or 'local', 'src': 'Claude check',
                   'exact': True, 'job': jid, 'model': model, 'check': result,
                   'what': {'passed': f'Claude checked what {model} wrote and it passed.', 'fixed': f'Claude checked what {model} wrote and fixed it.',
                            'rejected': f'Claude checked what {model} wrote and threw it out.'}[result] + (f' {short(note, 240)}' if note else '')}
            (ans or (in_files[0] if in_files else None) or {'ev': []})['ev'].append(cev)
            LOCAL_NOTE['checks'] += 1
    add_rules_history(loop, jobs, checks, file_at, new_links)
    for f in files:
        f['ev'].sort(key=lambda e: tkey(e['t']))
        if any(e['k'] == 'local' for e in f['ev']):
            if f.get('localOnly'):
                f['gaps'] = ['Written by a local model, not by Claude. Its job is in the local model log.'] + [g for g in f['gaps'] if not g.startswith('No Claude')]
            if any(e.get('check') == 'pending' for e in f['ev'] if e['k'] == 'local') and not any(e['k'] in ('checked', 'checkfail') for e in f['ev']):
                f['gaps'].append('A local model job here has not been checked by Claude yet.')
    return sorted(new_links)

def add_rules_history(loop, jobs, checks, file_at, new_links):
    """Each job type's rules file grows from Claude's corrections (local.py's learning loop). Every rules version is a file
    with its own story: why it changed, which corrected answers taught it (a link from each answer), and how it tested.
    The quality card in the viewer is built here too: per job type, rules versions, test runs, and Claude's checks by week."""
    LOCAL_QUALITY.clear()
    file_of = {}   # (job type, version) -> the rules version file
    current = {}   # job type -> the newest adopted rules file
    def q(jt):
        return LOCAL_QUALITY.setdefault(jt, {'versions': [], 'tests': [], 'weeks': {}, 'refused': 0, 'lessons': 0})
    def lesson_links(r, f):
        for jid in r.get('from_jobs', []):
            j = jobs.get(jid)
            if j and j.get('answer') and f:
                new_links.add((norm(j['answer']).lower(), f['path'].lower(), 'lesson'))
    for r in loop:
        jt, kind = r['job_type'], r['type']
        if kind == 'rules':
            f = file_at(r['file'], rules=True) if r.get('file') else None
            n = len(r.get('from_jobs', []))
            ev = r.get('eval', {})
            tested = (f" Tested on {ev['total']} cases: {ev['passed']} passed" + (f" ({ev['before']} before)." if 'before' in ev else '.')) if 'total' in ev and 'passed' in ev \
                else (f" Adopted without a test run: {short(ev['skipped'], 120)}." if ev.get('skipped') else '')
            if r.get('status') == 'refused':
                q(jt)['refused'] += 1
                what = f'A change to the {jt} rules was refused: it made cases that passed before fail. Kept here, never used.{tested}'
            else:
                v = r.get('rules_version')
                what = (f'The {jt} rules became version {v}' if v else f'The {jt} rules changed') + \
                       (f', from {n} answer{"s" if n != 1 else ""} Claude corrected' if n else '') + (f': {short(r["reason"], 200)}' if r.get('reason') else '.') + tested
                if f:
                    file_of[(jt, v)] = f; current[jt] = f
                q(jt)['versions'].append({'v': v, 't': r['time'], 'why': short(r.get('reason', ''), 160), 'from': n, 'file': f['path'] if f else '',
                                         **({'passed': ev['passed'], 'total': ev['total']} if 'total' in ev and 'passed' in ev else {})})
                LOCAL_NOTE['rules_changes'] += 1
            if f:
                f['ev'].append({'t': r['time'], 'k': 'rules' if r.get('status') != 'refused' else 'rulesrefused', 's': 'local',
                                'src': 'Local model', 'exact': True, 'what': what})
                lesson_links(r, f)
        elif kind == 'lesson':
            q(jt)['lessons'] += 1
            f = current.get(jt)
            if f:
                f['ev'].append({'t': r['time'], 'k': 'rules', 's': 'local', 'src': 'Local model', 'exact': True,
                                'what': f'Claude read the lesson from {len(r.get("from_jobs", []))} corrected answer(s) and kept the {jt} rules as they are: {short(r.get("reason", ""), 200)}'})
                lesson_links(r, f)
        elif kind == 'eval':
            q(jt)['tests'].append({'t': r['time'], 'v': r.get('rules_version'), 'passed': r['passed'], 'total': r['total']})
            f = file_of.get((jt, r.get('rules_version')))
            if f:
                f['ev'].append({'t': r['time'], 'k': 'tested', 's': 'local', 'src': 'Local model', 'exact': True,
                                'what': f'The {jt} rules (version {r.get("rules_version")}) were tested: {r["passed"]} of {r["total"]} cases passed.'})
    for jid, j in jobs.items():
        c = checks.get(jid)
        res = LOCAL_RESULT.get(str(c.get('result', '')).lower()) if c else None
        if not res or not j.get('job'):
            continue
        d = parse_time(j['time'])
        if d is None:
            continue
        wk = d.strftime('%G-W%V'); mon = (d - timedelta(days=d.weekday()))
        w = q(j['job'])['weeks'].setdefault(wk, {'passed': 0, 'fixed': 0, 'rejected': 0, 'from': f'{mon:%b} {mon.day}'})
        w[res] += 1
    for v in LOCAL_QUALITY.values():
        v['weeks'] = [{'week': k, **w} for k, w in sorted(v['weeks'].items())]

# ---------------------------------------------------------------- machine learning
def ml(files, sessions, turn_files, links=(), seed=7, state=None, force_regroup=False):
    import numpy as np, networkx as nx
    from sklearn.feature_extraction.text import TfidfVectorizer
    random.seed(seed); np.random.seed(seed)
    n = len(files)
    idx = {f['id']: i for i, f in enumerate(files)}
    by_key = {f['path'].lower(): f for f in files}
    docs = []
    for f in files:
        toks = re.sub(r'[\\_.\-]+', ' ', f['path'])
        docs.append((toks + ' ') * 3 + f['text'])
    model_used = ''
    emb = None
    try:  # neural sentence embeddings when the model is available (laptop with internet)
        from sentence_transformers import SentenceTransformer
        st = SentenceTransformer('sentence-transformers/all-MiniLM-L6-v2')
        emb = st.encode([d[:2000] for d in docs], normalize_embeddings=True)
        model_used = 'all-MiniLM-L6-v2 sentence embeddings (sentence-transformers)'
    except Exception:
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.decomposition import TruncatedSVD
        from sklearn.preprocessing import normalize
        vec = TfidfVectorizer(sublinear_tf=True, min_df=1, max_df=0.85, token_pattern=r'(?u)\b[a-zA-Z][a-zA-Z0-9]{2,}\b', stop_words='english')
        X = vec.fit_transform(docs)
        k = max(2, min(64, X.shape[1] - 1, n - 1))
        svd = TruncatedSVD(n_components=k, random_state=seed)
        emb = normalize(svd.fit_transform(X))
        model_used = f'TF-IDF + truncated SVD ({k} dimensions, latent semantic analysis, scikit-learn)'
    sim = emb @ emb.T
    np.fill_diagonal(sim, -1)
    # graph
    G = nx.Graph()
    for f in files:
        G.add_node(f['id'], kind='file', name=f['name'], path=f['path'], state=f['state'], events=len(f['ev']))
    for s in sessions.values():
        G.add_node('s:' + s['id'], kind='session', name=s.get('title', s['id']))
    for f in files:
        c = Counter(e['s'] for e in f['ev'])
        for s, w in c.items():
            G.add_edge(f['id'], 's:' + s, kind='touched', weight=float(w))
    for (s, t), ks in turn_files.items():
        ks = [by_key[k]['id'] for k in ks if k in by_key]
        for i in range(len(ks)):
            for j in range(i + 1, len(ks)):
                a, b = ks[i], ks[j]
                w = G[a][b]['weight'] + 1 if G.has_edge(a, b) else 1.0
                G.add_edge(a, b, kind='same-request', weight=w)
    for a, b, k in links:
        G.add_edge(by_key[a]['id'], by_key[b]['id'], kind=k, weight=3.0)
    K = 3
    for i in range(n):
        for j in np.argsort(-sim[i])[:K]:
            if sim[i, j] < 0.35:
                continue
            a, b = files[i]['id'], files[int(j)]['id']
            if a == b:
                continue
            if G.has_edge(a, b):
                G[a][b]['similarity'] = round(float(sim[i, j]), 3)
            else:
                G.add_edge(a, b, kind='related', weight=float(sim[i, j]), similarity=round(float(sim[i, j]), 3))
    # Growth or regroup. Between regroups old files keep their exact place and group; new files find a spot (phyllotaxis).
    F = G.subgraph([f['id'] for f in files]).copy()
    idx_all = {f['id']: i for i, f in enumerate(files)}
    st_pos = {k: v for k, v in zip(state['ids'], state['pos'])} if state else {}
    st_com = {k: c for k, c in zip(state['ids'], state['comm'])} if state else {}
    kept = [i for i, f in enumerate(files) if f['id'] in st_pos]
    added = n - len(kept)
    grow_mode = bool(state) and not force_regroup and len(kept) >= 6 and (n - state['base_n']) <= 0.25 * state['base_n']
    if grow_mode:
        return _grow(files, G, F, emb, sim, st_pos, st_com, state, kept, model_used, seed)
    names = list(F.nodes()); at = {x: i for i, x in enumerate(names)}
    try:
        import igraph as ig, leidenalg as la
        H = ig.Graph(n=len(names), edges=[(at[a], at[b]) for a, b in F.edges()])
        H.es['weight'] = [F[a][b].get('weight', 1.0) for a, b in F.edges()]
        part = la.find_partition(H, la.RBConfigurationVertexPartition, weights='weight', resolution_parameter=0.8, seed=seed)
        comm = {names[v]: ci for ci, members in enumerate(part) for v in members}
        modularity = part.modularity
        comm_used = 'Leiden (leidenalg, RB configuration, resolution 0.8) on the file graph'
    except ImportError:   # leidenalg missing: Louvain from networkx, the method Leiden improves on
        parts_ = nx.community.louvain_communities(F, weight='weight', resolution=0.8, seed=seed)
        comm = {x: ci for ci, members in enumerate(parts_) for x in members}
        modularity = nx.community.modularity(F, parts_, weight='weight') if F.number_of_edges() else 0.0
        comm_used = 'Louvain (networkx, resolution 0.8) on the file graph'
    # name each community by the folders and file names that set it apart (class-based TF-IDF over path parts)
    groups = defaultdict(list)
    for f in files:
        groups[comm[f['id']]].append(f)
    def parts(f):
        segs = [x for x in f['path'].split('\\')[1:-1] if x.lower() not in GENERIC_DIRS and not re.match(r'^[\d_\-. ]+$', x) and not re.match(r'^[0-9a-f]{12,}$', x, re.I)]
        stem = re.sub(r'\.[^.]+$', '', f['name'])
        words = [w for w in re.split(r'[_\-. ]+', stem) if len(w) > 2 and not w.isdigit()]
        return [x.replace(' ', '_') for x in segs[-3:]] * 2 + words
    cdocs = [' '.join(sum((parts(x) for x in groups[c]), [])) for c in sorted(groups)]
    cv = TfidfVectorizer(token_pattern=r'[^ ]+', lowercase=False, sublinear_tf=True)
    cnames = {}
    try:
        CM = cv.fit_transform(cdocs); vocab = cv.get_feature_names_out()
        for ci, c in enumerate(sorted(groups)):
            row = CM[ci].toarray()[0]
            top = [vocab[j].replace('_', ' ').strip() for j in row.argsort()[::-1][:2] if row[j] > 0]
            cnames[c] = ' · '.join(top) if top else f'Group {c + 1}'
    except ValueError:
        pass
    for c in groups:
        cnames.setdefault(c, f'Group {c + 1}')
    # node2vec: biased second-order random walks + skip-gram (gensim Word2Vec)
    try:
        from gensim.models import Word2Vec
        walks = node2vec_walks(G, num_walks=24, walk_len=20, p=1.0, q=0.5, seed=seed)
        w2v = Word2Vec(walks, vector_size=24, window=5, min_count=0, sg=1, workers=max(1, min(8, (os.cpu_count() or 2) // 2)), seed=seed, epochs=8)
        struct = np.array([w2v.wv[f['id']] for f in files])
        struct = struct / (np.linalg.norm(struct, axis=1, keepdims=True) + 1e-9)
        struct_used = 'node2vec random walks (p=1, q=0.5, 24 walks of 20 steps) + gensim Word2Vec skip-gram, 24 dimensions'
    except ImportError:   # gensim missing: the layout uses the content embeddings alone
        struct = np.zeros((n, 1)); struct_used = 'not used this time (gensim is not installed)'
    # 3D layout with UMAP over both embeddings
    Z = np.hstack([emb, struct * 0.8])
    layout_used = 'UMAP to 3D (umap-learn, cosine distance, 30 neighbours) over the text and structure embeddings together'
    try:
        import umap
    except ImportError:
        umap = None
    if n >= 6 and umap is None:   # umap-learn missing: principal components instead
        from sklearn.decomposition import PCA
        pos = PCA(n_components=3, random_state=seed).fit_transform(Z) if Z.shape[1] >= 3 else np.random.randn(n, 3)
        layout_used = 'PCA to 3D (scikit-learn), because umap-learn is not installed'
    elif n >= 6:
        big = n > 300   # a long history keeps UMAP's tighter clusters so the groups stay visible as regions
        init = 'spectral'
        if state and len(kept) >= 6:   # regroup that starts from the old map: old files start where they were, new ones at their grown spot
            P0 = np.array([state_full_pos(files, i, st_pos, sim, kept) for i in range(n)])
            init = (P0 - P0.mean(0)) / (P0.std(0) + 1e-9) * 5
            layout_used += ', started from the previous map so files move as little as possible'
        reducer = umap.UMAP(n_components=3, n_neighbors=min(30, n - 1), min_dist=0.25 if big else 0.9, spread=1.0 if big else 2.0, metric='cosine', random_state=seed, init=init)
        pos = reducer.fit_transform(Z)
    else:
        pos = np.random.randn(n, 3)
    pos = (pos - pos.mean(0)) / (pos.std(0) + 1e-9)
    # spread points inside tight clusters without breaking the clusters apart: blend each axis with its rank (normal scores)
    from scipy.stats import norm as _norm, rankdata
    q = np.column_stack([_norm.ppf((rankdata(pos[:, j]) - .5) / n) for j in range(3)])
    w = .85 if n > 300 else .45
    pos = w * pos + (1 - w) * q
    pos = pos / (np.abs(pos).max() + 1e-9)
    if state and len(kept) >= 6:   # turn and scale the new map onto the old one (Procrustes), so the view does not jump
        from scipy.linalg import orthogonal_procrustes
        A = np.array([st_pos[files[i]['id']] for i in kept]); B = pos[kept]
        ma, mb = A.mean(0), B.mean(0)
        R, sc = orthogonal_procrustes(B - mb, A - ma)
        pos = (pos - mb) @ R * (sc / ((B - mb) ** 2).sum()) + ma
    for i, f in enumerate(files):
        f['community'] = int(comm[f['id']]); f['pos'] = [round(float(v), 3) for v in pos[i]]
        nb = [j for j in np.argsort(-sim[i])[:5] if sim[i, j] >= 0.3]
        f['similar'] = [{'id': files[j]['id'], 'score': round(float(sim[i, j]), 2)} for j in nb]
    info = {'embedding': model_used, 'communities': comm_used,
            'structure': struct_used,
            'layout': layout_used,
            'related': 'k-nearest neighbours (k=3) by cosine similarity of the text embeddings, kept at 0.35 or more',
            'modularity': round(float(modularity), 3), 'n_communities': len(groups),
            'mode': 'regroup' + (' (started from the previous map)' if state and len(kept) >= 6 else ''),
            'growth': 'between regroups, a new file goes to the middle of its 5 closest relatives in its group, then takes the nearest free spot along a golden-angle spiral (137.5 degrees); old files never move'}
    sun_centres(files, None, F=F, sim=sim)
    return G, cnames, info

GA = math.pi * (3 - math.sqrt(5))      # golden angle, 137.5 degrees
PHI_C = (math.sqrt(5) - 1) / 2

def golden_dir(k):
    """k-th direction of a 3D golden spiral; it depends only on k, so earlier directions never change."""
    import numpy as np
    z = 1 - 2 * ((k * PHI_C + 0.5) % 1.0)
    r = math.sqrt(max(0.0, 1 - z * z)); th = k * GA
    return np.array([r * math.cos(th), r * math.sin(th), z])

def _home(i, sim, cand, comm_of):
    """the group a new file belongs to (vote of its 5 closest placed relatives) and the weighted middle of those relatives"""
    import numpy as np
    cand = np.asarray(cand)
    near = cand[np.argsort(-sim[i][cand])[:5]]
    w = np.clip(sim[i][near], 0.01, None)
    votes = Counter()
    for j, x in zip(near, w):
        votes[comm_of(j)] += float(x)
    c = votes.most_common(1)[0][0]
    home = [(j, x) for j, x in zip(near, w) if comm_of(j) == c]
    return c, home

def free_spot(p, tree, step, k0):
    """golden-angle search outward from p for the nearest spot at least 0.6 spacing from every placed file"""
    for t in range(600):
        q = p + golden_dir(k0 + t) * step * 0.6 * (t + 1) ** (1 / 3)
        if tree.query(q)[0] >= 0.6 * step:
            return q
    return q

def state_full_pos(files, i, st_pos, sim, kept):
    """start position for a regroup: old files where they were, new files at the middle of their old relatives"""
    import numpy as np
    f = files[i]
    if f['id'] in st_pos:
        return np.array(st_pos[f['id']])
    near = np.asarray(kept)[np.argsort(-sim[i][kept])[:5]]
    w = np.clip(sim[i][near], 0.01, None)
    return sum(np.array(st_pos[files[j]['id']]) * x for j, x in zip(near, w)) / w.sum()

def _grow(files, G, F, emb, sim, st_pos, st_com, state, kept, model_used, seed):
    import numpy as np, networkx as nx
    from scipy.spatial import cKDTree
    n = len(files)
    P = np.zeros((n, 3)); com = np.full(n, -1)
    for i in kept:
        P[i] = st_pos[files[i]['id']]; com[i] = st_com[files[i]['id']]
    allp = np.array(state['pos'])
    step = float(np.median(cKDTree(allp).query(allp, k=2)[0][:, 1]))
    born = sorted((i for i in range(n) if i not in set(kept)), key=lambda i: tkey(files[i]['ev'][0]['t']))
    placed = list(kept); sprouts = Counter(state.get('sprouts', {}))
    sprouts = Counter({int(k): v for k, v in sprouts.items()})
    for i in born:
        c, home = _home(i, sim, kept, lambda j: com[j])
        p = sum(P[j] * x for j, x in home) / sum(x for _, x in home)
        q = free_spot(p, cKDTree(P[placed]), step, sprouts[c])
        sprouts[c] += 1; P[i] = q; com[i] = c; placed.append(i)
    groups = defaultdict(list)
    for i, f in enumerate(files):
        f['community'] = int(com[i]); f['pos'] = [round(float(v), 3) for v in P[i]]
        groups[f['community']].append(f)
        nb = [j for j in np.argsort(-sim[i])[:5] if sim[i, j] >= 0.3]
        f['similar'] = [{'id': files[j]['id'], 'score': round(float(sim[i, j]), 2)} for j in nb]
    parts_ = [set(f['id'] for f in g) for g in groups.values()]
    modularity = nx.community.modularity(F, parts_, weight='weight') if F.number_of_edges() else 0.0
    cnames = name_groups(groups)
    info = {'embedding': model_used, 'communities': 'kept from the last regroup; each new file joins the group most of its 5 closest relatives are in',
            'structure': 'kept from the last regroup', 'layout': 'kept from the last regroup; old files did not move',
            'related': 'k-nearest neighbours (k=3) by cosine similarity of the text embeddings, kept at 0.35 or more',
            'modularity': round(float(modularity), 3), 'n_communities': len(groups),
            'mode': f'growth ({len(born)} new files placed, {len(kept)} kept exactly in place)',
            'growth': 'a new file goes to the middle of its 5 closest relatives in its group, then takes the nearest free spot along a golden-angle spiral (137.5 degrees); old files never move'}
    info['_sprouts'] = dict(sprouts)
    sun_centres(files, state, sim=sim)
    return G, cnames, info

SUB_MIN = 20   # groups this size or larger split into sub-heads (Romanesco)

def _push_apart(cents, rad, gap, rounds=400, pinned=()):
    """move discs apart in the picture plane until none overlap; discs that already fit stay where they are.
    Pinned discs (ones already drawn before this run) never move: a newcomer steps aside for them, so the old field
    stays exactly where it was. Two pinned discs are left as they are."""
    import numpy as np
    order = sorted(cents); pinned = set(pinned)
    for _ in range(rounds):
        moved = False
        for i, a in enumerate(order):
            for b in order[i + 1:]:
                pa, pb = a in pinned, b in pinned
                if pa and pb: continue
                d = cents[a][:2] - cents[b][:2]; L = float(np.hypot(*d)); need = rad[a] + rad[b] + gap
                if L < need:
                    if L < 1e-9: d = np.array([math.cos(i * GA), math.sin(i * GA)]); L = 1.0
                    push = (need - L) * d / L
                    if pa: cents[b][:2] -= push
                    elif pb: cents[a][:2] += push
                    else: cents[a][:2] += push / 2; cents[b][:2] -= push / 2
                    moved = True
        if not moved: break

def sun_centres(files, state, F=None, sim=None):
    """Sunflower view, built like a Romanesco: each group is a seed head made of smaller seed heads.
    Inside a sub-head, files follow Vogel's model (r = c*sqrt(k), angle = k*137.5 degrees) in the order they were born.
    Sub-heads sit on the same golden spiral around the group centre, by the time their first file was born, spaced by
    their size. Group centres come from the learned map; heads and sub-heads move only where they would overlap."""
    import numpy as np
    from scipy.spatial import cKDTree
    pos = np.array([f['pos'] for f in files], float)
    comm = np.array([f['community'] for f in files])
    born = [tkey(f['ev'][0]['t']) for f in files]
    st = state or {}
    step = st.get('sun_step') or 0.0
    if not step > 0:
        # files with the same text can share one spot on the learned map, so measure only gaps that aren't zero;
        # a zero step would leave the seed spacing at zero and a new file could never find a free spot
        d = cKDTree(pos).query(pos, k=2)[0][:, 1]; d = d[d > 1e-9]
        step = float(np.median(d) * 1.15) if len(d) else 1.0
    c = step / 2.1; gap = step * .45
    # sub-groups: Leiden inside each big group on a regroup; between regroups old files keep theirs and new ones join their closest relative's
    old_sub = {k: v for k, v in zip(st.get('ids', []), st.get('sub', []))}
    sub = np.zeros(len(files), int)
    groups = {g: np.where(comm == g)[0] for g in sorted(set(comm.tolist()))}
    for g, idx in groups.items():
        if len(idx) < SUB_MIN: continue
        if F is not None:
            try:
                import igraph as ig, leidenalg as la
                ids = [files[i]['id'] for i in idx]; at = {x: j for j, x in enumerate(ids)}
                S = F.subgraph(ids)
                H = ig.Graph(n=len(ids), edges=[(at[a], at[b]) for a, b in S.edges()])
                H.es['weight'] = [S[a][b].get('weight', 1.0) for a, b in S.edges()]
                part = la.find_partition(H, la.RBConfigurationVertexPartition, weights='weight', resolution_parameter=1.0, seed=7)
                lab = np.zeros(len(idx), int)
                for si, mem in enumerate(part):
                    for v in mem: lab[v] = si
            except ImportError:
                import networkx as nx
                ids = [files[i]['id'] for i in idx]
                parts_ = nx.community.louvain_communities(F.subgraph(ids), weight='weight', resolution=1.0, seed=7)
                where = {x: si for si, m in enumerate(parts_) for x in m}
                lab = np.array([where[x] for x in ids])
            sizes = Counter(lab.tolist()); big_ = max(sizes, key=sizes.get)
            lab = np.array([l if sizes[l] >= 3 else big_ for l in lab])        # a sub-head needs 3 files to read as one
            ren = {l: j for j, l in enumerate(sorted(set(lab.tolist()), key=lambda l: min(born[idx[t]] for t in range(len(idx)) if lab[t] == l)))}
            sub[idx] = [ren[l] for l in lab]
        else:
            known = [i for i in idx if files[i]['id'] in old_sub]
            for i in idx:
                if files[i]['id'] in old_sub: sub[i] = old_sub[files[i]['id']]
                elif known and sim is not None:
                    sub[i] = sub[known[int(np.argmax(sim[i][known]))]]
    for i, f in enumerate(files): f['sub'] = int(sub[i])
    # group centres
    old_c = {int(k): np.array(v) for k, v in (st.get('sun_centres') or {}).items()}
    old_off = {k: np.array(v) for k, v in (st.get('sub_off') or {}).items()}
    cents, rad, offs = {}, {}, {}
    for g, idx in groups.items():
        if g in old_c: cents[g] = old_c[g].copy()
        else:
            m = pos[idx].mean(0); cents[g] = np.array([m[0], m[1], m[2] * .3])
        subs = sorted(set(sub[idx].tolist()))
        rho = {s_: c * math.sqrt((sub[idx] == s_).sum() + .5) for s_ in subs}
        o, area = {}, 0.0
        for j, s_ in enumerate(subs):                      # generalised Vogel spiral: radius by the area taken so far
            key = f'{g}:{s_}'
            if key in old_off and F is None: o[s_] = old_off[key].copy()
            else:
                R = 0.0 if j == 0 else math.sqrt(area + (rho[s_] + gap) ** 2 * .5) * 1.08
                o[s_] = np.array([R * math.cos(j * GA), R * math.sin(j * GA), 0.0])
            area += (rho[s_] + gap) ** 2
        if len(subs) > 1: _push_apart(o, rho, gap, pinned=[s_ for s_ in subs if f'{g}:{s_}' in old_off and F is None])
        offs[g] = o
        rad[g] = max(float(np.hypot(*o[s_][:2])) + rho[s_] for s_ in subs)
    # pack the heads: keep each group where the learned map put it relative to the others, but draw the field in
    # until the heads nearly touch (about 55% of the field covered), then nudge apart only where two would overlap
    fresh = [g for g in cents if g not in old_c]
    if len(fresh) == len(cents) and len(cents) > 1:
        mid = np.mean([cents[g] for g in cents], axis=0)
        spread = float(np.percentile([np.hypot(*(cents[g] - mid)[:2]) for g in cents], 90)) or 1.0
        want = math.sqrt(sum((rad[g] + step * .8) ** 2 for g in cents) / .55)
        k = min(1.0, want / spread)
        for g in cents: cents[g] = mid + (cents[g] - mid) * np.array([k, k, k])
    _push_apart(cents, rad, step * .8, pinned=[g for g in cents if g in old_c and F is None])
    heads = []
    # seed slots: on a regroup every file takes the next slot in birth order. Between regroups old files keep their
    # slot, and a new file takes the next free slot whose spot is clear of every other head's seeds, so a head that
    # has grown into its neighbour skips that spot instead of pushing anything already drawn.
    old_ks = {k: v for k, v in zip(st.get('ids', []), st.get('ks', []))} if F is None else {}
    spot = lambda g, s_, k: cents[g] + offs[g][s_] + np.array([c * math.sqrt(k + .5) * math.cos(k * GA), c * math.sqrt(k + .5) * math.sin(k * GA), 0.0])
    placed, owner, later = [], [], []
    for g, idx in groups.items():
        for s_ in offs[g]:
            mem = sorted((i for i in idx if sub[i] == s_), key=lambda i: born[i])
            used = set()
            for i in mem:
                k = old_ks.get(files[i]['id'])
                if k is None: later.append((born[i], i, g, s_)); continue
                used.add(k); files[i]['ks'] = int(k); p_ = spot(g, s_, k)
                files[i]['posSun'] = [round(float(v), 4) for v in p_]; placed.append(p_[:2]); owner.append((g, s_))
            heads.append({'g': int(g), 's': int(s_), 'used': used})
    later.sort()
    need = c * math.sqrt(math.pi) * .7
    for _, i, g, s_ in later:
        h = next(x for x in heads if x['g'] == g and x['s'] == s_); k = 0
        tree = cKDTree(np.array(placed)) if (old_ks and placed) else None
        while True:
            if k not in h['used']:
                p_ = spot(g, s_, k)
                if not old_ks or tree is None or k > 4 * len(placed) + 1000: break   # the last case only as a safety stop
                hits = tree.query_ball_point(p_[:2], need)
                if all(owner[j] == (g, s_) for j in hits): break
            k += 1
        h['used'].add(k); files[i]['ks'] = k
        files[i]['posSun'] = [round(float(v), 4) for v in p_]; placed.append(p_[:2]); owner.append((g, s_))
    for h in heads:
        h['n'] = len(h['used']); h['at'] = [round(float(v), 4) for v in cents[h['g']] + offs[h['g']][h['s']]]; del h['used']
    SUN['heads'] = heads; SUN['c'] = c
    # full precision, so old files land on exactly the same spot next build
    SUN['centres'] = {g: [float(v) for v in cents[g]] for g in cents}; SUN['step'] = step
    SUN['sub_off'] = {f'{g}:{s_}': [float(v) for v in offs[g][s_]] for g in offs for s_ in offs[g]}
    SUN['n_sub'] = sum(len(offs[g]) for g in offs if len(offs[g]) > 1); SUN['split'] = sum(1 for g in offs if len(offs[g]) > 1)

SUN = {}

def name_groups(groups):
    from sklearn.feature_extraction.text import TfidfVectorizer
    def parts(f):
        segs = [x for x in f['path'].split('\\')[1:-1] if x.lower() not in GENERIC_DIRS and not re.match(r'^[\d_\-. ]+$', x) and not re.match(r'^[0-9a-f]{12,}$', x, re.I)]
        stem = re.sub(r'\.[^.]+$', '', f['name'])
        words = [w for w in re.split(r'[_\-. ]+', stem) if len(w) > 2 and not w.isdigit()]
        return [x.replace(' ', '_') for x in segs[-3:]] * 2 + words
    cdocs = [' '.join(sum((parts(x) for x in groups[c]), [])) for c in sorted(groups)]
    cv = TfidfVectorizer(token_pattern=r'[^ ]+', lowercase=False, sublinear_tf=True)
    cnames = {}
    try:
        CM = cv.fit_transform(cdocs); vocab = cv.get_feature_names_out()
        for ci, c in enumerate(sorted(groups)):
            row = CM[ci].toarray()[0]
            top = [vocab[j].replace('_', ' ').strip() for j in row.argsort()[::-1][:2] if row[j] > 0]
            cnames[c] = ' · '.join(top) if top else f'Group {c + 1}'
    except ValueError:
        pass
    for c in groups:
        cnames.setdefault(c, f'Group {c + 1}')
    return cnames

GENERIC_DIRS = {'users', USER_NAME, 'appdata', 'local', 'temp', 'claude', 's', 'scratchpad', 'documents', 'program files', 'program files safe for claude agent', 'projects', 'roaming', '.claude', 'desktop', 'downloads', 'onedrive', 'c--program-files-program-files-safe-for-claude-agent'}

STOP = {USER_NAME} | set('the and for with this that from into your you are was were have has had not but all any can will would should could then than them they their there here what when where which who how its our out use used using get got make made just also only very more most some such each other over under after before about above below between through during file files folder path users documents appdata local temp claude scratchpad program safe agent true false null none new old one two three run ran read wrote write edit edited copy copied line lines txt md ps1 py js json html'.split())

def node2vec_walks(G, num_walks, walk_len, p, q, seed):
    """Biased second-order random walks, all walkers stepped together with numpy (rejection sampling)."""
    import numpy as np
    rng = np.random.default_rng(seed)
    nodes = list(G.nodes()); at = {u: i for i, u in enumerate(nodes)}; n = len(nodes)
    ea = np.array([[at[a], at[b], d.get('weight', 1.0)] for a, b, d in G.edges(data=True)] or np.zeros((0, 3)))
    src = np.concatenate([ea[:, 0], ea[:, 1]]).astype(np.int64); dst = np.concatenate([ea[:, 1], ea[:, 0]]).astype(np.int64)
    w = np.maximum(np.concatenate([ea[:, 2], ea[:, 2]]), 1e-9)
    order = np.lexsort((dst, src)); src, dst, w = src[order], dst[order], w[order]
    keys = src * n + dst
    start = np.searchsorted(src, np.arange(n)); end = np.searchsorted(src, np.arange(n), side='right')
    cum = np.concatenate([[0.0], np.cumsum(w)])
    def pick(cur):
        x = cum[start[cur]] + rng.random(len(cur)) * (cum[end[cur]] - cum[start[cur]])
        e = np.clip(np.searchsorted(cum, x, side='right') - 1, start[cur], end[cur] - 1)
        return dst[e]
    top = max(1 / p, 1.0, 1 / q)
    cur = np.tile(np.arange(n), num_walks); rng.shuffle(cur)
    live = (end - start)[cur] > 0
    W = np.repeat(cur[:, None], walk_len, axis=1)
    idx = np.where(live)[0]
    if len(idx):
        W[idx, 1] = pick(W[idx, 0])
        for step in range(2, walk_len):
            todo = idx
            for attempt in range(12):
                c = W[todo, step - 1]; prev = W[todo, step - 2]; x = pick(c)
                k = prev * n + x
                near = keys[np.minimum(np.searchsorted(keys, k), len(keys) - 1)] == k
                bias = np.where(x == prev, 1 / p, np.where(near, 1.0, 1 / q))
                ok = (rng.random(len(todo)) * top < bias) | (attempt == 11)
                W[todo[ok], step] = x[ok]; todo = todo[~ok]
                if not len(todo):
                    break
    return [[nodes[i] for i in (row if alive else row[:1])] for row, alive in zip(W.tolist(), live)]

# ---------------------------------------------------------------- export
TZ = None   # None = this computer's own time zone

def to_et(t):
    d = parse_time(t)
    if not d:
        return '', ''
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    e = d.astimezone(TZ) if TZ else d.astimezone()
    h = e.hour % 12 or 12
    return f"{e.strftime('%b')} {e.day}", f"{h}:{e.minute:02d}:{e.second:02d} {'AM' if e.hour < 12 else 'PM'}"

PALETTE_LAB = None
def colour_groups(files, n_colours=12, keep=None):
    """Give each group one of the palette's colours so that groups sitting next to each other on the map never share one
    (greedy graph colouring, largest group first, each group taking the colour farthest from its neighbours' colours)."""
    import numpy as np
    from scipy.spatial import cKDTree
    comm = np.array([f['community'] for f in files]); P = np.array([f['pos'] for f in files], float)
    gs = sorted(set(comm.tolist()), key=lambda g: -(comm == g).sum())
    if len(gs) <= 1: return {g: 0 for g in gs}
    # two groups are neighbours when files of one are among the 4 nearest files of the other
    nb = {g: set() for g in gs}
    _, J = cKDTree(P).query(P, k=min(5, len(P)))
    for i, row in enumerate(J):
        for j in row[1:]:
            a, b = int(comm[i]), int(comm[j])
            if a != b: nb[a].add(b); nb[b].add(a)
    # and the 4 groups whose middles are closest, so groups that sit apart but face each other still differ
    C = np.array([P[comm == g].mean(0) for g in gs])
    _, K = cKDTree(C).query(C, k=min(5, len(gs)))
    for i, row in enumerate(K):
        for j in row[1:]:
            nb[gs[i]].add(gs[j]); nb[gs[j]].add(gs[i])
    lab = palette_lab()
    D = np.linalg.norm(lab[:, None] - lab[None], axis=2)
    col, used = {}, Counter()
    for g in gs:   # colours from the last build stay, unless a neighbour already holds the same one
        k = (keep or {}).get(str(g))
        if k is not None and all(col.get(h) != k for h in nb[g]):
            col[g] = k; used[k] += 1
    for g in gs:
        if g in col: continue
        taken = [col[h] for h in nb[g] if h in col]
        best = max(range(n_colours), key=lambda k: (min([D[k, t] for t in taken] or [9]), -used[k], -k))
        col[g] = best; used[best] += 1
    NBR.clear(); NBR.update(nb)
    return col
NBR = {}
KEEP_COL = {}
GCOL = {}

def palette_lab():
    import numpy as np
    hexes = ['#B6E36B', '#F4C552', '#6FD6A8', '#F2906F', '#DCEB78', '#4FBFAE', '#EDA6C6', '#EFE5C2', '#8DC877', '#E5A85B', '#C6AEE8', '#A3DCC5']
    out = []
    for h in hexes:
        r, g, b = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        lin = lambda x: x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4
        r, g, b = map(lin, (r, g, b))
        l = (0.4122214708 * r + 0.5363031055 * g + 0.0514459929 * b) ** (1 / 3); m = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3); s_ = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
        out.append([0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s_, 1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s_, 0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s_])
    return np.array(out)

PREVIEW_ASSETS = {}

def export(files, sessions, G, cnames, info, out_dir, session_meta, viewer_template=None):
    import networkx as nx
    os.makedirs(out_dir, exist_ok=True)
    # GraphML
    H = nx.Graph()
    for n, d in G.nodes(data=True):
        H.add_node(n, **{k: (v if isinstance(v, (int, float, str)) else str(v)) for k, v in d.items()})
    for f in files:
        H.nodes[f['id']]['community'] = f['community']; H.nodes[f['id']]['community_name'] = cnames[f['community']]
        H.nodes[f['id']]['x'], H.nodes[f['id']]['y'], H.nodes[f['id']]['z'] = f['pos']
        H.nodes[f['id']]['first_seen'] = f['ev'][0]['t']; H.nodes[f['id']]['last_seen'] = f['ev'][-1]['t']
    for a, b, d in G.edges(data=True):
        H.add_edge(a, b, **{k: v for k, v in d.items() if isinstance(v, (int, float, str))})
    nx.write_graphml(H, os.path.join(out_dir, 'file-life-map.graphml'))
    # viewer JSON
    gcol = colour_groups(files, keep=KEEP_COL)
    GCOL.clear(); GCOL.update(gcol)
    sess = []
    for s in sessions.values():
        m = session_meta.get(s['id'], {})
        d0, t0 = to_et(s['first']); d1, t1 = to_et(s['last'])
        sess.append({'id': s['id'], 'title': m.get('title') or s.get('title') or 'Session ' + s['id'][-6:], 'from': f'{d0}, {t0}', 'to': f'{d1}, {t1}',
                     'transcript': m.get('transcript', ''), 'asks': s['prompts'][:12]})
    vf = []
    for f in files:
        evs = []
        for i, e in enumerate(f['ev']):
            d, t = to_et(e['t'])
            x = {'i': i, 'd': d, 't': t, 'iso': e['t'], 'k': e['k'], 's': e['s'], 'what': e['what'], 'src': e['src'], 'exact': e['exact']}
            if 'why' in e:
                wd, wt = to_et(e['whyAt']); x['why'] = e['why']; x['whyAt'] = f'{wd}, {wt}'
            if 'diff' in e: x['diff'] = e['diff']
            for kk in ('from', 'to', 'copyAt', 'sha', 'keptAt', 'job', 'model', 'check', 'inputs'):
                if kk in e: x[kk] = e[kk]
            evs.append(x)
        vf.append({k: f[k] for k in ('id', 'path', 'name', 'folder', 'state', 'gaps', 'community', 'sub', 'ks', 'pos', 'posSun', 'similar', 'pv') if k in f} | {'ev': evs, 'backupOnly': bool(f.get('backupOnly')), 'localOnly': bool(f.get('localOnly'))})
    edges = [{'a': a, 'b': b, 'kind': d['kind'], 'w': round(d.get('weight', 1), 3)} for a, b, d in G.edges(data=True)]
    data = {'generated': datetime.now(timezone.utc).isoformat(), 'ml': info,
            'sun': {'c': SUN.get('c'), 'heads': SUN.get('heads', [])},
            'communities': [{'id': c, 'name': cnames[c], 'size': sum(1 for f in files if f['community'] == c), 'colour': gcol.get(c, c % 12)} for c in sorted(cnames)],
            'sessions': sess, 'files': vf, 'edges': edges, 'previews': PREVIEW_ASSETS}
    if LOCAL_QUALITY:
        data['localQuality'] = LOCAL_QUALITY
    with open(os.path.join(out_dir, 'file-life-map.json'), 'w', encoding='utf-8') as fh:
        json.dump(data, fh, ensure_ascii=False)
    if viewer_template:
        tpl = open(viewer_template, encoding='utf-8').read()
        js = json.dumps(data, ensure_ascii=False).replace('<', '\\u003c')   # valid JSON, and no </script> or <!-- can end the data early
        with open(os.path.join(out_dir, 'File life map.html'), 'w', encoding='utf-8') as fh:
            fh.write(tpl.replace('__DATA__', js, 1))
    return data

def session_titles(paths):
    """Claude Code writes a short summary line for each conversation ({"type": "summary"}); use it as the session's name."""
    out = {}
    for p in paths:
        last = None
        try:
            with open(p, encoding='utf-8', errors='replace') as fh:
                for line in fh:
                    if '"summary"' not in line:
                        continue
                    try:
                        r = json.loads(line)
                    except ValueError:
                        continue
                    if r.get('type') == 'summary' and r.get('summary'):
                        last = str(r['summary']).strip()
        except OSError:
            continue
        if last:
            sid = os.path.splitext(os.path.basename(p))[0]
            out[sid] = last[:70]
    return out

def first_ask_title(s):
    """With no summary, name a session after the first thing you asked in it (first few words)."""
    for a in s.get('prompts') or []:
        t = (a.get('text') if isinstance(a, dict) else str(a)) or ''
        t = ' '.join(t.split())
        if t:
            words = t.split(' ')
            return ' '.join(words[:7]) + ('...' if len(words) > 7 else '')
    return None

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--transcripts', nargs='+', default=[os.path.expanduser('~/.claude/projects/**/*.jsonl')])
    ap.add_argument('--sessions-meta', default=None, help='optional JSON {session id: {title, transcript}}')
    ap.add_argument('--viewer', default=os.path.join(os.path.dirname(os.path.abspath(__file__)), 'viewer.html'))
    ap.add_argument('--backup-root', default=None, help='the backup folder (Documents/Claude Archive/Auto backup)')
    ap.add_argument('--local-log', default=None, help='the local model\'s job log folder (default: "Local model log" beside --backup-root, when it exists)')
    ap.add_argument('--tz-offset', type=float, default=None, help='hours from UTC; default: this computer\'s time zone')
    ap.add_argument('--out', required=True)
    ap.add_argument('--state', default=None, help='shape file kept between runs (shape.json); old files keep their place while the map grows')
    ap.add_argument('--regroup', action='store_true', help='regroup now (Tidy groups), starting from the previous map')
    ap.add_argument('--previews', default=None, help='preview cache folder (default: a "previews" folder beside the map)')
    ap.add_argument('--no-previews', action='store_true', help='make the map without file previews')
    ap.add_argument('--preview-seconds', type=float, default=60, help='time to spend on new previews per run; the rest is made next run')
    ap.add_argument('--path-map', action='append', default=[], help='FROM=TO: where a Windows folder in the transcripts is on this computer (tests)')
    ap.add_argument('--self-contained', action='store_true', help='also copy small originals into the preview cache, so the map works on its own elsewhere')
    a = ap.parse_args()
    global TZ
    if a.tz_offset is not None:
        from datetime import timedelta
        TZ = timezone(timedelta(hours=a.tz_offset))
    found = []
    for g in a.transcripts:
        found += glob.glob(g, recursive=True)
    if a.backup_root:   # transcripts the backup kept, including ones Claude Code has since deleted
        found += glob.glob(os.path.join(a.backup_root, 'Latest', 'dot-claude', 'projects', '**', '*.jsonl'), recursive=True)
        found += glob.glob(os.path.join(a.backup_root, 'Latest', '*', 'projects', '**', '*.jsonl'), recursive=True)
    best = {}   # one copy per transcript: a transcript only grows, so the largest copy holds the most
    for p in set(found):
        parts = re.split(r'[\\/]', p)
        if len(parts) >= 3 and parts[-2].lower() == 'subagents':   # the same subagent transcript, live or in the backup
            stem = '/'.join(parts[-3:]).lower()
        else:
            stem = os.path.basename(p).lower()
        try:
            size = os.path.getsize(p)
        except OSError:
            continue
        if stem not in best or size > best[stem][1]:
            best[stem] = (p, size)
    paths = [v[0] for v in best.values()]
    recs = []
    meta = json.load(open(a.sessions_meta, encoding='utf-8')) if a.sessions_meta else {}
    alias = {k: v['same_as'] for k, v in meta.items() if v.get('same_as')}
    for p in sorted(set(paths)):
        rs = list(records_from_file(p, session_hint='-'))
        named = Counter(r['session'] for r in rs if r['session'] != '-')
        main_s = named.most_common(1)[0][0] if named else os.path.splitext(os.path.basename(p))[0]
        for r in rs:
            if r['session'] == '-':
                r['session'] = main_s
            r['session'] = alias.get(r['session'], r['session'])
        recs += rs
    meta = {k: v for k, v in meta.items() if not v.get('same_as')}
    pvw = None
    if not a.no_previews:
        try:
            import previews as pvmod
        except ImportError:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import previews as pvmod
        pvw = pvmod.Previews(a.out, a.previews, a.path_map, a.preview_seconds, a.self_contained, log=lambda m: print(m, file=sys.stderr))
    exists = (lambda p: bool(pvw.local(p)) and os.path.isfile(pvw.local(p))) if pvw else None
    files, sessions, turns, links = build(recs, meta, exists)
    nb = add_backups(files, a.backup_root) if a.backup_root else 0
    if not a.local_log and a.backup_root:   # the local model's log sits beside the backup: Claude Archive\Local model log
        near = os.path.join(os.path.dirname(os.path.normpath(a.backup_root)), 'Local model log')
        a.local_log = near if os.path.isdir(near) else None
    links = list(links) + add_local_log(files, sessions, a.local_log)   # after the backup, so a backed-up answer keeps both stories
    if pvw:
        try:
            PREVIEW_ASSETS.update(pvw.attach(files))
        except Exception as ex:   # previews must never stop the map
            print('previews skipped:', ex, file=sys.stderr)
    titles = session_titles(paths)
    for s in sessions.values():
        s['title'] = meta.get(s['id'], {}).get('title') or titles.get(s['id']) or first_ask_title(s)
    state = None
    if a.state and os.path.exists(a.state):
        try:
            state = json.load(open(a.state, encoding='utf-8'))
        except (OSError, ValueError):
            state = None
    G, cnames, info = ml(files, sessions, turns, links, state=state, force_regroup=a.regroup)
    if state and info['mode'].startswith('growth'): KEEP_COL.update(state.get('colours') or {})
    sprouts = info.pop('_sprouts', {})
    info['not_drawn'] = BACKUP_NOTE['not_drawn']
    info['romanesco'] = f"{SUN.get('split', 0)} large groups split into {SUN.get('n_sub', 0)} sub-heads (Leiden inside each group of {SUB_MIN} or more files)"
    data = export(files, sessions, G, cnames, info, a.out, meta, a.viewer if os.path.exists(a.viewer) else None)
    if a.state:
        grew = info['mode'].startswith('growth')
        new_state = {'version': 1, 'base_n': state['base_n'] if grew else len(files),
                     'ids': [f['id'] for f in files], 'pos': [f['pos'] for f in files], 'comm': [f['community'] for f in files],
                     'sprouts': {str(k): v for k, v in sprouts.items()}, 'sun_centres': {str(k): v for k, v in SUN['centres'].items()}, 'sun_step': SUN['step'], 'sub': [f['sub'] for f in files], 'ks': [f.get('ks') for f in files], 'sub_off': SUN['sub_off'], 'colours': {str(k): v for k, v in GCOL.items()}}
        tmp = a.state + '.tmp'
        json.dump(new_state, open(tmp, 'w', encoding='utf-8'))
        os.replace(tmp, a.state)
    print(json.dumps({'transcripts': len(paths), 'records': len(recs), 'backup_copies_read': nb, 'local_jobs': LOCAL_NOTE['jobs'], 'local_checks': LOCAL_NOTE['checks'], 'local_rules_changes': LOCAL_NOTE['rules_changes'], 'files': len(files), 'sessions': len(sessions),
                      'edges': len(data['edges']), 'communities': [c['name'] for c in data['communities']], 'ml': info,
                      'previews': pvw.stats if pvw else 'off'}, indent=1))

if __name__ == '__main__':
    main()
