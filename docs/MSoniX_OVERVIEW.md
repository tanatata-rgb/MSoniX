# MSoniX 全体構成
初版 2026-11-28 / 更新 2026-12-01 / 文書 Rev.1.2

## 目的
レトロ音源を小型マイコン上で再現し、音質・安定性・操作性・演奏の可視化を重視する独立型音楽再生システム。録音済みPCMではなくVGM/VGZの演奏命令から音を生成する。

## 構成
- RP2350 Rev.7.4（現行実機確認版）：Motion 2350 Pro（開発経緯による）、PCM5102A、SH1106 OLED、ロータリーエンコーダとボタン、LittleFS、USB CDC。単体選曲・再生。I2S DMA、gzipチェックポイント方式。最大128曲の選曲用一覧。
- ESP32 BT-Lite07Q4（7系FIX）：初代ESP32、Bluetooth Classic A2DP音声出力、LittleFS、シリアル制御。PCM StreamBuffer 16384 bytes、Flashを利用したループ復元。RP2350と内部構造を統一しない。
- Manager Rev.6.9a（6系FIX）：Windows / Python 3.13 / Tkinter / pyserial / numpy。PCと本体の楽曲管理、MGSからVGM/VGZへの変換、ループ解析、転送、再生制御、17chメーター、ESP32のBT操作。変換には別途 kss2vgm.exe が必要（-l対応は0.1.4以降）。設定は %APPDATA%/MSoniX/manager.json（APPDATA未設定時はホーム配下）。EXE生成成功はユーザー報告。

## 最新の機能追加（2026-12-01）
- ESP32：BT設定モード、GD3キャッシュ、メモリ最適化、診断、単体選曲・音量・フェード、17CHピークホールド、コメット式進捗、個別・グループミュートとSOLO。07Q4でManagerとのミュート通信を共通化。07N5の10時間連続再生は引き継ぎ報告であり、07Q4の長時間試験とは区別する。
- Manager 6.9a：GD3表示・MGS情報引継ぎ、INFO/PLAYINFOによる状態同期、ミュート/SOLO操作。転送後はLIST、対応機のGD3LIST、再生の順。機器側の確定状態を優先する。
- RP2350 7.2：MEMINFO、PCM倍増、GD3対応。7.3：リズムピーク、ミュート/SOLO、本体操作、コメット進捗、選曲位置保持。7.4：ミュート表示を改善。実機で表示好評、7.3の再生品質も聴感良好。
- 共通UIの採用方針：ミュートCHは■とメーター消灯、操作対象はバー上端までの大きな点滅長方形（目標4Hz）、反転なし、SOLOは実効ミュートで表現。RP2350 7.4で確認済み、ESP32への逆輸入は未実施。
- Managerからのマスター音量制御は不採用。本体音量操作を維持。

## 音源・ハードウェア
OPLL 9ch、PSG 3ch、SCC 5ch。44.1kHz。RP2350のI2Sは16bit、setBuffers(32,512)（理論64KiB、約372ms）。実効バッファ残量は未計測。RP2350 GPIO：BCLK=2、DATA=4、OLED Wire1 SDA=6/SCL=7、ENC A=10/B=11/SW=12、BACK=13、CONFIRM=14。ESP32のUNDER LED定義はGPIO5。GPIO変更は明示承認を要する。

## 開発方針
実機確認済み版を起点とし、音質と安定性を優先。通信仕様は共通化し、STATUSで機能判定。変更は段階的に行い、スケッチ名維持、日本語コメント、完全ZIP、版番号更新、変更理由と影響範囲の明記。ゲワイマシン等は音源部分を流用する別作品の構想であり、本体の仕様変更ではない。

## 根拠
登録候補の3基準ZIP内の .ino、vgm_manager.py、requirements.txt、各版README、および開発チャットの実機報告。ハードの現物確認・再ビルドは本書作成時には行っていない。

更新根拠：RP2350 7.4、ESP32 07Q4、Manager 6.9aのZIP内ソース・READMEと開発チャットの実機報告。RP2350 7.4は現行基準候補（最終FIXの明示承認・総合回帰試験は未完了）。
