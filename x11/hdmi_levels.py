"""Keep the documented manual calibration commands available after the native build."""
import os
from pathlib import Path
import sys


if __name__ == '__main__':
    tool = Path.home()/'.local/lib/debian-desktop/hdmi-levels'
    try:
        os.execv(tool, [tool, *sys.argv[1:]])
    except FileNotFoundError:
        sys.exit('hdmi-levels is missing. Run ./scripts/install-randr.sh first.')
