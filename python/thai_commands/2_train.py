"""ขั้นที่ 2: เทรนโมเดล ย่อเป็น int8 และวัดผล

    python 2_train.py              # เทรนจาก dataset/ ผลอยู่ใน artifacts/
    python 2_train.py --export     # เทรน แล้วเขียนโมเดลลงโฟลเดอร์เฟิร์มแวร์ด้วย
    python 2_train.py --export-only   # ใช้โมเดลที่เทรนไว้แล้ว
"""
import argparse
import collections
import json
import warnings

import numpy as np

import kws_common as kc

SUPPORTED_OPS = {"CONV_2D", "DEPTHWISE_CONV_2D", "FULLY_CONNECTED", "MEAN", "SOFTMAX", "RESHAPE"}   # ใน kws_main.cc


def split_clips(clips, rng):
    """แบ่ง train/val/test แยกตาม session+ผู้พูดถ้ามีพอ ไม่งั้นสุ่มรายไฟล์"""
    by_label = collections.defaultdict(lambda: collections.defaultdict(list))
    for clip in clips:
        by_label[clip[1]][clip[2]].append(clip)
    common = sorted(set.intersection(*(set(g) for g in by_label.values())))
    parts = {"train": [], "val": [], "test": []}
    if len(common) >= 3:
        rng.shuffle(common)
        size = collections.Counter(c[2] for c in clips)
        common.sort(key=lambda g: size[g])         # session เล็กไปทดสอบ session ใหญ่ไว้เทรน
        n = max(1, round(len(common) * 0.15))
        where = {g: "test" for g in common[:n]} | {g: "val" for g in common[n:2 * n]}
        for clip in clips:
            parts[where.get(clip[2], "train")].append(clip)
        return parts, "group"
    for groups in by_label.values():
        items = [c for g in sorted(groups) for c in groups[g]]
        rng.shuffle(items)
        n = max(1, round(len(items) * 0.15))
        parts["test"] += items[:n]
        parts["val"] += items[n:2 * n]
        parts["train"] += items[2 * n:]
    return parts, "random"


def mic_curve(n, rng):
    """การตอบสนองความถี่แบบสุ่ม ±6 dB เลียนแบบไมค์คนละตัว (ไมค์คอมกับไมค์บนบอร์ดเสียงไม่เหมือนกัน)"""
    freq = np.log(np.fft.rfftfreq(n, 1 / kc.SAMPLE_RATE) + 50)
    knots = np.log(np.array([0, 150, 400, 1000, 2500, 5000, 8000]) + 50)
    return 10 ** (np.interp(freq, knots, rng.uniform(-6, 6, len(knots))) / 20)


def room_noise(n, rng):
    """เสียงพื้นหลังสังเคราะห์ (rms = 1) ตั้งแต่เสียงซ่าถึงเสียงทุ้มแบบพัดลม/แอร์ บางครั้งมีเสียงฮัม 50 Hz"""
    freq = np.fft.rfftfreq(n, 1 / kc.SAMPLE_RATE)
    shape = (np.maximum(freq, 40) / 1000) ** (-rng.uniform(0, 2) / 2) * mic_curve(n, rng)
    x = np.fft.irfft((rng.normal(size=len(freq)) + 1j * rng.normal(size=len(freq))) * shape, n)
    x /= np.std(x)
    if rng.random() < 0.3:
        t = np.arange(n) / kc.SAMPLE_RATE
        hum = sum(rng.uniform(0, 1) * np.sin(2 * np.pi * 50 * k * t + rng.uniform(0, 2 * np.pi)) for k in (1, 2, 3, 4, 6))
        x += hum / np.std(hum) * rng.uniform(0.2, 1.5)
    return x / np.std(x)


def augment(pcm, label, rng):
    """เลื่อนเวลา ±200 ms, เปลี่ยนเสียงไมค์, ปรับความดัง และใส่เสียงพื้นหลังระดับที่บอร์ดได้ยินจริง

    บอร์ดได้ยินเสียงพื้นหลังราว -55 ถึง -43 dBFS แต่ไมค์คอมที่ตัดเสียงรบกวนให้ได้ต่ำถึง -85 dBFS
    ถ้าไม่ใส่เสียงพื้นหลังตอนเทรน โมเดลจะทายผิดบนบอร์ด แม้ผลทดสอบบนคอมจะดี
    """
    shift = int(rng.integers(-3200, 3201))
    pcm = pcm - pcm.mean()
    x = np.zeros(kc.CLIP_SAMPLES)
    if shift >= 0:
        x[shift:] = pcm[:kc.CLIP_SAMPLES - shift]
    else:
        x[:shift] = pcm[-shift:]
    x = np.fft.irfft(np.fft.rfft(x) * mic_curve(kc.CLIP_SAMPLES, rng), kc.CLIP_SAMPLES) * 10 ** (rng.uniform(-8, 6) / 20)
    level = rng.uniform(-70, -38)
    if label != "_silence_":
        level = min(level, kc.frame_levels(x).max() - 6)       # คำพูดต้องดังกว่าเสียงพื้นหลังอย่างน้อย 6 dB
    x += room_noise(kc.CLIP_SAMPLES, rng) * 32768 * 10 ** (level / 20)
    return np.clip(np.rint(x), -32768, 32767).astype(np.int16)


