"""Initial UF2 installation on an empty RP2350-Zero."""
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile
import time

from esp32_install import command, open_application
from operation_result import OperationResult
from firmware_package import inspect_uf2, require_status
from serial import Serial

USB_ROOT = re.compile(r"USB\\VID_2E8A&PID_000F\\([A-Z0-9]+)\Z", re.I)
APP_START = 0x10000000
FS_START = 0xFE000
FS_END = 0x3FE000
NUKE_HASH = "f3c3b6a62d2d7e944f336bc2ec73393f00adfbb56b6fa7440ba7ee3d5ad5b49d"
FLASH_SIZE = 4 * 1024 * 1024
NUKE_PAGE = b"NUKE" + bytes(252)
PICOTOOL_DIR = Path(__file__).resolve().parent / "Picotool"
PICOTOOL_HASHES = {
    "picotool.exe": "5872ad88c998a4844ff43a63ed49ad084da6e0fe218c9960b285f297e7055bc5",
    "libwinpthread-1.dll": "5091b85a2a73b82aa3cf433f51af338f6245319d1c041bc26b42a61cbdb2f880",
}
ENUMERATE = r"""
$ErrorActionPreference='Stop'
function Get-UsbParent($id) {
  for($i=0; $i -lt 10 -and $id; $i++){
    if($id -match '^USB\\VID_[0-9A-F]{4}&PID_[0-9A-F]{4}\\'){
      $loc = (Get-PnpDeviceProperty -InstanceId $id -KeyName 'DEVPKEY_Device_LocationPaths' -ErrorAction SilentlyContinue).Data
      return @{id=$id; location=@($loc | Where-Object { $_ -match '#USB\(' } | Select-Object -First 1)[0]}
    }
    $id = (Get-PnpDeviceProperty -InstanceId $id -KeyName 'DEVPKEY_Device_Parent' -ErrorAction SilentlyContinue).Data
  }
}
$records=@(
  foreach($disk in (Get-CimInstance Win32_DiskDrive | Where-Object InterfaceType -eq 'USB')){
    $usb=Get-UsbParent $disk.PNPDeviceID
    if($usb.id -notmatch '^USB\\VID_2E8A&PID_000F\\'){ continue }
    foreach($part in (Get-CimAssociatedInstance -InputObject $disk -ResultClassName Win32_DiskPartition)){
      foreach($volume in (Get-CimAssociatedInstance -InputObject $part -ResultClassName Win32_LogicalDisk)){
        @{drive=$volume.DeviceID; id=$usb.id; location=$usb.location}
      }
    }
  }
  foreach($device in (Get-PnpDevice -Class Ports -PresentOnly -ErrorAction SilentlyContinue)){
    if($device.FriendlyName -notmatch '\((COM[0-9]+)\)$'){ continue }
    $com=$Matches[1]
    $usb=Get-UsbParent $device.InstanceId
    if($usb.location){ @{port=$com; id=$usb.id; location=$usb.location} }
  }
)
ConvertTo-Json -InputObject $records -Compress -Depth 3
"""


def run_process(args, timeout):
    return subprocess.run(args, capture_output=True, timeout=timeout, creationflags=subprocess.CREATE_NO_WINDOW)


def inventory():
    powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    result = run_process([str(powershell), "-NoProfile", "-NonInteractive", "-Command", ENUMERATE], 20)
    if result.returncode:
        raise RuntimeError("WindowsのUSB機器情報を取得できませんでした。")
    return json.loads(result.stdout.decode("ascii"))


def bootsel_targets(records):
    targets = {}
    for record in records:
        drive = record.get("drive", "")
        match = USB_ROOT.fullmatch(record.get("id") or "")
        if not re.fullmatch(r"[A-Z]:", drive) or not match or not record.get("location"):
            continue
        try:
            with Path(drive + "/INFO_UF2.TXT").open("rb") as stream:
                info = stream.read(4097)
        except OSError:
            continue
        if len(info) <= 4096 and b"RP2350" in info.upper() and b"RP2040" not in info.upper():
            targets[drive] = (record["id"], record["location"], match[1])
    return targets


