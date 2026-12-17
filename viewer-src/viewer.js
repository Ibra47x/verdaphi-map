import ForceGraph3D from '3d-force-graph';
import * as THREE from 'three';
import { UnrealBloomPass } from 'three/examples/jsm/postprocessing/UnrealBloomPass.js';
import { ShaderPass } from 'three/examples/jsm/postprocessing/ShaderPass.js';
import { OutputPass } from 'three/examples/jsm/postprocessing/OutputPass.js';
import { CSS2DRenderer, CSS2DObject } from 'three/examples/jsm/renderers/CSS2DRenderer.js';
import { forceCollide } from 'd3-force-3d';
import { initPreviews } from './previews.js';

/* ================================================================ data */
const D = JSON.parse(document.getElementById('data').textContent);
const $ = s => document.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const reduceMotion = matchMedia('(prefers-reduced-motion: reduce)').matches;
const narrow = () => innerWidth < 760;

// Verdaphi palette: spring leaf, pollen, jade, coral bloom, chartreuse, deep teal, petal, seed cream, fern, ochre, lilac, sea glass
const PALETTE = ['#B6E36B', '#F4C552', '#6FD6A8', '#F2906F', '#DCEB78', '#4FBFAE', '#EDA6C6', '#EFE5C2', '#8DC877', '#E5A85B', '#C6AEE8', '#A3DCC5'];
// each group's colour comes from the pipeline, which picks it so that groups lying side by side never share one
const COMM_COL = new Map((D.communities || []).map(c => [c.id, c.colour]));
const commColor = c => PALETTE[(Number.isInteger(COMM_COL.get(c)) ? COMM_COL.get(c) : c) % PALETTE.length];
const KIND = {
  born: ['Born', '#F3EDCB'], edit: ['Changed', '#F4C552'], version: ['Version saved', '#C6AEE8'], read: ['Read', '#8FA594'],
  run: ['Ran', '#8DC877'], copy: ['Copied', '#86D6C6'], move: ['Moved', '#4FBFAE'], delete: ['Deleted', '#F2906F'],
  backup: ['Backed up', '#B6E36B'], backupfail: ['Backup missed', '#E5A85B'], git: ['Added to git', '#EDA6C6'], mention: ['Named', '#6E8173'],
  // the local model's steps in dew blue, the one cool hue the green palette leaves free; Claude's check of its answer in honey
  local: ['Local model', '#8DB9F4'], checked: ['Checked by Claude', '#EBD48E'], checkfail: ['Claude threw it out', '#F2906F'],
  // the local model's rules: a new version (Claude wrote the lesson in), a refused version, a test run
  rules: ['Rules learned a lesson', '#B9D2F7'], rulesrefused: ['Rules change refused', '#E5A85B'], tested: ['Rules tested', '#A3DCC5']
};
const STATE = { risk: ['In a temporary folder', '#F4C552'], safe: ['In a kept folder', '#6FD6A8'], other: ['Elsewhere', '#A9C4B4'], gone: ['Deleted', '#F2906F'], moved: ['Moved away', '#4FBFAE'], backedup: ['Backed up', '#B6E36B'] };
const fmtTime = ms => {
  const d = new Date(ms + TZ_SHIFT);
  let h = d.getUTCHours(); const ap = h >= 12 ? 'PM' : 'AM'; h = h % 12 || 12;
  return { day: d.toLocaleString('en-US', { month: 'short', timeZone: 'UTC' }) + ' ' + d.getUTCDate(), t: `${h}:${String(d.getUTCMinutes()).padStart(2, '0')} ${ap}` };
};
// the data carries local day and time strings; the time zone shift is recovered from the first event so replay labels agree with them
let TZ_SHIFT = 0;

const files = D.files, sessions = D.sessions;
const fileById = new Map(files.map(f => [f.id, f]));
const fileByPath = new Map(files.map(f => [f.path.toLowerCase(), f]));
files.forEach(f => f.ev.forEach(e => { e.ms = Date.parse(e.iso); }));
{
  const e = files.flatMap(f => f.ev).find(e => e.t && !Number.isNaN(e.ms));
  if (e) {
    const m = /(\d+):(\d+):(\d+) (AM|PM)/.exec(e.t);
    if (m) {
      const h = (+m[1] % 12) + (m[4] === 'PM' ? 12 : 0);
      const u = new Date(e.ms);
      let diff = (h * 60 + +m[2]) - (u.getUTCHours() * 60 + u.getUTCMinutes());
      if (diff > 720) diff -= 1440; if (diff < -720) diff += 1440;
      TZ_SHIFT = Math.round(diff / 15) * 15 * 60e3;
    }
  }
}
const allEvents = files.flatMap(f => f.ev.map(e => ({ f, e }))).filter(x => !Number.isNaN(x.e.ms)).sort((a, b) => a.e.ms - b.e.ms);
const T0 = allEvents.length ? allEvents[0].e.ms : 0, T1 = allEvents.length ? allEvents[allEvents.length - 1].e.ms : 1;
files.forEach(f => { const ms = f.ev.map(e => e.ms).filter(x => !Number.isNaN(x)); f.born = ms.length ? Math.min(...ms) : T0; f.last = ms.length ? Math.max(...ms) : T0; });

/* ================================================================ graph */
const SCALE = 260 * Math.max(1, Math.cbrt(D.files.length / 80));
// in the sunflower view neighbouring seeds sit about one seed apart however many files there are, so a big map
// opens out into a wide field of separate seeds instead of bright blobs
const SUN_GAP = D.sun && D.sun.c ? D.sun.c * SCALE * Math.sqrt(Math.PI) : 0, SUN_K = SUN_GAP ? Math.max(1, 34 / SUN_GAP) : 1;
const nodes = [], links = [], nodeById = new Map();
files.forEach(f => {
  const [x, y, z] = f.pos || [0, 0, 0];
  const n = { id: f.id, type: 'file', f, comm: f.community, ax: x * SCALE, ay: y * SCALE, az: z * SCALE, x: x * SCALE, y: y * SCALE, z: z * SCALE, born: f.born };
  if (f.posSun) n.sun = f.posSun.map((v, i) => v * SCALE * (i < 2 ? SUN_K : 1));   // spread across the picture, not into depth
  nodes.push(n); nodeById.set(n.id, n);
});
sessions.forEach(s => {
  const mine = files.filter(f => f.ev.some(e => e.s === s.id));
  const c = mine.reduce((a, f) => { const n = nodeById.get(f.id); a[0] += n.ax; a[1] += n.ay; a[2] += n.az; return a; }, [0, 0, 0]).map(v => v / Math.max(1, mine.length));
  const len = Math.hypot(...c) || 1, push = 1 + 70 / len;
  const born = mine.length ? Math.min(...mine.map(f => f.born)) : T0;
  const n = { id: 's:' + s.id, type: 'session', s, ax: c[0] * push, ay: c[1] * push + 40, az: c[2] * push, x: c[0] * push, y: c[1] * push + 40, z: c[2] * push, born, files: mine };
  nodes.push(n); nodeById.set(n.id, n);
});
D.edges.forEach(e => {
  if (!nodeById.has(e.a) || !nodeById.has(e.b)) return;
  let a = e.a, b = e.b;
  if (e.kind === 'copy' || e.kind === 'move') {   // point copies and moves from the original to the new place
    const fa = fileById.get(a), fb = fileById.get(b);
    if (fa && fb && fb.ev.some(x => x.from && x.from.toLowerCase() === fa.path.toLowerCase()) === false && fa.ev.some(x => x.from && x.from.toLowerCase() === fb.path.toLowerCase())) [a, b] = [b, a];
  }
  // a local link runs input -> answer: flip it only when b is an input whose job wrote a (b can be one job's answer and another's input)
  if (e.kind === 'local') { const fa = fileById.get(a), fb = fileById.get(b); if (fa && fb && fb.ev.some(x => x.k === 'local' && x.to && x.to.toLowerCase() === fa.path.toLowerCase())) [a, b] = [b, a]; }
  links.push({ source: a, target: b, kind: e.kind, w: e.w });
});
const neighbours = new Map(nodes.map(n => [n.id, new Set()]));
links.forEach(l => { neighbours.get(l.source).add(l.target); neighbours.get(l.target).add(l.source); });
const big = nodes.length > 1500;

/* ================================================================ textures */
const makeTex = (draw, px = 128) => { const c = document.createElement('canvas'); c.width = c.height = px; draw(c.getContext('2d'), px); const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 4; return t; };
const GA = Math.PI * (3 - Math.sqrt(5));   // the golden angle, 137.5 degrees
const glow = makeTex(g => { const r = g.createRadialGradient(64, 64, 0, 64, 64, 64); r.addColorStop(0, 'rgba(255,255,255,1)'); r.addColorStop(.12, 'rgba(255,255,255,.85)'); r.addColorStop(.3, 'rgba(255,255,255,.22)'); r.addColorStop(.6, 'rgba(255,255,255,.05)'); r.addColorStop(1, 'rgba(255,255,255,0)'); g.fillStyle = r; g.fillRect(0, 0, 128, 128); });
// a seed head: florets packed on the golden angle (Vogel's model), lit from the centre, inside a soft halo
const seed = makeTex((g, P) => {
  const c = P / 2, halo = g.createRadialGradient(c, c, 0, c, c, c);
  halo.addColorStop(0, 'rgba(255,255,255,.45)'); halo.addColorStop(.22, 'rgba(255,255,255,.17)'); halo.addColorStop(.5, 'rgba(255,255,255,.06)'); halo.addColorStop(1, 'rgba(255,255,255,0)');
  g.fillStyle = halo; g.fillRect(0, 0, P, P);
  const N = 120, R = P * .34;
  for (let k = 0; k < N; k++) {
    const r = R * Math.sqrt((k + .5) / N), a = k * GA, u = r / R;
    g.fillStyle = `rgba(255,255,255,${(.95 - u * .55).toFixed(3)})`;
    g.beginPath(); g.arc(c + r * Math.cos(a), c + r * Math.sin(a), P * (.011 + u * .012), 0, Math.PI * 2); g.fill();
  }
}, 256);
// a seed pod for a session: an open ring of florets on the same spiral, the centre left clear
const pod = makeTex((g, P) => {
  const c = P / 2, N = 260, R = P * .44;
  for (let k = 120; k < N; k++) {
    const r = R * Math.sqrt((k + .5) / N), a = k * GA, u = (k - 120) / (N - 120);
    g.fillStyle = `rgba(255,255,255,${(.85 - u * .5).toFixed(3)})`;
    g.beginPath(); g.arc(c + r * Math.cos(a), c + r * Math.sin(a), P * (.008 + (1 - u) * .006), 0, Math.PI * 2); g.fill();
  }
}, 256);
const ring = makeTex(g => { g.strokeStyle = 'rgba(255,255,255,.9)'; g.lineWidth = 3.5; g.beginPath(); g.arc(64, 64, 52, 0, Math.PI * 2); g.stroke(); const r = g.createRadialGradient(64, 64, 40, 64, 64, 64); r.addColorStop(0, 'rgba(255,255,255,0)'); r.addColorStop(.8, 'rgba(255,255,255,.16)'); r.addColorStop(1, 'rgba(255,255,255,0)'); g.fillStyle = r; g.fillRect(0, 0, 128, 128); });
// a ring of spores: deleted or moved files, and the slow outer orbit of a session
const dash = makeTex(g => { g.fillStyle = 'rgba(255,255,255,.95)'; for (let i = 0; i < 34; i++) { const a = i / 34 * Math.PI * 2; g.beginPath(); g.arc(64 + 52 * Math.cos(a), 64 + 52 * Math.sin(a), i % 2 ? 1.6 : 2.6, 0, Math.PI * 2); g.fill(); } });
const sprite = (tex, color, size, opacity = 1) => {
  const m = new THREE.SpriteMaterial({ map: tex, color: new THREE.Color(color), transparent: true, opacity, depthWrite: false, blending: THREE.AdditiveBlending });
  const s = new THREE.Sprite(m); s.scale.set(size, size, 1); s.userData.base = opacity;
  s.raycast = () => {};   // the glow's see-through edge must not catch clicks meant for a node behind it
  return s;
};
// what a click or hover actually hits: a small invisible ball the size of the bright core
const HIT_GEO = new THREE.SphereGeometry(1, 10, 8), HIT_MAT = new THREE.MeshBasicMaterial({ visible: false });
const hitBall = r => { const m = new THREE.Mesh(HIT_GEO, HIT_MAT); m.scale.setScalar(r); return m; };

