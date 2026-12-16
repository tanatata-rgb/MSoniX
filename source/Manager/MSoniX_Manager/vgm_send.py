# Rev.7以前のプレイヤー専用CLI（Rev.8通信に未対応）。Managerは変換補助関数のみ使用。
#!/usr/bin/env python3
"""2350VGM: convert MGS to VGM with external kss2vgm, then USB CDC upload.
Requires: pip install pyserial. Converter is separately installed by user.
"""
import argparse
import pathlib
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import zlib


def converter_path(name):
    candidate = pathlib.Path(name).expanduser()
    if candidate.is_file():
        return str(candidate.resolve())
    local = pathlib.Path(__file__).resolve().parent / name
    if local.is_file():
        return str(local.resolve())
    found = shutil.which(name)
    if found:
        return found
    raise RuntimeError(f'kss2vgm executable not found: {name}\n'
                       'Download kss2vgm separately, put the exe beside this script, '
                       'or pass --converter C:\\path\\to\\kss2vgm.exe')


def inspect_vgm(data):
    if len(data) < 0x100 or data[:4] != b'Vgm ':
        raise RuntimeError('Invalid VGM: missing Vgm header or file is too short')
    eof = struct.unpack_from('<I', data, 0x04)[0]
    if eof and eof + 4 > len(data):
        raise RuntimeError(f'Invalid VGM: header EOF {eof+4} exceeds {len(data)} bytes')
    loop_rel = struct.unpack_from('<I', data, 0x1c)[0]
    loop_abs = 0x1c + loop_rel if loop_rel else None
    if loop_abs is not None and loop_abs >= len(data):
        raise RuntimeError('Invalid VGM: loop offset is outside file')
    samples = struct.unpack_from('<I', data, 0x18)[0]
    loop_samples = struct.unpack_from('<I', data, 0x20)[0]
    return samples, loop_abs, loop_samples


def upload(port, data):
    try:
        import serial
    except ImportError as exc:
        raise RuntimeError('pyserial is missing. Install: py -m pip install pyserial') from exc
    crc = zlib.crc32(data) & 0xffffffff
    print(f'Connecting to {port} ({len(data):,} bytes, CRC32={crc:08x})')
    with serial.Serial(port, 115200, timeout=0.5, write_timeout=10) as ser:
        time.sleep(2)
        ser.reset_input_buffer()
        ser.write(f'LOAD {len(data)} {crc:08x}\n'.encode('ascii'))
        deadline = time.monotonic() + 15
        while True:
            line = ser.readline().decode(errors='replace').strip()
            if line:
                print('Device:', line)
            if line == 'READY':
                break
            if line.startswith('ERR'):
                raise RuntimeError('Device rejected transfer')
            if time.monotonic() > deadline:
                raise RuntimeError('Timeout waiting for READY')
        for offset in range(0, len(data), 512):
            ser.write(data[offset:offset+512])
            if offset % 32768 < 512:
                print(f'Sent {offset:,}/{len(data):,} bytes', end='\r', flush=True)
        ser.flush()
        print(f'Sent {len(data):,} bytes. Verifying...                   ')
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            line = ser.readline().decode(errors='replace').strip()
            if line:
                print('Device:', line)
            if line.startswith('OK SAVED'):
                print('Upload complete.')
                return
            if line.startswith('ERR'):
                raise RuntimeError('Device reported transfer failure')
        raise RuntimeError('Timeout waiting for OK SAVED')


def main():
    parser = argparse.ArgumentParser(description='Upload VGM or convert MGS -> VGM -> RP2350 USB CDC')
    parser.add_argument('port', help='Serial port, e.g. COM18')
    parser.add_argument('file', type=pathlib.Path, help='.vgm or .mgs file')
    parser.add_argument('--converter', default='kss2vgm.exe', help='Path to kss2vgm executable')
    parser.add_argument('--seconds', type=int, default=120, help='MGS conversion duration (default: 120)')
    parser.add_argument('--keep-vgm', action='store_true', help='Save converted VGM next to original MGS')
    parser.add_argument('--convert-only', action='store_true', help='Convert and inspect, do not open serial port')
    args = parser.parse_args()
    source = args.file.expanduser().resolve()
    if not source.is_file():
        parser.error(f'File not found: {source}')
    ext = source.suffix.lower()
    if ext not in ('.mgs', '.vgm'):
        parser.error('Only .mgs and uncompressed .vgm are supported')
    if args.seconds < 1 or args.seconds > 3600:
        parser.error('--seconds must be 1..3600')
    with tempfile.TemporaryDirectory(prefix='2350vgm_') as tmp:
        target = pathlib.Path(tmp) / 'converted.vgm'
        if ext == '.mgs':
            converter = converter_path(args.converter)
            command = [converter, f'-p{args.seconds}', f'-o{target}', str(source)]
            print('Converting MGS with kss2vgm...')
            result = subprocess.run(command, capture_output=True, text=True, errors='replace', timeout=180)
            if result.stdout.strip():
                print(result.stdout.strip())
            if result.stderr.strip():
                print(result.stderr.strip(), file=sys.stderr)
            if result.returncode != 0 or not target.is_file():
                raise RuntimeError(f'Conversion failed (exit={result.returncode}); check kss2vgm output')
            data = target.read_bytes()
            if args.keep_vgm or args.convert_only:
                saved = source.with_suffix('.vgm')
                if saved == source:
                    raise RuntimeError('Refusing to overwrite source')
                shutil.copyfile(target, saved)
                print(f'Saved: {saved}')
        else:
            data = source.read_bytes()
        samples, loop_abs, loop_samples = inspect_vgm(data)
        print(f'VGM: {len(data):,} bytes, duration={samples/44100:.2f}s, '
              f'loop={f"0x{loop_abs:X}" if loop_abs is not None else "NONE"}, '
              f'loop_samples={loop_samples}')
        if loop_abs is None:
            print('WARNING: VGM has no loop marker. Existing Rev.2 firmware may restart from the beginning.')
            print('         kss2vgm loop-count options do not necessarily create a VGM loop marker.')
        if args.convert_only:
            print('Conversion/check complete (no upload).')
            return
        upload(args.port, data)


if __name__ == '__main__':
    try:
        main()
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        sys.exit(1)
