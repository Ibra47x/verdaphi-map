"""Previews for Verdaphi: see what each version of a file looks like.

For every version of every file on the map (the original on disk, each backup copy, each version
Claude Code saved, and text rebuilt from the transcripts), this makes small, fast previews and keeps
them in a cache next to the map:

  images (png jpg webp gif bmp tiff psd ico...)  a grid thumbnail and a large view, both WebP
  video (mp4 mov webm mkv avi...)                a poster, a short silent clip for hover, a scrub strip   (needs ffmpeg)
  audio (wav mp3 flac ogg m4a...)                a waveform and a spectrogram, and the length
  Lottie (.json, .lottie)                        the animation itself, to play in the page
  3D (glb gltf obj stl)                          a shaded thumbnail and the model, to turn in the page
  PDF                                            the first pages as pictures                               (needs pypdfium2)
  SVG                                            the drawing itself (shown as a picture, so no script in it runs)
  fonts (ttf otf)                                a type specimen
  text and code, csv, json, html, markdown       the first 256 KB, and the first lines for the grid
  Word, PowerPoint, Excel, OpenDocument, zip     the text inside, or the list of what is inside
  anything else                                  its size, its type and its first bytes

Previews are made once per version and found again by the version's SHA-256, so a file that is
copied ten times is previewed once, and nothing is made twice across runs. Large originals are not
copied: the page points at the file where it already is (the original, or its copy in the backup).
Work is limited by time per run; what is left is finished on the next run. Nothing here ever deletes
or changes a file outside the cache folder.
"""
import base64, hashlib, io, json, math, os, re, shutil, struct, subprocess, sys, time, wave, zipfile
from urllib.parse import quote

GENVER = 3
TEXT_EXT = set('txt md markdown rst csv tsv json jsonl ndjson yaml yml toml ini cfg conf env log xml html htm xhtml css scss less js mjs cjs ts tsx jsx '
               'py pyw ipynb rb go rs java kt kts c h cc cpp hpp cs swift m mm php pl lua r jl sh bash zsh fish ps1 psm1 psd1 bat cmd sql graphql gql '
               'glsl frag vert wgsl hlsl shader srt vtt ass tex bib gitignore dockerfile makefile cmake gradle properties svelte vue astro'.split())
IMG_EXT = set('png jpg jpeg jpe jfif webp gif bmp dib tif tiff psd ico icns tga pcx ppm pgm pbm pnm qoi avif heic heif dds'.split())
VID_EXT = set('mp4 m4v mov webm mkv avi wmv flv mpg mpeg ts mts m2ts 3gp ogv'.split())
AUD_EXT = set('wav wave mp3 flac ogg oga opus m4a aac aif aiff wma'.split())
M3D_EXT = set('glb gltf obj stl'.split())
FONT_EXT = set('ttf otf'.split())
OFFICE_EXT = set('docx pptx xlsx odt odp ods'.split())
ARCHIVE_EXT = set('zip'.split())
WEB_VIDEO = ('h264', 'vp8', 'vp9', 'av1')


def file_url(p):
    p = os.path.abspath(p)
    if re.match(r'^[A-Za-z]:\\', p):
        return 'file:///' + quote(p.replace('\\', '/'), safe='/:')
    return 'file://' + quote(p, safe='/')


