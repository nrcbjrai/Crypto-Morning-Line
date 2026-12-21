import asyncio
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import edge_tts
import requests
from google import genai
from google.genai import types

BKK_TZ = timezone(timedelta(hours=7))
OUTPUT_DIR = Path("output")
TTS_VOICE = os.getenv("TTS_VOICE", "th-TH-PremwadeeNeural")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")


def get_today_str() -> str:
    return datetime.now(BKK_TZ).strftime("%Y-%m-%d")


def get_thai_date_label() -> str:
    now = datetime.now(BKK_TZ)
    months = [
        "", "ม.ค.", "ก.พ.", "มี.ค.", "เม.ย.", "พ.ค.", "มิ.ย.",
        "ก.ค.", "ส.ค.", "ก.ย.", "ต.ค.", "พ.ย.", "ธ.ค.",
    ]
    return f"{now.day} {months[now.month]} {now.year + 543}"


def fetch_crypto_news() -> tuple[str, str]:
    """ใช้ Gemini + Google Search Grounding ดึงและสรุปข่าว Crypto ประจำวัน"""
    api_key = os.environ["GEMINI_API_KEY"]
    client = genai.Client(api_key=api_key)
    today_label = get_thai_date_label()
    today_iso = get_today_str()

    prompt = f"""
วันนี้วันที่ {today_label} ({today_iso})
คุณคือผู้ประกาศข่าวและนักวิเคราะห์ด้าน Cryptocurrency มืออาชีพ
จงค้นหาข่าวสารล่าสุดในรอบ 24 ชั่วโมงที่ผ่านมาเกี่ยวกับ **Cryptocurrency เท่านั้น** (เช่น ราคาและการเคลื่อนไหวของ Bitcoin, Ethereum, Altcoin เด่นๆ, ข่าว ETF, กฎระเบียบ/SEC, ตลาดคริปโตโลก และข่าวสำคัญที่นักลงทุนควรรู้)

กรุณาตอบกลับเป็น JSON เท่านั้น โดยมีโครงสร้างดังนี้ (ห้ามใส่ markdown code fence ครอบ):
{{
  "text_summary": "ข้อความสรุปข่าวสำหรับส่งอ่านใน LINE ใช้ภาษาไทยกระชับ อ่านง่าย แบ่งหัวข้อด้วยอีโมจิและ bullet points เริ่มต้นด้วยหัวข้อ '🌅 สรุปข่าว Crypto เช้าวันที่ {today_label}' ความยาวไม่เกิน 2,500 ตัวอักษร",
  "audio_script": "สคริปต์ภาษาพูดสำหรับให้ระบบอ่านออกเสียงเป็นพอดแคสต์ตอนเช้า ความยาวประมาณ 1.5 - 2 นาที ใช้ภาษาพูดที่เป็นธรรมชาติ สุภาพ อบอุ่น เริ่มต้นด้วยการทักทายตอนเช้า เช่น 'สวัสดีตอนเช้าครับ/ค่ะ มาอัปเดตข่าวคริปโตประจำวันที่ {today_label} กันค่ะ' ห้ามใส่สัญลักษณ์พิเศษ อีโมจิ bullet หรือลิงก์ URL และเขียนชื่อเหรียญหรือตัวเลขให้อ่านออกเสียงภาษาไทยได้ลื่นไหล"
}}
""".strip()

    response = client.models.generate_content(
        model=GEMINI_MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(
            tools=[types.Tool(google_search=types.GoogleSearch())],
            temperature=0.4,
        ),
    )

    raw_text = (response.text or "").strip()
    # ดึงเฉพาะบล็อก JSON กรณีโมเดลใส่คำเกริ่นหรือ ```json ครอบมา
    start_idx = raw_text.find("{")
    end_idx = raw_text.rfind("}")
    if start_idx == -1 or end_idx == -1 or end_idx <= start_idx:
        raise ValueError(f"Gemini response did not contain valid JSON:\n{raw_text}")
    raw_text = raw_text[start_idx : end_idx + 1]

    data = json.loads(raw_text)
    text_summary = data["text_summary"].strip()
    audio_script = data["audio_script"].strip()
    return text_summary, audio_script


async def synthesize_mp3(script: str, mp3_path: Path) -> None:
    communicate = edge_tts.Communicate(script, voice=TTS_VOICE, rate="+0%")
    await communicate.save(str(mp3_path))


def convert_mp3_to_m4a(mp3_path: Path, m4a_path: Path) -> int:
    """แปลง MP3 เป็น M4A (AAC) ตามข้อกำหนดของ LINE Messaging API และคืนค่า duration (ms)"""
    subprocess.run(
        [
            "ffmpeg", "-y", "-i", str(mp3_path),
            "-c:a", "aac", "-b:a", "96k",
            "-movflags", "+faststart",
            str(m4a_path),
        ],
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

    print("1/3 Fetching today's crypto news from Gemini...")
    text_summary, audio_script = fetch_crypto_news()

    print(f"2/3 Generating Thai TTS ({TTS_VOICE})...")
    asyncio.run(synthesize_mp3(audio_script, mp3_path))

    print("3/3 Converting MP3 to M4A for LINE...")
    duration_ms = convert_mp3_to_m4a(mp3_path, m4a_path)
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
    line_token = os.environ["LINE_CHANNEL_ACCESS_TOKEN"]
    line_user_id = os.environ["LINE_TARGET_USER_ID"]
    pages_base_url = os.environ["PAGES_BASE_URL"].rstrip("/")

    text_summary = (OUTPUT_DIR / "message.txt").read_text(encoding="utf-8")
    meta = json.loads((OUTPUT_DIR / "meta.json").read_text(encoding="utf-8"))

    audio_url = f"{pages_base_url}/{meta['audio_filename']}"
    wait_for_url(audio_url)

    # LINE Text message จำกัดไม่เกิน 5,000 ตัวอักษร
    if len(text_summary) > 4900:
        text_summary = text_summary[:4897] + "..."

    payload = {
        "to": line_user_id,
        "messages": [
            {
                "type": "text",
                "text": text_summary,
            },
            {
                "type": "audio",
                "originalContentUrl": audio_url,
                "duration": meta["duration_ms"],
            },
        ],
    }

    resp = requests.post(
        "https://api.line.me/v2/bot/message/push",
        headers={
            "Authorization": f"Bearer {line_token}",
            "Content-Type": "application/json",
        },
        json=payload,
        timeout=30,
    )
    if not resp.ok:
        raise RuntimeError(f"LINE Push API error {resp.status_code}: {resp.text}")
    print("Successfully sent text + audio to LINE!")


if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in {"generate", "send"}:
        print("Usage: python main.py [generate|send]")
        sys.exit(1)

    if sys.argv[1] == "generate":
        cmd_generate()
    else:
        cmd_send()
