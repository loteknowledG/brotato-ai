"""Join a Brotato co-op slot with a virtual Xbox pad via ViGEm.

Brotato often wants a HELD confirm. Keep this process alive after join.
"""

from __future__ import annotations

import ctypes
import argparse
import time

import vgamepad as vg

BTN_A = vg.XUSB_BUTTON.XUSB_GAMEPAD_A
BTN_START = vg.XUSB_BUTTON.XUSB_GAMEPAD_START


def focus_brotato() -> bool:
    user32 = ctypes.windll.user32
    hwnd = user32.FindWindowW(None, "Brotato")
    if not hwnd:
        return False
    user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    user32.SetForegroundWindow(hwnd)
    return True


def hold(pad: vg.VX360Gamepad, button, seconds: float) -> None:
    pad.press_button(button=button)
    pad.update()
    t0 = time.time()
    while time.time() - t0 < seconds:
        pad.update()
        time.sleep(0.05)
    pad.release_button(button=button)
    pad.update()
    time.sleep(0.15)


def nudge_stick(pad: vg.VX360Gamepad) -> None:
    pad.left_joystick_float(x_value_float=0.5, y_value_float=0.0)
    pad.update()
    time.sleep(0.12)
    pad.left_joystick_float(x_value_float=-0.5, y_value_float=0.0)
    pad.update()
    time.sleep(0.12)
    pad.left_joystick_float(x_value_float=0.0, y_value_float=0.0)
    pad.update()


def main() -> None:
    parser = argparse.ArgumentParser(description="Join Bon Ho-evy's co-op slot.")
    parser.add_argument(
        "--player",
        type=int,
        choices=(2, 3),
        default=2,
        help="Expected player number after existing human players have joined",
    )
    args = parser.parse_args()

    print(f"Creating virtual Xbox pad for Player {args.player}...")
    if args.player == 3:
        print("Player 2 must already be joined before this pad confirms.")
    pad = vg.VX360Gamepad()
    pad.reset()
    pad.update()
    time.sleep(2.0)

    if focus_brotato():
        print("Focused Brotato.")
    else:
        print("Brotato window not found — click the game.")

    print("HOLD A to join (Co-op checkbox must be enabled)...")
    for i in range(15):
        focus_brotato()
        nudge_stick(pad)
        print(f"  HOLD A #{i + 1}")
        hold(pad, BTN_A, 2.5)
        if i % 4 == 3:
            print("  START")
            hold(pad, BTN_START, 0.3)
        time.sleep(0.25)

    print("Pad staying connected. Ctrl+C to disconnect.")
    try:
        while True:
            pad.update()
            time.sleep(0.4)
    except KeyboardInterrupt:
        print("\nDisconnecting pad.")


if __name__ == "__main__":
    main()