/* ================================================================ node look */
// two files with the same name (a copy, for instance) get their folder in the label so they can be told apart
const nameCount = new Map(); files.forEach(f => nameCount.set(f.name.toLowerCase(), (nameCount.get(f.name.toLowerCase()) || 0) + 1));
const labelName = f => nameCount.get(f.name.toLowerCase()) > 1 ? (f.folder.split(/[\\/]/).filter(Boolean).pop() || '') + '\\' + f.name : f.name;
const labelEl = (text, cls) => { const d = document.createElement('div'); d.className = cls; d.textContent = text; return d; };
function nodeObject(n) {
  // the graph rebuilds a node's look when it comes back after the replay or a filter; drop the old name tag first
  if (n.label && n.label.element) n.label.element.remove();
  const g = new THREE.Group(); n.parts = [];
  if (n.type === 'session') {
    const core = sprite(glow, '#FFF6DC', 24, .8); const halo = sprite(pod, '#F3EDCB', 58, .6); const outer = sprite(dash, '#DCEB78', 74, .26);
    g.add(core, halo, outer, hitBall(13)); n.parts.push(core, halo, outer); n.spin = outer;
    const lab = new CSS2DObject(labelEl(n.s.title, 'lbl lbl-session')); lab.position.set(0, -30, 0); g.add(lab); n.label = lab;
    return g;
  }
  const f = n.f, col = commColor(n.comm);
  const size = 14 + Math.min(20, Math.log2(1 + f.ev.length) * 5.2);
  const core = sprite(seed, col, size * 1.32, .95); n.hit = hitBall(Math.max(5, size * .3)); g.add(core, n.hit); n.parts.push(core); n.coreScale = size * 1.32;
  // a large map keeps one sprite per file so it stays smooth on an ordinary laptop
  if (!big) { const pin = sprite(glow, '#FFFBEA', size * .26, .85); g.add(pin); n.parts.push(pin); }
  const st = STATE[f.state];
  if (!big && f.state !== 'other' && f.state !== 'safe') {
    const r = sprite(f.state === 'gone' || f.state === 'moved' ? dash : ring, st[1], size * 1.55, .5); g.add(r); n.parts.push(r);
    if (f.state === 'risk') n.breathe = r;
  }
  n.size = size;
  { const lab = new CSS2DObject(labelEl(labelName(f), 'lbl')); lab.position.set(0, -size * .62 - 4, 0); lab.visible = false; g.add(lab); n.label = lab; }
  return g;
}

/* ================================================================ scene */
const host = $('#graph');
const LINK = { touched: ['#E7E2B4', .9], 'same-request': ['#F4C552', .5], related: ['#8FE0B0', 1.1], copy: ['#9BE3D2', 1.4], move: ['#4FBFAE', 1.4], local: ['#8DB9F4', 1.4], lesson: ['#EBD48E', 1.4] };
const FLOW = new Set(['copy', 'move', 'local', 'lesson']);   // links that carry something from one file to the next
// links glow like stems in mist: added light, so they fade into the distance instead of drawing dark lines on the green sky
const LINK_MAT = Object.fromEntries(Object.entries(LINK).map(([k, [c]]) => [k, new THREE.MeshBasicMaterial({ color: c, transparent: true, opacity: k === 'same-request' ? .22 : FLOW.has(k) ? .55 : .3, blending: THREE.AdditiveBlending, depthWrite: false })]));
let selected = null, hovered = null, isolate = null, stateFilter = new Set(), replayT = null, previewComm = null;
const navHistory = [];
const canHover = matchMedia('(hover: hover) and (pointer: fine)').matches;

const Graph = new ForceGraph3D(host, { extraRenderers: [new CSS2DRenderer()], controlType: 'orbit' })
  .backgroundColor('#0B1A14')
  .showNavInfo(false)
  .graphData({ nodes, links })
  .nodeThreeObject(nodeObject)
  .nodeLabel(n => tooltip(n))
  .nodeVisibility(n => visibleNode(n))
  .linkVisibility(l => visibleLink(l))
  .linkColor(l => LINK[l.kind][0])
  .linkMaterial(l => LINK_MAT[l.kind])
  .linkWidth(l => FLOW.has(l.kind) ? 1.1 : 0)
  .linkCurvature(l => l.kind === 'related' ? .25 : FLOW.has(l.kind) ? .18 : l.kind === 'touched' && !big ? .1 : 0)
  .linkDirectionalParticles(l => FLOW.has(l.kind) && !big ? 2 : 0)
  .linkDirectionalParticleWidth(2.2)
  .linkDirectionalParticleSpeed(.006)
  .linkDirectionalParticleColor(l => LINK[l.kind][0])
  .enableNodeDrag(false)
  .cooldownTicks(big ? 60 : 160)
  .warmupTicks(big ? 20 : 60)
  .onNodeClick(n => select(n, { push: true }))
  .onNodeHover(n => { hovered = n || null; host.style.cursor = n ? 'pointer' : ''; refreshFocus(); })
  .onBackgroundClick(() => { if (selected) clearSelection(); });

// keep the machine-learned layout: every node is pulled toward its UMAP position
const anchor = k => { let ns = []; const f = a => { for (const n of ns) { n.vx += (n.ax - n.x) * k * a; n.vy += (n.ay - n.y) * k * a; n.vz += (n.az - n.z) * k * a; } }; f.initialize = x => { ns = x; }; return f; };
Graph.d3Force('anchor', anchor(.08));
Graph.d3Force('charge').strength(big ? -6 : -30);
Graph.d3Force('collide', forceCollide(n => n.type === 'session' ? 26 : (n.size || 14) * .6 + 3));
Graph.d3Force('link').distance(l => l.kind === 'touched' ? 70 : l.kind === 'related' ? 40 : 30).strength(l => l.kind === 'same-request' ? .01 : l.kind === 'touched' ? .02 : .08);
Graph.d3Force('center', null);

const scene = Graph.scene(), renderer = Graph.renderer(), controls = Graph.controls(), camera = Graph.camera();
renderer.toneMapping = THREE.ACESFilmicToneMapping; renderer.toneMappingExposure = 1.05;
scene.fog = new THREE.FogExp2(0x000000, .0013);
// the sky: a slow green nebula, lit warm from above, with faint far spores (procedural noise in a shader, no images)
const sky = new THREE.Mesh(new THREE.SphereGeometry(30000, 48, 32), new THREE.ShaderMaterial({
  side: THREE.BackSide, depthWrite: false, fog: false, uniforms: { time: { value: 0 } },
  vertexShader: 'varying vec3 vDir; void main(){ vDir = normalize(position); gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.0); }',
  fragmentShader: `uniform float time; varying vec3 vDir;
    float hash(vec3 p){ p = fract(p * .3183099 + .1); p *= 17.0; return fract(p.x * p.y * p.z * (p.x + p.y + p.z)); }
    float noise(vec3 x){ vec3 i = floor(x), f = fract(x); f = f * f * (3.0 - 2.0 * f);
      return mix(mix(mix(hash(i), hash(i + vec3(1,0,0)), f.x), mix(hash(i + vec3(0,1,0)), hash(i + vec3(1,1,0)), f.x), f.y),
                 mix(mix(hash(i + vec3(0,0,1)), hash(i + vec3(1,0,1)), f.x), mix(hash(i + vec3(0,1,1)), hash(i + vec3(1,1,1)), f.x), f.y), f.z); }
    float fbm(vec3 p){ float v = 0.0, a = .5; for (int i = 0; i < 5; i++) { v += a * noise(p); p = p * 2.03 + vec3(1.7, 9.2, 3.1); a *= .5; } return v; }
    void main(){
      vec3 d = normalize(vDir);
      vec3 q = d * 2.1 + vec3(0.0, time * .004, time * .002);
      float w = fbm(q + fbm(q * 1.7 + 4.0) * 1.3);          // domain-warped clouds
      float fil = pow(fbm(d * 5.5 - w * 1.4), 2.2);          // finer filaments, like moss under glass
      vec3 deep = vec3(.010, .030, .022), moss = vec3(.030, .072, .046), mist = vec3(.060, .135, .110), pollen = vec3(.150, .135, .060);
      vec3 col = mix(deep, moss, smoothstep(.25, .75, w));
      col = mix(col, mist, smoothstep(.55, .95, w) * .85 + fil * .35);
      float sun = pow(max(dot(d, normalize(vec3(-.35, .8, -.45))), 0.0), 5.0);   // warm light from above and behind
      col += pollen * sun * (.55 + .45 * w);
      col += vec3(.012, .022, .016) * (d.y * .5 + .5);       // lighter overhead, deeper below
      vec3 g = floor(d * 380.0); float s = hash(g);
      col += vec3(.55, .60, .40) * step(.9965, s) * smoothstep(.5, 1.0, fract(s * 91.0)) * (.4 + .6 * w);   // far spores
      gl_FragColor = vec4(col, 1.0);
    }`
}));
// painted once into a cube map at start, so the sky costs nothing per frame (it holds still; the pollen moves)
{
  const skyScene = new THREE.Scene(); skyScene.add(sky);
  const rt = new THREE.WebGLCubeRenderTarget(narrow() ? 512 : 1024, { type: THREE.HalfFloatType, generateMipmaps: true, minFilter: THREE.LinearMipmapLinearFilter });
  const cc = new THREE.CubeCamera(1, 100000, rt); skyScene.add(cc);
  sky.material.uniforms.time.value = 13.0; cc.update(renderer, skyScene);
  scene.background = rt.texture; sky.geometry.dispose(); sky.material.dispose();
}
scene.fog = new THREE.FogExp2(0x000000, .0013);   // black fog on added light: far nodes fade into the sky, they never darken it
// drifting pollen: soft motes that sway on slow sine paths around the map, so depth reads while it turns
const pollen = (() => {
  const n = 1400, pos = new Float32Array(n * 3), rnd = new Float32Array(n), R = Math.max(260, SCALE * 1.1);
  for (let i = 0; i < n; i++) { const r = R * (.35 + Math.pow(Math.random(), .7) * 2.3), t = Math.random() * Math.PI * 2, p = Math.acos(2 * Math.random() - 1); pos.set([r * Math.sin(p) * Math.cos(t), r * Math.cos(p) * .7, r * Math.sin(p) * Math.sin(t)], i * 3); rnd[i] = Math.random(); }
  const geo = new THREE.BufferGeometry(); geo.setAttribute('position', new THREE.BufferAttribute(pos, 3)); geo.setAttribute('rnd', new THREE.BufferAttribute(rnd, 1));
  const mat = new THREE.ShaderMaterial({
    transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, fog: false,
    uniforms: { time: { value: 0 }, px: { value: Math.min(2, devicePixelRatio || 1) }, fade: { value: 1 / (R * 4) } },
    vertexShader: `attribute float rnd; uniform float time, px, fade; varying float vA; varying float vR;
      void main(){
        vec3 p = position + vec3(sin(time * .11 + rnd * 40.0), sin(time * .07 + rnd * 23.0) * 1.4, cos(time * .09 + rnd * 31.0)) * (18.0 + rnd * 26.0);
        vec4 mv = modelViewMatrix * vec4(p, 1.0); gl_Position = projectionMatrix * mv;
        float dist = -mv.z; gl_PointSize = px * (2.0 + rnd * 5.0) * 420.0 / max(dist, 1.0);
        vA = (.25 + .45 * rnd) * exp(-dist * fade) * (.6 + .4 * sin(time * .8 + rnd * 60.0)); vR = rnd;
      }`,
    fragmentShader: `varying float vA; varying float vR;
      void main(){ vec2 c = gl_PointCoord - .5; float d = length(c); if (d > .5) discard;
        float a = smoothstep(.5, .0, d); a *= a;
        vec3 col = mix(vec3(.86, .93, .50), vec3(1.0, .82, .42), step(.72, vR));
        gl_FragColor = vec4(col * a * vA, 1.0); }`
  });
  const pts = new THREE.Points(geo, mat); pts.frustumCulled = false; scene.add(pts); return mat;
})();
// group names float over their regions, like a brain atlas
const regionLabels = [];
D.communities.forEach(c => {
  const mine = nodes.filter(n => n.type === 'file' && n.comm === c.id);
  if (mine.length < 3 || D.communities.filter(x => x.size > c.size).length >= 14) return;   // name the 14 largest groups at most
  const o = new THREE.Object3D();
  const el = labelEl(c.name, 'lbl lbl-region'); el.style.color = commColor(c.id);
  o.add(new CSS2DObject(el)); scene.add(o);
  regionLabels.push({ o, mine, el, id: c.id });
});

/* ---------- post: soft bloom, lens fringe toward the edges, grain, vignette, then colour output */
const composer = Graph.postProcessingComposer();
const bloom = new UnrealBloomPass(new THREE.Vector2(innerWidth, innerHeight), .72, .6, .4);
const lens = new ShaderPass({
  uniforms: { tDiffuse: { value: null }, amount: { value: .007 }, time: { value: 0 }, res: { value: new THREE.Vector2(innerWidth, innerHeight) } },
  vertexShader: 'varying vec2 vUv; void main(){ vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.0); }',
  fragmentShader: `uniform sampler2D tDiffuse; uniform float amount; uniform float time; uniform vec2 res; varying vec2 vUv;
    float h(vec2 p){ return fract(sin(dot(p, vec2(12.9898,78.233))) * 43758.5453); }
    void main(){
      vec2 c = vUv - .5; float d = dot(c, c);
      vec2 o = c * d * amount * 4.0;
      vec3 col = vec3(texture2D(tDiffuse, vUv + o).r, texture2D(tDiffuse, vUv).g, texture2D(tDiffuse, vUv - o).b);
      float v = smoothstep(.95, .18, length(c * vec2(res.x/res.y, 1.0)) * .9);
      col *= mix(vec3(.50, .64, .56), vec3(1.0), v);                  // a green vignette, never a black one
      col += vec3(.030, .040, .022) * smoothstep(.95, .0, length((vUv - vec2(.22, 1.08)) * vec2(res.x/res.y, 1.0)));   // soft light from the top
      col += vec3(.008, .012, .009) * v;
      col += (h(vUv * res + fract(time) * 97.0) - .5) * .012;
      gl_FragColor = vec4(col, 1.0);
    }`
});
composer.addPass(bloom); composer.addPass(new OutputPass()); composer.addPass(lens);

