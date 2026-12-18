"""
YouTube Finance Automation Bot
- Gemini-powered topic and Hindi script generation
- Automatic retry for temporary Gemini/API/network errors
- Edge TTS narration
- Scene artwork endpoint with an explicitly-labelled fallback
- MoviePy 1.x rendering (Shorts or long-form)
- Telegram approval gate
- YouTube upload only after an authorized approval

Important: GitHub Actions is not a persistent Telegram server. This workflow
polls for approval during the current Actions run (up to APPROVAL_TIMEOUT_SECONDS).
If the run ends first, no upload occurs; rerun the workflow to generate a fresh job.
"""
import asyncio
import base64
import hashlib
import io
import json
import logging
import os
import random
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone

import edge_tts
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps
from moviepy.editor import (
    AudioFileClip, CompositeAudioClip, ImageClip, concatenate_videoclips
)
from agents import (JobContext, Orchestrator, CompetitorResearchAgent, TopicStrategyAgent, SceneVisualAgent, VoiceSoundAgent, ThumbnailAgent, SEOAgent)
from freellm_fallback import freellm_json, is_configured
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

ROOT = Path(__file__).resolve().parent
OUTPUT_DIR = ROOT / "output"
WORK_DIR = ROOT / "work"
DATA_DIR = ROOT / "data"
for directory in (OUTPUT_DIR, WORK_DIR, DATA_DIR):
    directory.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(message)s",
)
log = logging.getLogger("yt-finance-bot")

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash").strip()
GEMINI_MAX_ATTEMPTS = max(1, int(os.getenv("GEMINI_MAX_ATTEMPTS", "5")))
GEMINI_RETRY_BASE_SECONDS = max(1, int(os.getenv("GEMINI_RETRY_BASE_SECONDS", "2")))

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()
TELEGRAM_APPROVER_ID = os.getenv("TELEGRAM_APPROVER_ID", "").strip()
YOUTUBE_TOKEN_JSON = os.getenv("YOUTUBE_TOKEN_JSON", "").strip()
ENABLE_YOUTUBE_UPLOAD = os.getenv("ENABLE_YOUTUBE_UPLOAD", "false").lower() == "true"
YOUTUBE_PRIVACY = os.getenv("YOUTUBE_PRIVACY", "private").lower()
VIDEO_MODE = os.getenv("VIDEO_MODE", "short").lower()
IMAGE_GEN_URL = os.getenv("IMAGE_GEN_URL", "").strip()
IMAGE_GEN_API_KEY = os.getenv("IMAGE_GEN_API_KEY", "").strip()
CLOUDFLARE_ACCOUNT_ID = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
CLOUDFLARE_API_TOKEN = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
CLOUDFLARE_IMAGE_MODEL = (os.getenv("CLOUDFLARE_IMAGE_MODEL", "").strip() or "@cf/black-forest-labs/flux-1-schnell")
APPROVAL_TIMEOUT_SECONDS = int(os.getenv("APPROVAL_TIMEOUT_SECONDS", "18000"))
APPROVAL_POLL_SECONDS = int(os.getenv("APPROVAL_POLL_SECONDS", "5"))
VOICE = os.getenv("EDGE_TTS_VOICE", "hi-IN-MadhurNeural")
# Per-process circuit breakers prevent repeating a provider outage for every scene.
_EDGE_TTS_BLOCKED = False
_GTTS_BLOCKED = False
FPS = 30
SHORT_SIZE = (1080, 1920)
LONG_SIZE = (1920, 1080)

TOPIC_SEEDS = [
    "Emergency fund kya hota hai aur kitna hona chahiye",
    "Credit card ka smart aur safe use",
    "Lifestyle inflation se savings kaise bachayein",
    "Budget banane ki practical Hindi guide",
    "Loan lene se pehle kin baaton ka dhyan rakhein",
    "Compounding ko simple example se samjhein",
    "Needs aur wants mein fark",
    "Salary aate hi paise kaise divide karein",
    "Online financial scams se kaise bachein",
    "Insurance aur investment mein basic fark",
    "Impulse buying ko kaise control karein",
    "Multiple income streams ke risks aur reality",
    "Credit score ko responsibly kaise improve karein",
    "Retirement planning jaldi shuru karne ka fayda",
    "Investing shuru karne se pehle emergency savings",
]


def _http_json(url, payload=None, headers=None, timeout=45, method=None):
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers=headers or {},
        method=method or ("POST" if data else "GET"),
    )
    with urllib.request.urlopen(req, timeout=timeout) as response:
        raw = response.read()
    return json.loads(raw.decode("utf-8")) if raw else {}


def _retry_delay(attempt, retry_after=None):
    """Return a bounded delay, respecting a valid Retry-After header."""
    if retry_after:
        try:
            return min(60, max(1, float(retry_after)))
        except (TypeError, ValueError):
            try:
                retry_date = parsedate_to_datetime(retry_after)
                if retry_date.tzinfo is None:
                    retry_date = retry_date.replace(tzinfo=timezone.utc)
                seconds = (retry_date - datetime.now(timezone.utc)).total_seconds()
                return min(60, max(1, seconds))
            except (TypeError, ValueError, OverflowError):
                pass

    exponential = GEMINI_RETRY_BASE_SECONDS * (2 ** attempt)
    return min(60, exponential + random.uniform(0, 1))


def _gemini_json_primary(prompt):
    if not GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY is not configured.")

    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        + urllib.parse.quote(GEMINI_MODEL)
        + ":generateContent?key=" + urllib.parse.quote(GEMINI_API_KEY)
    )

    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.85,
            "responseMimeType": "application/json",
        },
    }

    retryable_statuses = {429, 500, 502, 503, 504}
    result = None

    for attempt in range(GEMINI_MAX_ATTEMPTS):
        try:
            log.info(
                "Gemini request attempt %s/%s using model %s",
                attempt + 1,
                GEMINI_MAX_ATTEMPTS,
                GEMINI_MODEL,
            )
            result = _http_json(
                url,
                body,
                {"Content-Type": "application/json"},
                timeout=90,
            )
            break

        except urllib.error.HTTPError as exc:
            if exc.code == 429:
                log.warning("Gemini rate limit reached; switching to FreeLLM provider rotation.")
                raise
            if exc.code not in retryable_statuses:
                log.error("Gemini returned non-retryable HTTP %s.", exc.code)
                raise

            if attempt + 1 >= GEMINI_MAX_ATTEMPTS:
                log.error(
                    "Gemini HTTP %s persisted after %s attempts.",
                    exc.code,
                    GEMINI_MAX_ATTEMPTS,
                )
                raise

            delay = _retry_delay(
                attempt,
                exc.headers.get("Retry-After") if exc.headers else None,
            )
            log.warning(
                "Gemini temporary HTTP %s. Retrying in %.1f seconds.",
                exc.code,
                delay,
            )
            time.sleep(delay)

        except (
            urllib.error.URLError,
            TimeoutError,
            socket.timeout,
            ConnectionError,
        ) as exc:
            if attempt + 1 >= GEMINI_MAX_ATTEMPTS:
                log.error(
                    "Gemini network error persisted after %s attempts.",
                    GEMINI_MAX_ATTEMPTS,
                )
                raise

            delay = _retry_delay(attempt)
            log.warning(
                "Gemini network error. Retrying in %.1f seconds.",
                delay,
            )
            time.sleep(delay)

    if result is None:
        raise RuntimeError("Gemini request failed without returning a result.")

    try:
        response_text = result["candidates"][0]["content"]["parts"][0]["text"]
        response_text = re.sub(
            r"^\s*```(?:json)?\s*|\s*```\s*$",
            "",
            response_text.strip(),
        )
        return json.loads(response_text)
    except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
        raise RuntimeError(
            f"Gemini did not return valid JSON: {exc}"
        ) from exc



def gemini_json(prompt):
    """Use Gemini first, then the supplied FreeLLM provider pool on failure."""
    configured_fallback = is_configured()
    if GEMINI_API_KEY:
        try:
            return _gemini_json_primary(prompt)
        except Exception as exc:
            if not configured_fallback:
                raise
            status = f"HTTP {exc.code}" if isinstance(exc, urllib.error.HTTPError) else type(exc).__name__
            log.warning("Gemini primary unavailable (%s); trying FreeLLM provider rotation.", status)
    elif configured_fallback:
        log.info("GEMINI_API_KEY is not configured; using FreeLLM provider rotation.")
    else:
        raise RuntimeError("No LLM provider configured: set GEMINI_API_KEY or FREELLM_PROVIDERS_JSON.")
    return freellm_json(prompt)

