# Cut-out video effects

An agent skill that adds cut-out effects to vertical talking-head videos, and tells you which sound goes on each one.

<img src="assets/demo.gif" width="300" alt="A drawn speaker drops while a card flies in front, cards push sideways, the speaker rises in front, logos pop in and collapse into a product logo">

You give it a video of someone talking and a few pictures. It cuts the speaker out with a white outline, moves the graphics in front of and behind them, and writes a list of sound cues with times and volumes.

| Effect | What happens |
|---|---|
| Drop | The speaker falls out of frame as a card flies up in front |
| Rise | The speaker comes back up in front of the fading graphic |
| Push | One screen slides the other out |
| Pop | Logos grow in one after another |
| Reveal | Logos collapse into a product logo, then fly back out around it |

## Install

**Claude Code**

```bash
claude plugin marketplace add Marr554/cutout-video-effects
claude plugin install cutout-video-effects@cutout-video-effects
```

**Other agents:** copy `skills/cutout-video-effects` into your agent's skills folder.

You also need:

- [uv](https://docs.astral.sh/uv/), which installs the Python packages by itself
- [ffmpeg](https://ffmpeg.org/download.html)
- For automatic masks: macOS with the Xcode command line tools (`xcode-select --install`). On Windows and Linux, bring your own masks from any background remover.

## Use

Ask your agent, for example:

> Add cut-out effects to take.mov. When I mention the post, show post.png. When I list the tools, pop in their logos.

Or run it yourself with a [scene list](skills/cutout-video-effects/SKILL.md#scene-list):

```bash
uv run skills/cutout-video-effects/scripts/cutout_fx.py scenes.json out.mp4
```

You get:

- `out.mp4`: the picture, 1080x1920, without sound
- `out-cues.csv`: which sound to place at which second, and how loud
- `out-work/`: cached frames and masks, safe to delete

To try it without filming anything, make the demo above:

```bash
cd examples
uv run make_demo.py demo
uv run ../skills/cutout-video-effects/scripts/cutout_fx.py demo/scenes.json demo/out.mp4
```

## Good to know

- Everything runs on your computer. Nothing is uploaded.
- The masks keep people, not objects, so something in your hand may disappear.
- Captions, voice and sounds are added afterwards in your editor.
- No sound files are included. The names refer to the library in Instagram's Edits app; the skill describes each sound so you can find a match elsewhere.

## License

[MIT](LICENSE)