/* motion: a ring of light spreads from a seed when you pick it or step through its life, and a slow dashed ring
   circles whatever is selected, so the eye finds it again after the camera moves */
const ripples = [];
function ripple(n, col) {
  if (reduceMotion || !n || n.x === undefined) return;
  const sp = sprite(ring, col || '#F3EDCB', 10, .85); sp.position.set(n.x, n.y, n.z); scene.add(sp);
  ripples.push({ sp, n, t0: performance.now(), size: n.type === 'session' ? 40 : (n.size || 20) });
  if (ripples.length > 8) { const r = ripples.shift(); scene.remove(r.sp); r.sp.material.dispose(); }
}
const selRing = sprite(dash, '#F3EDCB', 10, 0); selRing.visible = false; scene.add(selRing);
function stepMotion(now, t) {
  for (let i = ripples.length - 1; i >= 0; i--) {
    const r = ripples[i], k = (now - r.t0) / 1100;
    if (k >= 1) { scene.remove(r.sp); r.sp.material.dispose(); ripples.splice(i, 1); continue; }
    const e = 1 - Math.pow(1 - k, 3); r.sp.position.set(r.n.x, r.n.y, r.n.z); r.sp.scale.setScalar(r.size * (1.1 + 2.6 * e)); r.sp.material.opacity = .85 * (1 - k) * (1 - k);
  }
  const want = selected && visibleNode(selected) ? .55 : 0, o = selRing.material.opacity + (want - selRing.material.opacity) * .12;
  selRing.material.opacity = o; selRing.visible = o > .01;
  if (selected && selRing.visible) { const sz = (selected.type === 'session' ? 46 : (selected.size || 20)) * 2.25; selRing.position.set(selected.x, selected.y, selected.z); selRing.scale.setScalar(sz * (1 + (reduceMotion ? 0 : Math.sin(t * 2.2) * .035))); selRing.material.rotation = reduceMotion ? 0 : -t * .35; }
  // a seed you point at, or the one selected, swells a little; it eases back when you move on
  nodes.forEach(n => {
    if (n.type !== 'file' || !n.parts || n.pulse) return;
    const goal = (hovered === n ? 1 : selected === n ? .6 : 0), hk = n.hk || 0;
    if (goal === 0 && hk < .002) { if (hk) { n.hk = 0; n.parts[0].scale.setScalar(n.coreScale); } return; }
    n.hk = hk + (goal - hk) * (reduceMotion ? 1 : .16); n.parts[0].scale.setScalar(n.coreScale * (1 + .34 * n.hk));
  });
}

/* ================================================================ visibility, focus */
function visibleNode(n) {
  if (replayT !== null && n.born > replayT) return false;
  if (n.type === 'file' && stateFilter.size && !stateFilter.has(n.f.state)) return false;
  return true;
}
function visibleLink(l) {
  const a = typeof l.source === 'object' ? l.source : nodeById.get(l.source), b = typeof l.target === 'object' ? l.target : nodeById.get(l.target);
  if (!visibleNode(a) || !visibleNode(b)) return false;
  const f = selected || hovered;
  if (l.kind === 'same-request') return !!f && (a === f || b === f);
  if ((l.kind === 'touched' || l.kind === 'related') && (big || layoutMode === 'sun')) return !!f && (a === f || b === f);
  return true;
}
const focusSet = () => {
  const f = selected || hovered;
  if (f) { const s = new Set(neighbours.get(f.id)); s.add(f.id); return s; }
  if (previewComm !== null) return new Set(nodes.filter(n => n.type === 'session' || n.comm === previewComm).map(n => n.id));
  if (isolate !== null) return new Set(nodes.filter(n => n.type === 'session' || n.comm === isolate).map(n => n.id));
  return null;
};
let lastFocusKey = '';
function refreshFocus(force) {
  const fs = focusSet();
  const key = (selected?.id || '') + '|' + (hovered?.id || '') + '|' + isolate + '|' + previewComm;
  nodes.forEach(n => {
    if (!n.parts) return;
    const on = !fs || fs.has(n.id);
    n.parts.forEach(p => { p.material.opacity = p.userData.base * (on ? 1 : .09); });
    if (n.label) n.label.element.classList.toggle('dim', !on);
  });
  regionLabels.forEach(r => r.el.classList.toggle('dim', !!fs && !r.mine.some(n => fs.has(n.id))));
  if (layoutMode === 'sun' && !morph) heads.forEach(h => { h.sp.material.opacity = h.sp.userData.base * (!fs || h.mine.some(n => fs.has(n.id)) ? 1 : .2); });
  if (key !== lastFocusKey || force) { lastFocusKey = key; Graph.linkVisibility(Graph.linkVisibility()); }
  updateLabels(true);
}

/* labels: names show for what you point at, what is selected and its neighbours, and the nearest few */
let labelTick = 0;
const tmpV = new THREE.Vector3();
function updateLabels(now) {
  const t = performance.now(); if (!now && t - labelTick < 180) return; labelTick = t;
  const fs = focusSet(); const cam = camera.position;
  const cand = [];
  nodes.forEach(n => {
    if (!n.label) return;
    // a node hidden by the replay or a filter leaves the scene, and the label renderer stops updating its name tag,
    // so the tag is hidden here or it would stay frozen on screen where the node last was
    if (!visibleNode(n)) { n.label.visible = false; n.label.element.style.display = 'none'; return; }
    if (n.type !== 'file') return;
    const d = tmpV.set(n.x, n.y, n.z).distanceTo(cam);
    const must = n === selected || n === hovered || (fs && (selected || hovered) && fs.has(n.id));
    cand.push({ n, d, must });
  });
  cand.sort((a, b) => a.d - b.d);
  if (sessions.length > 12) {   // with many sessions, name only the few nearest the camera and any in focus
    const ss = nodes.filter(n => n.type === 'session' && n.label).map(n => ({ n, d: tmpV.set(n.x, n.y, n.z).distanceTo(cam) })).sort((a, b) => a.d - b.d);
    ss.forEach((o, i) => { const v = visibleNode(o.n) && (o.n === selected || o.n === hovered || (fs && (selected || hovered) && fs.has(o.n.id)) || (!selected && !hovered && i < 5)); o.n.label.visible = v; if (!v) o.n.label.element.style.display = 'none'; });
  }
  let shown = 0; const cap = narrow() ? 6 : 14;
  cand.forEach(c => { const v = c.must || (!selected && !hovered && shown < cap && c.d < 420); if (v && !c.must) shown++; c.n.label.visible = v; if (!v) c.n.label.element.style.display = 'none'; c.n.label.element.classList.toggle('hot', c.n === selected || c.n === hovered); });
}
// keep labels from sitting on top of each other: the most important label keeps its place,
// the next one tries just above or below, and a label with no free spot fades out until the view changes
// the glass panels count as taken space, so no label sits under the rail, the story panel or the timeline
let uiCache = null, uiKey = '';
function uiRects() {
  const key = innerWidth + 'x' + innerHeight + document.body.className + Math.floor(performance.now() / 400);
  if (key !== uiKey) {
    uiKey = key; uiCache = [];
    const box = el => { if (!el) return; const r = el.getBoundingClientRect(); if (r.width && r.right > 0 && r.left < innerWidth && r.bottom > 0 && r.top < innerHeight) uiCache.push({ l: r.left, r: r.right, t: r.top, b: r.bottom }); };
    box($('#timeline')); box($('.brand')); if (document.body.classList.contains('map-peek')) box($('#peek'));
    if (!narrow()) box($('#rail')); else if (document.body.classList.contains('rail-open')) box($('#rail'));
    if (document.body.classList.contains('has-panel')) { if (narrow()) uiCache.push({ l: 0, r: innerWidth, t: innerHeight * .32 - 96, b: innerHeight }); else uiCache.push({ l: innerWidth - 450, r: innerWidth, t: 0, b: innerHeight }); }
    if (narrow()) box($('#rail-toggle'));
  }
  return uiCache.slice();
}
// a crowded label tries just above or below its node before it fades
// (spots one golden angle apart were tried too; on the test maps they placed no more labels, so the simpler stack stays)
const spotCache = new Map();
function labelSpots(h) {
  if (spotCache.has(h)) return spotCache.get(h);
  const out = [0, -(h + 3), h + 3, -2 * (h + 3), 2 * (h + 3)].map(t => [0, t]); spotCache.set(h, out); return out;
}
function declutter() {
  const W = innerWidth, Hh = innerHeight, order = [];
  const add = (obj, el, must) => { if (obj && el && obj.visible && el.style.display !== 'none') order.push({ obj, el, must }); };
  if (selected && selected.label) add(selected.label, selected.label.element, !(narrow() && document.body.classList.contains('has-panel')));
  if (hovered && hovered.label && hovered !== selected) add(hovered.label, hovered.label.element, true);
  nodes.forEach(n => { if (n.type === 'session' && n.label && n !== selected && n !== hovered && visibleNode(n)) add(n.label, n.label.element, false); });
  regionLabels.forEach(r => add(r.o.children[0], r.el, false));
  nodes.forEach(n => { if (n.type === 'file' && n.label && n !== selected && n !== hovered) add(n.label, n.label.element, false); });
  const placed = uiRects();
  const hit = r => placed.some(p => r.l < p.r + 6 && r.r > p.l - 6 && r.t < p.b + 2 && r.b > p.t - 2);
  for (const o of order) {
    let ancestorsVisible = true; for (let a = o.obj.parent; a; a = a.parent) if (!a.visible) { ancestorsVisible = false; break; }
    if (!ancestorsVisible) continue;
    o.obj.getWorldPosition(tmpV); tmpV.project(camera);
    if (tmpV.z > 1 || tmpV.z < -1) continue;
    const key = o.el.className.replace(' clash', ''); if (o.el._k !== key || !o.el._w) { o.el._k = key; o.el._w = o.el.offsetWidth; o.el._h = o.el.offsetHeight; }
    const cx = (tmpV.x * .5 + .5) * W, cy = (-tmpV.y * .5 + .5) * Hh, w = o.el._w, h = o.el._h;
    if (!w) continue;
    let dy = null, dx = 0;
    for (const [tx, t] of labelSpots(h)) { const r = { l: cx - w / 2 + tx, r: cx + w / 2 + tx, t: cy - h / 2 + t, b: cy + h / 2 + t }; if (r.l >= 2 && r.r <= W - 2 && r.t >= 2 && r.b <= Hh - 2 && !hit(r)) { dy = t; dx = tx; placed.push(r); break; } }
    if (dy === null && o.must) { dy = 0; dx = 0; placed.push({ l: cx - w / 2, r: cx + w / 2, t: cy - h / 2, b: cy + h / 2 }); }
    const clash = dy === null;
    if (o.el._clash !== clash) { o.el._clash = clash; o.el.classList.toggle('clash', clash); }
    if (!clash && (o.el._dy !== dy || o.el._dx !== dx)) { o.el._dy = dy; o.el._dx = dx; o.el.style.translate = `${dx}px ${dy}px`; }
  }
}

/* ================================================================ tooltip */
function tooltip(n) {
  if (n.type === 'session') return `<b>${esc(n.s.title)}</b><span>Session · ${esc(n.s.from)} to ${esc(n.s.to)}</span><span>${n.files.length} files touched</span>`;
  const f = n.f, a = fmtTime(f.born), z = fmtTime(f.last);
  const comm = D.communities.find(c => c.id === f.community);
  return `${PV.tooltipThumb(f)}<b>${esc(f.name)}</b><span>${esc(STATE[f.state][0])} · ${f.ev.length} step${f.ev.length === 1 ? '' : 's'}</span><span>${esc(a.day)}, ${esc(a.t)} to ${esc(z.day)}, ${esc(z.t)}</span><span class="tt-path">${esc(f.folder)}</span>${comm ? `<span><i style="background:${commColor(comm.id)}"></i>${esc(comm.name)}</span>` : ''}`;
}

/* ================================================================ camera */
const radius = Math.max(120, ...nodes.map(n => Math.hypot(n.ax, n.ay, n.az)));
const fitSphere = () => {
  const vis = nodes.filter(n => visibleNode(n)); const use = vis.length ? vis : nodes;
  const c = use.reduce((a, n) => { a.x += n.x; a.y += n.y; a.z += n.z; return a; }, { x: 0, y: 0, z: 0 }); c.x /= use.length; c.y /= use.length; c.z /= use.length;
  const r = Math.max(60, ...use.map(n => Math.hypot(n.x - c.x, n.y - c.y, n.z - c.z) + (n.size || 20) * .6));
  return { c, r };
};
let homeTarget = { x: 0, y: 0, z: 0 };
const home = () => {
  const { c, r } = fitSphere(); homeTarget = c;
  const vfov = camera.fov * Math.PI / 360, hfov = Math.atan(Math.tan(vfov) * camera.aspect);
  // on a tall phone screen the width is the tight side, so the map is fitted to the width
  const d = narrow() ? r / Math.sin(Math.min(vfov, hfov)) * (layoutMode === 'sun' ? .9 : .78) : r / Math.sin(Math.min(vfov, hfov)) * (layoutMode === 'sun' ? .98 : .86);
  const dir = layoutMode === 'sun' ? new THREE.Vector3(0, .06, 1).normalize() : new THREE.Vector3(.16, .38, 1).normalize();
  scene.fog.density = .5 / (d + r);
  return { x: c.x + dir.x * d, y: c.y + dir.y * d, z: c.z + dir.z * d };
};

