# บอทจัดอันดับ reddit ปลอม (Chef's Kitchen)

บอทนี้ดูโหวต (ปุ่มลูกศรขึ้น) ของทุกโพสต์ในห้อง **posts** แล้วทำอันดับให้อัตโนมัติ
ทำงานบน **GitHub (ออนไลน์ฟรี)** ไม่ต้องเปิดคอมทิ้งไว้

| ห้อง | แสดงอะไร |
|---|---|
| hot | โพสต์ที่ได้โหวตเพิ่มเยอะใน 6 ชม. ล่าสุด (กำลังมาแรง) + โพสต์ใหม่ได้แต้มเพิ่มนิดหน่อย |
| top-today | โหวตเยอะสุดใน 24 ชม. |
| top-week | โหวตเยอะสุดใน 7 วัน |
| top-month | โหวตเยอะสุดใน 30 วัน |
| top-year | โหวตเยอะสุดใน 365 วัน |
| top-all-time | โหวตเยอะสุดตลอดกาล |
| hall-of-fame | Chef เลือกเองคนเดียว (บอทไม่โพสต์ห้องนี้ ปิดไว้ใน config: `hall_of_fame_enabled: false`) |

- อันดับ 1 อยู่บนสุด (ดีที่สุด) แล้วไล่ลงไป
- hot แสดง 25 อันดับ ห้อง top ทุกห้องแสดง 100 อันดับ (แบ่งเป็นข้อความละ 25: 1–25, 26–50, 51–75, 76–100 ข้อความใหม่จะขึ้นเมื่อมีโพสต์ที่มีโหวตพอ)
- บอทจะ **แก้ข้อความเดิม** ไม่โพสต์ใหม่ เลยไม่มีวันซ้ำ
- อัปเดตประมาณ **ทุก 10 นาที** (บางทีช้ากว่านิดหน่อยตอน GitHub คนเยอะ)

## ตั้งค่าครั้งแรก (ทำครั้งเดียว)

### 1. สร้างบอทใน Discord
1. ไปที่ https://discord.com/developers/applications กด **New Application** ตั้งชื่อ เช่น `Chef Ranker`
2. แท็บ **Bot** → กด **Reset Token** → กด **Copy** (เก็บไว้ก่อน **ห้ามส่งให้ใคร**)
3. แท็บ **OAuth2** → **URL Generator**
   - ช่อง Scopes ติ๊ก **bot**
   - ช่อง Bot Permissions ติ๊ก **View Channels**, **Send Messages**, **Embed Links**, **Read Message History**
   - ก๊อปลิงก์ด้านล่าง เปิดในเบราว์เซอร์ เลือก **Chef's Kitchen** → **Authorize**

### 2. อัปขึ้น GitHub
1. เปิด **GitHub Desktop** → File → **Add local repository** → เลือกโฟลเดอร์ `G:\game\chef_kitchen_bot`
2. กด **Publish repository**
   - **เอาติ๊ก "Keep this code private" ออก** (ต้องเป็น public ถึงจะฟรีไม่จำกัด)
   - ไม่ต้องห่วง token ไม่ได้อยู่ในโค้ด (ไฟล์ `.env` ไม่ถูกอัปขึ้นไป)

### 3. ใส่ token ใน GitHub (ที่ซ่อนไว้ คนอื่นมองไม่เห็น)
1. เปิดหน้า repo บนเว็บ github.com → **Settings** → **Secrets and variables** → **Actions**
2. กด **New repository secret**
   - Name: `DISCORD_TOKEN`
   - Secret: วาง token จากข้อ 1
   - กด **Add secret**

### 4. เริ่มทำงาน
1. ในหน้า repo กดแท็บ **Actions** (ถ้ามีปุ่มให้เปิด workflows ให้กดเปิด)
2. เลือก **Update rankings** → **Run workflow** เพื่อทดสอบรอบแรก
3. หลังจากนั้นมันจะทำงานเองทุก 10 นาที

### 5. ให้บอทพิมพ์ในห้องอันดับได้
หมวด reddit ปลอม ปิดไม่ให้คนพิมพ์ ต้องเปิดให้บอท:
คลิกขวาหมวด **reddit ปลอม** → Edit Category → Permissions → กด + เพิ่มบอท →
เปิด ✓ ให้ **Send Messages**, **Embed Links**, **Read Message History** → Save

## ปรับได้ใน `config.json`

แก้แล้วกด Commit + Push ใน GitHub Desktop

- `board_size` แสดงกี่อันดับ (ตอนนี้ 100)
- `board_size_overrides` จำนวนอันดับเฉพาะบางห้อง (ตอนนี้ `hot` = 25)
- `hall_of_fame_enabled` ให้บอทโพสต์ hall-of-fame อัตโนมัติไหม (ตอนนี้ปิด: Chef เลือกเอง)
- `hall_of_fame_votes` ถ้าเปิด กี่โหวตถึงจะเข้า hall-of-fame (ค่าเริ่มต้น 5)
- `count_all_reactions` ตอนนี้ `true` = กดรีแอคอีโมจิอะไรก็นับเป็น 1 โหวต (คนเดียวกดหลายอีโมจิ = 1 โหวต บอทไม่นับ)
- `vote_emoji` ใช้เฉพาะตอน `count_all_reactions` เป็น `false` (นับแค่อีโมจินี้)
- ถ้าเปลี่ยนชื่อห้องหรือหมวดใน Discord ต้องแก้ชื่อในไฟล์นี้ให้ตรงด้วย

## มีปัญหา

ในแท็บ **Actions** กดรอบที่มีกากบาทแดง → กด **Update the boards** จะเห็นว่าบอทหาห้องไม่เจอ หรือไม่มีสิทธิ์พิมพ์ห้องไหน

## รันบนคอมแทน (ไม่จำเป็น)

ใส่ token ในไฟล์ `.env` แล้วดับเบิลคลิก `run.bat` (บอทจะทำงานตอนคอมเปิดเท่านั้น)
