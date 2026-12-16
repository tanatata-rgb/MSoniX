"""MSoniX Installer Rev.2.0 for Windows."""
import json
import os
from pathlib import Path
from queue import Empty, SimpleQueue
import subprocess
import sys
from threading import Thread
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk
import logging

from serial.tools import list_ports
from firmware_package import INSTALLER_VERSION, MODELS, recovery_image, validate_package, versions
from manager_handoff import MANAGER_PATH, NOTICE, ManagerLaunch
from operation_result import OperationResult
from release_catalog import CATALOG
from esp32_install import first_install_images, open_application, operate_esp32, require_player, usb_identity
from rp2350_install import (
    application_ports, bootsel_targets, inspect_picotool, inventory, open_rp_application,
    operate_rp2350, require_rp_player,
)

ESP_ACTIONS = {
    "new": ("初回書き込み", "全Flashの空きを確認してから書き込みます。"),
    "update": ("ファーム更新", "起動ファームとFlash構成を照合して、アプリ領域だけを書き換えます。楽曲・保存設定は保持します。"),
    "format": ("FSフォーマット", "楽曲と楽曲領域内のデータが消えます。ファームウェア、音量、Bluetooth設定は保持します。"),
    "reinstall": ("全消去して再インストール", "Flash全域を消去し、ファーム書き込み後に楽曲領域をフォーマットします。楽曲、音量、Bluetooth設定は失われます。"),
}

