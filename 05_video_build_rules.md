# Video Build Rules (MP4 banane ke liye)

**Locked:** 720x1280, 30 fps, H.264 + AAC, voice-over ke barabar duration.

## Pehle capability check (ek baar)
`ffmpeg`, `python3` (PIL, numpy, cv2), `node` hai ya nahi dekho. Jo nahi hai uska waada mat karo.

## Animation approach (simplified 2D, free-plan ke liye)
- **Layers:** background (gradient + 3-5 flat depth layers), props, characters, foreground (dhool/sparks), caption.
- **Characters:** PIL/cairo-style line drawing: gol sir, line body, dot eyes, 4-5 expressions (neutral, smile, shock, angry, deadpan). Har role ka rang aur ek prop. Chalna, haath hilana, sir jhukana jaise 3-4 simple actions.
- **Camera:** har shot par ek move: slow push-in, pan, whip-pan ya zoom. Sab frames par scale/translate se. Parallax: peeche ki layer dheere, aage ki tez.
- **Shot length:** 2-3 sec. Narration line badle to shot badle.
- **Transitions:** zyadatar camera-move se agle shot mein ghusna (zoom-through, whip). Hard cut kam.
- **Cutaway:** zameen ki cross-section, bunker, ya andar ka scene kabhi kabhi dikhao.
- **Insert shots:** ek object ka close-up (goli, gaddha, key) har 3-4 shots mein ek baar.
- Color mood har scene ka alag. Vignette halka.

## Captions
- Word-by-word, 1-3 shabd ek saath, jab bole ja rahe hon tab.
- Bold white, kaali outline (4-6 px), center, screen ke ~70% neeche. Safe margin 60 px.
- Hindi ho to Devanagari font chahiye. Pehle check karo ki sandbox mein koi Devanagari font hai (`fc-list :lang=hi`). FreeSansBold.ttf (/usr/share/fonts/truetype/freefont) Devanagari support karta hai, wahi use karo.

## Audio
- User ka voice-over master hai. Usko speed-up ya cut mat karo.
- SFX sirf ek-do aham jagah (whoosh transition, impact, ding). Voice se neeche. Ffmpeg se tone/noise se banao. Copyright wala gaana nahi.
- Music sirf tab jab user de ya approve kare.
- Loudness: voice ~ -16 LUFS.

## Timing (sync)
1. Voice-over ki real duration `ffprobe` se lo.
2. Agar SRT/timestamps mile, wahi use karo.
3. Warna `ffmpeg silencedetect` se sentence gaps nikalo, aur har sentence ke andar shabdon ko akshar-ginti ke hisaab se baanto. **User ko saaf batao ki word timing anumaanit hai.**
4. Kabhi bhi exact timing ka jhooth mat bolo.

## Render
- Frames numpy/PIL/cv2 se, 1 CPU par dheere chalte hain. 60s = 1800 frames. Frames ko batch mein render karo (har call 300 sec ke andar), mp4 mein jodo.
- Pehle 1 contact sheet (har 3 sec ka ek frame) banao, khud dekho, phir final render.
- Final check: file exist, duration ~ voice duration, audio maujood, pehla/aakhri shabd kate nahi, captions voice ke saath chal rahe.
