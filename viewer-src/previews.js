/* Verdaphi previews: what each version of a file looks like, in the story panel, in Examine and in the Gallery.
   Previews come from the cache the pipeline made beside the map (previews/…): pictures are plain WebP files,
   and anything the page has to read (text, Lottie, 3D) is a small script that hands its data to window.__vpv,
   because a page opened from disk may not fetch files. Nothing here loads until it is on screen. */
import lottie from 'lottie-web/build/player/lottie_light.js';
import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { OBJLoader } from 'three/examples/jsm/loaders/OBJLoader.js';
import { STLLoader } from 'three/examples/jsm/loaders/STLLoader.js';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';

export function initPreviews(X) {
  const { D, esc, files, commColor, reduceMotion, narrow, canHover } = X;
  const P = D.previews || {};
  const onDisk = location.protocol === 'file:';
  const asset = v => (v && P[v.h]) || { kind: 'other', missing: true };
  const pvOf = f => f.pv || [];
  const hasPv = f => pvOf(f).length > 0;
  const anyPv = files.some(hasPv);   // a map made without previews shows no preview section at all

  /* ---------------------------------------------------------------- loading data scripts, a few at a time */
  const waiting = new Map(), cache = new Map(), queue = [];
  let running = 0;
  window.__vpv = (key, data) => { const s = document.currentScript, r = s && waiting.get(s); if (r) { waiting.delete(s); r(data); } };
  const pump = () => {
    while (running < 4 && queue.length) {
      const job = queue.shift(); running++;
      job().finally(() => { running--; pump(); });
    }
  };
  function loadData(url) {
    if (cache.has(url)) { const c = cache.get(url); cache.delete(url); cache.set(url, c); return c; }
    const p = new Promise((res, rej) => {
      queue.push(() => new Promise(done => {
        const s = document.createElement('script');
        s.async = true; s.src = url;
        waiting.set(s, d => res(d));
        const end = ok => { if (waiting.has(s)) { waiting.delete(s); rej(new Error(ok ? 'empty' : 'not found')); } s.remove(); done(); };
        s.onload = () => end(true); s.onerror = () => end(false);
        document.head.appendChild(s);
      }));
      pump();
    });
    p.catch(() => cache.delete(url));
    cache.set(url, p);
    while (cache.size > 40) cache.delete(cache.keys().next().value);
    return p;
  }

  /* ---------------------------------------------------------------- words and small helpers */
  const KINDS = {
    image: ['Images', 'Picture'], svg: ['Images', 'Drawing'], video: ['Video', 'Video'], lottie: ['Motion', 'Lottie animation'], audio: ['Audio', 'Audio'],
    model: ['3D', '3D model'], pdf: ['Documents', 'PDF'], office: ['Documents', 'Document'], text: ['Code and text', 'Text'], font: ['Other', 'Font'],
    archive: ['Other', 'Archive'], other: ['Other', 'File'],
  };
  const SHELVES = ['Images', 'Video', 'Motion', 'Audio', '3D', 'Documents', 'Code and text', 'Other'];
  const FROM = { transcript: 'Rebuilt from the transcript', backup: 'Backup copy', history: 'Saved by Claude Code before an edit', disk: 'On disk now', 'backup-missing': 'In the backup log' };
  const ICON = {
    Images: '<path d="M2.5 3.5h11v9h-11z" fill="none" stroke="currentColor" stroke-width="1.3" rx="1.5"/><path d="M3.5 11.5l3-3.2 2.2 2.2 1.6-1.4 2.2 2.4" fill="none" stroke="currentColor" stroke-width="1.2" stroke-linejoin="round"/><circle cx="10.7" cy="6" r="1.1" fill="currentColor"/>',
    Video: '<rect x="2" y="3.5" width="12" height="9" rx="2" fill="none" stroke="currentColor" stroke-width="1.3"/><path d="M6.8 6v4l3.4-2z" fill="currentColor"/>',
    Motion: '<circle cx="8" cy="8" r="5.3" fill="none" stroke="currentColor" stroke-width="1.3" stroke-dasharray="2.2 1.6"/><circle cx="8" cy="8" r="1.8" fill="currentColor"/>',
    Audio: '<path d="M2.5 8h1.2M5 5.5v5M7.3 3.5v9M9.6 6v4M11.9 4.5v7M14 8h-.4" stroke="currentColor" stroke-width="1.3" stroke-linecap="round"/>',
    '3D': '<path d="M8 2.3l5 2.8v5.8l-5 2.8-5-2.8V5.1z M3 5.1l5 2.8 5-2.8 M8 7.9v5.8" fill="none" stroke="currentColor" stroke-width="1.2" stroke-linejoin="round"/>',
    Documents: '<path d="M4 2.5h5.5L12.5 5.5v8H4z M9.3 2.6v3.1h3.1 M6 8.5h4.5M6 10.7h4.5" fill="none" stroke="currentColor" stroke-width="1.2" stroke-linejoin="round"/>',
    'Code and text': '<path d="M5.7 4.5L2.5 8l3.2 3.5M10.3 4.5L13.5 8l-3.2 3.5" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round"/>',
    Other: '<circle cx="4.5" cy="8" r="1.2" fill="currentColor"/><circle cx="8" cy="8" r="1.2" fill="currentColor"/><circle cx="11.5" cy="8" r="1.2" fill="currentColor"/>',
    None: '<circle cx="8" cy="8" r="5.3" fill="none" stroke="currentColor" stroke-width="1.3"/><path d="M4.4 11.6l7.2-7.2" stroke="currentColor" stroke-width="1.3"/>',
  };
  const icon = (shelf, s = 14) => `<svg width="${s}" height="${s}" viewBox="0 0 16 16" aria-hidden="true">${ICON[shelf] || ICON.Other}</svg>`;
  const shelfOf = a => (KINDS[a.kind] || KINDS.other)[0];
  const kindName = a => (KINDS[a.kind] || KINDS.other)[1];
  const bytes = n => n == null ? '' : n < 1024 ? `${n} bytes` : n < 1048576 ? `${(n / 1024).toFixed(n < 10240 ? 1 : 0)} KB` : `${(n / 1048576).toFixed(1)} MB`;
  const dur = s => { if (!s && s !== 0) return ''; s = Math.round(s); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`; };
  const shortT = t => String(t || '').replace(/^(\d+:\d\d):\d\d/, '$1');
  const metaLine = a => {
    const m = a.m || {}, out = [kindName(a)];
    if (m.w && m.h) out.push(`${m.w} × ${m.h}`);
    if (m.dur) out.push(dur(m.dur));
    if (m.pages) out.push(`${m.pages} page${m.pages === 1 ? '' : 's'}`);
    if (m.lines != null && (a.kind === 'text' || a.kind === 'office')) out.push(`${m.lines.toLocaleString('en-US')} line${m.lines === 1 ? '' : 's'}`);
    if (m.tris) out.push(`${m.tris.toLocaleString('en-US')} triangles`);
    if (m.frames && a.kind === 'lottie') out.push(`${m.frames} frames`);
    if (m.bytes != null) out.push(bytes(m.bytes));
    return out.join(' · ');
  };
  const vLabel = (f, j) => { const v = pvOf(f)[j], e = f.ev[v.ei]; return { n: `Version ${j + 1} of ${pvOf(f).length}`, step: `Step ${v.ei + 1}`, when: e ? `${e.d} · ${shortT(e.t)}` : '', from: v.after ? 'On disk now, changed after its last recorded step' : (FROM[v.from] || v.from) + (v.now && v.from !== 'disk' ? ', same as on disk now' : '') }; };
  function versionAt(f, i) { let k = -1; pvOf(f).forEach((v, j) => { if (v.ei <= i || (v.also || []).includes(i)) k = Math.max(k, j); }); return k; }
  const mediaSrc = (v, a) => [onDisk && v.url ? v.url : null, a.a?.orig, a.a?.proxy, a.a?.clip].filter(Boolean);
  const whyNone = f => {
    const ks = f.ev.map(e => e.k);
    if (f.state === 'gone') return 'It was deleted, and no copy of it was kept, so there is nothing left to show.';
    if (ks.every(k => k === 'run' || k === 'read' || k === 'mention')) return 'Claude only ran or read this file, so its contents never went into a transcript, and no copy of it was kept.';
    return 'No version of this file was kept that can be shown here, and it is not on disk now.';
  };
  let soundNow = null;
  const solo = el => { if (soundNow && soundNow !== el) { try { soundNow.pause(); } catch (_) { /* gone already */ } } soundNow = el; };

  /* ---------------------------------------------------------------- text tools */
  const LANG = n => { const e = (n.split('.').pop() || '').toLowerCase(); return { py: 'hash', sh: 'hash', bash: 'hash', ps1: 'hash', r: 'hash', yaml: 'hash', yml: 'hash', toml: 'hash', rb: 'hash', pl: 'hash', md: 'md', markdown: 'md', csv: 'csv', tsv: 'tsv', json: 'json', html: 'html', htm: 'html', srt: 'plain', vtt: 'plain', txt: 'plain', log: 'plain' }[e] || 'slash'; };
  const KW = /\b(?:import|from|export|default|const|let|var|function|return|if|else|elif|for|while|in|of|def|class|new|async|await|try|catch|except|finally|with|as|yield|lambda|pass|break|continue|switch|case|void|float|int|vec2|vec3|vec4|uniform|precision|highp|mediump|true|false|null|None|True|False|this|self|static|public|private|struct|fn|use|mut|impl|param|foreach|function)\b/;
  function highlight(line, lang) {
    if (lang === 'plain' || lang === 'md' || lang === 'csv' || lang === 'tsv') return esc(line);
    const rx = lang === 'hash' ? /(#.*$)|("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')|(\b\d+(?:\.\d+)?\b)|([A-Za-z_]\w*)/g
      : /(\/\/.*$|\/\*.*?\*\/|<!--.*?-->)|("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`[^`]*`)|(\b\d+(?:\.\d+)?\b)|([A-Za-z_][\w-]*)/g;
    let out = '', last = 0, m;
    while ((m = rx.exec(line))) {
      out += esc(line.slice(last, m.index));
      if (m[1]) out += `<i class="c">${esc(m[1])}</i>`;
      else if (m[2]) out += `<i class="s">${esc(m[2])}</i>`;
      else if (m[3]) out += `<i class="n">${esc(m[3])}</i>`;
      else out += KW.test(m[4]) && m[4].length > 1 ? `<i class="k">${esc(m[4])}</i>` : esc(m[4]);
      last = rx.lastIndex;
    }
    return out + esc(line.slice(last));
  }
  function inlineMd(s) {
    return esc(s).replace(/`([^`]+)`/g, '<code>$1</code>').replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>').replace(/(^|[^*])\*([^*]+)\*/g, '$1<em>$2</em>').replace(/\[([^\]]+)\]\([^)]+\)/g, '<u>$1</u>');
  }
  function markdown(t) {
    const L = t.split(/\r?\n/), out = []; let i = 0;
    while (i < L.length) {
      const l = L[i];
      if (/^```/.test(l)) { const b = []; i++; while (i < L.length && !/^```/.test(L[i])) b.push(L[i++]); i++; out.push(`<pre>${esc(b.join('\n'))}</pre>`); continue; }
      const h = /^(#{1,6})\s+(.*)/.exec(l); if (h) { out.push(`<h${Math.min(6, h[1].length + 1)}>${inlineMd(h[2])}</h${Math.min(6, h[1].length + 1)}>`); i++; continue; }
      if (/^\s*\|.*\|\s*$/.test(l)) { const rows = []; while (i < L.length && /^\s*\|.*\|\s*$/.test(L[i])) rows.push(L[i++]); const cells = r => r.trim().replace(/^\||\|$/g, '').split('|').map(c => c.trim()); const body = rows.filter(r => !/^\s*\|[\s:|-]+\|\s*$/.test(r)); out.push(`<table>${body.map((r, k) => `<tr>${cells(r).map(c => k ? `<td>${inlineMd(c)}</td>` : `<th>${inlineMd(c)}</th>`).join('')}</tr>`).join('')}</table>`); continue; }
      if (/^\s*([-*+]|\d+\.)\s+/.test(l)) { const ord = /^\s*\d+\./.test(l), items = []; while (i < L.length && /^\s*([-*+]|\d+\.)\s+/.test(L[i])) items.push(L[i++].replace(/^\s*([-*+]|\d+\.)\s+/, '')); out.push(`<${ord ? 'ol' : 'ul'}>${items.map(x => `<li>${inlineMd(x)}</li>`).join('')}</${ord ? 'ol' : 'ul'}>`); continue; }
      if (!l.trim()) { i++; continue; }
      const p = []; while (i < L.length && L[i].trim() && !/^(#{1,6}\s|```|\s*([-*+]|\d+\.)\s|\s*\|)/.test(L[i])) p.push(L[i++]);
      out.push(`<p>${inlineMd(p.join(' '))}</p>`);
    }
    return `<div class="md">${out.join('')}</div>`;
  }
  function csvTable(t, sep) {
    const rows = []; let row = [], cell = '', q = false;
    for (let i = 0; i < t.length && rows.length < 501; i++) {
      const c = t[i];
      if (q) { if (c === '"' && t[i + 1] === '"') { cell += '"'; i++; } else if (c === '"') q = false; else cell += c; }
      else if (c === '"') q = true; else if (c === sep) { row.push(cell); cell = ''; } else if (c === '\n') { row.push(cell.replace(/\r$/, '')); rows.push(row); row = []; cell = ''; } else cell += c;
    }
    if (cell || row.length) { row.push(cell); rows.push(row); }
    return `<div class="tbl"><table>${rows.map((r, k) => `<tr>${r.map(c => k ? `<td>${esc(c)}</td>` : `<th>${esc(c)}</th>`).join('')}</tr>`).join('')}</table></div>`;
  }
  // a page's own markup, with its scripts, event handlers and links to other files taken out, so nothing runs or loads
  function quietPage(t) {
    try {
      const doc = new DOMParser().parseFromString(t, 'text/html');
      doc.querySelectorAll('script,iframe,frame,object,embed,base,meta[http-equiv],link:not([rel~="stylesheet"]),link[href]').forEach(el => el.remove());
      doc.querySelectorAll('*').forEach(el => {
        [...el.attributes].forEach(at => {
          const n = at.name.toLowerCase(), v = at.value.trim().toLowerCase();
          if (n.startsWith('on') || n === 'srcset' || n === 'formaction' || n === 'action' || n === 'ping' || ((n === 'src' || n === 'href' || n === 'poster' || n === 'data' || n === 'xlink:href') && !v.startsWith('data:') && !v.startsWith('#'))) el.removeAttribute(at.name);
        });
        if (el.style && /url\(/i.test(el.getAttribute('style') || '')) el.setAttribute('style', el.getAttribute('style').replace(/url\([^)]*\)/gi, 'none'));
      });
      doc.querySelectorAll('style').forEach(st => { st.textContent = st.textContent.replace(/@import[^;]*;/gi, '').replace(/url\((?!\s*['"]?data:)[^)]*\)/gi, 'none'); });
      return '<!doctype html>' + doc.documentElement.outerHTML;
    } catch (_) { return ''; }
  }
  // a line diff (Myers), with a plain fallback for very long or very different texts
  function diffLines(a, b) {
    const A = a.split('\n'), B = b.split('\n');
    let s = 0; while (s < A.length && s < B.length && A[s] === B[s]) s++;
    let e = 0; while (e < A.length - s && e < B.length - s && A[A.length - 1 - e] === B[B.length - 1 - e]) e++;
    const a1 = A.slice(s, A.length - e), b1 = B.slice(s, B.length - e), N = a1.length, M = b1.length, MAX = N + M;
    let mid = null;
    if (MAX && MAX < 12000) {
      const V = new Map([[1, 0]]), trace = [];
      outer: for (let d = 0; d <= Math.min(MAX, 1500); d++) {
        trace.push(new Map(V));
        for (let k = -d; k <= d; k += 2) {
          let x = k === -d || (k !== d && (V.get(k - 1) ?? -1) < (V.get(k + 1) ?? -1)) ? (V.get(k + 1) ?? 0) : (V.get(k - 1) ?? 0) + 1;
          let y = x - k;
          while (x < N && y < M && a1[x] === b1[y]) { x++; y++; }
          V.set(k, x);
          if (x >= N && y >= M) { trace.push(new Map(V)); mid = []; let cx = N, cy = M;
            for (let dd = trace.length - 2; dd >= 0 && (cx > 0 || cy > 0); dd--) {
              const v = trace[dd], kk = cx - cy, down = kk === -dd || (kk !== dd && (v.get(kk - 1) ?? -1) < (v.get(kk + 1) ?? -1)), pk = down ? kk + 1 : kk - 1, px = v.get(pk) ?? 0, py = px - pk;
              while (cx > px && cy > py) { mid.push([' ', a1[cx - 1]]); cx--; cy--; }
              if (dd > 0) { if (down) mid.push(['+', b1[cy - 1]]), cy--; else mid.push(['-', a1[cx - 1]]), cx--; }
            }
            while (cx > 0 && cy > 0) { mid.push([' ', a1[cx - 1]]); cx--; cy--; }
            mid.reverse(); break outer; }
        }
      }
    }
    if (!mid) mid = [...a1.map(l => ['-', l]), ...b1.map(l => ['+', l])];
    return [...A.slice(0, s).map(l => [' ', l]), ...mid, ...A.slice(A.length - e).map(l => [' ', l])];
  }
  function diffView(rows) {
    const add = rows.filter(r => r[0] === '+').length, del = rows.filter(r => r[0] === '-').length;
    // keep three lines of context around each change, fold the rest
    const keep = rows.map(() => false); rows.forEach((r, i) => { if (r[0] !== ' ') for (let k = Math.max(0, i - 3); k <= Math.min(rows.length - 1, i + 3); k++) keep[k] = true; });
    let html = '', fold = 0, na = 0, nb = 0;
    rows.forEach((r, i) => {
      if (r[0] !== '+') na++; if (r[0] !== '-') nb++;
      if (!keep[i]) { fold++; return; }
      if (fold) { html += `<span class="fold">${fold} unchanged line${fold === 1 ? '' : 's'}</span>`; fold = 0; }
      html += `<span class="${r[0] === '+' ? 'add' : r[0] === '-' ? 'del' : 'ctx'}"><em>${r[0] === '+' ? '' : na}</em><em>${r[0] === '-' ? '' : nb}</em>${esc(r[1]) || ' '}</span>`;
    });
    if (fold) html += `<span class="fold">${fold} unchanged line${fold === 1 ? '' : 's'}</span>`;
    return { html: `<pre class="pv-diff">${html || '<span class="fold">The two versions are the same.</span>'}</pre>`, add, del };
  }

  /* ---------------------------------------------------------------- renderers: one view of one version */
  // kind views share one shape: { el, destroy(), play?(on) }
  function imgEl(src, cls, alt, colour) {
    const im = new Image(); im.decoding = 'async'; im.alt = alt || ''; im.className = cls || ''; im.draggable = false;
    if (colour) im.style.background = colour;
    im.addEventListener('load', () => im.classList.add('ok')); im.addEventListener('error', () => im.classList.add('bad'));
    im.src = src; return im;
  }
  function note(text, shelf = 'None') { const d = document.createElement('div'); d.className = 'pv-note'; d.innerHTML = `${icon(shelf, 22)}<p>${esc(text)}</p>`; return d; }
  function headText(a, lang) {
    const m = a.m || {}, pre = document.createElement('pre'); pre.className = 'pv-head' + (m.hex ? ' hex' : '');
    pre.innerHTML = (m.head || []).map(l => highlight(l, m.hex ? 'plain' : lang)).join('\n') || '<span class="pv-muted">(empty)</span>';
    return pre;
  }
  function view(f, j, mode, opts = {}) {
    const v = pvOf(f)[j], a = asset(v), m = a.m || {}, A = a.a || {}, wrap = document.createElement('div');
    wrap.className = `pv-view k-${a.kind}`; const cleanup = [];
    const out = { el: wrap, kind: a.kind, destroy() { cleanup.forEach(fn => { try { fn(); } catch (_) { /* already gone */ } }); wrap.remove(); } };
    if (a.pending) { wrap.append(note('This preview is still being made. It will be ready after the next backup run.', shelfOf(a))); return out; }
    if (a.missing) { wrap.append(note(v.from === 'backup-missing' ? 'The backup log lists this copy, but it is no longer in the backup folder.' : 'This version is not on disk any more.', shelfOf(a))); return out; }
    if (m.error && !A.thumb && !A.text && !A.view) { wrap.append(note('This version could not be previewed: ' + m.error, shelfOf(a))); return out; }
    const big = mode === 'exam';
    switch (a.kind) {
      case 'image': case 'svg': case 'font': {
        const src = big ? (A.anim || A.view || A.thumb) : (A.anim || ((innerWidth < 900 && !big) ? A.thumb : A.view) || A.thumb);
        if (!src) { wrap.append(note(m.note || 'No picture could be made of this file.', 'Images')); break; }
        const im = imgEl(src, 'pv-img', f.name, m.colour); if (m.alpha || a.kind === 'svg') wrap.classList.add('alpha');
        wrap.append(im); out.img = im; break;
      }
      case 'pdf': {
        if (!A.pages?.length) { wrap.append(note(m.note || 'The pages could not be drawn.', 'Documents')); break; }
        if (!big) { wrap.append(imgEl(A.thumb || A.pages[0], 'pv-img page', f.name)); break; }
        const col = document.createElement('div'); col.className = 'pv-pages';
        A.pages.forEach((p, k) => { const fig = document.createElement('figure'); const im = imgEl(p, 'pv-page', `Page ${k + 1}`); im.loading = 'lazy'; fig.append(im); const c = document.createElement('figcaption'); c.textContent = `Page ${k + 1}${m.pages ? ' of ' + m.pages : ''}`; fig.append(c); col.append(fig); });
        if (m.pages > A.pages.length) col.append(note(`The first ${A.pages.length} pages are shown. Open the original to read all ${m.pages}.`, 'Documents'));
        wrap.append(col); out.pages = col; break;
      }
      case 'video': {
        const srcs = mediaSrc(v, a);
        if (!big) {
          const poster = A.thumb ? imgEl(A.thumb, 'pv-img', f.name) : null;
          if (poster) wrap.append(poster); else if (srcs.length) { const vv = document.createElement('video'); vv.muted = true; vv.preload = 'metadata'; vv.src = srcs[0] + '#t=0.5'; vv.className = 'pv-img'; wrap.append(vv); }
          else { wrap.append(note(m.note || 'No picture of this video could be made.', 'Video')); break; }
          const clipSrc = A.clip || srcs[0]; let vid = null;
          out.play = on => {
            if (on && clipSrc) { if (!vid) { vid = document.createElement('video'); vid.muted = true; vid.loop = true; vid.playsInline = true; vid.className = 'pv-img pv-clip'; vid.src = clipSrc; vid.addEventListener('playing', () => vid.classList.add('ok')); wrap.append(vid); } vid.play().catch(() => {}); wrap.classList.add('playing'); }
            else if (vid) { vid.pause(); wrap.classList.remove('playing'); }
          };
          cleanup.push(() => { if (vid) { vid.pause(); vid.removeAttribute('src'); vid.load(); } });
          const b = document.createElement('span'); b.className = 'pv-badge'; b.innerHTML = `<svg width="9" height="10" viewBox="0 0 9 10"><path d="M1 1v8l7-4z" fill="currentColor"/></svg>${esc(dur(m.dur))}`; wrap.append(b);
          break;
        }
        const vid = document.createElement('video'); vid.controls = true; vid.playsInline = true; vid.preload = 'metadata'; vid.className = 'pv-video'; if (A.thumb) vid.poster = A.thumb;
        let k = 0; const next = () => { if (k < srcs.length) vid.src = srcs[k++]; else { vid.replaceWith(note('This video could not be played here. Its poster is shown instead.', 'Video')); if (A.thumb) wrap.prepend(imgEl(A.thumb, 'pv-img', f.name)); } };
        vid.addEventListener('error', next); vid.addEventListener('play', () => solo(vid)); next();
        wrap.append(vid); cleanup.push(() => { vid.pause(); vid.removeAttribute('src'); vid.load(); }); out.media = vid; break;
      }
      case 'audio': {
        const srcs = mediaSrc(v, a);
        const box = document.createElement('div'); box.className = 'pv-audio' + (big ? ' big' : '');
        box.innerHTML = `${big && A.spec ? `<div class="pv-spec"><img alt="Spectrogram" src="${esc(A.spec)}"><span>Spectrogram, low notes at the bottom</span></div>` : ''}<div class="pv-wave" role="slider" tabindex="0" aria-label="Position in the recording" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0">${A.wave ? `<img alt="" src="${esc(A.wave)}"><div class="pv-wave-done" style="--p:0"><img alt="" src="${esc(A.wave)}"></div>` : '<div class="pv-muted">No waveform could be made of this audio.</div>'}<b class="pv-head-line"></b></div><div class="pv-abar"><button type="button" class="pv-aplay" aria-label="Play"${srcs.length ? '' : ' disabled'}><svg class="tri" width="11" height="12" viewBox="0 0 11 12"><path d="M1.5 1v10l8.5-5z" fill="currentColor"/></svg><svg class="pause" width="10" height="12" viewBox="0 0 10 12"><rect x="1" y="1" width="3" height="10" rx=".8" fill="currentColor"/><rect x="6" y="1" width="3" height="10" rx=".8" fill="currentColor"/></svg></button><span class="pv-atime">0:00 / ${esc(dur(m.dur) || '0:00')}</span><span class="pv-ameta">${esc([m.rate ? (m.rate / 1000).toFixed(1) + ' kHz' : '', m.ch ? (m.ch === 1 ? 'mono' : m.ch === 2 ? 'stereo' : m.ch + ' channels') : ''].filter(Boolean).join(' · '))}</span></div>`;
        wrap.append(box);
        const au = new Audio(); au.preload = 'none'; let k = 0;
        const nextSrc = () => { if (k < srcs.length) { au.src = srcs[k++]; return true; } return false; };
        au.addEventListener('error', () => { if (nextSrc()) au.play().catch(() => {}); else { box.querySelector('.pv-aplay').disabled = true; box.querySelector('.pv-atime').textContent = 'Could not be played here'; } });
        nextSrc();
        const btn = box.querySelector('.pv-aplay'), done = box.querySelector('.pv-wave-done'), line = box.querySelector('.pv-head-line'), wv = box.querySelector('.pv-wave'), tm = box.querySelector('.pv-atime');
        const total = () => (Number.isFinite(au.duration) && au.duration) || m.dur || 0;
        const paint = () => { const p = total() ? au.currentTime / total() : 0; if (done) done.style.setProperty('--p', p); line.style.left = (p * 100) + '%'; wv.setAttribute('aria-valuenow', Math.round(p * 100)); tm.textContent = `${dur(au.currentTime)} / ${dur(total())}`; };
        au.addEventListener('timeupdate', paint); au.addEventListener('play', () => { solo(au); btn.classList.add('on'); btn.setAttribute('aria-label', 'Pause'); }); au.addEventListener('pause', () => { btn.classList.remove('on'); btn.setAttribute('aria-label', 'Play'); });
        au.addEventListener('ended', () => { au.currentTime = 0; paint(); });
        btn.addEventListener('click', e => { e.stopPropagation(); au.paused ? au.play().catch(() => {}) : au.pause(); });
        const seek = ev => { const r = wv.getBoundingClientRect(); const p = Math.max(0, Math.min(1, (ev.clientX - r.left) / r.width)); if (total()) { au.currentTime = p * total(); paint(); } };
        let dragging = false;
        wv.addEventListener('pointerdown', ev => { ev.stopPropagation(); dragging = true; try { wv.setPointerCapture(ev.pointerId); } catch (_) { /* fine */ } seek(ev); });
        wv.addEventListener('pointermove', ev => { if (dragging) seek(ev); });
        wv.addEventListener('pointerup', () => { dragging = false; }); wv.addEventListener('click', e => e.stopPropagation());
        wv.addEventListener('keydown', ev => { if (ev.key === 'ArrowRight' || ev.key === 'ArrowLeft') { ev.preventDefault(); ev.stopPropagation(); au.currentTime = Math.max(0, Math.min(total(), au.currentTime + (ev.key === 'ArrowRight' ? 5 : -5))); paint(); } });
        cleanup.push(() => { au.pause(); au.removeAttribute('src'); });
        out.media = au; break;
      }
      case 'lottie': {
        const box = document.createElement('div'); box.className = 'pv-lottie'; wrap.append(box); wrap.classList.add('alpha');
        if (!A.lottie) { wrap.append(note(m.note || 'This animation is too large to show here.', 'Motion')); break; }
        let anim = null, dead = false, wantPlay = !!opts.autoplay;
        const bar = big ? document.createElement('div') : null;
        loadData(A.lottie).then(data => {
          if (dead) return;
          anim = lottie.loadAnimation({ container: box, renderer: 'svg', loop: true, autoplay: false, animationData: JSON.parse(JSON.stringify(data)), rendererSettings: { preserveAspectRatio: 'xMidYMid meet', progressiveLoad: true } });
          anim.addEventListener('DOMLoaded', () => { if (dead) return; anim.goToAndStop(Math.floor(anim.totalFrames * .55), true); if (wantPlay && !reduceMotion) anim.play(); wrap.classList.add('ok'); if (bar) syncBar(); });
          if (bar) anim.addEventListener('enterFrame', () => syncBar());
        }).catch(() => { if (!dead) wrap.append(note('This animation could not be opened.', 'Motion')); });
        const syncBar = () => { if (!bar || !anim) return; const r = bar.querySelector('input'); if (document.activeElement !== r) r.value = Math.round(anim.currentFrame); r.max = Math.max(1, Math.floor(anim.totalFrames) - 1); bar.querySelector('.pv-lplay').classList.toggle('on', !anim.isPaused); bar.querySelector('.pv-lf').textContent = `Frame ${Math.round(anim.currentFrame) + 1} of ${Math.floor(anim.totalFrames)}`; };
        if (bar) {
          bar.className = 'pv-lbar';
          bar.innerHTML = `<button type="button" class="pv-lplay" aria-label="Play or pause"><svg class="tri" width="11" height="12" viewBox="0 0 11 12"><path d="M1.5 1v10l8.5-5z" fill="currentColor"/></svg><svg class="pause" width="10" height="12" viewBox="0 0 10 12"><rect x="1" y="1" width="3" height="10" rx=".8" fill="currentColor"/><rect x="6" y="1" width="3" height="10" rx=".8" fill="currentColor"/></svg></button><input type="range" min="0" max="1" value="0" aria-label="Frame"><span class="pv-lf"></span>`;
          bar.querySelector('.pv-lplay').addEventListener('click', () => { if (!anim) return; anim.isPaused ? anim.play() : anim.pause(); syncBar(); });
          bar.querySelector('input').addEventListener('input', ev => { if (!anim) return; anim.goToAndStop(+ev.target.value, true); syncBar(); });
          wrap.append(bar); wantPlay = !reduceMotion;
        }
        out.play = on => { wantPlay = on; if (!anim) return; if (on && !reduceMotion) anim.play(); else anim.pause(); };
        cleanup.push(() => { dead = true; if (anim) anim.destroy(); });
        break;
      }
      case 'model': {
        if (!big || !A.model) { if (A.thumb || A.view) wrap.append(imgEl(big ? A.view || A.thumb : A.view || A.thumb, 'pv-img', f.name)); else wrap.append(note(m.note || 'No picture could be made of this model.', '3D')); wrap.classList.add('alpha'); if (big && !A.model) wrap.append(note('This model is too large to turn here.', '3D')); break; }
        const host = document.createElement('div'); host.className = 'pv-3d'; wrap.append(host);
        if (A.view) { const ph = imgEl(A.view, 'pv-img pv-3d-ph', f.name); host.append(ph); }
        const tools = document.createElement('div'); tools.className = 'pv-3d-tools';
        tools.innerHTML = '<button type="button" data-3d="wire" aria-pressed="false">Wireframe</button><button type="button" data-3d="spin" aria-pressed="true">Turn slowly</button><button type="button" data-3d="fit">Fit</button>';
        wrap.append(tools);
        let dead = false, r3 = null;
        loadData(A.model).then(md => { if (!dead) r3 = model3d(host, md, tools); }).catch(() => { if (!dead) wrap.append(note('This model could not be opened.', '3D')); });
        cleanup.push(() => { dead = true; if (r3) r3.destroy(); });
        break;
      }
      case 'text': case 'office': case 'archive': case 'other': {
        const lang = a.kind === 'text' ? LANG(f.name) : 'plain';
        if (!big || !A.text) {
          const pre = headText(a, lang); wrap.append(pre);
          if (big && !A.text) wrap.append(note(a.kind === 'other' ? `${m.type || 'This file'} can't be shown as a picture. Its first bytes are shown above.` : 'Only the first lines were kept for this preview.', shelfOf(a)));
          break;
        }
        const box = document.createElement('div'); box.className = 'pv-text'; box.innerHTML = '<div class="pv-muted pad">Opening…</div>'; wrap.append(box);
        let dead = false;
        loadData(A.text).then(t => {
          if (dead) return;
          const ext = (f.name.split('.').pop() || '').toLowerCase();
          const modes = [['code', 'Source']];
          if (lang === 'md') modes.unshift(['md', 'Formatted']);
          if (lang === 'csv' || lang === 'tsv') modes.unshift(['table', 'Table']);
          if (lang === 'html') modes.unshift(['page', 'Page']);
          if (ext === 'json') { try { const pretty = JSON.stringify(JSON.parse(t), null, 2); if (pretty !== t) { modes.push(['pretty', 'Tidied']); out.pretty = pretty; } } catch (_) { /* not valid JSON: shown as it is */ } }
          const tabs = modes.length > 1 ? `<div class="pv-tabs" role="tablist">${modes.map(([k, l], i) => `<button type="button" role="tab" data-tm="${k}" aria-selected="${i === 0}">${l}</button>`).join('')}</div>` : '';
          box.innerHTML = tabs + '<div class="pv-tbody"></div>' + (m.cut ? '<p class="pv-cut">The first 256 KB are shown.</p>' : '');
          const tb = box.querySelector('.pv-tbody');
          const show = k => {
            box.querySelectorAll('[data-tm]').forEach(b => b.setAttribute('aria-selected', b.dataset.tm === k));
            if (k === 'md') tb.innerHTML = markdown(t);
            else if (k === 'table') tb.innerHTML = csvTable(t, lang === 'tsv' ? '\t' : ',');
            else if (k === 'page') {
              tb.innerHTML = ''; const fr = document.createElement('iframe'); fr.className = 'pv-frame'; fr.setAttribute('sandbox', ''); fr.setAttribute('referrerpolicy', 'no-referrer'); fr.title = 'The page, drawn without running its scripts';
              // nothing from the page may load or run: no scripts, no requests, only its own styles
              fr.srcdoc = `<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data:; font-src data:">` + quietPage(t);
              tb.append(fr); const nt = document.createElement('p'); nt.className = 'pv-cut'; nt.textContent = 'Drawn without its scripts, pictures or other files, so it may look plainer than in a browser.'; tb.append(nt);
            } else {
              const src = k === 'pretty' ? out.pretty : t, lines = src.split('\n');
              const shown = lines.slice(0, 6000);
              tb.innerHTML = `<pre class="pv-code">${shown.map((l, i) => `<span><em>${i + 1}</em>${highlight(l, lang) || ' '}</span>`).join('')}</pre>` + (lines.length > shown.length ? `<p class="pv-cut">${(lines.length - shown.length).toLocaleString('en-US')} more lines in the file.</p>` : '');
            }
          };
          box.querySelectorAll('[data-tm]').forEach(b => b.addEventListener('click', () => show(b.dataset.tm)));
          show(modes[0][0]); out.text = t;
        }).catch(() => { if (!dead) box.innerHTML = '<div class="pv-muted pad">This text could not be opened.</div>'; });
        cleanup.push(() => { dead = true; });
        break;
      }
      default: wrap.append(note('No preview for this kind of file.', 'Other'));
    }
    return out;
  }

  /* ---------------------------------------------------------------- a small 3D stage for Examine */
  function model3d(host, md, tools) {
    const W = () => host.clientWidth || 600, H = () => host.clientHeight || 400;
    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    renderer.setPixelRatio(Math.min(devicePixelRatio, 2)); renderer.setSize(W(), H()); renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.toneMapping = THREE.ACESFilmicToneMapping; renderer.toneMappingExposure = 1.1;
    host.append(renderer.domElement); renderer.domElement.className = 'pv-3d-canvas';
    const scene = new THREE.Scene(), cam = new THREE.PerspectiveCamera(35, W() / H(), .01, 1000);
    scene.add(new THREE.HemisphereLight(0xf4f8ec, 0x1b2c24, 1.6));
    const key = new THREE.DirectionalLight(0xfff6e0, 2.2); key.position.set(-2, 3, 2.5); scene.add(key);
    const rim = new THREE.DirectionalLight(0x9be3d2, 1.1); rim.position.set(3, 1, -3); scene.add(rim);
    const ctl = new OrbitControls(cam, renderer.domElement); ctl.enableDamping = true; ctl.autoRotate = !reduceMotion; ctl.autoRotateSpeed = 1.2;
    const mat = new THREE.MeshStandardMaterial({ color: 0xd6e4cd, roughness: .5, metalness: .08, side: THREE.DoubleSide });
    const bin = () => { const s = atob(md.b64), u = new Uint8Array(s.length); for (let i = 0; i < s.length; i++) u[i] = s.charCodeAt(i); return u.buffer; };
    let root = null, dead = false; const mats = [];
    const fit = () => {
      if (!root) return; const box = new THREE.Box3().setFromObject(root), sph = box.getBoundingSphere(new THREE.Sphere());
      const r = sph.radius || 1, d = r / Math.sin(THREE.MathUtils.degToRad(cam.fov / 2)) * 1.08;
      ctl.target.copy(sph.center); cam.position.copy(sph.center).add(new THREE.Vector3(.55, .35, .76).normalize().multiplyScalar(d)); cam.near = d / 100; cam.far = d * 100; cam.updateProjectionMatrix(); ctl.update();
    };
    const done = obj => {
      if (dead) return; root = obj; scene.add(root);
      root.traverse(o => { if (o.isMesh) { if (!o.material || md.ext !== 'glb' && md.ext !== 'gltf') o.material = mat; [].concat(o.material).forEach(x => mats.push(x)); } });
      fit(); host.classList.add('ok');
      const tri = [...host.querySelectorAll('.pv-3d-ph')]; tri.forEach(x => x.remove());
    };
    const fail = () => { if (!dead) host.append(note('This model could not be drawn.', '3D')); };
    try {
      if (md.ext === 'obj') done(new OBJLoader().parse(md.text));
      else if (md.ext === 'stl') { const g = new STLLoader().parse(bin()); g.computeVertexNormals(); done(new THREE.Mesh(g, mat)); }
      else new GLTFLoader().parse(bin(), '', g => done(g.scene), fail);
    } catch (_) { fail(); }
    let raf = 0;
    const loop = () => { raf = requestAnimationFrame(loop); ctl.update(); renderer.render(scene, cam); };
    loop();
    ctl.addEventListener('start', () => { ctl.autoRotate = false; tools.querySelector('[data-3d="spin"]').setAttribute('aria-pressed', 'false'); });
    const ro = new ResizeObserver(() => { renderer.setSize(W(), H()); cam.aspect = W() / H(); cam.updateProjectionMatrix(); }); ro.observe(host);
    tools.addEventListener('click', e => {
      const b = e.target.closest('[data-3d]'); if (!b) return; const k = b.dataset['3d'];
      if (k === 'fit') fit();
      if (k === 'wire') { const on = b.getAttribute('aria-pressed') !== 'true'; b.setAttribute('aria-pressed', on); mats.forEach(x => { x.wireframe = on; }); }
      if (k === 'spin') { const on = b.getAttribute('aria-pressed') !== 'true'; b.setAttribute('aria-pressed', on); ctl.autoRotate = on; }
    });
    return { destroy() { dead = true; cancelAnimationFrame(raf); ro.disconnect(); ctl.dispose(); if (root) root.traverse(o => { if (o.geometry) o.geometry.dispose(); }); mat.dispose(); renderer.dispose(); renderer.forceContextLoss?.(); renderer.domElement.remove(); } };
  }

  /* ---------------------------------------------------------------- the story panel: a preview that follows the life slider */
  const S = { f: null, j: -2, cur: null, root: null, io: null, visible: false };
  function section(f) {
    const pv = pvOf(f);
    if (!anyPv) return '';
    if (!pv.length) return `<div class="pv-sec"><h3>What it looked like</h3><div class="pv-none">${icon('None', 20)}<p>${esc(whyNone(f))}</p></div></div>`;
    const kinds = new Set(pv.map(v => asset(v).kind));
    return `<div class="pv-sec" data-pv-file="${esc(f.id)}"><h3>What it looked like<span class="pv-count">${pv.length} version${pv.length === 1 ? '' : 's'} kept</span></h3>
      <div class="pv-card"><div class="pv-stage" data-pv-open role="button" tabindex="0" aria-label="Examine this version"></div>
      <div class="pv-foot"><div class="pv-meta"><b class="pv-vn"></b><span class="pv-vw"></span><span class="pv-vf"></span></div>
      <div class="pv-acts"><button type="button" class="mini" data-pv-open>Examine</button>${pv.length > 1 ? '<button type="button" class="mini" data-pv-compare>Compare</button><button type="button" class="mini" data-pv-all>All versions</button>' : ''}</div></div>
      ${pv.length > 1 ? `<div class="pv-strip" role="list">${pv.map((v, j) => { const a = asset(v), t = a.a?.thumb; return `<button type="button" role="listitem" class="pv-chip${t ? '' : ' txt'}${!t && a.a?.lottie ? ' alpha' : ''}" data-pv-v="${j}" title="${esc(vLabel(f, j).n)}, step ${v.ei + 1}">${t ? `<img alt="" loading="lazy" decoding="async" src="${esc(t)}">` : `<span${!t && a.a?.lottie ? ` class="lot" data-lot="${j}"` : ''}>${icon(shelfOf(a), 13)}</span>`}<em>${j + 1}</em></button>`; }).join('')}</div>` : ''}
      </div>${[...kinds].some(k => k === 'video' || k === 'audio') && !onDisk && !pv.some(v => asset(v).a?.orig || asset(v).a?.proxy) ? '<p class="note">Sound and full-length video play when the map is opened from your computer.</p>' : ''}</div>`;
  }
  // Small still frames of a Lottie, for version chips and the film strip (no thumbnail can be made without a browser).
  function mountStills(root, f) {
    const anims = []; let dead = false;
    root?.querySelectorAll('[data-lot]').forEach(box => {
      const a = asset(pvOf(f)[+box.dataset.lot]); if (!a?.a?.lottie) return;
      loadData(a.a.lottie).then(data => {
        if (dead || !box.isConnected) return;
        box.textContent = '';
        const an = lottie.loadAnimation({ container: box, renderer: 'svg', loop: false, autoplay: false, animationData: JSON.parse(JSON.stringify(data)), rendererSettings: { preserveAspectRatio: 'xMidYMid meet' } });
        an.addEventListener('DOMLoaded', () => { if (dead) return; an.goToAndStop(Math.floor(an.totalFrames * .55), true); box.classList.add('ok'); });
        anims.push(an);
      }).catch(() => { /* the icon stays */ });
    });
    return () => { dead = true; anims.forEach(x => { try { x.destroy(); } catch (_) { /* gone */ } }); };
  }
  function bind(f, root) {
    unbind(); if (!hasPv(f)) return;
    S.f = f; S.root = root; S.j = -2; S.stills = mountStills(root.querySelector('.pv-strip'), f);
    const stage = root.querySelector('.pv-stage');
    S.io = new IntersectionObserver(es => { S.visible = es[0].isIntersecting; if (S.cur?.play && !canHover) S.cur.play(S.visible && S.cur.kind === 'lottie'); }, { threshold: .4 });
    if (stage) {
      S.io.observe(stage);
      stage.addEventListener('pointerenter', () => S.cur?.play?.(true)); stage.addEventListener('pointerleave', () => S.cur?.play?.(false));
      stage.addEventListener('keydown', ev => { if ((ev.key === 'Enter' || ev.key === ' ') && ev.target === stage) { ev.preventDefault(); ev.stopPropagation(); openExam(f, Math.max(0, S.j)); } });
    }
  }
  function unbind() { if (S.cur) S.cur.destroy(); S.cur = null; if (S.stills) S.stills(); S.stills = null; if (S.io) S.io.disconnect(); S.io = null; S.f = null; S.root = null; S.j = -2; }
  function onStep(f, i) {
    if (!S.f || S.f !== f || !S.root) return;
    const j = versionAt(f, i), card = S.root.querySelector('.pv-card'); if (!card) return;
    card.classList.toggle('before', j < 0);
    const jj = Math.max(0, j);
    S.root.querySelectorAll('[data-pv-v]').forEach(b => b.classList.toggle('on', +b.dataset.pvV === jj && j >= 0));
    const L = vLabel(f, jj);
    card.querySelector('.pv-vn').textContent = j < 0 ? `Before its first kept version` : L.n;
    card.querySelector('.pv-vw').textContent = j < 0 ? `The first one kept is from step ${pvOf(f)[0].ei + 1}` : `${L.step} · ${L.when}`;
    card.querySelector('.pv-vf').textContent = j < 0 ? '' : L.from;
    const lc = S.root.querySelector('.lr-card'), th = j >= 0 && asset(pvOf(f)[jj]).a?.thumb;
    if (lc) { let im = lc.querySelector('.lr-thumb'); if (th) { if (!im) { im = new Image(); im.className = 'lr-thumb'; im.alt = ''; im.decoding = 'async'; lc.prepend(im); } if (im.getAttribute('src') !== th) im.src = th; } lc.classList.toggle('has-thumb', !!th); }
    if (jj === S.j) return;
    S.j = jj;
    const stage = card.querySelector('.pv-stage'), old = S.cur;
    S.cur = view(f, jj, 'card', { autoplay: !canHover });
    S.cur.el.classList.add('enter'); stage.append(S.cur.el);
    requestAnimationFrame(() => requestAnimationFrame(() => S.cur && S.cur.el.classList.remove('enter')));
    if (old) { old.el.classList.add('leave'); setTimeout(() => old.destroy(), reduceMotion ? 0 : 380); }
    const chip = S.root.querySelector(`[data-pv-v="${jj}"]`); if (chip) { const strip = chip.parentElement, l = chip.offsetLeft - strip.clientWidth / 2 + chip.clientWidth / 2; strip.scrollTo({ left: Math.max(0, l), behavior: reduceMotion ? 'auto' : 'smooth' }); }
  }
  // the frond's dots: steps where a new kept version begins
  const versionSteps = f => new Set(pvOf(f).map(v => v.ei));
  function panelClick(e) {
    if (!S.f) return false;
    const f = S.f;
    if (e.target.closest('[data-pv-open]')) { openExam(f, Math.max(0, S.j)); return true; }
    if (e.target.closest('[data-pv-compare]')) { const j = Math.max(0, S.j); openExam(f, j, { compare: j > 0 ? j - 1 : 1 }); return true; }
    if (e.target.closest('[data-pv-all]')) { openExam(f, Math.max(0, S.j), { grid: true }); return true; }
    const chip = e.target.closest('[data-pv-v]'); if (chip) { X.goStep(pvOf(f)[+chip.dataset.pvV].ei); return true; }
    return false;
  }
  const tooltipThumb = f => { const v = pvOf(f).at(-1), a = v && asset(v), t = a?.a?.thumb; return t ? `<img class="tt-pv" alt="" src="${esc(t)}">` : ''; };

  /* ---------------------------------------------------------------- Examine: one file, all its versions, up close */
  const E = { f: null, j: 0, cur: null, cmp: null, mode: 'one', zoom: null, back: null, shell: null };
  function examShell() {
    if (E.shell) return E.shell;
    const d = document.createElement('div'); d.id = 'exam'; d.hidden = true; d.setAttribute('role', 'dialog'); d.setAttribute('aria-modal', 'true'); d.setAttribute('aria-labelledby', 'ex-title');
    d.innerHTML = `<div class="ex-in glass">
      <header class="ex-top"><div class="ex-title"><h2 id="ex-title"></h2><div class="ex-sub"></div></div>
        <div class="ex-tools">
          <div class="seg" role="group" aria-label="View"><button type="button" data-ex="one" aria-pressed="true">One</button><button type="button" data-ex="compare" aria-pressed="false">Compare</button><button type="button" data-ex="grid" aria-pressed="false">All versions</button></div>
          <div class="seg zoom" role="group" aria-label="Zoom"><button type="button" data-zoom="out" aria-label="Zoom out">−</button><button type="button" data-zoom="fit" class="zv">Fit</button><button type="button" data-zoom="in" aria-label="Zoom in">+</button></div>
          <a class="mini ex-open" target="_blank" rel="noopener" hidden>Open the original</a><button type="button" class="mini" data-ex="map">Show on the map</button>
          <button type="button" class="ex-close" aria-label="Close"><svg width="12" height="12" viewBox="0 0 12 12"><path d="M1 1l10 10M11 1L1 11" stroke="#EEF3E6" stroke-width="1.6" stroke-linecap="round"/></svg></button>
        </div></header>
      <div class="ex-stage"></div>
      <footer class="ex-foot"><button type="button" class="lr-btn" data-ex="prev" aria-label="Version before"><svg width="12" height="12" viewBox="0 0 12 12"><path d="M8 2L3.5 6 8 10" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg></button><div class="ex-film" role="listbox" aria-label="Versions"></div><button type="button" class="lr-btn" data-ex="next" aria-label="Version after"><svg width="12" height="12" viewBox="0 0 12 12"><path d="M4 2l4.5 4L4 10" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg></button></footer>
    </div>`;
    document.body.append(d); E.shell = d;
    d.addEventListener('click', e => {
      if (e.target === d) { closeExam(); return; }
      const b = e.target.closest('[data-ex]'), z = e.target.closest('[data-zoom]');
      if (e.target.closest('.ex-close')) { closeExam(); return; }
      const o = e.target.closest('.ex-open');
      if (o) {   // the original opens in its own tab; Examine stays on this version so you can come back to it
        clearTimeout(E.openT); o.classList.add('done'); o.textContent = 'Opened in a new tab';
        E.openT = setTimeout(() => { o.classList.remove('done'); o.textContent = 'Open the original'; }, 2200);
        return;
      }
      if (z && E.zoom) { E.zoom[z.dataset.zoom](); return; }
      if (b) {
        const k = b.dataset.ex;
        if (k === 'one' || k === 'compare' || k === 'grid') setMode(k);
        else if (k === 'prev') step(-1); else if (k === 'next') step(1);
        else if (k === 'map') { const f = E.f; closeExam(); closeGallery(); X.showOnMap(f); }
        return;
      }
      const fv = e.target.closest('[data-exv]'); if (fv) { const j = +fv.dataset.exv; if (E.mode === 'grid') { E.j = j; setMode('one'); } else pickVersion(j); return; }
      const cv = e.target.closest('[data-cmpv]'); if (cv) { E.cmp = +cv.dataset.cmpv; render(); }
    });
    return d;
  }
  function openExam(f, j, o = {}) {
    if (!hasPv(f)) return;
    const d = examShell(); E.back = document.activeElement; E.f = f; E.j = Math.max(0, Math.min(pvOf(f).length - 1, j));
    E.mode = o.grid ? 'grid' : o.compare !== undefined && pvOf(f).length > 1 ? 'compare' : 'one';
    E.cmp = o.compare !== undefined ? Math.max(0, Math.min(pvOf(f).length - 1, o.compare)) : (E.j > 0 ? E.j - 1 : Math.min(1, pvOf(f).length - 1));
    if (o.other) E.other = o.other; else E.other = null;
    d.hidden = false; document.body.classList.add('examining'); X.pause(true);
    d.querySelector('#ex-title').textContent = f.name;
    film(); render(); requestAnimationFrame(() => d.classList.add('in'));
    d.querySelector('.ex-close').focus({ preventScroll: true });
  }
  function closeExam() {
    if (!E.shell || E.shell.hidden) return;
    if (E.cur) E.cur.destroy(); if (E.cmpView) E.cmpView.destroy(); if (E.cmpRO) E.cmpRO.disconnect(); E.cur = E.cmpView = E.cmpRO = null; E.zoom = null;
    E.shell.classList.remove('in'); E.shell.hidden = true; document.body.classList.remove('examining');
    if (!G.open) X.pause(false);
    if (E.back && E.back !== document.body && E.back.isConnected && E.back.offsetParent !== null) E.back.focus({ preventScroll: true }); else if (document.activeElement && E.shell.contains(document.activeElement)) document.activeElement.blur();
    E.gridViews?.forEach(v => v.destroy()); E.gridViews = null; if (E.filmStop) E.filmStop(); E.filmStop = null; E.f = null;
  }
  function setMode(k) {
    if (k === 'compare' && pvOf(E.f).length < 2 && !E.other) return;
    E.mode = k; if (k === 'compare' && (E.cmp === E.j || E.cmp == null)) E.cmp = E.j > 0 ? E.j - 1 : 1; render();
  }
  function step(dir) { const n = pvOf(E.f).length; if (n < 2) return; pickVersion((E.j + dir + n) % n); }
  function pickVersion(j) { if (j === E.j) return; E.j = j; if (E.mode === 'compare' && E.cmp === j) E.cmp = j > 0 ? j - 1 : 1; render(); X.goStep(pvOf(E.f)[j].ei, E.f); }
  function film() {
    const f = E.f, el = E.shell.querySelector('.ex-film');
    el.innerHTML = pvOf(f).map((v, j) => { const a = asset(v), t = a.a?.thumb, L = vLabel(f, j); return `<button type="button" role="option" class="ex-fv" data-exv="${j}" aria-selected="false"><span class="ex-fi${t ? '' : ' txt'}${!t && a.a?.lottie ? ' alpha lot' : ''}"${!t && a.a?.lottie ? ` data-lot="${j}"` : ''}>${t ? `<img alt="" loading="lazy" decoding="async" src="${esc(t)}">` : icon(shelfOf(a), 16)}</span><span class="ex-fl"><b>${j + 1}</b>${esc(L.when)}</span></button>`; }).join('');
    if (E.filmStop) E.filmStop(); E.filmStop = mountStills(el, f);
    E.shell.querySelector('.ex-foot').hidden = pvOf(f).length < 2;
  }
  function render() {
    const d = E.shell, f = E.f, stage = d.querySelector('.ex-stage'), v = pvOf(f)[E.j], a = asset(v), L = vLabel(f, E.j);
    d.querySelectorAll('[data-ex="one"],[data-ex="compare"],[data-ex="grid"]').forEach(b => b.setAttribute('aria-pressed', b.dataset.ex === E.mode));
    d.querySelector('[data-ex="compare"]').disabled = pvOf(f).length < 2; d.querySelector('[data-ex="grid"]').disabled = pvOf(f).length < 2;
    d.querySelectorAll('.ex-fv').forEach(b => { const on = +b.dataset.exv === E.j; b.classList.toggle('on', on); b.setAttribute('aria-selected', on); b.classList.toggle('cmp', E.mode === 'compare' && +b.dataset.exv === E.cmp); });
    const cur = d.querySelector('.ex-fv.on'); if (cur) cur.scrollIntoView({ block: 'nearest', inline: 'center', behavior: reduceMotion ? 'auto' : 'smooth' });
    d.querySelector('.ex-sub').innerHTML = `<span>${esc(L.n)}</span><span>${esc(L.step)} · ${esc(L.when)}</span><span>${esc(L.from)}</span><span>${esc(metaLine(a))}</span>`;
    // the file where it is on this computer; failing that, the copy kept beside the map (a self-contained map opened from disk has only that)
    const open = d.querySelector('.ex-open'), url = (onDisk && v.url) || a.a?.orig || null;
    open.hidden = !url; if (url) { open.href = url; open.title = v.at || ''; }
    clearTimeout(E.openT); open.classList.remove('done'); open.textContent = 'Open the original';
    if (E.cur) E.cur.destroy(); if (E.cmpView) E.cmpView.destroy(); if (E.cmpRO) E.cmpRO.disconnect(); E.cur = E.cmpView = E.cmpRO = null; E.zoom = null;
    E.gridViews?.forEach(v => v.destroy()); E.gridViews = null;
    stage.innerHTML = ''; stage.className = 'ex-stage m-' + E.mode;
    d.querySelector('.zoom').hidden = true;
    if (E.mode === 'grid') {
      const g = document.createElement('div'); g.className = 'ex-grid';
      g.innerHTML = pvOf(f).map((vv, j) => { const aa = asset(vv), t = aa.a?.thumb, LL = vLabel(f, j); return `<button type="button" class="ex-gc${j === E.j ? ' on' : ''}" data-exv="${j}"><span class="ex-gi${t ? '' : ' txt'}">${t ? `<img alt="" loading="lazy" decoding="async" src="${esc(t)}">` : `<pre>${esc((aa.m?.head || []).slice(0, 12).join('\n'))}</pre>`}</span><b>${esc(LL.n)}</b><span>${esc(LL.step)} · ${esc(LL.when)}</span><span>${esc(LL.from)}</span></button>`; }).join('');
      stage.append(g);
      E.gridViews = [];
      g.querySelectorAll('.ex-gc').forEach(c => { const j = +c.dataset.exv; if (asset(pvOf(f)[j]).kind === 'lottie') { const box = c.querySelector('.ex-gi'); box.innerHTML = ''; box.style.position = 'relative'; const vw = view(f, j, 'card'); box.append(vw.el); E.gridViews.push(vw); } });
      return;
    }
    if (E.mode === 'compare') { compare(stage); return; }
    E.cur = view(f, E.j, 'exam'); stage.append(E.cur.el);
    if (E.cur.img) E.zoom = zoomable(stage, E.cur.el, E.cur.img, v, a);
    else if (E.cur.pages) E.zoom = pagesZoom(E.cur.pages);
    d.querySelector('.zoom').hidden = !E.zoom;
  }
  // zoom and pan for a picture: wheel at the pointer, drag, two-finger pinch, double-click for actual size
  function zoomable(stage, wrap, img, v, a) {
    wrap.classList.add('zoomable'); let s = 1, x = 0, y = 0, fitS = 1; const ptrs = new Map(); let pinch = null, swapped = false;
    const zv = E.shell.querySelector('.zv');
    const apply = (anim) => { img.style.transition = anim && !reduceMotion ? 'transform .28s cubic-bezier(.2,.8,.2,1)' : 'none'; img.style.transform = `translate(${x}px,${y}px) scale(${s})`; zv.textContent = Math.abs(s - 1) < .01 ? 'Fit' : `${Math.round(s * fitS * 100)}%`;
      // past the size of the preview picture, swap in the original if it can be read here
      if (!swapped && s * fitS > 1.05 && a.kind === 'image' && (a.m?.w || 0) > (img.naturalWidth || 0) + 8) { const src = onDisk && v.url ? v.url : a.a?.orig; if (src && (a.m?.bytes || 0) < 60e6) { swapped = true; const hi = new Image(); hi.decoding = 'async'; hi.onload = () => { img.src = src; }; hi.src = src; } } };
    const measure = () => { const r = wrap.getBoundingClientRect(); fitS = img.naturalWidth ? Math.min(r.width / img.naturalWidth, r.height / img.naturalHeight) : 1; };
    img.addEventListener('load', () => { measure(); apply(); });
    if (img.complete) measure();
    const zoomAt = (k, cx, cy, anim) => { const r = wrap.getBoundingClientRect(); const ox = cx - r.left - r.width / 2, oy = cy - r.top - r.height / 2; const ns = Math.max(1, Math.min(24, s * k)); x = ox - (ox - x) * (ns / s); y = oy - (oy - y) * (ns / s); s = ns; if (s === 1) { x = 0; y = 0; } apply(anim); };
    wrap.addEventListener('wheel', ev => { ev.preventDefault(); zoomAt(Math.exp(-ev.deltaY * (ev.deltaMode === 1 ? .05 : .0018)), ev.clientX, ev.clientY); }, { passive: false });
    wrap.addEventListener('pointerdown', ev => { ptrs.set(ev.pointerId, [ev.clientX, ev.clientY]); try { wrap.setPointerCapture(ev.pointerId); } catch (_) { /* fine */ } if (ptrs.size === 2) { const [p, q] = [...ptrs.values()]; pinch = { d: Math.hypot(p[0] - q[0], p[1] - q[1]), s }; } wrap.classList.add('grab'); });
    wrap.addEventListener('pointermove', ev => {
      if (!ptrs.has(ev.pointerId)) return; const prev = ptrs.get(ev.pointerId); ptrs.set(ev.pointerId, [ev.clientX, ev.clientY]);
      if (ptrs.size === 2 && pinch) { const [p, q] = [...ptrs.values()]; const dd = Math.hypot(p[0] - q[0], p[1] - q[1]); zoomAt((pinch.s * dd / pinch.d) / s, (p[0] + q[0]) / 2, (p[1] + q[1]) / 2); return; }
      if (s > 1) { x += ev.clientX - prev[0]; y += ev.clientY - prev[1]; apply(); }
    });
    const up = ev => { ptrs.delete(ev.pointerId); if (ptrs.size < 2) pinch = null; if (!ptrs.size) wrap.classList.remove('grab'); };
    wrap.addEventListener('pointerup', up); wrap.addEventListener('pointercancel', up);
    wrap.addEventListener('dblclick', ev => { const r = wrap.getBoundingClientRect(); if (s > 1.01) { s = 1; x = y = 0; apply(true); } else zoomAt(Math.max(2, 1 / fitS), ev.clientX || r.left + r.width / 2, ev.clientY || r.top + r.height / 2, true); });
    const c = () => { const r = wrap.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; };
    return { in: () => zoomAt(1.5, ...c(), true), out: () => zoomAt(1 / 1.5, ...c(), true), fit: () => { s = 1; x = y = 0; apply(true); }, get scale() { return s; } };
  }
  function pagesZoom(col) { let w = 1; const set = () => { col.style.setProperty('--pw', w); E.shell.querySelector('.zv').textContent = w === 1 ? 'Fit' : `${Math.round(w * 100)}%`; }; set(); return { in: () => { w = Math.min(3, w * 1.25); set(); }, out: () => { w = Math.max(.5, w / 1.25); set(); }, fit: () => { w = 1; set(); } }; }
  // two versions side by side, or one over the other with a divider to drag; text shows the lines that changed
  function compare(stage) {
    const f = E.f, A = pvOf(f)[E.cmp], B = pvOf(f)[E.j], aA = asset(A), aB = asset(B);
    const older = Math.min(E.cmp, E.j), newer = Math.max(E.cmp, E.j);
    const head = document.createElement('div'); head.className = 'cmp-head';
    head.innerHTML = `<span class="cmp-a"><i></i>${esc(vLabel(f, older).n)} · ${esc(vLabel(f, older).when)}</span><span class="cmp-b"><i></i>${esc(vLabel(f, newer).n)} · ${esc(vLabel(f, newer).when)}</span>`;
    stage.append(head);
    const ka = aA.kind, visual = ['image', 'svg', 'font', 'pdf', 'video', 'model'].includes(ka) && ka === aB.kind && aA.a?.view && aB.a?.view;
    const textual = ['text', 'office', 'archive', 'lottie'].includes(ka) && ka === aB.kind;
    if (visual) {
      const box = document.createElement('div'); box.className = 'cmp-swipe'; const alpha = aA.m?.alpha || aB.m?.alpha || ka === 'svg' || ka === 'model';
      const srcOld = asset(pvOf(f)[older]).a.view, srcNew = asset(pvOf(f)[newer]).a.view;
      box.innerHTML = `<div class="cmp-fit${alpha ? ' alpha' : ''}"><div class="cmp-layer"><img alt="${esc(vLabel(f, older).n)}" src="${esc(srcOld)}"></div><div class="cmp-layer top"><img alt="${esc(vLabel(f, newer).n)}" src="${esc(srcNew)}"></div><div class="cmp-bar" role="slider" tabindex="0" aria-label="Divider between the two versions" aria-valuemin="0" aria-valuemax="100" aria-valuenow="50"><span><svg width="18" height="12" viewBox="0 0 18 12"><path d="M5 1L1 6l4 5M13 1l4 5-4 5" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg></span></div></div>`;
      const fitEl = box.querySelector('.cmp-fit'), im0 = box.querySelector('img');
      const fit = () => {
        const W = box.clientWidth, H = box.clientHeight, iw = im0.naturalWidth || aA.m?.w || 1, ih = im0.naturalHeight || aA.m?.h || 1;
        if (box.dataset.cm === 'side' || !W || !H) { fitEl.style.width = W + 'px'; fitEl.style.height = H + 'px'; return; }
        const k = Math.min(W / iw, H / ih); fitEl.style.width = Math.round(iw * k) + 'px'; fitEl.style.height = Math.round(ih * k) + 'px';
      };
      im0.addEventListener('load', fit); const ro = new ResizeObserver(fit); ro.observe(box);
      E.cmpRO = ro;
      const modes = document.createElement('div'); modes.className = 'seg cmp-modes'; modes.setAttribute('role', 'group'); modes.setAttribute('aria-label', 'How to compare');
      modes.innerHTML = '<button type="button" data-cm="swipe" aria-pressed="true">Swipe</button><button type="button" data-cm="side" aria-pressed="false">Side by side</button><button type="button" data-cm="diff" aria-pressed="false">Difference</button>';
      stage.append(box, modes); fit();
      let p = .5; const bar = box.querySelector('.cmp-bar');
      const setP = q => { p = Math.max(0, Math.min(1, q)); box.style.setProperty('--p', p); bar.setAttribute('aria-valuenow', Math.round(p * 100)); };
      setP(.5);
      let drag = false;
      const fromEv = ev => { const r = fitEl.getBoundingClientRect(); if (r.width < 1) return; setP((ev.clientX - r.left) / r.width); };
      box.addEventListener('pointerdown', ev => { if (!box.classList.contains('swipe-on') && box.dataset.cm && box.dataset.cm !== 'swipe') return; drag = true; try { box.setPointerCapture(ev.pointerId); } catch (_) { /* fine */ } fromEv(ev); });
      box.addEventListener('pointermove', ev => { if (drag) fromEv(ev); }); box.addEventListener('pointerup', () => { drag = false; }); box.addEventListener('pointercancel', () => { drag = false; });
      bar.addEventListener('keydown', ev => { if (ev.key === 'ArrowLeft' || ev.key === 'ArrowRight') { ev.preventDefault(); ev.stopPropagation(); setP(p + (ev.key === 'ArrowRight' ? .05 : -.05)); } });
      modes.addEventListener('click', ev => { const b = ev.target.closest('[data-cm]'); if (!b) return; box.dataset.cm = b.dataset.cm; fit(); modes.querySelectorAll('[data-cm]').forEach(x => x.setAttribute('aria-pressed', x === b)); });
    } else if (textual) {
      const box = document.createElement('div'); box.className = 'cmp-text'; box.innerHTML = '<div class="pv-muted pad">Comparing…</div>'; stage.append(box);
      const get = a => a.a?.text ? loadData(a.a.text) : a.a?.lottie ? loadData(a.a.lottie).then(j => JSON.stringify(j, null, 1)) : Promise.resolve((a.m?.head || []).join('\n'));
      const fo = asset(pvOf(f)[older]), fn = asset(pvOf(f)[newer]), want = E.j + ':' + E.cmp;
      Promise.all([get(fo), get(fn)]).then(([ta, tb]) => {
        if (!E.f || want !== E.j + ':' + E.cmp) return;
        const dv = diffView(diffLines(ta, tb));
        box.innerHTML = `<div class="cmp-sum"><span class="add">${dv.add} line${dv.add === 1 ? '' : 's'} added</span><span class="del">${dv.del} removed</span></div>` + dv.html;
      }).catch(() => { box.innerHTML = '<div class="pv-muted pad">These versions could not be compared.</div>'; });
    } else {
      const two = document.createElement('div'); two.className = 'cmp-two'; stage.append(two);
      E.cmpView = view(f, older, 'exam'); E.cur = view(f, newer, 'exam');
      two.append(E.cmpView.el, E.cur.el);
    }
    const pick = document.createElement('div'); pick.className = 'cmp-pick';
    pick.innerHTML = `<span>Compare with</span>${pvOf(f).map((v, j) => j === E.j ? '' : `<button type="button" class="mini${j === E.cmp ? ' on' : ''}" data-cmpv="${j}">Version ${j + 1}</button>`).join('')}`;
    stage.append(pick);
  }

  /* ---------------------------------------------------------------- Gallery: every file as a tile, snapped to a grid */
  const SIZES = [{ n: 'Small', w: 132 }, { n: 'Medium', w: 188 }, { n: 'Large', w: 264 }, { n: 'Huge', w: 380 }];
  const G = { open: false, shelf: 'All', sort: 'recent', size: 1, every: false, items: [], rows: [], el: null, live: new Map(), hov: null, focus: 0, back: null };
  function galleryShell() {
    if (G.el) return G.el;
    const d = document.createElement('div'); d.id = 'gallery'; d.hidden = true; d.setAttribute('role', 'dialog'); d.setAttribute('aria-modal', 'true'); d.setAttribute('aria-label', 'Gallery');
    d.innerHTML = `<div class="ga-in glass">
      <header class="ga-top"><div class="ga-title"><h2>Gallery</h2><span class="ga-count"></span></div>
        <div class="ga-tools">
          <label class="ga-size"><span>Size</span><input type="range" min="0" max="3" step="1" value="1" aria-label="Tile size" list="ga-snaps"><datalist id="ga-snaps"><option value="0"></option><option value="1"></option><option value="2"></option><option value="3"></option></datalist><b class="ga-sz"></b></label>
          <label class="ga-sel"><span>Order</span><select aria-label="Order"><option value="recent">Newest change first</option><option value="oldest">Oldest first</option><option value="group">By group</option><option value="name">By name</option><option value="size">Largest first</option></select></label>
          <button type="button" class="mini ga-every" aria-pressed="false" title="Show one tile for every kept version">Every version</button>
          <button type="button" class="ex-close" aria-label="Close the gallery"><svg width="12" height="12" viewBox="0 0 12 12"><path d="M1 1l10 10M11 1L1 11" stroke="#EEF3E6" stroke-width="1.6" stroke-linecap="round"/></svg></button>
        </div>
        <div class="ga-shelves" role="tablist" aria-label="Kinds of file"></div></header>
      <div class="ga-scroll" tabindex="-1"><div class="ga-space"></div></div>
    </div>`;
    document.body.append(d); G.el = d;
    const sc = d.querySelector('.ga-scroll');
    sc.addEventListener('scroll', () => paint(), { passive: true });
    d.querySelector('.ga-size input').addEventListener('input', ev => { G.size = +ev.target.value; layout(true); });
    d.querySelector('select').addEventListener('change', ev => { G.sort = ev.target.value; build(); });
    d.querySelector('.ga-every').addEventListener('click', ev => { G.every = !G.every; ev.currentTarget.setAttribute('aria-pressed', G.every); build(); });
    d.querySelector('.ex-close').addEventListener('click', closeGallery);
    d.querySelector('.ga-shelves').addEventListener('click', ev => { const b = ev.target.closest('[data-shelf]'); if (!b) return; G.shelf = b.dataset.shelf; build(); });
    sc.addEventListener('click', ev => { const t = ev.target.closest('[data-gi]'); if (t) openItem(+t.dataset.gi); });
    sc.addEventListener('pointerover', ev => { const t = ev.target.closest('[data-gi]'); hoverTile(t ? +t.dataset.gi : null); });
    sc.addEventListener('pointerleave', () => hoverTile(null));
    sc.addEventListener('keydown', ev => {
      const cols = G.cols || 1, n = G.items.length; if (!n) return;
      const mv = { ArrowRight: 1, ArrowLeft: -1, ArrowDown: cols, ArrowUp: -cols, Home: -1e9, End: 1e9 }[ev.key];
      if (mv !== undefined) { ev.preventDefault(); G.focus = Math.max(0, Math.min(n - 1, G.focus + mv)); reveal(G.focus); return; }
      if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); openItem(G.focus); }
    });
    new ResizeObserver(() => { if (G.open) layout(false); }).observe(sc);
    return d;
  }
  function itemsFor() {
    const out = [];
    files.forEach(f => {
      const pv = pvOf(f);
      if (!pv.length) { out.push({ f, j: -1, a: { kind: 'none' }, shelf: 'None', t: f.ev.at(-1).ms }); return; }
      (G.every ? pv.map((v, j) => j) : [pv.length - 1]).forEach(j => { const v = pv[j], a = asset(v); out.push({ f, j, a, shelf: shelfOf(a), t: f.ev[v.ei]?.ms || 0 }); });
    });
    return out;
  }
  function build() {
    const all = itemsFor(), d = G.el;
    const counts = new Map([['All', all.filter(i => i.shelf !== 'None').length]]); all.forEach(i => counts.set(i.shelf, (counts.get(i.shelf) || 0) + 1));
    d.querySelector('.ga-shelves').innerHTML = ['All', ...SHELVES, 'None'].filter(s => counts.get(s)).map(s => `<button type="button" role="tab" data-shelf="${s}" aria-selected="${G.shelf === s}">${s === 'All' ? '' : icon(s, 13)}${s === 'None' ? 'Nothing kept' : s}<em>${counts.get(s)}</em></button>`).join('');
    if (!counts.get(G.shelf)) G.shelf = 'All';
    let items = all.filter(i => G.shelf === 'All' ? i.shelf !== 'None' : i.shelf === G.shelf);
    const by = { recent: (a, b) => b.t - a.t, oldest: (a, b) => a.t - b.t, name: (a, b) => a.f.name.localeCompare(b.f.name) || a.j - b.j, size: (a, b) => (b.a.m?.bytes || 0) - (a.a.m?.bytes || 0), group: (a, b) => (a.f.community - b.f.community) || (b.t - a.t) };
    items.sort(by[G.sort]);
    G.items = items; G.focus = Math.min(G.focus, Math.max(0, items.length - 1));
    d.querySelector('.ga-count').textContent = `${items.length} ${G.every ? 'version' : 'file'}${items.length === 1 ? '' : 's'}`;
    layout(true);
  }
  // rows: a header row before each group when ordered by group, then rows of tiles; only rows on screen are drawn
  function layout(reset) {
    const d = G.el, sc = d.querySelector('.ga-scroll'), small = sc.clientWidth < 560, W = sc.clientWidth - (small ? 24 : 40), tw = small ? [72, 104, 150, 9999][G.size] : SIZES[G.size].w;
    d.querySelector('.ga-sz').textContent = SIZES[G.size].n;
    const gap = small ? 10 : G.size === 0 ? 10 : 14, cols = Math.max(1, Math.floor((W + gap) / (tw + gap))), cw = Math.floor((W - gap * (cols - 1)) / cols);
    const th = Math.round(cw * .72), rowH = th + (G.size === 0 || cw < 110 ? 40 : 52) + gap;
    G.cols = cols; G.cw = cw; G.th = th; G.gap = gap; G.rows = [];
    let y = 8, line = [];
    const flush = () => { if (line.length) { G.rows.push({ y, h: rowH, items: line }); y += rowH; line = []; } };
    G.items.forEach((it, i) => {
      if (G.sort === 'group' && (i === 0 || G.items[i - 1].f.community !== it.f.community)) { flush(); const c = D.communities.find(c => c.id === it.f.community); G.rows.push({ y, h: 46, head: c ? c.name : 'Other', col: commColor(it.f.community) }); y += 46; }
      line.push(i); if (line.length === cols) flush();
    });
    flush();
    if (!G.items.length) { G.rows.push({ y: 8, h: 120, empty: true }); y = 128; }
    d.querySelector('.ga-space').style.height = (y + 24) + 'px';
    d.style.setProperty('--cw', cw + 'px'); d.style.setProperty('--th', th + 'px'); d.style.setProperty('--gap', gap + 'px');
    d.classList.toggle('s0', G.size === 0);
    G.live.forEach(t => t.v?.destroy()); G.live.clear(); d.querySelector('.ga-space').innerHTML = '';
    if (reset) sc.scrollTop = 0;
    paint();
  }
  function tileHtml(i) {
    const it = G.items[i], f = it.f, a = it.a, m = a.m || {}, A = a.a || {};
    const L = it.j >= 0 ? vLabel(f, it.j) : null, pv = pvOf(f);
    let face;
    if (it.j < 0) face = `<span class="ga-none">${icon('None', 22)}</span>`;
    else if (a.pending) face = `<span class="ga-none">${icon(it.shelf, 22)}<small>Being made</small></span>`;
    else if (a.missing) face = `<span class="ga-none">${icon(it.shelf, 22)}<small>Not kept</small></span>`;
    else if (A.thumb && a.kind !== 'audio') face = `<img alt="" loading="lazy" decoding="async" src="${esc(A.thumb)}"${m.colour ? ` style="background:${esc(m.colour)}"` : ''}>`;
    else if (a.kind === 'audio' && A.wave) face = `<span class="ga-wave"><img alt="" src="${esc(A.wave)}"></span>`;
    else if (a.kind === 'lottie') face = `<span class="ga-lot"></span>`;
    else face = `<pre class="ga-txt${m.hex ? ' hex' : ''}">${(m.head || []).slice(0, 14).map(l => highlight(l, a.kind === 'text' ? LANG(f.name) : 'plain')).join('\n')}</pre>`;
    const badge = a.kind === 'video' || a.kind === 'audio' ? `<span class="pv-badge">${esc(dur(m.dur))}</span>` : a.kind === 'lottie' ? `<span class="pv-badge">${esc(m.dur ? dur(m.dur) : 'Lottie')}</span>` : a.kind === 'pdf' && m.pages ? `<span class="pv-badge">${m.pages} p</span>` : '';
    const vers = !G.every && pv.length > 1 ? `<span class="ga-v" title="${pv.length} versions kept">${pv.length}</span>` : G.every && L ? `<span class="ga-v" title="${esc(L.n)}">v${it.j + 1}</span>` : '';
    return `<div class="ga-tile k-${esc(a.kind)}${(m.alpha || a.kind === 'svg' || a.kind === 'model' || a.kind === 'lottie') ? ' alpha' : ''}" role="button" tabindex="${i === G.focus ? 0 : -1}" data-gi="${i}" aria-label="${esc(f.name)}${L ? ', ' + esc(L.n) : ''}">
      <span class="ga-face">${face}${badge}${vers}</span>
      <span class="ga-cap"><i style="background:${commColor(f.community)}"></i><b>${esc(f.name)}</b></span>
      <span class="ga-sub">${it.j < 0 ? 'No version kept' : esc(L.when)}</span></div>`;
  }
  function paint() {
    if (!G.open) return;
    const sc = G.el.querySelector('.ga-scroll'), space = G.el.querySelector('.ga-space'), top = sc.scrollTop - 400, bot = sc.scrollTop + sc.clientHeight + 400;
    const want = new Set();
    G.rows.forEach((r, ri) => { if (r.y + r.h >= top && r.y <= bot) want.add(ri); });
    G.live.forEach((t, ri) => { if (!want.has(ri)) { t.v?.destroy(); t.el.remove(); G.live.delete(ri); } });
    want.forEach(ri => {
      if (G.live.has(ri)) return; const r = G.rows[ri], el = document.createElement('div'); el.className = r.head ? 'ga-head' : 'ga-row'; el.style.top = r.y + 'px';
      if (r.empty) { el.className = 'ga-row'; el.innerHTML = '<p class="ga-empty">Nothing of this kind yet.</p>'; }
      else if (r.head) el.innerHTML = `<i style="background:${r.col}"></i>${esc(r.head)}`;
      else el.innerHTML = r.items.map(i => tileHtml(i)).join('');
      space.append(el); const t = { el }; G.live.set(ri, t);
      // Lottie tiles draw a still frame of the animation, and play when pointed at
      el.querySelectorAll('.ga-lot').forEach(box => { const i = +box.closest('[data-gi]').dataset.gi, it = G.items[i]; const vw = view(it.f, it.j, 'card'); box.append(vw.el); box.closest('[data-gi]').__v = vw; t.v = { destroy() { el.querySelectorAll('[data-gi]').forEach(x => x.__v?.destroy()); } }; });
    });
  }
  function hoverTile(i) {
    if (G.hov === i) return;
    const prev = G.hov !== null && G.el.querySelector(`[data-gi="${G.hov}"]`); if (prev) { prev.__clip?.pause(); prev.__v?.play?.(false); prev.classList.remove('hov'); }
    G.hov = i; if (i === null || !canHover) return;
    const t = G.el.querySelector(`[data-gi="${i}"]`); if (!t) return; t.classList.add('hov');
    const it = G.items[i];
    if (it.a.kind === 'video' && it.a.a?.clip) {
      if (!t.__clip) { const v = document.createElement('video'); v.muted = true; v.loop = true; v.playsInline = true; v.src = it.a.a.clip; v.className = 'ga-clip'; v.addEventListener('playing', () => v.classList.add('ok')); t.querySelector('.ga-face').append(v); t.__clip = v; }
      t.__clip.play().catch(() => {});
    }
    t.__v?.play?.(true);
  }
  function reveal(i) {
    const sc = G.el.querySelector('.ga-scroll'), r = G.rows.find(r => r.items && r.items.includes(i)); if (!r) return;
    if (r.y < sc.scrollTop + 8) sc.scrollTop = r.y - 8; else if (r.y + r.h > sc.scrollTop + sc.clientHeight) sc.scrollTop = r.y + r.h - sc.clientHeight + 8;
    paint();
    G.el.querySelectorAll('[data-gi][tabindex="0"]').forEach(x => x.tabIndex = -1);
    const t = G.el.querySelector(`[data-gi="${i}"]`); if (t) { t.tabIndex = 0; t.focus({ preventScroll: true }); }
  }
  function openItem(i) { const it = G.items[i]; if (!it) return; G.focus = i; if (it.j < 0) { closeGallery(); X.showOnMap(it.f); return; } openExam(it.f, it.j); }
  function openGallery() {
    const d = galleryShell(); G.back = document.activeElement; G.open = true; d.hidden = false; document.body.classList.add('gallery-open'); X.pause(true);
    build(); requestAnimationFrame(() => d.classList.add('in'));
    setTimeout(() => { const t = d.querySelector('[data-gi][tabindex="0"]'); (t || d.querySelector('.ex-close')).focus({ preventScroll: true }); }, 30);
  }
  function closeGallery() {
    if (!G.open) return; G.open = false; G.live.forEach(t => t.v?.destroy()); G.live.clear();
    G.el.querySelectorAll('video').forEach(v => { v.pause(); v.removeAttribute('src'); v.load(); });
    G.el.querySelector('.ga-space').innerHTML = ''; G.el.classList.remove('in'); G.el.hidden = true; document.body.classList.remove('gallery-open');
    if (!E.shell || E.shell.hidden) X.pause(false);
    if (G.back && G.back !== document.body && G.back.isConnected && G.back.offsetParent !== null) G.back.focus({ preventScroll: true }); else if (document.activeElement && G.el.contains(document.activeElement)) document.activeElement.blur();
  }

  /* ---------------------------------------------------------------- keys */
  function key(e) {
    const exOpen = E.shell && !E.shell.hidden;
    if (exOpen) {
      if (e.key === 'Escape') { e.preventDefault(); closeExam(); return true; }
      const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName || '') || document.activeElement?.getAttribute('role') === 'slider';
      if (!typing && (e.key === 'ArrowRight' || e.key === 'ArrowLeft') && E.mode !== 'grid') { e.preventDefault(); step(e.key === 'ArrowRight' ? 1 : -1); return true; }
      if (!typing && E.zoom && (e.key === '+' || e.key === '=')) { E.zoom.in(); return true; }
      if (!typing && E.zoom && (e.key === '-' || e.key === '_')) { E.zoom.out(); return true; }
      if (!typing && E.zoom && e.key === '0') { E.zoom.fit(); return true; }
      if (!typing && (e.key === 'c' || e.key === 'C') && pvOf(E.f).length > 1) { setMode(E.mode === 'compare' ? 'one' : 'compare'); return true; }
      if (e.key === 'Tab') { const f = [...E.shell.querySelectorAll('button:not([disabled]),a[href]:not([hidden]),[tabindex="0"],input,select')].filter(x => x.offsetParent); if (f.length) { const i = f.indexOf(document.activeElement); if (e.shiftKey && i <= 0) { e.preventDefault(); f.at(-1).focus(); } else if (!e.shiftKey && i === f.length - 1) { e.preventDefault(); f[0].focus(); } } return true; }
      return true;
    }
    if (G.open) {
      if (e.key === 'Escape' || ((e.key === 'g' || e.key === 'G') && !/^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName || ''))) { e.preventDefault(); closeGallery(); return true; }
      return true;
    }
    return false;
  }

  return { section, bind, unbind, onStep, versionSteps, panelClick, tooltipThumb, openExam, closeExam, openGallery, closeGallery, key, hasPv,
    get galleryOpen() { return G.open; }, get examOpen() { return !!(E.shell && !E.shell.hidden); }, _: { G, E, S, loadData, diffLines, versionAt } };
}
