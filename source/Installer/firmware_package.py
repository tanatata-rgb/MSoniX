"""Validate the release manifest against the catalog shipped inside the Installer."""
import hashlib
import json
import re
import stat
import struct


MODELS = ('RP2350', 'ESP32')
INSTALLER_VERSION = 'Rev.2.0'
RP_APP_START = 0x10000000
RP_FS_START = 0x100FE000
ESP_APP_START = 0x10000
ESP_FS_START = 0x310000
ESP_ADDRESSES = {0: 0x400000, 0x1000: 0x7000, 0x8000: 0x1000, 0xE000: 0x2000,
                 ESP_APP_START: ESP_FS_START - ESP_APP_START}


def version_key(value):
    match = re.fullmatch(r'Rev\.([0-9]{1,6})\.([0-9]{1,6})(?:\.([0-9]{1,6}))?', value)
    if not match:
        raise ValueError('ファームウェアのバージョン形式が不正です。')
    return tuple(int(part or 0) for part in match.groups())


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f'manifestのキー重複 {key}')
        result[key] = value
    return result


def local_file(root, relative):
    current = root
    for component in relative.split('/'):
        if not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]*', component):
            raise ValueError(f'ファイル名が不正です {relative}')
        current /= component
        entry = current.lstat()
        if entry.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError(f'リンク経由のファイル {relative}')
    if not stat.S_ISREG(entry.st_mode):
        raise ValueError(f'通常ファイルが必要です {relative}')
    return current


def inspect_uf2(data):
    if len(data) < 1024 or len(data) % 512:
        raise ValueError('UF2のサイズが不正です。')
    count = len(data) // 512 - 1
    if RP_APP_START + count * 256 > RP_FS_START:
        raise ValueError('RP2350のUF2がLittleFS領域に重なります。')
    pages = {}
    for index in range(count + 1):
        offset = 512 * index
        magic0, magic1, flags, address, size, number, total, family = struct.unpack_from('<8I', data, offset)
        if (magic0, magic1, flags, size, struct.unpack_from('<I', data, offset + 508)[0]) != (
                0x0A324655, 0x9E5D5157, 0x2000, 256, 0x0AB16F30):
            raise ValueError('UF2のブロック形式が不正です。')
        if index == 0:
            if (address, number, total, family) != (0x10FFFF00, 0, 2, 0xE48BFF57):
                raise ValueError('UF2のE10対策ブロックが不正です。')
        elif (total != count or family != 0xE48BFF59 or not 0 <= number < count
              or address != RP_APP_START + number * 256 or number in pages):
            raise ValueError('RP2350 ARMのUF2アドレスまたはブロック番号が不正です。')
        else:
            pages[number] = data[offset + 32:offset + 288]
    return b''.join(pages[index] for index in range(count))


def verify_esp_images(images):
    if set(images) != set(ESP_ADDRESSES):
        raise ValueError('ESP32の書き込みアドレス構成が不正です。')
    merged = images[0]
    if len(merged) != ESP_ADDRESSES[0]:
        raise ValueError('ESP32の結合BINは4 MiBである必要があります。')
    for address, maximum in ESP_ADDRESSES.items():
        if not address:
            continue
        data = images[address]
        if not 0 < len(data) <= maximum or data != merged[address:address + len(data)]:
            raise ValueError(f'ESP32個別BINの範囲または内容が不正です 0x{address:X}')
        if address in (0x1000, ESP_APP_START) and (
                data[:1] != b'\xe9' or data[2:4] != b'\x02\x2f' or data[12:14] != b'\0\0'):
            raise ValueError(f'初代ESP32のイメージヘッダーが不正です 0x{address:X}')
    return sorted((address, data) for address, data in images.items() if address)


def read_manifest(root):
    from release_catalog import CATALOG

    with local_file(root, 'manifest.json').open('rb') as stream:
        manifest = stream.read(65537)
    if len(manifest) > 65536:
        raise ValueError('manifestが上限を超えています。')
    actual = json.loads(manifest.decode('utf-8'), object_pairs_hook=unique_object)
    if json.dumps(actual, sort_keys=True) != json.dumps(CATALOG, sort_keys=True):
        raise ValueError('manifestがInstallerの承認済み構成と一致しません。')
    return actual


def versions(catalog, target):
    return sorted((version for version, release in catalog['targets'][target].items()
                   if release['files'] and version_key(version) >= (8, 1, 0)), key=version_key, reverse=True)


def validate_package(root, target, version, *, images=None):
    catalog = read_manifest(root)
    if version not in versions(catalog, target):
        raise ValueError('選択した機種・バージョンはこのInstallerの対応対象外です。')
    release = catalog['targets'][target][version]
    checked = []
    payloads = {}
    for item in release['files']:
        relative, size, digest, address = (item[key] for key in ('path', 'bytes', 'sha256', 'address'))
        with local_file(root, f'Firmware/{relative}').open('rb') as stream:
            data = stream.read(size + 1)
        if len(data) != size or hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f'サイズまたはSHA-256不一致 {relative}')
        if address in payloads:
            raise ValueError('ファームウェアのアドレスが重複しています。')
        payloads[address] = data
        checked.append(relative)
    if target == 'RP2350':
        inspect_uf2(payloads[None])
    else:
        verify_esp_images(payloads)
    if images is not None:
        images.extend(payloads.items())
    return checked


def recovery_image(root):
    entry = read_manifest(root)['recovery']['RP2350']
    with local_file(root, f'Firmware/{entry["path"]}').open('rb') as stream:
        data = stream.read(entry['bytes'] + 1)
    if len(data) != entry['bytes'] or hashlib.sha256(data).hexdigest() != entry['sha256']:
        raise ValueError('再インストール用NUKEのサイズまたはSHA-256が不一致です。')
    return data


def require_status(rows, model, *, idle=False, allowed_versions=(), mode_optional=False):
    prefix = b'fw='
    for row in rows:
        fields = row.split()[1:]
        if not row.startswith(b'STATUS protocol=') or not {b'protocol=8', b'model=' + model.encode()} <= set(fields):
            continue
        fields_version = [field[len(prefix):] for field in fields if field.startswith(prefix)]
        modes = [field[5:] for field in fields if field.startswith(b'mode=')]
        if len(fields_version) != 1 or len(modes) != 1:
            continue
        if modes[0] != b'PLAYER' and not (mode_optional and modes[0] == b'BTSETUP'):
            continue
        try:
            wire_version = fields_version[0].decode('ascii')
            if not wire_version.startswith('Rev'):
                continue
            version = 'Rev.' + wire_version[3:]
            parsed = version_key(version)
        except (UnicodeError, ValueError):
            continue
        if parsed < (8, 1, 0) or (allowed_versions and version not in allowed_versions):
            continue
        if idle and b'playing=0' not in fields:
            raise RuntimeError('再生を停止してから実行してください。')
        return version, modes[0].decode('ascii')
    raise RuntimeError(f'{model} Rev.8.1以降の対応ファームウェアを確認できません。')
