<p align="center">
  <img src="assets/logo.svg" width="112" height="112" alt="rasterless logo: pixels on the left turning into a smooth vector curve on the right">
</p>

<h1 align="center">rasterless</h1>

<p align="center"><b>PNG to SVG with AI.</b> Leave the pixels behind.</p>

<p align="center">
  Hand a PNG, JPG, or WebP icon, logo, or flat illustration to your AI and get back a small SVG built the way a designer builds one: real objects, in named groups, checked against the original.
</p>

<p align="center">
  <a href="https://github.com/dheerajponnaganti/rasterless/releases/latest"><img src="https://img.shields.io/badge/version-0.2.0-FF6B4A?style=flat-square" alt="version 0.2.0"></a>
  <a href="#install"><img src="https://img.shields.io/badge/Claude_Code-plugin-14142B?style=flat-square" alt="Claude Code plugin"></a>
  <a href="#install"><img src="https://img.shields.io/badge/Claude.ai-skill-14142B?style=flat-square" alt="Claude.ai skill"></a>
  <a href="#install"><img src="https://img.shields.io/badge/ChatGPT-skill-14142B?style=flat-square" alt="ChatGPT skill"></a>
  <a href="#install"><img src="https://img.shields.io/badge/Codex-skill-14142B?style=flat-square" alt="Codex skill"></a>
  <a href="#install"><img src="https://img.shields.io/badge/Gemini_CLI-extension-14142B?style=flat-square" alt="Gemini CLI extension"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT_%2B_GPL_Potrace-3B5BFD?style=flat-square" alt="MIT license, bundled Potrace port under GPL"></a>
  <img src="https://img.shields.io/badge/python-3.10%2B-3B5BFD?style=flat-square" alt="Python 3.10+">
</p>

<p align="center">
  <a href="#see-it-work">Samples</a> ·
  <a href="#layers-your-ai-plans">Layers</a> ·
  <a href="#install">Install</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#benchmarks">Benchmarks</a> ·
  <a href="#faq">FAQ</a>
</p>

<p align="center">
  <img src="assets/readme/hero.png" alt="A smile from a 512 px emoji zoomed 6.5 times: blocky pixels as PNG, a smooth curve as SVG">
</p>

## Why this exists

Most PNG to SVG converters were built for photos. On icons, logos, and flat art they produce jagged shapes, slightly wrong colors, specks along the edges, and files bigger than the PNG. Even the good ones hand you a pile of color blobs: every dark pixel in one path, every skin tone in another. Nobody can edit that.

rasterless is built for flat graphics, the kind an AI image tool or a designer hands you as a PNG: icons, logos, emoji, stickers, and flat illustrations, plus grayscale 3D art in shaded mode.

- **Objects, not color blobs.** Every shape is its own layer, stacked the way a designer draws: a whole face with the glasses on top, not a face with holes cut out.
- **Planned by your AI.** Your AI reads a numbered map of the layers, decides what the real objects are, and puts them in named groups (`hat`: `hat-crown`, `hat-band`, `hat-brim`).
- **Whole shapes underneath.** The parts a shape hides are filled in, so you can move the glasses and find a face behind them.
- **True colors.** The palette comes from the flat insides of shapes, so anti-aliasing never turns into fake colors.
- **Sub-pixel edges.** The image is upscaled and snapped before tracing, so curves land between pixels where they belong.
- **No hairline gaps.** Layers overlap slightly, so the background never shows through a seam.
- **Self-check.** Every SVG is rendered back, compared with the input pixel by pixel, and the misses are drawn in red on a preview.
- **Small files.** On average a third the size of VTracer's output for the same icon.

## See it work

Everyday UI icons come out a few KB in size and recolor from CSS.

<p align="center">
  <img src="assets/readme/basics.png" alt="20 everyday icons, all at 0.00% mismatch: 12 black and white UI icons (house, search, heart, bell, gear, user, camera, mail, cart, star, weather, lock) shown in black, then recolored coral and white with CSS, and 8 simple color icons (heart, star, fire, light bulb, lightning, crown, rainbow, clover), averaging 2.5 KB">
</p>

Then the hard stuff: detailed emoji with up to 21 colors, a JPG, a tiny WebP, and an icon that ChatGPT drew.

