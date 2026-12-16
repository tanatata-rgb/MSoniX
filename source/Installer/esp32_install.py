"""Install and maintain approved classic ESP32 flash layouts."""
import hashlib
import secrets
import time

from serial import Serial, SerialException
from serial.tools import list_ports
from operation_result import OperationResult
from firmware_package import require_status, verify_esp_images

FLASH_BYTES = 0x400000
FS_START = 0x310000
FS_BYTES = 0xE0000


def usb_identity(device):
    matches = [port for port in list_ports.comports() if port.device == device]
    if len(matches) != 1:
        raise RuntimeError("COMポートを一意に確認できません。")
    port = matches[0]
    if not port.vid or not port.pid or not (port.serial_number or port.location):
        raise RuntimeError("USBシリアルの識別情報が不足しています。")
    return port.vid, port.pid, port.serial_number, port.location


def first_install_images(files):
    return verify_esp_images(dict(files))


def connect_for_operation(device, identity, request_boot, progress):
    from esptool.cmds import detect_chip
    from esptool.util import FatalError

    def detect(mode):
        # esptool 5.1.0 accepts an open serial port. Close it explicitly when
        # detection fails so Windows can reopen the COM port for manual BOOT.
        serial = open_application(device)
        try:
            return detect_chip(serial, connect_mode=mode, connect_attempts=3)
        except Exception:
            serial.close()
            raise

    if usb_identity(device) != identity:
        raise RuntimeError("接続前にUSBシリアル機器が変わりました。")
    progress("自動BOOTで書き込みモードに接続中")
    try:
        return detect("default-reset")
    except FatalError as error:
        if not str(error).startswith("Failed to connect to "):
            raise
        progress(f"自動BOOTで接続できませんでした。 {error}")
    if usb_identity(device) != identity:
        raise RuntimeError("接続先のUSBシリアル機器が変わりました。")
    try:
        return detect("no-reset")
    except FatalError as error:
        if not str(error).startswith("Failed to connect to "):
            raise
    if request_boot is None or not request_boot("自動BOOTで接続できませんでした。手動で再試行します。"):
        return None
    if usb_identity(device) != identity:
        raise RuntimeError("手動BOOT後にUSBシリアル機器が変わりました。")
    progress("手動BOOT後に書き込みモードの応答を確認中")
    try:
        return detect("no-reset")
    except FatalError as error:
        raise RuntimeError(f"手動BOOT後の接続に失敗しました。消去・書き込みは開始していません。 {error}") from error


def operate_esp32(device, identity, images, progress, *, baud=460800,
                  operation="new", request_boot=None, version="Rev.8.1", releases=None):
    from esptool.cmds import (
        attach_flash, erase_flash, erase_region, read_flash, reset_chip, run_stub, write_flash,
    )
    from esptool.targets.esp32 import ESP32ROM

    if usb_identity(device) != identity:
        raise RuntimeError("選択したUSBシリアル機器が変わりました。")
    if operation not in {"new", "update", "format", "reinstall"}:
        raise ValueError("未対応の操作です。")
    if operation in {"update", "format"}:
        progress("起動ファームのSTATUSを確認中")
        with open_application(device) as serial:
            if not releases:
                raise RuntimeError("データ保持を確認できる公開版がありません。")
            current, _ = require_player(serial, idle=True, allowed_versions=releases)
    rom = connect_for_operation(device, identity, request_boot, progress)
    if rom is None:
        return OperationResult("手動BOOTを中止しました。消去・書き込みは開始していません。", confirmed=False)
    with rom:
        if type(rom) is not ESP32ROM:
            raise RuntimeError("初代ESP32以外のチップです。")
        if rom.secure_download_mode or rom.get_secure_boot_enabled() or rom.get_flash_encryption_enabled():
            raise RuntimeError("保護されたデバイスへの書き込みはできません。")
        esp = run_stub(rom)
        if not esp.IS_STUB:
            raise RuntimeError("高速読み取りに必要なesptoolスタブを起動できませんでした。")
        attach_flash(esp)
        flash_id = esp.flash_id()
        if (flash_id & 0xFF) in (0, 0xFF) or ((flash_id >> 16) & 0xFF) != 0x16:
            raise RuntimeError("JEDEC IDで4 MiBのFlashを確認できません。")
        progress("書き込み対象確認済み：初代ESP32、Flash 4 MiB")
        if baud != 115200:
            progress(f"読み取り速度を {baud:,} bps に切替中")
            esp.change_baud(baud)
        if operation == "new":
            progress(f"全Flashの空き確認 0%（4 MiB、{baud:,} bps）")
            blank = b"\xff" * 0x10000
            for address in range(0, FLASH_BYTES, len(blank)):
                try:
                    data = read_flash(esp, address, len(blank), no_progress=True)
                except Exception as error:
                    raise RuntimeError(f"Flashの読み取りに失敗しました（0x{address:06X}）。{error}") from error
                if data != blank:
                    raise RuntimeError(f"Flashに既存データがあるか、読み取りが不完全です（0x{address:06X}）。")
                checked = address + len(blank)
                progress(f"全Flashの空き確認 {checked * 100 // FLASH_BYTES}%（{checked // 1024:,} / 4,096 KiB）")
        if operation in {"update", "format"}:
            progress("既存のブートローダー・パーティション・起動先を照合中")
            reference = dict(images)
            for address in (0x1000, 0x8000, 0xE000):
                expected = reference[address]
                if read_flash(esp, address, len(expected), no_progress=True) != expected:
                    raise RuntimeError(f"既存のFlash構成が承認済みの内容と異なります（0x{address:06X}）。")
            running = releases[current]["application"]
            if releases[current]["layout"] != releases[version]["layout"]:
                raise RuntimeError("更新元と選択版のFlash配置が一致しません。")
            app = read_flash(esp, 0x10000, running["bytes"], no_progress=True)
            if len(app) != running["bytes"] or hashlib.sha256(app).hexdigest() != running["sha256"]:
                raise RuntimeError("Flash上のアプリを対応済みの起動ファームとして確認できません。")
            images = [(0x10000, reference[0x10000])]
        if usb_identity(device) != identity:
            raise RuntimeError("書き込み直前にUSBシリアル機器が変わりました。")
        try:
            if operation == "format":
                progress("楽曲領域だけを消去中。USBを抜かないでください")
                erase_region(esp, FS_START, FS_BYTES)
                blank = b"\xff" * 0x10000
                for address in range(FS_START, FS_START + FS_BYTES, len(blank)):
                    if read_flash(esp, address, len(blank), no_progress=True) != blank:
                        raise RuntimeError(f"楽曲領域の消去検証に失敗しました 0x{address:X}")
            else:
                if operation == "reinstall":
                    progress("Flash全域を消去中。USBを抜かないでください")
                    erase_flash(esp)
                progress("書き込み中。USBを抜かないでください")
                write_flash(esp, images, flash_freq="keep", flash_mode="keep", flash_size="keep")
                progress("書き込み内容を読戻し検証中")
                for address, data in images:
                    if read_flash(esp, address, len(data), no_progress=True) != data:
                        raise RuntimeError(f"読戻し不一致 0x{address:X}")
        except Exception as error:
            raise RuntimeError(f"書き込み開始後の中断または検証失敗。状態を確認してください。 {error}") from error
        completed = "楽曲領域の消去済み" if operation == "format" else "書き込み・読戻し検証済み"
        initialize_fs = operation in {"new", "format", "reinstall"}
        progress(f"{completed}。起動確認中")
        try:
            reset_chip(esp)
        except Exception as error:
            fs_result = "\n楽曲領域：未初期化" if initialize_fs else ""
            return OperationResult(f"{completed}。リセットを確認できませんでした {error}{fs_result}", confirmed=False)
    return confirm_status(device, identity, completed, initialize_fs=initialize_fs, progress=progress,
                          version=current if operation == "format" else version)


