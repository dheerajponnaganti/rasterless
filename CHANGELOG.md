# Changelog

## 0.1.1

Fixes:
- `--colors N` on a JPG or other opaque image no longer counts the background as one of the N colors. `--colors 1` on a mono JPG used to return the background.
- A file that cannot be read no longer stops a batch. It is reported as failed, the rest are converted, and the run exits with code 1.
- Inputs with the same name in one batch (`logo.png` and `logo.jpg`) no longer overwrite each other. The second becomes `logo-jpg.svg`.
- Empty images (fully transparent, or one solid color) are skipped with a message instead of crashing or producing a filled square.
- App icons with rounded transparent corners are detected as transparent. With `--keep-bg`, the corners used to turn black.
- Photos with an EXIF rotation tag are turned upright before tracing.
- Shaded mode traces inputs above 2048 px at their own size, which makes them several times faster and uses far less memory.
- Shaded SVGs use ids prefixed with the file name, so several of them can be inlined in one HTML page.

Added:
- A folder works as an input: `rasterless.py icons/ -o svg/`.
- `tests/check_samples.py`, a regression check over the samples.

## 0.1.0

First release.
