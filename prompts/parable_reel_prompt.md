# Parable Reel Storyboard Prompt (9:16)

Generate a 28–32 second original parable reel in **{{LANGUAGE}}**.
Topic: **{{TOPIC}}**. Reference dynamic: fisherman vs ambitious businessman; create an original story, not a copy.

Return JSON only, conforming to `schemas/parable_reel.schema.json`.

## Story direction
- Tell one complete miniature parable: hook → contrast → choice → consequence/reveal → quiet payoff.
- Use two contrasting roles only: grounded/practical and ambitious/status-driven. Give each a stable `character_id`, wardrobe palette, normalized anchor, scale, facing direction and held/nearby prop.
- Keep the fisherman grounded, calm, present-focused; keep the businessman polished, hurried, status-oriented. Avoid caricature.
- Every scene is a distinct camera shot with one readable action and one motivated background/prop swap.
- Props must be physically supported or held; never float. Keep prop identity and screen anchor stable while that prop remains in the scene.
- Lock each character's head/body/hand/foot anchors and limb topology for the entire shot. Animate only blinks, small nods, one deliberate gesture, and a subtle mouth cue. Do not morph silhouettes, interpolate poses, redesign characters, detach/reassemble limbs, or slide body parts independently.
- Scene boundaries are **hard cuts**. No crossfade, morph, dissolve, wipe, whip-pan bridge, zoom-through or generated in-between transition frames. A camera move may happen inside a shot only and must stop before the cut.
- Preserve the same character identity, proportions, wardrobe and screen-side across all scenes. If a character is absent, mark them absent; never replace them with a new design.
- Use 6–8 scenes across 28–32 seconds. Narration is the timing master; scene durations must fit measured voice durations.
- Assign a unique voice ID per scene, e.g. `s01_hook`, `s02_scale`, `s03_choice`. Never reuse a voice ID, even if the text is similar.
- Captions are semantic phrase beats of **2–4 words**. Merge fillers and grammatical fragments into a complete phrase. Never emit a lone word such as “है।” or “था।” as a caption. Caption text must be an exact contiguous phrase from that scene's narration.
- Avoid word-by-word karaoke. Keep each phrase visible long enough to read and align its start/end to narration audio.
- SFX are quiet and sparse, always below narration. No abrupt meme sting, record scratch or unrelated comic sound. Optional ending tag must resolve the story's tone naturally.
- Output canvas 1080×1920, 30 fps, H.264/AAC, yuv420p, hard cuts.

## Required output contract
```json
{
  "canvas": {"width":1080,"height":1920,"fps":30,"transition_mode":"hard_cut"},
  "characters": [],
  "scenes": [
    {"id":"s01","start_s":0,"end_s":5,"voice_id":"s01_hook","narration":"...","bg_prop_swap":{},"captions_2_to_4_words":["..."]}
  ],
  "audio_hygiene": {
    "sync":"narration_first",
    "sfx":"quiet",
    "unique_voice_ids":true,
    "ending_tag":null
  }
}
```

Reject and regenerate if any caption has fewer than 2 or more than 4 whitespace-delimited words, voice IDs repeat, times overlap/gap, any scene lacks a background/prop plan, or any transition differs from hard_cut.