def main():
    root_path = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
    log_dir = Path(os.environ["LOCALAPPDATA"]) / "MSoniX Installer"
    log_issue = ""
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        logging.basicConfig(filename=log_dir / "installer.log", encoding="utf-8",
                            level=logging.INFO, format="%(asctime)s %(message)s")
    except OSError as error:
        log_issue = f"ログを保存できませんでした {error}"
    root = tk.Tk()
    root.title("MSoniX Installer Rev.2.0")
    root.minsize(680, 420)
    panel = ttk.Frame(root, padding=20)
    panel.pack(fill="both", expand=True)
    ttk.Label(panel, text="MSoniX Installer", font=("Segoe UI", 19, "bold")).pack(anchor="w")
    ttk.Label(panel, text="RP2350 / ESP32 の導入・更新・復旧", padding=(0, 4, 0, 14)).pack(anchor="w")
    model = tk.StringVar(value="RP2350")
    selection = ttk.Frame(panel)
    selection.pack(fill="x")
    ttk.Label(selection, text="対象機種").pack(side="left")
    choice = ttk.Combobox(selection, textvariable=model, values=MODELS, state="readonly", width=12)
    choice.pack(side="left", padx=(6, 18))
    ttk.Label(selection, text="ファームウェア").pack(side="left")
    selected_version = tk.StringVar()
    version_choice = ttk.Combobox(selection, textvariable=selected_version, state="readonly", width=14)
    version_choice.pack(side="left", padx=6)
    result = tk.Text(panel, height=11, wrap="word", state="disabled")
    result.pack(fill="both", expand=True, pady=(10, 8))
    controls = ttk.Frame(panel)
    controls.pack(fill="x")
    port = tk.StringVar()
    port_choice = ttk.Combobox(controls, textvariable=port, state="readonly", width=12)
    port_choice.pack(side="left")
    slow_read = tk.BooleanVar()
    speed_choice = ttk.Checkbutton(controls, text="低速通信", variable=slow_read)
    speed_choice.pack(side="left")
    actions = ttk.Frame(panel, padding=(0, 8, 0, 0))
    actions.pack(fill="x")
    events = SimpleQueue()
    busy = False
    rp_drives = {}
    rp_ports = {}
    valid = False

    def display(lines):
        result.configure(state="normal")
        result.delete("1.0", "end")
        result.insert("1.0", "\n".join(lines))
        result.configure(state="disabled")

    def action_states():
        target, device = model.get(), port.get()
        for operation, button in zip(ESP_ACTIONS, action_buttons):
            supported = target == "ESP32" or operation in {"new", "reinstall"} or device in rp_ports
            enabled = valid and bool(device) and supported and not busy and not log_issue
            button.configure(state="normal" if enabled else "disabled")
        ready = bool(device) and (target == "ESP32" or device in rp_ports)
        identify_button.configure(state="normal" if ready and not busy else "disabled")

    def refresh(_event=None):
        nonlocal valid
        target = model.get()
        verified = {}
        errors = []
        for candidate in versions(CATALOG, target):
            try:
                verified[candidate] = validate_package(root_path, target, candidate)
            except (OSError, ValueError, RecursionError) as error:
                errors.append(f"{candidate} {error}")
        version_choice.configure(values=tuple(verified))
        if selected_version.get() not in verified:
            selected_version.set(next(iter(verified), ""))
        lines = []
        valid = bool(verified)
        ports = []
        if valid:
            lines = ["SHA-256照合済み", *verified[selected_version.get()]]
        if errors:
            lines += ["配布ファイルを確認できませんでした", *errors]
        try:
            rp_drives.clear()
            rp_ports.clear()
            if target == "RP2350":
                records = inventory()
                rp_drives.update(bootsel_targets(records))
                rp_ports.update(application_ports(records))
                ports = sorted(rp_drives) + sorted(rp_ports)
                lines.append("\nRP2350 BOOTSELドライブ " + (", ".join(rp_drives) or "なし"))
                lines.append("RP2350 USBシリアル候補 " + (", ".join(rp_ports) or "なし"))
            else:
                ports = sorted(port.device for port in list_ports.comports())
                lines.append("\nUSBシリアル候補 " + (", ".join(ports) or "なし"))
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
            lines.append(f"\n接続候補の取得に失敗しました {error}")
        if target == "RP2350":
            lines.append("通常起動中はCOMを、BOOTSEL中はドライブを選んでください。\n対象はWaveshare RP2350-Zero（4 MiB）です。")
        else:
            lines.append("Managerとシリアルモニターを閉じ、対象のCOMポートを選んでください。")
        if log_issue:
            lines.append(log_issue)
        logging.info("%s %s", target, lines[0].splitlines()[0])
        port_choice.configure(values=ports)
        if port.get() not in ports:
            port.set("")
        action_states()
        display(lines)

    def restore_controls():
        nonlocal busy
        busy = False
        choice.configure(state="readonly")
        version_choice.configure(state="readonly")
        port_choice.configure(state="readonly")
        speed_choice.configure(state="normal")
        refresh_button.configure(state="normal")
        action_states()

    def start_manager(result):
        def failed(error):
            message = (f"Managerの起動を確認できませんでした。 {error}\n"
                       f"配布ZIPの展開状態を確認し、必要に応じて {MANAGER_PATH} を手動で開いてください。")
            logging.warning("%s", message)
            display([result.message, message])
            restore_controls()

        def poll_manager(launch):
            try:
                ready = launch.ready()
            except (OSError, RuntimeError) as error:
                failed(error)
                return
            if ready:
                logging.info("Manager Rev.8.1の画面を確認しました。Installerを終了します。")
                root.destroy()
            else:
                root.after(150, poll_manager, launch)

        def launch_manager():
            try:
                launch = ManagerLaunch(root_path)
            except (OSError, RuntimeError) as error:
                failed(error)
                return
            root.after(150, poll_manager, launch)

        display([result.message, NOTICE])
        logging.info("%s", NOTICE)
        root.after(700, launch_manager)

    def poll_write():
        try:
            while True:
                finished, message = events.get_nowait()
                if finished == "boot":
                    text, response = message
                    rp = model.get() == "RP2350"
                    steps = ("BOOTを押したままRESETを押して離し、最後にBOOTを離してください。"
                             "RESETがない場合は、BOOTを押したまま同じUSBポートに接続し直してください。"
                             if rp else "BOOTを押し続けたままEN（RESET）を押して離し、最後にBOOTを離してください。")
                    response.put(messagebox.askokcancel(
                        "手動BOOTSEL" if rp else "手動BOOT",
                        f"{text}\n\n"
                        f"{steps}\n"
                        "操作が済んだらOKを押してください。",
                        parent=root, default="cancel",
                    ))
                    continue
                if finished:
                    result = message
                    logging.info("%s %s", model.get(), result.message)
                    if result.confirmed:
                        start_manager(result)
                    else:
                        display([result.message, "Installerで結果を確認してください。"])
                        restore_controls()
                    return
                display([message])
                logging.info("%s %s", model.get(), message)
        except Empty:
            root.after(120, poll_write)

    def start_write(operation):
        nonlocal busy
        if busy or log_issue or not valid:
            return
        target = model.get()
        device = port.get()
        if not device:
            messagebox.showinfo("対象を選択", "一覧から書き込み対象を選択してください。")
            return
        try:
            if target == "RP2350":
                if operation in {"update", "format"} and device not in rp_ports:
                    raise RuntimeError("通常起動中のRP2350のCOMポートを選んでください。")
                identity = rp_ports[device] if device in rp_ports else rp_drives[device]
            else:
                identity = usb_identity(device)
        except (KeyError, OSError, RuntimeError) as error:
            display([str(error)])
            return
        release_version = selected_version.get()
        releases = CATALOG["targets"][target]
        baud = 115200 if slow_read.get() else 460800
        title, warning = ESP_ACTIONS[operation]
        prompt = f"対象 {device} / 初代ESP32（4 MiB）\n選択ファームウェア {release_version}\n\n{warning}"
        if target == "RP2350":
            rp_warning = {
                "new": "空のFlashを確認して書き込みます。",
                "update": "承認済みの起動ファームと配置を照合して、アプリ領域だけを書き換えます。楽曲・保存設定は保持します。",
                "format": "LittleFS領域を初期化します。楽曲と音量設定は消去されます。",
                "reinstall": "NUKEでFlash全域を消去して入れ直します。楽曲と音量設定は消去されます。",
            }
            prompt = f"対象 {device} / Waveshare RP2350-Zero（4 MiB）\n選択ファームウェア {release_version}\n\n{rp_warning[operation]}"
        if operation in {"format", "reinstall"}:
            answer = simpledialog.askstring(title, f"{prompt}\n\n実行する場合は {device} と入力してください。", parent=root)
            approved = answer is not None and answer.strip().upper() == device.upper()
        else:
            approved = messagebox.askyesno(title, prompt, default="no", parent=root)
        if not approved:
            return
        busy = True
        for widget in (choice, version_choice, port_choice, speed_choice, refresh_button,
                       identify_button, *action_buttons):
            widget.configure(state="disabled")

        def request_boot(text):
            response = SimpleQueue()
            events.put(("boot", (text, response)))
            return response.get()

        def worker():
            try:
                images = []
                used = validate_package(root_path, target, release_version, images=images)
                logging.info("model=%s version=%s operation=%s files=%s", target, release_version,
                             operation, ", ".join(used))
                progress = lambda step: events.put((False, step))
                if target == "RP2350":
                    nuke = None
                    if operation == "reinstall":
                        nuke = recovery_image(root_path)
                        logging.info("model=RP2350 recovery_file=flash_nuke.uf2")
                    result = operate_rp2350(device, identity, images[0][1], progress, request_boot, operation, nuke,
                                             version=release_version, releases=releases)
                else:
                    result = operate_esp32(device, identity, first_install_images(images), progress,
                                            baud=baud, operation=operation, request_boot=request_boot,
                                            version=release_version, releases=releases)
            except Exception as error:
                result = OperationResult(f"処理を停止しました。 {error}", confirmed=False)
            # Both backends return after serial handles and subprocesses have closed.
            events.put((True, result))

        Thread(target=worker, daemon=True).start()
        root.after(120, poll_write)

    def identify():
        nonlocal busy
        target = model.get()
        device = port.get()
        if not device or (target == "RP2350" and device not in rp_ports):
            messagebox.showinfo("対象を選択", "通常起動中のCOMポートを選んでください。", parent=root)
            return
        busy = True
        previous_states = [(button, button.cget("state")) for button in action_buttons]
        for widget in (choice, version_choice, port_choice, speed_choice, refresh_button,
                       identify_button, *action_buttons):
            widget.configure(state="disabled")
        display([f"{device} のSTATUSを確認中。{target}は通常起動のままにしてください。"])

        def worker():
            try:
                current_identity = (lambda: application_ports(inventory()).get(device)) if target == "RP2350" else (lambda: usb_identity(device))
                identity = current_identity()
                if identity is None:
                    raise RuntimeError("対象のCOMポートを確認できません。")
                open_port = open_rp_application if target == "RP2350" else open_application
                with open_port(device) as serial:
                    if target == "RP2350":
                        running, mode = require_rp_player(serial)
                    else:
                        running, mode = require_player(serial, mode_optional=True)
                if current_identity() != identity:
                    raise RuntimeError("確認中にUSBシリアル機器が変わりました。")
                message = f"{device} 起動ファーム確認済み：{target} / {running} / {mode}"
            except (OSError, RuntimeError, subprocess.SubprocessError) as error:
                message = f"{device} 起動ファームを確認できませんでした。 {error}"
            events.put((True, message, previous_states))

        def poll_identity():
            nonlocal busy
            try:
                _, message, states = events.get_nowait()
            except Empty:
                root.after(120, poll_identity)
                return
            busy = False
            choice.configure(state="readonly")
            version_choice.configure(state="readonly")
            port_choice.configure(state="readonly")
            for widget in (speed_choice, refresh_button, identify_button):
                widget.configure(state="normal")
            for button, state in states:
                button.configure(state=state)
            display([message])
            logging.info("%s %s", target, message)

        Thread(target=worker, daemon=True).start()
        root.after(120, poll_identity)

    choice.bind("<<ComboboxSelected>>", refresh)
    version_choice.bind("<<ComboboxSelected>>", refresh)
    port_choice.bind("<<ComboboxSelected>>", lambda _: action_states())
    refresh_button = ttk.Button(controls, text="再検出", command=refresh)
    refresh_button.pack(side="left", padx=4)
    identify_button = ttk.Button(controls, text="起動ファーム確認", command=identify)
    identify_button.pack(side="left", padx=4)
    action_buttons = []
    for operation, (label, _) in ESP_ACTIONS.items():
        button = ttk.Button(actions, text=label, command=lambda key=operation: start_write(key))
        button.pack(side="left", padx=(0, 6))
        action_buttons.append(button)
    root.protocol("WM_DELETE_WINDOW", lambda: root.destroy() if not busy else
                  messagebox.showinfo("処理中", "書き込み処理が終了するまでお待ちください。"))
    refresh()
    root.mainloop()


if __name__ == "__main__":
    if sys.argv[1:2] == ["--inspect"] and len(sys.argv) in (2, 3):
        base = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
        report = Path(sys.argv[2]) if len(sys.argv) == 3 else None
        try:
            count = sum(len(validate_package(base, model, version))
                        for model in MODELS for version in versions(CATALOG, model))
            recovery_image(base)
            inspect_picotool()
            from esptool import __version__ as esptool_version
            outcome = {"ok": True, "files": count, "installer": INSTALLER_VERSION,
                       "esptool": esptool_version, "frozen": bool(getattr(sys, "frozen", False))}
        except Exception as error:
            outcome = {"ok": False, "error": str(error)}
        if report:
            report.write_text(json.dumps(outcome, ensure_ascii=False), encoding="utf-8")
        raise SystemExit(0 if outcome["ok"] else 1)
    else:
        main()
