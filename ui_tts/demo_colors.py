"""Dave changing color. From the project root:  python -m ui_tts.demo_colors

He shows all five colors, then you can type what you would say ("turn black", "be green please",
"go grey like BMO", "غير لونك الى الاسود"...) and he changes. Press Enter on an empty line to finish.
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ui_tts import dave_desktop as dave
from ui_tts.dave_character import THEME_NAMES


def main():
    print("Putting Dave on the desktop...")
    dave.start()
    time.sleep(5)                                         # fly-in and hello
    for name in THEME_NAMES:
        print("  ->", name)
        dave.set_color(name)
        time.sleep(2.5)
    print("Now you decide. Type what you would say to him (empty line = finish).")
    while True:
        try:
            line = input("> ").strip()
        except EOFError:
            break
        if not line:
            break
        print("  changed" if dave.set_color(line) else "  (no color word found)")
    dave.stop()


if __name__ == "__main__":
    main()
