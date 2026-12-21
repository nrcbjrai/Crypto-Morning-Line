# Crypto Morning News -> LINE (ข้อความ + เสียงอ่านฟรี 100%)

ระบบส่งข่าว **Cryptocurrency ประจำวัน** เข้า LINE อัตโนมัติทุกเช้า ~06:00 น. พร้อม **ไฟล์เสียงอ่านภาษาไทย** กดฟังบนมือถือได้ทันที

## ภาพรวมการทำงาน
1. **GitHub Actions** ปลุกสคริปต์ทุกเช้า (`05:50 น.` เวลาไทย เผื่อดีเลย์คิว ~5–10 นาที)
2. **Gemini API (`gemini-3.5-flash-lite`) + Google Search** ค้นหาข่าว Crypto ล่าสุดในรอบ 24 ชั่วโมง แล้วสร้าง:
   - ข้อความสรุปสำหรับอ่านใน LINE
   - สคริปต์ภาษาพูดสำหรับอ่านออกเสียง
3. **Edge TTS (`th-TH-PremwadeeNeural`) + FFmpeg** แปลงสคริปต์เป็นไฟล์เสียง `.m4a`
4. **GitHub Pages** โฮสต์ไฟล์ `.m4a` แบบ HTTPS ฟรี (ลบไฟล์เก่าทิ้งอัตโนมัติทุกวัน)
5. **LINE Messaging API** ส่งทั้งข้อความ + ไฟล์เสียงใน Push ครั้งเดียว (นับโควต้าแค่ 1 ข้อความ/วัน = ~30 ข้อความ/เดือน อยู่ในโควต้าฟรี 300 ข้อความ/เดือนสบาย ๆ)

---

## ขั้นตอนการตั้งค่า (ทำครั้งเดียว ~15 นาที)

### ขั้นที่ 1: ขอ Gemini API Key (ฟรี)
1. เข้า [Google AI Studio](https://aistudio.google.com/apikey)
2. กด **Create API Key** แล้วเก็บค่าไว้เป็น `GEMINI_API_KEY`

### ขั้นที่ 2: สร้าง LINE OA และเก็บ Token + User ID ของภรรยา
1. เข้า [LINE Developers Console](https://developers.line.biz/console/)
2. สร้าง Provider (เช่น `FamilyNews`) -> สร้าง Channel แบบ **Messaging API** (เช่น `ข่าวคริปโตตอนเช้า`)
3. ในแท็บ **Messaging API**:
   - เลื่อนลงไปที่ **Channel access token (long-lived)** -> กด **Issue** แล้วเก็บไว้เป็น `LINE_CHANNEL_ACCESS_TOKEN`
   - สแกน **QR Code** เพื่อให้ **มือถือภรรยาแอดเพื่อน** บอทนี้ไว้
4. หา **User ID ของภรรยา (`LINE_TARGET_USER_ID`)**:
   - วิธีที่ง่ายสุด: เปิดเว็บ [webhook.site](https://webhook.site/) คัดลอก URL ไปวางในช่อง **Webhook URL** ของ LINE Developers -> เปิด **Use webhook**
   - ให้ภรรยาส่งข้อความอะไรก็ได้ (เช่น `สวัสดี`) เข้ามาในแชทบอท
   - กลับมาดูที่ webhook.site จะเห็น JSON ที่มี `"userId": "Uxxxxxxxxxxxx..."` -> เก็บค่านี้ไว้เป็น `LINE_TARGET_USER_ID` (ได้แล้วปิด Webhook ทิ้งได้เลย)

### ขั้นที่ 3: อัปโหลดขึ้น GitHub และเปิด GitHub Pages
1. สร้าง Repository ใหม่บน GitHub (แนะนำเป็น **Public** เพื่อให้ใช้ GitHub Pages ฟรีได้; ตัวโค้ดไม่มีรหัสลับใด ๆ เพราะเก็บไว้ใน Secrets ทั้งหมด)
2. Push โฟลเดอร์นี้ขึ้น GitHub
3. ไปที่ **Settings -> Secrets and variables -> Actions -> New repository secret** แล้วเพิ่ม 3 ตัวนี้:
   - `GEMINI_API_KEY`
   - `LINE_CHANNEL_ACCESS_TOKEN`
   - `LINE_TARGET_USER_ID`
4. ไปที่ **Settings -> Pages**:
   - หลังกดรันครั้งแรกแล้ว GitHub จะสร้าง branch ชื่อ `gh-pages` ให้เอง
   - ให้เลือก **Source: Deploy from a branch** -> เลือก branch **`gh-pages`** / folder **`/ (root)`** แล้วกด Save

### ขั้นที่ 4: ทดสอบรันทันที
1. ไปที่แท็บ **Actions** -> เลือก **Daily Crypto Morning News (LINE)**
2. กดปุ่ม **Run workflow** (ครั้งแรกอาจใช้เวลารอ GitHub Pages เปิดใช้งาน ~1 นาที)
3. เช็คใน LINE มือถือภรรยา จะได้รับทั้ง **ข้อความสรุป** และ **ไฟล์เสียงกดฟังได้เลย** ครับ!

---

## การปรับแต่งเพิ่มเติม
- **เปลี่ยนเสียงอ่าน:** แก้ `TTS_VOICE` ใน `.github/workflows/daily-crypto-news.yml` เป็น `th-TH-NiwatNeural` (เสียงผู้ชาย) หรือ `th-TH-PremwadeeNeural` (เสียงผู้หญิง)
- **ปรับสไตล์ข่าว / ความยาว:** แก้ Prompt ในฟังก์ชัน `fetch_crypto_news()` ในไฟล์ `main.py`