def choose_topic():
    seed = random.choice(TOPIC_SEEDS)
    prompt = f"""
Create one original Hindi personal-finance educational YouTube topic based on this seed:
{seed}
Return ONLY JSON:
{{"topic":"...","angle":"...","audience":"...","why_useful":"..."}}
Avoid investment recommendations, guaranteed-return claims, and unsupported statistics.
Use natural Hindi. Do not claim to be a financial advisor.
"""
    try:
        data = gemini_json(prompt)
        topic = str(data.get("topic", "")).strip()
        if len(topic) < 8:
            raise ValueError("Topic is empty or too short")
        return {
            "topic": topic,
            "angle": data.get("angle", ""),
            "audience": data.get("audience", "Hindi viewers"),
        }
    except Exception as exc:
        log.warning(
            "Topic generation failed; using safe seed fallback (%s).",
            type(exc).__name__,
        )
        return {
            "topic": seed,
            "angle": "Practical beginner-friendly explanation",
            "audience": "Hindi viewers",
        }


def _fallback_script(topic_data, mode):
    """Create a complete, deterministic Hindi educational script during Gemini outages."""
    topic = str(topic_data.get("topic", "पैसों की समझदारी"))[:120]
    long_beats = [
        "रवि की तनख्वाह आई, लेकिन महीने के बीच में ही उसके खाते में पैसे कम पड़ने लगे।",
        "उसे लगा कि कम कमाई समस्या है, पर उसने अपने पिछले महीने के खर्च कभी लिखे ही नहीं थे।",
        "उसने बैंक का हिसाब खोला और छोटे-छोटे खर्च देखकर खुद हैरान रह गया।",
        "रोज़ की चाय, अचानक ऑनलाइन खरीदारी और बिना योजना वाले ऑर्डर मिलकर बड़ी रकम बन गए थे।",
        "रवि ने फैसला किया कि अब हर रुपये को खर्च करने से पहले एक काम देगा।",
        "सबसे पहले उसने किराया, राशन, बिजली और यात्रा जैसे ज़रूरी खर्च अलग लिखे।",
        "फिर उसने अपनी आमदनी में से बचत की रकम शुरुआत में ही अलग रखने का नियम बनाया।",
        "उदाहरण के लिए, बीस हज़ार रुपये की आय में वह पहले एक छोटी तय रकम बचा सकता है।",
        "बाकी रकम से उसने ज़रूरी बिल और रोज़मर्रा के खर्च की सीमा तय की।",
        "उसने हर खरीदारी से पहले पूछा कि यह ज़रूरत है या सिर्फ उस पल की इच्छा।",
        "मोबाइल पर खरीदारी करने से पहले उसने चौबीस घंटे रुकने की आदत बनाई।",
        "इस छोटे विराम से कई गैरज़रूरी चीज़ें अपने आप उसकी सूची से हट गईं।",
        "रवि ने एक अलग खाते में आपातकालीन बचत रखनी शुरू की, ताकि अचानक खर्च पर कर्ज़ न लेना पड़े।",
        "उसने याद रखा कि बचत की सही रकम हर परिवार की आय और जिम्मेदारियों पर निर्भर करती है।",
        "हर रविवार वह दस मिनट निकालकर अपने खर्च और बचे हुए पैसे देखता था।",
        "जहाँ खर्च सीमा से ऊपर जाता, वहाँ अगले हफ्ते के लिए छोटा सुधार तय करता।",
        "कुछ हफ्तों बाद उसे साफ दिखने लगा कि पैसा कहाँ जा रहा है और क्या बदला जा सकता है।",
        "उसने क्रेडिट कार्ड को अतिरिक्त कमाई नहीं, बल्कि समय पर चुकाने वाली जिम्मेदारी माना।",
        "बिल की तारीख कैलेंडर में रखी और उतना ही खर्च किया जितना तय समय पर चुका सके।",
        "किसी दोस्त की निवेश पसंद देखकर उसने जल्दबाज़ी में अपना पैसा लगाने से परहेज़ किया।",
        "पहले उसने महँगे कर्ज़, जरूरी बचत और अपने लक्ष्यों की प्राथमिकता समझी।",
        "उसने बड़े लक्ष्य को छोटे मासिक हिस्सों में बाँटा, ताकि योजना निभाना आसान रहे।",
        "हर लक्ष्य के लिए समय और जरूरी रकम लिखने से फैसला लेना सरल हुआ।",
        "जब कोई अचानक ऑफर दिखता, वह कीमत के साथ अपनी असली जरूरत भी जाँचता।",
        "उसने परिवार के साथ खर्च की योजना साझा की, ताकि सबकी उम्मीदें साफ रहें।",
        "गलती होने पर उसने खुद को दोष देने के बजाय खर्च का कारण समझा।",
        "कभी-कभी बजट बिगड़ता था, इसलिए उसने योजना में थोड़ी गुंजाइश भी रखी।",
        "उसने नकद, बैंक और डिजिटल भुगतान का हिसाब एक ही जगह दर्ज करना शुरू किया।",
        "महीने के अंत में उसने कुल खर्च को पिछली अवधि से मिलाकर बदलाव देखा।",
        "कम उपयोग वाली सदस्यताएँ बंद कीं और जरूरी सेवाओं के बेहतर विकल्प जाँचे।",
        "बिजली और यात्रा के छोटे सुधारों ने भी उसके मासिक खर्च को संभालने में मदद की।",
        "उसने किसी भी वित्तीय फैसले से पहले शुल्क, शर्तें और जोखिम पढ़ने की आदत बनाई।",
        "जहाँ बात समझ नहीं आती थी, वहाँ भरोसेमंद आधिकारिक जानकारी खोजता था।",
        "उसने समझा कि हर व्यक्ति के लिए एक जैसा बजट या बचत प्रतिशत सही नहीं होता।",
        "आय बढ़ने पर उसने पूरा अतिरिक्त पैसा खर्च करने के बजाय लक्ष्य भी बढ़ाए।",
        "किसी महीने कम बचत हुई तो उसने अगली बार यथार्थवादी रकम तय की।",
        "धीरे-धीरे पैसे को लेकर उसकी घबराहट कम हुई, क्योंकि अब उसके पास साफ योजना थी।",
        "उसने अपनी प्रगति को रोज़ के बैलेंस से नहीं, लगातार निभाई गई आदतों से मापा।",
        "रवि ने सीखा कि आर्थिक अनुशासन का मतलब हर खुशी छोड़ना नहीं है।",
        "मतलब है जरूरी चीज़ों, भविष्य और आज की छोटी खुशियों के बीच संतुलन बनाना।",
        "उसकी सबसे बड़ी जीत कोई जादुई कमाई नहीं, बल्कि अपने पैसों पर बढ़ता नियंत्रण था।",
        "अब महीने के अंत में वह अंदाज़ा नहीं लगाता था; उसके पास लिखित हिसाब होता था।",
        "उसने अपने लक्ष्य की समीक्षा की और जरूरत के अनुसार योजना में बदलाव किया।",
        "उसने परिवार को भी सिखाया कि छोटी रकम का हिसाब रखना क्यों मायने रखता है।",
        "किसी भी बड़े फैसले से पहले वह फायदे के साथ नुकसान की संभावना भी देखता था।",
        "उसने जल्द अमीर बनने के दावों से दूरी रखी और टिकाऊ आदतों पर ध्यान दिया।",
        "अब हर तनख्वाह के दिन उसका पहला कदम खर्च करना नहीं, योजना बनाना होता था।",
        "यही बदलाव उसे हर महीने थोड़ा अधिक तैयार और आत्मविश्वासी बना रहा था।",
        "कहानी का सबक साफ है: पैसा कितना आता है, उसके साथ यह भी जरूरी है कि वह कहाँ जाता है।",
    ]
    # Keep the offline long-form fallback safely above five minutes at the
    # configured Hindi eSpeak pace, without stretching every scene.
    long_extension_indices = (2, 5, 8, 10, 13, 14, 17, 20, 21, 22, 23, 24, 25, 26, 28, 29)
    long_extensions = [
        "ताकि खर्च सामने रहे।",
        "इससे गलती जल्दी दिखी।",
        "उसने सीमा लिखकर रखी।",
        "और अगला फैसला आसान हुआ।",
        "तारीख कैलेंडर में रखी।",
        "इससे जोखिम पहले समझ आया।",
        "उसने रसीदें संभालकर रखीं।",
        "हर भुगतान दर्ज करता रहा।",
        "इससे अचानक खर्च संभले।",
        "घरवालों को भी बताया।",
        "इस नियम को जारी रखा।",
        "कुल रकम पहले जोड़ ली।",
        "इससे बजट साफ दिखाई दिया।",
        "अगली बार उसने सीमा बदली।",
        "जरूरत पर ही खर्च किया।",
        "धीरे-धीरे भरोसा बढ़ा।",
    ]
    for scene_index, extension in zip(long_extension_indices, long_extensions):
        long_beats[scene_index] += " " + extension

    short_beats = [
        "रवि की तनख्वाह आई, पर महीने में पैसे खत्म।",
        "उसे लगा, कम कमाई ही असली समस्या है।",
        "उसने रोज़ के छोटे खर्च कभी लिखे नहीं।",
        "बैंक हिसाब देखा, तो खर्च बिखरे मिले।",
        "चाय, ऑर्डर और खरीदारी ने बजट बिगाड़ा।",
        "उसने पहले बिल और राशन अलग रखे।",
        "तनख्वाह मिलते ही थोड़ी बचत अलग की।",
        "बाकी रकम की साप्ताहिक सीमा तय की।",
        "हर खरीद से पहले जरूरत जांची।",
        "ऑनलाइन खरीद से पहले एक दिन रुका।",
        "आपातकालीन बचत ने नया कर्ज़ रोका।",
        "हर रविवार खर्च का हिसाब देखा।",
        "गलती मिली, तो अगली सीमा बदली।",
        "अब उसे पैसों का रास्ता साफ दिखा।",
    ]
    beats = short_beats if mode == "short" else long_beats
    visual_actions = [
        "worried stickman checking an almost empty wallet beside a calendar",
        "stickman reviewing bank transactions on a phone at a desk",
        "stickman sorting bills and receipts into labeled piles",
        "stickman dividing cash into simple budget envelopes",
        "stickman comparing a shopping cart with a written needs list",
        "stickman setting a savings jar beside a monthly planner",
        "stickman checking a bill reminder on a smartphone",
        "confident stickman reviewing a simple progress chart",
    ]
    shot_variants = [
        "wide establishing shot with a layered home environment and the character small in frame",
        "medium eye-level two-shot showing the lead character and a supporting character reacting",
        "tight facial close-up emphasizing the lead character's worried expression",
        "overhead insert shot focused on hands, cash, receipts and the key finance prop",
        "low-angle medium shot with a strong foreground prop and warm directional light",
        "over-the-shoulder shot looking toward a phone or written budget on the desk",
        "macro close-up of the relevant object with the character softly visible in the background",
        "side-profile tracking composition with clear foreground and background depth",
    ]
    count = 14 if mode == "short" else 48
    scenes = []
    for index, narration in enumerate(beats[:count]):
        action = visual_actions[index % len(visual_actions)]
        shot = shot_variants[(index // len(visual_actions)) % len(shot_variants)]
        scenes.append({
            "narration": narration,
            "visual_prompt": (
                "Original clean 2D stickman story illustration, "
                + shot + ", " + action
                + ", expressive pose, clear foreground action, specific finance prop, "
                "uncluttered but detailed environment, cinematic lighting, single full-bleed frame, "
                "no text, no letters, no watermark, no collage, no storyboard panels."
            ),
            "badge": "MONEY HABITS",
        })
    return {
        "title": topic[:90],
        "description": (
            "हिंदी में सामान्य वित्तीय शिक्षा। अपनी आय, जिम्मेदारियों और जोखिम को समझकर "
            "फैसले लें। यह व्यक्तिगत वित्तीय सलाह नहीं है।"
        ),
        "tags": ["हिंदी फाइनेंस", "बचत", "बजट", "पर्सनल फाइनेंस"],
        "scenes": scenes,
    }


def generate_script(topic_data, mode):
    if mode not in ("short", "long"):
        raise ValueError("mode must be short or long")
    target = "45–60 seconds" if mode == "short" else "5–8 minutes"
    # Frequent shot changes follow the uploaded stick-story visual guide.
    scene_count = 14 if mode == "short" else 48
    prompt = f"""
Write a complete original Hindi YouTube finance education script.
Topic: {topic_data['topic']}
Angle: {topic_data.get('angle','')}
Previous-run improvement requirements for this script:
{chr(10).join('- ' + str(item) for item in topic_data.get('_quality_improvement_directives', []))}
Format: {mode}; target spoken duration: {target}; create exactly {scene_count} scenes.
Return ONLY valid JSON in this schema:
{{
 "title":"Hindi title under 95 characters",
 "description":"Useful Hindi description with a short educational disclaimer",
 "tags":["tag1","tag2"],
 "scenes":[{{"narration":"Natural spoken Hindi, complete sentences","visual_prompt":"Detailed scene illustration prompt in English, no text in image","badge":"SHORT LABEL"}}]
}}
Quality rules (strict):
- Write for spoken Hindi, not an essay. Use natural, conversational Hindi with crisp sentences and varied rhythm; avoid robotic textbook phrases and generic motivational filler.
- Open with a vivid money-related dilemma or surprising relatable situation in the first sentence. No greetings or channel intro.
- Build one continuous mini-story around a believable named fictional person, a specific everyday money problem, consequences, and a satisfying practical resolution.
- Explain the actual financial idea accurately through a concrete rupee example. Show the calculation in simple steps when relevant; state assumptions and never invent rates or statistics.
- Structure: 0-5s hook; relatable setup; escalating problem; reveal the mistake; 2-4 actionable steps; worked example; memorable payoff. Each scene must advance the story.
- Each scene is one shot and one action. Do not repeat the same point in different words. Avoid empty lines like "पैसा बहुत जरूरी है" or "समझदारी से खर्च करें".
- Every narration line must be speakable and visually stageable. Short: 7-13 Hindi words per scene, 95-135 total words. Long: 13-22 words per scene, 650-950 total words.
- Visual prompts must specify ONE literal action, character emotion, one key prop, environment, framing (wide / medium / close-up / insert / overhead / low-angle / cutaway), lighting mood and camera movement.
- Rotate shot types deliberately: never use the same framing in adjacent scenes; include at least 3 close-up/insert shots and 2 wide establishing shots in a Short; avoid repeating the same action or prop composition.
- Keep one original stickman lead visually consistent across the story (large round white head, bold black ink outline, teal shirt, mustard trousers); supporting stickman roles must have stable contrasting colours. No gorillas, monkeys, copied creator mascots, rigs or puppet animation.
- Each visual_prompt must describe a single standalone full-bleed frame, with one clear focal action and a detailed but uncluttered environment. Explicitly forbid text, subtitles, watermarks, panels, grids, collages and storyboards inside the artwork.
- Give characters distinct actions scene-to-scene: walking, counting cash, opening a wallet, checking a phone, pointing at a bill, reacting, comparing choices, celebrating a solution. Every shot must advance the narration literally.
- Finish with a concrete takeaway or ironic payoff, not a long generic follow CTA.
- Do not fabricate statistics, laws, rates, or research. If uncertain, avoid exact claims.
- No guaranteed profit, stock picks, or personalized investment advice.
- Fully original script and characters; do not copy any creator's wording, character design, or story.
"""
    try:
        data = gemini_json(prompt)
    except Exception as exc:
        log.warning(
            "Gemini script generation unavailable; using deterministic Hindi fallback: %s",
            exc,
        )
        data = _fallback_script(topic_data, mode)
    scenes = data.get("scenes")

    if not isinstance(scenes, list) or len(scenes) < 5:
        raise RuntimeError("Script has too few scenes.")

    clean_scenes = []
    visual_prompt_keys = set()
    for scene_index, item in enumerate(scenes):
        narration = str(item.get("narration", "")).strip()
        visual = str(item.get("visual_prompt", "")).strip()
        badge = str(item.get("badge", "FINANCE GYAAN")).strip()[:36]
        if narration and len(visual) >= 30:
            visual_key = re.sub(r"[^a-z0-9]+", " ", visual.lower()).strip()
            if visual_key in visual_prompt_keys:
                raise RuntimeError(
                    f"Script visual QA failed: scene {scene_index} repeats an earlier visual prompt."
                )
            visual_prompt_keys.add(visual_key)
            clean_scenes.append({
                "narration": narration,
                "visual_prompt": visual,
                "badge": badge,
            })

    if len(clean_scenes) != scene_count:
        raise RuntimeError(
            f"Script must contain exactly {scene_count} valid scenes; got {len(clean_scenes)}."
        )

    title = str(data.get("title", topic_data["topic"]))[:95]
    description = str(
        data.get(
            "description",
            "Hindi finance education. This is general information, not personalized financial advice.",
        )
    )
    tags = [
        str(x)[:30]
        for x in data.get("tags", [])
        if str(x).strip()
    ][:15]

    return {
        "title": title,
        "description": description,
        "tags": tags,
        "scenes": clean_scenes,
    }


async def generate_voice(text, path, quality_directives=None):
    """Use Edge TTS, Google TTS, then an offline Hindi eSpeak fallback."""
    global _EDGE_TTS_BLOCKED, _GTTS_BLOCKED
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    last_error = None

    if not _EDGE_TTS_BLOCKED:
        for attempt in range(3):
            try:
                rate = "-5%" if quality_directives else "+0%"
                communicator = edge_tts.Communicate(text, VOICE, rate=rate)
                await communicator.save(str(path))
                if path.exists() and path.stat().st_size > 1024:
                    log.info("Voice generated with Edge TTS.")
                    return
                raise RuntimeError("Edge TTS produced an empty or incomplete audio file.")
            except Exception as exc:
                last_error = exc
                log.warning("Edge TTS attempt %s/3 failed: %s", attempt + 1, exc)
                if getattr(exc, "status", None) == 403 or "403" in str(exc):
                    _EDGE_TTS_BLOCKED = True
                    log.warning("Edge TTS is blocked for this run; skipping further Edge attempts.")
                    break
                if attempt < 2:
                    await asyncio.sleep(2 ** attempt)

    google_error = None
    if not _GTTS_BLOCKED:
        try:
            from gtts import gTTS
            path.unlink(missing_ok=True)
            await asyncio.to_thread(
                gTTS(text=text, lang="hi", slow=bool(quality_directives)).save,
                str(path),
            )
            if path.exists() and path.stat().st_size > 1024:
                log.warning("Voice generated with Google Translate TTS fallback.")
                return
            raise RuntimeError("Google Translate TTS produced an empty audio file.")
        except Exception as exc:
            google_error = exc
            _GTTS_BLOCKED = True
            log.warning("Google Translate TTS failed; disabling it for the remainder of this run: %s", exc)
    else:
        google_error = RuntimeError("Google Translate TTS was disabled after an earlier provider failure.")

    # Last-resort offline synthesis keeps the workflow renderable during
    # Edge/Google service outages. This voice is robotic, but needs no API key.
    try:
        import shutil
        import subprocess
        espeak = shutil.which("espeak-ng") or shutil.which("espeak")
        if not espeak:
            raise RuntimeError("Neither espeak-ng nor espeak is installed.")
        wav_path = path.with_suffix(".espeak.wav")
        path.unlink(missing_ok=True)
        subprocess.run(
            [espeak, "-v", "hi", "-s", "138" if quality_directives else "145", "-w", str(wav_path), str(text)],
            check=True, capture_output=True, text=True, timeout=90,
        )
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-i", str(wav_path),
             "-codec:a", "libmp3lame", "-q:a", "4", str(path)],
            check=True, capture_output=True, text=True, timeout=90,
        )
        wav_path.unlink(missing_ok=True)
        if path.exists() and path.stat().st_size > 1024:
            log.warning("Voice generated with offline eSpeak Hindi fallback; voice is synthetic.")
            return
        raise RuntimeError("Offline eSpeak produced an empty audio file.")
    except Exception as offline_error:
        raise RuntimeError(
            "All free Hindi TTS providers failed. "
            f"Edge TTS error: {last_error}; Google TTS error: {google_error}; "
            f"offline eSpeak error: {offline_error}"
        ) from offline_error


