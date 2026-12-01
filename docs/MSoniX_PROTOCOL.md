# MSoniX 共通通信仕様（現行実装）
初版 2026-11-28 / 更新 2026-12-01 / Rev.1.2
対象：RP2350 Rev.7.4、ESP32 BT-Lite07Q4、Manager Rev.6.9a。

## 基本
Serial.begin(115200)、改行区切りテキストコマンド。転送時はバイナリ。OK/ERR応答を確認する。ManagerはSTATUSを読み、機能フラグで分岐する。未通知の機能を使用しない。

## STATUS
```
STATUS playing=0 putack=0 model=RP2350 fw=Rev7.4 gd3=1 partmute=1 playinfo=1 btmanage=0 getack=0
STATUS playing=0 putack=1024 model=ESP32 fw=BT-Lite07Q4 gd3=1 partmute=1 playinfo=1 btname=1 btsetup=1 mode=PLAYER
OK STATUS
```
playingは動的に変化する。ESP32 PLAYERはgetack/bthistoryを通知しない。07Bはgd3を通知しない。BTSETUPではbthistory=1を通知し、gd3は通知しない。旧btmanageは通知しない。Managerは初期DTR/RTSをFalseにし、STATUSが3回失敗した場合のみDTR=Trueで再試行する。

## コマンド対応表
| コマンド | RP2350 | ESP32 | 応答・注意 |
|---|---|---|---|
| STATUS | ○ | ○ | STATUS行 + OK STATUS |
| INFO | ○ | ○ | INFO source=… size=… active=… fs=…（OK INFOなし） |
| LIST | ○ | ○ | FILE行、OK LIST（FS情報あり） |
| SELECT <name> | ○ | ○ | OK SELECT PLAY、選曲と再生 |
| PLAY | ○ | ○ | OK PLAY、選択曲の再生 |
| STOP | ○ | ○ | OK STOP、RPはフェード後の応答あり |
| DELETE <name> | ○ | ○ | OK DELETE |
| REPEAT ONE/ALL/OFF | ○ | ○ | OK REPEAT |
| PUT <name> <size> <crc> | ○ | ○ | READY → binary → OK SAVED |
| PUTACK <name> <size> <crc> | × | ○ | READY ACK 1024、途中ACK、OK SAVED |
| LOAD <size> <crc> | ○ | × | /track.vgmへの旧方式 |
| GETACK | × | × | Managerに条件付き処理あり、両基準FW非対応 |
| DEBUG ON/OFF | ○ | ○ | OK DEBUG ON/OFF |
| DEBUG 1/5/10 | ○ | ○ | OK DEBUG PERIOD、秒指定 |
| PLAYINFO ON [ms]/OFF | ○ | ○ | OK PLAYINFO ON/OFF |
| STARTDIAG/LOOPINFO/VGZINFO/FSINFO/BTDIAG | × | ○ | ESP固有診断 |
| FORMAT | × | ○ | ESPでは未マウント時のみ復旧用 |
| MEMINFO | ○ | ○ | 機種別診断形式 |
| MUTE? / MUTE TOGGLE / SOLO / MUTE CLEAR | ○ | ○ | MUTESTATE + OK MUTE |
| GD3LIST | ○ | ○ | 停止中のみ、GD3行 + OK GD3LIST |
| M/m | × | ○ | ESPメーター切替 |

## 転送
再生停止後に実行。sizeは18〜4000000 bytes、crcはCRC32の16進表記。空き容量・名前を検証し /upload.tmp に受信、CRC確認後保存する。PUTACKでは1024 bytesごとに受信累計の ACK <bytes> を返す（最終ブロックはOK SAVED）。通常PUTは途中ACKなし。ESP32受信タイムアウト30秒。名前の許容文字は各FWのsafeName実装を参照。

## PLAYINFO
```
PLAYINFO <playing> <elapsed_ms> <loops> <68桁の16進文字列>
```
17ch×4桁（各0〜65535）、FM9→PSG3→SCC5。playingは0/1。周期100〜5000ms、ONの省略値200ms。Managerは対応機でON 200を送る。DEBUGとは独立。曲名は含まれないため本体操作・自動選曲時の曲名同期はManagerのINFO定期照会で補う。RP2350は送信可能容量を確認し不足時にスキップする。

