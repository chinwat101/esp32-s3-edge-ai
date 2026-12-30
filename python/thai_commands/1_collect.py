"""ขั้นที่ 1: อัดเสียงคำสั่งไทย 5 คำด้วยไมค์คอมพิวเตอร์

    python 1_collect.py --speaker me --session s01               # 5 คำ คำละ 30 ครั้ง (โจทย์ Assignment #2)
    python 1_collect.py --speaker me --session s01 --extras      # เสียงเงียบและคำอื่น (ใช้ตอนเทรน)
    python 1_collect.py --speaker me --session s01 --labels stop # อัดเฉพาะบางคำ
    python 1_collect.py --count                                  # ดูว่าอัดไปกี่ไฟล์แล้ว
    python 1_collect.py --list-devices                           # ดูหมายเลขไมค์

--takes คือจำนวนเป้าหมายของ speaker+session นั้น รันซ้ำแล้วจะอัดต่อเฉพาะที่ยังขาด
"""
import argparse
import re
import time

import numpy as np

import kws_common as kc

RECORD_SECONDS = 2.0
SETTLE_SECONDS = 0.15          # ทิ้งช่วงแรกที่ไมค์เพิ่งเปิด
MIN_DBFS, PEAK_LIMIT = -40.0, 32000    # MIN_DBFS เทียบกับ 100 ms ที่ดังที่สุด
MIN_ABOVE_NOISE = 10.0                 # คำพูดต้องดังกว่าเสียงรอบข้างอย่างน้อยกี่ dB


def existing(root, label, prefix):
    return sorted((root / label).glob(f"{prefix}_[0-9]*.wav"))


def show_counts(root):
    print(f"\nจำนวนไฟล์ใน {root}")
    for label in kc.LABELS:
        n = len(list((root / label).glob("*.wav")))
        need = "" if n >= 30 else f"   (ขาดอีก {30 - n})"
        print(f"  {label:<10} {n:4d}  {kc.THAI[label]}{need}")


def problem(raw, clip, label):
    """raw = เสียงที่อัดทั้งหมด, clip = 1.0 วินาทีที่ตัดมา คืนเหตุผลที่ไม่ควรบันทึก หรือ None"""
    if abs(clip.astype(int)).max() >= PEAK_LIMIT:
        return "เสียงดังเกินไปจนแตก ให้ถอยห่างจากไมค์หรือลดระดับไมค์"
    if not clip.any():
        return "ไม่มีสัญญาณจากไมค์เลย ให้ตรวจสิทธิ์และเลือกไมค์ด้วย --device"
    if label != "_silence_":
        speech = kc.frame_levels(clip).max()
        if speech < MIN_DBFS:
            return "เสียงเบาเกินไป ให้พูดดังขึ้นหรือเข้าใกล้ไมค์"
        if speech - np.percentile(kc.frame_levels(raw), 10) < MIN_ABOVE_NOISE:
            return "แยกคำพูดจากเสียงรอบข้างไม่ได้ ให้พูดหลังเห็น >>> พูด หรือลดเสียงรบกวน"
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--speaker", default="me", help="ชื่อผู้พูด (อังกฤษ/ตัวเลข/-)")
    ap.add_argument("--session", default="s01", help="รอบการอัด เปลี่ยนเมื่อเปลี่ยนห้องหรือวัน เช่น s02")
    ap.add_argument("--labels", nargs="+", choices=kc.LABELS, help="อัดเฉพาะ label ที่ระบุ")
    ap.add_argument("--extras", action="store_true", help="อัด _silence_ และ _unknown_")
    ap.add_argument("--takes", type=int, default=30)
    ap.add_argument("--device", type=int, help="หมายเลขไมค์จาก --list-devices")
    ap.add_argument("--out", type=kc.Path, default=kc.DATASET)
    ap.add_argument("--count", action="store_true")
    ap.add_argument("--list-devices", action="store_true")
    args = ap.parse_args()

    if args.count:
        show_counts(args.out)
        return
    for name in ("speaker", "session"):
        if not re.fullmatch(r"[A-Za-z0-9-]+", getattr(args, name)):
            ap.error(f"--{name} ใช้ได้เฉพาะ A-Z a-z 0-9 และ -")

    import sounddevice as sd
    if args.list_devices:
        print("ไมค์ที่ใช้ได้ (ไม่ใส่ --device = ไมค์เริ่มต้นของ Windows)")
        for i, name in kc.usable_mics(sd):
            print(f"  {i:3d}  {name}")
        return
    kc.check_mic(sd, args.device)

    labels = args.labels or (list(kc.EXTRAS) if args.extras else list(kc.COMMANDS))
    prefix = f"{args.session}_{args.speaker}_pc"
    print("พูดหลังเห็นคำว่า >>> พูด   |   กด Ctrl+C เพื่อหยุด แล้วรันคำสั่งเดิมเพื่ออัดต่อได้")
    try:
        for label in labels:
            say = kc.COMMANDS.get(label) or kc.EXTRAS[label]
            files = existing(args.out, label, prefix)
            done = len(files)
            index = int(files[-1].stem.rsplit("_", 1)[1]) + 1 if files else 0
            print(f"\n=== {label}: {say}  (มีแล้ว {done}/{args.takes}) ===")
            if label == "_silence_" and done < args.takes:
                input("  อยู่เงียบ ๆ แล้วกด Enter ครั้งเดียว ระบบจะอัดต่อเนื่อง ")
            while done < args.takes:
                if label != "_silence_":
                    input(f"  [{done + 1}/{args.takes}] กด Enter แล้วพูด ")
                    time.sleep(0.2)            # ไม่ให้เสียงกดปุ่มติดมา
                rec = sd.rec(int((RECORD_SECONDS + SETTLE_SECONDS) * kc.SAMPLE_RATE), samplerate=kc.SAMPLE_RATE,
                             channels=1, dtype="int16", device=args.device)
                if label != "_silence_":
                    time.sleep(SETTLE_SECONDS)
                    print("      >>> พูด", flush=True)
                sd.wait()
                raw = rec[int(SETTLE_SECONDS * kc.SAMPLE_RATE):, 0]
                clip = kc.loudest_second(raw)
                why = problem(raw, clip, label)
                if why:
                    print(f"      ไม่บันทึก: {why}")
                    if label == "_silence_":
                        input("      แก้ไขแล้วกด Enter ")
                    continue
                path = args.out / label / f"{prefix}_{index:04d}.wav"
                kc.write_wav(path, clip)
                print(f"      บันทึก {path.name}  ({kc.frame_levels(clip).max():.0f} dBFS)")
                index += 1
                done += 1
    except KeyboardInterrupt:
        print("\nหยุดอัด")
    show_counts(args.out)


if __name__ == "__main__":
    kc.run(main)
