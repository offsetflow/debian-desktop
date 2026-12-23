"""Keep the documented manual calibration commands available after the native build."""
import os
import sys
from scale_policy import LIB


if __name__ == '__main__':
    tool = LIB / 'hdmi-levels'
    try:
        os.execv(tool, [tool, *sys.argv[1:]])
    except FileNotFoundError:
        sys.exit('hdmi-levels is missing. Run ./scripts/install-randr.sh first.')