## ESP32 Bluetooth操作（07Q4、07B由来）
PLAYERでSTOP → BTSETUP → OK BTSETUP REBOOT → 再接続。MODE? は MODE PLAYER/BTSETUP + OK MODE。
設定モードではBTSCAN、BTSCANSTOP、BTSTATUS、BTLIST（BTDEV MAC RSSI 名前）、BTSAVE MAC、BTHISTORY（BTHIST MAC 名前）、BTREMOVE MAC、BTFORGET、BTSELECT MAC、BTNAME?、BTNAME 名前を使用。検索・履歴は各最大16件。検索中の保存・選択は禁止。BTSELECTは名前をNVSに保存し、BTEXIT → OK BTEXIT REBOOTでPLAYERへ戻る。履歴削除は起動先を変更しない。PLAYERのBTNAME 名前は即再起動。再生接続は名前指定であり、MACは履歴識別用。設定モードはA2DP未起動。旧06系のBTCONNECT/BTDISCONNECT方式とは異なる。

## GD3（両機種対応）
STATUSのgd3=1で機能判定する。LISTは従来通り。
```
GD3LIST
GD3 {"file":"TEST.vgz","status":"ok","title":"Test","title_jp":"テスト","game":"","game_jp":"","system":"","system_jp":"","author":"","author_jp":"","date":"","creator":"","notes":""}
GD3 {"file":"SH.vgz","status":"none"}
OK GD3LIST
```
例は架空。各曲1行、UTF-8 JSON、LF終端。statusはok/none/error。none/errorはfile,statusのみ。GD3 v1.00全11項目、UTF-16LEサロゲートペア対応、タグ本体上限8192 bytes。再生中はERR GD3LIST PLAYING、FS未マウントはERR FS、一覧オープン失敗はERR GD3LIST OPEN。
SELECT/PLAY/REPEAT ALLの曲切替準備時に同じJSONをGD3PLAY接頭辞で自動通知する。SELECT/PLAY成功応答より先に通知するため、Managerは成功応答で再生を確定する。曲内ループ・REPEAT ONE自動再開では再送しない（実機未確認）。
キャッシュは /.曲ファイル名.vgz.gd3（VGMも同様）、JSON本体のみ。LIST・選曲対象外。転送成功後OK SAVEDを先に返し、その後生成するため次のコマンド処理が遅れる場合がある。上書き・削除前に無効化し、失敗時はERR CACHE INVALIDATE / ERR DELETE CACHE。未生成曲は必要時に解析し、タグなしも保存、失敗は次回再試行。空き容量の生成制限は機種別（RP2350は64KiB、ESP32は旧07D記録で約78KB。現行ESP32の閾値は再確認対象）。旧版で上書きした場合は整合性を保証しないため現行版で再転送する。
Manager側はGD3付きVGM全体をgzip圧縮して従来のPUT/PUTACKで転送する方針。GD3専用転送は不要。接続時のGD3LISTは停止中に行う。両機種のManager音量制御は採用見送り。

## パートミュート・SOLO
STATUS partmute=1で有効化。17bitマスク、bit0–8 FM、9–11 PSG、12–16 SCC。
```
MUTE?
MUTE TOGGLE 00001
SOLO 1
MUTE CLEAR
MUTESTATE 00000 00000 0
OK MUTE
```
MUTESTATEは通常マスク、実効マスク（各5桁hex）、SOLO番号（0なし、1–17）。グループは001FF / 00E00 / 1F000、全CHは1FFFF。SOLO解除で以前のマスクを復元。変更操作は再生中のみ。Managerは約1.5秒周期でMUTE?を照会し、左クリック個別、右クリックSOLO、音源名でグループ、全解除を提供。
PLAYINFOの長さは不変。リズム時のFM7–9はBD、HH/SD、TOM/CYMのピーク（組の最大値）。RP2350は4サンプルに1回計測。リズム状態そのものを示す追加フィールドはないため、ManagerのR表示判定は別途確認する。

## RP2350 MEMINFO
```
MEMINFO heap_total=393832 heap_used=83320 heap_free=310512 pcm_buffers=32 pcm_words=512 pcm_bytes=65536 playing=1
OK MEMINFO
```
7.3実機例。要求時のみ計測。PCM容量は設定上の理論値、最大連続空き領域・実効充填率は未取得。

## 注意
旧07Dの検証履歴はVERSIONSに保存。現行RP2350ではGD3表示、ミュート機能、MEMINFOの実機報告あり。GD3通知の全遷移、キャッシュ整合性、再接続、リズム表示は個別回帰試験を残す。転送サイズ上限4000000 bytesは現行両ソースのPUT条件。既存曲のINFO sizeがこれを超える場合もあり、上限変更は今回行わない。
