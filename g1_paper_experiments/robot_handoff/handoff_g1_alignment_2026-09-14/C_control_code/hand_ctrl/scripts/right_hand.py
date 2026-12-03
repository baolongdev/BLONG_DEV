#!/usr/bin/env python3
"""Quick test right hand — open/close/pinch cycle."""

import sys, time
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1]))

from hand_ctrl.controller import InspireHandController

hc = InspireHandController(network="eth1")
hc.start()

try:
    while True:
        print("CLOSE")
        hc.close_hand("right")
        time.sleep(2)

        print("OPEN")
        hc.open_hand("right")
        time.sleep(2)

        print("PINCH")
        hc.go_preset("pinch", side="right")
        time.sleep(2)

        print("HALF")
        hc.go_preset("half", side="right")
        time.sleep(2)
except KeyboardInterrupt:
    pass
finally:
    hc.stop()
