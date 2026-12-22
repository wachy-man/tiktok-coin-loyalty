# Backend (FastAPI) - TikTok Coin Loyalty

## Dev setup (local)
```powershell
cd D:\Project\tiktok_coin_loyalty\backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
# แก้ .env ให้ใช้ SQLite ตอน dev:
# DATABASE_URL=sqlite:///./local.db
uvicorn app.main:app --reload --port 8000
```

เปิดเช็ค: `http://localhost:8000/health`

## Endpoint หลัก
- `POST /webhook/line` - รับ LINE webhook (ตรวจ signature, รับลิงก์ TikTok, สร้าง link_jobs, ตอบด้วย Reply Token)
- `GET /api/worker/next-job?worker_id=...` - Worker ดึงงานถัดไป (ต้องส่ง `X-Worker-Api-Key`)
- `POST /api/worker/complete-job` - Worker ส่งผลลิงก์กลับ (ต้องส่ง `X-Worker-Api-Key`)
- `POST /api/worker/sync-orders` - Worker ซิงก์ออเดอร์ (ต้องส่ง `X-Worker-Api-Key`)
- `GET /api/liff/me` / `claim-order` / `rewards` / `redeem` - สำหรับ LIFF (MVP auth: `X-Line-User-Id`)

## Deploy ฟรี (แนะนำเริ่มต้น)
1. สร้าง Postgres ฟรีที่ Neon แล้วคัดลอก `DATABASE_URL`
2. Push โปรเจกต์ขึ้น GitHub
3. สร้าง Render Web Service (Free) ชี้ไปที่ repo โฟลเดอร์ `backend`
   - Build: `pip install -r requirements.txt`
   - Start: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
4. ตั้งค่า Environment Variables ตาม `.env.example` (ห้ามใส่ secret ในโค้ด)
5. ตั้ง LINE Webhook URL เป็น `https://<your-app>.onrender.com/webhook/line`
6. (กันหลับ) ใช้ UptimeRobot ยิง `GET /health` ทุก 5 นาที

> หมายเหตุ: แผนฟรีของ Render อาจหลับเมื่อไม่มีการใช้งาน ทำให้ webhook ตอบช้าบ้างครั้งแรก