controls.autoRotate = !reduceMotion; controls.autoRotateSpeed = .32; controls.enableDamping = true; controls.dampingFactor = .08;
let idleTimer = null;
const pauseRotate = () => { controls.autoRotate = false; clearTimeout(idleTimer); if (!selected && !reduceMotion) idleTimer = setTimeout(() => { if (!selected && replayT === null && layoutMode === 'map') controls.autoRotate = true; }, 14000); };
host.addEventListener('pointerdown', pauseRotate); host.addEventListener('wheel', pauseRotate, { passive: true });
function fly(n, dist = 95) {
  const len = Math.hypot(n.x, n.y, n.z) || 1, r = 1 + dist / len;
  // the sunflower view is a flat field facing you, so the camera comes in from the front, not from the middle out
  if (layoutMode === 'sun' && n.head) dist = Math.max(dist, n.head.r * 2.4);   // close enough to read the seed, far enough to see its whole head
  const pos = layoutMode === 'sun' ? { x: n.x, y: n.y + dist * .06, z: n.z + dist * 1.15 } : len > 1 ? { x: n.x * r, y: n.y * r + 18, z: n.z * r } : { x: 0, y: 30, z: dist };
  controls.autoRotate = false; clearTimeout(idleTimer);
  Graph.cameraPosition(pos, { x: n.x, y: n.y, z: n.z }, reduceMotion ? 0 : 1400);
}
const goHome = () => { const h = home(); Graph.cameraPosition(h, homeTarget, reduceMotion ? 0 : 1400); };

/* ================================================================ layout: learned map or sunflower */
// Sunflower: each group becomes a seed head. Its oldest file sits in the middle and every newer file
// one golden angle (137.5 degrees) further round, so a group's age reads from the centre out.
const hasSun = nodes.some(n => n.sun);
// Romanesco: a big group splits into smaller seed heads, each a spiral of its own, set out on a larger golden spiral.
// Every head gets a faint seed disc behind its files, in the group's colour.
const heads = [];
if (hasSun) {
  const byHead = new Map();
  nodes.forEach(n => { if (n.type === 'file' && n.sun) { const k = n.comm + ':' + (n.f.sub ?? 0); if (!byHead.has(k)) byHead.set(k, []); byHead.get(k).push(n); } });
  const at = new Map(((D.sun && D.sun.heads) || []).map(h => [h.g + ':' + h.s, h.at.map((v, i) => v * SCALE * (i < 2 ? SUN_K : 1))]));
  byHead.forEach((mine, key) => {
    if (mine.length < 3) return;
    const id = mine[0].comm;
    mine.sort((a, b) => (a.f.ks ?? 0) - (b.f.ks ?? 0));
    const c = at.get(key) || [0, 1, 2].map(i => mine.reduce((a, n) => a + n.sun[i], 0) / mine.length);
    const r = Math.max(...mine.map(n => Math.hypot(n.sun[0] - c[0], n.sun[1] - c[1]))) + 16;
    const sp = sprite(seed, commColor(id), r * 2.5, .16); sp.position.set(c[0], c[1], c[2] - 6); sp.material.opacity = 0; sp.visible = false; scene.add(sp);
    const h = { sp, id, key, mine, r, c }; heads.push(h); mine.forEach(n => { n.head = h; });
  });
}

/* spiral guides: in a real sunflower the seeds line up in two sets of spirals, counted by neighbouring Fibonacci
   numbers (13 and 21, 21 and 34, ...). Each file is joined to its two nearest later neighbours along those
   counts, so the spirals that show are the ones the seeds really form. Files sit by age, oldest in the middle,
   so how far out a file sits on its spiral says how late it came; the lines brighten toward the newest ring. */
const FIB = [1, 2, 3, 5, 8, 13, 21, 34, 55, 89];
const guide = { segs: [], geo: null, mat: null, line: null };
if (hasSun && D.sun && D.sun.c) {
  const sp = SUN_GAP * SUN_K;   // the usual gap between neighbouring seeds
  heads.forEach(h => {
    const n = h.mine.length; if (n < 21 || h.mine.some(m => m.f.ks === undefined)) return;
    h.mine.forEach((a, k) => {
      const opts = FIB.filter(m => k + m < n).map(m => ({ m, d: Math.hypot(h.mine[k + m].sun[0] - a.sun[0], h.mine[k + m].sun[1] - a.sun[1]) })).sort((x, y) => x.d - y.d).slice(0, 2);
      opts.forEach(o => { if (o.d < sp * 1.9) guide.segs.push({ a, b: h.mine[k + o.m], h, w: (FIB.indexOf(o.m) % 2 ? .62 : 1) * (.22 + .78 * (k + o.m) / (n - 1)) }); });
    });
  });
  if (guide.segs.length) {
    const pos = new Float32Array(guide.segs.length * 6), col = new Float32Array(guide.segs.length * 6);
    guide.segs.forEach((g, i) => { pos.set([g.a.sun[0], g.a.sun[1], g.a.sun[2] - 3, g.b.sun[0], g.b.sun[1], g.b.sun[2] - 3], i * 6); g.col = new THREE.Color(commColor(g.h.id)); });
    guide.geo = new THREE.BufferGeometry(); guide.geo.setAttribute('position', new THREE.BufferAttribute(pos, 3)); guide.geo.setAttribute('color', new THREE.BufferAttribute(col, 3));
    guide.mat = new THREE.LineBasicMaterial({ vertexColors: true, transparent: true, opacity: 0, blending: THREE.AdditiveBlending, depthWrite: false });
    guide.line = new THREE.LineSegments(guide.geo, guide.mat); guide.line.visible = false; guide.line.frustumCulled = false; guide.line.raycast = () => {}; scene.add(guide.line);
  }
}
let guideKey = '';
function guideColours(force) {
  if (!guide.line) return;
  const fs = focusSet(), key = (selected?.id || '') + '|' + (hovered?.id || '') + '|' + isolate + '|' + replayT + '|' + [...stateFilter].join();
  if (key === guideKey && !force) return; guideKey = key;
  const col = guide.geo.attributes.color.array;
  guide.segs.forEach((g, i) => {
    const on = visibleNode(g.a) && visibleNode(g.b);
    const k = on ? g.w * (!fs || (fs.has(g.a.id) && fs.has(g.b.id)) ? 1 : .12) : 0;
    col[i * 6] = col[i * 6 + 3] = g.col.r * k; col[i * 6 + 1] = col[i * 6 + 4] = g.col.g * k; col[i * 6 + 2] = col[i * 6 + 5] = g.col.b * k;
  });
  guide.geo.attributes.color.needsUpdate = true;
}
const GUIDE_OPACITY = .42;

let layoutMode = 'map', morph = null;
const sessionTarget = (n, key) => {
  const pts = n.files.map(f => nodeById.get(f.id)).map(m => key === 'sun' ? m.sun : [m.home.x, m.home.y, m.home.z]).filter(Boolean);
  const c = pts.reduce((a, p) => [a[0] + p[0], a[1] + p[1], a[2] + p[2]], [0, 0, 0]).map(v => v / Math.max(1, pts.length));
  const len = Math.hypot(...c) || 1, push = 1 + 70 / len; return [c[0] * push, c[1] * push + 40, c[2] * push];
};
function setLayout(mode) {
  if (!hasSun || mode === layoutMode || morph) return;
  Graph.linkVisibility(Graph.linkVisibility());
  if (layoutMode === 'map') nodes.forEach(n => { n.home = { x: n.x, y: n.y, z: n.z }; });
  layoutMode = mode;
  document.querySelectorAll('[data-layout]').forEach(b => { const on = b.dataset.layout === mode; b.classList.toggle('on', on); b.setAttribute('aria-pressed', on); });
  const to = new Map();
  nodes.forEach(n => { if (n.type === 'file') to.set(n, mode === 'sun' ? n.sun : [n.home.x, n.home.y, n.home.z]); });
  nodes.forEach(n => { if (n.type === 'session') to.set(n, mode === 'sun' ? sessionTarget(n, 'sun') : [n.home.x, n.home.y, n.home.z]); });
  controls.autoRotate = false; clearTimeout(idleTimer);
  heads.forEach(h => { h.sp.visible = true; });
  if (guide.line) { guide.line.visible = true; guideColours(true); }
  morph = { t0: performance.now(), dur: reduceMotion ? 0 : 1700, from: new Map(nodes.map(n => [n, [n.x, n.y, n.z]])), to, done: false };
  Graph.cooldownTicks(Infinity); Graph.d3ReheatSimulation();
}
function stepMorph(now) {
  if (!morph) return;
  if (morph.done) {   // the last frame was drawn at the target; let the engine stop, then frame the new shape
    Graph.cooldownTicks(big ? 60 : 160);
    if (layoutMode === 'map') nodes.forEach(n => { n.fx = n.fy = n.fz = undefined; n.ax = n.home.x; n.ay = n.home.y; n.az = n.home.z; n.vx = n.vy = n.vz = 0; });
    morph = null; Graph.linkVisibility(Graph.linkVisibility()); controls.autoRotate = layoutMode === 'map' && !reduceMotion && !selected && replayT === null;
    if (!selected) goHome(); else fly(selected, selected.type === 'session' ? 300 : 210);
    return;
  }
  const k = morph.dur ? Math.min(1, (now - morph.t0) / morph.dur) : 1, e = k < .5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2;
  morph.from.forEach((a, n) => {
    const b = morph.to.get(n);
    // files lift a little off the straight path, like seeds carried on air
    const lift = Math.sin(e * Math.PI) * (n.type === 'file' ? 18 + (n.f.community % 5) * 6 : 0);
    n.fx = a[0] + (b[0] - a[0]) * e; n.fy = a[1] + (b[1] - a[1]) * e + lift; n.fz = a[2] + (b[2] - a[2]) * e;
  });
  const vis = layoutMode === 'sun' ? e : 1 - e;
  heads.forEach(h => { h.sp.material.opacity = h.sp.userData.base * vis * (isolate === null || isolate === h.id ? 1 : .25); if (k >= 1 && layoutMode === 'map') h.sp.visible = false; });
  if (guide.line) { guide.mat.opacity = GUIDE_OPACITY * vis * vis * vis; if (k >= 1 && layoutMode === 'map') guide.line.visible = false; }
  if (k >= 1) morph.done = true;
}
document.querySelectorAll('[data-layout]').forEach(b => { b.addEventListener('click', () => setLayout(b.dataset.layout)); if (!hasSun) b.hidden = true; });
{ const lay = document.querySelector('.layout'); if (lay) { const shown = [...lay.children].filter(b => !b.hidden && !(b.dataset.view && !(D.files || []).some(f => (f.pv || []).length))).length; lay.style.setProperty('--cols', Math.max(1, shown)); if (!shown) lay.hidden = true; } }

