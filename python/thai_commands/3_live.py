"""ขั้นที่ 3: ทดสอบสดด้วยไมค์คอมพิวเตอร์ (ตรรกะตัดสินใจเหมือน kws_main.cc)

    python 3_live.py
    python 3_live.py --threshold 0.8 --device 1
    python 3_live.py --wav test.wav        # ทดสอบกับไฟล์ 16 kHz mono 16-bit แทนไมค์
"""
import argparse
import collections
import queue

import numpy as np

import kws_common as kc

HOP = 4800                         # 300 ms = KWS_HOP_BLOCKS
SMOOTH, REFRACTORY = 3, 3          # = KWS_SMOOTH_WINDOW, KWS_REFRACTORY_HOPS


def mic_hops(device):
    import sounddevice as sd
    kc.check_mic(sd, device)
    q = queue.Queue()
    with sd.InputStream(samplerate=kc.SAMPLE_RATE, channels=1, dtype="int16", blocksize=HOP, device=device,
                        callback=lambda data, frames, t, status: q.put(data[:, 0].copy())):
        while True:
            try:
                yield q.get(timeout=0.5)      # timeout ทำให้ Ctrl+C ใช้ได้บน Windows
            except queue.Empty:
                pass


def wav_hops(path):
    pcm = kc.read_wav(path)
    for i in range(0, len(pcm) - HOP + 1, HOP):
        yield pcm[i:i + HOP]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", type=kc.Path, default=kc.ARTIFACTS / "model_int8.tflite")
    ap.add_argument("--threshold", type=float, default=0.70)
    ap.add_argument("--device", type=int)
    ap.add_argument("--wav", type=kc.Path)
    args = ap.parse_args()
    if not args.model.exists():
        raise SystemExit(f"ยังไม่มี {args.model} ให้รัน python 2_train.py ก่อน")

    model = kc.Model(args.model)
    ring = np.zeros(0, dtype=np.int16)
    history = collections.deque(maxlen=SMOOTH)
    refractory, seconds = 0, 0.0
    print("พูดได้เลย:", " / ".join(kc.COMMANDS.values()), "  (Ctrl+C เพื่อหยุด)")
    try:
        for hop in (wav_hops(args.wav) if args.wav else mic_hops(args.device)):
            seconds += HOP / kc.SAMPLE_RATE
            ring = np.concatenate([ring, hop])[-kc.CLIP_SAMPLES:]
            if len(ring) < kc.CLIP_SAMPLES:
                continue
            history.append(model.predict(kc.log_mel(ring)))
            avg = np.mean(history, axis=0)
            top = int(np.argmax(avg))
            label = kc.LABELS[top]
            if refractory:
                refractory -= 1
            elif label in kc.COMMANDS and avg[top] >= args.threshold:
                refractory = REFRACTORY
                print(f"[{seconds:6.1f}s] {label:<9} {kc.THAI[label]}  ({avg[top]:.0%})")
    except KeyboardInterrupt:
        print("\nจบการทดสอบ")


if __name__ == "__main__":
    kc.run(main)
