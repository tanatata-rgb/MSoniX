MSoniX RP2350 Rev.8.0a / 2026-12-02
起点: RP2350 Rev.7.5（Rev.7.4 + ESP32 Rev.8.0d SCC+移植）。
比較・仕様: ESP32 Rev.8.0d / Manager Rev.8.0b / MSoniX_REV8_PROTOCOL.md。
スケッチ名: RP2350_VGM_B_SH1106。旧Manager 6系とは非互換。

■ Rev.8の共通機能
STATUS protocol=8、要求ID @hhhh、P（17chピーク・曲世代・音量・ミュート）、
TRACK/TRACK?、GD3PLAY gen、GD3GET/GD3LIST、M V/R/P/X/M/T/S/C/E、
DEBUG ON/OFF/1/5/10/RESET/?、DIAGCAP、D A/B/M/T、FSINFO、MEMINFO。
RP固有のフェード完了時に元の要求IDで応答する。STOP後は選択保持、M Pで再開。
曲末でONE/ALL/OFFを適用（RP旧版では設定のみだった）。曲内VGMループは従来通り。
通信出力は64バイトずつ送る。要求を優先し、開始済み行は完結させる。
PUTは従来のUSB CDC ACKなし方式を保持。putack=0、GETACK/BT機能なし。
転送のID維持、CRC検証、30秒タイムアウト、残りバイナリの隔離（再起動で復帰）。
既存ファイルは先に削除せずLittleFS.renameで置換する。実機で置換動作の確認が必要。
同梱vgm_send.pyもRev.8 PUTへ変更。

■ 音量
初期値80、RAM正本、Core1 OLED用コピー。既存Q16ゲインをクラス化。
曲開始時のゲイン初期化と丸めによる収束改善。サンプルレート・ミックス比・フェード長は維持。
設定はLittleFSの隠しファイル /.msonix-volume に変更時のみ保存。
別曲開始時に保存、STOP/同じ曲の再開始では保存しない。
保存失敗時は再生を優先し、次回の別曲開始で再試行（現状はエラー通知なし）。

■ 診断の境界
A: 256フレーム生成＋ピーク公開、I2S出力待ちを除外。DEBUG ON中の再生ブロックのみ。
peak/clipは音量・フェード後の16bit飽和前（ESP8.0dのpeak_pre_fadeとは測定位置が異なる）。
B: I2S.getUnderflow検出イベント、部分書込回数。ESP A2DP不足との等価性は未確認。
I2S設定量buf_cfg=65536は従来の設定値。実効容量・残量・欠損フレーム数は未取得。
M: rp2040のheap free/total、観測min。最大連続空き領域は未取得。
T: wall_msは現曲の開始からの実時間。ロード/切替/復元時間は未実装。
未計測・対象外はCAP 0/NAで通知し、数値0を捏造しない。
DEBUG開始/周期変更/RESETでepoch更新。曲変更・停止時の未完了区間は破棄。
計測中の最後の不完全ブロックは256生成枠（無音末尾を含む）。

■ 維持したもの
音源C/H全6ファイル、scc_vgm.h、miniz.c/hはRev.7.5と同一。
I2S GPIO、DMA設定、44.1kHz/16bit、SCC HQ4、RAM上のVGZチェックポイント、
Core1 OLEDの画面配置と操作GPIOは維持。ESPのFreeRTOS/A2DP/NVSは移植しない。
M Eで本体メーターの表示だけ抑止し、Managerピーク計測は維持。
SCC+はESP32実機確認済みのマッピングを保持。

■ 確認済み（ホストのみ）
GCC/G++のSCC単体試験、通常SCC 100000 PCM比較、SCSQ 5080982 samples/272162 port4 writes PASS。
実際のinoをモックArduino/USB/FS/I2S環境でビルド・実行し、STATUS/M音量/不正引数、
P/D生成、PUT CRC、SELECT、SOLO絶対指定、フェード停止のID維持、STOP後再開を確認。
提供SCSQをgzip圧縮したVGZの全曲を実際のminiz・音源演算・ino経路で処理し、
5080982 framesで正常終了（モックI2S、FS、USB。CPU性能/聴感は未評価）。
Manager Rev.8.0bのPythonパーサで実際のP 1行・D 4行を受理確認。
既存emu2413.cにGCCのreg配列警告あり。今回変更なし。

■ 未確認・試験順
Arduino-Picoの実ターゲットビルド環境なし。コンパイル、実機、USB DTR、LittleFS置換、
音量保存/復元、実機のVGZループ・フェード・繰返し・転送・DEBUG負荷は未検証。
従来のボード/CPU/Flash設定を変更せず、まずManager 8.0bから接続・LIST。
SCSQを転送、聴感確認、CH4/5 SOLO、音量、本体/Manager同期、DEBUG 5秒、CSV/JSON。
次に通常SCC曲、VGZ曲内ループ、停止後の再開、同名転送、電源再投入で音量確認。
問題時はRev.7.5（または実機確認済みRev.7.4）+ Manager6.9aへ戻す。
今回の実装はRev.8系への移行初版でありFIXではない。
