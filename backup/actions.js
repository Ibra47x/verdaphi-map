// Branch buttons, added on top of the approved viewer; the viewer itself is not changed.
(() => {
  const css = `
  #mem-open{position:fixed;right:24px;top:22px;z-index:50}
  #mem,#mem-open{font:13px/1.45 system-ui,sans-serif;color:#e9e4d8}
  #mem{position:fixed;right:24px;top:66px;z-index:50;width:320px;display:none;padding:16px;border-radius:18px;background:rgba(22,20,18,.94);border:1px solid rgba(255,255,255,.1);box-shadow:0 20px 60px rgba(0,0,0,.6);max-height:70vh;overflow:auto}
  #mem.on{display:block}
  #mem button,#mem-open{cursor:pointer;background:rgba(255,255,255,.07);border:1px solid rgba(255,255,255,.13);border-radius:10px;padding:7px 12px;color:#e9e4d8;font:inherit}
  #mem button:hover,#mem-open:hover{background:rgba(255,255,255,.14)}
  #mem button:disabled{opacity:.4;cursor:default}
  #mem input[type=text]{width:100%;box-sizing:border-box;margin:4px 0 8px;padding:7px 10px;border-radius:10px;border:1px solid rgba(255,255,255,.13);background:rgba(0,0,0,.35);color:#e9e4d8;font:inherit}
  #mem h4{margin:14px 0 6px;font-size:11px;letter-spacing:.09em;text-transform:uppercase;opacity:.55}
  #mem-msg{margin-top:12px;white-space:pre-wrap;word-break:break-word;opacity:.85}`;
  document.head.insertAdjacentHTML('beforeend', `<style>${css}</style>`);
  document.body.insertAdjacentHTML('beforeend', `
  <button id="mem-open">Branches</button>
  <div id="mem">
    <h4>Which part</h4>
    <input type="text" id="mem-text" placeholder="Folder, file or group name">
    <h4>Cut and graft</h4>
    <button data-do="cut">Cut to a package…</button> <button data-do="graft">Graft a package…</button>
    <h4>Archive to a drive</h4>
    <label><input type="checkbox" id="mem-release"> Free the space after verifying</label><br>
    <small>Empty box above = old versions over 30 days.</small><br>
    <button data-do="archive">Archive…</button>
    <h4>Upkeep</h4>
    <button data-do="update">Update map</button> <button data-do="tidy">Tidy groups</button> <button data-do="dedupe">Merge duplicates</button> <button data-do="compress">Compress old versions</button>
    <div id="mem-msg"></div>
  </div>`);
  const $ = s => document.querySelector(s);
  const call = (url, body) => fetch(url, {method: 'POST', headers: {'X-Token': window.__token}, body: JSON.stringify(body || {})}).then(r => r.json());
  const say = t => { $('#mem-msg').textContent = t; };
  const busy = on => document.querySelectorAll('#mem [data-do]').forEach(b => { b.disabled = on; });
  $('#mem-open').onclick = () => $('#mem').classList.toggle('on');
  // typing in our boxes must not reach the viewer's keyboard shortcuts
  $('#mem').addEventListener('keydown', e => e.stopPropagation());
  async function go(action) {
    const text = $('#mem-text').value.trim();
    if (action === 'cut' && !text) return say('Type which part to cut first.');
    const body = {action, text, release: $('#mem-release').checked};
    const kind = {cut: 'save', graft: 'open', archive: 'folder'}[action];
    busy(true);
    try {
      if (kind) {
        say('Choose in the window that opened…');
        body.path = window.__path || (await call('/pick', {kind})).message;
        if (!body.path) return say('Cancelled.');
      }
      if (action === 'archive' && body.release && !confirm('Pack to the drive, verify, then free the space here? Core latest copies and your original files are kept.')) return say('Cancelled.');
      say('Working…');
      const r = await call('/run', body);
      say((r.ok ? '' : 'Did not work: ') + r.message);
    } catch (e) { say('The helper has closed. Open the map again with "Open my memory map".'); }
    finally { busy(false); }
  }
  document.querySelectorAll('#mem [data-do]').forEach(b => { b.onclick = () => go(b.dataset.do); });
  setInterval(() => call('/ping').catch(() => {}), 20000);
})();
