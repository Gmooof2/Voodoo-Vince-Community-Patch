# Voodoo Vince controller patch

Lets Voodoo Vince Remastered use any controller SDL3 recognises (DualShock 4, DualSense,
Switch Pro, Joy-Cons, 8BitDo, most generic USB/Bluetooth pads), not just Xbox controllers.

## How it works

`Vince.exe` reads controllers only through `XINPUT9_1_0.dll` (`XInputGetState` / `XInputSetState`).
This folder builds a replacement `xinput9_1_0.dll` that the game loads from its own folder.
It reads the controllers through SDL3 and converts them to the Xbox layout, including rumble.
If `SDL3.dll` is missing or fails, it forwards to Windows' own XInput.

## Install

Copy these files from `dist\` next to `Vince.exe`:

- `xinput9_1_0.dll`
- `SDL3.dll` (official SDL 3.4.20 release, zlib license, see `SDL3-LICENSE.txt`)
- `vince_controller.ini` (optional)

Turn off Steam Input for the game, or you may get doubled input.

To uninstall, delete `xinput9_1_0.dll` and `SDL3.dll` from the game folder.

## Options (`vince_controller.ini`)

| Key | Values | Meaning |
|---|---|---|
| `ButtonLayout` | `position` / `label` | Map face buttons by location (Xbox style) or by printed letter (Nintendo) |
| `SwapFaceButtons` | `0` / `1` | Also swap A<->B and X<->Y |
| `Rumble` | `0` / `1` | Enable vibration |
| `Log` | `0` / `1` | Write `vince_controller.log` (connects, disconnects, errors) |

Unusual controllers that SDL doesn't recognise: put a community `gamecontrollerdb.txt`
next to the DLL and it is loaded automatically.

## Build

```
powershell -File build.ps1
```

Needs 32-bit MinGW gcc (the game is 32-bit). SDL3 is loaded at runtime, so only `SDL3.dll` is needed.
`dist\test_harness.exe` loads the DLL and prints the state of all four player slots.