/* ================================================================ story panel */
const shortT = t => String(t).replace(/^(\d+:\d\d):\d\d/, '$1');
const panel = $('#panel'), body = $('#panel-body');
let paused = false;
const PV = initPreviews({ D, esc, files, commColor, reduceMotion, narrow, canHover,
  // a version picked in Examine moves the life slider too, when that file is the one in the story panel
  goStep(i, f) { if (f && LR.f !== f) return; if (!LR.f) return; lrStop(); LR.quietUntil = performance.now() + 900; lrSet(Math.max(0, Math.min(LR.f.ev.length - 1, i)), {}); },
  showOnMap(f) { const n = nodeById.get(f.id); if (!n) return; if (replayT !== null && !visibleNode(n)) stopReplay(true); if (stateFilter.size && !stateFilter.has(f.state)) { stateFilter.clear(); renderStates(); Graph.nodeVisibility(Graph.nodeVisibility()); } if (selected !== n) select(n, { push: !!selected, noFly: true }); peekMap(n); },
  // while a full-screen view is open the map stops drawing, so the two never compete for the graphics card
  pause(on) { if (on === paused) return; paused = on; if (on) { Graph.pauseAnimation(); controls.autoRotate = false; } else { Graph.resumeAnimation(); pauseRotate(); } },
});
const galleryBtn = document.querySelector('[data-view="gallery"]');
const anyPreview = files.some(f => (f.pv || []).length);
if (galleryBtn) {
  if (!anyPreview) galleryBtn.hidden = true;
  galleryBtn.addEventListener('click', () => { if (narrow()) document.body.classList.remove('rail-open'); PV.openGallery(); });
}
function select(n, opts = {}) {
  if (!n) return;
  if (opts.push && selected && selected !== n) { navHistory.push(selected); if (navHistory.length > 30) navHistory.shift(); }
  if (!opts.push && !opts.back) navHistory.length = 0;
  const swap = panel.classList.contains('open');
  selected = n; hovered = null;
  refreshFocus();
  if (!opts.noFly) fly(n, n.type === 'session' ? 300 : 210);
  body.innerHTML = (navHistory.length ? `<button class="mini back" data-back type="button"><svg width="10" height="10" viewBox="0 0 10 10" aria-hidden="true"><path d="M6.5 1.5L3 5l3.5 3.5" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>Back to ${esc(navHistory[navHistory.length - 1].type === 'file' ? navHistory[navHistory.length - 1].f.name : navHistory[navHistory.length - 1].s.title)}</button>` : '') + (n.type === 'session' ? sessionHtml(n) : fileHtml(n.f));
  body.scrollTop = 0; body.classList.remove('scrolled');
  body.classList.remove('in', 'swap'); void body.offsetWidth; body.classList.add('in'); if (swap) body.classList.add('swap');
  countUp(body.querySelector('.facts b[data-count]'));
  ripple(n, n.type === 'file' ? commColor(n.comm) : '#F3EDCB'); n.pulse = n.type === 'file' ? performance.now() : n.pulse;
  lrInit(n);
  endPeek();
  panel.classList.add('open'); panel.setAttribute('aria-hidden', 'false');
  document.body.classList.add('has-panel');
  $('#search-results').hidden = true;
}
// "Show on the map": the story slides away so the file can be seen where it lives; a small pill brings the story back
const peekEl = $('#peek');
function peekMap(n) {
  panel.classList.remove('open'); panel.setAttribute('aria-hidden', 'true'); document.body.classList.remove('has-panel'); document.body.classList.add('map-peek');
  peekEl.querySelector('i').style.color = n.type === 'file' ? commColor(n.comm) : '#F3EDCB';
  peekEl.querySelector('.pk-n').textContent = n.f ? n.f.name : (n.name || '');
  peekEl.setAttribute('aria-label', `Open the story of ${n.f ? n.f.name : 'this'}`);
  peekEl.hidden = false; requestAnimationFrame(() => peekEl.classList.add('in'));
  fly(n, n.type === 'session' ? 320 : 240);
  ripple(n, n.type === 'file' ? commColor(n.comm) : '#F3EDCB'); n.pulse = performance.now();
  peekEl.focus({ preventScroll: true });
}
function endPeek() { if (peekEl.hidden) return; peekEl.classList.remove('in'); peekEl.hidden = true; document.body.classList.remove('map-peek'); }
peekEl.addEventListener('click', () => {
  if (!selected) { endPeek(); return; }
  endPeek(); panel.classList.add('open'); panel.setAttribute('aria-hidden', 'false'); document.body.classList.add('has-panel'); fly(selected, selected.type === 'session' ? 300 : 210);
  panel.querySelector('#panel-close')?.focus({ preventScroll: true });
});
function clearSelection() {
  endPeek();
  selected = null; navHistory.length = 0; lrStop(); LR.f = null; LR.n = null; PV.unbind(); lrMarks(); refreshFocus();
  panel.classList.remove('open'); panel.setAttribute('aria-hidden', 'true'); document.body.classList.remove('has-panel');
  pauseRotate();
}
function countUp(el) {
  if (!el) return; const to = +el.dataset.count; if (reduceMotion || to < 3) { el.textContent = to; return; }
  const t0 = performance.now(), dur = 650; el.textContent = 0;
  const tick = () => { const k = Math.min(1, (performance.now() - t0) / dur); el.textContent = Math.round(to * (1 - Math.pow(1 - k, 3))); if (k < 1 && el.isConnected) requestAnimationFrame(tick); };
  requestAnimationFrame(tick);
}
const link = (f, text) => `<button class="go" data-go="${esc(f.id)}"><i style="background:${commColor(f.community)}"></i>${esc(text || labelName(f))}</button>`;
const pathLink = p => { const f = p && fileByPath.get(p.toLowerCase()); return f ? link(f, f.path) : `<span class="path">${esc(p)}</span>`; };
function diffHtml(lines) {
  return `<pre class="diff">${lines.map(([s, t]) => `<span class="${s === '+' ? 'add' : s === '-' ? 'del' : 'ctx'}">${esc(s === ' ' ? '  ' : s + ' ')}${esc(t)}</span>`).join('\n')}</pre>`;
}
function eventHtml(e, f, i) {
  const [verb, col] = KIND[e.k] || [e.k, '#999'];
  const changes = e.diff ? e.diff.filter(d => d[0] !== ' ').length : 0;
  const diffLabel = !e.diff ? '' : e.exact ? (changes ? `Show the change (${changes} line${changes === 1 ? '' : 's'})` : 'Show what was written') : 'Show the command';
  return `<li style="--k:${col}" data-i="${i}">
    <div class="ev-when"><span>${esc(e.d)}</span><span>${esc(e.t)}</span></div>
    <div class="ev-body">
      <div class="ev-verb">${esc(verb)}<span class="ev-src">${e.src === 'Backup' ? 'from the backup log' : e.src === 'Local model' || e.src === 'Claude check' ? 'from the local model log' : e.src === 'File history' ? 'from Claude Code’s saved versions' : e.exact ? 'from the transcript' : 'from a command, change not recorded'}</span></div>
      <p>${esc(e.what)}</p>
      ${e.from ? `<div class="ev-rel">From ${pathLink(e.from)}</div>` : ''}
      ${e.to ? `<div class="ev-rel">${e.k === 'local' ? 'Answer at' : 'To'} ${pathLink(e.to)}</div>` : ''}
      ${e.inputs ? `<div class="ev-rel">Read ${e.inputs.map(pathLink).join(', ')}</div>` : ''}
      ${e.job ? `<div class="ev-rel ev-job">Job ${esc(e.job)}${e.model ? `, ${esc(e.model)}` : ''}${e.check && e.k === 'local' ? `, ${e.check === 'pending' ? 'waiting for Claude’s check' : 'Claude’s check: ' + esc(e.check)}` : ''}</div>` : ''}
      ${e.copyAt ? `<div class="ev-rel">${e.k === 'backup' ? 'Backup copy at' : 'Copy kept at'} <span class="path">${esc(e.copyAt)}</span></div>` : ''}
      ${e.keptAt ? `<div class="ev-rel">Version before it kept at <span class="path">${esc(e.keptAt)}</span></div>` : ''}
      ${e.why ? `<blockquote><span>You asked, ${esc(e.whyAt)}</span>${esc(e.why)}</blockquote>` : ''}
      ${e.diff ? `<details><summary>${diffLabel}</summary>${diffHtml(e.diff)}</details>` : ''}
    </div></li>`;
}
/* the fern curl, now a slider through the file's life. Its birth sits at the foot of the stem and each later step
   follows along a golden spiral (it widens by the golden ratio every quarter turn), so the newest step sits deepest in
   the coil, where a fern keeps its youngest growth. Drag the bud along the frond, scroll over it, use the arrows or the
   keys, or scroll the story below: the bud, the step card, the list and the map all follow the same step. */
function curlGeom(N) {
  const W = 400, H = 132, b = Math.log((1 + Math.sqrt(5)) / 2) / (Math.PI / 2);
  const cx = 300, cy = 70, a = .7, th1 = 4.6 * Math.PI, th0 = .9 * Math.PI;
  const pts = [];
  for (let i = 0; i <= 240; i++) { const th = th1 - (th1 - th0) * i / 240, r = a * Math.exp(b * th); pts.push([cx + r * Math.cos(th), cy - r * Math.sin(th)]); }
  const [sx, sy] = pts[0], P0 = [16, H - 12], C = [sx - 120, sy], stem = [];
  for (let i = 0; i < 60; i++) { const u = i / 60, v = 1 - u; stem.push([v * v * P0[0] + 2 * v * u * C[0] + u * u * sx, v * v * P0[1] + 2 * v * u * C[1] + u * u * sy]); }
  const path = stem.concat(pts);
  const len = [0]; for (let i = 1; i < path.length; i++) len.push(len[i - 1] + Math.hypot(path[i][0] - path[i - 1][0], path[i][1] - path[i - 1][1]));
  const total = len[len.length - 1];
  const at = s => { let i = 1; while (i < len.length - 1 && len[i] < s) i++; const u = Math.max(0, Math.min(1, (s - len[i - 1]) / ((len[i] - len[i - 1]) || 1))); return [path[i - 1][0] + (path[i][0] - path[i - 1][0]) * u, path[i - 1][1] + (path[i][1] - path[i - 1][1]) * u]; };
  const evS = Array.from({ length: N }, (_, i) => N === 1 ? 0 : total * (.02 + .95 * i / (N - 1)));
  // the nearest point on the frond to (x, y), as a distance along it
  const nearest = (x, y) => { let best = 0, bd = Infinity; for (let i = 0; i < path.length - 1; i++) { const [ax, ay] = path[i], [bx, by] = path[i + 1], dx = bx - ax, dy = by - ay, L2 = dx * dx + dy * dy || 1; const u = Math.max(0, Math.min(1, ((x - ax) * dx + (y - ay) * dy) / L2)); const d = Math.hypot(ax + dx * u - x, ay + dy * u - y); if (d < bd) { bd = d; best = len[i] + (len[i + 1] - len[i]) * u; } } return best; };
  return { W, H, path, len, total, at, evS, nearest };
}
const stepLabel = (e, i, N) => { const [verb, col] = KIND[e.k] || [e.k, '#999']; return { verb, col, text: `Step ${i + 1} of ${N}` }; };
function curlSvg(f) {
  const N = f.ev.length, G = curlGeom(N);
  const rad = N > 120 ? 2.1 : N > 50 ? 2.8 : N > 20 ? 3.6 : 4.6;
  const d = G.path.map((p, i) => (i ? 'L' : 'M') + p[0].toFixed(1) + ' ' + p[1].toFixed(1)).join('');
  const vs = PV.versionSteps(f);
  const dots = f.ev.map((e, i) => {
    const [x, y] = G.at(G.evS[i]);
    const [verb, col] = KIND[e.k] || [e.k, '#999'], big = e.k === 'born' || e.k === 'deleted' || i === N - 1;
    return `<circle class="cd${vs.has(i) ? ' hasv' : ''}" data-ev="${i}" cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${(big ? rad * 1.45 : rad).toFixed(1)}" fill="${col}"><title>${esc(verb)}, ${esc(e.d)} ${esc(shortT(e.t))}${vs.has(i) ? ' · a version was kept' : ''}</title></circle>`;
  }).join('');
  const last = N - 1, e = f.ev[last], s = stepLabel(e, last, N);
  return `<figure class="curl" style="--k:${s.col}">
    <div class="lr-card" aria-live="polite">
      <div class="lr-top"><span class="lr-n">${s.text}</span><span class="lr-verb">${esc(s.verb)}</span><span class="lr-when">${esc(e.d)} · ${esc(shortT(e.t))}</span></div>
      <p class="lr-what">${esc(e.what)}</p>
    </div>
    <svg class="lr-svg" viewBox="0 0 ${G.W} ${G.H}" tabindex="0" role="slider" aria-label="Move through this file’s life, one step at a time" aria-valuemin="1" aria-valuemax="${N}" aria-valuenow="${N}" aria-valuetext="${esc(s.text + ', ' + s.verb + ', ' + e.d)}">
      <defs><linearGradient id="curl-g" x1="0" x2="1"><stop offset="0" stop-color="#6FD6A8" stop-opacity=".25"/><stop offset="1" stop-color="#DCEB78" stop-opacity=".75"/></linearGradient>
      <radialGradient id="bud-g"><stop offset="0" stop-color="#FFFBEA"/><stop offset=".55" stop-color="#F3EDCB"/><stop offset="1" stop-color="#DCEB78" stop-opacity="0"/></radialGradient></defs>
      <path class="lr-hit" d="${d}"/>
      <path class="lr-base" d="${d}" stroke="url(#curl-g)"/>
      <path class="lr-done" d="${d}" stroke-dasharray="${G.total.toFixed(1)}" stroke-dashoffset="${(G.total - G.evS[last]).toFixed(1)}"/>
      ${dots}
      <g class="lr-bud" transform="translate(${G.at(G.evS[last]).map(v => v.toFixed(1)).join(' ')})"><circle class="lr-halo" r="11" fill="url(#bud-g)"/><circle class="lr-core" r="4.6"/></g>
    </svg>
    <div class="lr-bar">
      <button class="lr-btn" data-lr="first" type="button" aria-label="First step"><svg width="12" height="12" viewBox="0 0 12 12"><path d="M2 2v8M10 2L4.5 6 10 10" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg></button>
      <button class="lr-btn" data-lr="prev" type="button" aria-label="Step before"><svg width="12" height="12" viewBox="0 0 12 12"><path d="M8 2L3.5 6 8 10" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg></button>
      <button class="lr-btn lr-play" data-lr="play" type="button" aria-label="Play this file’s life"${N < 2 ? ' disabled' : ''}><svg class="tri" width="11" height="12" viewBox="0 0 11 12"><path d="M1.5 1v10l8.5-5z" fill="currentColor"/></svg><svg class="pause" width="10" height="12" viewBox="0 0 10 12"><rect x="1" y="1" width="3" height="10" rx=".8" fill="currentColor"/><rect x="6" y="1" width="3" height="10" rx=".8" fill="currentColor"/></svg></button>
      <button class="lr-btn" data-lr="next" type="button" aria-label="Step after"><svg width="12" height="12" viewBox="0 0 12 12"><path d="M4 2l4.5 4L4 10" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg></button>
      <button class="lr-btn" data-lr="last" type="button" aria-label="Latest step"><svg width="12" height="12" viewBox="0 0 12 12"><path d="M10 2v8M2 2l5.5 4L2 10" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg></button>
      <span class="lr-hint">${N > 1 ? 'Drag the bud along the frond' : 'One step so far'}</span>
    </div>
  </figure>`;
}

