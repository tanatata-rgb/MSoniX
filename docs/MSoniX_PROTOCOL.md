# MSoniX 共通通信仕様（Rev.8 現行実装）
初版 2026-11-28 / 更新 2026-12-02 / 文書 Rev.1.3
対象：ESP32 Rev.8.0d、RP2350 Rev.8.0a、Manager Rev.8.0b。
本書は現行実装の要約。詳細設計案 MSoniX_REV8_PROTOCOL.md / MSoniX_REV8_CONCEPT.md と相違する場合は本書と該当ソースを参照し、設計案の未実装部分を実装済みと扱わない。旧7系/6系仕様は文書Rev.1.2に保存。

## 基本・接続
Serial.begin(115200)、LF終端UTF-8テキスト（入力CRLF可）。バイナリはファイル転送時のみ。要求 `@hhhh COMMAND`（hhhh=4桁hex、空白1つ）、各応答行にも同じIDを付与。端末からのタグなし要求も可。非同期P/D/TRACK/GD3PLAYはタグなし。Managerは要求IDを照合し、OK/ERRで完了を判断する。過長・不正行を廃棄し、途中行をコマンドとして扱わない。送信中の行は完結させる。旧通信との互換性はない。

例（架空の状態、RPのクロックは実機設定を照会）：
```
@0001 STATUS
@0001 STATUS protocol=8 playing=0 putack=1024 model=ESP32 fw=Rev8.0d p=1 m=1 d=1 gd3=1 partmute=1 btname=1 btsetup=1 mode=PLAYER
@0001 STATUS audio=A2DP dac=NONE volume=PCM rate=44100 bits=16 heap_scope=8BIT cpu_mhz=240
@0001 OK STATUS
```
RPはputack=0、model=RP2350、fw=Rev8.0a、btname=0、btsetup=0、getack=0、audio=I2S、dac=PCM5102A、heap_scope=RP_HEAP。CPUは実行時通知。ESP BTSETUPはp/m/d=0、bthistory=1、putack=0。Managerは複数STATUS行を集約、protocol=8と必須model/fw/mode/p/m/dを検証する。接続時に本体状態を取得し、過去のPC側音量を自動送信しない。

## コマンド対応表
| コマンド | RP2350 | ESP32 | 備考 |
|---|---|---|---|
| STATUS / TRACK? | ○ | ○ | STATUS複数行 / TRACK＋OK |
| PLAYINFO ON [ms] / OFF | ○ | ○ | P通知制御、既定200ms、100～5000ms |
| SELECT <name> | ○ | ○ | 選曲と再生 |
| M V/R/P/X/M/T/S/C/E | ○ | ○ | 操作電文、下記参照 |
| LIST / DELETE / PUT | ○ | ○ | ファイル管理、停止時 |
| PUTACK | × | ○ | 1024 bytesごとACK |
| GD3LIST / GD3GET <name> | ○ | ○ | 停止時、GD3 JSON |
| DEBUG ON/OFF/1/5/10/RESET/? / DIAGCAP | ○ | ○ | 診断制御 |
| MEMINFO / FSINFO | ○ | ○ | 形式・条件は機種別 |
| BTSETUP / BTNAME? / BTNAME | × | ○ | ESP設定モードへの移行等 |
| STARTDIAG / LOOPINFO / VGZINFO / BTDIAG / OLEDINFO / FORMAT | × | ○ | 機種固有。FORMATは未マウント復旧時のみ |
旧INFO/PLAY/STOP/REPEAT/MUTE?等をRev.8 Managerの操作仕様として使わない。GETACK未実装。

## P：状態通知
```
P 0001 0000000F 1 07 00003124 00000002 80 2 00000 00000 00 00000000000000000000000000000000000000000000000000000000000000000000
```
基本128B（LF込み）、5Hzで640B/s。例は架空。固定位置の項目：
| 項目 | 形式 | 意味 |
|---|---|---|
| pseq / gen | HEX4 / HEX8 | 通番・曲世代、gen=0は選択なし |
| state | DEC1 | 0停止、1再生、2フェード、3切替、4エラー（機種ごとの通知状態に差あり） |
| flags | HEX2 | bit0選択、bit1 FMリズム、bit2ピーク有効、bit3本体メーター |
| ms / loops | HEX8 / HEX8 | 演奏フレーム換算ms、VGM曲内ループ回数。時間精度・全遷移は回帰対象 |
| volume / repeat | DEC2 / DEC1 | 00～99、0 OFF/1 ONE/2 ALL |
| mute / effective | HEX5 / HEX5 | 通常・実効ミュートマスク |
| solo | DEC2 | 00なし、01～17 |
| peaks | HEX68 | 17ch×4桁、FM9→PSG3→SCC5 |
ピーク有効フラグがない場合は値を無効扱い。リズム時FM7–9はBD、HH/SD、TOM/CYMの組ピーク。RPはM Eで本体表示のみ停止しPCピーク計測維持。ESPは現状meters設定がPCピーク有効にも影響する（分離は未完）。P/Dは入力・転送を優先し、古い通知を無制限に蓄積しない。

## TRACK / GD3PLAY
`TRACK <gen HEX8> <name> <size decimal>`、未選択は `TRACK 00000000 - 0`。TRACK?の応答はタグ付き。選曲・再開始・解除の通知とPの世代を関連付ける。GD3PLAYは `GD3PLAY <gen HEX8> <JSON>`。開始準備段階で送信される場合があるため、Managerは一致する世代にのみ適用。曲内ループと曲末再選曲を区別。再接続・失敗・自動選曲・通知取り逃しは実機回帰対象。