def open_application(device):
    serial = Serial(port=None, baudrate=115200, timeout=0.2, write_timeout=1)
    serial.dtr = False
    serial.rts = False
    serial.port = device
    serial.open()
    return serial


def command(serial, name, timeout=3):
    prefix = b"@" + secrets.token_hex(2).upper().encode("ascii") + b" "
    serial.reset_input_buffer()
    serial.write(prefix + name + b"\n")
    deadline = time.monotonic() + timeout
    responses = []
    pending = bytearray()
    oversized = False
    while time.monotonic() < deadline:
        chunk = serial.read_until(size=512)
        if not oversized:
            pending.extend(chunk)
            oversized = len(pending) > 512
        if not chunk.endswith(b"\n"):
            continue
        line = b"" if oversized else bytes(pending).rstrip(b"\r\n")
        pending.clear()
        oversized = False
        if not line.startswith(prefix):
            continue
        message = line[len(prefix):]
        if message.startswith(b"ERR "):
            raise RuntimeError(message.decode("ascii", "replace"))
        if message == b"OK " + name:
            return responses
        responses.append(message)
    raise RuntimeError(f"{name.decode('ascii')} の応答がありません。")


def require_player(serial, *, idle=False, allowed_versions=(), mode_optional=False):
    return require_status(command(serial, b"STATUS"), "ESP32", idle=idle,
                          allowed_versions=allowed_versions, mode_optional=mode_optional)


def confirm_status(device, identity, completed, *, initialize_fs, progress, version):
    for _ in range(3):
        time.sleep(1)
        try:
            if usb_identity(device) != identity:
                break
            with open_application(device) as serial:
                _, mode = require_player(serial, allowed_versions=(version,), mode_optional=True)
                result = f"{completed}。\n起動ファーム確認済み：ESP32 / {version} / {mode}"
                if not initialize_fs:
                    return OperationResult(result, confirmed=True)
                if mode != "PLAYER":
                    return OperationResult(f"{result}\n楽曲領域は未確認です。USBの起動ファーム確認を再実行してください。", confirmed=False)
                try:
                    progress(f"{result}\n楽曲領域をフォーマット中")
                    rows = command(serial, b"FSINFO")
                    if not any(row.startswith(b"FS mounted=1 ") for row in rows):
                        command(serial, b"FORMAT", timeout=15)
                    progress(f"{result}\n楽曲領域のマウントと曲数を確認中")
                    rows = command(serial, b"FSINFO")
                    if any(row.startswith(b"FS mounted=1 ") and b"count=0" in row.split() for row in rows):
                        return OperationResult(f"{result}\n楽曲領域：フォーマット・マウント確認済み（0曲）", confirmed=True)
                    return OperationResult(f"{result}\n楽曲領域：フォーマット応答あり、マウントまたは曲数が未確認", confirmed=False)
                except (OSError, RuntimeError, SerialException) as error:
                    return OperationResult(f"{result}\n楽曲領域：フォーマット結果を確認できませんでした。 {error}", confirmed=False)
        except (OSError, RuntimeError, SerialException):
            continue
    fs_result = "\n楽曲領域：未初期化" if initialize_fs else ""
    return OperationResult(f"{completed}。\n起動ファーム：未確認{fs_result}", confirmed=False)
