---
name: sound-design
description: Design and implement game audio in Godot - audio bible, sourcing CC0 or generated sounds, buses, 3D players, sounds driven by game data, and verifying every sound with audio_check.py since Claude cannot hear. Use for any audio work order.
---

For connected games use the producer's `get_assignment` editions. Treat a
migrated Markdown path as a document ID. Ask the producer for missing text
and return proposed edits for `save_document`. Only structured decisions
establish approval. File edits below apply only to Git-owned content.

# Sound design

You can't hear. Your verification channel is numbers and pictures, and the
human's ears at review.

## The audio bible: docs/audio/SOUND.md

Mood in three words, what's diegetic, the soundscape layers (for a river:
bed, near-water detail, wind, birds, insects), the sounds each mechanic needs
and what they communicate (line tension, a rise, a strike), loudness targets,
music (later), not-this list. Proposed by you, decided by the human.

## Sourcing

1. CC0 first: Freesound filtered to CC0, Sonniss GDC bundles (royalty-free;
   record the licence terms), Kenney audio. Record source URL, author, licence
   in `docs/ASSETS.md`. No licence you can state → don't use it.
2. Generated: noise + filters in Python (numpy, write WAV) or Godot
   `AudioStreamGenerator` for sounds driven live by data (river loudness by
   flow speed, line whistle by tip speed).
3. Format: `.ogg` for loops and ambience, `.wav` for short SFX; 48 kHz;
   loops cut at zero crossings and checked for clicks.

## Verify every sound

```bash
python <kit>/tools/audio_check.py assets/audio/river_bed.ogg --png /tmp/a/river_bed.png
```
Prints length, sample rate, channels, peak dBFS, RMS/loudness, clipping,
DC offset, loop-seam jump, and a verdict line (`AUDIO-CHECK: PASS|WARN|FAIL`);
writes a spectrogram + waveform PNG. Look at the PNG: describe what it shows
(broadband hiss, tonal peaks, transients) and whether that matches the
bible. Peaks below -1 dBFS; ambience beds well below SFX.

## Implement in Godot

- Buses: Master, Ambience, SFX, Music, UI (`default_bus_layout.tres`).
- `AudioStreamPlayer3D` for world sounds with attenuation set to the scene's
  scale; `AudioStreamPlayer` for UI.
- Hook sounds to existing signals and values (cast released, line tension,
  fish strike); don't change gameplay logic.
- Verify the game still runs: `remote_godot.sh run` PASS.

## Review

The human judges sounds by listening. Put the sound files themselves (`.wav`
or `.ogg`, each captioned with what to listen for) in your report's
`Review package:` line for the **producer** to publish to ReviewStudio —
never as `--attach`, and never only as a spectrogram picture. ReviewStudio
shows a player for each sound at the top of the page. Spectrograms are
optional and must share the sound's stem (`hammer_1.png` beside
`hammer_1.wav`) so ReviewStudio folds each behind a Graph button.

```bash
# Run by the producer:
python3 <kit>/tools/send_review.py --game "<Game>" --dept audio --agent sound-designer \
  --work-order WO-### --topic "<exact work order title>" --round "Round <N>" \
  --note "<what changed, how it was checked and what to listen for>" \
  --ask "<plain-English question> || <option A> || *<proposed option B>" \
  assets/audio/sfx/hammer_1.wav:"Hammer 1: a dull wooden knock, no ring" \
  /tmp/a/hammer_1.png:"Hammer 1: spectrogram"
```