class Previews:
    def __init__(self, out_dir, cache_dir=None, path_maps=(), budget=60.0, self_contained=False, copy_cap_mb=40, log=print):
        self.out_dir = os.path.abspath(out_dir)
        self.cache = os.path.abspath(cache_dir or os.path.join(out_dir, 'previews'))
        self.maps = []
        for m in path_maps:
            a, _, b = m.partition('=')
            self.maps.append((a.rstrip('\\/').lower(), a.rstrip('\\/'), b.rstrip('\\/')))
        self.maps.sort(key=lambda x: -len(x[0]))
        self.deadline = time.time() + budget
        self.self_contained = self_contained
        self.copy_cap = copy_cap_mb * 1024 * 1024
        self.log = log
        self.ffmpeg = os.environ.get('VERDAPHI_FFMPEG') or shutil.which('ffmpeg')
        self.ffprobe = os.environ.get('VERDAPHI_FFPROBE') or shutil.which('ffprobe')
        os.makedirs(self.cache, exist_ok=True)
        self.idx_path = os.path.join(self.cache, 'index.json')
        try:
            self.idx = json.load(open(self.idx_path, encoding='utf-8'))
            if self.idx.get('version') != 1:
                raise ValueError
        except (OSError, ValueError):
            self.idx = {'version': 1, 'assets': {}, 'sha': {}}
        self.stats = {'made': 0, 'reused': 0, 'pending': 0, 'failed': 0, 'missing': 0}
        self.used = {}

    # ------------------------------------------------------------------ paths
    def local(self, win):
        """The file's path on this computer. On Windows that is the path itself; tests map C:\\Users\\you to a folder."""
        if not win:
            return None
        low = win.lower()
        for a_low, a, b in self.maps:
            if low == a_low or low.startswith(a_low + '\\'):
                rest = win[len(a):].lstrip('\\')
                return os.path.join(b, *rest.split('\\')) if rest else b
        return win if os.sep == '\\' or not re.match(r'^[A-Za-z]:\\', win) else None

    def rel(self, p):
        r = os.path.relpath(p, self.out_dir)
        return r.replace('\\', '/') if not r.startswith('..' + os.sep + '..' + os.sep + '..') else file_url(p)

    def sha_of(self, p):
        try:
            st = os.stat(p)
        except OSError:
            return None
        k = os.path.normcase(os.path.abspath(p))
        c = self.idx['sha'].get(k)
        if c and c[0] == st.st_size and c[1] == st.st_mtime_ns:
            return c[2]
        h = hashlib.sha256()
        with open(p, 'rb') as fh:
            for b in iter(lambda: fh.read(1 << 20), b''):
                h.update(b)
        d = h.hexdigest()
        self.idx['sha'][k] = [st.st_size, st.st_mtime_ns, d]
        return d

    # ------------------------------------------------------------------ versions of one file
    def versions(self, f):
        """Every distinct version of the file that can still be seen, in the order of its story."""
        evs = f['ev']
        out = []
        seen = {}

        def push(i, h, frm, where_win, where_local, text=None):
            if not h:
                return
            if out and out[-1]['h'] == h:
                out[-1]['also'].append(i)
                return
            v = {'ei': i, 'h': h, 'from': frm, 'at': where_win, 'local': where_local, 'text': text, 'also': []}
            if h in seen:
                v['same'] = seen[h]
            seen.setdefault(h, len(out))
            out.append(v)

        bk = [i for i, e in enumerate(evs) if e.get('k') == 'backup' and e.get('copyAt')]
        for i, e in enumerate(evs):
            k = e.get('k')
            if k == 'backup' and e.get('copyAt'):
                want = (e.get('sha') or '').lower() or None
                later = [j for j in bk if j > i]
                cands = []
                if later and evs[later[0]].get('keptAt'):
                    cands.append(evs[later[0]]['keptAt'])
                cands.append(e['copyAt'])
                hit = None
                for c in cands:
                    lp = self.local(c)
                    if lp and os.path.isfile(lp):
                        h = self.sha_of(lp)
                        if want is None or h == want:
                            hit = (h, c, lp)
                            break
                if hit:
                    push(i, hit[0], 'backup', hit[1], hit[2])
                elif want:
                    push(i, want, 'backup-missing', e['copyAt'], None)
            elif k == 'version' and e.get('copyAt'):
                lp = e['copyAt'] if os.path.isfile(e['copyAt'] or '') else self.local(e['copyAt'])
                if lp and os.path.isfile(lp):
                    push(i, self.sha_of(lp), 'history', e['copyAt'], lp)
            elif e.get('_txt') is not None:
                b = e['_txt'].encode('utf-8')
                push(i, hashlib.sha256(b).hexdigest(), 'transcript', None, None, e['_txt'])
        # the file on disk today
        lp = self.local(f['path'])
        if lp and os.path.isfile(lp):
            h = self.sha_of(lp)
            if h:
                last = len(evs) - 1
                match = [v for v in out if v['h'] == h]
                if match:
                    match[-1]['disk'] = f['path']
                    match[-1]['disk_local'] = lp
                else:
                    try:
                        mt = os.path.getmtime(lp)
                    except OSError:
                        mt = None
                    push(last, h, 'disk', f['path'], lp)
                    out[-1]['disk'] = f['path']; out[-1]['disk_local'] = lp; out[-1]['mtime'] = mt
                    out[-1]['after'] = True
        return out

    # ------------------------------------------------------------------ main entry
    def attach(self, files):
        assets = {}
        for f in files:
            name = f['name']
            ext = ext_of(name)
            pv = []
            try:
                vs = self.versions(f)
            except Exception as ex:      # one bad file never stops the map
                self.log(f'preview: could not read versions of {name}: {ex}')
                vs = []
            for v in vs:
                h = v['h']
                entry = {'ei': v['ei'], 'h': h[:16], 'from': v['from']}
                if v['also']:
                    entry['also'] = v['also']
                if v.get('after'):
                    entry['after'] = True
                where = v.get('disk') or v.get('at')
                if where:
                    entry['at'] = where
                src_local = v.get('disk_local') or v.get('local')
                if src_local and not self.self_contained:
                    entry['url'] = file_url(src_local)
                a = self.asset(h, ext, name, src_local, v.get('text'))
                if a is not None:
                    assets[h[:16]] = a
                pv.append(entry)
            if pv:
                f['pv'] = pv
        json.dump(self.idx, open(self.idx_path + '.tmp', 'w', encoding='utf-8'))
        os.replace(self.idx_path + '.tmp', self.idx_path)
        return assets

    # ------------------------------------------------------------------ one version's assets
    def asset(self, h, ext, name, src, text):
        rec = self.idx['assets'].get(h)
        if rec and rec.get('gen') == GENVER and all(os.path.exists(os.path.join(self.cache, p)) for p in rec.get('files', [])):
            if self.self_contained and src and not rec.get('copied') and time.time() < self.deadline:
                self.copy_original(h, rec, src, ext)
            self.stats['reused'] += 1
            return self.public(rec)
        if src is None and text is None:
            self.stats['missing'] += 1
            return {'kind': kind_of(ext, None, name), 'missing': True}
        if time.time() > self.deadline:
            self.stats['pending'] += 1
            return {'kind': kind_of(ext, None, name), 'pending': True}
        d = os.path.join(self.cache, h[:2], h[:16])
        os.makedirs(d, exist_ok=True)
        rec = {'gen': GENVER, 'files': [], 'a': {}, 'm': {}}
        try:
            head = b''
            if src:
                with open(src, 'rb') as fh:
                    head = fh.read(4096)
            kind = kind_of(ext, head, name, text)
            rec['kind'] = kind
            if src:
                rec['m']['bytes'] = os.path.getsize(src)
            elif text is not None:
                rec['m']['bytes'] = len(text.encode('utf-8'))
            fn = getattr(self, 'make_' + kind, None)
            if fn:
                fn(rec, d, src, text, ext)
            if self.self_contained and src:
                self.copy_original(h, rec, src, ext)
            self.stats['made'] += 1
        except Exception as ex:
            rec['kind'] = rec.get('kind') or 'other'
            rec['m']['error'] = str(ex)[:200]
            self.stats['failed'] += 1
            self.log(f'preview: {name}: {ex}')
        self.idx['assets'][h] = rec
        return self.public(rec)

    def copy_original(self, h, rec, src, ext):
        """Only for a self-contained map (a demo, or one sent to someone): keep a copy of small originals beside it."""
        if rec.get('kind') not in ('image', 'svg', 'video', 'audio', 'pdf') or os.path.getsize(src) > self.copy_cap:
            return
        d = os.path.join(self.cache, h[:2], h[:16])
        os.makedirs(d, exist_ok=True)
        p = os.path.join(d, 'original.' + (ext or 'bin'))
        shutil.copyfile(src, p)
        rec['a']['orig'] = self.relc(p); rec['files'].append(self.relc(p)); rec['copied'] = True

    def relc(self, p):
        return os.path.relpath(p, self.cache).replace('\\', '/')

    def public(self, rec):
        base = os.path.relpath(self.cache, self.out_dir).replace('\\', '/')
        out = {'kind': rec.get('kind', 'other')}
        if rec.get('m'):
            out['m'] = rec['m']
        if rec.get('a'):
            out['a'] = {k: ([base + '/' + x for x in v] if isinstance(v, list) else base + '/' + v) for k, v in rec['a'].items()}
        return out

    def save(self, rec, d, fname, data):
        p = os.path.join(d, fname)
        with open(p, 'wb') as fh:
            fh.write(data)
        rec['files'].append(self.relc(p))
        return self.relc(p)

    def jsonp(self, rec, d, fname, key, payload):
        js = 'window.__vpv&&__vpv(' + json.dumps(key) + ',' + json.dumps(payload, ensure_ascii=True).replace('</', '<\\/') + ');\n'
        return self.save(rec, d, fname, js.encode('ascii'))

    # ---- images
    def make_image(self, rec, d, src, text, ext):
        from PIL import Image, ImageOps
        Image.MAX_IMAGE_PIXELS = 250_000_000
        im = Image.open(src)
        rec['m']['w'], rec['m']['h'] = im.size
        rec['m']['fmt'] = im.format
        n = getattr(im, 'n_frames', 1)
        if n > 1:
            rec['m']['frames'] = n
        im.seek(0)
        im = ImageOps.exif_transpose(im)
        if im.mode in ('I;16', 'I', 'F'):
            im = ImageOps.autocontrast(im.convert('L'))
        alpha = im.mode in ('RGBA', 'LA', 'PA') or (im.mode == 'P' and 'transparency' in im.info)
        im = im.convert('RGBA' if alpha else 'RGB')
        if alpha:
            rec['m']['alpha'] = True
        rec['m']['colour'] = '#%02x%02x%02x' % im.convert('RGB').resize((1, 1), Image.Resampling.BOX).getpixel((0, 0))
        self.webps(rec, d, im)
        if n > 1 and src and os.path.getsize(src) <= 12 * 1024 * 1024 and ext in ('gif', 'webp', 'png'):
            rec['a']['anim'] = self.save(rec, d, 'anim.' + ext, open(src, 'rb').read())

    def webps(self, rec, d, im, view=2048, thumb=480):
        from PIL import Image
        for name, size, q in (('view', view, 86), ('thumb', thumb, 80)):
            c = im.copy()
            c.thumbnail((size, size), Image.Resampling.LANCZOS)
            b = io.BytesIO()
            c.save(b, 'WEBP', quality=q, method=5)
            rec['a'][name] = self.save(rec, d, name + '.webp', b.getvalue())

    # ---- svg
    def make_svg(self, rec, d, src, text, ext):
        raw = open(src, 'rb').read() if src else text.encode('utf-8')
        s = raw[:200000].decode('utf-8', 'replace')
        m = re.search(r'viewBox\s*=\s*["\']\s*[-\d.]+[\s,]+[-\d.]+[\s,]+([\d.]+)[\s,]+([\d.]+)', s)
        if m:
            rec['m']['w'], rec['m']['h'] = round(float(m.group(1))), round(float(m.group(2)))
        if len(raw) <= 8 * 1024 * 1024:
            rec['a']['view'] = rec['a']['thumb'] = self.save(rec, d, 'drawing.svg', raw)
        self.text_assets(rec, d, s)

    # ---- video
    def make_video(self, rec, d, src, text, ext):
        info = self.probe(src)
        rec['m'].update(info)
        if not self.ffmpeg:
            rec['m']['note'] = 'ffmpeg is not installed, so the page makes the poster from the file itself.'
            return
        dur = info.get('dur') or 0
        at = min(max(dur * 0.1, 0), 3) if dur else 0
        poster = os.path.join(d, 'poster.webp')
        self.ff(['-ss', f'{at:.2f}', '-i', src, '-frames:v', '1', '-vf', 'scale=1280:-2:force_original_aspect_ratio=decrease', '-c:v', 'libwebp', '-quality', '82', poster])
        if os.path.exists(poster):
            rec['a']['thumb'] = rec['a']['view'] = self.relc(poster); rec['files'].append(self.relc(poster))
        clip = os.path.join(d, 'clip.mp4')
        L = min(dur or 6, 6)
        self.ff(['-ss', f'{min(at, max(0, dur - L)):.2f}', '-t', f'{L:.2f}', '-i', src, '-an', '-vf', 'scale=480:-2,fps=24', '-c:v', 'libx264', '-preset', 'veryfast',
                 '-crf', '30', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', clip])
        if os.path.exists(clip):
            rec['a']['clip'] = self.relc(clip); rec['files'].append(self.relc(clip))
        if dur:
            strip = os.path.join(d, 'strip.webp')
            n = 10
            self.ff(['-i', src, '-vf', f'fps={n / max(dur, 0.1):.5f},scale=192:-2,tile={n}x1', '-frames:v', '1', '-c:v', 'libwebp', '-quality', '70', strip])
            if os.path.exists(strip):
                rec['a']['strip'] = self.relc(strip); rec['files'].append(self.relc(strip)); rec['m']['strip'] = n
        if info.get('vcodec') not in WEB_VIDEO or ext in ('avi', 'wmv', 'flv', 'mkv', 'mpg', 'mpeg', 'ts', 'mts', 'm2ts', '3gp'):
            prox = os.path.join(d, 'proxy.mp4')
            self.ff(['-i', src, '-t', '600', '-vf', 'scale=1280:-2:force_original_aspect_ratio=decrease', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '26',
                     '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '128k', '-movflags', '+faststart', prox], timeout=900)
            if os.path.exists(prox):
                rec['a']['proxy'] = self.relc(prox); rec['files'].append(self.relc(prox))

    def probe(self, src):
        out = {}
        if not self.ffprobe:
            return out
        try:
            r = subprocess.run([self.ffprobe, '-v', 'error', '-print_format', 'json', '-show_format', '-show_streams', src], capture_output=True, text=True, timeout=60)
            j = json.loads(r.stdout or '{}')
        except Exception:
            return out
        fmt = j.get('format', {})
        if fmt.get('duration'):
            out['dur'] = round(float(fmt['duration']), 2)
        for s in j.get('streams', []):
            if s.get('codec_type') == 'video' and 'w' not in out and s.get('disposition', {}).get('attached_pic') != 1:
                out['w'], out['h'] = s.get('width'), s.get('height'); out['vcodec'] = s.get('codec_name')
                fr = s.get('avg_frame_rate') or '0/1'
                try:
                    a, b = fr.split('/'); out['fps'] = round(float(a) / float(b), 2) if float(b) else None
                except ValueError:
                    pass
            if s.get('codec_type') == 'audio' and 'acodec' not in out:
                out['acodec'] = s.get('codec_name'); out['rate'] = int(s.get('sample_rate') or 0) or None; out['ch'] = s.get('channels')
        return {k: v for k, v in out.items() if v is not None}

    def ff(self, args, timeout=180):
        try:
            subprocess.run([self.ffmpeg, '-hide_banner', '-loglevel', 'error', '-y'] + args, capture_output=True, timeout=timeout)
        except Exception:
            pass

    # ---- audio
    def make_audio(self, rec, d, src, text, ext):
        import numpy as np
        rec['m'].update(self.probe(src))
        x, sr = None, None
        if ext in ('wav', 'wave'):
            try:
                with wave.open(src) as w:
                    sw, ch, sr, n = w.getsampwidth(), w.getnchannels(), w.getframerate(), w.getnframes()
                    rec['m'].update({'rate': sr, 'ch': ch, 'dur': round(n / sr, 2)})
                    if sw == 2 and n <= sr * 60 * 30:
                        x = np.frombuffer(w.readframes(n), np.int16).astype(np.float32).reshape(-1, ch).mean(1) / 32768
            except (wave.Error, EOFError):
                x = None
        if x is None and self.ffmpeg:
            try:
                r = subprocess.run([self.ffmpeg, '-v', 'error', '-i', src, '-t', '1800', '-ac', '1', '-ar', '22050', '-f', 's16le', '-'], capture_output=True, timeout=300)
                x = np.frombuffer(r.stdout, np.int16).astype(np.float32) / 32768; sr = 22050
                rec['m'].setdefault('dur', round(len(x) / sr, 2))
            except Exception:
                x = None
        if x is None or not len(x):
            if not self.ffmpeg:
                rec['m']['note'] = 'Install ffmpeg to see the waveform of this kind of audio.'
            return
        rec['a']['wave'] = self.save(rec, d, 'wave.webp', waveform_png(x))
        rec['a']['thumb'] = rec['a']['wave']
        rec['a']['spec'] = self.save(rec, d, 'spec.webp', spectrogram_webp(x, sr))
        if ext not in ('wav', 'wave', 'mp3', 'ogg', 'oga', 'opus', 'flac', 'm4a', 'aac') and self.ffmpeg:
            prox = os.path.join(d, 'proxy.m4a')
            self.ff(['-i', src, '-t', '1800', '-c:a', 'aac', '-b:a', '128k', prox])
            if os.path.exists(prox):
                rec['a']['proxy'] = self.relc(prox); rec['files'].append(self.relc(prox))

    # ---- pdf
    def make_pdf(self, rec, d, src, text, ext):
        try:
            import pypdfium2 as pdfium
        except ImportError:
            pdfium = None
        if pdfium is None:
            rec['m']['note'] = 'Install pypdfium2 to see the pages of PDFs.'
            return
        doc = pdfium.PdfDocument(src)
        n = len(doc); rec['m']['pages'] = n
        pages = []
        for i in range(min(n, 12)):
            pg = doc[i]
            w, h = pg.get_size()
            if i == 0:
                rec['m']['w'], rec['m']['h'] = round(w), round(h)
            im = pg.render(scale=1400 / max(w, 1)).to_pil().convert('RGB')
            b = io.BytesIO(); im.save(b, 'WEBP', quality=84, method=4)
            pages.append(self.save(rec, d, f'page-{i + 1}.webp', b.getvalue()))
            if i == 0:
                from PIL import Image
                t = im.copy(); t.thumbnail((480, 480), Image.Resampling.LANCZOS)
                b = io.BytesIO(); t.save(b, 'WEBP', quality=80)
                rec['a']['thumb'] = self.save(rec, d, 'thumb.webp', b.getvalue())
            if time.time() > self.deadline + 20:
                break
        rec['a']['pages'] = pages
        rec['a']['view'] = pages[0] if pages else None
        try:
            txt = '\n\n'.join(doc[i].get_textpage().get_text_range() for i in range(min(n, 30)))
            if txt.strip():
                self.text_assets(rec, d, txt, head_only=False)
        except Exception:
            pass
        doc.close()

    # ---- lottie
    def make_lottie(self, rec, d, src, text, ext):
        if ext == 'lottie':
            with zipfile.ZipFile(src) as z:
                names = [n for n in z.namelist() if n.startswith('animations/') and n.endswith('.json')]
                raw = z.read(names[0]).decode('utf-8')
        else:
            raw = open(src, encoding='utf-8-sig').read() if src else text
        j = json.loads(raw)
        rec['m'].update({'w': j.get('w'), 'h': j.get('h'), 'fr': j.get('fr'), 'frames': (j.get('op', 0) - j.get('ip', 0)), 'layers': len(j.get('layers', []))})
        if j.get('fr'):
            rec['m']['dur'] = round((j.get('op', 0) - j.get('ip', 0)) / j['fr'], 2)
        if any(a.get('p') and not str(a.get('p', '')).startswith('data:') for a in j.get('assets', []) if isinstance(a, dict)):
            rec['m']['note'] = 'Pictures this animation loads from other files are not shown.'
        if len(raw) <= 6 * 1024 * 1024:
            rec['a']['lottie'] = self.jsonp(rec, d, 'lottie.js', 'L', j)
        self.text_assets(rec, d, raw if ext != 'lottie' else '', head_only=True)

    # ---- 3d
    def make_model(self, rec, d, src, text, ext):
        raw = open(src, 'rb').read() if src else text.encode('utf-8')
        if ext == 'gltf':
            j = json.loads(raw.decode('utf-8-sig'))
            for b in j.get('buffers', []):
                u = b.get('uri', '')
                if u and not u.startswith('data:'):
                    p = os.path.join(os.path.dirname(src), u)
                    if not os.path.exists(p):
                        raise ValueError('its data file ' + u + ' is missing')
                    b['uri'] = 'data:application/octet-stream;base64,' + base64.b64encode(open(p, 'rb').read()).decode()
            raw = json.dumps(j).encode()
        tris = mesh_triangles(raw, ext)
        rec['m']['tris'] = int(len(tris))
        if len(tris):
            rec['a']['thumb'] = self.save(rec, d, 'thumb.webp', render_mesh(tris, 480, webp=True))
            rec['a']['view'] = self.save(rec, d, 'view.webp', render_mesh(tris, 1200, webp=True))
        if len(raw) <= 40 * 1024 * 1024:
            rec['a']['model'] = self.jsonp(rec, d, 'model.js', 'M', {'ext': ext, 'b64': base64.b64encode(raw).decode() if ext != 'obj' else None,
                                                                     'text': raw.decode('utf-8', 'replace') if ext == 'obj' else None})

    # ---- fonts
    def make_font(self, rec, d, src, text, ext):
        from PIL import Image, ImageDraw, ImageFont
        W, H = 1600, 1000
        im = Image.new('RGB', (W, H), (246, 248, 242)); dr = ImageDraw.Draw(im)
        big = ImageFont.truetype(src, 300); mid = ImageFont.truetype(src, 72); small = ImageFont.truetype(src, 40)
        fam, sty = big.getname()
        rec['m']['family'] = f'{fam} {sty}'.strip()
        dr.text((80, 40), 'Aa', font=big, fill=(18, 32, 26))
        dr.text((80, 430), 'The quick brown fox jumps', font=mid, fill=(18, 32, 26))
        dr.text((80, 540), 'over the lazy dog 0123456789', font=mid, fill=(18, 32, 26))
        dr.text((80, 700), 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', font=small, fill=(70, 90, 80))
        dr.text((80, 770), 'abcdefghijklmnopqrstuvwxyz  &?!@', font=small, fill=(70, 90, 80))
        dr.text((80, 880), rec['m']['family'], font=small, fill=(120, 140, 130))
        self.webps(rec, d, im, view=1600, thumb=480)

    # ---- text
    def make_text(self, rec, d, src, text, ext):
        if text is None:
            raw = open(src, 'rb').read(256 * 1024 + 1)
            text = decode(raw[:256 * 1024])
            rec['m']['cut'] = len(raw) > 256 * 1024
        else:
            if len(text) > 256 * 1024:
                rec['m']['cut'] = True
        if ext == 'ipynb':
            try:
                nb = json.loads(text)
                text = '\n\n'.join(('# ---- ' + c.get('cell_type', '') + '\n') + ''.join(c.get('source', [])) for c in nb.get('cells', []))
            except ValueError:
                pass
        self.text_assets(rec, d, text[:256 * 1024])

    def text_assets(self, rec, d, text, head_only=False):
        lines = text.splitlines()
        rec['m']['lines'] = len(lines)
        rec['m']['head'] = [l[:120] for l in lines[:18]]
        if not head_only:
            rec['a']['text'] = self.jsonp(rec, d, 'text.js', 'T', text[:256 * 1024])

    # ---- office / archives
    def make_office(self, rec, d, src, text, ext):
        rec['m']['note'] = 'Only the words are shown, not the layout.'
        self.text_assets(rec, d, office_text(src, ext))

    def make_archive(self, rec, d, src, text, ext):
        with zipfile.ZipFile(src) as z:
            infos = z.infolist()
        rec['m']['entries'] = len(infos)
        lines = [f'{i.file_size:>12,}  {i.filename}' for i in infos[:2000]]
        self.text_assets(rec, d, '\n'.join(lines))

    def make_other(self, rec, d, src, text, ext):
        raw = open(src, 'rb').read(512) if src else b''
        rec['m']['type'] = magic_name(raw, ext)
        rows = []
        for i in range(0, len(raw), 16):
            ch = raw[i:i + 16]
            rows.append(f'{i:08x}  ' + ' '.join(f'{b:02x}' for b in ch).ljust(48) + '  ' + ''.join(chr(b) if 32 <= b < 127 else '.' for b in ch))
        rec['m']['head'] = rows[:18]
        rec['m']['hex'] = True


# ---------------------------------------------------------------------- helpers
def ext_of(name):
    n = name.lower()
    if '.' not in n:
        return n if n in ('dockerfile', 'makefile') else ''
    return n.rsplit('.', 1)[1]


def kind_of(ext, head, name, text=None):
    if ext == 'svg':
        return 'svg'
    if ext == 'lottie':
        return 'lottie'
    if ext == 'json':
        s = (text[:3000] if text is not None else (head or b'')[:3000].decode('utf-8', 'replace'))
        if re.search(r'"layers"\s*:', s) and re.search(r'"(?:fr|op|ip)"\s*:', s) and re.search(r'"v"\s*:\s*"\d', s):
            return 'lottie'
    if ext in TEXT_EXT:
        return 'text'
    if ext in IMG_EXT:
        return 'image'
    if ext in VID_EXT:
        return 'video'
    if ext in AUD_EXT:
        return 'audio'
    if ext in M3D_EXT:
        return 'model'
    if ext == 'pdf':
        return 'pdf'
    if ext in FONT_EXT:
        return 'font'
    if ext in OFFICE_EXT:
        return 'office'
    if ext in ARCHIVE_EXT:
        return 'archive'
    if head:
        if head.startswith(b'%PDF'):
            return 'pdf'
        if head[:8] == b'\x89PNG\r\n\x1a\n' or head[:3] == b'\xff\xd8\xff' or head[:6] in (b'GIF87a', b'GIF89a') or head[8:12] == b'WEBP':
            return 'image'
        if head[4:8] == b'ftyp':
            return 'video'
        if head[:4] == b'RIFF' and head[8:12] == b'WAVE' or head[:3] == b'ID3' or head[:4] in (b'fLaC', b'OggS'):
            return 'audio'
        if head[:4] == b'glTF':
            return 'model'
        try:
            head.decode('utf-8')
            if b'\x00' not in head:
                return 'text'
        except UnicodeDecodeError:
            pass
    if text is not None:
        return 'text'
    return 'other'


def decode(raw):
    for enc in ('utf-8-sig', 'utf-16') if raw[:2] in (b'\xff\xfe', b'\xfe\xff') else ('utf-8-sig', 'cp1252'):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode('utf-8', 'replace')


def magic_name(raw, ext):
    sig = [(b'MZ', 'Windows program'), (b'PK\x03\x04', 'zip archive'), (b'\x7fELF', 'Linux program'), (b'Rar!', 'RAR archive'),
           (b'7z\xbc\xaf', '7-Zip archive'), (b'\x1f\x8b', 'gzip archive'), (b'SQLite format 3', 'SQLite database'), (b'8BPS', 'Photoshop file'),
           (b'BLENDER', 'Blender file'), (b'%!PS', 'PostScript'), (b'OTTO', 'OpenType font'), (b'wOF2', 'web font')]
    for s, n in sig:
        if raw.startswith(s):
            return n
    return (ext.upper() + ' file') if ext else 'file'


def office_text(src, ext):
    with zipfile.ZipFile(src) as z:
        names = z.namelist()
        if ext == 'docx':
            parts = ['word/document.xml']
        elif ext == 'pptx':
            parts = sorted((n for n in names if re.match(r'ppt/slides/slide\d+\.xml$', n)), key=lambda n: int(re.findall(r'\d+', n)[-1]))
        elif ext == 'xlsx':
            shared = []
            if 'xl/sharedStrings.xml' in names:
                for si in re.findall(r'<si>(.*?)</si>', z.read('xl/sharedStrings.xml').decode('utf-8', 'replace'), re.S):
                    shared.append(unxml(''.join(re.findall(r'<t[^>]*>(.*?)</t>', si, re.S))))
            out = []
            sheets = sorted((n for n in names if re.match(r'xl/worksheets/sheet\d+\.xml$', n)), key=lambda n: int(re.findall(r'\d+', n)[-1]))
            for sh in sheets[:4]:
                out.append('# ' + sh.split('/')[-1][:-4])
                x = z.read(sh).decode('utf-8', 'replace')
                for row in re.findall(r'<row[^>]*>(.*?)</row>', x, re.S)[:500]:
                    cells = []
                    for attrs, body in re.findall(r'<c([^>]*)>(.*?)</c>', row, re.S):
                        v = re.search(r'<v>(.*?)</v>', body, re.S) or re.search(r'<t[^>]*>(.*?)</t>', body, re.S)
                        val = v.group(1) if v else ''
                        if 't="s"' in attrs and val.isdigit() and int(val) < len(shared):
                            val = shared[int(val)]
                        cells.append(unxml(val))
                    out.append('\t'.join(cells))
            return '\n'.join(out)
        else:
            parts = ['content.xml']
        out = []
        for p in parts:
            if p in names:
                x = z.read(p).decode('utf-8', 'replace')
                x = re.sub(r'</(?:w:p|a:p|text:p|text:h)>', '\n', x)
                out.append(unxml(re.sub(r'<[^>]+>', '', x)))
        return '\n\n'.join(out)


def unxml(s):
    return s.replace('&lt;', '<').replace('&gt;', '>').replace('&quot;', '"').replace('&apos;', "'").replace('&amp;', '&')


def waveform_png(x, W=1200, H=200):
    import numpy as np
    from PIL import Image, ImageDraw
    n = len(x)
    cols = np.array_split(np.abs(x[: n - n % W] if n >= W else np.pad(x, (0, W - n))), W)
    peak = np.array([c.max() if len(c) else 0 for c in cols]); rms = np.array([math.sqrt(float((c ** 2).mean())) if len(c) else 0 for c in cols])
    top = max(peak.max(), 1e-6)
    im = Image.new('RGBA', (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    mid = H / 2
    for i in range(W):
        a = peak[i] / top * (mid - 4); r = rms[i] / top * (mid - 4)
        d.line([(i, mid - a), (i, mid + a)], fill=(150, 205, 95, 120))
        d.line([(i, mid - r), (i, mid + r)], fill=(190, 235, 140, 255))
    b = io.BytesIO(); im.save(b, 'WEBP', quality=88); return b.getvalue()


def spectrogram_webp(x, sr, W=1200, H=300):
    import numpy as np
    from PIL import Image
    n = 2048
    if len(x) < n:
        x = np.pad(x, (0, n - len(x)))
    hop = max(1, (len(x) - n) // W)
    win = np.hanning(n).astype(np.float32)
    idx = np.arange(W) * hop
    frames = np.stack([x[i:i + n] for i in idx]) * win
    S = np.abs(np.fft.rfft(frames, axis=1)).T[: n // 2]
    # log frequency axis, which reads like a musician's ear
    f = np.geomspace(1, n // 2 - 1, H).astype(int)
    S = np.log1p(S[f] * 20)[::-1]
    S = (S - S.min()) / (np.ptp(S) + 1e-9)
    col = np.stack([S ** 1.7 * 245, S ** 1.05 * 235, 40 + S ** .6 * 120], -1)
    b = io.BytesIO(); Image.fromarray(np.clip(col, 0, 255).astype('uint8')).save(b, 'WEBP', quality=84); return b.getvalue()


# ---------------------------------------------------------------------- 3d
def mesh_triangles(raw, ext):
    import numpy as np
    if ext in ('glb', 'gltf'):
        if raw[:4] == b'glTF':
            jl = struct.unpack('<I', raw[12:16])[0]
            j = json.loads(raw[20:20 + jl]); binc = raw[20 + jl + 8:]
            bufs = [binc]
        else:
            j = json.loads(raw.decode('utf-8-sig'))
            bufs = [base64.b64decode(b['uri'].split(',', 1)[1]) for b in j.get('buffers', [])]
        out = []
        types = {5120: 'i1', 5121: 'u1', 5122: 'i2', 5123: 'u2', 5125: 'u4', 5126: 'f4'}
        width = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4, 'MAT4': 16}

        def acc(i):
            a = j['accessors'][i]; bv = j['bufferViews'][a['bufferView']]
            buf = bufs[bv.get('buffer', 0)]
            dt = np.dtype(types[a['componentType']]).newbyteorder('<'); w = width[a['type']]
            off = bv.get('byteOffset', 0) + a.get('byteOffset', 0); stride = bv.get('byteStride')
            if stride and stride != dt.itemsize * w:
                arr = np.ndarray((a['count'], w), dt, buf, off, (stride, dt.itemsize))
            else:
                arr = np.frombuffer(buf, dt, a['count'] * w, off).reshape(-1, w)
            return np.array(arr)
        for m in j.get('meshes', []):
            for p in m.get('primitives', []):
                if p.get('mode', 4) != 4 or 'POSITION' not in p.get('attributes', {}):
                    continue
                v = acc(p['attributes']['POSITION']).astype(np.float32)
                ix = acc(p['indices']).reshape(-1).astype(np.int64) if 'indices' in p else np.arange(len(v))
                out.append(v[ix[: len(ix) - len(ix) % 3]].reshape(-1, 3, 3))
        return np.concatenate(out) if out else np.zeros((0, 3, 3), np.float32)
    if ext == 'stl':
        if len(raw) >= 84 and 84 + 50 * struct.unpack('<I', raw[80:84])[0] == len(raw):
            n = struct.unpack('<I', raw[80:84])[0]
            a = np.frombuffer(raw, np.dtype([('n', '<f4', 3), ('v', '<f4', (3, 3)), ('x', '<u2')]), n, 84)
            return a['v'].astype(np.float32)
        vs = [tuple(map(float, m)) for m in re.findall(r'vertex\s+(\S+)\s+(\S+)\s+(\S+)', raw.decode('utf-8', 'replace'))]
        return np.array(vs[: len(vs) - len(vs) % 3], np.float32).reshape(-1, 3, 3)
    if ext == 'obj':
        V, T = [], []
        for line in raw.decode('utf-8', 'replace').splitlines():
            if line.startswith('v '):
                V.append([float(x) for x in line.split()[1:4]])
            elif line.startswith('f '):
                ids = [int(t.split('/')[0]) for t in line.split()[1:]]
                ids = [i - 1 if i > 0 else len(V) + i for i in ids]
                for k in range(1, len(ids) - 1):
                    T.append((ids[0], ids[k], ids[k + 1]))
        V = np.array(V, np.float32)
        return V[np.array(T, np.int64)] if T and len(V) else np.zeros((0, 3, 3), np.float32)
    return np.zeros((0, 3, 3), np.float32)


def render_mesh(tris, size=480, webp=False):
    """A small software renderer for thumbnails: soft studio light, depth-sorted faces, drawn at 2x and scaled down."""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFilter
    t = tris.astype(np.float64)
    if len(t) > 60000:
        t = t[np.linspace(0, len(t) - 1, 60000).astype(int)]
    lo, hi = t.reshape(-1, 3).min(0), t.reshape(-1, 3).max(0)
    c = (lo + hi) / 2; r = max(np.linalg.norm(hi - lo) / 2, 1e-9)
    t = (t - c) / r
    # if the model is tallest along z (as many CAD and print files are), stand it up
    ext = hi - lo
    if ext[2] > ext[1] * 1.3:
        t = t[..., [0, 2, 1]] * np.array([1, 1, -1])
    yaw, pitch = math.radians(-35), math.radians(22)
    Ry = np.array([[math.cos(yaw), 0, math.sin(yaw)], [0, 1, 0], [-math.sin(yaw), 0, math.cos(yaw)]])
    Rx = np.array([[1, 0, 0], [0, math.cos(pitch), -math.sin(pitch)], [0, math.sin(pitch), math.cos(pitch)]])
    t = t @ (Rx @ Ry).T
    n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]); ln = np.linalg.norm(n, axis=1, keepdims=True); n = n / np.where(ln == 0, 1, ln)
    n = np.where(n[:, 2:3] < 0, -n, n)            # light both sides, as models often have mixed winding
    key = np.array([-.45, .65, .62]); key /= np.linalg.norm(key)
    rim = np.array([.7, .2, -.68]); rim /= np.linalg.norm(rim)
    lam = np.clip(n @ key, 0, 1) * .78 + .22 + np.clip(n @ rim, 0, 1) * .18
    base = np.array([214, 228, 205]); shade = np.array([56, 78, 66])
    col = shade + (base - shade) * lam[:, None]
    depth = t[:, :, 2].mean(1)
    order = np.argsort(depth)
    S = size * 2
    im = Image.new('RGBA', (S, S), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    sc = S * .40
    xy = np.stack([S / 2 + t[..., 0] * sc, S / 2 - t[..., 1] * sc], -1)
    for i in order:
        cc = tuple(int(x) for x in col[i])
        d.polygon([tuple(p) for p in xy[i]], fill=cc + (255,), outline=cc + (255,))
    shadow = Image.new('RGBA', (S, S), (0, 0, 0, 0)); sd = ImageDraw.Draw(shadow)
    sd.ellipse([S * .22, S * .86, S * .78, S * .93], fill=(0, 0, 0, 70))
    shadow = shadow.filter(ImageFilter.GaussianBlur(S // 40))
    out = Image.alpha_composite(shadow, im).resize((size, size), Image.Resampling.LANCZOS)
    b = io.BytesIO(); out.save(b, 'WEBP' if webp else 'PNG', quality=86); return b.getvalue()
