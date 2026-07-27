"""Launch the RamCore GUI.

    python run_gui.py

This is also the PyInstaller entry point — see packaging/RamCore.spec.

(Named run_gui.py rather than RamCore.py on purpose: Windows filenames are
case-insensitive, so RamCore.py would collide with the existing ramcore.py.)
"""

import sys

from ramcore_gui.app import main

if __name__ == "__main__":
    sys.exit(main())
