# Verdaphi

Verdaphi keeps a copy of everything you make with Claude Code and shows each file's whole life on a 3D map you can click, drag and replay.

It does two jobs as one tool:

- **Backup.** A copy-only backup that runs from Claude Code hooks (session start, after each reply, session end). There is no timer and nothing runs in the background when Claude Code isn't running. Every version is kept.
- **File life map.** After each backup, Verdaphi reads your Claude Code transcripts and builds a single HTML page: every file, every session, and every step in between (born, edited, renamed, read, moved, deleted), with the request that caused each step.

![Map view](docs/map.png)

Open [`demo/index.html`](demo/index.html) in a browser to try it with made-up data (2,229 files, 40 projects). [`demo/previews/index.html`](demo/previews/index.html) is a smaller made-up studio (51 files) that shows the file previews.

## What you can do on the map

- **Click any file** to read its life from start to finish. The fern-shaped slider at the top of the story is the file's timeline: drag the bud along it, scroll over it, tap a step, or press play.
- **Replay time** with the bar at the bottom and watch the map grow.
- **Switch to the sunflower view** (key `V`), where each group grows as a seed head and the oldest files sit at the centre.
- **Search** with the arrow keys and Enter, filter by state, isolate a group, and go back with `Backspace`.
- **See what each file looked like.** The story shows a preview of the version the slider is on, with a strip of every kept version. Open it full screen to zoom, step through versions, compare two of them, or jump back to the file on the map.
- **Browse everything in the gallery** (key `G`): every file as a tile on a snapping grid, with four sizes, five orders, shelves by kind and an "Every version" switch.
- **See what a local model did.** Jobs a local model ran for Claude show in their own colour, with Claude's check of each answer (see below).

![Comparing two versions](docs/compare.png)

### What can be previewed

| Kind | Preview |
|---|---|
| Pictures (PNG, JPG, WebP, GIF, SVG) | The picture, zoom and pan, compare by swipe, side by side or difference |
| Video | A poster, a short silent clip on hover, and a player (needs ffmpeg) |
| Lottie animations | The animation itself, with a scrub bar |
| Audio | Waveform, spectrogram and a player (WAV built in; other kinds need ffmpeg) |
| 3D models (GLB, OBJ, STL) | A model you can turn, with a wireframe switch |
| PDF | Its pages (needs pypdfium2) |
| Markdown, CSV, HTML, code and text | Formatted text, tables, the page shown with scripts removed, highlighted code, and line-by-line changes between versions |

Previews are made once for each unique file content (by SHA-256) and reused on every later run. Large originals are not copied: the page points to the file where it already is, on disk or in the backup. Deleted files still show their last backup copy, and earlier text versions are rebuilt from the transcripts.

![Gallery](docs/gallery.png)

| Key | Does |
|---|---|
| Space | Play or pause |
| V | Map or sunflower view |
| G | Gallery of every file |
| ← → Home End | Step through a file's life |
| Backspace | Back to the previous file |
| Esc | Close the gallery, the full-screen view or the story |

![Sunflower view](docs/sunflower.png)

## How the map is made

All of it is standard open-source machine learning, run locally on your computer:

