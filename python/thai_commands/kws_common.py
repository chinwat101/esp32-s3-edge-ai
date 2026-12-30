"""ค่ากลางและฟังก์ชันร่วมของชุดคำสั่งเสียงไทย 5 คำ (ไม่ต้องใช้ robotos_edge)

log_mel() ต้องคำนวณเหมือน firmware/kws-inference/main/kws_features.c ทุกขั้นตอน
ถ้าแก้ที่นี่ ต้องแก้ไฟล์ C ให้ตรงกันด้วย
"""
import re
import sys
import wave
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
DATASET = HERE / "dataset"
ARTIFACTS = HERE / "artifacts"
FIRMWARE_MAIN = HERE.parents[1] / "firmware" / "kws-inference" / "main"

# ชื่อโฟลเดอร์/label ใช้อังกฤษ เพื่อให้ใช้กับโค้ด C และ TensorFlow ได้ไม่มีปัญหาเรื่องภาษา
COMMANDS = {
    "forward": "เดินหน้า",
    "backward": "ถอยหลัง",
    "left": "เลี้ยวซ้าย",
    "right": "เลี้ยวขวา",
    "stop": "หยุด",
}
EXTRAS = {
    "_silence_": "เงียบ / เสียงรอบข้าง (ไม่ต้องพูด)",
    "_unknown_": "คำอื่นที่ไม่ใช่คำสั่ง เช่น เดินเล่น ถอยไป ซ้ายมือ ขวามือ หยิบ สวัสดี",
}
LABELS = [*COMMANDS, *EXTRAS]            # ลำดับนี้คือลำดับ output ของโมเดล
THAI = {**COMMANDS, "_silence_": "(เงียบ)", "_unknown_": "(คำอื่น)"}

SAMPLE_RATE = 16000
CLIP_SAMPLES = 16000                     # 1.0 วินาที
FRAME_LEN, FRAME_STEP, FFT_LEN, NUM_MEL = 480, 320, 512, 40
NUM_FRAMES = 1 + (CLIP_SAMPLES - FRAME_LEN) // FRAME_STEP    # 49
MEL_FMIN, MEL_FMAX, LOG_EPS = 20.0, 7600.0, 1e-6

FILE_RE = re.compile(r"^(?P<session>[A-Za-z0-9-]+)_(?P<speaker>[A-Za-z0-9-]+)_(?P<device>[A-Za-z0-9-]+)_(?P<index>\d+)\.wav$")


class DataError(Exception):
    """ข้อผิดพลาดที่ผู้ใช้แก้เองได้ แสดงเฉพาะข้อความ ไม่แสดง traceback"""


def run(main):
    """เรียก main() โดยให้ Windows แสดงภาษาไทยได้ และแสดง DataError เป็นข้อความสั้น"""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        main()
    except DataError as e:
        sys.exit(f"ผิดพลาด: {e}")


