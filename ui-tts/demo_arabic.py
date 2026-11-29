"""Checks that ARABIC is spoken by SILMA and ENGLISH by Piper, one after the other.

    python -m ui_tts.demo_arabic          (run it from the folder that contains ui_tts, e.g. D:\\work-work\\os)

The first Arabic line has to wait for SILMA to load (a while, once). Lines Dave has said before
come from his cache and are instant.
"""
import sys
import time

from ui_tts import dave_voice as voice

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

LINES = [("en", "Hello, I am Dave."),
         ("ar", "أهلاً! أنا ديف. كيف أقدر أساعدك؟"),
         ("en", "And back to English.")]


def engine(rate):
    return "SILMA (Arabic voice)" if rate == 24000 else f"Piper ({rate} Hz)"


def main():
    voice.preload_arabic()                             # start loading SILMA right away
    print("The first Arabic line has to load SILMA, so it takes a while. Later ones are faster.\n")
    for lang, text in LINES:
        started = time.perf_counter()
        made = voice.render(text, lang)                # makes the speech (or finds it in the cache)
        took = time.perf_counter() - started
        if made is None:
            print(f"[{lang}] NO SOUND: {text}   (read the hint printed above)")
            continue
        print(f"[{lang}] {engine(made[2])}: ready in {took:.1f} s, {len(made[1]) / made[2]:.1f} s of audio, playing...")
        voice.speak(text, lang)                        # now instant: it is in the cache
        time.sleep(0.2)
        while voice.is_speaking():
            time.sleep(0.1)
    print("\nDone.")


if __name__ == "__main__":
    main()