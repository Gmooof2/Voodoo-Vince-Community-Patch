# VinceMausoleumFog

A green ground haze over the whole of Gwistlethorpe Mausoleum (Crypt City), as in the demo videos: thickest at
the ground, fading out with height, broken into soft random patches. Steam 1.14.2.0 only.

## Why the stock fog boxes can't do it

`FogZone::Render` draws a box with vertex shader `BasicNoTexture` and pixel shader `FogZonePS` (the exe's own
`FogZoneVS` is never used). The fog is `(scenery depth − box front-face depth) × thickness × density`: it starts
at the box but never stops at its far side, so a tall box with distant scenery behind it turns into a solid
wall, and a flat slab shows a hard edge where its top face meets distant ground and walls. It is also flat:
no height falloff, no noise.

The Xbox prototype's shaders (reverse engineered in [XBOX_FOG_SHADER.md](XBOX_FOG_SHADER.md)) fogged only the
path through the box, clipped at its far side, with a noise texture.

## What this changes

**Vince.exe** ([patch_exe.py](patch_exe.py)): new compiled shaders in an appended `.vhaze` section.
Pixel-shader table entry 10 (`FogZone`) points at the new `FogZonePS`; vertex-shader entry 16 (`FogZone`, unused
by the stock game) points at the new `FogZoneVS` with `BasicNoTexture`'s input layout; and the fog draw's
shader select at 0x49F498 changes from vertex shader 2 to 16. The stencil pass keeps `BasicNoTexture`.
With the camera inside a fog box, `Render` draws a full-screen quad instead of the box, with the world,
view-projection and view matrices set to identity; the patch drops the view-matrix upload (0x49F714) so the
real view is still there.

Two more engine fixes: the fog pass draws every zone (stock draws only the first zone that holds the camera,
which hid the door and pit fog whenever the camera dipped into the haze), and haze zones always take the
full-screen path with no stencil or box-depth passes (stock limits the inside view to pixels where the box's
faces lie in front of the scenery, which cut the haze off at a hard line). Detours in `.vhaze`, keyed on a
negative Density. And the hovering training signs are hidden while faded out from afar: stock only sets their
alpha to 0, so the invisible quad still blocked the haze behind it.

- `FogZoneVS` ([shader/FogZoneVS.hlsl](shader/FogZoneVS.hlsl)) is `BasicNoTextureVS` (same outputs, same
  registers; on the full-screen path the identity view stock gave) plus the camera position and, on the
  full-screen path, each corner's view ray from `gViewMatrix` and `gMatProj`. The first in-game builds only
  replaced the unused `FogZoneVS` slot, so the haze inputs arrived as zeros and nothing drew.
- `FogZonePS` ([shader/FogZonePS.hlsl](shader/FogZonePS.hlsl)):
  - **stock mode** (every stock fog zone): the stock shader's code. Stock zones look exactly as before
    (pixel-identical to `BasicNoTextureVS` + stock `FogZonePS` in the render test).
  - **ground-haze mode**, chosen by a negative `Density`: the zone's `Color` holds a height band
    (x = bottom, y = top). The ray from the camera to the scenery is clipped to the band, then 24 steps
    along it add up a density that is highest at the bottom and falls to zero at the top (`(1 − h)²`), times
    two octaves of 3D value noise, and by distance (`kNearHaze` of full strength at the camera, rising
    from `kClearDist` to full strength at `kFullDist`, so it reads as thin nearby and dense far off, as in the demo). Haze = `1 − exp(−path × |Density| ÷ box height)` in the demo videos'
    green, with the level's distance fog applied. The box only decides which pixels run this, so it works
    with the camera outside (the box is drawn) and inside (the full-screen quad). An earlier build clipped
    to the box itself and drew nothing from inside.

**world.hot** ([build_fog.py](build_fog.py)): one new `[Fog]` box, `groundhaze`, over the level's object extent
(x 32.4–76.7, z −123.2 to −85.5, + 4 margin), y −5.6 to −3.0 (the floor is −4.4 to −5.3), `Density` =
−strength, `Color` = `−5.6 −3.0 0` (the band). The stock pit and door boxes are unchanged.

## Build

```
python -I build.py --stock "<game folder>" --out .run/demo
```

One step (`build_fog.py`, then `patch_exe.py`) with the `demo` preset: band −5.7 to −4.7, strength 4, training
signs fading from 1 to 4. `--stock` is the game folder, `<game folder>` (read only). For other values run the two
scripts yourself:

```
python -I build_fog.py  --stock "<game folder>" --out .run/x --top -4.6 --strength 2.5
python -I patch_exe.py  --stock "<game folder>" --out .run/x
```

`build_fog.py` options: `--bottom`, `--top`, `--strength`, `--margin`, `--first` (haze before the stock zones in
`[Fog]`; by default it goes last, as the engine expects of a zone on the full-screen path), and
`--sign-near`/`--sign-far` (training-sign fade distances written to `settings.tdf`; stock 1 / 2, default 1.5 / 4.5). Shader constants at the top of
`FogZonePS.hlsl`: `kNoiseFreq` (patch size), `kNoiseContrast` (patchiness), `kSteps`,
`kNearHaze`/`kClearDist`/`kFullDist` (distance ramp), `kHazeColor`, `kProtoGain`. `patch_exe.py --proto` (preset
`demo-proto`) builds the Xbox prototype's haze maths instead: even density at every height, a linear build-up
capped at 1 and no distance ramp, for a softer, longer fade. Needs fxc
(Windows SDK 10.0.26100) and `pefile`. Prebuilt in `.run/`: `haze-0.4`, `haze-0.8`, `haze-1.6`.

`patch_exe.py --debug` builds a diagnostic shader (prebuilt: `.run/debug-0.8`): haze-box pixels are never dropped
but drawn half transparent in green (brighter = more haze). `patch_exe.py --probe` (prebuilt:
`.run/probe-0.8`) instead paints them by their inputs: red = camera in the level area, green = camera inside
the box (full-screen path), blue = the band and the scenery overlap on this pixel.

## Install / remove

```
python -I install.py install --game "<game folder>" --build .run/haze-0.8
python -I install.py remove  --game "<game folder>"
```

Installs `Vince.exe`, the mausoleum `world.hot` and `vincedata/settings.tdf`. Each must be stock (sha256 `f7e08e9b…` / `ae8f3672…`) or one of
our builds with a stock backup present; the stock files are kept as `*.mausoleumfog-backup`. Rerun with another
build to switch; remove restores both.

## Test

```
clang -O1 -D_CRT_SECURE_NO_WARNINGS -o .run/harness.exe tests/harness.c -ld3d11 -luuid
python -I tests/render_test.py --stock "<game folder>"
```

Draws with the real compiled shaders on WARP (back faces culled, stock near plane 0.01): stock zones with the
stock and the new shaders, from outside and from inside the box (must match), and the haze from outside,
inside, and just above and just below the box top (must match). Images go to `.run/render/`.

## Not yet checked in game

- Noise is fixed in world space (no time is available to the shader), so the patches don't drift.
- The sunken centre (floor −8) lies below the box and gets haze only from above.
