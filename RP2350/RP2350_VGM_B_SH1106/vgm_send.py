#!/usr/bin/env python3
"""2350VGM uploader: pip install pyserial; python vgm_send.py COM7 song.vgm"""
import argparse
import pathlib
import time
import zlib
import serial

parser = argparse.ArgumentParser(description='Upload .vgm to RP2350 via USB CDC')
parser.add_argument('port', help='COM port, e.g. COM7')
parser.add_argument('vgm', type=pathlib.Path)
args = parser.parse_args()
data = args.vgm.read_bytes()
if len(data) < 256 or data[:4] != b'Vgm ':
    parser.error('Input must be an uncompressed .vgm file (not .vgz)')
crc = zlib.crc32(data)
with serial.Serial(args.port, 115200, timeout=0.5, write_timeout=10) as ser:
    time.sleep(2)  # allow USB serial initialization
    ser.reset_input_buffer()
    ser.write(f'LOAD {len(data)} {crc:08x}\n'.encode())
    deadline = time.monotonic() + 15
    while True:
        line = ser.readline().decode(errors='replace').strip()
        if line:
            print(line)
        if line == 'READY':
            break
        if line.startswith('ERR'):
            raise SystemExit('Device rejected transfer')
        if time.monotonic() > deadline:
            raise SystemExit('Timeout waiting for READY')
    for offset in range(0, len(data), 512):
        ser.write(data[offset:offset+512])
        if offset % 32768 < 512:
            print(f'Uploaded {offset}/{len(data)} bytes', end='\r', flush=True)
    ser.flush()
    print(f'Uploaded {len(data)} bytes. Verifying...           ')
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        line = ser.readline().decode(errors='replace').strip()
        if line:
            print(line)
        if line.startswith('OK SAVED'):
            break
        if line.startswith('ERR'):
            raise SystemExit('Transfer failed')
    else:
        raise SystemExit('Timeout waiting for confirmation')
