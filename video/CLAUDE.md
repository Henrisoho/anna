# reelkit

Learns the editing style of reference reels and applies it to the user's own clips. Runs on CPU.
This folder is separate from the research project in the rest of the repo.

```
uv sync
uv run reelkit fetch <reel url> ...          # downloads to references/
uv run reelkit learn <style> [videos ...]    # references/ -> styles/<style>.json and contact sheets
uv run reelkit edit <style> [--music x.mp3]  # inbox/ -> output/edit.mp4 and output/edit.plan.json
uv run reelkit render output/edit.plan.json output/v2.mp4   # after changing the plan by hand
uv run pytest -n 3
```

## Workflow for an agent
1. Run `learn` with reels of one style only: name the files, or it reads all of `references/`.
2. Open the contact sheets in `output/sheets/<style>/`. Captions are not measured, so set `captions` in the
   style file from what you see (font, size and y as a share of the height, colour, words per caption, uppercase).
   Put anything else worth knowing in `notes`.
3. Run `edit`. Look at frames of the result, adjust the plan, and render again.

## How it edits
* With `--music`: a montage. Clips run in filming order (camera metadata, then a date in the file name), each used at
  least once. Cuts land on beats and half beats, with shot lengths following the references. The song starts shortly
  before its drop unless `--music-start` is given. Clip audio is dropped.
* The strongest moment of each clip is chosen by sharpness, exposure and movement. This knows nothing about content,
  so look at the clips and correct `start` in the plan where a better moment exists.
* For a finished edit, choose the shots by hand: look at every clip, then use `plan_shots` in `reelkit/plan.py` with
  `find_accents`. It cuts on real drum hits, which matters for syncopated songs where a beat grid misses the kicks.
* Framing: `x` and `y` per segment in the plan (0 to 1, 0.5 is centre) move the crop. Set them so the subject is in frame.
* `look: "handicam"` runs every shot through `reelkit/camcorder.py`, a model of the Canon HF R200 family working on linear light. Compare changes against real HF R20 clips (Internet Archive, "8th Orphan Film Symposium"), not by eye alone.
* `--size 9:16` or `4:5` overrides the style's size.
* Without music, and with speech in the clips: pauses are removed and cuts only fall between words, with captions.
* Colour is matched to the reference with a LUT. `colour_strength` sets how strongly (0 turns it off).

## Limits
* Cuts are always hard cuts. Transitions, overlays and animated captions are neither detected nor reproduced.
* The crop does not follow a moving subject within a shot.
* Instagram may ask for a login or limit downloads. Files can also be put in `references/` by hand,
  or pass `--cookies cookies.txt`. Never commit that file.
* Only commit code and style files. Videos in `references/`, `inbox/` and `output/` are ignored by git.
