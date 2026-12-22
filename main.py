import asyncio
import json
import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from html import unescape
from pathlib import Path

import edge_tts
from gtts import gTTS
import requests
from google import genai
from google.genai import types

BKK_TZ = timezone(timedelta(hours=7))
OUTPUT_DIR = Path("output")
TTS_VOICE = os.getenv("TTS_VOICE", "th-TH-PremwadeeNeural")
AUDIO_SPEED = float(os.getenv("AUDIO_SPEED", "1.25"))
GEMINI_MODELS = [
    m.strip()
    for m in os.getenv(
        "GEMINI_MODELS",
        "gemini-3.5-flash-lite,gemini-3.8-flash,gemini-3.1-flash-lite",
    ).split(",")
    if m.strip()
]

RSS_FEEDS = [
    ("Cointelegraph", "https://cointelegraph.com/rss"),
    ("Decrypt", "https://decrypt.co/feed"),
    ("CryptoSlate", "https://cryptoslate.com/feed/"),
]


def get_today_str() -> str:
    return datetime.now(BKK_TZ).strftime("%Y-%m-%d")


def get_thai_date_label() -> str:
    now = datetime.now(BKK_TZ)
    months = [
        "", "ม.ค.", "ก.พ.", "มี.ค.", "เม.ย.", "พ.ค.", "มิ.ย.",
        "ก.ค.", "ส.ค.", "ก.ย.", "ต.ค.", "พ.ย.", "ธ.ค.",
    ]
    return f"{now.day} {months[now.month]} {now.year + 543}"


def strip_html(text: str) -> str:
    text = unescape(text or "")
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def fetch_live_prices() -> str:
    """ดึงราคาเหรียญหลักล่าสุด + % เปลี่ยนแปลง 24 ชม. จาก CoinGecko (ฟรี ไม่ต้องใช้ Key)"""
    url = (
        "https://api.coingecko.com/api/v3/simple/price"
        "?ids=bitcoin,ethereum,solana,binancecoin,ripple"
        "&vs_currencies=usd&include_24hr_change=true"
    )
    try:
        resp = requests.get(url, timeout=15, headers={"User-Agent": "CryptoMorningBot/1.0"})
        resp.raise_for_status()
        data = resp.json()
        mapping = [
            ("bitcoin", "BTC"),
            ("ethereum", "ETH"),
            ("solana", "SOL"),
            ("binancecoin", "BNB"),
            ("ripple", "XRP"),
        ]
        lines = []
        for coin_id, symbol in mapping:
            info = data.get(coin_id)
            if not info:
                continue
            price = info.get("usd", 0)
            chg = info.get("usd_24h_change", 0)
            sign = "+" if chg >= 0 else ""
            lines.append(f"- {symbol}: ${price:,.2f} ({sign}{chg:.2f}% in 24h)")
        return "\n".join(lines) if lines else "ไม่สามารถดึงราคาตลาดได้ในขณะนี้"
    except Exception as exc:
        print(f"Warning: CoinGecko price fetch failed: {exc}")
        return "ไม่สามารถดึงราคาตลาดได้ในขณะนี้"


def fetch_rss_news(max_per_feed: int = 5) -> str:
    """ดึงพาดหัวและเนื้อหาข่าวย่อล่าสุดจากเว็บข่าวคริปโตชั้นนำ (ฟรี 100%)"""
    items_out = []
    headers = {"User-Agent": "Mozilla/5.0 (compatible; CryptoMorningBot/1.0)"}

    for source_name, feed_url in RSS_FEEDS:
        try:
            resp = requests.get(feed_url, timeout=15, headers=headers)
            resp.raise_for_status()
            root = ET.fromstring(resp.content)
            count = 0
            for item in root.findall(".//item"):
                title = strip_html(item.findtext("title", ""))
                desc = strip_html(item.findtext("description", ""))[:260]
                pub_date = (item.findtext("pubDate", "") or "").strip()
                if not title:
                    continue
                items_out.append(f"[{source_name}] ({pub_date}) {title}\n  {desc}")
                count += 1
                if count >= max_per_feed:
                    break
        except Exception as exc:
            print(f"Warning: RSS fetch failed for {source_name}: {exc}")

    if not items_out:
        raise RuntimeError("Could not fetch any crypto news from RSS feeds.")
    return "\n\n".join(items_out)


