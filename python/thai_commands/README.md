# คำสั่งเสียงไทย 5 คำ (Assignment #2)

ใช้แทน `robotos-kws` สำหรับ 5 คำนี้ ไม่ต้องติดตั้ง `robotos_edge`

| label | คำพูด | สี LED และหน้าจอบนบอร์ด |
|---|---|---|
| `forward` | เดินหน้า | เขียว |
| `backward` | ถอยหลัง | น้ำเงิน |
| `left` | เลี้ยวซ้าย | เหลือง |
| `right` | เลี้ยวขวา | ม่วง |
| `stop` | หยุด | แดง |

มีอีก 2 คลาสไว้กันโมเดลทายมั่ว: `_silence_` (เงียบ) และ `_unknown_` (คำอื่น)

## ติดตั้ง (ครั้งเดียว, Python 3.11)

```powershell
cd C:\Users\oomsi\Downloads\kmutt-nd69-week08\python\thai_commands
uv venv --python 3.11 .venv
uv pip install --python .venv\Scripts\python.exe -r requirements.txt
```

เครื่องที่ไม่มี `uv` ให้ใช้ `py -3.11 -m venv .venv` แล้ว `.\.venv\Scripts\python.exe -m pip install -r requirements.txt`

## ใช้งาน

```powershell
.\.venv\Scripts\python.exe 1_collect.py --speaker me --session s01            # 5 คำ x 30 = 150 ไฟล์
.\.venv\Scripts\python.exe 1_collect.py --speaker me --session s01 --extras   # เงียบ + คำอื่น อย่างละ 30
.\.venv\Scripts\python.exe 1_collect.py --count                               # ตรวจจำนวน
.\.venv\Scripts\python.exe 2_train.py                                         # เทรน + artifacts/report.md
.\.venv\Scripts\python.exe 3_live.py                                          # ทดสอบสดด้วยไมค์คอม
.\.venv\Scripts\python.exe 2_train.py --export-only                           # เขียนโมเดลลงเฟิร์มแวร์
```

ถ้าไมค์เริ่มต้นใช้ไม่ได้ ให้ดูหมายเลขด้วย `1_collect.py --list-devices` แล้วเพิ่ม `--device <หมายเลข>`

ไฟล์เสียงอยู่ที่ `dataset/<label>/<session>_<speaker>_pc_<เลข>.wav` (16 kHz, mono, 16-bit, 1.0 วินาที)
ซึ่งเป็นรูปแบบเดียวกับที่คู่มือ Week 08 กำหนด

## ให้ผลดีขึ้น

- อัดอย่างน้อย 3 session (`s01`, `s02`, `s03`) ต่างห้องหรือต่างวัน และชวนคนอื่นมาอัดด้วย
- `_unknown_` ให้ใส่คำที่เสียงคล้ายคำสั่ง เช่น เดินเล่น ถอยไป ซ้ายมือ ขวามือ หยิบ
- `2_train.py` ใส่เสียงพื้นหลังระดับที่บอร์ดได้ยิน (-70 ถึง -38 dBFS) และสุ่มลักษณะเสียงไมค์ให้เอง เพราะไมค์บนบอร์ดไม่เหมือนไมค์คอม
- ใน `report.md` ให้ดูบรรทัด "เมื่อใส่เสียงพื้นหลังระดับบอร์ด" เพราะใกล้กับการใช้งานบนบอร์ดมากกว่า

## ลงบอร์ด es3c28p (ESP-IDF 6.1)

รันต่อจากโฟลเดอร์นี้ทีละบรรทัด แล้วเปลี่ยน `COM13` เป็นพอร์ตของบอร์ด

```powershell
.\.venv\Scripts\python.exe 2_train.py --export-only
. C:\Espressif\tools\Microsoft.v6.1.PowerShell_profile.ps1
cd ..\..\firmware\kws-inference
idf.py -B C:\kwsb -p COM13 build flash monitor
```

วิธีหาพอร์ต วิธีเช็กว่าสำเร็จ และวิธีแก้ error อยู่ใน [README ของเฟิร์มแวร์](../../firmware/kws-inference/README.md#ลงบอร์ด)