def build_model():
    from tensorflow import keras
    L = keras.layers                               # momentum 0.9: ข้อมูลน้อย ค่าเฉลี่ยต้องปรับตามให้ทัน
    inp = keras.Input((kc.NUM_FRAMES, kc.NUM_MEL, 1))
    x = L.Conv2D(32, (5, 3), strides=2, padding="same", use_bias=False)(inp)
    x = L.ReLU()(L.BatchNormalization(momentum=0.9)(x))
    for _ in range(3):
        x = L.DepthwiseConv2D(3, padding="same", use_bias=False)(x)
        x = L.ReLU()(L.BatchNormalization(momentum=0.9)(x))
        x = L.Conv2D(32, 1, use_bias=False)(x)
        x = L.ReLU()(L.BatchNormalization(momentum=0.9)(x))
    x = L.Dropout(0.2)(L.GlobalAveragePooling2D()(x))
    return keras.Model(inp, L.Dense(len(kc.LABELS), activation="softmax")(x))


def to_int8(model, x_train, rng):
    import tensorflow as tf
    sample = x_train[rng.permutation(len(x_train))[:300]]
    conv = tf.lite.TFLiteConverter.from_keras_model(model)
    conv.optimizations = [tf.lite.Optimize.DEFAULT]
    conv.representative_dataset = lambda: ([s[None]] for s in sample)
    conv.target_spec.supported_ops = [tf.lite.OpsSet.TFLITE_BUILTINS_INT8]
    conv.inference_input_type = conv.inference_output_type = tf.int8
    return conv.convert()


def op_names(tflite):
    import tensorflow as tf
    it = tf.lite.Interpreter(
        model_content=tflite,
        experimental_op_resolver_type=tf.lite.experimental.OpResolverType.BUILTIN_WITHOUT_DEFAULT_DELEGATES)
    return {op["op_name"] for op in it._get_ops_details()} - {"DELEGATE"}


def write_report(path, model, parts, how):
    test = [(kc.read_clip(wav), label) for wav, label, _ in parts["test"]]

    def confusion(clips):
        m = np.zeros((len(kc.LABELS), len(kc.LABELS)), dtype=int)
        for pcm, label in clips:
            m[kc.LABELS.index(label), int(np.argmax(model.predict(kc.log_mel(pcm))))] += 1
        return m

    rng = np.random.default_rng(0)
    matrix = confusion(test)
    noisy = confusion([(augment(x, label, rng), label) for x, label in test for _ in range(10)])
    lines = ["# ผลทดสอบโมเดล int8", "",
             f"- ความแม่นยำบนชุด test: **{matrix.trace() / matrix.sum():.1%}** ({matrix.trace()}/{matrix.sum()} ไฟล์)",
             f"- ชุดเดียวกันเมื่อใส่เสียงพื้นหลังระดับบอร์ด: **{noisy.trace() / noisy.sum():.1%}** (จำลองไฟล์ละ 10 แบบ)",
             f"- จำนวนไฟล์: train {len(parts['train'])}, val {len(parts['val'])}, test {len(test)}"]
    if how == "random":
        lines.append("- แบ่งข้อมูลแบบสุ่มรายไฟล์ เพราะมีไม่ถึง 3 session ตัวเลขนี้จึง **ดีเกินจริงได้**")
    else:
        lines.append("- ชุด test มาจาก session ที่ไม่ได้ใช้เทรน")
    lines += ["", "ตารางของชุด test ที่ไม่ใส่เสียงพื้นหลัง แถว = คำจริง, คอลัมน์ = คำที่โมเดลทาย", "",
              "| | " + " | ".join(kc.LABELS) + " | ถูก |", "|---" * (len(kc.LABELS) + 2) + "|"]
    for label, row in zip(kc.LABELS, matrix):
        lines.append(f"| {label} {kc.THAI[label]} | " + " | ".join(map(str, row))
                     + f" | {row[kc.LABELS.index(label)] / max(row.sum(), 1):.0%} |")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