def checked_picotool():
    for name, expected in PICOTOOL_HASHES.items():
        try:
            with (PICOTOOL_DIR / name).open("rb") as stream:
                actual = hashlib.file_digest(stream, "sha256").hexdigest()
        except OSError as error:
            raise RuntimeError("同梱のpicotoolを読み込めません。検収用EXEを入れ直してください。") from error
        if actual != expected:
            raise RuntimeError("検収用picotoolのSHA-256が一致しません。")
    return PICOTOOL_DIR / "picotool.exe"


def inspect_picotool():
    result = run_process([str(checked_picotool()), "version"], 10)
    if result.returncode or b"picotool v2.0.0" not in result.stdout:
        raise RuntimeError("同梱のpicotoolを起動できませんでした。")


def check_initial_flash(dump):
    if dump.stat().st_size != FLASH_SIZE:
        raise RuntimeError("Flash全域の読み取り結果が4 MiBではありません。")
    with dump.open("rb") as stream:
        first_page = stream.read(len(NUKE_PAGE))
        if first_page not in (NUKE_PAGE, b"\xff" * len(NUKE_PAGE)):
            raise RuntimeError("Flash先頭に既存データがあります。RP2350の更新は無効です。")
        offset = len(first_page)
        while chunk := stream.read(65536):
            if chunk != b"\xff" * len(chunk):
                first = next(index for index, value in enumerate(chunk) if value != 0xff)
                raise RuntimeError(f"Flashに既存データがあります（0x{offset + first:06X}）。RP2350の更新は無効です。")
            offset += len(chunk)
        if offset != FLASH_SIZE:
            raise RuntimeError("Flash全域を確認できませんでした。")
    return first_page == NUKE_PAGE


def prepare_bootsel(drive, identity, progress):
    progress("同じRP2350 BOOTSELドライブであることを確認中")
    if bootsel_targets(inventory()).get(drive) != identity:
        raise RuntimeError("対象のBOOTSELドライブが変わりました。")
    tool = checked_picotool()
    selector = ["--vid", "0x2e8a", "--pid", "0x000f", "--ser", identity[2]]
    information = run_process([str(tool), "info", "-d", *selector], 20)
    if information.returncode:
        raise RuntimeError(
            "BOOTSELドライブは見つかりましたが、PICOBOOTに接続できません。\n"
            "デバイスマネージャーでRP2 BootのPICOBOOTインターフェースにWinUSBが"
            "割り当てられているか確認してください。"
        )
    fields = dict(re.findall(r"^\s*([^:\r\n]+):\s*([^\r\n]+)", information.stdout.decode("ascii", "replace"), re.M))
    if any(fields.get(key) != value for key, value in {
        "type": "RP2350", "package": "QFN60", "current cpu": "ARM",
        "secure boot": "0", "flash size": "4096K",
    }.items()):
        raise RuntimeError("PICOBOOTで対応するRP2350（ARM、4 MiB、Secure Boot無効）を確認できませんでした。")
    return tool, selector


def read_flash(tool, selector, destination):
    result = run_process([str(tool), "save", "-a", *selector, str(destination)], 90)
    if result.returncode or not destination.is_file() or destination.stat().st_size != FLASH_SIZE:
        raise RuntimeError("PICOBOOTで4 MiBのFlash全域を読み取れませんでした。")
    return destination


def copy_uf2(drive, identity, data, name):
    if bootsel_targets(inventory()).get(drive) != identity:
        raise RuntimeError("コピー直前にBOOTSELドライブが変わりました。")
    try:
        with Path(drive + "/" + name).open("xb") as stream:
            stream.write(data)
    except OSError as error:
        raise RuntimeError(f"UF2コピーの完了を確認できません。書き込み結果は不明です。 {error}") from error


def require_rp_player(serial, *, idle=False, allowed_versions=()):
    return require_status(command(serial, b"STATUS"), "RP2350", idle=idle,
                          allowed_versions=allowed_versions)


def open_rp_application(port):
    serial = open_application(port)
    try:
        # Arduino-Pico USB CDC only transmits when the host asserts DTR.
        serial.dtr = True
        time.sleep(0.3)
        return serial
    except BaseException:
        serial.close()
        raise


