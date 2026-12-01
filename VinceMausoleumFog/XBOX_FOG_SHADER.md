# Xbox prototype FogZone shader, reverse engineered

Source: `Xbox - Voodoo Vince preview/default.xbe` with its `default.pdb`. Shaders are compiled into the XBE:
`vertexShaderInfo` (0x1FFC18, 12-byte entries `{name*, dword offset, dword count}`) points into
`vertexShaderData` (0x200248); `fogzone` is at offset 282, 53 dwords. `pixelShaderInfo` (0x1FFFD8) points
into `pixelShaderData` (0x215398); `fogzone` is at offset 240, 60 dwords (a `D3DPIXELSHADERDEF`).
Loaded by `FogZone::InitShaders` (0xCD199); driven by `FogZone::Render` (0xCCB50).

Confidence: **decoded** = read straight from the microcode/registers; **inferred** = from how the pieces fit.

## Inputs set by `FogZone::Render` (decoded)

| Register | Value |
|---|---|
| c96–c99 | world × view × projection (`SetVertexShaderConstant4` at 0x60) |
| c100 | `x = depthScale / visDist`, `y = (1 / renderer[0x74]) / visDist`, `z, w` = area-fog parameters from `RootNode::GetFogShaderParameters` |
| c101 | zone color (`Color`, FogZone +0x108) |
| c102 | `(sin a, −sin a, cos a, noisescale)`, `a = noisespeed × game time` |
| t0 | the depth/stencil surface itself, re-typed as a texture (D24S8 only; other formats skip the fog) |
| t2 | 256×1 ramp, texel *i* = *i* (TextureManager +0x60) |
| t3 | 8×8×8 volume of `BeepLib::Random` bytes (TextureManager +0x68) |

`visDist = smallest box dimension / Density` (constructor 0xCD786; the remaster computes the same at +0x480).

## Vertex shader (decoded, 13 instructions)

```
r12  = c99 + c96*v0.x + c97*v0.y + c98*v0.z          // clip-space position (r12 is oPos)
oT3.xyz = v0.xyz * c102.w + c102.xyz                  // noise coords: box-space pos * noisescale + drifting offset
oT1.x = c100.x                                       // weight for the sampled scene depth
oT1.z = -r12.w * c100.y                              // this fragment's own depth, pre-divided by visDist
oT0.xy = screenXY(r12) * r12.w ; oT0.w = r12.w        // projective lookup at this pixel in the depth buffer
oD0  = c101                                          // zone color
oFog = r12.w * c100.z - c100.w                       // the level's normal distance fog
oPos = viewport(r12)                                 // c58 scale, c59 offset (standard Xbox footer)
```

## Pixel shader (decoded)

Texture stages (`PSTextureModes` 1, 0x11, 9, 1; dot mapping HILO_1 on stage 1):

```
t0 = tex2Dproj(depthBuffer, oT0)                  // scene depth at this pixel, read as HILO (16 high bits, 16 low bits)
t1 = dot(oT1.xyz, (t0.hi, t0.lo, 1))              // = sceneDepth * c100.x - fragDepth * c100.y
                                                   // = (sceneDepth - fragDepth) / visDist
t2 = ramp[t1]   (DOT_ST, t = 0)                   // identity ramp: clamps the thickness to 0..1
t3 = noise(oT3)                                    // random value 0..1 (sampled as 2D from the volume)
```

Combiners (2 stages, c0 = 0x80000000):

```
r1 = t2 * 0.5
r0 = r1 * (2*t3 - 1) + t2            // = t2 * (0.5 + t3)
final.rgb = lerp(fog.a: v0.rgb -> fog.rgb)   // zone color under the level's distance fog
final.a   = r0                        // r0.b in the final combiner's G slot
```

Blend: `SRC_ALPHA, [FogZone+0x118]` (default 0x303 `ONE_MINUS_SRC_ALPHA`; `SetDestAlphaBlend` changes it).

## Render passes (decoded; the depth write in pass 1 is inferred)

1. Cull front faces (`ReverseCullMode`), color writes off, stencil ALWAYS → REPLACE 0xFF on pass and z-fail.
   Draw the box: the back faces mark every pixel the box covers. Depth writes are not turned off here, but are
   explicitly turned off for pass 2, so the box's far side lands in the depth buffer wherever it is nearer than the
   scenery (inferred). Fog zones are drawn depth-sorted with translucent objects, so nothing behind is drawn later.
2. Normal culling, depth writes off, stencil EQUAL 0xFF then ZERO, the fogzone shaders, alpha blend. Draw the
   front faces. If the camera is inside the box (`FogZone::IsPointInside`) draw a full-screen quad at the near
   plane instead. Then reset stencil and texture state.

## Whole effect, as HLSL

```hlsl
// per pixel, inside the box's screen footprint
float sceneDepth = LinearDepth(depthBuffer[pixel]);         // after pass 1: min(scenery, box far side)
float fogDepth   = sceneDepth - fragmentDepth;             // fragmentDepth = box near side (0 if camera inside)
float amount     = saturate(fogDepth * Density / minDim);  // the 0..255 ramp
amount          *= 0.5 + Noise3D(boxPos * noisescale + float3(sin(a), -sin(a), cos(a)));
float3 color     = ApplyAreaFog(zoneColor);
return float4(color, amount);                              // SRC_ALPHA / INV_SRC_ALPHA
```

## Against the remaster's `FogZonePS`

| | Xbox prototype | Remaster 1.14.2.0 |
|---|---|---|
| Thickness | scene depth clipped at the box's far side (back-face pass) | scene depth, not clipped: fog builds past the box |
| Strength | `× Density / smallest dimension`, capped at 1 | same scale (`thickness × density`), capped only by the render target |
| Noise | `× (0.5 + noise)`, drifting with `noisespeed`/`noisescale` | none (values parsed, unused) |
| Camera inside | full-screen quad | not checked |

No level sets `noisespeed`/`noisescale`, so in practice the Xbox look differs from the remaster in one way:
**fog stops at the box's far side.** A deep box fills like a tank of fog instead of painting a wall over
everything behind it.

## Open points

- That pass 1 writes depth is inferred from pass 2 turning depth writes off; not confirmed on hardware or xemu.
- Stage 3 is set up as a 2D lookup on a 3D texture; whether it used one slice or the volume is unconfirmed.
- The exact meaning of `renderer[0x74]` and `[g_swamp+0x40]+0xB0` (the depth-to-distance scale) was not traced;
  they only convert units.
