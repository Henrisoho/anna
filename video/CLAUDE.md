# reelkit

Learns the editing style of reference reels and applies it to the user's own clips. Runs on CPU.
This folder is separate from the research project in the rest of the repo.

```
uv sync
uv run reelkit fetch <reel url> ...          # downloads to references/
uv run reelkit learn <style>                 # references/ -> styles/<style>.json and contact sheets
uv run reelkit edit <style> [--music x.mp3]  # inbox/ -> output/edit.mp4 and output/edit.plan.json
uv run reelkit render output/edit.plan.json output/v2.mp4   # after changing the plan by hand
uv run pytest -n 3
```

## Workflow for an agent
1. Run `learn` with reels of one style only. `references/` is read as a whole, so clear out other styles first.
2. Open the contact sheets in `output/sheets/<style>/`. Captions are not measured, so set `captions` in the
   style file from what you see (font, size and y as a share of the height, colour, words per caption, uppercase).
   Put anything else worth knowing in `notes`.
3. Run `edit`. Look at frames of the result, adjust the plan, and render again.

## How it edits
* With `--music`: a montage. Shot lengths follow the reference order and cuts snap to beats. Clip audio is dropped.
* Without music, and with speech in the clips: pauses are removed and cuts only fall between words, with captions.
* Colour is matched to the reference with a LUT. `colour_strength` sets how strongly (0 turns it off).

## Limits
* Cuts are always hard cuts. Transitions, overlays and animated captions are neither detected nor reproduced.
* Clips are cropped to the centre for 9:16, without following the subject.
* Instagram may ask for a login or limit downloads. Files can also be put in `references/` by hand,
  or pass `--cookies cookies.txt`. Never commit that file.
* Only commit code and style files. Videos in `references/`, `inbox/` and `output/` are ignored by git.
