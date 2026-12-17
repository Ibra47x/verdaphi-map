#!/bin/bash
# The local model checks (v6): local steps on the map, in each story, and Claude's checks.
# usage: suite_local.sh page.html prefix W H
D=$(cd "$(dirname "$0")" && pwd)
H=$(cat "$D/helpers.js")
P=$1; OUT=$2; W=$3; HH=$4
S='__step=(window.__step||0)+1;'
OPEN='window.__open=function(nm){var f=__map.files.find(function(f){return f.name.indexOf(nm)>=0});if(!f)return "no "+nm;__map.select(__map.nodeById.get(f.id));return f.name};window.__story=function(){return Array.from(document.querySelectorAll("#panel li[data-i]")).map(function(e){return e.textContent.replace(/\s+/g," ").trim().slice(0,150)}).join(" || ")};"ok"'
SHOT_LIMIT=300000 timeout 320 xvfb-run -a -s "-screen 0 ${W}x${HH}x24" ${PY:-python3} "$D/shot.py" $P $OUT $W $HH ${WAIT:-8000} \
"$H;$OPEN@@300" \
"$S'count: '+document.querySelector('#count').textContent+' | local links='+__map.links.filter(function(l){return l.kind==='local'}).length@@600" \
"$S(function(){var r=__open('extract.md');return r})()@@2600" \
"$S'story: '+__story()+' | gaps: '+(document.querySelector('#panel .gaps')||{}).textContent@@300" \
"$S(function(){return __open('days.csv')})()@@2600" \
"$S'story: '+__story()@@300" \
"$S(function(){return __open('summarize.md')})()@@2600" \
"$S'story: '+__story()@@300" \
"$S(function(){var fs=__map.files.filter(function(f){return f.name.indexOf('summarize.md')>=0});__map.select(__map.nodeById.get(fs[1].id));return fs[1].name})()@@2600" \
"$S'story: '+__story()@@300" \
"$S(function(){return __open('-e09a3c extract.md')})()@@2600" \
"$S'story: '+__story()+' | gaps: '+(document.querySelector('#panel .gaps')||{}).textContent@@300"
