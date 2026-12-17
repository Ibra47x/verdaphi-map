# Verdaphi

Verdaphi keeps every version of everything you make with Claude Code, and grows it into a 3D map you can click, search and replay.

<p align="center"><img src="docs/media/map-grows.gif" width="100%" alt="Pressing Space replays a month of work: the map grows file by file, group by group"></p>

- **A backup that keeps every version.** It runs from Claude Code hooks, so nothing runs in the background and nothing is overwritten.
- **A map of each file's whole life.** Born, edited, renamed, read, moved, deleted, with the request that caused each step.
- **Machine learning that runs on your computer.** Files are grouped by what they are about, and new files take the next seed on a sunflower spiral, so the map never reshuffles.

Try it without installing anything: open [`demo/index.html`](demo/index.html) (a made-up studio with 2,229 files) or [`demo/previews/index.html`](demo/previews/index.html) (51 files with previews) in a browser.

## What you can do

<table>
<tr>
<td width="50%" valign="top"><img src="docs/media/life-story.gif" width="100%" alt="Clicking a file opens its story and stepping along the fern slider"><br><b>Read a file's life.</b> Click any file and walk its versions on the fern slider. The preview follows each step.</td>
<td width="50%" valign="top"><img src="docs/media/compare.gif" width="100%" alt="Two versions of a logo compared by swipe, side by side and difference"><br><b>Compare two versions.</b> Swipe between them, put them side by side, or show only what changed.</td>
</tr>
<tr>
<td valign="top"><img src="docs/media/previews.gif" width="100%" alt="Video, audio, a 3D model, an animation, a PDF and code open full screen one after another"><br><b>See what every file looked like.</b> Video, audio, 3D models, Lottie, PDFs, pictures and code all open in place.</td>
<td valign="top"><img src="docs/media/gallery.gif" width="100%" alt="The gallery grows its tiles, filters to video and shows every kept version"><br><b>Browse it all as a gallery.</b> Press <kbd>G</kbd>. Change the tile size, pick a shelf, or show every kept version.</td>
</tr>
<tr>
<td valign="top"><img src="docs/media/sunflower.gif" width="100%" alt="Pressing V folds each group into a sunflower seed head and back"><br><b>Switch to the sunflower view.</b> Press <kbd>V</kbd>. Each group becomes a seed head, oldest files in the middle.</td>
<td valign="top"><img src="docs/media/search.gif" width="100%" alt="Typing a word lists matching files; one opens and its group is shown on its own"><br><b>Find anything.</b> Press <kbd>/</kbd>, type, jump to a file, then show its group on its own.</td>
</tr>
</table>

<table>
<tr>
<td width="50%" valign="top"><img src="docs/screens/examine.png" width="100%" alt="A 3D model open full screen, turning slowly, with its version and size above it"><br>A 3D model opened from the map, with its version, date and size.</td>
<td width="50%" valign="top"><img src="docs/screens/sunflower.png" width="100%" alt="The sunflower view with the list of groups on the left"><br>The sunflower view, with every group the map found listed on the left.</td>
</tr>
</table>

### Work done by a local model is on the map too

<p align="center"><img src="docs/media/local-model.gif" width="100%" alt="The local model learning panel shows each kind of job week by week, with each rules version"></p>

Claude can hand routine jobs (summing up a long log, pulling rows out of a CSV) to a model running on your own GPU. Each answer is placed next to the file it read and coloured by Claude's check: dew blue for the model's answer, honey when Claude passed or fixed it, coral when Claude threw it out. **Local model learning** shows how each kind of job improves, week by week.

## Install (Windows)

You need Python 3.10 or newer and Claude Code.

1. Download this repository and open PowerShell in its `backup` folder.
2. Run the installer:
   ```powershell
   .\install-backup.ps1
   ```
3. Use Claude Code as usual, then open `Documents\Claude Archive\Open my memory map.cmd`.

The installer puts the tool in `Documents\Claude Archive\_backup tool`, installs its Python libraries into its own virtual environment, and adds three hooks to your Claude Code settings (session start, after each reply, session end). `uninstall-backup.ps1` removes the hooks and leaves your backups where they are. Sign-in files under `.claude` are never copied.

<details>
<summary><b>How the map is made</b></summary>

All of it is standard open-source machine learning, run on your computer:

