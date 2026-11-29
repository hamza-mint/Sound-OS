"""Dave's voice demo. From the project root:  python -m ui_tts.demo_voice

Checks that Dave can find his voice file, speak, repeat a phrase instantly (cache),
be interrupted, and queue sentences. A little bar shows the "mouth level" that the
Daves will use to move their mouths.
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ui_tts import dave_voice as voice


def wait_until_done(limit=30):
    t = time.perf_counter()
    while voice.is_speaking() and time.perf_counter() - t < limit:
        time.sleep(0.02)


def main():
    found = {}
    for lang, name in voice.VOICES.items():
        found[lang] = voice.find_voice(name)
        print(f"Voice file ({lang}):", found[lang] or "NOT FOUND")
        if not found[lang]:
            print("   download it:  python -m piper.download_voices", name)
    if not found.get("en"):
        print("Put the voice files (.onnx and .onnx.json) in a folder named 'piper-voices'")
        print("next to the repo folder, or set SOUNDOS_VOICE_DIR to the folder that holds them.")
        return

    seen = {"first": None, "last": 0.0}

    def meter(level):
        now = time.perf_counter()
        if seen["first"] is None:
            seen["first"] = now
        if now - seen["last"] > 0.08 or level == 0.0:
            seen["last"] = now
            print("   mouth |" + ("#" * int(level * 20)).ljust(20) + "|", end="\r", flush=True)

    voice.add_listener(meter)

    def say_and_time(text):
        seen["first"] = None
        began = time.perf_counter()
        voice.speak(text)
        wait_until_done()
        started = (seen["first"] - began) if seen["first"] else float("nan")
        print(" " * 40, end="\r")
        print(f"   playback started after {started:.1f} s")

    print("\n1) First time Piper has to make the speech:")
    say_and_time("Hi, I'm Dave! How can I help?")

    print("2) Same phrase again, straight from the cache (should start faster):")
    say_and_time("Hi, I'm Dave! How can I help?")

    print("3) Interrupting him halfway (he should stop, and 'never said' must not play):")
    voice.speak("This is a long sentence that I will cut off in the middle, so you will not hear the end of it.")
    voice.speak("Never said.")
    time.sleep(3.5)
    voice.stop_speaking()
    time.sleep(0.5)
    print(" " * 40, end="\r")
    print("   is_speaking after stop:", voice.is_speaking())

    print("4) Two sentences queued back to back:")
    voice.speak("First, I open the browser.")
    voice.speak("Then I turn up the volume.")
    wait_until_done()
    print(" " * 40, end="\r")

    if found.get("ar"):
        print("5) Arabic, picked automatically from the letters:")
        say_and_time("مرحباً، أنا ديف. كيف أقدر أساعدك؟")
        print("6) ...and straight back to English, no setting needed:")
        say_and_time("Back to English!")
    else:
        print("5) (Arabic voice not installed: skipping the Arabic check)")
    print("Done.")


if __name__ == "__main__":
    main()
