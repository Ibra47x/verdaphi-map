"""Builds the viewer page: shell.html + the esbuild bundle + fonts, with map data or a __DATA__ placeholder.
usage: python assemble.py shell.html bundle.js data.json|- out.html"""
import base64, json, os, sys
shell, bundle, data, out = sys.argv[1:5]
here = os.path.dirname(os.path.abspath(__file__))
font = lambda n: base64.b64encode(open(os.path.join(here, 'fonts', n), 'rb').read()).decode()
s = open(shell, encoding='utf-8').read()
css = os.path.join(here, 'previews.css')   # the preview styles live in their own file
if os.path.exists(css): s = s.replace('/*@@PREVIEWS_CSS@@*/', open(css, encoding='utf-8').read(), 1)
s = s.replace('__FONT_SANS__', font('sans.woff2')).replace('__FONT_SERIF__', font('serif.woff2')).replace('__FONT_SERIF_I__', font('serif-italic.woff2'))
js = open(bundle, encoding='utf-8').read()
assert '</script' not in js.lower()
js = js.replace('<!--', '<\\!--')
if data != '-':   # '-' keeps the placeholder for filemap.py to fill in
    d = json.dumps(json.load(open(data, encoding='utf-8')), ensure_ascii=False).replace('<', '\\u003c')   # valid JSON, and no </script> or <!-- can end the data early
    s = s.replace('__DATA__', d, 1)
s = s.replace('<script>__BUNDLE__</script>', '<script>' + js + '</script>', 1)
open(out, 'w', encoding='utf-8').write(s)
print(out, len(s))