def load_fonts(size):
    candidates = [
        "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ]
    for candidate in candidates:
        if Path(candidate).exists():
            try:
                return ImageFont.truetype(candidate, size=size)
            except OSError:
                pass
    return ImageFont.load_default()


def make_fallback_art(scene, index, width, height):
    """Generate a scene-specific local vector illustration when no image API is configured."""
    palettes = [
        ((14, 27, 48), (255, 193, 7)),
        ((15, 43, 43), (76, 220, 160)),
        ((37, 25, 52), (255, 180, 70)),
        ((24, 35, 58), (91, 175, 255)),
    ]
    bg, accent = palettes[index % len(palettes)]
    gradient = np.empty((height, width, 3), dtype=np.uint8)
    for y in range(height):
        ratio = y / max(1, height - 1)
        color = tuple(int(bg[i] * (1 - ratio * .22) + 8 * ratio) for i in range(3))
        gradient[y, :, :] = color
    image = Image.fromarray(gradient, mode="RGB")
    draw = ImageDraw.Draw(image)
    margin = int(width * .065)
    panel = (margin, int(height * .13), width - margin, int(height * .82))
    draw.rounded_rectangle(panel, radius=max(22, width // 32),
                           fill=(24, 39, 60), outline=(65, 86, 112),
                           width=max(2, width // 500))
    cx, cy = width // 2, int(height * .47)
    unit = min(width, height) * .31
    prompt = (str(scene.get("visual_prompt", "")) + " " +
              str(scene.get("narration", ""))).lower()
    badge = str(scene.get("badge", "FINANCE GYAAN"))[:28]
    line = max(5, int(unit * .055))
    white = (238, 244, 252)

    # Distinct finance-related vector scenes, selected from the scene prompt.
    if any(k in prompt for k in ("phone", "mobile", "scam", "fraud", "online", "otp", "फोन", "ठगी")):
        x0, y0 = int(cx-unit*.34), int(cy-unit*.62)
        x1, y1 = int(cx+unit*.34), int(cy+unit*.62)
        draw.rounded_rectangle((x0, y0, x1, y1), radius=int(unit*.12),
                               fill=(10, 18, 31), outline=accent, width=line)
        draw.rounded_rectangle((x0+line*2, y0+line*3, x1-line*2, y1-line*3),
                               radius=int(unit*.06), fill=(34, 57, 79))
        draw.ellipse((cx-int(unit*.05), y1-int(unit*.11),
                      cx+int(unit*.05), y1+int(unit*.01)), fill=accent)
        tri = [(cx, cy-int(unit*.24)), (cx-int(unit*.22), cy+int(unit*.16)),
               (cx+int(unit*.22), cy+int(unit*.16))]
        draw.polygon(tri, fill=(210, 65, 65), outline=white)
        draw.text((cx, cy+int(unit*.03)), "!", font=load_fonts(int(unit*.30)),
                  fill=white, anchor="mm")
    elif any(k in prompt for k in ("credit card", "debit card", "card", "emi", "क्रेडिट", "कार्ड")):
        x0, y0 = int(cx-unit*.72), int(cy-unit*.42)
        x1, y1 = int(cx+unit*.72), int(cy+unit*.42)
        draw.rounded_rectangle((x0, y0, x1, y1), radius=int(unit*.12),
                               fill=(35, 70, 110), outline=accent, width=line)
        draw.rectangle((x0, y0+int(unit*.12), x1, y0+int(unit*.28)), fill=accent)
        draw.rounded_rectangle((x0+int(unit*.12), cy+int(unit*.04),
                                x0+int(unit*.36), cy+int(unit*.22)),
                               radius=8, fill=(240, 205, 120))
        draw.line((x0+int(unit*.12), y1-int(unit*.12),
                   x0+int(unit*.58), y1-int(unit*.12)), fill=white, width=line)
    elif any(k in prompt for k in ("chart", "growth", "investment", "compound", "return", "बढ़", "निवेश")):
        left, bottom = int(cx-unit*.72), int(cy+unit*.48)
        right, top = int(cx+unit*.72), int(cy-unit*.55)
        draw.line((left, top, left, bottom, right, bottom), fill=white, width=line)
        bar_w = int(unit*.22)
        heights = (.28, .48, .72, .98)
        for i, h in enumerate(heights):
            bx = left + int(unit*.12) + i * int(unit*.32)
            draw.rounded_rectangle((bx, bottom-int(unit*h), bx+bar_w, bottom),
                                   radius=8, fill=accent)
        draw.line((left+int(unit*.10), cy+int(unit*.04),
                   cx-int(unit*.05), cy-int(unit*.22),
                   right-int(unit*.05), top+int(unit*.08)),
                  fill=(255, 220, 110), width=line+3)
        draw.polygon([(right-int(unit*.05), top+int(unit*.08)),
                      (right-int(unit*.28), top+int(unit*.10)),
                      (right-int(unit*.08), top+int(unit*.30))],
                     fill=(255, 220, 110))
    elif any(k in prompt for k in ("bank", "insurance", "loan", "बैंक", "लोन", "बीमा")):
        roof = [(cx-int(unit*.78), cy-int(unit*.20)),
                (cx, cy-int(unit*.72)), (cx+int(unit*.78), cy-int(unit*.20))]
        draw.polygon(roof, fill=accent)
        draw.rectangle((cx-int(unit*.72), cy-int(unit*.16),
                        cx+int(unit*.72), cy+int(unit*.48)), fill=(42, 75, 105))
        for offset in (-.48, -.16, .16, .48):
            xx = cx + int(unit*offset)
            draw.rounded_rectangle((xx-int(unit*.055), cy-int(unit*.08),
                                    xx+int(unit*.055), cy+int(unit*.43)),
                                   radius=6, fill=white)
        draw.rectangle((cx-int(unit*.82), cy+int(unit*.48),
                        cx+int(unit*.82), cy+int(unit*.62)), fill=accent)
    else:
        # Savings / budgeting: wallet with coin stacks.
        x0, y0 = int(cx-unit*.72), int(cy-unit*.12)
        x1, y1 = int(cx+unit*.72), int(cy+unit*.48)
        draw.rounded_rectangle((x0, y0, x1, y1), radius=int(unit*.12),
                               fill=(39, 105, 91), outline=accent, width=line)
        draw.rounded_rectangle((cx-int(unit*.10), cy+int(unit*.04),
                                x1+int(unit*.08), cy+int(unit*.34)),
                               radius=int(unit*.08), fill=(24, 66, 65),
                               outline=accent, width=line)
        draw.ellipse((cx+int(unit*.30), cy+int(unit*.14),
                      cx+int(unit*.43), cy+int(unit*.27)), fill=accent)
        for stack, height_factor in enumerate((.34, .50, .40)):
            coin_x = cx - int(unit*.48) + stack * int(unit*.28)
            coin_y = cy - int(unit*height_factor)
            for layer in range(3):
                yy = coin_y + layer * int(unit*.09)
                draw.ellipse((coin_x-int(unit*.09), yy-int(unit*.035),
                              coin_x+int(unit*.09), yy+int(unit*.035)),
                             fill=(255, 204, 75), outline=(150, 105, 30), width=2)

    badge_font = load_fonts(max(20, width // 34))
    small_font = load_fonts(max(15, width // 52))
    draw.rounded_rectangle((margin+12, int(height*.16), width-margin-12, int(height*.23)),
                           radius=14, fill=(8, 15, 25))
    draw.text((width//2, int(height*.195)), badge, font=badge_font,
              fill=accent, anchor="mm")
    draw.text((width//2, int(height*.77)), "ILLUSTRATIVE VECTOR SCENE",
              font=small_font, fill=(190, 205, 220), anchor="mm")
    return image

def has_image_generation_config():
    """True when Cloudflare Workers AI or a compatible custom endpoint is configured."""
    return bool((CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN) or IMAGE_GEN_URL)


def _cloudflare_image_bytes(prompt):
    """Call Cloudflare Workers AI FLUX and normalize its image response to bytes."""
    if not (CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN):
        raise RuntimeError("Cloudflare Account ID/API token is not configured.")
    model = urllib.parse.quote(CLOUDFLARE_IMAGE_MODEL, safe="@/-")
    url = (
        "https://api.cloudflare.com/client/v4/accounts/"
        + urllib.parse.quote(CLOUDFLARE_ACCOUNT_ID, safe="")
        + "/ai/run/" + model
    )
    # FLUX.1 Schnell requires only a prompt; keep the payload minimal and
    # within the model's documented 2048-character prompt limit.
    prompt = str(prompt).strip()
    if not prompt:
        raise ValueError("Cloudflare image prompt must not be empty.")
    if len(prompt) > 2048:
        prompt = prompt[:2048].rsplit(" ", 1)[0]
    request = urllib.request.Request(
        url,
        data=json.dumps({"prompt": prompt}).encode("utf-8"),
        headers={
            "Authorization": "Bearer " + CLOUDFLARE_API_TOKEN,
            "Content-Type": "application/json",
            "User-Agent": "hindi-animated-gyaan-runner",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            raw = response.read()
    except urllib.error.HTTPError as exc:
        # Surface Cloudflare's structured validation message without exposing
        # request headers or credentials; status-only logs hid the real cause.
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(
            f"Cloudflare Workers AI HTTP {exc.code}: {detail[:1600]}"
        ) from exc
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return raw
    if parsed.get("success") is False:
        raise RuntimeError("Cloudflare Workers AI error: " + json.dumps(parsed.get("errors", []))[:1200])
    result = parsed.get("result", parsed)
    encoded = (result.get("image") or result.get("image_b64")) if isinstance(result, dict) else result
    if not encoded or not isinstance(encoded, str):
        raise RuntimeError("Cloudflare response did not contain image data: " + json.dumps(parsed)[:1200])
    if encoded.startswith("data:") and "," in encoded:
        encoded = encoded.split(",", 1)[1]
    return base64.b64decode(encoded)


def fetch_scene_artwork(scene, index, width, height):
    orientation = "landscape 16:9" if width > height else "vertical 9:16"
    prompt = (
        "Create ONE polished original 2D hand-drawn background plate for a Hindi finance explainer. "
        + orientation + " composition. This is an ENVIRONMENT-ONLY plate: absolutely NO people, "
        "NO humans, NO stick figures, NO characters, NO faces, NO silhouettes. "
        "Use a coherent illustrated editorial-cartoon style with confident ink outlines, "
        "warm off-white and muted pastel colours, layered perspective, grounded furniture or architecture, "
        "soft contact shadows and a clear uncluttered foreground area where animated characters will be composited. "
        "The finance prop relevant to the scene may appear as a large environmental object, but leave clear "
        "space in the lower-middle foreground. Scene environment: " + str(scene["visual_prompt"]) + ". "
        "Single continuous frame only: NO collage, NO storyboard, NO panels, NO split-screen, "
        "NO contact sheet, NO borders, NO captions, NO words, NO letters, NO logos, NO watermark."
    )
    try:
        if CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN:
            raw = _cloudflare_image_bytes(prompt)
            source = "cloudflare_workers_ai"
        elif IMAGE_GEN_URL:
            headers = {"Content-Type": "application/json", "User-Agent": "yt-finance-automation"}
            if IMAGE_GEN_API_KEY:
                headers["Authorization"] = "Bearer " + IMAGE_GEN_API_KEY
            req = urllib.request.Request(
                IMAGE_GEN_URL,
                data=json.dumps({"prompt": prompt, "width": width, "height": height}).encode("utf-8"),
                headers=headers,
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=120) as response:
                raw = response.read()
            try:
                parsed = json.loads(raw.decode("utf-8"))
                image_url = parsed.get("image_url")
                if image_url:
                    with urllib.request.urlopen(image_url, timeout=45) as image_response:
                        raw = image_response.read()
                elif parsed.get("image") or parsed.get("image_b64"):
                    encoded = parsed.get("image") or parsed.get("image_b64")
                    if encoded.startswith("data:") and "," in encoded:
                        encoded = encoded.split(",", 1)[1]
                    raw = base64.b64decode(encoded)
            except (UnicodeDecodeError, json.JSONDecodeError):
                pass
            source = "image_endpoint"
        else:
            return make_fallback_art(scene, index, width, height), "fallback"
        image = Image.open(io.BytesIO(raw)).convert("RGB")
        image = ImageOps.fit(image, (width, height), method=Image.Resampling.LANCZOS)
        return image, source
    except Exception as exc:
        log.warning("Scene %s image generation failed: %s", index, exc)
        return make_fallback_art(scene, index, width, height), "fallback"


def caption_image(text, badge, width, height):
    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    badge_font = load_fonts(max(18, width // 32))
    cap_font = load_fonts(max(30, width // 17))
    pad = int(width * .055)

    draw.rounded_rectangle(
        (pad, pad, width - pad, pad + int(height * .065)),
        radius=18,
        fill=(8, 12, 20, 220),
        outline=(255, 205, 45, 255),
        width=2,
    )
    draw.text(
        (width // 2, pad + int(height * .032)),
        badge[:34],
        font=badge_font,
        fill=(255, 215, 70, 255),
        anchor="mm",
    )

    words = text.split()
    lines, current = [], []

    for word in words:
        trial = " ".join(current + [word])
        bbox = draw.textbbox((0, 0), trial, font=cap_font, stroke_width=1)
        if current and (
            bbox[2] - bbox[0] > width * .84 or len(current) >= 4
        ):
            lines.append(" ".join(current))
            current = [word]
        else:
            current.append(word)

    if current:
        lines.append(" ".join(current))

    line_h = int(height * .055)
    start_y = int(height * .77) - (len(lines) - 1) * line_h // 2

    for i, line in enumerate(lines[:3]):
        draw.text(
            (width // 2, start_y + i * line_h),
            line,
            font=cap_font,
            fill="white",
            anchor="mm",
            stroke_width=max(2, width // 300),
            stroke_fill=(0, 0, 0, 255),
        )

    return overlay


async def render_video(project, job_id, mode, agent_context=None, enforce_duration=False, scene_agent=None, voice_agent=None):
    """Render with the articulated procedural stickman engine; never fall back to slides."""
    from stickman_engine import render_video as render_stickman_video
    # Delegate scene artwork and Hindi narration to their specialist agents.
    # Each per-scene handoff is recorded in the shared job context for auditability.
    scene_agent = scene_agent or SceneVisualAgent()
    voice_agent = voice_agent or VoiceSoundAgent()
    artwork_provider = (
        scene_agent.bind_artwork_provider(agent_context, fetch_scene_artwork)
        if agent_context else fetch_scene_artwork
    )
    voice_generator = (
        voice_agent.bind_voice_generator(agent_context, generate_voice)
        if agent_context else generate_voice
    )
    video_path, artwork_sources = await render_stickman_video(
        project=project,
        job_id=job_id,
        mode=mode,
        voice_generator=voice_generator,
        work_dir=WORK_DIR,
        output_dir=OUTPUT_DIR,
        enforce_duration=enforce_duration,
        artwork_provider=artwork_provider,
        require_ai_artwork=enforce_duration,
    )
    log.info("Rendered with animation engine: %s", ", ".join(artwork_sources))
    return video_path, artwork_sources


def ffprobe_check(path):
    import subprocess

    command = [
        "ffprobe",
        "-v", "error",
        "-show_entries",
        "format=duration,size:stream=codec_name,width,height,r_frame_rate,pix_fmt",
        "-of", "json",
        str(path),
    ]
    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        check=True,
    )

    subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-f", "null", "-"],
        capture_output=True,
        text=True,
        check=True,
    )

    data = json.loads(result.stdout)
    streams = data.get("streams", [])
    video = next(
        (s for s in streams if s.get("codec_name") == "h264"),
        None,
    )
    audio = next(
        (s for s in streams if s.get("codec_name") == "aac"),
        None,
    )

    if not video or not audio:
        raise RuntimeError(
            "QC failed: expected H.264 video and AAC audio streams."
        )

    if video.get("pix_fmt") != "yuv420p":
        raise RuntimeError(
            f"QC failed: expected yuv420p, got {video.get('pix_fmt')}"
        )

    if not path.exists() or path.stat().st_size < 50_000:
        raise RuntimeError(
            "QC failed: output file is missing or suspiciously small."
        )

    return {
        "duration_seconds": round(float(data["format"]["duration"]), 2),
        "size_bytes": int(data["format"]["size"]),
        "width": int(video["width"]),
        "height": int(video["height"]),
        "fps": video.get("r_frame_rate"),
        "pixel_format": video.get("pix_fmt"),
        "audio_codec": audio.get("codec_name"),
    }


def validate_video_duration(media, mode):
    """Reject renders that miss the requested Shorts/long-form runtime."""
    duration = float(media.get("duration_seconds", 0))
    limits = {"short": (35.0, 70.0), "long": (300.0, 600.0)}
    if mode not in limits:
        raise ValueError(f"Unsupported video mode for duration QC: {mode}")
    minimum, maximum = limits[mode]
    if not minimum <= duration <= maximum:
        raise RuntimeError(
            f"QC failed: {mode} video duration {duration:.1f}s is outside "
            f"the accepted {minimum:.0f}-{maximum:.0f}s range."
        )
    return media

def validate_video_profile(media, mode):
    """Reject wrong dimensions, frame rate, codecs or pixel format before approval."""
    profiles = {
        "short": (1080, 1920),
        "long": (1920, 1080),
    }
    if mode not in profiles:
        raise ValueError(f"Unsupported video mode for profile QC: {mode}")
    expected_width, expected_height = profiles[mode]
    actual_width = int(media.get("width", 0))
    actual_height = int(media.get("height", 0))
    if (actual_width, actual_height) != (expected_width, expected_height):
        raise RuntimeError(
            f"QC failed: {mode} resolution is {actual_width}x{actual_height}; "
            f"expected {expected_width}x{expected_height}."
        )
    fps_value = str(media.get("fps", "0/1"))
    try:
        numerator, denominator = fps_value.split("/", 1)
        fps = float(numerator) / float(denominator)
    except (ValueError, ZeroDivisionError):
        fps = 0.0
    if abs(fps - FPS) > 0.1:
        raise RuntimeError(f"QC failed: expected {FPS} fps, got {fps_value}.")
    if media.get("audio_codec") != "aac":
        raise RuntimeError("QC failed: expected AAC audio.")
    if media.get("pixel_format") != "yuv420p":
        raise RuntimeError("QC failed: expected yuv420p pixel format.")
    return media


def telegram_api(method, payload=None, files=None, timeout=60):
    if not TELEGRAM_BOT_TOKEN:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is not configured.")

    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/{method}"

    if files:
        import requests
        response = requests.post(
            url,
            data=payload,
            files=files,
            timeout=timeout,
        )
        response.raise_for_status()
        result = response.json()
    else:
        result = _http_json(
            url,
            payload,
            {"Content-Type": "application/json"},
            timeout=timeout,
        )

    if not result.get("ok"):
        raise RuntimeError(f"Telegram API {method} failed: {result}")

    return result["result"]


def create_telegram_preview(video_path, mode, job_id):
    """Create a compact review copy; original is retained for possible upload."""
    import subprocess

    preview_path = WORK_DIR / f"{job_id}_telegram_preview.mp4"
    scale = "720:1280" if mode == "short" else "854:480"
    video_bitrate = "650k" if mode == "short" else "520k"

    subprocess.run(
        [
            "ffmpeg", "-y",
            "-i", str(video_path),
            "-vf",
            f"scale={scale}:force_original_aspect_ratio=decrease,pad={scale}:(ow-iw)/2:(oh-ih)/2",
            "-c:v", "libx264",
            "-preset", "veryfast",
            "-b:v", video_bitrate,
            "-maxrate", video_bitrate,
            "-bufsize", "1300k",
            "-c:a", "aac",
            "-b:a", "64k",
            "-movflags", "+faststart",
            str(preview_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )

    if (
        not preview_path.exists()
        or preview_path.stat().st_size > 49 * 1024 * 1024
    ):
        raise RuntimeError(
            "Telegram review preview is missing or exceeds the 49 MB safety limit."
        )

    return preview_path


def create_thumbnail(video_path, title, mode, job_id):
    """Create a branded 1280x720 JPEG thumbnail from an actual rendered frame."""
    import subprocess
    from PIL import Image, ImageDraw, ImageFont

    target = WORK_DIR / f"{job_id}_thumbnail_source.jpg"
    output = OUTPUT_DIR / f"{job_id}_thumbnail.jpg"
    try:
        probe = ffprobe_check(video_path)
        timestamp = max(0.5, float(probe["duration_seconds"]) * 0.32)
        subprocess.run(
            ["ffmpeg", "-y", "-ss", str(timestamp), "-i", str(video_path),
             "-frames:v", "1", "-q:v", "2", str(target)],
            check=True, capture_output=True, text=True,
        )
        if not target.is_file() or target.stat().st_size < 1000:
            raise RuntimeError("Could not extract a frame for the thumbnail.")
        image = Image.open(target).convert("RGB")
        image = ImageOps.fit(image, (1280, 720), method=Image.Resampling.LANCZOS)
        overlay = Image.new("RGBA", image.size, (5, 12, 27, 95))
        draw = ImageDraw.Draw(overlay)
        for y in range(250, 720):
            alpha = int(35 + 165 * ((y - 250) / 470))
            draw.line((0, y, 1280, y), fill=(4, 10, 24, alpha))
        draw.rounded_rectangle((54, 52, 420, 112), radius=18, fill=(255, 190, 65, 245))
        try:
            label_font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 25)
            title_font = ImageFont.truetype("/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf", 58)
        except OSError:
            label_font = ImageFont.load_default()
            title_font = ImageFont.load_default()
        draw.text((78, 67), "HINDI FINANCE • " + mode.upper(), font=label_font, fill=(20, 27, 40, 255))
        words = str(title).strip().split()
        lines, current = [], ""
        for word in words:
            candidate = (current + " " + word).strip()
            if draw.textbbox((0, 0), candidate, font=title_font)[2] <= 1120:
                current = candidate
            else:
                if current:
                    lines.append(current)
                current = word
            if len(lines) == 2:
                break
        if current and len(lines) < 3:
            lines.append(current)
        y = 500 if len(lines) == 1 else 450
        for line in lines[:3]:
            draw.text((62, y), line, font=title_font, fill=(255, 255, 255, 255),
                      stroke_width=2, stroke_fill=(8, 14, 25, 230))
            y += 76
        image = Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB")
        # Draw title above the dark overlay for crisp, readable text.
        final_draw = ImageDraw.Draw(image)
        final_draw.rounded_rectangle((54, 52, 420, 112), radius=18, fill=(255, 190, 65))
        final_draw.text((78, 67), "HINDI FINANCE • " + mode.upper(), font=label_font, fill=(20, 27, 40))
        y = 500 if len(lines) == 1 else 450
        for line in lines[:3]:
            final_draw.text((62, y), line, font=title_font, fill=(255, 255, 255),
                            stroke_width=2, stroke_fill=(8, 14, 25))
            y += 76
        image.save(output, "JPEG", quality=92, optimize=True)
        if image.size != (1280, 720) or output.stat().st_size < 10_000:
            raise RuntimeError("Generated thumbnail failed dimensions or file-size QC.")
        return output
    finally:
        target.unlink(missing_ok=True)


def send_telegram_video(path, project, job_id, qc, artwork_sources):
    if not TELEGRAM_CHAT_ID:
        raise RuntimeError("TELEGRAM_CHAT_ID is not configured.")
    if not TELEGRAM_BOT_TOKEN:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is not configured.")
    path = Path(path)
    if not path.is_file() or path.stat().st_size == 0:
        raise RuntimeError("Telegram preview file is missing or empty.")

    caption = (
        f"APPROVAL REQUIRED\nJob: {job_id}\n"
        f"Topic: {project['title']}\nMode: {VIDEO_MODE}\n"
        f"Duration: {qc['duration_seconds']} sec\n"
        f"Resolution: {qc['width']}x{qc['height']} @ {qc['fps']}\n"
        f"Artwork: {', '.join(artwork_sources)}\n"
        "Approve only after reviewing the video."
    )
    keyboard = {
        "inline_keyboard": [
            [{"text": "APPROVE & UPLOAD" if ENABLE_YOUTUBE_UPLOAD else "APPROVE VIDEO", "callback_data": f"approve:{job_id}"}],
            [{"text": "REJECT", "callback_data": f"reject:{job_id}"}],
            [
                {"text": "Visual", "callback_data": f"feedback:visual_quality:{job_id}"},
                {"text": "3D", "callback_data": f"feedback:3d_quality:{job_id}"},
                {"text": "Audio", "callback_data": f"feedback:audio_quality:{job_id}"},
            ],
            [
                {"text": "Pacing", "callback_data": f"feedback:pacing:{job_id}"},
                {"text": "Render speed", "callback_data": f"feedback:render_performance:{job_id}"},
            ],
        ]
    }

    import requests
    import traceback

    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendVideo"
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "caption": caption[:1024],
        "supports_streaming": True,
        "reply_markup": json.dumps(keyboard),
    }

    # Retry only failures known to happen before an HTTP request body is sent.
    # This avoids blindly re-uploading a video after an ambiguous read timeout.
    for attempt in range(4):
        try:
            with path.open("rb") as video_file:
                response = requests.post(
                    url,
                    data=payload,
                    files={"video": (path.name, video_file, "video/mp4")},
                    timeout=(25, 180),
                )
            response.raise_for_status()
            result = response.json()
            if not result.get("ok"):
                raise RuntimeError(f"Telegram sendVideo failed: {result}")
            return result["result"]["message_id"]
        except requests.exceptions.ConnectTimeout:
            retryable = True
            error = "connection timed out before upload"
        except requests.exceptions.ConnectionError as exc:
            retryable = False
            current = exc
            while current is not None:
                frames = traceback.extract_tb(current.__traceback__) if current.__traceback__ else []
                if any(frame.name == "do_handshake" for frame in frames):
                    retryable = True
                    break
                current = current.__cause__ or current.__context__
            error = str(exc)
            if not retryable or "reset" not in error.lower():
                raise
        if attempt == 3:
            raise RuntimeError(
                f"Telegram connection failed after {attempt + 1} safe attempts: {error}"
            )
        delay = min(12, 2 ** attempt)
        log.warning(
            "Telegram connection failed before upload (attempt %s/4): %s. Retrying in %ss.",
            attempt + 1, error, delay,
        )
        time.sleep(delay)

    raise RuntimeError("Telegram sendVideo failed unexpectedly.")


def wait_for_approval(job_id, message_id, feedback_callback=None):
    """Only the configured chat AND configured sender can approve/reject."""
    deadline = time.time() + APPROVAL_TIMEOUT_SECONDS
    offset = None

    # Do not pre-drain getUpdates here: a fast approval can arrive after the
    # Telegram preview is sent but before polling starts. Processing from the
    # current offset preserves that callback instead of silently discarding it.
    while time.time() < deadline:
        params = {
            "timeout": 25,
            "allowed_updates": ["callback_query"],
        }
        if offset is not None:
            params["offset"] = offset

        try:
            updates = telegram_api("getUpdates", params, timeout=35)
        except (urllib.error.URLError, TimeoutError, socket.timeout, ConnectionError) as exc:
            log.warning("Telegram approval polling network error; will retry: %s", exc)
            time.sleep(3)
            continue

        for update in updates:
            offset = update["update_id"] + 1
            callback = update.get("callback_query", {})
            data = callback.get("data", "")
            message = callback.get("message", {})
            chat_id = str(message.get("chat", {}).get("id", ""))
            sender_id = str(callback.get("from", {}).get("id", ""))
            callback_message_id = message.get("message_id")

            if (
                chat_id != str(TELEGRAM_CHAT_ID)
                or sender_id != str(TELEGRAM_APPROVER_ID)
            ):
                telegram_api(
                    "answerCallbackQuery",
                    {
                        "callback_query_id": callback.get("id"),
                        "text": "Unauthorized",
                    },
                )
                continue

            if callback_message_id != message_id:
                telegram_api(
                    "answerCallbackQuery",
                    {
                        "callback_query_id": callback.get("id"),
                        "text": "This approval request is no longer active.",
                    },
                )
                continue

            if data.startswith(f"feedback:") and data.endswith(f":{job_id}"):
                issue = data[len("feedback:"):].rsplit(":", 1)[0]
                allowed_issues = {
                    "visual_quality", "3d_quality", "audio_quality",
                    "pacing", "render_performance",
                }
                if issue not in allowed_issues:
                    telegram_api("answerCallbackQuery", {
                        "callback_query_id": callback.get("id"),
                        "text": "Unknown feedback category.",
                    })
                    continue
                saved = feedback_callback(issue) if feedback_callback else False
                telegram_api("answerCallbackQuery", {
                    "callback_query_id": callback.get("id"),
                    "text": (
                        "Feedback saved for the next production."
                        if saved is not False else
                        "Feedback captured, but disk persistence failed; it will be retried at approval."
                    ),
                })
                continue

            if data not in (f"approve:{job_id}", f"reject:{job_id}"):
                # Ignore stale callbacks from older jobs without interrupting
                # the active approval request.
                telegram_api(
                    "answerCallbackQuery",
                    {
                        "callback_query_id": callback.get("id"),
                        "text": "This approval request is no longer active.",
                    },
                )
                continue

            decision = (
                "approved" if data.startswith("approve:") else "rejected"
            )

            telegram_api(
                "answerCallbackQuery",
                {
                    "callback_query_id": callback.get("id"),
                    "text": decision.upper(),
                },
            )
            telegram_api(
                "editMessageReplyMarkup",
                {
                    "chat_id": TELEGRAM_CHAT_ID,
                    "message_id": message_id,
                    "reply_markup": {"inline_keyboard": []},
                },
            )
            return decision

    return "pending"


def get_youtube_service():
    if not YOUTUBE_TOKEN_JSON:
        raise RuntimeError("YOUTUBE_TOKEN_JSON is not configured.")

    token_data = json.loads(YOUTUBE_TOKEN_JSON)
    creds = Credentials.from_authorized_user_info(
        token_data,
        scopes=["https://www.googleapis.com/auth/youtube.upload"],
    )

    if creds.expired and creds.refresh_token:
        creds.refresh(Request())

    if not creds.valid:
        raise RuntimeError("YouTube credentials are invalid or expired.")

    return build(
        "youtube",
        "v3",
        credentials=creds,
        cache_discovery=False,
    )


def upload_to_youtube(video_path, project):
    if not ENABLE_YOUTUBE_UPLOAD:
        raise RuntimeError(
            "Upload disabled: set ENABLE_YOUTUBE_UPLOAD=true only when ready."
        )
    # Public publishing is deliberately hard-blocked until the user explicitly
    # approves that policy change. A repository variable alone must not enable it.
    if YOUTUBE_PRIVACY == "public":
        raise RuntimeError(
            "Public YouTube uploads are blocked pending explicit user approval."
        )

    youtube = get_youtube_service()
    privacy = (
        YOUTUBE_PRIVACY
        if YOUTUBE_PRIVACY in ("public", "unlisted", "private")
        else "private"
    )

    body = {
        "snippet": {
            "title": project["title"][:95],
            "description": project["description"],
            "tags": project["tags"],
            "categoryId": "27",
        },
        "status": {
            "privacyStatus": privacy,
            "selfDeclaredMadeForKids": False,
        },
    }

    media = MediaFileUpload(
        str(video_path),
        chunksize=4 * 1024 * 1024,
        resumable=True,
        mimetype="video/mp4",
    )

    request = youtube.videos().insert(
        part="snippet,status",
        body=body,
        media_body=media,
    )

    response = None
    while response is None:
        status, response = request.next_chunk()
        if status:
            log.info(
                "YouTube upload progress: %.1f%%",
                status.progress() * 100,
            )

    return response["id"]


def save_job(job):
    """Atomically persist both a per-job record and the latest-job pointer."""
    payload = json.dumps(job, ensure_ascii=False, indent=2)
    job_id = str(job.get("job_id", "unknown"))
    for path in (DATA_DIR / f"{job_id}.json", DATA_DIR / "last_job.json"):
        temp = path.with_suffix(path.suffix + ".tmp")
        temp.write_text(payload, encoding="utf-8")
        temp.replace(path)


def finalize_job_record(job, orchestrator, context, job_id):
    """Persist the specialist health audit regardless of the pipeline outcome."""
    if job.get("status") in ("running", "pending_approval"):
        job["status"] = "failed"
    improvement = getattr(orchestrator, "improvement", None)
    if improvement is not None:
        try:
            job["quality_improvement"] = improvement.record_outcome(job, context)
        except Exception as improvement_error:
            job["quality_improvement_error"] = type(improvement_error).__name__
            log.exception("Could not persist continuous-improvement history")
    job["agent_health"] = orchestrator.health.audit(
        context, analytics_expected=(job.get("status") == "published")
    )
    job["agent_stages"] = context.stages
    job["updated_at_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    try:
        save_job(job)
    except Exception:
        log.exception("Could not persist final job/agent health report for %s", job_id)
    if job["agent_health"]["status"] != "passed":
        log.error("Agent health audit needs attention: %s",
                  json.dumps(job["agent_health"]["issues"], ensure_ascii=False))
    return job


async def main():
    # Gemini is optional: topic, script, and SEO stages have deterministic fallbacks.
    # Keep Telegram approval credentials mandatory; only remove the AI-key hard stop.
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID or not TELEGRAM_APPROVER_ID:
        raise RuntimeError("Telegram bot token, destination chat ID, and explicit authorized approver user ID (TELEGRAM_APPROVER_ID) are required.")
    if ENABLE_YOUTUBE_UPLOAD and not YOUTUBE_TOKEN_JSON:
        raise RuntimeError("ENABLE_YOUTUBE_UPLOAD=true requires YOUTUBE_TOKEN_JSON; no video was rendered.")
    if VIDEO_MODE not in ("short", "long"):
        raise RuntimeError("VIDEO_MODE must be 'short' or 'long'.")

    job_id = uuid.uuid4().hex[:12]
    context = JobContext(job_id=job_id, mode=VIDEO_MODE)
    orchestrator = Orchestrator()
    # Persist a failure record even if a later production stage raises.
    job = {
        "job_id": job_id, "status": "running", "mode": VIDEO_MODE,
        "created_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    competitor_agent = orchestrator.competitor
    topic_agent = orchestrator.topic

    def select_topic(research):
        analytics_path = DATA_DIR / "analytics_history.json"
        if analytics_path.exists():
            try:
                analytics = json.loads(analytics_path.read_text(encoding="utf-8"))
                if analytics.get("status") == "completed":
                    research["own_channel_analytics"] = {
                        "status": analytics.get("status"),
                        "sample_size": analytics.get("sample_size", 0),
                        "top_videos": analytics.get("videos", [])[:8],
                        "optimization": analytics.get("optimization", {}),
                    }
            except Exception as exc:
                log.warning("Previous analytics history could not be loaded: %s", exc)

        topic_history_path = DATA_DIR / "topic_history.json"
        topic_history = []
        if topic_history_path.exists():
            try:
                stored = json.loads(topic_history_path.read_text(encoding="utf-8"))
                topic_history = stored.get("topics", []) if isinstance(stored, dict) else []
                if not isinstance(topic_history, list):
                    log.warning("Topic history format is invalid; starting a clean history list")
                    topic_history = []
            except Exception as exc:
                log.warning("Topic history could not be loaded; duplicate protection uses an empty history: %s", exc)
        research["topic_history"] = topic_history[-200:]

        selected = topic_agent.select(
            research=research, fallback=choose_topic,
            generate_json=gemini_json, mode=VIDEO_MODE,
        )
        entry = {
            "topic": selected["topic"],
            "mode": VIDEO_MODE,
            "job_id": job_id,
            "selected_at_utc": datetime.now(timezone.utc).isoformat(),
            "research_source": selected.get("research_source", research.get("source", "unknown")),
            "duplicate_check": selected.get("duplicate_check", "not_checked"),
        }
        topic_history.append(entry)
        topic_history = topic_history[-500:]
        topic_history_path.parent.mkdir(parents=True, exist_ok=True)
        temp_history = topic_history_path.with_suffix(".tmp")
        temp_history.write_text(
            json.dumps({"topics": topic_history}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        temp_history.replace(topic_history_path)
        return selected

    def quality(rendered):
        video_path, artwork_sources = rendered
        media = ffprobe_check(video_path)
        validate_video_duration(media, VIDEO_MODE)
        validate_video_profile(media, VIDEO_MODE)
        return {"video": str(video_path), "artwork_sources": artwork_sources,
                "media": media}

    try:
        result = await orchestrator.execute(
            context=context,
            research_fn=competitor_agent.research,
            topic_fn=select_topic,
            script_fn=lambda topic: generate_script(topic, VIDEO_MODE),
            render_fn=lambda project: render_video(
                project, job_id, VIDEO_MODE, context, enforce_duration=True,
                scene_agent=orchestrator.scenes, voice_agent=orchestrator.voice,
            ),
            qc_fn=quality,
            seo_fn=lambda script: orchestrator.seo.optimize(script, gemini_json),
        )
    
        topic = result["topic"]
        project = result["script"]
        video_path, artwork_sources = result["rendered"]
        qc = result["qc"]["media"]
        project["competitor_research_summary"] = {
            "source": result["competitor_research"]["source"],
            "configured_channels": result["competitor_research"]["configured_channels"],
            "public_videos_found": len(result["competitor_research"]["videos"]),
            "limitations": result["competitor_research"]["limitations"],
        }
        script_path = OUTPUT_DIR / f"{job_id}_script.json"
        script_path.write_text(json.dumps(project, ensure_ascii=False, indent=2), encoding="utf-8")
        thumbnail_path = orchestrator.health.run(
            orchestrator.thumbnail, context,
            lambda: orchestrator.thumbnail.validate_thumbnail(
                create_thumbnail(video_path, project["title"], VIDEO_MODE, job_id)
            ),
        )
        context.data["thumbnail"] = str(thumbnail_path)
    
        job = {
            "job_id": job_id, "status": "pending_approval", "topic": topic,
            "title": project["title"], "video_path": str(video_path),
            "mode": VIDEO_MODE, "qc": qc, "artwork_sources": artwork_sources,
            "competitor_research": result["competitor_research"],
            "agent_stages": context.stages,
            "thumbnail_path": str(thumbnail_path),
            "created_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        save_job(job)
    
        preview_path = create_telegram_preview(video_path, VIDEO_MODE, job_id)
        message_id = orchestrator.telegram.run(
            context,
            lambda: orchestrator.telegram.send_preview(
                lambda: send_telegram_video(preview_path, project, job_id, qc, artwork_sources)
            ),
        )
        job["telegram_message_id"] = message_id
        save_job(job)
        log.info("Video sent to Telegram. Waiting for approval for up to %s seconds.", APPROVAL_TIMEOUT_SECONDS)
    
        def capture_quality_feedback(issue):
            feedback = context.data.setdefault("quality_feedback", {"issues": [], "notes": ""})
            if issue not in feedback["issues"]:
                feedback["issues"].append(issue)
            job["quality_feedback"] = feedback
            try:
                job["quality_improvement"] = orchestrator.improvement.record_outcome(job, context)
                save_job(job)
                return True
            except Exception:
                log.exception("Could not persist Telegram quality feedback immediately")
                return False

        decision = orchestrator.telegram.run(
            context,
            lambda: orchestrator.telegram.await_decision(
                lambda: wait_for_approval(
                    job_id, message_id, feedback_callback=capture_quality_feedback
                )
            ),
        )
        job["status"] = decision
        context.data["telegram_decision"] = decision
        context.record("telegram_approval", decision)
        job["agent_stages"] = context.stages
        save_job(job)
    
        if decision == "approved":
            if ENABLE_YOUTUBE_UPLOAD and YOUTUBE_TOKEN_JSON:
                video_id = upload_to_youtube(video_path, project)
                job["status"] = "published"
                job["youtube_video_id"] = video_id
                try:
                    analytics = orchestrator.health.run(
                        orchestrator.analytics, context,
                        lambda: orchestrator.analytics.collect_public_metrics(video_id)
                    )
                    job["public_analytics"] = analytics
                    context.data["analytics_optimization"] = analytics
                except Exception as analytics_error:
                    job["public_analytics"] = {"status": "failed", "error": str(analytics_error)[:300]}
                    log.warning("Post-publish public analytics unavailable: %s", analytics_error)
                job["agent_stages"] = context.stages
                save_job(job)
                telegram_api("sendMessage", {"chat_id": TELEGRAM_CHAT_ID,
                    "text": f"Published successfully. Video ID: {video_id}\nPublic metrics: {job['public_analytics'].get('status', 'unknown')}"})
            else:
                telegram_api("sendMessage", {"chat_id": TELEGRAM_CHAT_ID,
                    "text": f"Approved, but YouTube upload is disabled. No upload was attempted. Job: {job_id}"})
                log.warning("Approved but upload disabled; no YouTube upload attempted.")
        elif decision == "rejected":
            telegram_api("sendMessage", {"chat_id": TELEGRAM_CHAT_ID,
                "text": f"Video rejected. No upload performed. Job: {job_id}"})
        else:
            telegram_api("sendMessage", {"chat_id": TELEGRAM_CHAT_ID,
                "text": f"Approval timed out. No upload performed. Rerun workflow to create a new job. Job: {job_id}"})
    
    except Exception as exc:
        job["status"] = "failed"
        job["error"] = {"type": type(exc).__name__, "message": str(exc)[:500]}
        raise
    finally:
        # This audit runs for success, rejection, timeout, and exceptions.
        finalize_job_record(job, orchestrator, context, job_id)



if __name__ == "__main__":
    asyncio.run(main())