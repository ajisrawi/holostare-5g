# HoloStare-M64 beam controller - MicroPython for Raspberry Pi Pico / Pico 2.
#
# Drives the 64 channel registers of the eight daisy-chained tiles (74HC595 per channel:
# QA..QF = phase bits 1..6 of the HMC648A, QG = channel mute, QH unused) and the global
# T/R lines.  In a deployed system TXEN comes from the radio's TDD gate; the Pico drives it
# here for bench tests.
#
# Wiring to J2 of tile 0 (tile t J2-9 SER_OUT -> tile t+1 J2-3 SER_IN; SRCLK/RCLK/TXEN/TXEN_N
# bussed to all tiles):
#   J2-1 +5V (sense only, power comes on J3)   J2-2,4,10 GND <- Pico GND
#   J2-3 SER    <- GP2       J2-5 SRCLK <- GP3      J2-6 RCLK <- GP4
#   J2-7 TXEN   <- GP6       J2-8 TXEN_N <- GP7
#
# USB serial protocol (one line per command):
#   P <128 hex>      64 phase codes, 2 hex digits per element e = row*8 + col (0..63 = n x 5.625 deg,
#                    +0x40 = mute that channel); calibration and tile rotation are added here
#   B <theta> <phi>  steer a far-field beam (degrees) with 6-bit phases computed on the Pico
#   F <x> <y> <z>    focus on a point (metres, panel frame) - near-field spot
#   K <128 hex>      store a calibration table (codes added to every frame), saved to cal.bin
#   X 1 | X 0        transmit / receive (switches + LNA enable)
#   M                mute all channels          ?   prints "HOLOSTARE-M64 OK"
# Replies "OK <us>" with the shift time in microseconds (512 bits, ~0.3 ms on a Pico).
import math
import sys
import time
from machine import Pin

SER, SRCLK, RCLK = Pin(2, Pin.OUT, value=0), Pin(3, Pin.OUT, value=0), Pin(4, Pin.OUT, value=0)
TXEN, TXEN_N = Pin(6, Pin.OUT, value=0), Pin(7, Pin.OUT, value=1)

N, DX, DY, F0 = 8, 0.042, 0.046, 3.55e9
K0 = 2 * math.pi * F0 / 299792458.0
PH_INVERT = False          # set True if bench test shows HMC648A bit logic is inverted
MUTE = 0x40


def chain_index(e):
    """element e (row*8+col, row 0 = top, col 0 = left, seen from the radiating side)
    -> (position in the register chain, rotation flip).
    Tiles are 4 columns x 2 rows, arranged 2 across x 4 down, parts facing the back, so seen
    from the front a tile's channel columns run right-to-left (board x is mirrored).  Inside a
    tile the bottom-row channels are the top-row layout turned 180 deg, so their dipoles are
    fed in anti-phase.  Tile t is the t-th tile on the SER chain (cable order: top-right,
    top-left, then the next tile row)."""
    row, col = divmod(e, N)
    tile = (row // 2) * 2 + (1 - col // 4)
    ch = (row % 2) * 4 + (3 - col % 4)
    return tile * 8 + ch, (row % 2) == 1


try:
    CAL = bytearray(open('cal.bin', 'rb').read())
    assert len(CAL) == 64
except Exception:
    CAL = bytearray(64)


def load(codes):
    """codes: 64 ints (element order). Builds the 512-bit frame and shifts it out."""
    t = time.ticks_us()
    reg = bytearray(64)
    for e in range(64):
        pos, flip = chain_index(e)
        c = codes[e]
        ph = (c + CAL[e] + (32 if flip else 0)) & 0x3F
        if PH_INVERT:
            ph ^= 0x3F
        reg[pos] = ph | (MUTE if c & MUTE else 0)          # QA..QF phase, QG mute
    RCLK.value(0)
    for pos in range(63, -1, -1):                           # last register first
        b = reg[pos]
        for bit in range(7, -1, -1):                        # QH first ... QA last
            SER.value((b >> bit) & 1)
            SRCLK.value(1)
            SRCLK.value(0)
    RCLK.value(1)                                           # all 64 channels change together
    RCLK.value(0)
    return time.ticks_diff(time.ticks_us(), t)


def xy(e):
    row, col = divmod(e, N)
    return (col - (N - 1) / 2) * DX, ((N - 1) / 2 - row) * DY


def code(phase):
    return int(round((phase % (2 * math.pi)) / (2 * math.pi) * 64)) & 0x3F


def beam(theta, phi):
    th, ph = math.radians(theta), math.radians(phi)
    u, v = math.sin(th) * math.cos(ph), math.sin(th) * math.sin(ph)
    return [code(-K0 * (x * u + y * v)) for x, y in map(xy, range(64))]


def focus(px, py, pz):
    return [code(K0 * math.sqrt((px - x) ** 2 + (py - y) ** 2 + pz ** 2)) for x, y in map(xy, range(64))]


def tx(on):
    TXEN_N.value(0 if on else 1)       # break-before-make between the two lines
    TXEN.value(1 if on else 0)


load([MUTE] * 64)
while True:
    line = sys.stdin.readline().strip()
    if not line:
        continue
    cmd, arg = line[0].upper(), line[1:].strip()
    try:
        if cmd == 'P':
            print('OK', load(list(bytes.fromhex(arg))))
        elif cmd == 'B':
            print('OK', load(beam(*map(float, arg.split()))))
        elif cmd == 'F':
            print('OK', load(focus(*map(float, arg.split()))))
        elif cmd == 'K':
            CAL = bytearray(bytes.fromhex(arg))
            open('cal.bin', 'wb').write(CAL)
            print('OK cal')
        elif cmd == 'X':
            tx(arg == '1')
            print('OK tx' if arg == '1' else 'OK rx')
        elif cmd == 'M':
            print('OK', load([MUTE] * 64))
        elif cmd == '?':
            print('HOLOSTARE-M64 OK')
        else:
            print('ERR unknown')
    except Exception as ex:
        print('ERR', ex)