def application_ports(records):
    return {row["port"]: (row["id"], row["location"]) for row in records
            if "port" in row and re.match(r"USB\\VID_2E8A&PID_(?:10B0|11B0|50B0|51B0|90B0|91B0|D0B0|D1B0)\\", row["id"], re.I)}


def wait_bootsel(location, serial_number=None, seconds=15):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        matches = [(drive, identity) for drive, identity in bootsel_targets(inventory()).items()
                   if identity[1] == location and (serial_number is None or identity[2].casefold() == serial_number.casefold())]
        if len(matches) == 1:
            return matches[0]
        time.sleep(0.5)
    return None


def enter_bootsel(port, identity, request_boot, progress, *, allowed_versions=()):
    if application_ports(inventory()).get(port) != identity:
        raise RuntimeError("対象のUSBシリアル機器が変わりました。")
    normal_id, location = identity
    serial_number = normal_id.rsplit("\\", 1)[-1]
    if not re.fullmatch(r"[0-9A-F]{16}", serial_number, re.I):
        raise RuntimeError("通常起動中のRP2350のUSB個体番号を確認できません。")
    with open_rp_application(port) as serial:
        version, _ = require_rp_player(serial, idle=True, allowed_versions=allowed_versions)
    if application_ports(inventory()).get(port) != identity:
        raise RuntimeError("起動ファーム確認後にUSBシリアル機器が変わりました。")
    progress("RP2350を自動でBOOTSELに切り替え中")
    try:
        with Serial(port=port, baudrate=9600, timeout=0.3) as serial:
            serial.dtr = True
            time.sleep(0.1)
            serial.dtr = False
            serial.baudrate = 1200
    except OSError:
        pass
    match = wait_bootsel(location, serial_number, seconds=10)
    if match:
        return *match, version
    if not request_boot("同じUSBポートに接続したまま、対象基板をBOOTSELへ切り替えてください。"):
        return None
    match = wait_bootsel(location, serial_number)
    return (*match, version) if match else None


