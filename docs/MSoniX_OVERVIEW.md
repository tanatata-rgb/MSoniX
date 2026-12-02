# MSoniX 全体構成

> Rev.8の登録対象はRP2350 Rev.8.0a、ESP32 Rev.8.0d、Manager Rev.8.0bの開発スナップショットです。現行実装と確認範囲は MSoniX_PROTOCOL.md / MSoniX_VERSIONS.md を参照してください。
初版 2026-11-28 / 更新 2026-12-02 / 文書 Rev.1.3

## 目的
レトロ音源を小型マイコン上で再現し、音質・安定性・操作性・演奏の可視化を重視する独立型音楽再生システム。録音済みPCMではなくVGM/VGZの演奏命令から音を生成する。作曲環境と再生環境を分離し、現役の音楽制作者の楽曲にも対応する。

## 現在の開発基準
| 対象 | 最新開発版 | 実機確認状況 | 復帰用基準 |
|---|---|---|---|
| ESP32 | Rev.8.0d | SCSQ聴感・定量確認済み、FIX候補 | BT-Lite07Q4（7系FIX）、Rev.8.0b |
| RP2350 | Rev.8.0a | SCSQ連続再生・診断ログ確認済み、聴感と全操作の明示評価待ち | Rev.7.4（実機確認版）、Rev.7.5（中間試験版） |
| Manager | Rev.8.0b | 最新配布版。Rev.8.0aはESP実機ログで確認済み。8.0b固有の実機回帰は別途確認 | Rev.6.9a（6系FIX） |

3対象ともRev.8世代に揃った。Rev.8の正式FIX宣言はまだ行わない。旧世代との通信互換は維持しない。復帰時は対応するManagerもセットで戻す。

## 構成と役割
- RP2350：Motion 2350 Pro（開発経緯による）、PCM5102A、SH1106 OLED、ロータリーエンコーダとボタン、LittleFS、USB CDC。単体選曲・再生、I2S DMA、minizによるVGZ展開、RAM上のループスナップショット。選曲一覧最大128曲。Core1 OLED描画。
- ESP32：初代ESP32、Bluetooth Classic A2DP音声出力、LittleFS、シリアル制御。PCM StreamBuffer 16384 bytes、uzlib系VGZ展開、Flashを利用したループ復元。設定専用BTSETUPモードを分離。RP2350と内部構造を統一しない。
- Manager：Windows / Python 3.13 / Tkinter / pyserial / numpy。PCと本体の楽曲管理、MGS→VGM/VGZ変換、ループ解析、転送、GD3、17chメーター、ミュート/SOLO、音量・リピート操作、ESP32のBT操作。外部kss2vgm.exeが必要（-l対応は0.1.4以降）。設定は %APPDATA%/MSoniX/manager.json（APPDATA未設定時はホーム配下）。旧版EXE生成成功報告あり、8系EXEは未確認。

## Rev.8で成立したもの
- 共通通信：STATUS protocol=8、要求ID、P（状態・ピーク）、M（操作）、D（診断）、TRACK/GD3PLAYの曲世代管理。Managerから両機種を扱う。詳細はPROTOCOL参照。
- 音量：PCM 0～99、RAM正本、Flash保存値の起動復元、曲開始・切替の安全区間に変更時保存。STOP時は保存しない。ESP初期99、RP初期80。ESP BluetoothイヤホンのPCM音量調整を実機確認。機器別音量は次期案件。AVRCP音量制御は不採用のまま。
- UI：17CH、■と消灯、操作対象の大きな点滅枠、反転なし、SOLOは実効ミュート。RP7.4のUIをESP8.0cへ逆輸入。両機種の全操作回帰は未完了。
- 診断：Managerのリアルタイム指標、グラフ、RAW/CSV/JSON出力。手動定量ベンチマークに利用済み。自動ベンチマーク開始・停止・過去比較はボタンのみ（未実装）。
- 音源：OPLL 9ch、PSG 3ch、SCC 5ch。SCC-I/SCC+独立5波形対応をESP8.0d、RP7.5経由RP8.0aへ導入。VGM D2のport4/5割当と全160バイト波形初期化を修正。SCC通常互換モードを維持。44.1kHz・16bit、SCC 4倍オーバーサンプリング維持。任意クロック・デュアルSCC・テストレジスタ完全再現は対象外。

## 評価と標準ベンチマーク候補
- GRA3-ST8：ESP8.0bで負荷90.12%、アンダーラン0。ワルキューレの伝説：ESP8系で聴感良好、一晩の連続再生報告あり（詳細ログなし、瞬間欠損までは未評価）。
- SCSQ（harayokiさん提供）：SCC-Iの高頻度波形更新を含む実データ。ESP8.0dで聴感良好、負荷82.19%、RP8.0aで負荷85.42%、約37分の診断記録。両機種で供給不足検出0。詳細はVERSIONS参照。標準ベンチマーク採用候補とし、提供原本の再配布は別途許諾・ライセンス条件を確認する。
- FIXは定量評価と官能評価の両方を重視する。異なる出力経路・計測境界・測定時間の差を明記。未取得を0と扱わない。従来SCC曲の回帰も必須。

## ハードウェアと将来構想
RP2350 GPIO：BCLK=2、DATA=4、OLED Wire1 SDA=6/SCL=7、ENC A=10/B=11/SW=12、BACK=13、CONFIRM=14。I2S setBuffers(32,512) 設定上64KiB（実効充填率未取得）。ESP32 UNDER LED GPIO5。GPIO変更は明示承認を要する。
将来のPCM5122内部デジタル音量、ESP I2S/A2DP排他出力、電子楽器への音源エンジン流用は構想段階。現行出力構成を変更しない。

## 開発方針・根拠
実機確認済み版を起点とし、音質と安定性を優先。通信仕様は共通化し、STATUSで機能判定。段階改修、スケッチ名維持、日本語コメント、完全ZIP、版番号更新、変更理由・影響範囲の明記。各機種チャットと開発本部で情報を共有する。
根拠：ESP8.0d/RP8.0a/Manager8.0bのZIP内ソース・README、旧Rev.1.2文書、80b.csv/json、scsq.csv/json、scsq2350.csv、開発チャットの実機報告。本更新でソースの静的確認とログ再集計を実施。新規ビルド・実機試験は行っていない。
