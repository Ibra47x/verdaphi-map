#!/usr/bin/python3.12
# Render a local HTML file in WebKitGTK (real browser engine) and save PNG screenshots.
# usage: shot.py file.html out_prefix width height [wait_ms] [js_after ...]
import sys, gi
gi.require_version('Gtk', '3.0'); gi.require_version('WebKit2', '4.1')
from gi.repository import Gtk, WebKit2, GLib
import cairo

path, out, W, H = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
wait = int(sys.argv[5]) if len(sys.argv) > 5 else 6000
steps = sys.argv[6:]

win = Gtk.OffscreenWindow(); win.set_default_size(W, H)
s = WebKit2.Settings(); s.set_enable_webgl(True); s.set_enable_write_console_messages_to_stdout(True)
s.set_hardware_acceleration_policy(WebKit2.HardwareAccelerationPolicy.ALWAYS)
ucm = WebKit2.UserContentManager()
ucm.add_script(WebKit2.UserScript.new("window.addEventListener('error',e=>console.error('UNCAUGHT',e.message,e.filename,e.lineno,e.colno));window.addEventListener('unhandledrejection',e=>console.error('REJECTION',String(e.reason)));", WebKit2.UserContentInjectedFrames.TOP_FRAME, WebKit2.UserScriptInjectionTime.START, None, None))
v = WebKit2.WebView.new_with_user_content_manager(ucm); v.set_settings(s); v.set_size_request(W, H)
win.add(v); win.show_all()

def snap(name, then):
    def done(obj, res):
        try:
            surf = v.get_snapshot_finish(res); surf.write_to_png(f'{out}-{name}.png'); print('saved', f'{out}-{name}.png', flush=True)
        except Exception as e: print('snapshot failed', e, flush=True)
        then()
    v.get_snapshot(WebKit2.SnapshotRegion.VISIBLE, WebKit2.SnapshotOptions.NONE, None, done)

def run_steps(i=0):
    if i >= len(steps): Gtk.main_quit(); return
    js, ms = steps[i].rsplit('@@', 1) if '@@' in steps[i] else (steps[i], '2500')
    def after_js(o, r):
        try:
            res = v.evaluate_javascript_finish(r); print('js ->', res.to_string() if res else None, flush=True)
        except Exception as e: print('js error', e, flush=True)
        GLib.timeout_add(int(ms), lambda: (snap(f's{i+1}', lambda: run_steps(i + 1)), False)[1])
    v.evaluate_javascript(js, -1, None, None, None, after_js)

def loaded(view, ev):
    if ev == WebKit2.LoadEvent.FINISHED:
        GLib.timeout_add(wait, lambda: (snap('s0', run_steps), False)[1])
v.connect('load-changed', loaded)
v.load_uri('file://' + path)
GLib.timeout_add(int(__import__("os").environ.get("SHOT_LIMIT","240000")), lambda: Gtk.main_quit())
Gtk.main()
