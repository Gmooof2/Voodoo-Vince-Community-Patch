# Third-party notices

The Voodoo Vince Community Patch is MIT-licensed, see [LICENSE](LICENSE), except the PlayStation button symbols
(Sony's art) and the game's own files (see the last sections). It is built from the parts below.
The full licence texts ship in the `licences` folder of the release zip.

## VinceFix

Frame pacing, CPU thread, high DPI and audio device fixes, built into `X3DAudio1_7.dll`.
Copyright (c) 2026 VinceFix contributors. MIT License: `licences/VinceFix-LICENSE`, VinceFix's own licence file as it
was first released; its holder line is the name VinceFix was first released under.

## VinceAudio

Stereo, device-loss, jingle and master volume fixes, built into `Vince.exe` and `X3DAudio1_7.dll`.
Copyright (c) 2026 Gmooof2. MIT License: `licences/Xaudio2-rework-LICENSE`.

## VinceWaterFix

Water, puddle and heat shimmer rendering, `d3d11.dll`.
Copyright (c) 2026 Gmooof2. MIT License, the patch's [LICENSE](LICENSE). Its notices file,
`licences/VinceWaterFix.NOTICES.txt`, carries the licence of the code it includes (MinHook and the Hacker Disassembler
Engine, below).

## VinceSteam

Heat shimmer over vents and torches, the Propeller Room lantern and the Main Street pipe haze, built into
`X3DAudio1_7.dll`.
Copyright (c) 2026 Gmooof2. MIT License, the patch's [LICENSE](LICENSE).

## MinHook

Used by `d3d11.dll` (VinceWaterFix).
MinHook - The Minimalistic API Hooking Library for x64/x86, Copyright (C) 2009-2017 Tsuda Kageyu.
Hacker Disassembler Engine 32 C and 64 C, Copyright (c) 2008-2009, Vyacheslav Patkov.
Both under the 2-clause BSD licence: `licences/VinceWaterFix.NOTICES.txt` (MinHook's own licence file).

## Vince retexture (VinceSkinTexture)

Updated Vince texture and normal map (the optional `retexture` part).
By **[Chameleon2606](https://www.nexusmods.com/voodoovinceremastered/mods/7)**. Included with his permission (2026-10-30).
Copyright (c) 2026 Chameleon2606. MIT License, the patch's [LICENSE](LICENSE).

## Janice cutscene pupil fix (VinceJanicePupilFix)

Vince's eye animation in the Janice cutscene.
By **Chameleon2606**. Included with his permission (2026-10-30).
Copyright (c) 2026 Chameleon2606. MIT License, the patch's [LICENSE](LICENSE).

## Ultrawide fix (ultrawide.zip)

Ultrawide support and the particle shape (point-sprite) fix, built into `Vince.exe`.
By **Chameleon2606**. Included with his permission (2026-10-31).
Copyright (c) 2026 Chameleon2606. MIT License, the patch's [LICENSE](LICENSE).

## Live aspect fix (liveaspect_patch.py)

Cameras follow a resolution, display mode or window size change at once, built into `Vince.exe`.
By **Chameleon2606**. Included with his permission (2026-11-03).
Copyright (c) 2026 Chameleon2606. MIT License, the patch's [LICENSE](LICENSE).

## Full-screen fill fix (fullscreenfill_patch.py)

Full-screen fades and the pause dims cover the whole screen on ultrawide, built into `Vince.exe`.
By **Chameleon2606**. Included with his permission (2026-11-03).
Copyright (c) 2026 Chameleon2606. MIT License, the patch's [LICENSE](LICENSE).

## Level camera field of view fix (levelcamfov_patch.py)

Cameras placed in levels keep the Xbox's vertical framing outside letterboxed shots, built into `Vince.exe`.
By **Chameleon2606**. Included with his permission (2026-11-03).
Copyright (c) 2026 Chameleon2606. MIT License, the patch's [LICENSE](LICENSE).

## Bumper car shadow fix (bumpercarshadow_patch.py)

Hides Vince's drop shadow while he rides a bumper car, built into `Vince.exe`.
By **Chameleon2606**. Included with his permission (2026-11-03).
Copyright (c) 2026 Chameleon2606. MIT License, the patch's [LICENSE](LICENSE).

## Spooky model depth fix (spookydepth_patch.py)

Evil Vince is no longer cut off by the floor when he lies defeated, built into `Vince.exe`.
By **Chameleon2606**. Included with his permission (2026-11-03).
Copyright (c) 2026 Chameleon2606. MIT License, the patch's [LICENSE](LICENSE).

## Cutscene near plane fix (cutscenenear_patch.py)

Vince's pupils no longer flicker through his eyes in far cutscene shots, and the near plane is back to the stock value
in play, built into `Vince.exe`.
By **Chameleon2606**. Included with his permission (2026-11-03).
Copyright (c) 2026 Chameleon2606. MIT License, the patch's [LICENSE](LICENSE).

## Resolution option (vince_resolution_patch.py)

A Resolution row in the video menu, and exclusive Fullscreen at the chosen size, built into `Vince.exe`.
By **Chameleon2606**. Included with his permission (2026-11-03).
Copyright (c) 2026 Chameleon2606. MIT License, the patch's [LICENSE](LICENSE).

## Crawdad Jimmy's RC controller (crawdadcontroller_patch.py)

Restores the cut RC controller in Crawdad Jimmy's hand after the fanboat race, built into `Vince.exe` and the
Crawdad Jimmy's level data.
By **Chameleon2606**. Included with his permission (2026-11-04).
Copyright (c) 2026 Chameleon2606. MIT License, the patch's [LICENSE](LICENSE).

## Controller patch (optional controller)

`xinput9_1_0.dll`: PlayStation, Nintendo and other controllers that SDL3 recognises work as an Xbox controller in the
game without Steam Input; with Steam Input on, Steam handles that controller as before. Every connected controller
drives Vince at the same time. Built from his source with our changes.
By **Chameleon2606**. Included with his permission (2026-11-25).
Copyright (c) 2026 Chameleon2606. MIT License, the patch's [LICENSE](LICENSE). Our changes: the same licence.

## PlayStation button pictures (optional controller)

`vincedata/media/ps/` (hints, main_white, menus, pausecounters): the game's button sheets with PlayStation button
pictures, shown when the controller in use is a PlayStation one, with Steam Input on or off.
Sheets prepared by **Chameleon2606**. Included with his permission (2026-11-25).
The PlayStation button symbols are Sony's art, shipped as they are. They are not under the patch's MIT licence.

## SDL3 3.4.20 (optional controller)

`SDL3.dll`, built from the official SDL 3.4.20 source release, unchanged. Simple DirectMedia Layer,
Copyright (C) 1997-2026 Sam Lantinga. zlib licence: `licences/SDL3-LICENSE.txt`.

## Pause when unfocused (focuspause)

The Interface page's Pause when unfocused row switches the original game's pause on focus loss, built into
`Vince.exe` (our own code). The focus-loss site was found by **Chameleon2606**, credited with his permission
(2026-11-11).

## Mausoleum ground haze (optional mausoleumfog)

A low ground haze in Gwistlethorpe Mausoleum and smoother training-sign fades, built into `Vince.exe` and the game data.
Copyright (c) 2026 Gmooof2. MIT License, the patch's [LICENSE](LICENSE).

## The game

Voodoo Vince Remastered and its files belong to their owners. This patch is applied to your own copy of the game and
keeps your originals so they can be put back. Not affiliated with the game's developer or publisher.

A few small values in the patch were read from the original Xbox prototype of the game: the Bump-Off floor gates' bone
runs (`VinceGateAnimFix/gate_anim_fix.py`, `BONE_RUNS`), the Janice cutscene pupil curves
(`VinceJanicePupilFix/pupil_curves.json`), the Inside Kosmobot loop levels (`Noise overload/kosmobot.py`) and the
Zombie Guidance Counselor's ball look (`protoball`). They belong with the game to its owners.