/* the life slider's state: one at a time, for the file in the story panel */
const LR = { f: null, n: null, G: null, i: 0, s: 0, anim: 0, drag: false, play: 0, quietUntil: 0, wheel: 0 };
function lrInit(n) {
  clearInterval(LR.play); LR.play = 0; cancelAnimationFrame(LR.anim);
  const fig = body.querySelector('.curl'); if (!fig || !n || n.type !== 'file') { LR.f = null; PV.unbind(); return; }
  LR.n = n; LR.f = n.f; LR.G = curlGeom(n.f.ev.length); LR.i = n.f.ev.length - 1; LR.s = LR.G.evS[LR.i];
  const svg = fig.querySelector('.lr-svg');
  const toLocal = ev => { const m = svg.getScreenCTM(); if (!m) return [0, 0]; const p = new DOMPoint(ev.clientX, ev.clientY).matrixTransform(m.inverse()); return [p.x, p.y]; };
  const stepAt = s => { let b = 0, bd = Infinity; LR.G.evS.forEach((v, i) => { const d = Math.abs(v - s); if (d < bd) { bd = d; b = i; } }); return b; };
  svg.addEventListener('pointerdown', ev => { if (ev.button > 0) return; ev.preventDefault(); lrStop(); LR.drag = true; try { svg.setPointerCapture(ev.pointerId); } catch (_) { /* a pointer the browser no longer tracks: the drag still works while it stays over the frond */ } fig.classList.add('dragging'); const [x, y] = toLocal(ev); const s = LR.G.nearest(x, y); lrSet(stepAt(s), { s, live: true }); });
  svg.addEventListener('pointermove', ev => { if (!LR.drag) return; const [x, y] = toLocal(ev); const s = LR.G.nearest(x, y); lrSet(stepAt(s), { s, live: true }); });
  const end = () => { if (!LR.drag) return; LR.drag = false; fig.classList.remove('dragging'); lrSet(LR.i, { scroll: true, force: true }); };
  svg.addEventListener('pointerup', end); svg.addEventListener('pointercancel', end); svg.addEventListener('lostpointercapture', end);
  svg.addEventListener('keydown', ev => {
    const N = LR.f.ev.length, k = ev.key, to = k === 'ArrowRight' || k === 'ArrowUp' ? LR.i + 1 : k === 'ArrowLeft' || k === 'ArrowDown' ? LR.i - 1 : k === 'Home' ? 0 : k === 'End' ? N - 1 : k === 'PageUp' ? LR.i + 5 : k === 'PageDown' ? LR.i - 5 : null;
    if (to === null) return; ev.preventDefault(); ev.stopPropagation(); lrStop(); lrSet(Math.max(0, Math.min(N - 1, to)), { scroll: true });
  });
  // scrolling over the frond moves along it, like turning a dial
  svg.addEventListener('wheel', ev => {
    ev.preventDefault(); LR.wheel += Math.abs(ev.deltaY) > Math.abs(ev.deltaX) ? ev.deltaY : ev.deltaX;
    const stepPx = ev.deltaMode === 1 ? 1 : 42;
    while (Math.abs(LR.wheel) >= stepPx) { const dir = Math.sign(LR.wheel); LR.wheel -= dir * stepPx; lrStop(); lrSet(Math.max(0, Math.min(LR.f.ev.length - 1, LR.i + dir)), { scroll: true }); }
  }, { passive: false });
  lrMarks(); lrPaint(LR.s);
  PV.bind(n.f, body); PV.onStep(n.f, LR.i);
}
function lrStop() { if (LR.play) { clearInterval(LR.play); LR.play = 0; const b = body.querySelector('.lr-play'); if (b) { b.classList.remove('on'); b.setAttribute('aria-label', 'Play this file’s life'); } } }
function lrPlay() {
  if (LR.play) { lrStop(); return; }
  const N = LR.f.ev.length; if (N < 2) return;
  if (LR.i >= N - 1) lrSet(0, { scroll: true });
  const b = body.querySelector('.lr-play'); b.classList.add('on'); b.setAttribute('aria-label', 'Pause');
  LR.play = setInterval(() => { if (!LR.f || LR.i >= LR.f.ev.length - 1) { lrStop(); return; } lrSet(LR.i + 1, { scroll: true }); }, reduceMotion ? 1400 : 1050);
}
// paint the frond: the stretch already lived is lit, the bud sits at distance s along it
function lrPaint(s) {
  const fig = body.querySelector('.curl'); if (!fig || !LR.G) return;
  const [x, y] = LR.G.at(s);
  fig.querySelector('.lr-bud').setAttribute('transform', `translate(${x.toFixed(2)} ${y.toFixed(2)})`);
  fig.querySelector('.lr-done').setAttribute('stroke-dashoffset', (LR.G.total - s).toFixed(2));
  fig.querySelectorAll('.cd').forEach(c => c.classList.toggle('past', LR.G.evS[+c.dataset.ev] > s + .5));
}
function lrSet(i, o = {}) {
  if (!LR.f) return;
  const f = LR.f, N = f.ev.length, e = f.ev[i], changed = i !== LR.i || o.force;
  const fig = body.querySelector('.curl'); if (!fig) return;
  if (o.live) { LR.s = o.s; lrPaint(o.s); }
  else {
    const from = LR.s, to = LR.G.evS[i], t0 = performance.now(), dur = reduceMotion ? 0 : Math.min(520, 220 + Math.abs(to - from) * 1.2);
    cancelAnimationFrame(LR.anim);
    const tick = () => { const k = dur ? Math.min(1, (performance.now() - t0) / dur) : 1, ez = 1 - Math.pow(1 - k, 3); LR.s = from + (to - from) * ez; lrPaint(LR.s); if (k < 1) LR.anim = requestAnimationFrame(tick); };
    tick();
  }
  if (!changed) return;
  LR.i = i;
  PV.onStep(f, i);
  const s = stepLabel(e, i, N);
  fig.style.setProperty('--k', s.col);
  const card = fig.querySelector('.lr-card');
  card.querySelector('.lr-n').textContent = s.text; card.querySelector('.lr-verb').textContent = s.verb;
  card.querySelector('.lr-when').textContent = `${e.d} · ${shortT(e.t)}`; card.querySelector('.lr-what').textContent = e.what;
  card.classList.remove('tick'); void card.offsetWidth; card.classList.add('tick');
  const svg = fig.querySelector('.lr-svg'); svg.setAttribute('aria-valuenow', i + 1); svg.setAttribute('aria-valuetext', `${s.text}, ${s.verb}, ${e.d}`);
  fig.querySelectorAll('.cd').forEach(c => c.classList.toggle('on', +c.dataset.ev === i));
  body.querySelectorAll('.life li').forEach(li => li.classList.toggle('cur', +li.dataset.i === i));
  if (o.scroll) {
    const li = body.querySelector(`.life li[data-i="${i}"]`);
    if (li) {
      LR.quietUntil = performance.now() + 900;
      const top = li.getBoundingClientRect().top - body.getBoundingClientRect().top + body.scrollTop - fig.offsetHeight - 26;
      body.scrollTo({ top: Math.max(0, top), behavior: reduceMotion ? 'auto' : 'smooth' });
      li.classList.remove('flash'); void li.offsetWidth; li.classList.add('flash');
    }
  }
  // the map answers too: the file's seed pulses in the colour of this step, and the time bar marks when it happened
  if (LR.n) { LR.n.pulse = performance.now(); ripple(LR.n, s.col); }
  lrMarkNow(e);
}
// this file's steps, marked on the time bar at the bottom
function lrMarks() {
  const box = $('#fmarks'); if (!box) return;
  box.innerHTML = LR.f ? LR.f.ev.filter(e => !Number.isNaN(e.ms)).map(e => `<i style="left:${(toX(e.ms) * 100).toFixed(3)}%;background:${(KIND[e.k] || KIND.mention)[1]}"></i>`).join('') + '<b id="fmark-now"></b>' : '';
  document.body.classList.toggle('has-marks', !!LR.f);
  if (LR.f) lrMarkNow(LR.f.ev[LR.i]);
}
function lrMarkNow(e) { const m = $('#fmark-now'); if (m && e && !Number.isNaN(e.ms)) { m.style.left = (toX(e.ms) * 100).toFixed(3) + '%'; m.style.background = (KIND[e.k] || KIND.mention)[1]; } }
// reading down the story moves the bud too
function lrFollowScroll() {
  if (!LR.f || LR.drag || LR.play || performance.now() < LR.quietUntil) return;
  const fig = body.querySelector('.curl'); if (!fig) return;
  const lis = body.querySelectorAll('.life li'); if (!lis.length) return;
  const line = fig.getBoundingClientRect().bottom + 40; let pick = null;
  if (body.scrollTop + body.clientHeight >= body.scrollHeight - 4) pick = lis[lis.length - 1];
  else if (body.scrollTop < 8) return;
  else for (const li of lis) { const r = li.getBoundingClientRect(); if (r.bottom > line) { pick = li; break; } }
  if (pick && +pick.dataset.i !== LR.i) lrSet(+pick.dataset.i, {});
}
function fileHtml(f) {
  const st = STATE[f.state], comm = D.communities.find(c => c.id === f.community);
  const sess = [...new Set(f.ev.map(e => e.s))].map(id => sessions.find(s => s.id === id)).filter(Boolean);
  const sim = (f.similar || []).map(s => ({ s, g: fileById.get(s.id) })).filter(x => x.g);
  return `
    <header class="p-head">
      <div class="kicker"><button class="chip-btn" data-only-state="${esc(f.state)}" type="button" title="Show only files that are ${esc(st[0].toLowerCase())}"><i style="background:${st[1]}"></i>${esc(st[0])}</button>${comm ? `<span class="sep"></span><button class="chip-btn" data-iso="${comm.id}" type="button" title="Show this group on its own"><i style="background:${commColor(comm.id)}"></i>${esc(comm.name)}</button>` : ''}</div>
      <h2>${esc(f.name)}</h2>
      <div class="p-path"><span class="path">${esc(f.folder)}</span><button class="mini" data-copy="${esc(f.path)}">Copy path</button></div>
      <div class="facts"><button type="button" data-fact="play" title="Play this file’s life"><b data-count="${f.ev.length}">${f.ev.length}</b><span>step${f.ev.length === 1 ? '' : 's'}</span></button><button type="button" data-fact="first" title="Go to its first step"><b>${esc(f.ev[0].d)}</b><span>first seen<br>${esc(shortT(f.ev[0].t))}</span></button><button type="button" data-fact="last" title="Go to its latest step"><b>${esc(f.ev[f.ev.length - 1].d)}</b><span>last seen<br>${esc(shortT(f.ev[f.ev.length - 1].t))}</span></button></div>
    </header>
    <section><h3>Its life, start to finish</h3>${curlSvg(f)}${PV.section(f)}<ol class="life">${f.ev.map((e, i) => eventHtml(e, f, i)).join('')}</ol></section>
    ${f.gaps.length ? `<section><h3>What the records don’t show</h3><ul class="gaps">${f.gaps.map(g => `<li>${esc(g)}</li>`).join('')}</ul></section>` : ''}
    ${sim.length ? `<section><h3>Closest in content</h3><ul class="sim">${sim.map(x => `<li>${link(x.g)}<span class="bar"><span style="width:${Math.round(x.s.score * 100)}%"></span></span><span class="score">${Math.round(x.s.score * 100)}</span></li>`).join('')}</ul><p class="note">Similarity of what the files say and the requests around them, measured by the text model described under How this map works.</p></section>` : ''}
    ${sess.length ? `<section><h3>Sessions</h3><div class="chips">${sess.map(s => `<button class="go" data-go="s:${esc(s.id)}">${esc(s.title)}</button>`).join('')}</div></section>` : ''}`;
}
function sessionHtml(n) {
  const s = n.s;
  return `
    <header class="p-head">
      <div class="kicker"><i style="background:#F7F0D2"></i>Session</div>
      <h2>${esc(s.title)}</h2>
      <div class="facts static"><div><b data-count="${n.files.length}">${n.files.length}</b><span>files</span></div><div><b>${esc(s.from.split(',')[0])}</b><span>from ${esc(shortT(s.from.split(', ')[1] || ''))}</span></div><div><b>${esc(s.to.split(',')[0])}</b><span>to ${esc(shortT(s.to.split(', ')[1] || ''))}</span></div></div>
    </header>
    ${s.asks.length ? `<section><h3>What you asked</h3><ol class="asks">${s.asks.map(a => { const t = fmtTime(Date.parse(a.t)); return `<li><span>${esc(t.day)}, ${esc(t.t)}</span>${esc(a.text)}</li>`; }).join('')}</ol></section>` : ''}
    <section><h3>Files it touched</h3><ul class="flist">${n.files.slice().sort((a, b) => a.born - b.born).map(f => `<li>${link(f)}<span>${f.ev.filter(e => e.s === s.id).length}</span></li>`).join('')}</ul></section>`;
}
body.addEventListener('scroll', () => { body.classList.toggle('scrolled', body.scrollTop > 4 && !body.querySelector('.curl')); body.classList.toggle('stuck', body.scrollTop > 120); lrFollowScroll(); }, { passive: true });
body.addEventListener('click', e => {
  if (PV.panelClick(e)) return;
  const back = e.target.closest('[data-back]');
  if (back) { const n = navHistory.pop(); if (n) { if (replayT !== null && !visibleNode(n)) stopReplay(true); select(n, { back: true }); } return; }
  const go = e.target.closest('[data-go]');
  if (go) { const n = nodeById.get(go.dataset.go); if (n) { if (replayT !== null && !visibleNode(n)) stopReplay(true); select(n, { push: true }); } return; }
  const lr = e.target.closest('[data-lr]');
  if (lr && LR.f) { const N = LR.f.ev.length, a = lr.dataset.lr; if (a === 'play') { lrPlay(); return; } lrStop(); lrSet(a === 'first' ? 0 : a === 'last' ? N - 1 : Math.max(0, Math.min(N - 1, LR.i + (a === 'next' ? 1 : -1))), { scroll: true }); return; }
  const fact = e.target.closest('[data-fact]');
  if (fact && LR.f) { const a = fact.dataset.fact; if (a === 'play') { lrPlay(); return; } lrStop(); lrSet(a === 'first' ? 0 : LR.f.ev.length - 1, { scroll: true }); return; }
  const iso = e.target.closest('[data-iso]');
  if (iso) { setIsolate(+iso.dataset.iso); return; }
  const only = e.target.closest('[data-only-state]');
  if (only) { const k = only.dataset.onlyState; const was = stateFilter.size === 1 && stateFilter.has(k); stateFilter.clear(); if (!was) stateFilter.add(k); renderStates(); Graph.nodeVisibility(Graph.nodeVisibility()); refreshFocus(true); return; }
  const cd = e.target.closest('.cd');
  if (cd) return;   // the frond's own pointer handling moved the bud already
  const li = e.target.closest('.life li');
  if (li && LR.f && !e.target.closest('a,button,summary,details,.go,.path')) { lrStop(); LR.quietUntil = performance.now() + 900; lrSet(+li.dataset.i, {}); return; }
  const cp = e.target.closest('[data-copy]');
  if (cp) {
    const done = ok => { cp.textContent = ok ? 'Copied' : 'Select and copy'; setTimeout(() => { cp.textContent = 'Copy path'; }, 1600); };
    if (navigator.clipboard?.writeText) navigator.clipboard.writeText(cp.dataset.copy).then(() => done(true), () => done(false)); else done(false);
  }
});
$('#panel-close').addEventListener('click', clearSelection);
addEventListener('keydown', e => {
  if (PV.key(e)) return;
  if ((e.key === 'g' || e.key === 'G') && !/^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName || '') && !e.metaKey && !e.ctrlKey && $('#about').hidden && anyPreview) { e.preventDefault(); PV.openGallery(); return; }
  if (e.key === 'Escape') {
    if (!$('#about').hidden) { closeAbout(); return; }
    if (!$('#learn').hidden) { closeLearn(); return; }
    if (selected) clearSelection(); else if (isolate !== null) setIsolate(null); else goHome();
  }
  if (e.key === '/' && document.activeElement !== $('#q')) { e.preventDefault(); $('#q').focus(); }
  const typing = /^(INPUT|TEXTAREA)$/.test(document.activeElement?.tagName || '');
  const onControl = typing || /^(BUTTON|SUMMARY)$/.test(document.activeElement?.tagName || '') || document.activeElement?.getAttribute('role') === 'slider';
  if (e.key === ' ' && !onControl && $('#about').hidden) { e.preventDefault(); playing ? pauseReplay() : startReplay(); }
  if ((e.key === 'v' || e.key === 'V') && !typing && !e.metaKey && !e.ctrlKey && hasSun) setLayout(layoutMode === 'map' ? 'sun' : 'map');
  if (e.key === 'Backspace' && !typing && navHistory.length) { e.preventDefault(); const n = navHistory.pop(); if (replayT !== null && !visibleNode(n)) stopReplay(true); select(n, { back: true }); }
});
// double-click: closer to the seed you point at, or back to the whole map
host.addEventListener('dblclick', () => { const n = hovered; if (n) { select(n, { push: true, noFly: true }); fly(n, n.type === 'session' ? 180 : 110); } else if (!selected) goHome(); });