1. **Text:** each file is described by its name, folder and the requests around it, turned into vectors with TF-IDF and SVD (or a MiniLM sentence model when it's installed).
2. **Links:** files are joined to their nearest neighbours in that space and to the sessions that touched them.
3. **Groups:** Leiden community detection finds the groups.
4. **Layout:** node2vec embeds the graph and UMAP places it in 3D.
5. **Growth:** new files take the next free golden-angle spot (137.5°, as seeds do in a sunflower), so files already on the map never move. Big groups split into smaller heads, like a Romanesco.

Each run also writes the map as JSON and GraphML, so you can open it in Gephi or any graph tool.
</details>

<details>
<summary><b>What can be previewed</b></summary>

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
</details>

<details>
<summary><b>Keys</b></summary>

| Key | Does |
|---|---|
| Space | Play or pause the replay |
| V | Map or sunflower view |
| G | Gallery of every file |
| / | Search |
| ← → Home End | Step through a file's life |
| Backspace | Back to the previous file |
| Esc | Close the gallery, the full-screen view or the story |
</details>

<details>
<summary><b>Connect a local model</b></summary>

Any local agent can take part. It appends lines to a JSONL file in `Documents\Claude Archive\Local model log`: one line when it finishes a job and one when Claude checks the answer.

```json
{"type": "job", "id": "20261205-151205-7f30bd", "time": "2026-12-05T15:12:05Z", "model": "Qwen4-35B-A3B UD-IQ4_XS", "job": "extract",
 "inputs": [{"path": "C:\\Users\\you\\Documents\\invoice-kit\\days.csv", "sha256": "..."}], "answer": "C:\\Users\\you\\Documents\\Claude Archive\\Local model log\\answers\\20261205-151205-7f30bd extract.md"}
{"type": "check", "job": "20261205-151205-7f30bd", "time": "2026-12-05T15:14:30Z", "result": "fixed", "note": "Load-out was 9 hours, not 10."}
```

The map finds that folder by itself when it sits beside the backup, or you can point to it with `--local-log`. The whole format is in [docs/local-agents.md](docs/local-agents.md).

How the model learns:

- Each kind of job has its own rules file, written by Claude: instructions plus lessons. Every version is kept.
- When Claude fixes or throws out an answer, the corrected answer becomes a worked example and a test case, and that kind of job pauses until Claude has written the lesson into its rules.
- A new version of the rules is kept only if it passes every test case the old one passed.
- Each job gets a strict answer shape, checks of its own (every quote and number must be in the source), and up to three tries before it goes back to Claude.
- Spot checks start only after 20 passes in a row. One rejection sends it back to full checks.

Open [`demo/previews/local.html`](demo/previews/local.html) to try it with made-up data.
</details>

<details>
<summary><b>Build the map by hand, change the viewer, folders</b></summary>

```bash
pip install -r map/requirements.txt
python map/filemap.py --out my-map --state shape.json
```

This writes `File life map.html`, the map as JSON and GraphML, and a `previews` folder into `my-map`. `--state` keeps each file's place between runs. `--regroup` tidies the groups, starting from the previous map. `--no-previews` skips the previews, `--preview-seconds` limits how long each run spends making new ones, and `--self-contained` copies small originals into the previews folder so the map can be moved to another computer.

To change the viewer:

```bash
cd viewer-src
npm ci
npx esbuild viewer.js --bundle --minify --format=iife --target=es2020 --outfile=bundle.js
python assemble.py shell.html bundle.js - ../map/viewer.html
```

| Folder | What's in it |
|---|---|
| `map/` | `filemap.py` (builds the map), `previews.py` (makes the file previews), `viewer.html` (the page template), `requirements.txt` |
| `backup/` | The backup and its installer for Windows (PowerShell) |
| `viewer-src/` | Source of the viewer page |
| `demo/` | Demo maps built from made-up data; `demo/previews/` has the file previews |
| `docs/` | The format for local agents, and the pictures on this page |
| `tests/` | The browser test suite used before each release |
</details>

## Privacy

Everything stays on your computer. Your files and transcripts are never sent anywhere. The only download is optional: if you install `sentence-transformers`, it fetches the small open MiniLM model once from Hugging Face; without it, Verdaphi needs no internet at all.

The map page holds the paths and requests from your transcripts, and the `previews` folder beside it holds small copies of your files, so look before you share them. Every name in the demos and on this page is made up.

## License

MIT, see [LICENSE](LICENSE). Third-party code and fonts keep their own licenses, listed in [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).