def fetch_crypto_news() -> tuple[str, str]:
    """รวบรวมราคา + ข่าวสด แล้วให้ Gemini สรุปเป็นข้อความอ่านใน LINE และสคริปต์เสียงภาษาไทย"""
    print("  - Fetching live crypto prices...")
    prices_text = fetch_live_prices()
    print("  - Fetching latest crypto RSS news...")
    rss_text = fetch_rss_news(max_per_feed=5)

    api_key = os.environ["GEMINI_API_KEY"]
    client = genai.Client(api_key=api_key)
    today_label = get_thai_date_label()

    prompt = f"""
วันนี้วันที่ {today_label}
คุณคือผู้ประกาศข่าวและนักวิเคราะห์ด้าน Cryptocurrency มืออาชีพ
ด้านล่างนี้คือข้อมูลราคาตลาดล่าสุดและข่าวสาร Cryptocurrency ที่เพิ่งดึงมาสดๆ ในเช้าวันนี้:

=== ราคาตลาดล่าสุด (24 ชม.) ===
{prices_text}

=== ข่าวสาร Cryptocurrency ล่าสุด ===
{rss_text}

กรุณาคัดเลือกข่าวที่สำคัญและน่าสนใจที่สุด 4-6 ข่าว (ตัดข่าวซ้ำออก) แล้วสรุปเป็นภาษาไทย โดยตอบกลับเป็น JSON ที่มีโครงสร้างดังนี้:
{{
  "text_summary": "ข้อความสรุปข่าวสำหรับส่งอ่านใน LINE ใช้ภาษาไทยกระชับ อ่านง่าย แบ่งส่วนเป็น 1) ภาพรวมราคาเหรียญหลัก และ 2) ข่าวเด่นประจำเช้า ใช้หัวข้อและอีโมจิสวยงาม เริ่มต้นด้วย '🌅 สรุปข่าว Crypto เช้าวันที่ {today_label}' ความยาวไม่เกิน 2,500 ตัวอักษร",
  "audio_script": "สคริปต์ภาษาพูดสำหรับให้ระบบอ่านออกเสียงเป็นพอดแคสต์ตอนเช้า ความยาวประมาณ 1.5 - 2 นาที ใช้ภาษาพูดที่เป็นธรรมชาติ สุภาพ อบอุ่น เริ่มต้นด้วยการทักทายตอนเช้า เช่น 'สวัสดีตอนเช้าค่ะ มาอัปเดตภาพรวมตลาดและข่าวคริปโตประจำวันที่ {today_label} กันค่ะ' ห้ามใส่สัญลักษณ์พิเศษ อีโมจิ bullet เครื่องหมายดอลลาร์ หรือลิงก์ URL และเขียนชื่อเหรียญหรือตัวเลขให้อ่านออกเสียงภาษาไทยได้ลื่นไหล เช่น บิตคอยน์ อีเธอเรียม โซลานา ดอลลาร์สหรัฐ เปอร์เซ็นต์"
}}
""".strip()

    response = None
    last_err = None
    for model_name in GEMINI_MODELS:
        for attempt in range(1, 3):
            try:
                print(f"  - Calling Gemini ({model_name}), attempt {attempt}/2...", flush=True)
                response = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        temperature=0.4,
                    ),
                )
                break
            except Exception as exc:
                last_err = exc
                print(f"  - {model_name} attempt {attempt} failed: {exc}", flush=True)
                if attempt < 2:
                    time.sleep(5)
        if response is not None:
            break
    if response is None:
        raise last_err

    raw_text = (response.text or "").strip()
    start_idx = raw_text.find("{")
    end_idx = raw_text.rfind("}")
    if start_idx == -1 or end_idx == -1 or end_idx <= start_idx:
        raise ValueError(f"Gemini response did not contain valid JSON:\n{raw_text}")
    raw_text = raw_text[start_idx : end_idx + 1]

    data = json.loads(raw_text)
    text_summary = data["text_summary"].strip()
    audio_script = data["audio_script"].strip()
    return text_summary, audio_script


async def _edge_tts_save(script: str, mp3_path: Path) -> None:
    communicate = edge_tts.Communicate(script, voice=TTS_VOICE, rate="+15%")
    await communicate.save(str(mp3_path))


def synthesize_mp3(script: str, mp3_path: Path) -> str:
    """ลอง Edge TTS ก่อน (เสียงเนียน) หาก IP ของ GitHub Actions ถูกบล็อก ให้สลับใช้ gTTS ภาษาไทยอัตโนมัติ"""
    for attempt in range(1, 2):
        try:
            print(f"  - Trying Edge TTS ({TTS_VOICE})...", flush=True)
            asyncio.run(_edge_tts_save(script, mp3_path))
            if mp3_path.exists() and mp3_path.stat().st_size > 1000:
                print("  - Edge TTS succeeded!", flush=True)
                return "edge"
        except Exception as exc:
            print(f"  - Edge TTS failed: {exc}", flush=True)

    print("  - Falling back to Google TTS (gTTS Thai)...", flush=True)
    tts = gTTS(text=script, lang="th")
    tts.save(str(mp3_path))
    print("  - gTTS succeeded!", flush=True)
    return "gtts"


