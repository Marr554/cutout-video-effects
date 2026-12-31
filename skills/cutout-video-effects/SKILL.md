---
name: cutout-video-effects
description: "Cut-out effects and matching sound cues for vertical talking-head videos: the speaker cut out with a white outline, cards flying in front, the speaker rising in front of a graphic, sideways pushes, logo pops and a product reveal. Use when adding a cut-out, a transition or sound effects to a Reel, TikTok or Short."
---

# Cut-out video effects

A mask cuts the speaker out of the room, so graphics can pass in front of and behind the cut-out. From back to front:

1. Black background
2. Graphic that is leaving, small cards and logos
3. Speaker, cut out with a white outline
4. Large card that is arriving
5. Captions, on top and still

## Steps

1. **List the scenes**: what is on screen and for how long, following the voice. Start each scene on the first word of its sentence. Done when the lengths add up to the voice track and the user has approved the list.
2. **Render** with `scripts/cutout_fx.py`.
3. **Check the cut-out** on a sheet of frames from every speaker scene: hair, shoulders, hands, props. Done when no frame has a bite, a bump or a missing part.
4. **Check each transition** on a strip of every frame. Done when the face stays uncovered except by a large card, and nothing jumps.
5. **Add captions and the voice** in the user's editor or with ffmpeg.
6. **Place the sounds** from `<out>-cues.csv`, then the music. You cannot hear the mix, so say so and let the user judge it.

## Scene list

`uv run scripts/cutout_fx.py scenes.json out.mp4`, with the script path taken from this skill's folder. Output is 1080x1920 at 30 frames a second, without sound.

```json
[
  {"show": "speaker", "take": "take.mov", "from": 2.4, "dur": 1.8},
  {"show": "card", "image": "post.png", "dur": 2.5},
  {"show": "card", "image": "list.png", "dur": 2},
  {"show": "speaker", "take": "take.mov", "from": 9.1, "dur": 3, "new_point": true},
  {"show": "logos", "images": ["a.png", "b.png", "c.png"], "dur": 2},
  {"show": "speaker", "take": "take.mov", "from": 14, "dur": 2},
  {"show": "reveal", "images": ["a.png", "b.png", "c.png"], "logo": "product.png", "at": 1.2, "dur": 3}
]
```

| Scene | Options |
|---|---|
| `speaker` | `from`: seconds into the take. `new_point`: adds a whoosh. `scale`, `face`, `to`: put the point `face` of the frame at `to`, to keep the face the same size and place in every shot. `masks`: folder of ready-made masks |
| `card` | `width` (696), `y` of the top edge (532), `small`: fades in behind the speaker, with a pop sound |
| `logos` | 1 to 4 square pictures |
| `reveal` | `at`: second at which the logos collapse into `logo` |

Paths are relative to the scene list. When a graphic follows a speaker scene, let the take run 0.4 s past the end of that scene, because it keeps playing during the drop.

## Effects

The order of scenes picks the effect.

| Effect | From, to | Movement (`p` runs from 0 to 1) |
|---|---|---|
| **Drop** | speaker, graphic | Speaker falls 1500 px in 10 frames, `p^2.2`. A large card starts 2 frames later and flies up in front, landing in 8 frames |
| **Rise** | graphic, speaker | Speaker comes up 1500 px in 12 frames, `(1-p)^3`, while the graphic fades to black in 8 |
| **Push** | graphic, graphic | Both move left 900 px in 12 frames, `(1-cos(pi*p))/2` |
| **Pop** | logos appear | Each grows from 0 to slightly too big to full size in 6 frames, 2 frames apart |
| **Reveal** | inside its scene | Logos circle, collapse in 6 frames, the product logo pops with a ring, and the logos fly back out on lines |

Every moving layer is blurred along its movement by half the distance it covers in that frame. Use Reveal once per video. The numbers are constants at the top of the script.

## Masks

- On macOS, Apple's Vision framework makes them on the device (needs the Xcode command line tools).
- Elsewhere, export masks from any background remover: one PNG per frame at 30 frames a second, white speaker on black, `0001.png` being the frame at `from`, plus 10 extra frames for the drop.
- They keep people, not objects. A prop in the hand can vanish or flicker: show that shot uncut, or repair its masks.
- Use the raw take. Burned-in captions leave dents in the outline.
- Film with space around the hair and both shoulders in the frame. A shoulder outside the frame ends in a straight edge.

## Sounds

Names are from the sound library of Instagram's Edits app. In another library, look for the description. Volume is linear, under a voice at -14 LUFS.

| Movement | Edits sound | Description | Volume |
|---|---|---|---|
| Large card, push | Menu swipe | short, light swipe, 0.4 s | 0.20 (-14 dB) |
| Logos, small card | Popup (cute) | soft pop, 0.6 s | 0.16 (-16 dB) |
| Reveal | Whoosh (deep) | low whoosh, 0.6 s | 0.20 (-14 dB) |
| Rise into a new point | Whoosh (blow) | airy whoosh, 0.5 s | 0.14 (-17 dB) |
| Rise in the middle of a thought | none | | |

- Menu swipe and Popup start 0.1 s after their movement, so they land on the fast part. The reveal whoosh starts with the collapse. The whoosh for a new point starts 0.07 s early, in the pause.
- One sound at a time, each tied to something visible. About 15 in a minute suits a lively explainer; a quiet or personal video needs two or three.
- Music: volume around 0.12 (-18 dB), 0.5 s fade in, 1.5 s fade out. Check on a phone speaker that it is still audible.
