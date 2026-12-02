#!/usr/bin/env python3
"""Rev.8 PUT uploader: pip install pyserial; python vgm_send.py COM7 song.vgm"""
import argparse
import pathlib
import re
import time
import zlib
import serial

parser = argparse.ArgumentParser(description='Upload VGM/VGZ to MSoniX RP2350 Rev.8 via USB CDC')
parser.add_argument('port')
parser.add_argument('vgm', type=pathlib.Path)
args = parser.parse_args()
name = args.vgm.name
data = args.vgm.read_bytes()
if not re.fullmatch(r'[A-Za-z0-9_-][A-Za-z0-9_.-]{0,50}\.(?:vgm|vgz)', name, re.I | re.ASCII):
    parser.error('Use a safe ASCII .vgm/.vgz filename (max 55 characters)')
if not (18 <= len(data) <= 4_000_000) or not (data.startswith(b'Vgm ') if name.lower().endswith('.vgm') else data.startswith(b'\x1f\x8b\x08')):
    parser.error('Invalid VGM/VGZ format or size')

def wait(ser, tag, expected, seconds):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        line = ser.readline().decode('utf-8', errors='replace').strip()
        if not line.startswith(tag + ' '):
            continue
        body = line[6:]
        print(body)
        if body.startswith('ERR '):
            raise RuntimeError(body)
        if body == expected:
            return
    raise TimeoutError(expected)

with serial.Serial(args.port, 115200, timeout=0.5, write_timeout=10) as ser:
    time.sleep(2)
    ser.reset_input_buffer()
    ser.write(b'@0001 STATUS\n')
    wait(ser, '@0001', 'OK STATUS', 8)
    ser.write(b'@0002 M X\n')
    wait(ser, '@0002', 'OK M', 8)
    ser.write(f'@0003 PUT {name} {len(data)} {zlib.crc32(data):08x}\n'.encode('ascii'))
    wait(ser, '@0003', 'READY', 15)
    try:
        for offset in range(0, len(data), 512):
            block = data[offset:offset+512]
            if ser.write(block) != len(block):
                raise IOError('short serial write')
            if offset % 32768 < 512:
                print(f'Uploaded {offset}/{len(data)} bytes', end='\r', flush=True)
        ser.flush()
        wait(ser, '@0003', 'OK SAVED', 90)
    except Exception as exc:
        raise SystemExit(f'{exc}; restart the device before retrying') from exc
