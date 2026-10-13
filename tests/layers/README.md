# Layer test

`check_layers.py` renders designer-made SVGs to images, converts them back with rasterless, and compares our layers with the designer's shapes.

```bash
uv run tests/layers/check_layers.py                                   # the test set, 512 px PNG
uv run tests/layers/check_layers.py tests/layers/test --size 128 --format webp
uv run tests/layers/check_layers.py tests/layers/dev --format jpg -v  # dev set, one row per icon
uv run tests/layers/check_layers.py --oracle                          # with a flawless plan
uv run tests/layers/check_layers.py --plans my-plans/                 # with plans an agent wrote
uv run tests/layers/check_layers.py --by-color                        # one path per color, as in 0.1
```

Inputs: `png` (default), `jpg` (quality 85 on white), `webp` (lossy, quality 80), at `--size` px. The run fails if any mismatch reaches 0.5%.

Three ways to make the layers:
- **No flag**: the layers the script finds on its own, with no plan.
- **`--oracle`**: the plan step done perfectly. The plan is built from the designer's own shapes, listing the map layers each shape covers, plus a point where one layer holds two shapes. It shows the ceiling of the plan step.
- **`--plans DIR`**: plans a real agent wrote, as `DIR/NAME.json`, from the numbered layer map of a first run at the same size and format. Only icons with a plan are scored.

## Scores

| Score | What it measures |
|---|---|
| matched | Designer shapes whose visible area matches one of our layers (IoU 0.8 or more) |
| pixel-visible | The same, leaving out shapes that touch a same-colored designer shape. Their boundary is not in the pixels, so only the AI step can find it |
| over-split | Designer shapes cut into 2 or more of our layers |
| under-split | Designer shapes swallowed by a bigger layer of ours |
| hidden parts | Mean IoU of whole shapes, hidden parts included, for matched pairs |
| z-order | Matched pairs that overlap and are stacked in the designer's order |
| exact shapes | Designer circles, ellipses, and rects that came back as the same element |
| points | Our coordinates against the designer's (lower is simpler) |

## Two sets, two jobs

- `dev/` (46 icons) is for development. Look at these icons as much as you like.
- `test/` (140 icons) is the judge. It holds 10 random icons (seed 2610) from each of 14 icon families that have no icon in `dev/`, so no style is shared. Never tune against it, and never look at single icons in it to design a rule. A change to rasterless stays only if no score on `test/` gets worse across all four inputs: 512 px PNG, 128 px PNG, JPG, and 128 px WebP.

## Sources

The SVGs are rebuilt from [Iconify](https://iconify.design) icon data with a plain `viewBox`, or, for the Twemoji and Fluent files in `dev/`, taken as the projects publish them. File names are `SET--ICON.svg` (older `dev/` files use short names). Each file keeps its own license; the MIT license of rasterless does not cover them.

`test/`:

| Set | Source | License |
|---|---|---|
| `streamline-emojis` | [Streamline Emojis](https://github.com/webalys-hq/streamline-vectors) by Streamline | CC BY 4.0 |
| `streamline-color` | [Streamline Color](https://github.com/webalys-hq/streamline-vectors) by Streamline | CC BY 4.0 |
| `openmoji` | [OpenMoji](https://github.com/hfg-gmuend/openmoji) | CC BY-SA 4.0 |
| `vscode-icons` | [VSCode Icons](https://github.com/vscode-icons/vscode-icons) by Roberto Huertas | MIT |
| `devicon` | [Devicon](https://github.com/devicons/devicon) by konpa | MIT |
| `token-branded` | [Web3 Icons Branded](https://github.com/0xa3k5/web3icons) by 0xa3k5 | MIT |
| `catppuccin` | [Catppuccin Icons](https://github.com/catppuccin/vscode-icons) by Catppuccin | MIT |
| `icon-park` | [IconPark](https://github.com/bytedance/IconPark) by ByteDance | Apache 2.0 |
| `lucide` | [Lucide](https://github.com/lucide-icons/lucide) by Lucide Contributors | ISC |
| `tabler` | [Tabler Icons](https://github.com/tabler/tabler-icons) by Paweł Kuna | MIT |
| `mdi` | [Material Design Icons](https://github.com/Templarian/MaterialDesign) by Pictogrammers | Apache 2.0 |
| `bi` | [Bootstrap Icons](https://github.com/twbs/icons) by The Bootstrap Authors | MIT |
| `simple-icons` | [Simple Icons](https://github.com/simple-icons/simple-icons) | CC0 1.0 |
| `unjs` | [UnJS Logos](https://github.com/unjs) by UnJS | Apache 2.0 |

`dev/`:

| Files | Source | License |
|---|---|---|
| `twemoji-*`, `twemoji--*` | [Twemoji](https://github.com/jdecked/twemoji) | CC BY 4.0 |
| `fluent-*`, `fluent-emoji-flat--*` | [Fluent Emoji](https://github.com/microsoft/fluentui-emoji) by Microsoft | MIT |
| `noto-*`, `noto--*`, `noto-v1--*` | [Noto Emoji](https://github.com/googlefonts/noto-emoji) by Google | Apache 2.0 |
| `flat-color-*`, `flat-color-icons--*` | [Flat Color Icons](https://github.com/icons8/flat-color-icons) by Icons8 | MIT |
| `emojione-rocket`, `emojione--*` | [Emoji One (Colored)](https://github.com/EmojiTwo/emojitwo) | CC BY 4.0 |
| `emojione-v1--*` | [Emoji One (v1)](https://github.com/joypixels/emojione-legacy) | CC BY-SA 4.0 |
| `fxemoji-*`, `fxemoji--*` | [Firefox OS Emoji](https://github.com/mozilla/fxemoji) by Mozilla | Apache 2.0 |
| `logos-slack` | [SVG Logos](https://github.com/gilbarbara/logos) by Gil Barbara | CC0 |
| `cryptocurrency-color--*` | [Cryptocurrency Icons](https://github.com/atomiclabs/cryptocurrency-icons) by Christopher Downer | CC0 1.0 |
| `material-icon-theme--*` | [Material Icon Theme](https://github.com/material-extensions/vscode-material-icon-theme) | MIT |
| `skill-icons--*` | [Skill Icons](https://github.com/tandpfun/skill-icons) by tandpfun | MIT |

## Results

`test/`, 140 icons, 665 designer shapes. Share of designer shapes matched, then z-order:

| Input | `--by-color` | Layers | `--oracle` |
|---|:---:|:---:|:---:|
| PNG, 512 px | 38%, 79% | 48%, 57% | 75%, 100% |
| PNG, 128 px | 34%, 78% | 46%, 60% | 71%, 100% |
| JPG, 512 px | 35%, 78% | 46%, 60% | 72%, 100% |
| WebP, 128 px | 29%, 71% | 36%, 62% | 57%, 100% |

On 14 of these icons (one or two per set), plans written by a real agent from the layer map (`--plans`) matched 48% with 87% z-order, against 45% and 55% without a plan and 68% and 100% with `--oracle`.

171 of the 665 shapes share a boundary with a same-colored shape, so only the plan can find them. One icon fails at about 15% mismatch in every mode and input, from a tracing bug that predates layers. With layers, two more reach 0.5% as a 128 px WebP.