/* ================================================================ search */
const q = $('#q'), results = $('#search-results');
let hits = [];
function runSearch() {
  const v = q.value.trim().toLowerCase();
  if (!v) { results.hidden = true; hits = []; return; }
  const words = v.split(/\s+/);
  hits = nodes.map(n => {
    const hay = n.type === 'file' ? (n.f.name + ' ' + n.f.path).toLowerCase() : n.s.title.toLowerCase();
    if (!words.every(w => hay.includes(w))) return null;
    const name = n.type === 'file' ? n.f.name.toLowerCase() : n.s.title.toLowerCase();
    return { n, score: (name.startsWith(words[0]) ? 0 : name.includes(words[0]) ? 1 : 2) };
  }).filter(Boolean).sort((a, b) => a.score - b.score).slice(0, 8);
  results.innerHTML = hits.length ? hits.map((h, i) => `<li><button data-hit="${i}"><i style="background:${h.n.type === 'file' ? commColor(h.n.comm) : '#F7F0D2'}"></i><b>${esc(h.n.type === 'file' ? h.n.f.name : h.n.s.title)}</b><span>${esc(h.n.type === 'file' ? h.n.f.folder : 'Session')}</span></button></li>`).join('') : '<li class="none">Nothing matches that name or folder.</li>';
  results.hidden = false;
}
q.addEventListener('input', runSearch);
let hitIdx = 0;
const markHit = i => { hitIdx = i; results.querySelectorAll('[data-hit]').forEach(b => b.classList.toggle('act', +b.dataset.hit === i)); const b = results.querySelector(`[data-hit="${i}"]`); if (b) b.scrollIntoView({ block: 'nearest' }); hovered = hits[i] ? hits[i].n : null; refreshFocus(); };
q.addEventListener('keydown', e => {
  if ((e.key === 'ArrowDown' || e.key === 'ArrowUp') && hits.length) { e.preventDefault(); markHit((hitIdx + (e.key === 'ArrowDown' ? 1 : hits.length - 1)) % hits.length); return; }
  if (e.key === 'Enter' && hits[hitIdx]) { pick(hits[hitIdx].n); }
  if (e.key === 'Escape') { q.value = ''; runSearch(); q.blur(); e.stopPropagation(); }
});
q.addEventListener('input', () => { hitIdx = 0; if (hits.length) markHit(0); else if (hovered && !selected) { hovered = null; refreshFocus(); } });
results.addEventListener('click', e => { const b = e.target.closest('[data-hit]'); if (b) pick(hits[+b.dataset.hit].n); });
if (canHover) {
  results.addEventListener('pointerover', e => { const b = e.target.closest('[data-hit]'); if (b && +b.dataset.hit !== hitIdx) markHit(+b.dataset.hit); });
  results.addEventListener('pointerleave', () => { if (!selected) { hovered = null; refreshFocus(); } });
}
function pick(n) { hovered = null;  if (replayT !== null && !visibleNode(n)) stopReplay(true); if (stateFilter.size && n.type === 'file' && !stateFilter.has(n.f.state)) { stateFilter.clear(); renderStates(); Graph.nodeVisibility(Graph.nodeVisibility()); } results.hidden = true; q.blur(); if (narrow()) document.body.classList.remove('rail-open'); select(n); }

/* ================================================================ groups and states */
function renderGroups() {
  $('#groups').innerHTML = D.communities.slice().sort((a, b) => b.size - a.size).map(c => `<li><button data-comm="${c.id}" class="${isolate === c.id ? 'on' : ''}" aria-pressed="${isolate === c.id}"><i style="background:${commColor(c.id)}"></i><span>${esc(c.name)}</span><em>${c.size}</em></button></li>`).join('');
}
function setIsolate(id) {
  isolate = id; renderGroups();
  if (selected) clearSelection(); else refreshFocus();
  if (id !== null) { const r = regionLabels.find(r => r.id === id); if (r) fly({ x: r.o.position.x, y: r.o.position.y, z: r.o.position.z }, 400); }
}
$('#groups').addEventListener('click', e => { const b = e.target.closest('[data-comm]'); if (b) { previewComm = null; setIsolate(isolate === +b.dataset.comm ? null : +b.dataset.comm); } });
// pointing at a group in the list lights it up on the map before you choose it
if (canHover) {
  $('#groups').addEventListener('pointerover', e => { const b = e.target.closest('[data-comm]'); const id = b ? +b.dataset.comm : null; if (id !== previewComm && !selected) { previewComm = id; refreshFocus(); } });
  $('#groups').addEventListener('pointerleave', () => { if (previewComm !== null) { previewComm = null; refreshFocus(); } });
}
function renderStates() {
  const counts = {}; files.forEach(f => { counts[f.state] = (counts[f.state] || 0) + 1; });
  $('#states').innerHTML = Object.keys(STATE).filter(k => counts[k]).map(k => `<li><button data-state="${k}" class="${stateFilter.has(k) ? 'on' : ''}" aria-pressed="${stateFilter.has(k)}"><i style="background:${STATE[k][1]}"></i><span>${STATE[k][0]}</span><em>${counts[k]}</em></button></li>`).join('');
}
$('#states').addEventListener('click', e => {
  const b = e.target.closest('[data-state]'); if (!b) return;
  const k = b.dataset.state; stateFilter.has(k) ? stateFilter.delete(k) : stateFilter.add(k);
  renderStates();
  if (selected && selected.type === 'file' && !visibleNode(selected)) clearSelection();
  Graph.nodeVisibility(Graph.nodeVisibility()); refreshFocus(true);
});
renderGroups(); renderStates();
$('#rail-toggle').addEventListener('click', () => document.body.classList.toggle('rail-open'));

/* ================================================================ timeline and replay */
// gaps longer than 20 minutes are squeezed so the busy stretches get the room
const GAP = 20 * 60e3;
const stops = []; { let acc = 0, prev = T0; allEvents.forEach(({ e }) => { acc += Math.min(GAP, e.ms - prev); prev = e.ms; stops.push([e.ms, acc]); }); }
const SPAN = stops.length ? stops[stops.length - 1][1] || 1 : 1;
const toX = ms => { if (!stops.length) return 0; let lo = 0, hi = stops.length - 1; if (ms <= stops[0][0]) return 0; if (ms >= stops[hi][0]) return 1; while (hi - lo > 1) { const m = (lo + hi) >> 1; if (stops[m][0] <= ms) lo = m; else hi = m; } const [a, ax] = stops[lo], [b, bx] = stops[hi]; return (ax + (bx - ax) * Math.min(1, (ms - a) / Math.max(1, b - a))) / SPAN; };
const fromX = x => { if (!stops.length) return T0; const v = x * SPAN; let lo = 0, hi = stops.length - 1; if (v <= 0) return T0; if (v >= stops[hi][1]) return T1; while (hi - lo > 1) { const m = (lo + hi) >> 1; if (stops[m][1] <= v) lo = m; else hi = m; } const [a, ax] = stops[lo], [b, bx] = stops[hi]; return a + (b - a) * ((v - ax) / Math.max(1e-9, bx - ax)); };
const track = $('#track'), ticks = $('#ticks'), head = $('#head'), readout = $('#readout');
function drawTicks() {
  const c = ticks, r = c.getBoundingClientRect(), dpr = Math.min(2, devicePixelRatio || 1);
  c.width = Math.max(1, r.width * dpr); c.height = Math.max(1, r.height * dpr);
  const g = c.getContext('2d'); g.scale(dpr, dpr); g.clearRect(0, 0, r.width, r.height);
  allEvents.forEach(({ e }) => { const x = toX(e.ms) * r.width; g.fillStyle = (KIND[e.k] || KIND.mention)[1]; g.globalAlpha = e.k === 'read' || e.k === 'mention' ? .35 : .85; g.fillRect(Math.round(x), e.k === 'born' ? 2 : 6, 1.4, r.height - (e.k === 'born' ? 4 : 12)); });
  g.globalAlpha = 1; g.fillStyle = 'rgba(220,235,120,.32)';
  let prev = null; allEvents.forEach(({ e }) => { if (prev !== null && e.ms - prev > GAP) { const x = toX(e.ms) * r.width - 3; g.fillRect(x, 0, 1, r.height); } prev = e.ms; });
  const days = $('#days'); const seen = new Set(); days.innerHTML = '';
  // day names are left out where they would run into the one before (a long history on a phone), so the ones shown stay readable
  const tw = days.getBoundingClientRect().width || $('#track').getBoundingClientRect().width || 600; let lastPx = -1e9;
  allEvents.forEach(({ e }) => { if (!seen.has(e.d)) { seen.add(e.d); const px = toX(e.ms) * tw; if (px - lastPx < 44) return; lastPx = px; const s = document.createElement('span'); s.textContent = e.d; s.style.left = (toX(e.ms) * 100) + '%'; days.appendChild(s); } });
}
let playing = false, playX = 0, lastFrame = 0, evIdx = 0;
const PLAY_SECONDS = 26;
function setReplay(x, fromScrub) {
  playX = Math.max(0, Math.min(1, x));
  const t = fromX(playX); const prevT = replayT; replayT = t;
  head.style.left = (playX * 100) + '%';
  const tt = fmtTime(t); readout.textContent = `${tt.day}, ${tt.t}`;
  const shown = nodes.filter(visibleNode).length;
  if (shown !== setReplay.shown || fromScrub) { setReplay.shown = shown; Graph.nodeVisibility(Graph.nodeVisibility()); Graph.linkVisibility(Graph.linkVisibility()); }
  // pulse the files that something happened to since the last frame, and send light along copies and moves
  if (prevT !== null && t > prevT && !fromScrub) {
    while (evIdx < allEvents.length && allEvents[evIdx].e.ms <= t) {
      const { f, e } = allEvents[evIdx++]; if (e.ms <= prevT) continue;
      const n = nodeById.get(f.id); if (n) n.pulse = performance.now();
      if (e.k !== 'read' && e.k !== 'mention') $('#ticker').innerHTML = `<b>${esc((KIND[e.k] || [e.k])[0])}</b> ${esc(f.name)}`;
      if ((e.k === 'copy' || e.k === 'move' || (e.k === 'local' && e.to)) && !big) links.filter(l => l.kind === e.k && (l.source === n || l.target === n)).forEach(l => Graph.emitParticle(l));
    }
  } else { evIdx = allEvents.findIndex(x => x.e.ms > t); if (evIdx < 0) evIdx = allEvents.length; }
}
function startReplay() {
  if (selected) clearSelection();
  playing = true; document.body.classList.add('replaying'); $('#play').setAttribute('aria-label', 'Pause the replay'); $('#play').classList.add('on');
  if (replayT === null || playX >= 1) { playX = 0; evIdx = 0; replayT = null; setReplay(0, true); replayT = fromX(0); }
  controls.autoRotate = !reduceMotion && layoutMode === 'map'; lastFrame = performance.now();
}
function pauseReplay() { playing = false; $('#play').setAttribute('aria-label', 'Play the replay'); $('#play').classList.remove('on'); }
function stopReplay(quiet) { pauseReplay(); replayT = null; document.body.classList.remove('replaying'); head.style.left = '100%'; readout.textContent = 'All time'; $('#ticker').textContent = ''; Graph.nodeVisibility(Graph.nodeVisibility()); Graph.linkVisibility(Graph.linkVisibility()); if (!quiet) refreshFocus(true); }
$('#play').addEventListener('click', () => playing ? pauseReplay() : startReplay());
$('#now').addEventListener('click', () => stopReplay());
let scrubbing = false;
const scrubTo = ev => { const r = track.getBoundingClientRect(); if (selected) clearSelection(); document.body.classList.add('replaying'); setReplay((ev.clientX - r.left) / r.width, true); };
track.addEventListener('pointerdown', ev => { scrubbing = true; pauseReplay(); try { track.setPointerCapture(ev.pointerId); } catch (_) {} scrubTo(ev); });
track.addEventListener('pointermove', ev => { if (scrubbing) scrubTo(ev); });
track.addEventListener('pointerup', () => { scrubbing = false; });
track.addEventListener('keydown', ev => { if (ev.key === 'ArrowRight' || ev.key === 'ArrowLeft') { ev.preventDefault(); pauseReplay(); document.body.classList.add('replaying'); setReplay((replayT === null ? 1 : playX) + (ev.key === 'ArrowRight' ? .02 : -.02), true); } });

