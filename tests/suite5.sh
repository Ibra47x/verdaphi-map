#!/bin/bash
# The file preview checks (v5): story panel preview following the life slider, Examine, Compare, Gallery.
# usage: suite5.sh page.html prefix W H
D=$(cd "$(dirname "$0")" && pwd)
H=$(cat "$D/helpers.js")
P=$1; OUT=$2; W=$3; HH=$4
S='__step=(window.__step||0)+1;'
# open a file by name and report what the preview shows
OPEN='window.__open=function(nm,k){var fs=__map.files.filter(function(f){return f.name===nm});var f=fs[k||0];if(!f)return "no "+nm;__map.select(__map.nodeById.get(f.id));return f.name};window.__pvs=function(){var c=document.querySelector(".pv-card");if(!c)return (document.querySelector(".pv-none")?"none: "+document.querySelector(".pv-none").textContent.slice(0,70):"no preview section");var v=c.querySelector(".pv-view:not(.leave)");return "kind="+(v?v.className.replace(/.*k-(\\w+).*/,"$1"):"?")+" label="+c.querySelector(".pv-vn").textContent+" | "+c.querySelector(".pv-vw").textContent+" | "+c.querySelector(".pv-vf").textContent+" chips="+c.querySelectorAll(".pv-chip").length+" imgs ok="+c.querySelectorAll(".pv-stage img.ok").length};window.__ex=function(){var e=document.querySelector("#exam");if(!e||e.hidden)return "exam closed";return "exam: "+e.querySelector(".ex-sub").textContent.replace(/\\s+/g," ").slice(0,140)};"ok"'
SHOT_LIMIT=600000 timeout 620 xvfb-run -a -s "-screen 0 ${W}x${HH}x24" ${PY:-python3} "$D/shot.py" $P $OUT $W $HH ${WAIT:-7000} \
"$H;$OPEN@@200" \
"$S'gallery button shown='+!document.querySelector('[data-view=gallery]').hidden+' layout cols='+getComputedStyle(document.querySelector('.layout')).gridTemplateColumns.split(' ').length@@200" \
"$S(function(){var r=__open('lumen-mark.png');return r})()@@2400" \
"$S'latest: '+__pvs()+' hasv dots='+document.querySelectorAll('.cd.hasv').length+' thumb in step card='+!!document.querySelector('.lr-card.has-thumb .lr-thumb')@@300" \
"$S(function(){document.querySelector('[data-lr=first]').click();return 'slider to first step -> '+__pvs()})()@@1200" \
"$S(function(){document.querySelector('[data-pv-v=\"1\"]').click();return 'chip 2 -> bud at step '+(__map.LR.i+1)+' -> '+__pvs()})()@@1200" \
"$S(function(){document.querySelector('.pv-acts [data-pv-open]').click();return __ex()+' film='+document.querySelectorAll('.ex-fv').length+' paused map='+!document.body.classList.contains('x')})()@@1500" \
"$S(function(){var img=document.querySelector('#exam .pv-img');var w=document.querySelector('#exam .pv-view');var r=w.getBoundingClientRect();w.dispatchEvent(new WheelEvent('wheel',{deltaY:-500,clientX:r.left+r.width*.6,clientY:r.top+r.height*.4,bubbles:true,cancelable:true}));return 'wheel zoom -> '+img.style.transform+' readout='+document.querySelector('.zv').textContent})()@@900" \
"$S(function(){window.dispatchEvent(new KeyboardEvent('keydown',{key:'0'}));var a=document.querySelector('#exam .pv-img').style.transform;window.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight'}));return 'key 0 -> '+a+' ; ArrowRight -> '+__ex()+' ; story bud at step '+(__map.LR.i+1)})()@@1400" \
"$S(function(){document.querySelector('[data-ex=compare]').click();var b=document.querySelector('.cmp-bar');var box=document.querySelector('.cmp-swipe');var r=document.querySelector('.cmp-fit').getBoundingClientRect();__pe(box,'pointerdown',r.left+r.width*.25,r.top+r.height/2);__pe(box,'pointermove',r.left+r.width*.3,r.top+r.height/2);__pe(box,'pointerup',r.left+r.width*.3,r.top+r.height/2);return 'compare: swipe='+!!box+' divider at '+b.getAttribute('aria-valuenow')+'% heads='+document.querySelector('.cmp-head').textContent})()@@1300" \
"$S(function(){document.querySelector('[data-cm=diff]').click();return 'difference mode='+document.querySelector('.cmp-swipe').dataset.cm})()@@1300" \
"$S(function(){document.querySelector('[data-cm=side]').click();return 'side by side='+document.querySelector('.cmp-swipe').dataset.cm})()@@1300" \
"$S(function(){document.querySelector('[data-ex=grid]').click();return 'all versions grid tiles='+document.querySelectorAll('.ex-gc').length})()@@1300" \
"$S(function(){document.querySelectorAll('.ex-gc')[0].click();return 'pick v1 from grid -> '+__ex()})()@@1200" \
"$S(function(){window.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}));return 'Esc -> '+__ex()+' panel open='+document.querySelector('#panel').classList.contains('open')+' focus='+(document.activeElement&&document.activeElement.className)})()@@1200" \
"$S(function(){__open('theme.wav');return 'theme.wav'})()@@2200" \
"$S(function(){var a=__pvs();document.querySelector('.pv-acts [data-pv-open]').click();var au=document.querySelector('#exam .pv-audio');return a+' ; exam audio='+!!au+' spectrogram='+!!document.querySelector('#exam .pv-spec img')+' play enabled='+!document.querySelector('#exam .pv-aplay').disabled})()@@1500" \
"$S(function(){window.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}));__open('logo-reveal.json');return 'logo-reveal.json'})()@@2200" \
"$S(function(){var a=__pvs()+' chip stills='+document.querySelectorAll('.pv-chip [data-lot].ok svg').length;document.querySelector('.pv-acts [data-pv-open]').click();return a})()@@2500" \
"$S(function(){var s=document.querySelector('#exam .pv-lottie svg');var r=document.querySelector('#exam .pv-lbar input');return 'film stills='+document.querySelectorAll('.ex-fi.lot.ok svg').length+' lottie drawn='+!!s+' paths='+(s?s.querySelectorAll('path').length:0)+' frames max='+(r&&r.max)+' '+(document.querySelector('#exam .pv-lf')||{}).textContent})()@@300" \
"$S(function(){var r=document.querySelector('#exam .pv-lbar input');r.value=Math.round(r.max*.8);r.dispatchEvent(new Event('input',{bubbles:true}));return 'scrub -> '+document.querySelector('#exam .pv-lf').textContent})()@@900" \
"$S(function(){document.querySelector('[data-ex=compare]').click();return 'lottie compare (as text) ...'})()@@1600" \
"$S(document.querySelector('.cmp-sum')||{}).textContent+' diff lines='+document.querySelectorAll('.pv-diff span').length@@300" \
"$S(function(){window.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}));__open('knot.glb');return 'knot.glb'})()@@2200" \
"$S(function(){var a=__pvs();document.querySelector('.pv-acts [data-pv-open]').click();return a})()@@3000" \
"$S(function(){var c=document.querySelector('#exam .pv-3d canvas');var gl=c&&(c.getContext('webgl2')||c.getContext('webgl'));return '3D canvas='+!!c+' size='+(c?c.width+'x'+c.height:'')+' drawn='+document.querySelector('#exam .pv-3d').classList.contains('ok')})()@@300" \
"$S(function(){document.querySelector('[data-3d=wire]').click();return 'wireframe='+document.querySelector('[data-3d=wire]').getAttribute('aria-pressed')})()@@1200" \
"$S(function(){window.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}));__open('bracket.stl');return 'bracket.stl'})()@@2000" \
"$S(function(){var a=__pvs();document.querySelector('.pv-acts [data-pv-open]').click();return a})()@@2500" \
"$S('stl drawn='+document.querySelector('#exam .pv-3d').classList.contains('ok')+' '+__ex())@@300" \
"$S(function(){window.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}));__open('seedhead.obj');document.querySelector('.pv-acts [data-pv-open]').click();return 'seedhead.obj'})()@@2800" \
"$S('obj drawn='+document.querySelector('#exam .pv-3d').classList.contains('ok')+' '+__ex())@@300" \
"$S(function(){window.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}));__open('ideas.md');return 'ideas.md '})()@@2000" \
"$S(function(){var a=__pvs();document.querySelector('.pv-acts [data-pv-open]').click();return a})()@@1500" \
"$S('formatted='+!!document.querySelector('#exam .md')+' headings='+document.querySelectorAll('#exam .md h2,#exam .md h3').length+' tabs='+[...document.querySelectorAll('#exam [data-tm]')].map(b=>b.textContent).join('/'))@@300" \
"$S(function(){document.querySelector('#exam [data-tm=code]').click();return 'source lines='+document.querySelectorAll('#exam .pv-code span').length})()@@900" \
"$S(function(){window.dispatchEvent(new KeyboardEvent('keydown',{key:'c'}));return 'C -> compare'})()@@1500" \
"$S(document.querySelector('.cmp-sum')||{textContent:'no summary'}).textContent+' added rows='+document.querySelectorAll('.pv-diff .add').length+' removed rows='+document.querySelectorAll('.pv-diff .del').length@@300" \
"$S(function(){window.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}));__open('notes.csv');document.querySelector('.pv-acts [data-pv-open]').click();return 'notes.csv'})()@@1800" \
"$S('table rows='+document.querySelectorAll('#exam .tbl tr').length+' cols='+(document.querySelector('#exam .tbl tr')||{children:[]}).children.length)@@300" \
"$S(function(){window.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}));__open('index.html',1);document.querySelector('.pv-acts [data-pv-open]').click();return 'index.html'})()@@1800" \
"$S(function(){var fr=document.querySelector('#exam iframe');return 'page frame='+!!fr+' sandbox=\"'+(fr&&fr.getAttribute('sandbox'))+'\" csp='+(fr&&/default-src .none./.test(fr.srcdoc))})()@@600" \
"$S(function(){window.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}));__open('Lumen brand guide.pdf');document.querySelector('.pv-acts [data-pv-open]').click();return 'brand guide pdf'})()@@2200" \
"$S(function(){var p=document.querySelectorAll('#exam .pv-page');return 'pages='+p.length+' loaded='+document.querySelectorAll('#exam .pv-page.ok').length+' '+__ex()})()@@300" \
"$S(function(){window.dispatchEvent(new KeyboardEvent('keydown',{key:'+'}));return 'pages zoom -> '+document.querySelector('.zv').textContent})()@@900" \
"$S(function(){window.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}));__open('aurora-promo.mp4');return 'aurora-promo.mp4'})()@@2000" \
"$S(function(){var a=__pvs();var st=document.querySelector('.pv-stage');st.dispatchEvent(new PointerEvent('pointerenter'));return a+' ; hover clip='+!!document.querySelector('.pv-stage .pv-clip')})()@@2500" \
"$S(function(){var c=document.querySelector('.pv-stage .pv-clip');var r='clip readyState='+(c&&c.readyState)+' playing='+(c&&!c.paused);document.querySelector('.pv-stage').dispatchEvent(new PointerEvent('pointerleave'));document.querySelector('.pv-acts [data-pv-open]').click();return r})()@@2500" \
"$S(function(){var v=document.querySelector('#exam video');return 'exam video='+!!v+' src='+(v&&v.currentSrc.split('/').slice(-2).join('/'))+' readyState='+(v&&v.readyState)+' error='+(v&&v.error&&v.error.code)+' '+__ex()})()@@300" \
"$S(function(){window.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}));__open('invoice-26-0100.pdf');return 'deleted invoice, no copy: '})()@@2000" \
"$S(__pvs())@@300" \
"$S(function(){__open('frame-03.jpg');return 'deleted but backed up: '})()@@2000" \
"$S(__pvs())@@300" \
"$S(function(){__map.clearSelection();window.dispatchEvent(new KeyboardEvent('keydown',{key:'g'}));var g=document.querySelector('#gallery');return 'G -> gallery open='+(g&&!g.hidden)+' '+document.querySelector('.ga-count').textContent+' tiles drawn='+document.querySelectorAll('.ga-tile').length+' shelves='+[...document.querySelectorAll('[data-shelf]')].map(b=>b.textContent).join(', ')})()@@1800" \
"$S(function(){var s=document.querySelector('.ga-size input');s.value=3;s.dispatchEvent(new Event('input',{bubbles:true}));var a=document.querySelector('.ga-sz').textContent;return 'size '+a+' cols='+__map.PV._.G.cols+' tiles='+document.querySelectorAll('.ga-tile').length})()@@1300" \
"$S(function(){var s=document.querySelector('.ga-size input');s.value=0;s.dispatchEvent(new Event('input',{bubbles:true}));return 'size '+document.querySelector('.ga-sz').textContent+' cols='+__map.PV._.G.cols})()@@1300" \
"$S(function(){var s=document.querySelector('.ga-size input');s.value=1;s.dispatchEvent(new Event('input',{bubbles:true}));var sel=document.querySelector('.ga-sel select');sel.value='group';sel.dispatchEvent(new Event('change'));return 'by group: headers='+document.querySelectorAll('.ga-head').length})()@@1300" \
"$S(function(){document.querySelector('.ga-every').click();return 'every version: '+document.querySelector('.ga-count').textContent})()@@1300" \
"$S(function(){document.querySelector('[data-shelf=Video]').click();return 'Video shelf: '+document.querySelector('.ga-count').textContent})()@@1200" \
"$S(function(){var t=document.querySelector('.ga-tile');t.dispatchEvent(new PointerEvent('pointerover',{bubbles:true}));return 'hover tile clip='+!!t.querySelector('.ga-clip')})()@@1800" \
"$S(function(){document.querySelector('[data-shelf=Motion]').click();return 'Motion shelf: '+document.querySelector('.ga-count').textContent})()@@1500" \
"$S(function(){return 'lottie stills drawn='+document.querySelectorAll('.ga-lot svg').length})()@@300" \
"$S(function(){document.querySelector('[data-shelf=All]').click();document.querySelector('.ga-every').click();var sc=document.querySelector('.ga-scroll');sc.focus();sc.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight',bubbles:true}));sc.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowDown',bubbles:true}));var f=document.activeElement;return 'arrows -> focus '+(f&&f.getAttribute('aria-label'))})()@@900" \
"$S(function(){document.activeElement.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}));return 'Enter -> '+__ex()})()@@1500" \
"$S(function(){window.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}));var g=document.querySelector('#gallery');return 'Esc -> '+__ex()+' gallery still open='+!g.hidden})()@@900" \
"$S(function(){var sc=document.querySelector('.ga-scroll');sc.scrollTop=sc.scrollHeight;sc.dispatchEvent(new Event('scroll'));return 'scrolled to the end, rows drawn='+document.querySelectorAll('.ga-row').length})()@@900" \
"$S(function(){window.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}));return 'Esc -> gallery hidden='+document.querySelector('#gallery').hidden+' map ui visible='+(getComputedStyle(document.querySelector('#rail')).visibility)})()@@1500" \
"$S(function(){var g=__map.Graph;var p0=g.camera().position.clone();g.controls().autoRotate=true;return 'map resumed'})()@@1500" \
"$S(function(){__open('lumen-mark.png');return 'lumen-mark.png again'})()@@2200" \
"$S(function(){document.querySelector('.pv-acts [data-pv-open]').click();return 'exam open='+!document.querySelector('#exam').hidden})()@@1300" \
"$S(function(){document.querySelector('#exam [data-ex=map]').click();var pk=document.querySelector('#peek');return 'Show on the map -> exam hidden='+document.querySelector('#exam').hidden+' story panel open='+document.querySelector('#panel').classList.contains('open')+' pill shown='+!pk.hidden+' pill='+pk.textContent+' still selected='+(__map.selected&&__map.selected.f&&__map.selected.f.name)})()@@1800" \
"$S(function(){document.querySelector('#peek').click();return 'pill -> story panel open='+document.querySelector('#panel').classList.contains('open')+' pill hidden='+document.querySelector('#peek').hidden})()@@1300" \
"$S(function(){window.dispatchEvent(new KeyboardEvent('keydown',{key:'g'}));var t=[].find.call(document.querySelectorAll('.ga-tile'),function(x){return /^theme\.wav/.test(x.getAttribute('aria-label'))})||document.querySelector('.ga-tile');t.click();return 'gallery -> examine '+__ex().slice(0,40)})()@@1800" \
"$S(function(){document.querySelector('#exam [data-ex=map]').click();return 'Show on the map from the gallery -> gallery hidden='+document.querySelector('#gallery').hidden+' exam hidden='+document.querySelector('#exam').hidden+' panel open='+document.querySelector('#panel').classList.contains('open')+' pill shown='+!document.querySelector('#peek').hidden+' selected='+(__map.selected&&__map.selected.f&&__map.selected.f.name)})()@@1800" \
"$S(function(){window.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}));return 'Esc -> pill hidden='+document.querySelector('#peek').hidden+' selected='+!!__map.selected})()@@900" \
"$S(function(){__open('lumen-mark.png');return 'lumen-mark.png for Open the original'})()@@2200" \
"$S(function(){document.querySelector('.pv-acts [data-pv-open]').click();var a=document.querySelector('#exam .ex-open');window.__origOk='loading';var im=new Image();im.onload=function(){__origOk='loaded '+im.naturalWidth+'x'+im.naturalHeight};im.onerror=function(){__origOk='failed'};im.src=a.href;var got=null;a.addEventListener('click',function(e){got=a.href;e.preventDefault()},{once:true});a.click();return 'Open the original: shown='+!a.hidden+' new tab='+(a.target==='_blank')+' clicked='+!!got+' label='+a.textContent+' exam still open='+!document.querySelector('#exam').hidden})()@@2600" \
"$S(function(){var a=document.querySelector('#exam .ex-open');var r='original file '+__origOk+' label after a moment='+a.textContent;window.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}));return r})()@@900" \
"$S('errors: '+(window.__errs.length?__errs.join(' | '):'none'))@@100"
