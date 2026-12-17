"""Play a wav on the USB speaker.  python3 play_audio.py [file] [gain]"""
import sys
import wave
import numpy as np
import sounddevice as sd

SPEAKER_NAME = "USB2.0"       # substring of the device name


def find_device(name: str, kind: str) -> tuple[int, dict]:
    key = f"max_{kind}_channels"
    for i, d in enumerate(sd.query_devices()):
        if name.lower() in d["name"].lower() and d[key] > 0:
            return i, d
    print(sd.query_devices())
    raise SystemExit(f"\nno {kind} device matching {name!r} -- pick one from the list above")


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else "rec.wav"
    gain = float(sys.argv[2]) if len(sys.argv) > 2 else 1.0

    with wave.open(path) as w:
        rate, nch = w.getframerate(), w.getnchannels()
        a = np.frombuffer(w.readframes(w.getnframes()), np.int16)
    a = a.astype(np.float32) / 32768
    if nch > 1:
        a = a.reshape(-1, nch)

    idx, dev = find_device(SPEAKER_NAME, "output")
    print(f"playing {path}  {len(a)/rate:.1f}s @ {rate} Hz  gain x{gain:g}  "
          f"on [{idx}] {dev['name']}")

    sd.play(np.clip(a * gain, -1.0, 1.0), samplerate=rate, device=idx)
    sd.wait()


if __name__ == "__main__":
    main()