<p align="center">
  <img src="assets/readme/gallery.png" alt="Eight real outputs: Fluent juggler 21 colors 46 layers 17 KB, ChatGPT rocket 15 colors 27 layers 7.2 KB, Twemoji flying saucer 6 colors 13 layers 6.0 KB, Fluent satellite from a 128 px WebP 5 colors 18 layers 6.4 KB, Twemoji cook from a JPG 10 colors 28 layers 21 KB, Twemoji detective 5 colors 12 layers 8.4 KB, Phosphor duotone battery 4 layers 1.5 KB, Lucide spline 1 layer 1.8 KB">
</p>

Every input and every SVG above is in [`samples/`](samples) and [`samples/basics/`](samples/basics). Open the SVGs, zoom in as far as you like, and diff them against the PNGs.

<p align="center">
  <img src="assets/readme/versus.png" alt="Satellite dish zoomed 5 times: the original PNG is jagged, VTracer is 54 KB with a wobbly strut, rasterless is 8.4 KB with 17 layers">
</p>

## Layers your AI plans

Pixels know colors. They do not know that two brown patches are one head of hair, or that the coat and the collar belong together. Your AI does. So the work is split in two:

1. **The script traces.** It splits every color into its separate shapes, stacks them (a shape that sits inside another's outline goes on top), fills in the parts each shape hides, and draws a numbered map: `l1` at the bottom, counting up.
2. **Your AI plans.** It looks at the map next to your image and writes a short plan: the real objects, back to front, each with a name, a group, and the map layers it is made of.
3. **The script converts again** with that plan. Each group becomes a `<g>`, each object gets the AI's name, and anything the plan forgot is marked `?` on a fresh map so the AI can fix it.

<p align="center">
  <img src="assets/readme/plan.png" alt="Three panels for the Twemoji detective: a numbered layer map with layers l1 to l12, the AI's plan in JSON listing hair, face, coat, and hat-brim with their groups and layers, and the grouped SVG with head, body, and hat drawn alone and their objects listed">
</p>

What you get back opens in Figma or a code editor already organized:

```xml
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">
  <g id="head">
    <path id="hair" .../> <path id="face" .../> <path id="nose" .../> <path id="sunglasses" .../>
  </g>
  <g id="body">
    <path id="coat" .../> <path id="collar" .../> <path id="coat-seam" .../>
  </g>
  <g id="hat">
    <path id="hat-crown" .../> <path id="hat-band" .../> <path id="hat-brim" .../>
  </g>
</svg>
```

Every object is a whole shape, even where something sits on top of it. Pull the dome off the saucer and the deck under it is a full oval:

<p align="center">
  <img src="assets/readme/layers.png" alt="The Twemoji flying saucer as PNG, its 13 layers named by the AI (light-beam, hull, rim, deck, dome, dome-glare, light-1 to light-7), and four single layers drawn alone: the deck, dome, rim, and hull are each a whole shape">
</p>

You never have to touch the plan. If you want to, it is a small JSON file, described [below](#the-plan-file).

### How good are the layers?

Measured, not eyeballed. The test takes designer-made SVGs from open icon sets, renders them to images, converts them back, and counts how many of the designer's own shapes come back as one of our objects. The 140 icons come from 14 sets that were never looked at while building this, and each is fed four ways:

| Input | One path per color | Layers | Layers with a flawless plan |
|---|:---:|:---:|:---:|
| PNG, 512 px | 38% | **48%** | 75% |
| PNG, 128 px | 34% | **46%** | 71% |
| JPG on white | 35% | **46%** | 72% |
| WebP, 128 px | 29% | **36%** | 57% |

The flawless plan is built from the designer's own file, so it shows how far the plan step can go. Real plans land in between. On 14 of these icons, plans an AI wrote from the layer map matched 48% of the shapes and stacked 87% of the overlapping pairs in the designer's order, against 55% with no plan.

In the chat apps, on 10 more designer icons rendered with the blur, color drift, and noise of AI-generated images:

| Where | Icons | Shapes matched | Same icons, no plan |
|---|:---:|:---:|:---:|
| Claude.ai | 10 | **71%** | 61% |
| ChatGPT | 5 | **73%** | 47% |

About half of the misses are boundaries the pixels do not show at all (a face and ears in one skin color), which only a plan can find. The rest are split or grouped differently from the designer, who may draw all five bars of a chart as one path. The weakest case today is thick-outlined sticker art, where the outline comes back as its own object instead of a stroke on each shape. The test is in [`tests/layers/`](tests/layers), with every score explained.

### It checks its own work

Every conversion is drawn back and compared with the original. Anything visibly off is marked in red and counted. Below is a real miss the check caught, and the same icon after the fix.

<p align="center">
  <img src="assets/readme/selfcheck.png" alt="Two real preview images of the juggler emoji. With an old 16-color limit the mouth turned purple and the check marked the mouth and eyes in red, mismatch 0.54%. Today all 21 colors are kept and the check is clean, mismatch 0.00%">
</p>

The check runs everywhere. Where the `resvg-py` renderer cannot be installed, as in some chat sandboxes with no network, a small built-in renderer draws the SVG instead.

### Shaded art

Gray 3D-style illustrations get a second mode. The gray range is cut into stacked bands that can never leave gaps, the steps are softened with a light blur, and glossy balls are detected and rebuilt as real radial gradients fitted to the original.

<p align="center">
  <img src="assets/readme/shaded.png" alt="A grayscale illustration of glossy spheres on a dark orb, as PNG input and SVG output">
</p>

## Install

Works in Claude Code, Claude.ai, ChatGPT, Codex, Gemini CLI, and Cursor.

**Requirements:** Python 3.10 or newer on your own machine (Claude Code, Codex, Gemini CLI, Cursor, command line). [uv](https://docs.astral.sh/uv/) is recommended, since it installs the Python packages for you. Claude.ai and ChatGPT run it in their own sandbox, so you need nothing there.

<details open>
<summary><b>Claude Code</b></summary>

```
/plugin marketplace add dheerajponnaganti/rasterless
/plugin install rasterless@dheeraj-skills
```

To update later, run these in a terminal, or use the **Marketplaces** tab of `/plugin`:

```bash
claude plugin marketplace update dheeraj-skills
claude plugin update rasterless@dheeraj-skills
```
</details>

<details>
<summary><b>Any agent, one command</b></summary>

Works with Claude Code, Codex, Cursor, and 20+ other agents through the open [skills CLI](https://skills.sh):

```bash
npx skills add dheerajponnaganti/rasterless
```
</details>

<details>
<summary><b>Claude.ai</b></summary>

1. Download `rasterless.zip` from the [latest release](https://github.com/dheerajponnaganti/rasterless/releases/latest).
2. Open **Settings → Customize → Skills**, click **+ Add → Upload skill**, and pick the zip.
3. Make sure **Settings → Capabilities → Cloud code execution and file creation** is on. Skills need it.
</details>

<details>
<summary><b>ChatGPT</b></summary>

1. Download `rasterless.zip` from the [latest release](https://github.com/dheerajponnaganti/rasterless/releases/latest).
2. Open **Plugins → Skills → Add → Upload from your computer** and pick the zip. Your plan needs the Skills feature.
3. Switch to **Work** mode, attach an icon, type `@raster`, press <kbd>Tab</kbd> to pick **Rasterless**, and ask for the conversion.

To update, upload the new zip and choose **Replace existing**.
</details>

<details>
<summary><b>Codex</b></summary>

Ask Codex to install it with its built-in installer:

```
$skill-installer install https://github.com/dheerajponnaganti/rasterless/tree/main/skills/rasterless
```

Or copy it in by hand:

```bash
git clone https://github.com/dheerajponnaganti/rasterless
cp -R rasterless/skills/rasterless ~/.codex/skills/
```

Restart Codex, then ask for a conversion or call it directly with `$rasterless`. The first run downloads a few Python packages, so allow network access when Codex asks.
</details>

<details>
<summary><b>Gemini CLI</b></summary>

```bash
gemini extensions install https://github.com/dheerajponnaganti/rasterless
```

Restart Gemini CLI, then ask for a conversion. Gemini asks once before it activates the skill.
</details>

<details>
<summary><b>Cursor</b></summary>

Use the skills CLI from **Any agent, one command** above, or copy the skill into your personal skills folder:

```bash
git clone https://github.com/dheerajponnaganti/rasterless
cp -R rasterless/skills/rasterless ~/.cursor/skills/
```
</details>

<details>
<summary><b>Command line, no AI needed</b></summary>

Get the scripts:

```bash
git clone https://github.com/dheerajponnaganti/rasterless
cd rasterless
```

With uv, the Python packages install themselves on the first run. Without uv, run `pip install pillow numpy scipy resvg-py` (add `opencv-python-headless` for shaded mode) and use `python3` in place of `uv run`.

Without an AI, you get the traced layers with ids `l1`, `l2`, and so on. You can write a plan yourself and convert again with `--objects`. The commands and flags are listed [below](#commands).
</details>

### Where it runs

| | Terminal agents (Claude Code, Codex, Gemini CLI, Cursor) | Chat apps (Claude.ai, ChatGPT) |
|---|---|---|
| Python packages | `uv` installs them on the first run | Already in the sandbox |
| The self-check | Full renderer (`resvg-py`) | Full renderer, or the built-in one without network |
| Input | Files, globs, whole folders | The images you attach |
| Output | Next to the input, or any folder | A download link in the chat |
| Plan step | Yes | Yes |

### What to say to your AI

| You say | What it does |
|---|---|
| "make this png an svg" + the image | Converts, checks the preview, plans the objects and groups, converts again with that plan, and hands you the SVG |
| "convert every icon in `./icons` to svg" | Converts the whole folder into a folder of SVGs. Large batches skip the plan step unless you ask for it |
| "I need it for Figma" | Adds `--design`: exact hex colors, plus width and height |
| "one path per color, please" | Adds `--by-color`, so each color is a single path with no layer ids |
| "keep the blue square behind it" | Adds `--keep-bg`, so the solid background stays as the bottom layer |
| "the mouth came out the wrong color" | Re-runs with `--colors N` set to the real number of colors |
| "put the wheels in their own group" | Edits the plan and converts again |
| "this is a shaded gray illustration" | Switches to shaded mode (`rasterless_shaded.py`) |
| "the shading looks steppy" | Re-runs shaded mode with more bands, for example `--levels 32` |
| "the glossy balls look flat" | Re-runs shaded mode with `--spheres` |

> [!TIP]
> In Claude.ai and ChatGPT, name the skill: "make this an svg **using rasterless**". With a vague prompt, a chat AI sometimes writes an SVG by hand instead. A hand-drawn SVG looks like your image from a distance and does not match it up close.

### Commands

Prefix each command with `uv run skills/rasterless/scripts/` (or `python3 skills/rasterless/scripts/` after a `pip install`).

| Command | What it does |
|---|---|
| `rasterless.py logo.png` | Writes `logo.svg` next to `logo.png` |
| `rasterless.py logo.png -o brand/mark.svg` | Writes the SVG to a path you choose |
| `rasterless.py icons/ -o svg/` | Converts a whole folder (or a list of files) into the `svg/` folder. A file that fails is reported and skipped |
| `rasterless.py logo.png --preview` | Also saves the check image and the numbered layer map, and prints where they are |
| `rasterless.py logo.png --objects plan.json --preview` | Converts again with an object plan: named objects in `<g>` groups |
| `rasterless.py app-icon.png --keep-bg --design` | Keeps the colored square and writes exact colors for a design tool |
| `rasterless_shaded.py art.png --spheres --preview` | Shaded mode for grayscale 3D art, with glossy balls as real gradients |

### Flags

**`rasterless.py`** (flat icons)

| Flag | Default | What it does | Use it when |
|---|---|---|---|
| `-o PATH` | next to the input | Output file, or a folder when you pass several inputs | You want the SVG somewhere else |
| `--preview` | off | Saves a PNG with three panels (original, SVG render, and mismatches in red), plus a numbered layer map | You want to see the result before trusting it |
| `--objects PLAN.json` | off | Converts with an object plan (see [the plan file](#the-plan-file)) | Your AI writes the plan from the layer map. You rarely type it yourself |
| `--grid` | off | Saves the input on a coordinate grid and converts nothing | Your AI needs pixel positions for a plan's `points` |
| `--colors N` | auto, up to 24 | Forces exactly N colors. Can go above 24 | Two shades merged, a near-duplicate color appeared, or a tiny feature took a neighbor's color |
| `--keep-bg` | off | Keeps a solid background as the bottom layer instead of dropping it | App icons that sit on a colored square |
| `--by-color` | off | One path per color, as in 0.1, instead of one layer per object | You want to recolor all parts of one color in one place |
| `--design` | off | Exact hex colors everywhere, plus `width` and `height` | Figma, Illustrator, Sketch, or print |

**`rasterless_shaded.py`** (grayscale 3D art)

| Flag | Default | What it does | Use it when |
|---|---|---|---|
| `-o PATH` | next to the input | Output file, or a folder for several inputs | You want the SVG somewhere else |
| `--preview` | off | Saves the same three-panel check image | Always a good idea for shaded art |
| `--levels N` | 20 | Number of gray bands. More is smoother and bigger | Steps are visible (try 28 to 32) or the file is too big (try 12) |
| `--blur S` | 1 | Softens the steps between bands, in pixels. `0` gives hard bands | `0` for design tools, `1.5` to `2` for softer shading |
| `--spheres` | off | Finds round glossy balls and redraws them as real radial gradients | The art has shiny spheres, nodes, or buttons |

### The plan file

A plan lists the objects back to front. The layer ids come from the layer map of the first run, so convert again with the same input and flags.

```json
{"objects": [
  {"name": "face", "group": "head", "layers": ["l5"]},
  {"name": "left-ear", "group": "head", "layers": ["l3"], "points": [[180, 220]]},
  {"name": "right-ear", "group": "head", "layers": ["l3"], "points": [[330, 220]]},
  {"name": "wheels", "group": "car", "layers": ["l11", "l12"]}
],
 "drop": ["l9"]}
```

| Field | What it does |
|---|---|
| `name` | The object's id in the SVG. Short, lowercase, hyphenated |
| `group` | Objects with the same group go in one `<g>` with that id. Optional |
| `layers` | The map layers this object is made of. Several layers become one path, or a `<g>` with one path per color |
| `points` | Pixel positions inside the object, for a layer two objects share with no edge between them (ears and a face in one skin color). The layer is split by nearest point |
| `drop` | Layers that are background seen through a gap, such as white inside a ring on a white image. They become see-through |

A layer the plan leaves out joins the nearest object of its color, or the object it touches most, and is marked `?` on the new layer map. Without `group`, objects sit at the top level of the SVG.

### Reading the result line

Every file prints one line:

```
juggler.svg: 21 colors, 46 layers [#eebfaa #321b41 ...], 681 segments, 16.8 KB, mismatch 0.00%, preview /tmp/.../juggler.preview.png, layer map /tmp/.../juggler.layers.png
detective.svg: 5 colors, 10 objects, 10 paths [#66757f #292f33 ...], 385 segments, 8.9 KB, mismatch 0.00%, preview /tmp/.../detective.preview.png, layer map /tmp/.../detective.layers.png
```

| Part | Meaning |
|---|---|
| `21 colors` | How many colors, listed in brackets as hex values. `mono` means a single color. `#000000@20%` is a see-through color |
| `46 layers` | How many layers (one per shape). Each has an id, `l1` at the bottom, for the AI's plan |
| `10 objects, 10 paths` | With a plan: how many objects, and how many paths they use. An object with several colors is a `<g>` with one path per color |
| `N parts not in the plan` | With a plan: layers the plan left out, joined to a neighbor by guess and marked `?` on the layer map |
| `681 segments` | Curve and line pieces across all paths. Fewer means a simpler drawing |
| `16.8 KB` | Size of the SVG file |
| `mismatch 0.00%` | Share of pixels that visibly differ when the SVG is drawn back. Under 0.5% is a pass |
| `preview ...` | Where the three-panel check image was saved (only with `--preview`) |
| `layer map ...` | Where the numbered map of the layers was saved (only with `--preview`) |
| `WARNING: ...` | The image has gradients or shading, so flat bands were used. Read the FAQ on gradients |
| `(built-in renderer)` | `resvg-py` is missing, so the built-in renderer did the check. Shaded mode needs `resvg-py` and prints `not verified` without it |

Shaded mode prints the same idea: `orbs.svg: shaded, 24 gray bands, 5 spheres, 243.0 KB, mismatch 0.21%`.

## How it works

```mermaid
flowchart LR
    A["PNG · JPG · WebP"] --> B["Find the background<br/>corners, then border"]
    B --> C["Read the palette<br/>from flat interiors"]
    C --> D["Upscale and snap<br/>every pixel to a color"]
    D --> E["Split into shapes,<br/>stack and complete them"]
    E --> F["Trace each layer<br/>with Potrace"]
    F --> G["Render back<br/>and compare"]
    G --> H["SVG + preview<br/>+ layer map"]
    H -.->|"your AI writes<br/>plan.json"| I["Objects and groups"]
    I -.-> E
    style A fill:#14142B,color:#fff,stroke:#14142B
    style H fill:#FF6B4A,color:#fff,stroke:#FF6B4A
    style I fill:#3B5BFD,color:#fff,stroke:#3B5BFD
```

A few details that make the difference:

- **Edge pixels are blends.** A pixel halfway between black and yellow is assigned to whichever end it is closer to, so no thin sliver of a third color appears between two shapes.
- **Thin details are rescued.** A 1 px line never has a flat interior, so it would be missed. Colors that cannot be explained as a blend of two known colors are added back.
- **JPEG noise is ignored, near-whites are not.** Lossy inputs merge colors generously. Clean inputs use a finer setting, so an off-white cloud, an off-white rocket, and a white page stay three different things.
- **Layers stack like a designer draws.** A shape that sits inside another's outline goes on top: eyes on a face, a window on a rocket. The shape underneath is completed under it, and each layer reaches a little under its neighbors, so no seams show.
- **Specks do not become layers.** Bits too small to trace join the nearest shape instead of leaving empty layers behind.
- **The background is what touches the edge.** White teeth inside a smiley on a white JPG stay as a shape. The white page around it goes.
- **The plan uses the same layers as the map.** The second run splits the image exactly as the first did, so `l7` in the plan is the `l7` the AI saw.

## Benchmarks

96 icons from 12 open icon packs, each saved four ways, for 384 inputs. The converter was tuned on a separate set of icons, then checked on these. A pass means under 0.5% of pixels visibly wrong against the original vector.

| Input | rasterless | VTracer (default) |
|---|:---:|:---:|
| PNG, 512 px | **100%** | 90.6% |
| JPG on white | **99.0%** | 96.9% |
| WebP, 128 px | **83.3%** | 0% |
| PNG, 48 px | **62.5%** | 0% |
| Average file size | **9.8 KB** | 31.0 KB |

Small inputs lose details the pixels no longer carry. For the best result, feed it 256 px or more.

This table was measured with 0.1, which wrote one path per color. With the object layers of 0.2, every sample still passes the mismatch check, and most files got smaller: the samples in this repo shrank by more than half in total. How well the layers match a designer's is measured separately, in [How good are the layers?](#how-good-are-the-layers)

## FAQ

<details>
<summary><b>Will a one-color icon follow my CSS color?</b></summary>

Yes. A dark single-color icon is written with `fill="currentColor"`, so `color: red` recolors it. Duotone icons keep their lighter layer's opacity. Use `--design` if you want hard-coded hex colors instead.
</details>

<details>
<summary><b>How are the objects found and named?</b></summary>

In two passes. The script splits each color into its separate shapes, decides which sits on top by checking which one lies inside the other's outline, fills in the parts each shape hides, and draws a numbered map. Your AI reads the map next to your image and writes a plan: which layers form each object, what to call it, and which group it belongs in. The script converts again with that plan. Use `--by-color` for one path per color instead.
</details>

<details>
<summary><b>Why did my AI write the SVG itself instead of using rasterless?</b></summary>

Chat AIs can write SVG code, and with a vague prompt they sometimes do. That SVG is drawn from memory, so it never matches your image exactly. Name the skill in the prompt ("make this an svg using rasterless") and it will trace the real image and check the result.
</details>

<details>
<summary><b>Does it work on images an AI generated?</b></summary>

Yes, that is a main use. Ask your image tool for a flat style (solid colors, no gradients, no texture) and a transparent or plain background, and give rasterless the largest size you have. AI images often carry faint noise and two near-identical shades of one color. Usually they merge. When they do not, the extra shade becomes a layer of specks along the edges: the SVG still matches the image, but the file is bigger and the layer list has a stray entry. Cleaning those up on its own is a known gap.
</details>

<details>
<summary><b>Can I edit the plan myself?</b></summary>

Yes. Run once with `--preview`, open the layer map, write `plan.json` as described in [the plan file](#the-plan-file), and run again with `--objects plan.json`. Or tell your AI what to change ("put the wheels in their own group") and it edits the plan for you.
</details>

<details>
<summary><b>Can I use the output in React?</b></summary>

Import it with SVGR or use it as an `<img src>`. If you paste the markup into JSX by hand, rename `fill-rule` to `fillRule`.
</details>

<details>
<summary><b>What about gradients?</b></summary>

Color icons with gradients are approximated with flat bands, and the converter warns you when it happens. For well-known brand logos, grab the official SVG from the brand's press page instead. Grayscale shaded art has its own mode, shown above.
</details>

<details>
<summary><b>Which images does it not handle well?</b></summary>

It is built for flat art: solid fills and crisp edges. These come out poorly, and it tells you so:

- **Photos and camera shots.** Millions of colors and soft edges have no clean vector form. You would get flat blotches and a file bigger than the photo.
- **Color illustrations with gradients, lighting, or texture.** Smooth color shading becomes flat bands, and the converter prints a warning. Shaded mode exists only for grayscale art.
- **Tiny, detailed icons.** Below about 64 px, thin lines and small features are no longer in the pixels, so they cannot be traced back. Feed it 256 px or larger.
- **Screenshots and images of text.** Text is traced as shapes, so the result is not editable or searchable text.
- **White parts touching the edge of a white JPG.** They are indistinguishable from the background. A transparent PNG or `--keep-bg` fixes it.

And two layer cases that still fall short of a designer's file:

- **Thick-outlined sticker art.** The SVG matches the image, but the outline comes back as its own object, where a designer would give each shape its own stroke.
- **Shapes stacked deep behind others,** such as rings of overlapping petals. The visible part of each is exact. The hidden part is filled in only near the edges.
</details>

<details>
<summary><b>Is anything sent anywhere?</b></summary>

No. The scripts run locally or in your AI's own sandbox. There are no network calls besides installing Python packages. See [PRIVACY.md](PRIVACY.md).
</details>

## Issues and ideas

An icon came out wrong? [Open an issue](https://github.com/dheerajponnaganti/rasterless/issues/new) and attach the input image, the `--preview` image, and the layer map. Ideas and pull requests are welcome too. Changes to the converter are judged on the frozen test set in [`tests/layers/`](tests/layers) across all four input formats, never on one image.

## Credits

- Tracing by [Potrace](https://potrace.sourceforge.net/) by Peter Selinger, through the pure-Python port [potracer](https://github.com/tatarize/potrace) by Tatarize, bundled under GPL-2.0-or-later.
- Layer test icons in [`tests/layers/`](tests/layers): 186 icons from 25 open sets, including Twemoji, Fluent Emoji, Noto Emoji, OpenMoji, Streamline, Material Design Icons, Lucide, Tabler, Bootstrap Icons, IconPark, Devicon, and Simple Icons, under their own licenses (CC0, CC BY, CC BY-SA, MIT, ISC, Apache 2.0). Each set and license is listed in [`tests/layers/README.md`](tests/layers/README.md).
- Sample icons, converted from PNG renders: [Fluent Emoji](https://github.com/microsoft/fluentui-emoji) by Microsoft (MIT), [Twemoji](https://github.com/jdecked/twemoji) by Twitter (CC BY 4.0), [Phosphor](https://phosphoricons.com/) (MIT), and [Lucide](https://lucide.dev/) (ISC). The rocket was generated with ChatGPT. The shaded orb illustration was made for this README.

## License

MIT for this project's code. The bundled Potrace port in [`skills/rasterless/scripts/vendor/potrace/`](skills/rasterless/scripts/vendor/potrace) keeps its own GPL-2.0-or-later license. See [LICENSE](LICENSE).

<p align="center"><sub>Made by <a href="https://github.com/dheerajponnaganti">Dheeraj Ponnaganti</a></sub></p>
