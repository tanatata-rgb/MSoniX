#!/usr/bin/env python3
"""MSoniX Manager Rev.8.1 — MGS conversion and USB CDC/LittleFS manager."""
from collections import deque
from rev8_protocol import parse_playinfo, parse_track, parse_diag, parse_tagged, validate_status, parse_bluetooth
from diagnostics import DiagnosticsWindow
import gzip
import json
import os
from tkinter import simpledialog
import math
import pathlib
import queue
import re
import subprocess
import struct
import sys
import tempfile
import threading
import time
import traceback
import zlib
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from vgm_send import converter_path, inspect_vgm
from vgm_fade import fade_vgm
from mgs_metadata import read_mgs_header
from gd3_metadata import add_mgs_tag, read_file, display, parse_line, read_tag

VALID = re.compile(r'^[A-Za-z0-9_-][A-Za-z0-9_.-]{0,50}\.(?:vgm|vgz)$', re.I)
RATE = 44100
FADE_SECONDS = 10
INFINITE_CAP = 3600


BT_GUIDANCE = 'Bluetooth未接続：ESP32本体でスピーカーを選択してください。'

BT_UNKNOWN = 'Bluetooth状態を確認中です。ESP32本体の接続状態を確認してください。'


def supports_bt_notification(session):
    return bool(session and session.capabilities.get('model') == 'ESP32'
                and session.capabilities.get('mode') == 'PLAYER'
                and session.capabilities.get('btnotify') == '1')


def bluetooth_snapshot(session, now=None):
    if not supports_bt_notification(session) or getattr(session, 'read_error', None):
        return None
    sample = getattr(session, 'bluetooth_sample', None)
    now = time.monotonic() if now is None else now
    return sample[1] if sample and now - sample[0] <= 35 else None


def bluetooth_block_reason(session):
    if not session or session.capabilities.get('model') != 'ESP32':
        return None
    snapshot = bluetooth_snapshot(session)
    return (None if snapshot and snapshot.state == 'CONNECTED'
            else BT_GUIDANCE if snapshot else BT_UNKNOWN)


class DeviceCommandError(RuntimeError):
    """本体から受信した確定ERR。通信途絶とは区別する。"""


class PortSession:
    """Exactly one reader owns USB CDC input, including during file transfer."""
    def __init__(self, port, rx_callback):
        import serial
        self.port = port
        # ポートを開く前に自動リセット用の制御線を非アクティブにする。
        self.serial = serial.Serial(port=None, baudrate=115200, timeout=0.1, write_timeout=3,
                                    rtscts=False, dsrdtr=False, xonxoff=False)
        self.serial.dtr = False
        self.serial.rts = False
        self.serial.port = port
        self.serial.open()
        self.responses = queue.Queue(maxsize=4096)
        self.request_number = 0
        self.request_id = None
        self.track = None
        self.track_tags = {}
        self.track_lock = threading.Lock()
        self.diag_lock = threading.Lock()
        self.diag_rows = deque(maxlen=3600)
        self.raw_diag = deque(maxlen=12000)
        self.bytes_rx = self.bytes_tx = 0
        self.response_ms = None
        self.response_history=deque(maxlen=1024)
        self.capacity = None
        self.file_count = None
        self.transfer_rate = None
        self.diag_caps = {}
        self.diag_enabled = None
        self.bluetooth_sample = None
        self.bt_poll_at = 0.0
        self.session_start = time.monotonic()
        self.rx_callback = rx_callback
        self.closing = threading.Event()
        self.read_error = None
        self.telemetry = None
        self.list_pending = False
        self.telemetry_rx = 0
        self.telemetry_bad = 0
        self.telemetry_batch = 0
        self.playinfo_supported = False
        self.capabilities = {}
        self.part_state = None
        self.ready_count = 0
        self.ready_handled = 0
        self.binary_remaining = 0
        self.binary_data = bytearray()
        self.binary_ready = threading.Event()
        self.thread = threading.Thread(target=self._read_loop, daemon=True)
        self.thread.start()
        # Opening a serial port can take a moment on Windows/USB CDC.
        time.sleep(0.8)

    def start_request(self, cmd):
        # 単一の操作ワーカーから呼ぶ。転送終端まで同じIDを維持。
        if self.request_number >= 65535:
            raise RuntimeError('要求ID上限：再接続してください')
        if self.read_error:
            raise RuntimeError(self.read_error)
        self.discard_responses()
        self.request_number += 1
        self.request_id = f'{self.request_number:04X}'
        raw = f'@{self.request_id} {cmd}\n'.encode('utf-8')
        if len(raw) > 160 or '\n' in cmd or '\r' in cmd or '\x00' in cmd:
            raise ValueError('コマンド長/制御文字')
        self.write(raw)
        return time.monotonic()

    def write(self, data):
        n = self.serial.write(data)
        self.bytes_tx += n
        if n != len(data): raise RuntimeError('シリアル送信サイズ不一致')
        return n

    def _read_loop(self):
        pending = bytearray(); dropping = False
        while not self.closing.is_set():
            try:
                raw = self.serial.read(min(65536, max(1, self.serial.in_waiting)))
                self.bytes_rx += len(raw)
            except Exception as exc:
                if not self.closing.is_set():
                    self.read_error = str(exc); self.rx_callback(f'[シリアル切断] {exc}')
                break
            if not raw: continue
            # GETACKはManager未実装。将来の専用バイナリ受信は別途定義。
            if dropping:
                _, sep, raw = raw.partition(b'\n')
                if not sep: continue
                dropping = False
            pending.extend(raw); parts = pending.split(b'\n'); pending = bytearray(parts.pop())
            if len(pending)>32768: pending.clear(); dropping=True; self.telemetry_bad+=1
            latest = None; count = 0
            for raw_line in parts:
                if len(raw_line)>32768: self.telemetry_bad+=1; continue
                try: line = raw_line.decode('utf-8').rstrip('\r')
                except UnicodeDecodeError: self.telemetry_bad+=1; continue
                if not line: continue
                req, body = parse_tagged(line)
                if req is not None and req != self.request_id:
                    self.rx_callback('[遅延応答] '+line); continue
                if body.startswith('B ') and (req is None or self.request_id == req):
                    snapshot = parse_bluetooth(body)
                    if snapshot is not None:
                        self.bluetooth_sample = (time.monotonic(), snapshot)
                    if req is None:
                        continue
                if req is None and body.startswith('P '):
                    self.telemetry_rx+=1; sample=parse_playinfo(body)
                    if sample is None: self.telemetry_bad+=1
                    else: latest=sample; count+=1
                    continue
                if req is None and body.startswith('D '):
                    row=parse_diag(body)
                    with self.diag_lock:
                        self.raw_diag.append(body)
                        if row: self.diag_rows.append((time.monotonic(),row))
                    if row is None: self.telemetry_bad+=1
                    self.rx_callback(body); continue
                if body.startswith('TRACK '):
                    track=parse_track(body)
                    if track is not None: self.track=track
                if req is None and body.startswith('GD3PLAY '):
                    _, _, rest=body.partition(' '); gen, _, payload=rest.partition(' ')
                    try: gen=int(gen,16)
                    except ValueError: gen=-1
                    tag=parse_line('GD3 '+payload)
                    if gen>0 and tag:
                        with self.track_lock:
                            if len(self.track_tags)>=8: self.track_tags.pop(next(iter(self.track_tags)),None)
                            self.track_tags[gen]=tag
                if req is None and body.startswith('READY model='):
                    self.ready_count+=1; latest=None; self.telemetry=None; self.track=None; self.part_state=None; self.diag_enabled=None; self.request_id=None
                    with self.track_lock: self.track_tags.clear()
                    with self.diag_lock: self.diag_rows.clear(); self.raw_diag.clear()
                if req is not None:
                    try: self.responses.put_nowait((req,body))
                    except queue.Full: self.read_error='応答キュー上限超過'; return
                self.rx_callback(line)
            if latest is not None:
                self.telemetry_batch+=count-1; self.part_state=(latest.mute,latest.effective,latest.solo)
                self.telemetry=latest

    def discard_responses(self):
        while True:
            try: self.responses.get_nowait()
            except queue.Empty: return

    def next_response(self, timeout):
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline:
            if self.read_error: raise RuntimeError(f'シリアル受信エラー: {self.read_error}')
            try:
                req,body=self.responses.get(timeout=min(.2,max(.001,deadline-time.monotonic())))
                if req==self.request_id:return body
            except queue.Empty: pass
        raise TimeoutError('本体からの応答待ちがタイムアウトしました')

    def close(self):
        self.closing.set()
        try:
            self.serial.close()
        finally:
            self.thread.join(timeout=1.0)