def convert_mp3_to_m4a(mp3_path: Path, m4a_path: Path, speed: float = 1.0) -> int:
    """แปลง MP3 เป็น M4A (AAC) ตามข้อกำหนดของ LINE Messaging API และคืนค่า duration (ms)"""
    cmd = ["ffmpeg", "-y", "-i", str(mp3_path)]
    if speed and abs(speed - 1.0) > 0.01:
        clamped = max(0.5, min(2.0, speed))
        cmd += ["-filter:a", f"atempo={clamped:.2f}"]
    cmd += [
        "-c:a", "aac", "-b:a", "96k",
        "-movflags", "+faststart",
        str(m4a_path),
    ]
    subprocess.run(
        cmd,
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    probe = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(m4a_path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    duration_sec = float(probe.stdout.strip())
    return max(1000, int(round(duration_sec * 1000)))


def cmd_generate() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    today_iso = get_today_str()
    audio_filename = f"crypto-{today_iso}.m4a"
    mp3_path = OUTPUT_DIR / "temp.mp3"
    m4a_path = OUTPUT_DIR / audio_filename

    print("1/3 Fetching live crypto prices & news, summarizing with Gemini...")
    text_summary, audio_script = fetch_crypto_news()

    print(f"2/3 Generating Thai TTS ({TTS_VOICE} with gTTS fallback)...")
    tts_engine = synthesize_mp3(audio_script, mp3_path)

    speed = AUDIO_SPEED if tts_engine == "gtts" else 1.0
    print(f"3/3 Converting MP3 to M4A for LINE (speed={speed}x)...")
    duration_ms = convert_mp3_to_m4a(mp3_path, m4a_path, speed=speed)
    mp3_path.unlink(missing_ok=True)

    # สร้างไฟล์สำหรับ deploy ขึ้น GitHub Pages (เก็บเฉพาะไฟล์เสียงใน public/)
    public_dir = OUTPUT_DIR / "public"
    public_dir.mkdir(parents=True, exist_ok=True)
    (public_dir / audio_filename).write_bytes(m4a_path.read_bytes())
    (public_dir / ".nojekyll").write_text("", encoding="utf-8")

    # บันทึกข้อความและ metadata สำหรับขั้นตอนส่งเข้า LINE
    (OUTPUT_DIR / "message.txt").write_text(text_summary, encoding="utf-8")
    meta = {
        "date": today_iso,
        "audio_filename": audio_filename,
        "duration_ms": duration_ms,
    }
    (OUTPUT_DIR / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Done! Audio: {audio_filename} ({duration_ms} ms)")


def wait_for_url(url: str, timeout_sec: int = 120) -> None:
    """รอให้ GitHub Pages อัปเดตไฟล์เสียงจนพร้อมโหลด (HTTP 200)"""
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        try:
            resp = requests.head(url, timeout=10, allow_redirects=True)
            if resp.status_code == 200:
                print(f"Audio URL is live: {url}")
                return
            print(f"Waiting for GitHub Pages ({resp.status_code})...")
        except requests.RequestException as exc:
            print(f"Waiting for GitHub Pages ({exc})...")
        time.sleep(5)
    raise TimeoutError(f"Audio URL did not become available within {timeout_sec}s: {url}")


def cmd_send() -> None:
    line_token = os.environ["LINE_CHANNEL_ACCESS_TOKEN"].strip()
    raw_targets = os.environ["LINE_TARGET_USER_ID"]
    target_ids = [uid.strip() for uid in raw_targets.split(",") if uid.strip()]
    if not target_ids:
        raise ValueError("LINE_TARGET_USER_ID is empty.")
    pages_base_url = os.environ["PAGES_BASE_URL"].rstrip("/")

    text_summary = (OUTPUT_DIR / "message.txt").read_text(encoding="utf-8")
    meta = json.loads((OUTPUT_DIR / "meta.json").read_text(encoding="utf-8"))

    audio_url = f"{pages_base_url}/{meta['audio_filename']}"
    wait_for_url(audio_url)

    # LINE Text message จำกัดไม่เกิน 5,000 ตัวอักษร
    if len(text_summary) > 4900:
        text_summary = text_summary[:4897] + "..."

    messages = [
        {
            "type": "text",
            "text": text_summary,
        },
        {
            "type": "audio",
            "originalContentUrl": audio_url,
            "duration": meta["duration_ms"],
        },
    ]

    if len(target_ids) == 1:
        api_url = "https://api.line.me/v2/bot/message/push"
        payload = {"to": target_ids[0], "messages": messages}
    else:
        api_url = "https://api.line.me/v2/bot/message/multicast"
        payload = {"to": target_ids, "messages": messages}

    resp = requests.post(
        api_url,
        headers={
            "Authorization": f"Bearer {line_token}",
            "Content-Type": "application/json",
        },
        json=payload,
        timeout=30,
    )
    if not resp.ok:
        raise RuntimeError(f"LINE API error {resp.status_code}: {resp.text}")
    print(f"Successfully sent text + audio to {len(target_ids)} LINE user(s)!")


if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in {"generate", "send"}:
        print("Usage: python main.py [generate|send]")
        sys.exit(1)

    if sys.argv[1] == "generate":
        cmd_generate()
    else:
        cmd_send()
