# HoloStare-FR1 controller firmware - MicroPython for Raspberry Pi Pico / Pico 2.
#
# Wiring to J1 (2x5 header on the surface board):
#   J1-1 +5V   <- Pico VBUS (pin 40)      J1-2,4,6,8,10 GND <- Pico GND
#   J1-3 SER   <- GP2                     J1-5 SRCLK <- GP3
#   J1-7 RCLK  <- GP4                     J1-9 OE_N  <- GP5
#
# USB serial protocol (one line per command, 115200 or USB CDC):
#   H <16 hex digits>   load a 64-bit hologram; bit b = row*8 + col, 1 = diode ON
#   C                   all cells OFF        A   all cells ON
#   T                   test sweep (each cell ON in turn, 100 ms)
#   ?                   prints "HOLOSTARE-FR1 OK"
# Replies "OK <us>" with the shift time in microseconds.
import sys, time
from machine import Pin

SER, SRCLK, RCLK, OE = Pin(2, Pin.OUT), Pin(3, Pin.OUT), Pin(4, Pin.OUT), Pin(5, Pin.OUT)
OE.value(1)        # outputs disabled until the first frame is loaded


def load(bits):
    """bits: int, 64 bits. The first bit shifted ends in U8.Q7 (row 7, col 7)."""
    t = time.ticks_us()
    RCLK.value(0)
    for row in range(7, -1, -1):
        for col in range(7, -1, -1):
            SER.value((bits >> (row * 8 + col)) & 1)
            SRCLK.value(1)
            SRCLK.value(0)
    RCLK.value(1)      # latch all 64 outputs at once
    RCLK.value(0)
    OE.value(0)
    return time.ticks_diff(time.ticks_us(), t)


load(0)
while True:
    line = sys.stdin.readline().strip()
    if not line:
        continue
    cmd = line[0].upper()
    try:
        if cmd == 'H':
            print('OK', load(int(line[1:].strip(), 16)))
        elif cmd == 'C':
            print('OK', load(0))
        elif cmd == 'A':
            print('OK', load((1 << 64) - 1))
        elif cmd == 'T':
            for b in range(64):
                load(1 << b)
                time.sleep_ms(100)
            print('OK', load(0))
        elif cmd == '?':
            print('HOLOSTARE-FR1 OK')
        else:
            print('ERR unknown')
    except Exception as e:
        print('ERR', e)