# ---------------------------------------------------------------- features
def _mel_filterbank():
    def to_mel(f):
        return 2595.0 * np.log10(1.0 + f / 700.0)

    mels = np.linspace(to_mel(MEL_FMIN), to_mel(MEL_FMAX), NUM_MEL + 2)
    edges = 700.0 * (10.0 ** (mels / 2595.0) - 1.0)
    freqs = np.arange(FFT_LEN // 2 + 1) * SAMPLE_RATE / FFT_LEN
    lo, center, hi = edges[:-2, None], edges[1:-1, None], edges[2:, None]
    return np.maximum(0.0, np.minimum((freqs - lo) / (center - lo), (hi - freqs) / (hi - center)))


_FB = _mel_filterbank()
_WINDOW = 0.5 - 0.5 * np.cos(2.0 * np.pi * np.arange(FRAME_LEN) / FRAME_LEN)
_FRAMES = np.arange(NUM_FRAMES)[:, None] * FRAME_STEP + np.arange(FRAME_LEN)[None, :]


def log_mel(pcm):
    """int16 PCM 16000 ตัวอย่าง -> float32 (49, 40)"""
    pcm = np.asarray(pcm)
    if pcm.shape != (CLIP_SAMPLES,):
        raise ValueError(f"ต้องการเสียง {CLIP_SAMPLES} ตัวอย่าง แต่ได้ {pcm.shape}")
    x = pcm.astype(np.float64) / 32768.0
    x -= x.mean()
    power = np.abs(np.fft.rfft(x[_FRAMES] * _WINDOW, FFT_LEN, axis=1)) ** 2
    return np.log(power @ _FB.T + LOG_EPS).astype(np.float32)


# ---------------------------------------------------------------- audio

def frame_levels(pcm):
    """ความดัง (dBFS) ของทุกช่วง 100 ms คำสั้นอย่าง "หยุด" ยาวแค่ ~0.15 วินาที จึงวัดเฉลี่ยทั้งคลิปไม่ได้"""
    x = np.asarray(pcm, dtype=np.float64) / 32768.0
    x = x - x.mean()
    energy = np.concatenate([[0.0], np.cumsum(x ** 2)])
    return 10.0 * np.log10(np.maximum(energy[1600:] - energy[:-1600], 0.0)[::160] / 1600 + 1e-18)


def usable_mics(sd):
    """รายการ (หมายเลข, ชื่อ) ของไมค์ที่อัด 16 kHz mono ได้"""
    found = []
    for i, d in enumerate(sd.query_devices()):
        if d["max_input_channels"] > 0:
            try:
                sd.check_input_settings(device=i, samplerate=SAMPLE_RATE, channels=1, dtype="int16")
            except Exception:
                continue
            found.append((i, f"{' '.join(d['name'].split())} ({sd.query_hostapis(d['hostapi'])['name']})"))
    return found


def check_mic(sd, device):
    try:
        sd.check_input_settings(device=device, samplerate=SAMPLE_RATE, channels=1, dtype="int16")
    except Exception as e:
        mics = "\n".join(f"  {i:3d}  {name}" for i, name in usable_mics(sd)) or "  (ไม่พบไมค์)"
        which = "ไมค์เริ่มต้นของ Windows" if device is None else f"ไมค์หมายเลข {device}"
        raise DataError(f"{which} อัดเสียง 16 kHz ไม่ได้ ({e})\nเลือกจากรายการนี้ด้วย --device <หมายเลข>\n{mics}") from None


def loudest_second(pcm):
    """ตัดช่วง 1.0 วินาทีที่มีพลังงานเสียงมากที่สุด"""
    pcm = np.asarray(pcm, dtype=np.int16)
    if len(pcm) < CLIP_SAMPLES:
        pcm = np.pad(pcm, (0, CLIP_SAMPLES - len(pcm)))
    x = pcm.astype(np.float64)
    energy = np.concatenate([[0.0], np.cumsum((x - x.mean()) ** 2)])
    windows = energy[CLIP_SAMPLES:] - energy[:-CLIP_SAMPLES]
    # ช่วงที่เสียงดังสุดเท่า ๆ กันหลายตำแหน่ง: เลือกตรงกลาง คำพูดจะได้ไม่ชิดขอบ
    best = np.flatnonzero(windows >= windows.max() * 0.999)
    start = int(best[len(best) // 2])
    return pcm[start:start + CLIP_SAMPLES]


def read_wav(path):
    try:
        with wave.open(str(path), "rb") as w:
            if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (SAMPLE_RATE, 1, 2):
                raise DataError(f"{path}: ต้องเป็น WAV 16 kHz, mono, 16-bit")
            return np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.int16)
    except (wave.Error, EOFError, OSError) as e:
        raise DataError(f"เปิดไฟล์ WAV ไม่ได้: {path} ({e})") from None


def read_clip(path):
    """อ่านไฟล์ใน dataset ซึ่งต้องยาว 1.0 วินาทีพอดี"""
    pcm = read_wav(path)
    if len(pcm) != CLIP_SAMPLES:
        raise DataError(f"{path}: ยาว {len(pcm) / SAMPLE_RATE:.2f} วินาที แต่ต้องเป็น 1.00 วินาทีพอดี")
    return pcm


def write_wav(path, pcm):
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(np.asarray(pcm, dtype="<i2").tobytes())


def scan_dataset(root):
    """คืนรายการ (path, label, group) โดย group = session_speaker"""
    clips = []
    for label in LABELS:
        for path in sorted((Path(root) / label).glob("*.wav")):
            m = FILE_RE.match(path.name)
            if not m:
                raise DataError(f"ชื่อไฟล์ไม่ตรงรูปแบบ session_speaker_device_0000.wav: {path}")
            clips.append((path, label, f"{m['session']}_{m['speaker']}"))
    return clips


# ---------------------------------------------------------------- inference
class Model:
    def __init__(self, path):
        try:
            from ai_edge_litert.interpreter import Interpreter
        except ImportError:
            import tensorflow as tf
            Interpreter = tf.lite.Interpreter
        # ส่งเป็น bytes เพราะ path ที่มีภาษาไทยอาจเปิดไม่ได้บน Windows
        self._it = Interpreter(model_content=Path(path).read_bytes())
        self._it.allocate_tensors()
        self._in = self._it.get_input_details()[0]
        self._out = self._it.get_output_details()[0]
        if self._out["shape"][-1] != len(LABELS):
            raise DataError(f"{path}: โมเดลมี {self._out['shape'][-1]} คลาส แต่ต้องการ {len(LABELS)}")

    def predict(self, features):
        x = features.reshape(self._in["shape"])
        if self._in["dtype"] == np.int8:                # กฎเดียวกับ kws_main.cc
            scale, zero = self._in["quantization"]
            q = x / scale
            x = np.clip(np.sign(q) * np.floor(np.abs(q) + 0.5) + zero, -128, 127)
        self._it.set_tensor(self._in["index"], x.astype(self._in["dtype"]))
        self._it.invoke()
        y = self._it.get_tensor(self._out["index"])[0].astype(np.float32)
        if self._out["dtype"] == np.int8:
            scale, zero = self._out["quantization"]
            y = (y - zero) * scale
        return y
