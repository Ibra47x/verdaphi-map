# Third-party notices

Verdaphi's own code is MIT licensed (see LICENSE). It includes or uses the work below, each under its own license.

## Bundled into the viewer page

The viewer page (`map/viewer.html`, `demo/index.html`) contains these JavaScript packages, built with esbuild. Their full license texts are in `licenses/javascript-bundle.txt`.

| Package | Version | License |
|---|---|---|
| 3d-force-graph | 1.80.3 | MIT |
| @babel/runtime | 7.29.19 | MIT |
| @tweenjs/tween.js | 25.0.0 | MIT |
| accessor-fn | 1.5.3 | MIT |
| d3-array | 3.2.5 | ISC |
| d3-binarytree | 1.0.2 | MIT |
| d3-color | 3.1.1 | ISC |
| d3-dispatch | 3.0.2 | ISC |
| d3-force-3d | 3.0.8 | MIT |
| d3-format | 3.1.3 | ISC |
| d3-interpolate | 3.0.2 | ISC |
| d3-octree | 1.1.0 | MIT |
| d3-quadtree | 3.0.2 | ISC |
| d3-scale | 4.0.3 | ISC |
| d3-scale-chromatic | 3.1.1 | ISC |
| d3-selection | 3.0.1 | ISC |
| d3-time | 3.1.1 | ISC |
| d3-time-format | 4.1.1 | ISC |
| d3-timer | 3.0.2 | ISC |
| data-bind-mapper | 1.0.3 | MIT |
| dompurify | 3.5.1 | Apache-2.0 (dual MPL-2.0 or Apache-2.0) |
| float-tooltip | 1.8.1 | MIT |
| kapsule | 1.16.3 | MIT |
| lodash-es | 4.18.1 | MIT |
| lottie-web (light player) | 5.13.0 | MIT |
| ngraph.events | 1.4.0 | BSD-3-Clause |
| ngraph.forcelayout | 3.3.1 | BSD-3-Clause |
| ngraph.graph | 20.1.2 | BSD-3-Clause |
| ngraph.merge | 1.0.0 | MIT |
| ngraph.random | 1.2.0 | BSD-3-Clause |
| polished | 4.3.1 | MIT |
| preact | 11.3.0 | MIT |
| three | 0.187.0 | MIT |
| three-forcegraph | 1.43.7 | MIT |
| three-render-objects | 1.46.0 | MIT |
| tinycolor2 | 1.6.0 | MIT |

Fonts embedded in the page:

| Font | License | Text |
|---|---|---|
| Instrument Sans | SIL Open Font License 1.1 | `licenses/Instrument-Sans-OFL.txt` |
| Instrument Serif | SIL Open Font License 1.1 | `licenses/Instrument-Serif-OFL.txt` |

## Installed on your computer, not included here

`map/requirements.txt` lists the Python libraries the map builder uses. The installer downloads them from PyPI into the tool's own virtual environment; they are not part of this repository.

| Library | License |
|---|---|
| numpy | BSD-3-Clause (small parts 0BSD, MIT, Zlib, CC0-1.0) |
| scipy | BSD-3-Clause |
| scikit-learn | BSD-3-Clause |
| networkx | BSD-3-Clause |
| leidenalg | GPL-3.0-or-later |
| igraph (python-igraph) | GPL-2.0-or-later |
| gensim | LGPL-2.1-only |
| umap-learn | BSD-3-Clause |
| sentence-transformers (optional) | Apache-2.0 |
| Pillow (previews) | MIT-CMU |
| pypdfium2 (optional, PDF pages) | BSD-3-Clause or Apache-2.0; bundled PDFium BSD-3-Clause and Apache-2.0 |
| ffmpeg (optional, video and some audio) | LGPL-2.1-or-later or GPL, depending on the build; called as a separate program if it is installed, never bundled |

leidenalg and igraph are GPL. Verdaphi only calls them when they are installed and does not ship them; without them it falls back to networkx's Louvain method.
