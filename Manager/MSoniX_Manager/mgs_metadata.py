"""MGSの先頭テキスト領域だけを読み取る。"""
import re


def parse_mgs_header(data):
    header, sep, _ = data.partition(b'\x1a')
    if not sep:
        return '', ''
    lines = header.splitlines()
    if not lines or not re.fullmatch(rb'MGS\d{3}', lines[0]):
        return '', ''
    # CP932にない文字は置換し、残りのコメントを保持する。
    comment = '\n'.join(line.decode('cp932', errors='replace').strip() for line in lines[1:]).strip()
    return lines[0].decode('ascii'), comment


def read_mgs_header(path):
    try:
        with path.open('rb') as f:
            return parse_mgs_header(f.read(4096))
    except OSError:
        return '', ''
