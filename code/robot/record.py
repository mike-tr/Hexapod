"""Record from the USB mic and report the level.  python3 record_audio.py [seconds] [gain]"""
import sys
import wave
import numpy as np
import sounddevice as sd

MIC_NAME = "UACDemo"          # substring of the device name -- survives card renumbering
RATE     = 48000
OUT      = "rec.wav"

MIC_GAIN = 20.0


def find_device(name: str, kind: str) -> tuple[int, dict]:
    """kind is 'input' or 'output'."""
    key = f"max_{kind}_channels"
    for i, d in enumerate(sd.query_devices()):
        if name.lower() in d["name"].lower() and d[key] > 0:
            return i, d
    print(sd.query_devices())
    raise SystemExit(f"\nno {kind} device matching {name!r} -- pick one from the list above")


def main():
    seconds = float(sys.argv[1]) if len(sys.argv) > 1 else 5.0
    gain    = float(sys.argv[2]) if len(sys.argv) > 2 else MIC_GAIN

    idx, dev = find_device(MIC_NAME, "input")
    print(f"recording {seconds:.0f}s from [{idx}] {dev['name']}  -- talk now")

    a = sd.rec(int(seconds * RATE), samplerate=RATE, channels=1,
               dtype="float32", device=idx)
    sd.wait()
    a = a[:, 0]

    rms  = float(np.sqrt((a * a).mean()))
    peak = float(np.abs(a).max())
    dbfs = 20 * np.log10(max(rms, 1e-9))
    print(f"  -> x{0.8/max(peak,1e-9):.0f} to put the peak at 0.8  (use this)")
    print(f"  -> x{0.1/max(rms,1e-9):.0f} to put the rms at 0.1   (will clip)")
    print(f"peak {peak:.4f}   rms {rms:.4f}   {dbfs:+.1f} dBFS")
    print(f"  healthy speech is around rms 0.1 ({-20:+.0f} dBFS) "
          f"-> this needs about x{0.1/max(rms,1e-9):.0f}")
    if peak >= 0.999:
        print("  WARNING: clipping")

    a = np.clip(a * gain, -1.0, 1.0)
    with wave.open(OUT, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes((a * 32767).astype(np.int16).tobytes())
    print(f"wrote {OUT}  (gain x{gain:g})")


if __name__ == "__main__":
    main()
