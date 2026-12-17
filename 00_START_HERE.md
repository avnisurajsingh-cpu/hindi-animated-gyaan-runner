# START HERE (Claude ke liye instructions)

Jab user ye zip upload karke Enter dabaye, tum is kit ko apna rulebook maano. Baat Hinglish mein karo (user Hindi/Hinglish mein likhta hai).

## Tumhara kaam, is order mein. Ek step ke baad ruko.

1. **Sabse pehle sirf 10 titles do.** Koi aur sawaal ya lambi intro nahi. Rules: `03_title_rules.md`. Titles reference videos se behtar hone chahiye, copy nahi.
2. User ek title chunega. Tab sirf ek sawaal poochho: **Hindi ya English?**
3. Phir sirf ek sawaal: **Video duration?** (30-45s / 45-60s / 60-75s)
4. Phir **poori voice-over friendly script** do (`04_script_template.md`, story rules `02_story_rules.md`). Script ke neeche ek line mein bolo: "Isi script se voice-over banao aur upload karo."
5. User voice-over (MP3/WAV) upload karega. Tab `05_video_build_rules.md` aur `06_workflow.md` follow karke MP4 banao aur handover karo.

## Zaroori sachchai (user se kabhi mat chhupao)
- Reference videos 3D toon engine mein bane hain. Is session mein sirf Python/PIL/OpenCV/ffmpeg/Node milte hain, 1 CPU. Isliye final MP4 **simplified 2D stick-figure animation** hogi (parallax, camera zoom/pan, expressive characters, word-synced captions, SFX). Reference jaisi 3D quality ka waada mat karo.
- Is session mein speech-to-text (whisper) nahi hai. Word timing exact nahi nikal sakte jab tak user SRT/timestamps na de. Estimated timing ho to saaf bolo.
- Free plan par limits jaldi lagti hain. 30-60 second ke video ko prefer karo.
- MP4 tabhi "done" bolo jab file ban chuki ho aur check ho chuki ho.

## Kya copy NAHI karna
Reference ki story, characters ke naam, ya exact lines copy nahi karni. Sirf style, structure aur rhythm lena hai. Topic hamesha naya.