def operate_rp2350(device, identity, uf2, progress, request_boot, operation, nuke=None,
                   *, version="Rev.8.1", releases=None):
    if operation not in {"new", "update", "format", "reinstall"}:
        raise ValueError("未対応の操作です。")
    if operation == "reinstall" and (nuke is None or hashlib.sha256(nuke).hexdigest() != NUKE_HASH):
        raise RuntimeError("再インストール用NUKEのSHA-256が一致しません。")
    if operation in {"update", "format"} and not releases:
        raise RuntimeError("データ保持を確認できる公開版がありません。")
    app = inspect_uf2(uf2)
    if device.startswith("COM"):
        match = enter_bootsel(device, identity, request_boot, progress,
                              allowed_versions=releases if operation in {"update", "format"} else ())
        if match is None:
            return OperationResult("同じUSBポートにBOOTSELを確認できません。消去・書き込みは開始していません。", confirmed=False)
        drive, identity, current = match
    elif operation in {"update", "format"}:
        raise RuntimeError("更新・FSフォーマットは通常起動中のCOMポートから開始してください。")
    else:
        drive = device
    tool, selector = prepare_bootsel(drive, identity, progress)
    with tempfile.TemporaryDirectory(prefix="msonix-rp2350-") as folder:
        work = Path(folder)
        if operation == "reinstall":
            progress("NUKEを転送中。Flash全域を消去します。")
            copy_uf2(drive, identity, nuke, "MSoniX_NUKE.UF2")
            # NUKE may come back before Windows reports a missing volume.
            # The subsequent full readback must independently prove erasure.
            progress("NUKE完了と同じ個体のBOOTSEL再接続を待機中")
            deadline = time.monotonic() + 45
            dump = work / "after-nuke.bin"
            while time.monotonic() < deadline:
                time.sleep(2)
                match = wait_bootsel(identity[1], identity[2], seconds=8)
                if match is None:
                    continue
                drive, identity = match
                try:
                    tool, selector = prepare_bootsel(drive, identity, progress)
                    dump.unlink(missing_ok=True)
                    read_flash(tool, selector, dump)
                    # The Raspberry Pi image leaves the entire flash erased.
                    if not check_initial_flash(dump):
                        break
                except (OSError, RuntimeError, subprocess.SubprocessError):
                    continue
            else:
                raise RuntimeError("NUKE後の消去済み状態と同じRP2350を確認できません。ファームは未書き込みです。")
        progress("PICOBOOTでFlash全域を確認中")
        if operation != "reinstall":
            dump = read_flash(tool, selector, work / "before.bin")
        if operation in {"new", "reinstall"}:
            if check_initial_flash(dump):
                progress("NUKEの目印と残り全域の消去済み状態を確認しました。")
            progress("ファームウェアUF2をコピー中。USBを抜かないでください")
            copy_uf2(drive, identity, uf2, "MSoniX_RP2350.UF2")
            completed = "UF2コピー完了。Flashの読戻し検証は未実施です。"
        else:
            before = dump.read_bytes()
            running = releases[current]["application"]
            if (releases[current]["layout"] != releases[version]["layout"]
                    or hashlib.sha256(before[:running["bytes"]]).hexdigest() != running["sha256"]):
                raise RuntimeError("Flash上の起動イメージまたは配置が承認済み構成と一致しません。")
            # Include unchanged padding to the erase-sector boundary.
            app_end = (len(app) + 4095) & ~4095
            if app_end > FS_START:
                raise RuntimeError("アプリの書き込み範囲がLittleFS領域と重なります。")
            offset, payload = ((0, app + before[len(app):app_end]) if operation == "update"
                               else (FS_START, b"\xff" * (FS_END - FS_START)))
            end = offset + len(payload)
            source = work / "region.bin"
            source.write_bytes(payload)
            if bootsel_targets(inventory()).get(drive) != identity:
                raise RuntimeError("処理直前にBOOTSELドライブが変わりました。")
            progress("アプリ領域を書き込み中" if operation == "update" else "LittleFS領域だけを初期化中")
            result = run_process([str(tool), "load", "--ignore-partitions", "-v", str(source),
                                  "-t", "bin", "-o", hex(APP_START + offset), *selector], 180)
            if result.returncode:
                detail = (result.stderr or result.stdout).decode("utf-8", "replace").strip()
                raise RuntimeError(f"領域処理が失敗しました（終了コード {result.returncode}）。"
                                   f"開始後のFlash状態は不明です。\n{detail[-1200:]}")
            after = read_flash(tool, selector, work / "after.bin").read_bytes()
            if after != before[:offset] + payload + before[end:]:
                raise RuntimeError("読戻しが一致しません。再起動前に停止しました。")
            completed = "アプリ領域の書き込み・読戻し確認済み。" if operation == "update" else "LittleFS領域の消去・読戻し確認済み。"
            if run_process([str(tool), "reboot", "-a", *selector], 20).returncode:
                return OperationResult(f"{completed} 再起動を確認できません。", confirmed=False)
    return confirm_rp_boot(identity, completed, operation, progress,
                           version=current if operation == "format" else version)


def confirm_rp_boot(identity, completed, operation, progress, *, version):
    progress(f"{completed} USB再接続と起動ファームを確認中")
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        time.sleep(1)
        records = inventory()
        candidates = [port for port, (normal_id, location) in application_ports(records).items()
                      if location == identity[1] and normal_id.rsplit("\\", 1)[-1].casefold() == identity[2].casefold()]
        if any(row.get("id") == identity[0] for row in records) or len(candidates) != 1:
            continue
        try:
            with open_rp_application(candidates[0]) as serial:
                require_rp_player(serial, allowed_versions=(version,))
                if operation in {"new", "format", "reinstall"}:
                    fs_rows = command(serial, b"FSINFO")
                    if not any(row.startswith(b"FS mounted=1 ") and b"count=0" in row.split() for row in fs_rows):
                        return OperationResult(f"{completed}\n起動ファーム確認済み。LittleFSは未確認です。", confirmed=False)
                    completed += "\n楽曲領域：マウント確認済み（0曲）"
        except (OSError, RuntimeError):
            continue
        return OperationResult(f"{completed}\n起動ファーム確認済み：RP2350 / {version} / PLAYER", confirmed=True)
    return OperationResult(f"{completed}\nUSB再接続または起動ファームは未確認です。", confirmed=False)