def export(model_path, out_dir):
    """เขียน model_data.cc และ kws_labels.h (สองไฟล์นี้ต้องมาจากโมเดลเดียวกันเสมอ)"""
    data = model_path.read_bytes()
    kc.Model(model_path)                               # ตรวจว่าจำนวนคลาสตรงกับ LABELS
    if not out_dir.is_dir():
        raise SystemExit(f"ไม่พบโฟลเดอร์เฟิร์มแวร์ {out_dir}")
    rows = ["  " + " ".join(f"0x{b:02x}," for b in data[i:i + 12]) for i in range(0, len(data), 12)]
    (out_dir / "model_data.cc").write_text(
        "// Generated by python/thai_commands/2_train.py - do not edit by hand.\n\n"
        "// extern first: in C++ a namespace-scope const would otherwise have internal linkage.\n"
        "extern const unsigned char g_kws_model[];\nextern const unsigned int g_kws_model_len;\n\n"
        "alignas(16) const unsigned char g_kws_model[] = {\n" + "\n".join(rows)
        + f"\n}};\nconst unsigned int g_kws_model_len = {len(data)};\n", encoding="utf-8")
    names = ",\n".join(f'    "{label}"' for label in kc.LABELS)
    (out_dir / "kws_labels.h").write_text(
        "// Generated by python/thai_commands/2_train.py - do not edit by hand.\n#pragma once\n\n"
        f"#define KWS_NUM_LABELS {len(kc.LABELS)}\n"
        f"#define KWS_LABEL_SILENCE {kc.LABELS.index('_silence_')}\n"
        f"#define KWS_LABEL_UNKNOWN {kc.LABELS.index('_unknown_')}\n\n"
        f"static const char *const kKwsLabels[KWS_NUM_LABELS] = {{\n{names}\n}};\n", encoding="utf-8")
    print(f"\nเขียน model_data.cc ({len(data)} bytes) และ kws_labels.h ลง {out_dir}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=kc.Path, default=kc.DATASET)
    ap.add_argument("--out", type=kc.Path, default=kc.ARTIFACTS)
    ap.add_argument("--epochs", type=int, default=60)
    ap.add_argument("--augment", type=int, default=8, help="จำนวนสำเนาดัดแปลงต่อเสียง 1 ไฟล์")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--export", action="store_true", help="เขียนโมเดลลงเฟิร์มแวร์หลังเทรน")
    ap.add_argument("--export-only", action="store_true")
    ap.add_argument("--firmware", type=kc.Path, default=kc.FIRMWARE_MAIN)
    args = ap.parse_args()
    model_path = args.out / "model_int8.tflite"

    if args.export_only:
        if not model_path.exists():
            raise SystemExit(f"ยังไม่มี {model_path} ให้รัน python 2_train.py ก่อน")
        export(model_path, args.firmware)
        return

    clips = kc.scan_dataset(args.data)
    counts = collections.Counter(label for _, label, _ in clips)
    for label in kc.LABELS:
        print(f"  {label:<10} {counts[label]:4d}  {kc.THAI[label]}")
    short = [label for label in kc.LABELS if counts[label] < 10]
    if short:
        raise SystemExit("ข้อมูลไม่พอ ต้องมีอย่างน้อย 10 ไฟล์ต่อ label (แนะนำ 30+): " + ", ".join(short)
                         + "\nถ้าขาด _silence_ / _unknown_ ให้รัน: python 1_collect.py --extras")

    import tensorflow as tf
    warnings.filterwarnings("ignore", module="tensorflow")
    tf.keras.utils.set_random_seed(args.seed)
    rng = np.random.default_rng(args.seed)
    parts, how = split_clips(clips, rng)

    def load(part, copies):
        items = [(kc.read_clip(p), label) for p, label, _ in part]
        items += [(augment(x, label, rng), label) for x, label in items for _ in range(copies)]
        return [(x, kc.LABELS.index(label)) for x, label in items]

    def arrays(items):
        return (np.stack([kc.log_mel(x) for x, _ in items])[..., None],
                np.array([y for _, y in items]))

    (x_train, y_train), (x_val, y_val) = arrays(load(parts["train"], args.augment)), arrays(load(parts["val"], 3))
    n = np.bincount(y_train, minlength=len(kc.LABELS))
    print(f"\nเทรนด้วย {len(x_train)} ตัวอย่าง (รวมที่ดัดแปลง), ตรวจด้วย {len(x_val)}")

    model = build_model()
    model.compile("adam", "sparse_categorical_crossentropy", metrics=["accuracy"])
    model.fit(x_train, y_train, validation_data=(x_val, y_val), epochs=args.epochs, batch_size=32, verbose=2,
              class_weight={i: len(y_train) / (len(n) * c) for i, c in enumerate(n)},
              callbacks=[tf.keras.callbacks.EarlyStopping("val_loss", patience=12, restore_best_weights=True),
                         tf.keras.callbacks.ReduceLROnPlateau("val_loss", factor=0.5, patience=5)])

    tflite = to_int8(model, x_train, rng)
    extra = op_names(tflite) - SUPPORTED_OPS
    if extra:
        raise SystemExit(f"โมเดลใช้ op ที่เฟิร์มแวร์ไม่ได้ลงทะเบียน: {sorted(extra)}")
    args.out.mkdir(parents=True, exist_ok=True)
    model_path.write_bytes(tflite)
    (args.out / "meta.json").write_text(json.dumps(
        {"labels": kc.LABELS, "thai": kc.THAI, "split": how, "int8_bytes": len(tflite),
         "test_files": [str(p.relative_to(args.data)) for p, _, _ in parts["test"]]},
        ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nบันทึก {model_path} ({len(tflite) / 1024:.1f} KiB)\n")
    write_report(args.out / "report.md", kc.Model(model_path), parts, how)
    if args.export:
        export(model_path, args.firmware)


if __name__ == "__main__":
    kc.run(main)