1. **Text:** each file is described by its name, folder and the requests around it, turned into vectors with TF-IDF and SVD (or a MiniLM sentence model when it's installed).
2. **Links:** files are joined to their nearest neighbours in that space and to the sessions that touched them.
3. **Groups:** Leiden community detection finds the groups.
4. **Layout:** node2vec embeds the graph and UMAP places it in 3D.
5. **Growth:** new files take the next free golden-angle spot (137.5°, as seeds do in a sunflower), so files already on the map never move. Big groups split into smaller heads, like a Romanesco.

Each run also writes the map as JSON and GraphML, so you can open it in Gephi or any graph tool.

## Use a local model beside Claude

Claude can hand routine, token-heavy jobs (summing up a long log, pulling rows out of a CSV, sorting a list) to a model running on your own GPU, and keep its own attention for design and judgment. Verdaphi puts that work on the map too, so nothing a local model touched is lost:

- **Dew blue** steps and links: the local model read a file and wrote an answer. The answer is its own file, placed next to what it read.
- **Honey** step: Claude checked the answer and it passed, or Claude fixed it before using it.
- **Coral** step: Claude threw the answer out.
- An answer nobody has checked yet says so in its story.

![A local model's answer on the map, with Claude's check](docs/local.png)

Any local agent can take part. It only has to append lines to a JSONL file in `Documents\Claude Archive\Local model log`, one line when it finishes a job and one when Claude checks the answer:

```json
{"type": "job", "id": "20261205-151205-7f30bd", "time": "2026-12-05T15:12:05Z", "model": "Qwen4-35B-A3B UD-IQ4_XS", "job": "extract",
 "inputs": [{"path": "C:\\Users\\you\\Documents\\invoice-kit\\days.csv", "sha256": "..."}], "answer": "C:\\Users\\you\\Documents\\Claude Archive\\Local model log\\answers\\20261205-151205-7f30bd extract.md"}
{"type": "check", "job": "20261205-151205-7f30bd", "time": "2026-12-05T15:14:30Z", "result": "fixed", "note": "Load-out was 9 hours, not 10."}
```

The map finds that folder by itself when it sits beside the backup, or you can point to it with `--local-log`. The whole format is in [docs/local-agents.md](docs/local-agents.md).

**An example setup:** Qwen4-35B-A3B (4-bit) on llama.cpp, on a 24 GB laptop GPU, driven by its own small runner (kept in a separate repository). It writes the log above, refuses work when the GPU is hot, busy or on battery, and unloads the model by itself after a hold worked out from its own measurements (10 seconds to 2 minutes), so it holds no GPU memory between jobs.

**How the local model learns.** Every answer is checked by Claude before anyone uses it, and every fix feeds the next job:

- Each kind of job has its own rules file, written by Claude: instructions plus lessons. Every version is kept.
- When Claude fixes or throws out an answer, the corrected answer becomes a worked example the model sees next time, and a test case. That kind of job is paused until Claude has written the lesson into its rules, or said why none is needed.
- A new version of the rules is kept only if it passes every test case the old one passed. Otherwise it is refused, and kept aside.
- Each job gets a strict answer shape, checks of its own (every quote and number must be in the source), and up to three tries before it goes back to Claude.
- Spot checks start only after 20 passes in a row and a clean test run. One rejection sends it back to full checks.

On the map, each rules version is a file, linked to the answers that taught it, and **Local model learning** shows each kind of job week by week.

Open [`demo/previews/local.html`](demo/previews/local.html) to try it with made-up data.

## Folders

| Folder | What's in it |
|---|---|
| `map/` | `filemap.py` (builds the map), `previews.py` (makes the file previews), `viewer.html` (the page template), `requirements.txt` |
| `backup/` | The backup and its installer for Windows (PowerShell) |
| `viewer-src/` | Source of the viewer page, for anyone who wants to change it |
| `demo/` | Demo maps built from made-up data; `demo/previews/` has the file previews |
| `tests/` | The browser test suite used before each release |

## Install (Windows)

Needs Python 3.10 or newer and Claude Code.

```powershell
cd backup
.\install-backup.ps1
```

The installer puts the tool in `Documents\Claude Archive\_backup tool`, installs the Python libraries into its own virtual environment there, and adds three hooks to your Claude Code settings. Open the map with `Documents\Claude Archive\Open my memory map.cmd`. `uninstall-backup.ps1` removes the hooks and leaves your backups where they are.

Sign-in files under `.claude` are never copied.

## Build the map by hand

```bash
pip install -r map/requirements.txt
python map/filemap.py --out my-map --state shape.json
```

This writes `File life map.html`, the map as JSON and GraphML, and a `previews` folder into `my-map`. `--state` keeps each file's place between runs. `--regroup` tidies the groups, starting from the previous map. `--no-previews` skips the previews, `--preview-seconds` limits how long each run spends making new ones (the rest are made next run), and `--self-contained` copies small originals into the previews folder so the map can be moved to another computer.

## Change the viewer

```bash
cd viewer-src
npm ci
npx esbuild viewer.js --bundle --minify --format=iife --target=es2020 --outfile=bundle.js
python assemble.py shell.html bundle.js - ../map/viewer.html
```

## Privacy

Everything stays on your computer. Your files and transcripts are never sent anywhere. The only download is optional: if you install `sentence-transformers`, it fetches the small open MiniLM model once from Hugging Face; without it, Verdaphi uses TF-IDF and needs no internet at all. The map page is a single file you can keep or share as you choose; it contains the paths and requests from your transcripts, so look before you share it. The `previews` folder beside it holds small copies of your files, so the same goes for it.

## License

MIT, see [LICENSE](LICENSE). Third-party code and fonts keep their own licenses, listed in [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).