## M：操作
| 電文 | 意味 |
|---|---|
| M V65 | PCM音量絶対値、00～99 |
| M R2 | リピートOFF/ONE/ALL = 0/1/2 |
| M P / M X | 選択曲の再生・再開 / 停止 |
| M M00001 | 通常ミュート絶対値（SOLO解除） |
| M T001FF | マスクトグル（非ゼロ） |
| M S03 | SOLO絶対指定、00解除 |
| M C | ミュート・SOLO全解除 |
| M E0 / M E1 | メーター無効/有効 |
操作はOK M等またはERR、Pで確定状態を同期。パート操作は再生中に限る。FM=001FF、PSG=00E00、SCC=1F000、全CH=1FFFF。SOLO解除で通常マスクを復元。M TやM Pは自動再送しない。RPの停止・選曲フェード完了時は元の要求IDを維持する。音量・保存の実装：ESP NVS msonix08/volume（初期99）、RP LittleFS /.msonix-volume（初期80）。変更時に曲開始の安全区間で保存、STOPでは保存しない。RPは別曲開始時のみ、ESPの現行requestTrackは停止状態からのop=1で保存するため同曲再開始等も含み得る。厳密な保存条件の統一は検証課題。機器別音量は未実装。

## D：診断
DEBUG ON/OFF、DEBUG 1/5/10（秒、既定5）、DEBUG RESET、DEBUG?、DIAGCAP。通常OFF。ep=診断世代、n=区間番号、g=曲世代（10進）。同じep/n/gを組にする。未完了区間は曲切替・停止等で破棄される場合がある。未取得はNAまたは未通知。CAP key 1=取得可、0=未実装、NA=対象外。Managerは未取得を0にしない。
| グループ | 共通/ESP32 | RP2350 |
|---|---|---|
| A | dt_ms frames blocks sum_us max_us miss、ESP peak_pre_fade/clip_pre_fade | 同共通項目、peak/clip |
| B | under under_total missing_frames buf_cfg buf_now buf_min | under under_total partial buf_cfg、missing_frames/buf_now=NA |
| M | heap_free heap_largest heap_min | heap_free heap_total heap_min、heap_largest=NA |
| T | 未実装 | wall_ms |
| X | bt_conn alloc_fail_boot send_timeout_boot | 対象外 |
Aは256フレーム生成を計測し出力待ちを除く。RPはピーク公開まで。ESP/RPで計測境界は完全一致しない。ESP peak/clipはフェード前の値、RPは音量・フェード後の16bit飽和前。missは生成期限超過（音切れ回数ではない）。underはESP A2DP不足検出/RP I2S.getUnderflowイベントであり等価性未確認。buf_cfgは設定容量（ESP16384/RP65536 bytes）、ESP buf_minはコールバック観測値、RP実効残量未取得。heap_scopeが異なるため単純比較に注意。_bootは起動以降累積。T wall_msは演奏時間とは別。
平均64換算=Σsum_us/Σblocks×64/frames、平均負荷=Σsum_us/Σblocks÷(frames/rate×10^6)×100。blocks=0は演算集計から除外。最大負荷はmax_usを同期限で除算。64換算最大は実64フレームの最大ではない。診断GUI・RAW/CSV/JSON手動出力は実装済み、自動ベンチマーク制御は未実装。

## ファイル転送・GD3
停止後に `PUT <name> <size decimal> <crc32 HEX8>`、ESPは `PUTACK` を選択可。18～4000000 bytes、VGM/VGZ、各safeName制約。READY（PUTACKはREADY ACK 1024）を確認してからバイナリを送る。ACKは累計bytes、最終はOK SAVED。30秒タイムアウト、CRC検証、/upload.tmp。転送途中の不確定エラーはバイナリ隔離・再起動で復帰。Manager8.0bではREADY前の明確な拒否（SPACE等）と転送途中の異常を区別する。RPはACKなしUSB CDC PUTを維持し、LittleFS.rename置換の実機確認を残す。
GD3は全11項目、v1.00 UTF-16LEからUTF-8 JSONへ変換、タグ本体上限8192B。`GD3 {"file":"TEST.vgz","status":"ok",...}`（例）、status=ok/none/error。GD3LIST/GD3GETは停止中。RP再生中GD3LISTはERR GD3LIST PLAYING、ESPはBUSY。キャッシュは `/.曲ファイル名.vgz.gd3` 等のJSON。転送OK SAVED後に生成、削除・上書き時に無効化。RP生成制限64KiB、ESPは `sizeof(GzipState)+8192+32768` の空きFlashを要求。空き不足でキャッシュ生成不可の場合はタグが表示されない可能性あり。LOV_MAINの実機GD3表示未解決。ManagerはMGS情報をGD3に付加してVGM全体をgzip圧縮する。

## ESP Bluetooth
PLAYER停止→BTSETUP→再起動・再接続、BTSETUPでは音源/A2DPを起動しない。BTSCAN、BTSCANSTOP、BTSTATUS、BTLIST、BTSAVE MAC、BTHISTORY、BTREMOVE MAC、BTFORGET、BTSELECT MAC、BTNAME?、BTNAME、BTEXIT。検索・履歴各最大16。履歴はMACで識別し、実際のA2DP接続は機器名指定。BTSELECTは名前を保存、BTEXITでPLAYER再起動。実接続MACの確定方法は未確認。RPは非対応。機器別音量に向けた識別方法はBACKLOG参照。

## 確認範囲
両FWのソース、rev8_wire.h、Manager rev8_protocol.py/diagnostics.py、各READMEを照合した現行要約。ESP8.0d・RP8.0aから診断受信実績あり。全コマンド・全遷移の実機回帰試験は未完了。詳細設計案は変更していない。
