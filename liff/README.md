# LIFF (placeholder)

แผน: Next.js หรือ HTML/JS + Tailwind (โหลดไวใน LINE)

หน้าที่ต้องมี:
- Dashboard: Pending / Available coin + ประวัติ ledger
- กรอก Order ID เพื่อเคลม
- Reward Catalog + แลกของรางวัล (digital/physical)

ตอนนี้ backend มี API `/api/liff/*` ให้เชื่อมต่อได้แล้ว (MVP auth ด้วย header `X-Line-User-Id`; production ต้อง verify LINE ID token)