/* ================================================================ about */
function openAbout() { $('#about').hidden = false; $('#about-close').focus(); }
function closeAbout() { $('#about').hidden = true; }
$('#about-open').addEventListener('click', openAbout); $('#about-close').addEventListener('click', closeAbout);
$('#about').addEventListener('click', e => { if (e.target.id === 'about') closeAbout(); });
$('#ml-embed').textContent = D.ml.embedding; $('#ml-comm').textContent = D.ml.communities + ` (modularity ${D.ml.modularity}, ${D.ml.n_communities} groups)`;
if (D.ml.not_drawn > 0) { const li = $('#ml-notdrawn'); li.hidden = false; const one = D.ml.not_drawn === 1; li.textContent = `${D.ml.not_drawn.toLocaleString('en-US')} more ${one ? 'file' : 'files'} the backup found in Claude's working folders, like render frames, ${one ? "isn't" : "aren't"} drawn, so the map stays usable. Every copy the backup made is still listed in Auto backup\\_logs\\copies.tsv.`; }
$('#ml-struct').textContent = D.ml.structure; if (D.ml.growth) { $('#ml-grow').textContent = D.ml.growth + '. ' + (D.ml.mode ? 'This build: ' + D.ml.mode + '.' : ''); } else $('#ml-grow-row').hidden = true; $('#ml-layout').textContent = D.ml.layout; if (D.ml.romanesco) $('#ml-rom').textContent = 'Like a Romanesco, a big group splits into smaller seed heads, each a spiral of its own, set out on a larger golden spiral by when each began. This map: ' + D.ml.romanesco + '.'; $('#ml-related').textContent = D.ml.related;
const localJobs = new Set(allEvents.filter(({ e }) => e.k === 'local').map(({ e }) => e.job)).size;
$('#count').textContent = `${files.length} files, ${sessions.length} session${sessions.length === 1 ? '' : 's'}, ${allEvents.length} recorded steps`;
if (localJobs) { const lj = document.createElement('span'); lj.className = 'lj'; lj.innerHTML = `<span class="lj-sep">, </span>${localJobs} local model job${localJobs === 1 ? '' : 's'}`; $('#count').append(lj); }

/* ================================================================ how the local model is learning */
const LQ = D.localQuality || null;
function learnCard(name, q) {
  const weeks = q.weeks || [], vers = q.versions || [];
  const top = Math.max(1, ...weeks.map(w => w.passed + w.fixed + w.rejected));
  const px = n => Math.max(3, Math.round(n / top * 78));
  const every = weeks.length > 12 ? 2 : 1;   // each week has a 40px column, so its date fits under it
  const stems = weeks.map(w => `<div class="stem" title="Week of ${esc(w.from)}: ${w.passed} passed as written, ${w.fixed} fixed by Claude, ${w.rejected} redone by Claude">${w.passed ? `<i class="p" style="height:${px(w.passed)}px"></i>` : ''}${w.fixed ? `<i class="f" style="height:${px(w.fixed)}px"></i>` : ''}${w.rejected ? `<i class="r" style="height:${px(w.rejected)}px"></i>` : ''}</div>`).join('');
  const days = weeks.map((w, i) => `<span class="${i % every === 0 || i === weeks.length - 1 ? 'show' : ''}">${esc(w.from)}</span>`).join('');
  const last = weeks[weeks.length - 1], prev = weeks[weeks.length - 2];
  const all = w => w.passed + w.fixed + w.rejected;
  const now = last ? `In the week of ${esc(last.from)}, Claude passed ${last.passed} of ${all(last)} answer${all(last) === 1 ? '' : 's'} as written` + (prev ? `, against ${prev.passed} of ${all(prev)} the week before.` : '.') : 'No answers checked yet.';
  const tests = q.tests || [];
  const lastTest = v => { const t = tests.filter(x => x.v === v).pop(); return t ? `Tested: ${t.passed} of ${t.total} cases passed` : ''; };
  const leaves = vers.slice().reverse().map(v => {
    const f = fileByPath.get((v.file || '').toLowerCase());
    const d = fmtTime(Date.parse(v.t));
    const body = `<span class="v">Version ${v.v ?? ''}</span><span class="d">${esc(d.day)}</span><span class="why">${esc(v.why || 'Starting rules')}${v.from ? ` (from ${v.from} corrected answer${v.from === 1 ? '' : 's'})` : ''}</span><span class="tested">${esc(lastTest(v.v) || (v.total != null ? `Tested: ${v.passed} of ${v.total} cases passed` : 'Not tested yet'))}</span>`;
    return `<li>${f ? `<button type="button" data-file="${esc(f.id)}">${body}</button>` : body}</li>`;
  }).join('') + (q.refused ? `<li class="refused"><span class="why">${q.refused} change${q.refused === 1 ? ' was' : 's were'} refused because a test that passed before failed. Kept, never used.</span></li>` : '');
  return `<section class="lt"><div class="lt-head"><h3>${esc(name)}</h3><span>${vers.length ? `Rules version ${esc(vers[vers.length - 1].v)}` : 'Starting rules'}</span></div>
    <p class="lt-now">${now}</p>
    <div class="lt-grid"><div>${weeks.length ? `<div class="chart"><div class="stems" role="img" aria-label="Answers checked each week">${stems}</div><div class="stem-days">${days}</div></div>` : '<p class="lt-empty">No answers checked yet.</p>'}</div>
    <div>${leaves ? `<ul class="vine">${leaves}</ul>` : '<p class="lt-empty">The rules have not changed yet.</p>'}</div></div></section>`;
}
if (LQ && Object.keys(LQ).length) {
  $('#learn-open').hidden = false;
  $('#learn-body').innerHTML = Object.entries(LQ).sort((a, b) => (b[1].weeks || []).length - (a[1].weeks || []).length || a[0].localeCompare(b[0])).map(([k, q]) => learnCard(k, q)).join('');
  $('#learn-body').addEventListener('click', e => { const b = e.target.closest('button[data-file]'); if (b) { closeLearn(); const n = nodeById.get(b.dataset.file); if (n) pick(n); } });
}
function openLearn() { $('#learn').hidden = false; $('#learn-close').focus(); document.querySelectorAll('#learn .chart').forEach(c => { c.scrollLeft = c.scrollWidth; }); }   // newest weeks in view
function closeLearn() { $('#learn').hidden = true; }
$('#learn-open').addEventListener('click', openLearn); $('#learn-close').addEventListener('click', closeLearn);
$('#learn').addEventListener('click', e => { if (e.target.id === 'learn') closeLearn(); });

// the map is centred in the open space: right of the rail, left of the story panel, above the timeline
const viewOff = { x: 0, y: 0, tx: 0, ty: 0 };
function targetOffset() {
  // on a phone the story sheet covers the lower part: centre the map in the strip between the title and the sheet
  if (narrow()) return { x: 0, y: document.body.classList.contains('has-panel') ? innerHeight * .34 + 13 : 40 };
  const left = 308, right = document.body.classList.contains('has-panel') ? 470 : 0;
  return { x: -(left - right) / 2, y: 30 };
}
function applyOffset() { camera.setViewOffset(innerWidth, innerHeight, viewOff.x, viewOff.y, innerWidth, innerHeight); camera.updateProjectionMatrix(); }

/* ================================================================ frame loop */
const t0 = performance.now();
(function frame() {
  requestAnimationFrame(frame);
  if (paused) return;
  const now = performance.now(), t = (now - t0) / 1000;
  lens.uniforms.time.value = t; pollen.uniforms.time.value = reduceMotion ? 0 : t;
  stepMorph(now); stepMotion(now, t); if (layoutMode === 'sun') guideColours(false);
  if (playing) {
    const dt = (now - lastFrame) / 1000; lastFrame = now;
    setReplay(playX + dt / PLAY_SECONDS, false);
    if (playX >= 1) { pauseReplay(); setTimeout(() => { if (!playing && playX >= 1) stopReplay(); }, 2400); }
  }
  nodes.forEach(n => {
    if (!n.parts) return;
    if (n.spin) n.spin.material.rotation = t * .15;
    if (n.breathe && !reduceMotion) n.breathe.scale.setScalar(n.size * 1.55 * (1 + Math.sin(t * 1.6 + n.ax) * .06));
    if (n.pulse) { const base = n.coreScale || n.size, k = (now - n.pulse) / 900; if (k > 1) { n.pulse = 0; n.parts[0].scale.setScalar(base); } else n.parts[0].scale.setScalar(base * (1 + Math.sin(k * Math.PI) * 1.4)); }
  });
  { const t = targetOffset(); if (Math.abs(t.x - viewOff.x) > .3 || Math.abs(t.y - viewOff.y) > .3) { const k = reduceMotion ? 1 : .08; viewOff.x += (t.x - viewOff.x) * k; viewOff.y += (t.y - viewOff.y) * k; applyOffset(); } }
  regionLabels.forEach(r => { const vis = r.mine.filter(n => visibleNode(n)); r.o.visible = vis.length > 0; if (vis.length) { let x = 0, y = 0, z = 0, lo = Infinity; vis.forEach(n => { x += n.x; y += n.y; z += n.z; lo = Math.min(lo, n.y); }); if (layoutMode === 'sun' && !morph) r.o.position.set(x / vis.length, lo - 30, z / vis.length); else r.o.position.set(x / vis.length, y / vis.length + 38, z / vis.length); } });
  updateLabels(false);
  declutter();
})();

/* ================================================================ resize, start */
function resize() {
  Graph.width(innerWidth).height(innerHeight);
  // centre the map in the open space: to the right of the rail on wide screens, above the sheet on phones
  viewOff.x = viewOff.tx = targetOffset().x; viewOff.y = viewOff.ty = targetOffset().y; applyOffset();
  bloom.setSize(innerWidth, innerHeight); lens.uniforms.res.value.set(innerWidth, innerHeight);
  drawTicks(); lrMarks();
}
addEventListener('resize', resize);
resize();
{ const h = home(); Graph.cameraPosition(h, homeTarget, 0); }
let userMoved = false; host.addEventListener('pointerdown', () => { userMoved = true; }); host.addEventListener('wheel', () => { userMoved = true; }, { passive: true });
Graph.onEngineStop(() => { if (!userMoved && !selected && isolate === null) goHome(); });
setTimeout(() => document.body.classList.add('ready'), 60);
window.__map = { PV, LR, lrSet, ripples, selRing, navHistory, get previewComm() { return previewComm; }, heads, guide, setLayout, get layoutMode() { return layoutMode; }, get morphing() { return !!morph; }, pollen, bloom, lens, composer, Graph, nodes, links, select, clearSelection, setIsolate, startReplay, stopReplay, setReplay, pick, nodeById, files, get selected() { return selected; }, get replayT() { return replayT; } };
