"""Dave trying on his outfits. From the project root:  python -m ui_tts.demo_outfits

He puts on each outfit, then you can type what you would say ("put on the sombrero", "be a clown",
"لبس فرعون", "no outfit"...). Or right-click him: Change outfit. Empty line = finish.
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ui_tts import dave_desktop as dave
from ui_tts.dave_outfits import OUTFITS


def main():
    print("Putting Dave on the desktop...")
    dave.start()
    time.sleep(5)                                         # fly-in and hello
    for name in OUTFITS[1:] + ("none",):
        print("  ->", name)
        dave.set_outfit(name)
        time.sleep(3)
    print("Now you decide. Type what you would say to him, or right-click him (empty line = finish).")
    while True:
        try:
            line = input("> ").strip()
        except EOFError:
            break
        if not line:
            break
        print("  changed" if dave.set_outfit(line) else "  (no outfit word found)")
    dave.stop()


if __name__ == "__main__":
    main()