class App:
    def __init__(self, root):
        self.root = root
        root.title('MSoniX Manager Rev.8.1')
        root.geometry('1080x740')
        root.minsize(860, 650)
        self.events = queue.Queue()
        self.rx_logs = deque(maxlen=256)
        self.rx_log_lock = threading.Lock()
        self.rx_log_dropped = 0
        self.debug_time = None
        self.group_solo = None
        self.meter_samples = 0
        self.meter_age_ms = 0
        self.busy = False
        self.session = None
        self.remote_list_session = None
        self.play_dispatching = False
        self.monitor_event = threading.Event()
        self.upload_confirmation = threading.Event()
        self.upload_approved = False
        self.port = tk.StringVar()
        self.seconds = tk.StringVar(value='120')
        self.advanced = tk.BooleanVar(value=False)
        self.loops = tk.StringVar(value='2')
        self.fade = tk.BooleanVar(value=True)
        self.monitor = tk.BooleanVar(value=False)
        self.settings = pathlib.Path(os.getenv('APPDATA', str(pathlib.Path.home()))) / 'MSoniX' / 'manager.json'
        try: self.config = json.loads(self.settings.read_text(encoding='utf-8'))
        except (OSError, ValueError): self.config = {}
        self.converter = tk.StringVar(value=self.config.get('converter', ''))
        self.metadata = self.config.get('tracks', {})
        self.active = None
        self.remote_tags = {}
        self.temporary = None
        self.preview_candidate = None
        self.temp_title = ''
        self.temp_source = None
        self.bt_names = dict(self.config.get("bt_names", {}))
        self.bt_window = None
        self.bt_dirty = threading.Event()
        self.bt_next_poll = 0.0
        self.bt_label = tk.StringVar()
        self.device = tk.StringVar(value="機種: 未確認")
        self.elapsed = 0.0
        self.last_elapsed = None
        self.repeats = 0
        self.play_label = tk.StringVar(value='未再生')
        self.raw_command = tk.StringVar()
        self.raw_history = deque(maxlen=100)
        self.raw_history_index = 0
        self.raw_draft = ""
        self.source = None
        self.source_name = tk.StringVar(value='（未選択）')

        bar = ttk.Frame(root, padding=(8, 5)); bar.pack(fill='x')
        settings_button = ttk.Menubutton(bar, text='設定')
        settings_menu = tk.Menu(settings_button, tearoff=False)
        self.settings_menu = settings_menu
        settings_menu.add_command(label='Bluetooth機器管理…', command=self.open_bt, state='disabled')
        settings_menu.add_command(label='変換ツールの設定…', command=self.choose_converter)
        settings_menu.add_command(label='通信診断', command=self.communication_diag)
        settings_button.configure(menu=settings_menu)
        settings_button.pack(side='right', padx=(4,0))
        self.ports = ttk.Combobox(bar, textvariable=self.port, width=10, state='readonly', postcommand=self.scan)
        self.ports.pack(side='left', padx=6)
        self.ports.bind('<<ComboboxSelected>>', self.port_changed)
        ttk.Button(bar, text='接続確認 / 更新', command=lambda: self.run(self.list_remote)).pack(side='left', padx=8)
        ttk.Label(bar, textvariable=self.device).pack(side='left', padx=8)
        self.status = tk.StringVar(value='未接続')
        ttk.Label(bar, textvariable=self.status).pack(side='left', padx=4)
        self.bluetooth_label = tk.StringVar()
        ttk.Label(bar, textvariable=self.bluetooth_label).pack(side='left', padx=4)
        self.bt_badge = ttk.Label(bar, textvariable=self.bt_label)
        self.bt_badge.bind('<Button-1>', lambda e: self.open_bt())

        # 左右ペイン：PCの楽曲フォルダと本体のファイル一覧。
        panes = ttk.Panedwindow(root, orient='horizontal')
        panes.pack(fill='both', expand=True, padx=8, pady=2)
        local = ttk.Frame(panes, padding=4); panes.add(local, weight=1)
        remote = ttk.Frame(panes, padding=4); panes.add(remote, weight=1)
        self.folder = tk.StringVar(value=self.config.get('folder', str(pathlib.Path.home())))
        self.local_count = tk.StringVar()
        self.remote_count = tk.StringVar(value='0 曲')
        self.capacity = tk.StringVar(value='容量: 未取得')
        # 上段の情報と一覧の位置を左右で揃える。
        row = ttk.Frame(local); row.pack(fill='x')
        ttk.Label(row, text='PC 楽曲フォルダ').pack(side='left')
        ttk.Button(row, text='参照', width=5, command=self.choose_folder).pack(side='right')
        
        entry = ttk.Entry(row, textvariable=self.folder, width=8); entry.pack(side='left', fill='x', expand=True, padx=3)
        entry.bind('<Return>', lambda e: self.refresh_local())
        rrow = ttk.Frame(remote); rrow.pack(fill='x')
        ttk.Label(rrow, text='MSoniX 内蔵ストレージ').pack(side='left')
        self.storage_bar = ttk.Progressbar(rrow, maximum=100, length=60); self.storage_bar.pack(side='left', fill='x', expand=True, padx=4)
        lf = ttk.Frame(local); lf.pack(fill='x')
        rf = ttk.Frame(remote); rf.pack(fill='x')
        ttk.Button(lf, text='一覧更新', width=8, command=self.refresh_local).pack(side='left')
        ttk.Button(lf, text='↑ 上へ', command=self.parent_folder).pack(side='left', padx=3)
        ttk.Button(rf, text='一覧更新', width=8, command=lambda: self.run(self.list_remote)).pack(side='left')
        ttk.Label(lf, textvariable=self.local_count).pack(side='right')
        ttk.Label(rf, textvariable=self.remote_count).pack(side='right', padx=4)
        ttk.Label(rf, textvariable=self.capacity).pack(side='right')
        for left, right in ((row,rrow),(lf,rf)):
            root.update_idletasks()
            h=max(left.winfo_reqheight(),right.winfo_reqheight())
            for f in (left,right): f.configure(height=h); f.pack_propagate(False)
        for frame, attr, headers in ((local,'local_tree',(row,lf)),(remote,'tree',(rrow,rf))):
            box=ttk.Frame(frame); box.pack(fill='both', expand=True)
            # 最小ウィンドウでも操作行とログ欄を表示する。
            tree=ttk.Treeview(box, columns=('title','size'), show='tree headings', height=8, selectmode='extended' if attr == 'tree' else 'browse')
            tree.heading('#0', text='ファイル名', anchor='w'); tree.heading('size', text='サイズ (bytes)')
            tree.column('#0', width=170, minwidth=70); tree.column('size', width=95, minwidth=65, anchor='e', stretch=False)
            tree.heading('title', text='タイトル', anchor='w')
            tree.column('title', width=240, minwidth=80, anchor='w')
            sb=ttk.Scrollbar(box, orient='vertical', command=tree.yview); sb.pack(side='right', fill='y')
            tree.pack(side='left', fill='both', expand=True); tree.configure(yscrollcommand=sb.set)
            setattr(self, attr, tree)
            # 上部の右端はスクロールバーを除いた一覧枠に揃える。
            def align_headers(event=None, sb=sb, headers=headers):
                width = sb.winfo_width() if sb.winfo_ismapped() else sb.winfo_reqwidth()
                for header in headers: header.pack_configure(padx=(0,width))
            sb.bind('<Configure>', align_headers)
            align_headers()
        self.local_tree.bind('<<TreeviewSelect>>', self.local_selected)
        self.local_tree.bind('<Double-1>', self.local_open)
        self.tree.bind('<Double-1>', self.play_double_click)
        self.tree.bind('<<TreeviewSelect>>', self.remote_selected)
        # 選択したMGSのコメント全文をスクロール可能な欄に表示する。
        detail = ttk.LabelFrame(local, text='楽曲情報'); detail.pack(fill='x')
        self.mgs_detail = tk.Text(detail, height=3, width=1, wrap='word', state='disabled')
        ds = ttk.Scrollbar(detail, orient='vertical', command=self.mgs_detail.yview)
        ds.pack(side='right', fill='y'); self.mgs_detail.pack(side='left', fill='x', expand=True)
        self.mgs_detail.configure(yscrollcommand=ds.set)
        # 左右の一覧高さを維持するため同じ高さの余白を確保する。
        root.update_idletasks()
        rd = ttk.LabelFrame(remote, text='楽曲情報'); rd.pack(fill='x')
        self.remote_detail = tk.Text(rd, height=3, width=1, wrap='word', state='disabled')
        rs = ttk.Scrollbar(rd, orient='vertical', command=self.remote_detail.yview)
        rs.pack(side='right', fill='y'); self.remote_detail.pack(side='left', fill='x', expand=True)
        self.remote_detail.configure(yscrollcommand=rs.set)
        # 操作ボタンは対応する楽曲ペインの左端に揃える。
        lc = ttk.Frame(local); lc.pack(fill='x', pady=(4, 0))
        rc = ttk.Frame(remote); rc.pack(fill='x', pady=(4, 0))
        ttk.Button(lc, text='転送', width=5, command=self.start_upload).pack(side='left')
        ttk.Button(lc, text='解析', width=5, command=self.start_analysis).pack(side='left', padx=2)
        ttk.Button(rc, text='削除', width=7, command=self.delete_selected).pack(side='left')
        self.download_button = ttk.Button(rc, text='←PCに転送', command=self.start_download, state='disabled')
        self.download_button.pack(side='left', padx=4)
        ttk.Checkbutton(lc, text='詳細設定', variable=self.advanced,
                        command=self.update_loop_options).pack(side='left', padx=(4, 2))
        self.seconds_entry = ttk.Entry(lc, textvariable=self.seconds, width=4)
        self.seconds_entry.pack(side='left', padx=(4, 0))
        self.seconds_label = ttk.Label(lc, text='秒')
        self.seconds_label.pack(side='left')
        self.loops_label = ttk.Label(lc, text='Loop')
        self.loops_label.pack(side='left', padx=(3, 0))
        self.loops_spin = ttk.Spinbox(lc, textvariable=self.loops,
                                      values=('∞',) + tuple(map(str, range(1, 100))), width=3)
        self.loops_spin.pack(side='left')
        self.fade_check = ttk.Checkbutton(lc, text='F/O 10s', variable=self.fade)
        self.fade_check.pack(side='left')
        self.loops.trace_add('write', self.update_loop_options)
        self.update_loop_options()

        # 仕切りを動かしても左右の操作ボタンと設定欄を表示する。
        def keep_actions_visible(_event):
            def clamp_sash():
                left = lc.winfo_reqwidth() + 8
                right = panes.winfo_width() - rc.winfo_reqwidth() - 14
                if left <= right:
                    position = panes.sashpos(0)
                    clamped = min(max(position, left), right)
                    if clamped != position:
                        panes.sashpos(0, clamped)
            root.after_idle(clamp_sash)
        panes.bind('<B1-Motion>', keep_actions_visible, add='+')
        panes.bind('<Configure>', keep_actions_visible, add='+')

        # 音量欄とメーター欄を分け、操作案内と全解除を見出しの上に置く。
        meters = ttk.Frame(root)
        meters.pack(fill='x', padx=8, pady=3)
        volume = ttk.Frame(meters, padding=(8, 0, 0, 0))
        volume.pack(side='right', fill='y')
        meter_panel = ttk.Frame(meters)
        meter_panel.pack(side='left', fill='x', expand=True)
        self.meter = tk.Canvas(meter_panel, height=131, bg='#151c24', highlightthickness=0)
        self.meter.pack(fill='x')
        # Windowsのテーマに依存せず、メーター内のボタンを黒系で表示する。
        self.clear_parts_button = tk.Button(
            self.meter, text='MUTE CLEAR', state='disabled',
            bg='#202831', fg='#e2e8ef', disabledforeground='#8896a5',
            activebackground='#35414d', activeforeground='#ffffff',
            relief='flat', borderwidth=0, highlightthickness=1,
            highlightbackground='#52606e', highlightcolor='#9bb5cd',
            padx=8, pady=1, takefocus=True,
            command=lambda: self.part_control_session('M C'),
        )
        self.meter.bind("<Button-1>", self.part_click)
        self.meter.bind("<Button-3>", self.part_click)
        self.meter_values = [0.0]*17
        self.meter_peaks = [0.0]*17
        self.meter_hold = [0.0]*17
        self.last_sample = None
        self.meter_session = None
        root.after(50, self.draw_meter)

        timing = ttk.Frame(root, padding=(10, 0, 10, 4)); timing.pack(fill='x')
        now_playing = ttk.Frame(timing)
        now_playing.pack(fill='x')
        self.register_button = ttk.Button(now_playing, text='一時再生中の曲を正式登録',
                                          command=self.register_preview, state='disabled')
        self.register_button.pack(side='right')
        ttk.Label(now_playing, textvariable=self.play_label).pack(side='left', fill='x', expand=True)
        self.volume_value=tk.StringVar(value='--')
        self.volume_pending=None; self.volume_sent_at=0.; self.volume_last_sent=None; self.volume_session=None; self.volume_sync=False
        self.volume_confirm_until=0.; self.volume_drag=False
        ttk.Button(timing,text='診断 / Bench',command=self.open_diagnostics).pack(side='right',padx=5)
        ttk.Label(volume, text='VOL').pack()
        ttk.Label(volume, textvariable=self.volume_value, width=4, anchor='center').pack(side='bottom')
        self.volume_slider = ttk.Scale(volume, from_=99, to=0, orient='vertical',
                                      length=82, command=self.volume_change, state='disabled')
        self.volume_slider.pack(fill='y', expand=True)
        self.volume_slider.bind('<ButtonPress-1>',lambda e:setattr(self,'volume_drag',True),add='+')
        self.volume_slider.bind('<ButtonRelease-1>',lambda e:setattr(self,'volume_drag',False),add='+')
        self.diagnostics=None
        self.repeat_var=tk.StringVar(value='OFF')
        self.repeat_combo=ttk.Combobox(timing,textvariable=self.repeat_var,values=('OFF','ONE','ALL'),width=5,state='disabled')
        self.repeat_combo.pack(side='right',padx=3);self.repeat_combo.bind('<<ComboboxSelected>>',self.repeat_change)
        root.after(50,self.volume_tick)
        self.play_button = ttk.Button(timing, text='▶ 再生', command=self.play_selected, state='disabled')
        self.play_button.pack(side='right')
        ttk.Button(timing, text='■ 停止', command=lambda: self.run(self.simple, 'M X')).pack(side='right')
        self.progress = ttk.Progressbar(timing, maximum=100); self.progress.pack(side='left', fill='x', expand=True)
        cmdrow = ttk.Frame(root, padding=(10, 0, 10, 4)); cmdrow.pack(fill='x')
        ttk.Checkbutton(cmdrow, text='シリアルモニター', variable=self.monitor, command=self.toggle_monitor).pack(side='left', padx=8)
        controls = ttk.Frame(cmdrow); controls.pack(side='left',fill='x',expand=True)
        entry = ttk.Entry(controls, textvariable=self.raw_command, width=24); entry.pack(side='left',fill='x',expand=True)
        self.raw_entry = entry
        entry.bind('<Return>', lambda e: self.send_raw())
        entry.bind('<Up>', lambda e: self.move_raw_history(-1))
        entry.bind('<Down>', lambda e: self.move_raw_history(1))
        ttk.Button(controls, text='送信', command=self.send_raw).pack(side='left')
        self.debug = tk.BooleanVar(value=False)
        self.debug_check = ttk.Checkbutton(controls, text='DEBUG', variable=self.debug, command=self.toggle_debug)
        self.debug_check.state(['alternate']); self.debug_check.pack(side='left', padx=(5,0))
        logs = ttk.Frame(root, padding=(10, 0, 10, 10)); logs.pack(fill='both')
        self.logbox = tk.Text(logs, height=8, state='disabled', wrap='none')
        self.logbox.pack(side='left', fill='both', expand=True)
        logscroll = ttk.Scrollbar(logs, orient='vertical', command=self.logbox.yview)
        logscroll.pack(side='right', fill='y')
        self.logbox.configure(yscrollcommand=logscroll.set)
        self.refresh_local()
        self.scan()
        # 初期表示は左右同幅。以後はサッシュで調整可能。
        root.update_idletasks()
        panes.sashpos(0, panes.winfo_width() // 2)
        self.root.protocol('WM_DELETE_WINDOW', self.close)
        root.after(80, self.drain)
        root.after(2000, self.poll_temp)
        root.after(500, self.poll_bt)
        root.after(1000, self.poll_state)

    @staticmethod
    def is_temp(name):
        return name.lower() == 'temp.vgm' or bool(re.fullmatch(r'MSX_TMP_[0-9a-f]{16}\.vgz', name, re.I))

    def mark_local(self):
        for key, (path, directory) in getattr(self, 'local_paths', {}).items():
            mark = self.temporary and self.active == self.temporary[1] and path == self.temp_source
            self.local_tree.item(key, text=('▶ ' if mark else '[DIR] ' if directory else '') + path.name)

    def apply_caps(self, fields):
        bt = fields.get('btmanage') == '1' or self.has_btname(fields)
        self.settings_menu.entryconfigure(0, state='normal' if bt else 'disabled')
        self.download_button.configure(state='normal' if fields.get('getack') == '1024' else 'disabled')
        if bt and fields.get('btnotify') != '1':
            self.bt_label.set('BT: 確認中'); self.bt_badge.pack(side='left', padx=5)
        else: self.bt_badge.pack_forget()

    @staticmethod
    def has_btname(fields):
        # Rev.8はSTATUSの能力フラグのみを使用する。
        return fields.get('model') == 'ESP32' and fields.get('btname') == '1'

    @staticmethod
    def validate_btname(name):
        name = name.strip()
        if not name or len(name.encode('utf-8')) > 96 or any(ord(c) < 32 or ord(c) == 127 for c in name):
            raise ValueError('機器名は1～96バイト、制御文字なしで指定してください。')
        return name

    def read_btname(self, ser):
        lines = self.command(ser, 'BTNAME?', 'OK BTNAME')
        row = next((x for x in lines if x == 'BTNAME' or x.startswith('BTNAME ')), None)
        if row is None: raise RuntimeError('BTNAME: 機器名応答なし')
        name = row[7:].strip()
        self.events.put(('btname', (ser, name)))
        return name

    def remember_btname(self, name):
        # 本体から確認できた設定名をPC履歴に保存する。
        history = self.config.setdefault('btname_history', [])
        if name not in history:
            history.insert(0, name)
            try: self.save_config()
            except OSError as exc: self.log(f'履歴保存失敗: {exc}')
        choice = getattr(self, 'btname_choice', None)
        if choice is not None and choice.winfo_exists():
            choice.configure(values=history)

    def open_btname(self):
        if self.bt_window and self.bt_window.winfo_exists(): self.bt_window.lift(); return
        w = self.bt_window = tk.Toplevel(self.root)
        w.title('Bluetooth起動時接続先'); w.geometry('580x210')
        ttk.Label(w, textvariable=self.bt_label).pack(anchor='w', padx=10, pady=8)
        ttk.Label(w, text='機器名（Bluetooth機器の名前と完全一致）').pack(anchor='w', padx=10)
        self.btname_choice = ttk.Combobox(w, values=self.config.get('btname_history', []))
        self.btname_choice.pack(fill='x', padx=10, pady=8)
        self.btname_choice.set(self.bt_label.get()[6:] if self.bt_label.get().startswith('BT設定: ') else '')
        ttk.Label(w, text='設定変更後、本体を再起動します。接続状態は本体で確認してください。', wraplength=440).pack(anchor='w', padx=10)
        row = ttk.Frame(w); row.pack(fill='x', padx=10, pady=10)
        ttk.Button(row, text='設定・再起動', command=self.start_btname).pack(side='left')
        ttk.Button(row, text='履歴削除', command=self.remove_btname).pack(side='left')
        ttk.Button(row, text='閉じる', command=w.destroy).pack(side='right')
        self.btname_choice.bind('<Return>', lambda e: self.start_btname())
        if self.session.capabilities.get('btsetup') == '1':
            ttk.Button(row, text='機器検索・登録', command=self.open_btsetup).pack(side='left')

    def open_btsetup(self):
        if self.busy: return
        if self.bt_window and self.bt_window.winfo_exists(): self.bt_window.destroy()
        w = self.bt_window = tk.Toplevel(self.root)
        w.title('Bluetooth機器検索・登録'); w.geometry('620x390')
        w.transient(self.root); w.grab_set()
        self.setup_note = tk.StringVar(value='設定モードへ移行中…')
        ttk.Label(w, textvariable=self.setup_note, wraplength=590).pack(anchor='w', padx=10, pady=8)
        self.setup_tree = ttk.Treeview(w, columns=('rssi','mac','saved'), show='tree headings', selectmode='browse')
        for col, title, width in [('#0','機器名',210),('rssi','RSSI',65),('mac','MAC',150),('saved','登録',65)]:
            self.setup_tree.heading(col,text=title); self.setup_tree.column(col,width=width)
        self.setup_tree.pack(fill='both',expand=True,padx=10,pady=8)
        row=ttk.Frame(w); row.pack(fill='x',padx=10,pady=8)
        self.setup_cancel=threading.Event()
        ttk.Button(row,text='検索',command=lambda:self.run(self.setup_scan)).pack(side='left')
        ttk.Button(row,text='検索停止',command=self.setup_cancel.set).pack(side='left')
        ttk.Button(row,text='登録',command=lambda:self.setup_pick('BTSAVE')).pack(side='left')
        ttk.Button(row,text='登録削除',command=lambda:self.setup_pick('BTREMOVE')).pack(side='left')
        ttk.Button(row,text='選択・再起動',command=lambda:self.setup_pick('BTSELECT')).pack(side='left')
        ttk.Button(row,text='終了・復帰',command=lambda:self.run(self.setup_exit)).pack(side='right')
        w.protocol('WM_DELETE_WINDOW',lambda:self.run(self.setup_exit))
        self.run(self.setup_enter)

    def setup_pick(self, cmd):
        if self.busy: return
        sel=self.setup_tree.selection()
        if not sel: return
        if cmd != 'BTREMOVE' and self.setup_tree.item(sel[0],'text') == '-': return
        self.run(self.setup_action,cmd,sel[0])

    def setup_reconnect(self, port, ser, mode):
        ser.close(); self.session=None
        time.sleep(3)
        end=time.monotonic()+45
        while time.monotonic()<end:
            try:
                ser=self.get_session(port)
                if ser.capabilities.get('mode') == mode: return ser
            except Exception as exc: self.log(f'再接続待ち: {exc}')
            if self.session: self.session.close(); self.session=None
            time.sleep(1)
        raise RuntimeError('モード復帰確認に失敗。必要なら本体を電源再投入してください。')

    def setup_enter(self, port):
        ser=self.get_session(port)
        if ser.capabilities.get('mode') != 'BTSETUP':
            if ser.capabilities.get('btsetup') != '1': raise RuntimeError('設定モード非対応')
            self.command(ser,'M X','OK M'); self.events.put(('active',None))
            self.cleanup_temp(port,ser)
            self.command(ser,'PLAYINFO OFF','OK PLAYINFO OFF')
            try: self.command(ser,'BTSETUP','OK BTSETUP REBOOT')
            except Exception:
                self.restore_btname_session(ser); raise
            ser=self.setup_reconnect(port,ser,'BTSETUP')
        self.setup_refresh(ser)

    def setup_session(self, port):
        ser=self.get_session(port)
        if ser.capabilities.get('mode') != 'BTSETUP': raise RuntimeError('設定モードではありません')
        return ser

    def setup_refresh(self, ser):
        rows={}
        for line in self.command(ser,'BTLIST','OK BTLIST'):
            if line.startswith('BTDEV '):
                parts=line.split(maxsplit=3)
                if len(parts)==4: rows[parts[1]]=[parts[3],parts[2],False]
        for line in self.command(ser,'BTHISTORY','OK BTHISTORY'):
            if line.startswith('BTHIST '):
                parts=line.split(maxsplit=2)
                if len(parts)==3:
                    row=rows.setdefault(parts[1],[parts[2],'-',False]); row[2]=True
                    if row[0]=='-': row[0]=parts[2]
        self.events.put(('setup_rows',rows))
        self.events.put(('setup_note','検索・登録・選択が可能です（音声対応は未判定）。'))

    def setup_scan(self, port):
        ser=self.setup_session(port); self.setup_cancel.clear()
        self.command(ser,'BTSCAN','OK BTSCAN')
        self.events.put(('setup_note','検索中…'))
        end=time.monotonic()+35; stopped=False
        while time.monotonic()<end:
            if self.setup_cancel.is_set() and not stopped:
                self.command(ser,'BTSCANSTOP','OK BTSCANSTOP'); stopped=True
            lines=self.command(ser,'BTSTATUS','OK BTSTATUS')
            fields=dict(re.findall(r'(\w+)=([^\s]+)',' '.join(lines)))
            if fields.get('radio')=='0': raise RuntimeError('Bluetooth初期化失敗')
            if fields.get('scanning')=='0' and fields.get('stopping')=='0':
                self.setup_refresh(ser); return
            time.sleep(.5)
        raise RuntimeError('検索停止待ちタイムアウト。終了・復帰を実行してください。')

    def setup_action(self, port, cmd, mac):
        ser=self.setup_session(port)
        self.command(ser,cmd+' '+mac,'OK '+cmd)
        if cmd=='BTSELECT':
            self.read_btname(ser)
            self.setup_exit(port)
        else: self.setup_refresh(ser)

    def setup_exit(self, port):
        ser=self.get_session(port)
        if ser.capabilities.get('mode')=='BTSETUP':
            self.command(ser,'BTEXIT','OK BTEXIT REBOOT')
            ser=self.setup_reconnect(port,ser,'PLAYER')
        if ser.capabilities.get('mode')!='PLAYER': raise RuntimeError('PLAYER復帰未確認')
        name=self.read_btname(ser); self.restore_btname_session(ser); self.list_remote(port)
        self.events.put(('btname_saved',(ser,name)))
        self.events.put(('status','接続: '+port))

    def remove_btname(self):
        if self.busy: return
        name = self.btname_choice.get()
        if name not in self.config.get('btname_history', []): return
        if not messagebox.askyesno('履歴削除', 'PC側の履歴から削除しますか？ 本体設定は変わりません。', parent=self.bt_window): return
        self.config['btname_history'].remove(name)
        self.save_config()
        self.btname_choice.configure(values=self.config['btname_history'])
        self.btname_choice.set('')

    def start_btname(self):
        if self.busy: return
        try: name = self.validate_btname(self.btname_choice.get())
        except ValueError as exc:
            messagebox.showerror('機器名', str(exc), parent=self.bt_window); return
        if not messagebox.askyesno('設定変更', '再生を停止して本体を再起動しますか？', parent=self.bt_window): return
        self.run(self.set_btname, name)

    def set_btname(self, port, name):
        ser = self.get_session(port)
        if not self.has_btname(ser.capabilities): raise RuntimeError('BTNAME非対応機種')
        self.command(ser, 'M X', 'OK M')
        self.events.put(('active', None))
        self.cleanup_temp(port, ser)
        self.command(ser, 'PLAYINFO OFF', 'OK PLAYINFO OFF')
        try:
            self.command(ser, 'BTNAME ' + name, 'OK BTNAME REBOOT')
        except Exception:
            # 保存失敗時も通常の再生情報通知に戻す。
            try: self.command(ser, 'PLAYINFO ON 200', 'OK PLAYINFO ON')
            except Exception: pass
            raise
        ser.close(); self.session = None
        self.events.put(('status', '本体再起動中…'))
        time.sleep(3)
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            try:
                ser = self.get_session(port)
                if self.has_btname(ser.capabilities) and self.read_btname(ser) == name:
                    self.restore_btname_session(ser)
                    self.list_remote(port)
                    self.events.put(('btname_saved', (ser, name)))
                    return
            except Exception as exc: self.log(f'再接続待ち: {exc}')
            if self.session: self.session.close(); self.session = None
            time.sleep(1)
        raise RuntimeError('再起動後の設定確認に失敗しました。再接続して確認してください。')

    def restore_btname_session(self, ser):
        # 再起動で消える通知設定を明示的に復旧する。
        generation = ser.ready_count
        self.command(ser, 'PLAYINFO ON 200', 'OK PLAYINFO ON')
        ser.playinfo_supported = True
        ser.ready_handled = generation

    def recover_btname_boot(self, port, ser):
        if self.session is not ser: return
        generation = ser.ready_count
        self.events.put(('active', None))
        self.events.put(('debug', None))
        self.debug_time = None
        ser.telemetry = None
        ser.bluetooth_sample = None
        ser.bt_poll_at = 0
        try:
            info = self.command(ser, 'STATUS', 'OK STATUS')
            fields = dict(re.findall(r'(\w+)=([^\s]+)', ' '.join(info)))
            validate_status(fields)
            if not self.has_btname(fields) or fields.get('p') != '1':
                raise RuntimeError('再起動後の機種・機能確認に失敗')
            ser.capabilities = fields
            self.read_btname(ser)
            self.restore_btname_session(ser)
            self.list_remote(port)
        finally:
            # 失敗時に無限再試行しない。次の起動通知は別途処理する。
            ser.ready_handled = generation

    def bt_status(self, ser):
        lines = self.command(ser, 'BTSTATUS', 'OK BTSTATUS')
        fields = dict(re.findall(r'(\w+)=([^\s]+)', next((line for line in lines if line.startswith('BTSTATUS ')), '')))
        if 'state' not in fields: raise RuntimeError('BTSTATUS: 状態応答なし')
        self.events.put(('bt', (ser, fields)))
        return fields

    def poll_bt(self):
        # 通信の所有権は既存の run と共用。転送・選曲中には割り込まない。
        ser = self.session
        if (not self.busy and ser and not ser.read_error and ser.port == self.port.get()
                and ser.capabilities.get('btmanage') == '1'
                and (self.bt_dirty.is_set() or time.monotonic() >= self.bt_next_poll)):
            self.bt_dirty.clear()
            self.bt_next_poll = time.monotonic() + 5
            self.run(self.bt_poll_job, ser, quiet=True)
        self.root.after(500, self.poll_bt)

    def bt_poll_job(self, port, ser):
        if self.session is not ser: return
        try: self.bt_status(ser)
        except Exception as exc: self.log(f'BT状態確認: {exc}')

    def show_bt(self, fields):
        mac = fields.get('mac','-')
        label = self.bt_names.get(mac.upper(), mac) if fields.get('state') == '2' else ('検索中…' if fields.get('scanning') == '1' else '接続処理中…' if fields.get('pending') == '1' or fields.get('state') == '1' else '未接続')
        self.bt_label.set('BT: ' + label)
        if self.bt_window and self.bt_window.winfo_exists():
            self.bt_current.set('現在: '+label+'   記憶: '+self.bt_names.get(fields.get('saved_mac','-').upper(),fields.get('saved_mac','-')))

    def open_bt(self):
        if not self.session: return
        if self.session.capabilities.get('mode') == 'BTSETUP' or self.session.capabilities.get('btsetup') == '1': self.open_btsetup(); return
        if self.has_btname(self.session.capabilities): self.open_btname(); return
        if self.session.capabilities.get('btmanage') != '1': return
        if self.bt_window and self.bt_window.winfo_exists(): self.bt_window.lift(); return
        w = self.bt_window = tk.Toplevel(self.root); w.title('Bluetooth機器管理'); w.geometry('470x340')
        self.bt_current = tk.StringVar(value=self.bt_label.get())
        ttk.Label(w,textvariable=self.bt_current).pack(anchor='w',padx=10,pady=8)
        row=ttk.Frame(w); row.pack(fill='x',padx=10)
        ttk.Button(row,text='検索',command=lambda:self.run(self.bt_scan)).pack(side='left')
        ttk.Button(row,text='切断',command=lambda:self.run(self.bt_action,'BTDISCONNECT')).pack(side='left')
        ttk.Button(row,text='状態更新',command=lambda:self.run(self.bt_action,'BTSTATUS')).pack(side='left')
        self.bt_tree=ttk.Treeview(w,columns=('rssi',),show='tree headings',selectmode='browse'); self.bt_tree.heading('#0',text='機器名'); self.bt_tree.heading('rssi',text='電波強度'); self.bt_tree.column('rssi',width=90); self.bt_tree.pack(fill='both',expand=True,padx=10,pady=8)
        self.bt_remember=tk.BooleanVar(value=True)
        ttk.Checkbutton(w,text='起動時の接続先にする',variable=self.bt_remember).pack(anchor='w',padx=10)
        row=ttk.Frame(w); row.pack(fill='x',padx=10,pady=8)
        ttk.Button(row,text='接続',command=self.bt_connect_selected).pack(side='left')
        ttk.Button(row,text='登録削除',command=lambda:self.bt_remove_selected()).pack(side='left')
        ttk.Button(row,text='閉じる',command=w.destroy).pack(side='right')
        self.bt_tree.bind('<Double-1>',lambda e:self.bt_connect_selected() if self.bt_tree.identify_row(e.y) else None)
        self.run(self.bt_refresh)

    def bt_refresh(self, port):
        ser=self.get_session(port); self.bt_history(ser); self.bt_status(ser)

    def bt_history(self, ser, devices=()):
        rows={m.upper():(m,r,n) for m,r,n in devices}
        if ser.capabilities.get('bthistory')=='1':
            for line in self.command(ser,'BTHISTORY','OK BTHISTORY'):
                if line.startswith('BTHIST '):
                    parts=line.split(maxsplit=2); m=parts[1]; n=parts[2] if len(parts)>2 else m
                    rows.setdefault(m.upper(),(m,'登録済み',n))
                    if m.upper() in rows and rows[m.upper()][1] != '登録済み':
                        a,r,b=rows[m.upper()]; rows[m.upper()]=(a,r,b)
        self.events.put(('btlist',list(rows.values())))

    def bt_remove_selected(self):
        if self.busy or not self.session: return
        if self.session.capabilities.get('bthistory')!='1':
            self.run(self.bt_action,'BTFORGET'); return
        sel=self.bt_tree.selection()
        if sel and messagebox.askyesno('登録削除','選択した機器の登録を削除しますか？',parent=self.bt_window):
            self.run(self.bt_remove,sel[0])

    def bt_remove(self,port,mac):
        ser=self.get_session(port); self.command(ser,'BTREMOVE '+mac,'OK BTREMOVE'); self.events.put(('active',None)); self.bt_history(ser); self.bt_status(ser)

    def show_bt_list(self, devices):
        for mac,rssi,name in devices: self.bt_names[mac.upper()] = name if name != mac else self.bt_names.get(mac.upper(),name)
        self.config['bt_names']=self.bt_names
        try: self.save_config()
        except OSError: pass
        if self.bt_window and self.bt_window.winfo_exists():
            self.bt_tree.delete(*self.bt_tree.get_children())
            for mac,rssi,name in devices: self.bt_tree.insert('', 'end', iid=mac,text=self.bt_names.get(mac.upper(),name),values=(rssi+' dBm' if rssi.lstrip('-').isdigit() else rssi,))

    def bt_wait(self, ser, predicate, timeout=25):
        end=time.monotonic()+timeout
        while time.monotonic()<end:
            fields=self.bt_status(ser)
            if predicate(fields): return fields
            time.sleep(.5)
        raise RuntimeError('Bluetooth状態待ちタイムアウト')

    @staticmethod
    def bt_idle(f):
        return all(f.get(k,'0')=='0' for k in ('scanning','stopping','pending'))

    def bt_action(self, port, cmd):
        ser=self.get_session(port)
        if cmd!='BTSTATUS':
            self.command(ser,cmd,'OK '+cmd); self.events.put(('active',None)); self.cleanup_temp(port,ser)
        if cmd=='BTDISCONNECT': self.bt_wait(ser,lambda f:f.get('state')=='0' and self.bt_idle(f))
        else: self.bt_status(ser)

    def bt_scan(self, port):
        ser=self.get_session(port)
        self.command(ser,'BTDISCONNECT','OK BTDISCONNECT'); self.events.put(('active',None)); self.cleanup_temp(port,ser)
        self.bt_wait(ser,lambda f:f.get('state')=='0' and self.bt_idle(f))
        self.command(ser,'BTSCAN','OK BTSCAN')
        self.bt_wait(ser,self.bt_idle,30)
        lines=self.command(ser,'BTLIST','OK BTLIST')
        devices=[]
        for line in lines:
            if line.startswith('BTDEV '):
                parts=line.split(maxsplit=3)
                if len(parts)>=3: devices.append((parts[1],parts[2],parts[3] if len(parts)>3 else parts[1]))
        self.bt_history(ser,devices)

    def bt_connect_selected(self):
        sel=self.bt_tree.selection()
        if sel and not self.busy:
            self.bt_label.set('BT: 接続処理中…')
            self.bt_current.set('接続処理中…')
            self.run(self.bt_connect,sel[0],self.bt_remember.get())

    def bt_connect(self,port,mac,remember):
        ser=self.get_session(port); f=self.bt_status(ser)
        if f.get('state')!='0':
            self.command(ser,'BTDISCONNECT','OK BTDISCONNECT'); self.bt_wait(ser,lambda f:f.get('state')=='0' and self.bt_idle(f))
        self.command(ser,'BTCONNECT '+mac,'OK BTCONNECT'); self.events.put(('active',None)); self.cleanup_temp(port,ser)
        self.bt_wait(ser,lambda f:f.get('state')=='2' and f.get('mac','').upper()==mac.upper(),60)
        if remember: self.command(ser,'BTSAVE','OK BTSAVE')
        fields = self.bt_status(ser)
        if fields.get('state') == '2' and fields.get('mac','').upper() == mac.upper():
            self.events.put(('bt_connected', (ser, mac)))
        else:
            raise RuntimeError('Bluetooth接続状態が変化しました')

    def start_download(self):
        if self.busy or not self.session or self.session.capabilities.get('getack')!='1024': return
        names=self.tree.selection(); folder=pathlib.Path(self.folder.get())
        if not names: return
        names=[n for n in names if VALID.fullmatch(n) and not self.is_temp(n) and (not (folder/n).exists() or messagebox.askyesno('上書き',n+' を上書きしますか？'))]
        if names: self.run(self.download_files,folder,names)

    def download_files(self,port,folder,names):
        ser=self.get_session(port)
        self.command(ser,'M X','OK M'); self.events.put(('active',None)); self.cleanup_temp(port,ser)
        if ser.playinfo_supported: self.command(ser,'PLAYINFO OFF','OK PLAYINFO OFF')
        try:
            for name in names:
                lines=self.command(ser,'GETACK '+name,'READY GETACK ',15)
                size,chunk=map(int,lines[-1].split()[2:]); data=bytearray()
                if chunk!=1024 or not 0<=size<=4000000: raise RuntimeError('GETACK header')
                while len(data)<size:
                    ser.binary_data=bytearray(); ser.binary_ready.clear(); ser.binary_remaining=min(chunk,size-len(data))
                    ser.serial.write(f'ACK {len(data)}\n'.encode())
                    if not ser.binary_ready.wait(15): raise TimeoutError('GETACK binary timeout')
                    data.extend(ser.binary_data)
                    self.events.put(('status',f'PC転送 {len(data):,}/{size:,} bytes'))
                ser.serial.write(f'ACK {size}\n'.encode())
                end=time.monotonic()+15
                while True:
                    line=ser.next_response(max(.01,end-time.monotonic()))
                    if line.startswith('ERR') or time.monotonic()>end: raise RuntimeError(line)
                    if line.startswith('OK GETACK '): break
                _,_,n,crc=line.split()
                if int(n)!=size or int(crc,16)!=zlib.crc32(data)&0xffffffff: raise RuntimeError('GETACK CRC/size mismatch')
                with tempfile.NamedTemporaryFile(dir=folder,delete=False) as f: tmp=pathlib.Path(f.name); f.write(data)
                try: os.replace(tmp,folder/name)
                finally: tmp.unlink(missing_ok=True)
                self.log('PC転送完了: '+name)
        finally:
            ser.binary_remaining=0
            if ser.playinfo_supported: self.command(ser,'PLAYINFO ON 200','OK PLAYINFO ON')
            self.events.put(('local_refresh',None)); self.events.put(('status','接続中'))

    def choose_folder(self):
        path = filedialog.askdirectory(initialdir=self.folder.get())
        if path:
            self.folder.set(path)
            self.refresh_local()

    def parent_folder(self):
        self.folder.set(str(pathlib.Path(self.folder.get()).parent))
        self.refresh_local()

    def refresh_local(self):
        # 読めないフォルダでは既存一覧を維持する。
        try:
            folder = pathlib.Path(self.folder.get()).expanduser().resolve()
            entries = []
            for path in folder.iterdir():
                try:
                    if path.is_dir(): entries.append((path, True, 0))
                    elif path.suffix.lower() in ('.mgs', '.vgm', '.vgz') and path.is_file():
                        entries.append((path, False, path.stat().st_size))
                except OSError: continue
            entries.sort(key=lambda item: (not item[1], item[0].name.casefold()))
        except OSError as exc:
            self.local_count.set(f'フォルダ取得失敗: {exc}')
            self.clear_selection(self.local_tree)
            self.local_selected()
            return
        self.folder.set(str(folder))
        self.local_tree.delete(*self.local_tree.get_children())
        self.local_paths = {}
        self.local_metadata = {}
        self.show_mgs_detail()
        for i, (path, directory, size) in enumerate(entries):
            key = str(i); self.local_paths[key] = (path, directory)
            version, comment = read_mgs_header(path) if not directory and path.suffix.lower() == '.mgs' else ('', '')
            title = comment.splitlines()[0] if comment else ''
            if not directory and path.suffix.lower() != '.mgs':
                title, comment = read_file(path)
                version = 'GD3' if comment else ''
            self.local_metadata[key] = (version, comment)
            self.local_tree.insert('', 'end', iid=key, text=('[DIR] ' if directory else '') + path.name,
                                   values=(title, '' if directory else f'{size:,}'))
        self.mark_local()
        self.local_selected()
        self.local_count.set(f'容量: {sum(item[2] for item in entries):,} bytes   {sum(not item[1] for item in entries)} 曲')
        self.config['folder'] = str(folder)
        try: self.save_config()
        except OSError as exc: self.log(f'設定保存失敗: {exc}')

    def show_mgs_detail(self, version="", comment=""):
        self.mgs_detail.configure(state="normal")
        self.mgs_detail.delete("1.0", "end")
        if version: self.mgs_detail.insert("1.0", comment + "\nFormat: " + version)
        self.mgs_detail.configure(state="disabled")

    def local_selected(self, _event=None):
        sel = self.local_tree.selection()
        if sel and sel[0] in self.local_paths:
            self.clear_selection(self.tree)
            path, directory = self.local_paths[sel[0]]
            self.show_mgs_detail(*self.local_metadata.get(sel[0], ("", "")))
            self.source = None if directory else path
        else:
            self.source = None
            self.show_mgs_detail()
        self.source_name.set(self.source.name if self.source else '（未選択）')
        self.update_play_button()

    @staticmethod
    def clear_selection(tree):
        selected = tree.selection()
        if selected:
            tree.selection_remove(*selected)

    def remote_selected(self, _event=None):
        sel = self.tree.selection()
        if sel and _event is not None:
            self.clear_selection(self.local_tree)
        name = sel[0] if sel else self.active
        _, detail = display(self.remote_tags.get(name))
        self.remote_detail.configure(state='normal')
        self.remote_detail.delete('1.0','end')
        self.remote_detail.insert('1.0',detail)
        self.remote_detail.configure(state='disabled')
        self.update_play_button()

    def local_open(self, event):
        if self.local_tree.identify_region(event.x, event.y) not in ('tree', 'cell'):
            return
        key = self.local_tree.identify_row(event.y)
        entry = self.local_paths.get(key)
        if entry:
            path, directory = entry
            if directory:
                self.folder.set(str(path))
                self.refresh_local()
            else:
                self.local_tree.selection_set(key)
                self.local_selected()
                self.play_selected()
            return 'break'

    def loop_count(self):
        return 0 if self.loops.get().strip() == '∞' else int(self.loops.get())

    def update_loop_options(self, *_):
        try:
            infinite = self.loop_count() == 0
        except ValueError:
            infinite = False
        advanced = self.advanced.get()
        for widget in (self.loops_spin, self.loops_label):
            widget.configure(state='normal' if advanced else 'disabled')
        state = 'normal' if advanced and not infinite else 'disabled'
        for widget in (self.seconds_entry, self.seconds_label, self.fade_check):
            widget.configure(state=state)

    def play_double_click(self, event):
        if self.tree.identify_region(event.x, event.y) not in ('tree', 'cell'):
            return
        name = self.tree.identify_row(event.y)
        if name:
            self.tree.selection_set(name)
            self.remote_selected(event)
            self.play_selected()
            return 'break'

    def log(self, msg):
        self.events.put(('log', str(msg)))

    def save_config(self):
        self.config['tracks'] = self.metadata
        self.settings.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.settings.with_suffix('.tmp')
        tmp.write_text(json.dumps(self.config, ensure_ascii=False), encoding='utf-8')
        tmp.replace(self.settings)

    def send_raw(self):
        cmd = self.raw_command.get().strip()
        if cmd and self.busy:
            self.log('処理中: コマンド未送信 ' + cmd)
            return
        if cmd:
            if cmd.upper().startswith(('PUT ', 'PUTACK ', 'LOAD ')) or '\n' in cmd or '\r' in cmd:
                messagebox.showwarning('送信', 'バイナリ転送コマンドは使用できません')
                return
            # ポート未選択など、送信を開始できない場合は入力を残す。
            if not self.port.get():
                messagebox.showwarning('ポート未選択', 'COMポートを選択してください')
                return
            if cmd=='FORMAT' and not messagebox.askyesno('ストレージ初期化','未マウントのFlashを初期化します。保存データが失われる可能性があります。実行しますか？'):return
            self.run(self.raw, cmd)
            # 連続する同一コマンドは履歴に重複登録しない。
            if not self.raw_history or self.raw_history[-1] != cmd:
                self.raw_history.append(cmd)
            self.raw_history_index = len(self.raw_history)
            self.raw_draft = ''
            self.raw_command.set('')
            self.raw_entry.focus_set()

    def move_raw_history(self, direction):
        # 入力欄にフォーカスがある時だけ上下キーで履歴を移動する。
        count = len(self.raw_history)
        if not count:
            return 'break'
        if self.raw_history_index == count and direction < 0:
            self.raw_draft = self.raw_command.get()
        self.raw_history_index = max(0, min(count, self.raw_history_index + direction))
        text = (self.raw_draft if self.raw_history_index == count
                else self.raw_history[self.raw_history_index])
        self.raw_command.set(text)
        self.raw_entry.icursor('end')
        return 'break'

    def raw(self, port, cmd):
        if cmd.upper() in ('DEBUG ON', 'DEBUG OFF'):
            return self.set_debug(port, cmd.upper().endswith('ON'))
        ser = self.get_session(port)
        if (cmd.startswith('SELECT ') or cmd == 'M P') and (reason := bluetooth_block_reason(ser)):
            raise RuntimeError(reason)
        self.monitor_event.set()
        self.events.put(('monitor_on', None))
        self.log('TX  ' + cmd)
        # 手動コマンドも設定画面と同じ再起動・再接続経路を通す。
        if ser.capabilities.get('mode') == 'BTSETUP':
            if cmd == 'BTEXIT': return self.setup_exit(port)
            if cmd.startswith('BTNAME '):
                self.command(ser, 'BTNAME '+self.validate_btname(cmd[7:]), 'OK BTNAME')
                return self.read_btname(ser)
        if self.has_btname(ser.capabilities):
            if cmd == 'BTSETUP' and ser.capabilities.get('btsetup') == '1': return self.setup_enter(port)
            if cmd == 'BTNAME?':
                return self.read_btname(ser)
            if cmd.startswith('BTNAME '):
                return self.set_btname(port, self.validate_btname(cmd[7:]))
        if cmd.split()[0] in ('PUT','PUTACK'): raise RuntimeError('この操作は専用画面またはシリアルモニターで実行してください')
        self.command(ser, cmd, 'OK ', timeout=90 if cmd.startswith('SELECT ') else 8)

    def toggle_debug(self):
        if self.busy or not self.port.get():
            self.debug_check.state(['alternate'])
            return
        self.run(self.set_debug, self.debug.get())

    def set_debug(self, port, enabled):
        cmd = 'DEBUG ON' if enabled else 'DEBUG OFF'
        try:
            ser=self.get_session(port)
            self.command(ser, cmd, 'OK DEBUG')
            ser.diag_enabled=enabled
            self.log(cmd + ' OK')
            self.events.put(('debug', enabled))
        except Exception:
            self.events.put(('debug', None))
            raise

    def start_analysis(self):
        if self.busy: return
        source = self.source
        if source is None or source.suffix.lower() != '.mgs':
            messagebox.showinfo('MGS解析', 'MGSファイルを選択してください'); return
        candidate = pathlib.Path(self.converter.get() or 'kss2vgm.exe')
        if not candidate.is_file():
            self.choose_converter(); candidate = pathlib.Path(self.converter.get())
            if not candidate.is_file(): return
        self.busy = True
        def job():
            try:
                # 曲の構造を調べるため、転送用の詳細設定には依存しない。
                data = self._convert_mgs(source, INFINITE_CAP, 0, str(candidate.resolve()), False,
                                         automatic=True)
                self.validate_automatic_vgm(data)
                total, marker, period = inspect_vgm(data)
                from vgm_chips import optimize_chips
                try:
                    _, disabled = optimize_chips(data)
                    chips = ' / '.join(c for c in ('OPLL','PSG','SCC') if c not in disabled)
                except ValueError: chips = '未判定'
                timing = (f'イントロ: {(total-period)/RATE:.3f} 秒\nループ周期: {period/RATE:.3f} 秒'
                          if marker is not None else f'ループなし / 全長: {total/RATE:.3f} 秒')
                result = f'{source.name}\n{timing}\n使用音源（推定）: {chips}\n解析方式・詳細はログを参照'
                self.log(result); self.events.put(('analysis', result))
            except Exception as exc:
                self.log(f'MGS解析失敗: {exc}'); self.events.put(('error', str(exc)))
            finally: self.events.put(('done', None))
        threading.Thread(target=job, daemon=True).start()

    def part_control_session(self, command=None):
        ser = self.session
        if self.busy or not ser or ser.read_error or ser.capabilities.get('partmute') != '1':
            return None
        sample = ser.telemetry
        if not sample or not sample[1] or time.monotonic() - sample[0] >= 1.5:
            return None
        if command:
            self.run(self.part_send, ser, command)
        return ser

    def meter_columns(self):
        width = max(100, self.meter.winfo_width())
        step = (width - 36 - 2 * 12) / 17
        return [(18 + i * step + 12 * ((i >= 9) + (i >= 12)), step) for i in range(17)]

    def part_click(self, event):
        ser = self.part_control_session()
        if not ser:
            return
        if event.y < 45:
            if event.y >= 25:
                for x, mask in getattr(self, '_part_groups', []):
                    if abs(event.x - x) < 25:
                        command = mask if event.num == 3 else f'M T{mask:05X}'
                        self.run(self.part_send, ser, command)
                        return
            return
        for i, (x, step) in enumerate(self.meter_columns()):
            if x <= event.x < x + step:
                cmd = (f'M S{0 if ser.part_state and ser.part_state[2] == i+1 else i+1:02d}'
                       if event.num == 3 else f'M T{1<<i:05X}')
                self.run(self.part_send, ser, cmd)
                return

    def active_group_solo(self, ser):
        group = self.group_solo
        if group is None or group[0] is not ser or not ser.telemetry:
            return None
        _, generation, mask, _, confirmed = group
        sample = ser.telemetry
        if sample.gen != generation or not sample.running:
            return None
        # 通信直後の通知には、まだ変更前の値が入ることがある。
        if sample.received > confirmed + 0.4 and (sample.solo or sample.effective != (0x1ffff ^ mask)):
            return None
        return group

    def part_send(self, port, ser, cmd):
        if self.session is not ser:
            return
        group = self.active_group_solo(ser)
        if isinstance(cmd, int):
            sample = ser.telemetry
            if not sample or not sample.running or time.monotonic() - sample.received >= 1.5:
                return
            # 既存の全チャンネル指定で、選んだ音源以外を一括ミュートする。
            saved = group[3] if group else sample.mute
            restore = group is not None and cmd == group[2]
            mask = saved if restore else 0x1ffff ^ cmd
            self.command(ser, f'M M{mask:05X}', 'OK M', timeout=2)
            self.group_solo = None if restore else (ser, sample.gen, cmd, saved, time.monotonic())
            return
        if group and cmd != 'M C':
            self.command(ser, f'M M{group[3]:05X}', 'OK M', timeout=2)
            self.group_solo = None
        self.command(ser, cmd, 'OK M', timeout=2)
        self.group_solo = None

    def open_diagnostics(self):
        if self.diagnostics and self.diagnostics.window.winfo_exists(): self.diagnostics.window.lift(); return
        self.diagnostics=DiagnosticsWindow(self)

    def volume_change(self,value):
        if self.volume_sync:return
        ser=self.session
        if ser and ser is self.volume_session and ser.telemetry and not ser.read_error:
            self.volume_pending=round(float(value));self.volume_value.set(str(self.volume_pending))

    def volume_send(self, port, ser, value):
        if self.session is ser:self.command(ser,f'M V{value:02d}','OK M',timeout=2)

    def repeat_change(self,event=None):
        if not self.busy and self.session:
            self.run(self.volume_or_repeat,self.session,'M R'+str(('OFF','ONE','ALL').index(self.repeat_var.get())),quiet=True)

    def volume_or_repeat(self, port, ser, cmd):
        if self.session is ser:self.command(ser,cmd,'OK M',timeout=2)

    def volume_tick(self):
        ser=self.session;now=time.monotonic()
        if ser is not self.volume_session:
            self.volume_session=ser;self.volume_pending=None;self.volume_drag=False;self.volume_last_sent=None;self.volume_confirm_until=0
        sample=ser.telemetry if ser and ser.port==self.port.get() and not ser.read_error and ser.capabilities.get('m')=='1' else None
        fresh=sample and now-sample[0]<1.5
        self.volume_slider.configure(state='normal' if fresh else 'disabled');self.repeat_combo.configure(state='readonly' if fresh else 'disabled')
        if fresh:
            if self.volume_pending is not None and not self.busy and now-self.volume_sent_at>=.05:
                value=self.volume_pending;self.volume_pending=None
                if value!=sample.volume or self.volume_last_sent is not None and value!=self.volume_last_sent:
                    self.volume_sent_at=now;self.volume_last_sent=value;self.volume_confirm_until=now+.5
                    self.run(self.volume_send,ser,value,quiet=True)
            if not self.busy and self.volume_pending is None and not self.volume_drag and now>=self.volume_confirm_until:
                self.volume_sync=True;self.volume_slider.set(sample.volume);self.volume_sync=False;self.volume_value.set(str(sample.volume));self.repeat_var.set(('OFF','ONE','ALL')[sample.repeat])
        else:
            self.volume_pending=None;self.volume_value.set('--')
        self.root.after(50,self.volume_tick)

    def draw_meter(self):
        now = time.monotonic()
        ser = self.session
        if ser is not self.meter_session:
            self.meter_session = ser; self.last_sample = None
            self.meter_values = [0.0]*17; self.meter_peaks = [0.0]*17
            self.meter_hold = [0.0]*17
        sample = ser.telemetry if ser and ser.port == self.port.get() and not ser.read_error else None
        fresh = sample is not None and now-sample[0] < 1.5
        running = fresh and sample[1]
        new = fresh and sample is not self.last_sample
        if new:
            track=ser.track
            if sample.gen and track and track[0]==sample.gen:
                name=track[1] if running else None
                with ser.track_lock:tag=ser.track_tags.pop(sample.gen,None)
                if tag and tag.get('file','').lstrip('/')==track[1]: self.events.put(('gd3',(ser,{track[1]:tag},False)))
                if name!=self.active or getattr(self,'_display_gen',None)!=sample.gen:
                    self._display_gen=sample.gen;self.active=name;self.last_elapsed=None;self.repeats=0
                    for item in self.tree.get_children(): self.tree.item(item,text=('▶ ' if item==name else '')+item)
                    self.mark_local();self.remote_selected()
            elif sample.gen and running and getattr(self,'_display_gen',None)!=sample.gen:
                self.active=None;self.last_elapsed=None;self.play_label.set('曲情報取得中');self.progress['value']=0
                for item in self.tree.get_children():self.tree.item(item,text=item)
            self.last_sample = sample
            self.meter_samples += 1
            self.meter_age_ms = int((now-sample[0])*1000)
        for i in range(17):
            v = max(0.0, self.meter_values[i]-0.10) if running else 0.0
            if new and running:
                # 対数目盛。音源ごとの実測値に合わせた暫定スケール。
                target = min(1.0, math.log1p(sample[4][i])/math.log1p(4096))
                v = max(v, target)
            self.meter_values[i] = v
            if v >= self.meter_peaks[i]:
                self.meter_peaks[i] = v; self.meter_hold[i] = now+0.45
            elif now > self.meter_hold[i]: self.meter_peaks[i] = max(v, self.meter_peaks[i]-0.06)
            if not running: self.meter_peaks[i] = 0
        c = self.meter
        w = max(100,c.winfo_width()); h = max(80,c.winfo_height())
        # 同じCanvas項目を再利用し、毎秒数千個の生成・削除を避ける。
        if getattr(self, '_meter_size', None) != (w,h):
            c.delete('all'); self._meter_size = (w,h); self._meter_items = {}; self._meter_colors = {}
        items = self._meter_items
        supported = bool(ser and ser.capabilities.get('partmute') == '1')
        state = ser.part_state if supported and running else None
        effective, solo = (state[1],state[2]) if state else (0,0)
        clear_state = 'normal' if self.part_control_session() else 'disabled'
        if self.clear_parts_button.cget('state') != clear_state:
            self.clear_parts_button.configure(state=clear_state)
        blink = bool(effective and int(now / .125) % 2)
        background = '#9b4f18' if blink else '#202831'
        if self.clear_parts_button.cget('bg') != background:
            self.clear_parts_button.configure(bg=background)
        columns = self.meter_columns()
        previous_group = self.group_solo
        group = self.active_group_solo(ser) if running else None
        if group is None and previous_group is self.group_solo:
            self.group_solo = None
        if 'controls' not in items:
            c.create_text(8, 12, anchor='w', text='L-Click to MUTE / R-Click to SOLO', fill='#d4dce5')
            items['controls'] = c.create_window(w - 8, 12, anchor='e', window=self.clear_parts_button)
        self._part_groups = []
        for label, first, last, command in (
            ('FM', 0, 8, 0x001ff), ('PSG', 9, 11, 0x00e00), ('SCC', 12, 16, 0x1f000),
        ):
            center = (columns[first][0] + sum(columns[last])) / 2
            self._part_groups.append((center, command))
            key = ('group', label)
            if key not in items:
                items[key] = c.create_text(center, 34, text=label, fill='#d4dce5', font=('TkDefaultFont', 9))
            c.itemconfigure(items[key], fill='#ffd36a' if group and group[2] == command else '#d4dce5')
        labels = ([f'F{i+1}' for i in range(6)] + (['BD','HH','TC'] if fresh and sample.flags&2 else ['F7','F8','F9'])
                  + [f'P{i+1}' for i in range(3)] + [f'S{i+1}' for i in range(5)])
        for i, (label, (x, step)) in enumerate(zip(labels, columns)):
            color = '#48c9a0' if i<6 else '#e9ad58' if i<9 else '#62aef4' if i<12 else '#bc91ef'
            muted = bool(effective & (1<<i))
            if muted: color = "#48505a"
            for j in range(10):
                y = h-21-j*6
                key=(i,j); fill=color if self.meter_values[i]*10>j else ('#20252a' if muted else '#29343e')
                if key not in items: items[key]=c.create_rectangle(x+3,y-4,x+step-3,y,fill=fill,outline='')
                elif self._meter_colors.get(key) != fill: c.itemconfigure(items[key],fill=fill)
                self._meter_colors[key] = fill
            y=h-21-min(9,int(self.meter_peaks[i]*10))*6-5
            key=(i,'peak')
            if key not in items: items[key]=c.create_line(x+3,y,x+step-3,y,fill='#f6e6b4',width=2)
            c.coords(items[key],x+3,y,x+step-3,y)
            c.itemconfigure(items[key],state='normal' if self.meter_peaks[i]>0 else 'hidden')
            if (i,'label') not in items: items[i,'label']=c.create_text(x+step/2,h-8,text=label,fill='#d4dce5',font=('TkDefaultFont',9))
            c.itemconfigure(items[i,'label'],text=('■' if muted else label),fill='#ffd36a' if solo==i+1 else '#68717b' if muted else '#d4dce5')
        if fresh and not running and new and not self.busy:
            self.active = None
            self.mark_local()
            for name in self.tree.get_children(): self.tree.item(name, text=name)
            self.play_label.set("停止"); self.progress['value'] = 0
        if running and not self.busy:
            self.update_time(sample[2]/1000+min(0.25,now-sample[0]), sample[3])
        self.root.after(50,self.draw_meter)

    def update_time(self, value, actual_loops=None):
        if not self.active: return
        if self.last_elapsed is not None and value + 0.5 < self.last_elapsed:
            self.repeats += 1
        self.last_elapsed = value
        meta = self.metadata.get(self.active, {})
        total = meta.get('total', 0)
        period = meta.get('loop', 0)
        pos = value
        loops = self.repeats
        if total and period and value >= total:
            loops += 1 + int((value-total)/period)
            pos = total-period+(value-total)%period
        if actual_loops is not None: loops = actual_loops
        def fmt(t): return f'{int(t)//60:02d}:{int(t)%60:02d}'
        label = ('一時再生中: ' + self.temp_title) if self.temporary and self.active == self.temporary[1] else self.active
        self.play_label.set(f'{label}   {fmt(pos)} / {fmt(total) if total else "--:--"}   LOOP: {loops}' + (' (推定)' if actual_loops is None else ''))
        self.progress['value'] = min(100, pos/total*100) if total else 0

    def receive(self, msg):
        if msg.startswith('BTEVENT connection='): self.bt_dirty.set()
        if msg=='VOLUME_SAVE_ERROR':self.log('音量のFlash保存に失敗：次回の曲切替で再試行')
        if self.monitor_event.is_set():
            # モニター表示だけは古い行を捨ててもよい。応答キューとは別。
            with self.rx_log_lock:
                if len(self.rx_logs) == self.rx_logs.maxlen: self.rx_log_dropped += 1
                self.rx_logs.append('RX  ' + msg)

    def communication_diag(self):
        ser = self.session
        if not ser:
            self.log('通信診断: 未接続'); return
        self.log(f'通信診断 RX={ser.telemetry_rx} BAD={ser.telemetry_bad} '
                 f'BATCH_SKIP={ser.telemetry_batch} DRAW={self.meter_samples} '
                 f'AGE_MS={self.meter_age_ms} RESPONSE_Q={ser.responses.qsize()} '
                 f'GUI_Q={self.events.qsize()} LOG_DROP={self.rx_log_dropped}')

    def toggle_monitor(self):
        if self.monitor.get():
            self.monitor_event.set()
            if self.port.get() and not self.busy:
                self.run(self.ensure_connected)
        else:
            self.monitor_event.clear()

    def port_changed(self, _event=None):
        self.device.set("機種: 未確認")
        self.apply_caps({})
        self.debug_check.state(['alternate'])
        self.status.set("未確認")
        if self.bt_window and self.bt_window.winfo_exists(): self.bt_window.destroy()
        self.bt_window=None
        self._port_pending=True
        self.clear_selection(self.tree)
        self.remote_selected()
        if not self.busy: self.switch_port()

    def switch_port(self):
        self._port_pending=False
        if self.session: self.session.close(); self.session=None
        self.remote_list_session = None
        self.debug_time=None; self.bt_dirty.clear(); self.bt_next_poll=0
        self.remote_tags.clear(); self.active=None; self.tree.delete(*self.tree.get_children()); self.remote_count.set('0 曲'); self.capacity.set('容量: 未取得'); self.storage_bar['value']=0
        self.play_label.set('未再生'); self.progress['value']=0
        self.remote_selected()
        self.run(self.list_remote)

    def scan(self):
        try:
            from serial.tools import list_ports
            ports = [item.device for item in list_ports.comports()]
        except ImportError:
            ports = []
        self.ports['values'] = ports
        if ports and not self.port.get():
            self.port.set(ports[0])

    def drain(self):
        # 制御イベントを先に処理し、モニターはまとめて描画する。
        debug_sample = self.debug_time
        if debug_sample is not getattr(self, "_last_debug_sample", None):
            self._last_debug_sample = debug_sample
            if debug_sample is not None and (not self.session or not self.session.playinfo_supported):
                self.update_time(debug_sample[1])
        try:
            for _ in range(100):
                kind, value = self.events.get_nowait()
                if kind == 'monitor_on':
                    self.monitor.set(True)
                elif kind == 'debug':
                    self.debug.set(bool(value)); self.debug_check.state(['!alternate'] if value is not None else ['alternate'])
                elif kind == 'analysis':
                    messagebox.showinfo('MGS解析', value, parent=self.root)
                elif kind == 'time':
                    if not self.session or not self.session.playinfo_supported: self.update_time(value)
                elif kind == 'sync_active':
                    ser, name = value
                    if ser is self.session and ser.port == self.port.get() and name != self.active:
                        self.active = name; self.last_elapsed = None; self.repeats = 0
                        for item in self.tree.get_children():
                            self.tree.item(item, text=('▶ ' if item == name else '') + item)
                        self.mark_local(); self.remote_selected()
                        if ser.telemetry: self.update_time(ser.telemetry[2]/1000, ser.telemetry[3])
                elif kind == 'active':
                    self.active = value; self.last_elapsed = None; self.repeats = 0
                    for name in self.tree.get_children():
                        self.tree.item(name, text=('▶ ' if name == value else '') + name)
                    self.mark_local()
                    self.remote_selected()
                    if value: self.update_time(0)
                    else: self.play_label.set('停止'); self.progress['value'] = 0
                elif kind == 'gd3':
                    ser, tags, replace = value
                    if ser is self.session and ser.port == self.port.get():
                        if replace: self.remote_tags.clear()
                        self.remote_tags.update(tags)
                        for name in self.tree.get_children():
                            self.tree.set(name,'title',display(self.remote_tags.get(name))[0])
                        self.remote_selected()
                elif kind == 'meta':
                    name, meta = value; self.metadata[name] = meta
                    try: self.save_config()
                    except OSError as exc: self.log(f'設定保存失敗: {exc}')
                elif kind == 'fallback':
                    request = value
                    choice = simpledialog.askstring('ループ判定不能', '1: 有限演奏（秒数指定）\n2: 楽曲構造から推定\n3: 曲全体をループ\n4: 手動区間指定\nキャンセル: 中止', parent=self.root)
                    request['choice'] = choice
                    if choice in ('1','2','3','4'):
                        request['seconds'] = simpledialog.askinteger('変換秒数', '変換する秒数 (1～3600)', minvalue=1, maxvalue=3600, initialvalue=120, parent=self.root)
                    if choice == '4' and request.get('seconds'):
                        request['begin'] = simpledialog.askfloat('開始', 'ループ開始秒', minvalue=0, parent=self.root)
                        request['end'] = simpledialog.askfloat('終了', 'ループ終了秒', minvalue=0, parent=self.root)
                    request['event'].set()
                elif kind == 'log':
                    self.logbox.configure(state='normal')
                    self.logbox.insert('end', value + '\n')
                    # Keep serial monitoring usable for long runs.
                    if int(self.logbox.index('end-1c').split('.')[0]) > 1600:
                        self.logbox.delete('1.0', '400.0')
                    self.logbox.see('end')
                    self.logbox.configure(state='disabled')
                elif kind == 'status':
                    self.status.set('USB接続中' if value.startswith('接続: ') else value)
                elif kind == 'caps':
                    self.apply_caps(value)
                elif kind == 'bt':
                    ser, fields = value
                    if ser is self.session and ser.port == self.port.get(): self.show_bt(fields)
                elif kind in ('btname', 'btname_saved'):
                    ser, name = value
                    if ser is self.session and ser.port == self.port.get():
                        self.bt_boot_name = name
                        self.bt_label.set('BT設定: ' + (name or '未登録'))
                        if name and ser.capabilities.get('btsetup') != '1': self.remember_btname(name)
                        if kind == 'btname_saved':
                            if self.bt_window and self.bt_window.winfo_exists(): self.bt_window.destroy(); self.bt_window = None
                            self.log('BT起動時設定確認: ' + name)
                elif kind == 'bt_connected':
                    ser, mac = value
                    if ser is self.session and self.bt_window and self.bt_window.winfo_exists():
                        self.bt_window.destroy(); self.bt_window = None
                elif kind == 'setup_note':
                    if self.bt_window and self.bt_window.winfo_exists(): self.setup_note.set(value)
                elif kind == 'setup_rows':
                    if self.bt_window and self.bt_window.winfo_exists():
                        self.setup_tree.delete(*self.setup_tree.get_children())
                        for mac,(name,rssi,saved) in value.items():
                            self.setup_tree.insert('', 'end', iid=mac, text=name, values=(rssi,mac,'済' if saved else ''))
                elif kind == 'btlist':
                    self.show_bt_list(value)
                elif kind == 'local_refresh':
                    self.refresh_local()
                elif kind == 'device':
                    self.device.set(value)
                elif kind == 'capacity':
                    total, used = value
                    self.capacity.set(f'容量: {used:,} / {total:,} bytes ({used/total:.1%})' if total else '容量: 未取得')
                    self.storage_bar['value'] = min(100, used/total*100) if total else 0
                elif kind == 'files':
                    ser, files = value
                    if ser is not self.session or ser.port != self.port.get() or ser.read_error:
                        continue
                    self.remote_count.set(f'{len(files)} 曲')
                    selected = self.tree.selection() if ser is self.remote_list_session else ()
                    self.remote_list_session = ser
                    scroll = self.tree.yview()
                    self.tree.delete(*self.tree.get_children())
                    for name, size in files:
                        self.tree.insert('', 'end', iid=name, text=('▶ ' if name == self.active else '') + name, values=(display(self.remote_tags.get(name))[0], f'{size:,}'))
                    for name in selected:
                        if self.tree.exists(name): self.tree.selection_add(name)
                    if scroll: self.tree.yview_moveto(scroll[0])
                    self.remote_tags = {k:v for k,v in self.remote_tags.items() if self.tree.exists(k)}
                    self.remote_selected()
                elif kind == 'deleted':
                    ser, name = value
                    if ser is self.remote_list_session and self.tree.exists(name):
                        self.tree.delete(name)
                        self.remote_tags.pop(name, None)
                        self.remote_count.set(f'{len(self.tree.get_children())} 曲')
                        self.remote_selected()
                elif kind == 'confirm_upload':
                    title, prompt = value or (
                        '演奏中', '演奏を停止して転送しますか？\n「いいえ」でキャンセルします。')
                    self.upload_approved = messagebox.askyesno(title, prompt)
                    self.upload_confirmation.set()
                elif kind == 'done':
                    self.busy = False
                    if getattr(self,'_port_pending',False):
                        self.switch_port(); continue
                    if self.status.get() == '処理中':
                        self.status.set('USB接続中' if self.session and not self.session.read_error else '未確認')
                elif kind == 'error':
                    messagebox.showerror('エラー', value)
        except queue.Empty:
            pass
        with self.rx_log_lock:
            lines = list(self.rx_logs)
            self.rx_logs.clear()
        if lines:
            self.logbox.configure(state='normal')
            self.logbox.insert('end', '\n'.join(lines) + '\n')
            if int(self.logbox.index('end-1c').split('.')[0]) > 1600:
                self.logbox.delete('1.0', '400.0')
            self.logbox.see('end')
            self.logbox.configure(state='disabled')
        if self.session and self.session.read_error and self.session is not getattr(self, '_failed_port_session', None):
            self._failed_port_session = self.session
            self.scan()
        ser = self.session
        if (not self.busy and ser and not ser.read_error and ser.port == self.port.get()
                and ser.capabilities.get('mode') != 'BTSETUP'
                and self.has_btname(ser.capabilities) and ser.ready_count != ser.ready_handled):
            self.run(self.recover_btname_boot, ser, quiet=True)
        # 別セッションで取得した一覧から再生先を選べないようにする。
        listed = self.remote_list_session
        if listed and (listed is not self.session or listed.read_error
                       or listed.port != self.port.get()):
            self.remote_list_session = None
            self.clear_selection(self.tree)
            self.remote_selected()
        self.update_play_button()
        self.update_preview_registration()
        self.root.after(80, self.drain)

    def run(self, func, *args, quiet=False):
        if self.busy:
            return
        if not self.port.get():
            messagebox.showwarning('ポート未選択', 'COMポートを選択してください')
            return
        self.busy = True
        self.update_play_button()
        if not quiet: self.status.set('処理中')
        port = self.port.get()

        def job():
            try:
                func(port, *args)
            except Exception as exc:
                self.log(f'ERROR: {exc}')
                self.events.put(('done', None))
                self.events.put(('error', str(exc)))
            else:
                self.events.put(('done', None))
        threading.Thread(target=job, daemon=True).start()

    def get_session(self, port):
        if self.session and (self.session.port != port or self.session.read_error):
            self.session.close()
            self.session = None
        if not self.session:
            self.session = PortSession(port, self.receive)
            self.log(f'接続: {port}')
            try:
                # 起動直後の未準備状態を考慮し、読み取り専用STATUSだけ再試行。
                for attempt in range(3):
                    try:
                        info = self.command(self.session, 'STATUS', 'OK STATUS', timeout=2)
                        break
                    except RuntimeError:
                        if attempt == 2:
                            # USB CDC機器向け: 無応答時のみDTRを有効にして再試行。
                            self.session.serial.dtr = True
                            time.sleep(0.3)
                            info = self.command(self.session, 'STATUS', 'OK STATUS', timeout=2)
                            break
                        time.sleep(0.3)
                fields = dict(re.findall(r'(\w+)=([^\s]+)', ' '.join(info)))
                validate_status(fields)
                self.session.capabilities = fields
                if supports_bt_notification(self.session):
                    self.refresh_bluetooth(port, self.session)
                self.events.put(('caps', fields))
                self.events.put(('device', fields.get('model','機種: 未確認')+' '+fields.get('fw','')))
                if fields.get('p') == '1':
                    if self.has_btname(fields):
                        self.restore_btname_session(self.session)
                    else:
                        self.command(self.session, 'PLAYINFO ON 200', 'OK PLAYINFO ON')
                        self.session.playinfo_supported = True
                if fields.get('d')=='1':
                    rows=self.command(self.session,'DIAGCAP','OK DIAGCAP',timeout=3)
                    self.session.diag_caps={x.split()[1]:x.split()[2] for x in rows if x.startswith('CAP ') and len(x.split())==3}
                    rows=self.command(self.session,'DEBUG?','OK DEBUG?',timeout=3)
                    self.session.diag_enabled=any('enabled=1' in x.split() for x in rows)
                    self.events.put(('debug',self.session.diag_enabled))
                if self.has_btname(fields):
                    try:
                        self.read_btname(self.session)
                    except RuntimeError as exc:
                        self.log(f'Bluetooth登録名を取得できません: {exc}')
            except Exception as exc:
                self.log(f'機種確認/PLAYINFO: {exc}')
                self.session.close(); self.session=None
                self.events.put(('caps',{}))
                raise RuntimeError(f'Rev.8接続確認失敗：FW・COMポート・通信仕様を確認してください。\n{exc}') from exc
        return self.session

    def ensure_connected(self, port):
        self.get_session(port)
        self.events.put(('status', f'接続: {port}'))

    @staticmethod
    def command(ser, cmd, success, timeout=8):
        started=ser.start_request(cmd)
        deadline=time.monotonic()+timeout; lines=[]
        while time.monotonic()<deadline:
            try: line=ser.next_response(max(.001,deadline-time.monotonic()))
            except TimeoutError: break
            lines.append(line)
            if line.startswith('ERR'):
                ser.request_id = None
                if line in ('ERR SELECT AUDIO_NOT_READY', 'ERR M AUDIO_NOT_READY'):
                    ser.bluetooth_sample = None
                    ser.bt_poll_at = 0
                    raise DeviceCommandError(BT_GUIDANCE)
                raise DeviceCommandError(line)
            if line.startswith(success):
                ser.response_ms=(time.monotonic()-started)*1000
                if hasattr(ser,"response_history"):
                    with ser.diag_lock:ser.response_history.append((time.monotonic(),ser.response_ms))
                if not line.startswith('READY'):ser.request_id=None
                return lines
        ser.request_id=None
        raise RuntimeError(f'{cmd}: 応答待ちタイムアウト。通信状態を確認してください。')

    def refresh_bluetooth(self, port, ser):
        if self.session is not ser or not supports_bt_notification(ser):
            return
        ser.bt_poll_at = time.monotonic() + 15
        try:
            lines = self.command(ser, 'BTSTATE?', 'OK BTSTATE', timeout=2)
            if not any(parse_bluetooth(line) for line in lines):
                self.log('BT状態照会: 有効な応答なし')
        except RuntimeError as exc:
            self.log(f'BT状態照会: {exc}')

    def poll_state(self):
        ser=self.session
        if (not self.busy and ser and not ser.read_error and ser.port==self.port.get()
                and ser.capabilities.get('p')=='1'):
            sample=ser.telemetry
            if sample and time.monotonic()-sample[0]<1.5:
                if (sample.gen and (not ser.track or ser.track[0]!=sample.gen)) or (ser.list_pending and not sample[1]):
                    self.run(self.sync_state,ser,quiet=True)
        if ser and ser.port == self.port.get() and not ser.read_error and ser.capabilities.get('model')=='ESP32':
            snapshot = bluetooth_snapshot(ser)
            if ser.capabilities.get('mode')=='BTSETUP':
                label = 'Bluetooth設定モード'
            elif snapshot is None:
                label = 'BT状態不明'
            elif snapshot.state == 'CONNECTED':
                label = f'BT接続済み: {snapshot.name or "名称不明"}'
            elif snapshot.state == 'SEARCHING':
                label = 'BT機器探索中'
            elif snapshot.state == 'CONNECTING':
                label = 'BT接続処理中'
            else:
                label = 'BT未接続・ESP32本体で接続'
            if not self.busy and supports_bt_notification(ser) and time.monotonic() >= ser.bt_poll_at:
                self.run(self.refresh_bluetooth, ser, quiet=True)
        else:
            label = ''
        if self.bluetooth_label.get()!=label:
            self.bluetooth_label.set(label)
            self.update_play_button()
        self.root.after(500,self.poll_state)

    def sync_state(self, port, ser):
        if self.session is not ser: return
        sample=ser.telemetry
        if not sample or time.monotonic()-sample[0]>1.5:return
        if sample.gen and (not ser.track or ser.track[0]!=sample.gen):
            self.command(ser,'TRACK?','OK TRACK?',timeout=2)
        if ser.list_pending and not sample[1]:self.list_remote(port)

    def list_remote(self, port, *, strict=False):
        ser = self.get_session(port)
        if ser.capabilities.get('mode') == 'BTSETUP':
            self.events.put(('status','BT設定モード：設定から終了・復帰'))
            if strict: raise RuntimeError('BT設定モードでは一覧取得できません')
            return
        # 自動再生前の厳密経路は従来通り。通常更新は停止確認を先行する。
        if not strict and ser.capabilities.get('p') == '1':
            status = self.command(ser, 'STATUS', 'OK STATUS')
            if not any('playing=0' in line.split() for line in status):
                ser.list_pending = True
                self.events.put(('status','一覧更新予約：停止後に取得'))
                return
        lines = self.command(ser, 'LIST', 'OK LIST', timeout=15)
        files = []
        capacity = (0, 0)
        for line in lines:
            if line.startswith('FS '):
                self.events.put(('status', f'接続: {port}'))
                match = re.search(r'\btotal=(\d+)\s+used=(\d+)', line)
                if match: capacity = tuple(map(int, match.groups()))
            if line.startswith('FILE '):
                try:
                    name, size = line[5:].rsplit(' ', 1)
                    name = name.lstrip('/')
                    if not self.is_temp(name):
                        files.append((name, int(size)))
                except ValueError:
                    continue
        ser.capacity=capacity; ser.file_count=len(files)
        self.events.put(('capacity', capacity))
        self.events.put(('files', (ser, files)))
        self.log(f'一覧取得: {len(files)}曲')
        ser.list_pending = False
        self.refresh_gd3(ser, strict=strict)

    def refresh_gd3(self, ser, *, strict=False):
        # 停止中だけ全曲タグを取得。未対応機種には送信しない。
        if ser.capabilities.get('gd3') != '1': return
        try:
            status = self.command(ser,'STATUS','OK STATUS')
            if not any('playing=0' in line.split() for line in status):
                if strict: raise RuntimeError('停止状態を確認できません')
                ser.list_pending = True
                return
            lines = self.command(ser,'GD3LIST','OK GD3LIST',timeout=120)
            tags = {}
            for line in lines:
                if line.startswith('GD3 '):
                    tag = parse_line(line)
                    if tag: tags[tag['file'].lstrip('/')] = tag
            self.events.put(('gd3',(ser,tags,True)))
        except Exception as exc:
            self.log(f'GD3一覧取得失敗: {exc}')
            if strict: raise

    def simple(self, port, cmd, selected_session=None):
        had_temp = bool(self.temporary)
        if selected_session is None:
            ser = self.get_session(port)
        else:
            # 一覧を取得した接続を使い、切断時に別の本体へ再送しない。
            ser = selected_session
            if ser is not self.session or ser.port != port or ser.read_error:
                raise RuntimeError('接続が変わりました。一覧を更新して選曲してください。')
        if (cmd.startswith('SELECT ') or cmd == 'M P') and (reason := bluetooth_block_reason(ser)):
            raise RuntimeError(reason)
        if cmd.startswith('SELECT ') and self.temporary and cmd[7:] != self.temporary[1]:
            self.command(ser,'M X','OK M');self.cleanup_temp(port,ser)
        self.command(ser, cmd, 'OK ', timeout=90 if cmd.startswith('SELECT ') else 8)
        if cmd == 'M X': self.refresh_gd3(ser)
        self.log(cmd + ' OK')
        if cmd.startswith('SELECT '): self.events.put(('active', cmd[7:]))
        elif cmd == 'M X': self.events.put(('active', None))
        elif cmd.startswith('DELETE '): self.events.put(('deleted', (ser, cmd[7:])))
        if cmd == 'M X' or (cmd.startswith('SELECT ') and self.temporary and cmd[7:] != self.temporary[1]):
            self.cleanup_temp(port, ser)
        if cmd.startswith('DELETE ') or (cmd == 'M X' and had_temp) or (had_temp and not self.temporary):
            self.list_remote(port)

    def cleanup_temp(self, port, ser):
        if self.temporary and self.temporary[0] == port:
            name = self.temporary[1]
            self.command(ser, 'DELETE ' + name, 'OK ')
            self.temporary = None
            self.log('一時ファイル削除: ' + name)

    def poll_temp(self):
        if self.temporary and not self.busy and self.port.get() == self.temporary[0]:
            self.run(self.check_temp)
        self.root.after(2000, self.poll_temp)

    def check_temp(self, port):
        ser = self.get_session(port)
        info = self.command(ser, 'STATUS', 'OK STATUS')
        if any(re.search(r'\bplaying=0\b', line) for line in info):
            self.cleanup_temp(port, ser)
            self.events.put(('active', None))
            self.list_remote(port)

    def selected(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo('選択', 'ファイルを選択してください')
            return None
        return sel[0]

    def playback_port_ready(self, port):
        if not port or port != self.port.get() or getattr(self, '_port_pending', False):
            return False
        ser = self.session
        # PC側は従来どおり、COM選択済みなら初回転送時に接続できる。
        return ser is None or (ser.port == port and not ser.read_error
                               and ser.capabilities.get('mode') != 'BTSETUP'
                               and not bluetooth_block_reason(ser))

    def play_target(self):
        if self.busy or self.play_dispatching or not self.playback_port_ready(self.port.get()):
            return None, None

        ser = self.session
        local = self.local_tree.selection()
        remote = self.tree.selection()
        if local and not remote:
            path, directory = self.local_paths.get(local[0], (None, True))
            if not directory and path == self.source:
                return path, None
        elif remote and not local and ser and ser is self.remote_list_session:
            # 一括ダウンロード用の複数選択では従来の選択順の先頭を再生する。
            name = remote[0]
            if self.tree.exists(name):
                return None, name
        return None, None

    def update_play_button(self):
        if any(self.play_target()):
            self.play_button.state(['!disabled'])
        else:
            self.play_button.state(['disabled'])

    def can_register_preview(self):
        candidate = self.preview_candidate
        ser = self.session
        if (self.busy or not candidate or candidate[0] is not ser or ser.read_error
                or ser.port != self.port.get() or ser.capabilities.get('mode') == 'BTSETUP'
                or self.temporary != (ser.port, self.active)):
            return False
        if not ser.playinfo_supported:
            return True
        sample, track = ser.telemetry, ser.track
        return bool(sample and sample[1] and time.monotonic() - sample[0] < 1.5
                    and track and sample.gen == track[0] and track[1] == self.active)

    def update_preview_registration(self):
        candidate = self.preview_candidate
        if candidate and (candidate[0] is not self.session or candidate[0].read_error):
            self.preview_candidate = None
        self.register_button.state(['!disabled' if self.can_register_preview() else 'disabled'])

    def register_preview(self):
        if not self.can_register_preview():
            return
        candidate = self.preview_candidate
        _, _, name, _ = candidate
        if not VALID.fullmatch(name) or self.is_temp(name):
            messagebox.showerror('ファイル名', '元ファイルの名前を半角英数字・_・-・. の55文字以内に変更して、試聴し直してください')
            return
        self.run(self.save_preview, candidate)

    def confirm_transfer(self, question=None):
        self.upload_approved = False
        self.upload_confirmation.clear()
        self.events.put(('confirm_upload', question))
        return self.upload_confirmation.wait(timeout=120) and self.upload_approved

    def save_preview(self, port, candidate):
        ser, _, name, data = candidate
        if ser is not self.session or ser.read_error or ser.port != port:
            raise RuntimeError('接続が変わりました。正式登録するには試聴し直してください。')
        info = self.command(ser, 'STATUS', 'OK STATUS')
        if any('mode=BTSETUP' in line.split() for line in info):
            raise RuntimeError('BT設定モード：設定を終了してから正式登録してください')
        if any('playing=1' in line.split() for line in info):
            current = self.command(ser, 'TRACK?', 'OK TRACK?')
            own_preview = self.temporary and self.temporary[0] == port and any(
                line.split()[2:3] == [self.temporary[1]] for line in current if line.startswith('TRACK '))
            if not own_preview and not self.confirm_transfer():
                return
            self.command(ser, 'M X', 'OK M')
            self.events.put(('active', None))
        files = self.command(ser, 'LIST', 'OK LIST', timeout=15)
        if any(line[5:].rsplit(' ', 1)[0].lstrip('/') == name
               for line in files if line.startswith('FILE ')):
            if not self.confirm_transfer(('上書き確認', f'{name} を上書きしますか？')):
                return
        self.cleanup_temp(port, ser)
        ack = any('putack=1024' in line.split() for line in info)
        crc = zlib.crc32(data) & 0xffffffff
        self.transfer_data(ser, name, data, crc, ack)
        self.preview_candidate = None
        self.log(f'正式登録完了: {name}')
        self.list_remote(port)

    def play_selected(self):
        if reason := bluetooth_block_reason(self.session):
            self.log(reason)
            return
        source, name = self.play_target()
        if source is not None:
            if not source.is_file():
                self.clear_selection(self.local_tree)
                self.local_selected()
                return
            # 変換ツール選択ダイアログの実行中も再生操作を受け付けない。
            self.play_dispatching = True
            self.update_play_button()
            try:
                self.start_upload(True)
            finally:
                self.play_dispatching = False
                self.update_play_button()
        elif name:
            self.run(self.simple, 'SELECT ' + name, self.remote_list_session)

    def delete_selected(self):
        name = self.selected()
        if name and name == self.active:
            messagebox.showwarning('削除', '演奏を停止してから削除してください')
            return
        if name and messagebox.askyesno('削除確認', f'{name} をLittleFSから削除しますか？'):
            self.run(self.simple, 'DELETE ' + name)

    def choose_converter(self):
        current = pathlib.Path(self.converter.get()) if self.converter.get() else pathlib.Path.cwd() / 'kss2vgm.exe'
        p = filedialog.askopenfilename(title='kss2vgm.exeを選択', parent=self.root,
                initialdir=str(current.parent), initialfile=current.name,
                filetypes=[('実行ファイル', '*.exe'), ('すべて', '*.*')])
        if p:
            self.converter.set(p)
            self.config['converter'] = p
            try: self.save_config()
            except OSError as exc: self.log(f'設定保存失敗: {exc}')

    def choose_upload(self):
        path = filedialog.askopenfilename(title='転送する曲',
                filetypes=[('VGM / VGZ / MGS', '*.vgm *.vgz *.mgs'), ('すべて', '*.*')])
        if not path:
            return
        self.source = pathlib.Path(path)
        self.source_name.set(self.source.name)

    def start_upload(self, temporary=False):
        if self.busy:
            return
        if self.session and self.session.capabilities.get('mode') == 'BTSETUP':
            self.log('BT設定モード：設定を終了してから転送してください')
            return
        if self.temporary and self.temporary[0] != self.port.get():
            messagebox.showwarning('一時再生', '元のポートに戻り、一時再生を停止してください')
            return
        source = self.source
        port = self.port.get()
        if source is None or not source.is_file():
            messagebox.showinfo('ファイル選択', '転送するファイルを選択してください')
            return
        if source.suffix.lower() not in ('.mgs', '.vgm', '.vgz'):
            messagebox.showerror('ファイル形式', 'MGS / VGM / VGZ を選択してください')
            return
        name = source.stem + '.vgz' if source.suffix.lower() != '.vgz' else source.name
        if not temporary and (not VALID.fullmatch(name) or self.is_temp(name)):
            messagebox.showerror('ファイル名', '半角英数字・_・-・. の55文字以内の名前にしてください')
            return
        automatic = not self.advanced.get()
        if automatic:
            seconds, loops, do_fade = INFINITE_CAP, None, False
        else:
            try:
                loops = self.loop_count()
                if not 0 <= loops <= 99:
                    raise ValueError()
            except ValueError:
                messagebox.showerror('ループ回数', '0～99を指定してください（0=無限）')
                return
            if loops == 0:
                seconds, do_fade = INFINITE_CAP, False
            else:
                try:
                    seconds = int(self.seconds.get())
                    if not 1 <= seconds <= 3600:
                        raise ValueError()
                except ValueError:
                    messagebox.showerror('秒数', '1～3600を指定してください')
                    return
                do_fade = self.fade.get()
        if source.suffix.lower() == '.mgs':
            candidate = pathlib.Path(self.converter.get()) if self.converter.get() else pathlib.Path.cwd() / 'kss2vgm.exe'
            if not candidate.is_file(): candidate = pathlib.Path.cwd() / 'kss2vgm.exe'
            if not candidate.is_file():
                self.choose_converter()
                candidate = pathlib.Path(self.converter.get())
                if not candidate.is_file(): return
            if self.converter.get() and pathlib.Path(self.converter.get()).is_file():
                self.config['converter'] = str(candidate.resolve())
                try: self.save_config()
                except OSError as exc: self.log(f'設定保存失敗: {exc}')
            converter = str(candidate.resolve())
        else: converter = ''
        if temporary:
            # ダイアログを閉じるまでに選曲・ポート・接続が無効になった場合は中止する。
            if self.source != source or not self.playback_port_ready(port):
                return
            import uuid
            name = 'MSX_TMP_' + uuid.uuid4().hex[:16] + '.vgz'
        self.run(self.upload_file, source, name, seconds, loops, converter, do_fade, temporary)

    def _convert(self, converter, source, target, play_seconds, loops=None):
        args = [converter, f'-p{play_seconds}']
        if loops is not None:
            args.append(f'-l{loops}')
        args += [f'-o{target}', str(source)]
        result = subprocess.run(args, capture_output=True, text=True,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
                                errors='replace', timeout=240)
        if result.returncode or not target.is_file():
            raise RuntimeError(f'KSS2VGM変換失敗 (exit={result.returncode}):\n'
                               + (result.stderr or result.stdout)[-600:]
                               + '\nkss2vgm 0.1.4以降（-l対応版）を使用してください。')
        data = target.read_bytes()
        samples, _, _ = inspect_vgm(data)
        if samples <= 0:
            raise RuntimeError('変換結果のVGMに再生時間がありません')
        return data, samples

    def convert_mgs(self, source, seconds, loops, converter_name, do_fade):
        try:
            return self._convert_mgs(source, seconds, loops, converter_name, do_fade)
        except ValueError as exc:
            if loops != 0: raise
            self.log(f'ループ判定不能: {exc}')
            request = {'event': threading.Event()}
            self.events.put(('fallback', request)); request['event'].wait()
            choice, cap = request.get('choice'), request.get('seconds')
            if not cap or choice not in ('1','2','3','4'): return None
            with tempfile.TemporaryDirectory() as tmp:
                data, samples = self._convert(converter_name, source, pathlib.Path(tmp)/'fallback.vgm', cap)
            from vgm_loop import parse, _cut_times, make_loop_structure
            if choice == '1': return data
            if choice == '2': return make_loop_structure(data)
            start, total, events = parse(data)
            if choice == '3': begin, end = 0, total
            else:
                if request.get('begin') is None or request.get('end') is None: return None
                begin, end = round(request['begin']*RATE), round(request['end']*RATE)
            if not 0 <= begin < end <= total: raise ValueError('ループ区間が範囲外です')
            return _cut_times(data, start, events, begin, end)

    def _convert_mgs(self, source, seconds, loops, converter_name, do_fade, *, automatic=False):
        """Probe -lN output duration, then generate enough audio for the full fade."""
        converter = converter_path(converter_name)
        # Check CLI compatibility instead of silently ignoring the loop setting.
        help_result = subprocess.run([converter], capture_output=True, text=True,
                                     creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
                                     errors='replace', timeout=10)
        help_text = help_result.stdout + help_result.stderr
        if '-l<num>' not in help_text:
            raise RuntimeError('指定ループ回数を使うには -l 対応の kss2vgm 0.1.4以降が必要です')
        # -lN supported by kss2vgm 0.1.4+, only for MGS.
        # The converter stops at the earlier of -p and the Nth MGS loop.
        if loops == 0:
            from vgm_loop import make_loop, make_loop_timed
            with tempfile.TemporaryDirectory(prefix='msonix_loop_') as tmp:
                self.log(f'無限ループ検出: -l1/-l2/-l3、内部上限{INFINITE_CAP}秒（演奏時間）')
                versions = []
                for i in (1, 2, 3):
                    data, samples = self._convert(converter, source, pathlib.Path(tmp)/f'loop{i}.vgm', INFINITE_CAP, i)
                    if samples >= INFINITE_CAP * RATE - 882:
                        raise ValueError('内部上限3600秒に到達し、自然終端またはループを確定できません。'
                                         '詳細設定をONにすると有限回数・秒数を指定できます')
                    versions.append(data)
                    self.log(f'  -l{i}: {samples:,} samples ({samples/RATE:.3f}秒)')
                # 0.1.4 は自然終端で停止する。-l1/-l2/-l3 が同一なら、上限だけの
                # 変換も照合し、ループ制限で早く終わった可能性を除外する。
                if automatic and versions[0] == versions[1] == versions[2]:
                    full, _ = self._convert(converter, source, pathlib.Path(tmp)/'full.vgm', INFINITE_CAP)
                    try:
                        return self.estimate_state_loop(versions[-1])
                    except ValueError as exc:
                        if full != versions[0] or inspect_vgm(full)[1] is not None:
                            raise ValueError('MGSの自然終端またはループ位置を確定できません') from exc
                        self.log('自然終端を確認: 全区間を使用（フェードなし）')
                        return full
                # Probe -l1 with a different -p to distinguish the 0.1.4
                # trailing-sample behavior from a converter that fixes it.
                first_samples = struct.unpack_from('<I', versions[0], 0x18)[0]
                probe_cap = min(INFINITE_CAP-1, (first_samples+RATE-1)//RATE+1)
                try:
                    self.log(f'末尾補正確認: -p{probe_cap} -l1')
                    probe, _ = self._convert(converter, source, pathlib.Path(tmp)/'loop1_probe.vgm', probe_cap, 1)
                    data, diag = make_loop_timed(*versions, probe, INFINITE_CAP, probe_cap)
                    self.log('ループ判定: ドライバ到達時刻方式 / ' +
                             ('末尾サンプル補正あり' if diag['mode']=='padded' else '補正不要'))
                    self.log('補正後: ' + ' / '.join(f'{n:,}' for n in diag['stops']) + ' samples')
                    self.log('周期: ' + ' / '.join(f'{n:,}' for n in diag['periods']) + ' samples')
                    jitter = abs(diag['periods'][0]-diag['periods'][1])
                    self.log(f'周期差: {jitter} samples ({jitter/RATE*1000:.3f}ms)')
                    if diag['ambiguous']:
                        self.log('注: 秒境界の1サンプルの曖昧さは周期優先・早い位置を採用')
                except ValueError as exc:
                    self.log(f'到達時刻方式で確定できず: {exc}')
                    self.log('従来のレジスタ周期比較方式で再判定')
                    try:
                        data = make_loop(*versions)
                        self.log('ループ判定: 従来方式')
                    except ValueError as exc:
                        self.log(f'従来方式で確定できず: {exc}')
                        try:
                            data = self.estimate_state_loop(versions[-1])
                        except ValueError as exc:
                            if automatic:
                                raise ValueError('MGSのループ位置を確定できません。解析結果を確認してください') from exc
                            raise
            self.log('無限リピート: VGMループ情報を設定（フェードなし）')
            self.log(f'ループ周期: {struct.unpack_from("<I", data, 0x20)[0]/RATE:.3f}秒')
            return data
        cap = seconds + FADE_SECONDS if do_fade else seconds
        with tempfile.TemporaryDirectory(prefix='msonix_') as tmp:
            ref = pathlib.Path(tmp) / 'loop_reference.vgm'
            self.log(f'MGS変換: {source.name} / 最大{seconds}秒 / {loops}ループ')
            data, ref_samples = self._convert(converter, source, ref, cap, loops=loops)
            stop_samples = min(seconds * RATE, ref_samples)
            if ref_samples < seconds * RATE:
                self.log(f'ループ回数／曲終了を優先: {ref_samples/RATE:.2f}秒')
            else:
                self.log(f'秒数上限を優先: {seconds}秒')
            if not do_fade:
                return data
            # If the Nth loop came before the time limit, render more without
            # the -l limit: the fade must begin AFTER the last complete loop.
            if ref_samples < (seconds + FADE_SECONDS) * RATE:
                full = pathlib.Path(tmp) / 'full_fade_source.vgm'
                extra_seconds = math.ceil(stop_samples / RATE) + FADE_SECONDS + 1
                data, _ = self._convert(converter, source, full, extra_seconds)
            self.log(f'フェードアウト: {stop_samples/RATE:.2f}秒から10秒（VGMに焼き込み）')
            # fade_vgm supports sample-accurate start; SCC has squared decay.
            return fade_vgm(data, stop_samples / RATE, FADE_SECONDS)

    @staticmethod
    def validate_automatic_vgm(data):
        from vgm_loop import parse
        total, marker, period = inspect_vgm(data)
        start, duration, events = parse(data)
        if marker is None:
            if period:
                raise ValueError('VGMのループ情報が不整合です')
            return
        # 本体がジャンプできる実コマンド境界と、ループ内の待ち時間を照合する。
        offset = start
        for time_samples, _, command in events:
            if offset == marker and 0 < period == duration - time_samples and total == duration:
                return
            offset += len(command)
        raise ValueError('VGMのループ位置または周期が不正です。元ファイルを確認してください')

    def estimate_state_loop(self, source_data):
        self.log('発音状態によるループ推定（実験的）')
        try:
            from vgm_state_loop import make_loop_state
            data, diag = make_loop_state(source_data)
        except (ImportError, OSError) as exc:
            self.log(traceback.format_exc())
            guidance = ('配布ファイルを確認してください' if getattr(sys, 'frozen', False)
                        else 'Python 3.13のNumPy環境を確認してください')
            raise RuntimeError(f'発音状態解析の読み込み失敗: {exc}。{guidance}') from exc
        self.log(f"ループ開始: {diag['begin']/RATE:.4f}秒 / 周期: {diag['period']/RATE:.4f}秒")
        self.log(f"正規化スコア: {diag['score']:.4f} / 解析時間: {diag['elapsed']:.2f}秒")
        return data

    def upload_file(self, port, source, name, seconds, loops, converter_name, do_fade, temporary=False):
        if temporary:
            self.preview_candidate = None
        if source.suffix.lower() == '.mgs':
            if loops is None:
                data = self._convert_mgs(source, seconds, 0, converter_name, False, automatic=True)
            else:
                data = self.convert_mgs(source, seconds, loops, converter_name, do_fade)
                if data is None: return
        else:
            data = source.read_bytes()
            if source.suffix.lower() == '.vgz':
                data = gzip.decompress(data)
            if do_fade:
                self.log('VGM/VGZ持ち込みファイルはフェード加工の対象外です')
        if loops is None:
            self.validate_automatic_vgm(data)
        # Scan the final stream, after loop construction or baked fade.
        # Older/external unsupported streams are left unchanged rather than guessed.
        from vgm_chips import optimize_chips
        try:
            data, disabled = optimize_chips(data)
            self.log('未使用音源: ' + (' / '.join(disabled) + '（演算省略）' if disabled else 'なし'))
        except ValueError as exc:
            self.log(f'音源最適化をスキップ: {exc}')
        if source.suffix.lower() == '.mgs':
            data = add_mgs_tag(data, source)
        samples, loop_marker, loop_samples = inspect_vgm(data)
        self.log(f'VGM {len(data):,} bytes / {samples/RATE:.1f}秒 / loop={loop_marker}')
        if loop_marker is None and not do_fade:
            self.log('ループマーカーなし: ファイル終端で停止します')
        data = gzip.compress(data, compresslevel=6, mtime=0)
        self.log(f'VGZ {len(data):,} bytes')
        crc = zlib.crc32(data) & 0xffffffff
        ser = self.get_session(port)
        if ser.capabilities.get('mode') == 'BTSETUP':
            raise RuntimeError('BT設定モード：設定を終了してから転送してください')
        if temporary and (reason := bluetooth_block_reason(ser)):
            raise RuntimeError(reason)
        info = self.command(ser, 'STATUS', 'OK STATUS')
        if any('playing=1' in line.split() for line in info):
            if not temporary and not self.confirm_transfer():
                self.log('転送キャンセル')
                return
            self.command(ser, 'M X', 'OK M')
            self.events.put(('active', None))
        self.cleanup_temp(port, ser)

        ack = any('putack=1024' in line.split() for line in info)
        self.log('転送方式: ACK 1024 bytes' if ack else '転送方式: 従来互換')
        if temporary and (reason := bluetooth_block_reason(ser)):
            raise RuntimeError(reason)
        self.transfer_data(ser, name, data, crc, ack)
        self.diagnose_upload(name, data, crc)
        self.log(f'転送完了: {name}')
        self.events.put(('gd3',(ser,{name: {}},False)))
        if temporary:
            self.temp_title = source.name
            self.temp_source = source
            self.temporary = (port, name)
        self.events.put(('meta', (name, {'total': samples/RATE, 'loop': loop_samples/RATE if loop_marker else 0})))

        if self.finish_upload(port, ser, name) and temporary:
            saved_name = source.name if source.suffix.lower() == '.vgz' else source.stem + '.vgz'
            self.preview_candidate = (ser, source.name, saved_name, data)

    def finish_upload(self, port, ser, name):
        # 一覧・タグ取得を停止中に完了させ、再生中のLISTによる音切れを防ぐ。
        try:
            self.list_remote(port, strict=True)
        except Exception as exc:
            self.log(f'転送完了／一覧取得失敗: {exc}（自動再生中止）')
            self.events.put(('error', f'転送完了／一覧取得失敗: {exc}（自動再生中止）'))
            return
        if reason := bluetooth_block_reason(ser):
            self.log('転送完了／自動再生保留：' + reason)
            return
        try:
            self.command(ser, 'SELECT ' + name, 'OK SELECT PLAY', timeout=90)
            self.log(f'自動再生開始: {name}')
            self.events.put(('active', name))
            return True
        except Exception as exc:
            self.log(f'転送は完了しましたが、自動再生できません: {exc}')
            self.events.put(('error', f'転送完了／自動再生失敗: {exc}'))

    def diagnose_upload(self, name, data, crc):
        base = pathlib.Path(os.getenv('LOCALAPPDATA') or pathlib.Path.home())
        target = base / 'MSoniX' / 'Diagnostics' / 'last_upload.vgz'
        temporary = None
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as stream:
                temporary = pathlib.Path(stream.name)
                stream.write(data)
            temporary.replace(target)
            self.log(f'[GD3診断] {name}: {target} / {len(data)} bytes / CRC32={crc:08x}')
        except OSError as exc:
            self.log(f'[GD3診断] 保存失敗: {exc}')
        finally:
            if temporary is not None:
                try: temporary.unlink(missing_ok=True)
                except OSError as exc: self.log(f'[GD3診断] 一時ファイルの整理失敗: {exc}')
        # 診断失敗でも従来の転送を妨げない。
        try:
            raw = gzip.decompress(data)
            rel = struct.unpack_from('<I', raw, 0x14)[0]
            eof = struct.unpack_from('<I', raw, 4)[0] + 4
            self.log(f'[GD3診断] VGM={len(raw)} bytes / EOF={eof} / GD3相対位置=0x{rel:X}')
            if rel:
                off = rel + 0x14
                magic, version, size = struct.unpack_from('<4sII', raw, off)
                self.log(f'[GD3診断] 絶対位置=0x{off:X} / magic={magic!r} / version=0x{version:X} / payload={size} bytes')
            tag = read_tag(raw)
            self.log('[GD3診断] ' + (json.dumps(tag, ensure_ascii=False) if tag else 'タグなし'))
        except Exception as exc:
            self.log(f'[GD3診断] 読み直し失敗: {exc}')

    def transfer_data(self, ser, name, data, crc, ack):
        # READY前の確定拒否と、転送状態不明の中断を区別する。
        verb = 'PUTACK' if ack else 'PUT'
        header = f'{verb} {name} {len(data)} {crc:08x}'
        ready = 'READY ACK 1024' if ack else 'READY'
        phase = 'READY待ち'
        sent = 0
        confirmed = 0
        start = time.monotonic()
        self.log('TX  ' + header)
        try:
            lines = self.command(ser, header, ready, timeout=15)
            if not lines or lines[-1] != ready:
                raise RuntimeError(f'転送開始応答不一致: {lines[-1] if lines else "応答なし"}')
            self.log(f'転送開始応答: {ready}')
            chunk = 1024 if ack else 512
            for off in range(0, len(data), chunk):
                block = data[off:off+chunk]
                phase = 'バイナリ送信'
                if ser.write(block) != len(block):
                    raise RuntimeError('シリアル送信サイズ不一致')
                end = off + len(block)
                sent = end
                if ack and end < len(data):
                    phase = f'ACK {end} 待ち'
                    self.wait_upload_reply(ser, f'ACK {end}', 35)
                    confirmed = end
                if off % (64 * 1024) < chunk or end == len(data):
                    self.events.put(('status', f'転送中 {end:,}/{len(data):,} bytes'))
            phase = '送信フラッシュ'
            ser.serial.flush()
            phase = 'OK SAVED待ち'
            self.wait_upload_reply(ser, 'OK SAVED', 90)
            ser.request_id = None
            ser.transfer_rate = len(data)/max(.001,time.monotonic()-start)

        except Exception as exc:
            # ESP32 Rev.8.0b/cのPUTハンドラでREADY前に返る確定拒否のみ。
            # 未知のERRや無応答は本体が受信中かもしれないので再起動を要求する。
            rejection = re.fullmatch(r'ERR '+verb+r' (FS|ARG|BUSY|SPACE|OPEN)', str(exc))
            if phase == 'READY待ち' and isinstance(exc, DeviceCommandError) and rejection:
                hints = {'FS':'本体のファイルシステムを確認してください',
                         'ARG':'ファイル名・サイズ・CRCを確認してください',
                         'BUSY':'本体の再生を停止してください',
                         'SPACE':'内蔵ストレージの空き容量を確認してください',
                         'OPEN':'本体の一時ファイル作成に失敗しました'}
                detail = f'転送開始拒否: {exc}（{len(data):,} bytes、バイナリ未送信）\n{hints[rejection[1]]}'
                self.log(detail)
                raise RuntimeError(detail) from exc
            detail = (f'転送中断 [{phase}]: {exc}\n'
                      f'送信済み {sent:,}/{len(data):,} bytes / ACK確認済み {confirmed:,} bytes\n'
                      '本体を再起動してから再接続してください')
            self.log(detail)
            ser.request_id = None
            ser.read_error = detail
            raise RuntimeError(detail) from exc

    @staticmethod
    def wait_upload_reply(ser, expected, timeout):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            line = ser.next_response(max(0.05, deadline-time.monotonic()))
            if line.startswith('ERR'):
                raise RuntimeError(line)
            if line == expected:
                return
            if line.startswith(('ACK ', 'OK SAVED')):
                raise RuntimeError(f'転送応答不一致: {line} / expected {expected}')
        raise RuntimeError(f'転送応答タイムアウト: {expected}')

    def close(self):
        if self.temporary and not messagebox.askyesno('一時再生', '一時ファイルが残ります。終了しますか？（停止で削除できます）'):
            return
        self.monitor_event.clear()
        if self.session:
            if self.session.playinfo_supported and not self.busy:
                try: self.session.start_request('PLAYINFO OFF')
                except Exception: pass
            self.session.close()
            self.session = None
        self.root.destroy()


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == '--check-state-loop':
        from state_loop_check import check
        raise SystemExit(check(sys.argv[2]))
    root = tk.Tk()
    App(root)
    root.mainloop()
