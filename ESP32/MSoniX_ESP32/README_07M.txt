MSoniX ESP32 BT-Lite07M / 2026-11-30
OLED高速化・コア分担実験版（07L起点、追加WAITは07K相当に戻す）

【実機報告と目的】
07KではOLED全画面送信に演奏中241.876ms、停止中34.923msを観測。
07Lの転送後500ms追加WAITは曲頭の途切れを改善しなかった。
再生中のLISTで途切れを再現。Manager側の一覧取得→再生への順序変更で
転送直後の途切れが解消したとのユーザー報告あり（Manager版番号未確認）。
LIST内部の競合原因は未特定で、再生中LIST自体の対策は別課題。

【変更内容】
・07LのPOST_UPLOAD_SETTLE_MSと関連変数・処理を削除。
  07Kと同じ転送→GD3→選曲処理に戻す。従来のMSONIX_START_SETTLE_MS=500は維持。
・Arduinoコアのボード設定LoopCore=0をconfig.batとsketch.yamlに指定。
  既存のsetup/loopタスクをCore0で実行し、renderTaskは従来通りCore1・優先度2。
  新規タスク・スタック・バッファは追加しない。Events Run Onは変更しない。
  BTコントローラ/スタックの配置は変更しない。添付A2DP 1.8.12のイベントタスクは
  既定Core1であり、BT関連処理がすべてCore0にあるわけではない。
・起動時COREMAP loop=<実測core> render_target=1を表示。設定違いならWARNを出す。
・版番号をPLAYER/BTSETUPとも07Mへ更新。
・OLED一括転送、50ms目標、ピークホールド、GPIO、音源、PCM、GD3、PLAYINFO、
  PUTACK、既存同期処理は変更しない。LISTそのものも変更しない。

【Arduino IDEで必ず確認】
ESP32 Dev Module / CPU 240MHz / Flash 4MB / Huge APP / 全Flash消去 Disabled。
Tools > Arduino Runs On > Core 0 を選択してコンパイル・書き込み。
Events Run Onは従来設定を維持（通常Core 1）。スケッチを開くだけでは
IDEのメニュー設定が反映されないことがある。起動ログCOREMAP loop=0を確認。
Arduino CLI用の既存build.bat/upload.batはconfig.batのLoopCore=0を使用する。
Arduino-ESP32 3.3.4のboards.txt/main.cppで設定名とloopTaskの配置を確認済み。

【実機試験】
1. 起動、BT接続、COREMAP、STATUS、MEMINFO、BTDIAG、OLEDINFO。
2. GR3-ST1で再生し、OLEDINFOを複数回取得してperiod_ms/send_usを07Kと比較。
3. GRA3-ST8で音質、メーター、操作入力、DEBUG 5 / DEBUG ON / BTDIAGを確認。
   UNDER/dUNDER/dMissing、alloc_fail、send_timeouts、シリアル応答を確認。
4. Manager改修版でPUTACK転送、自動再生、STARTDIAG、GD3、曲切替とループを確認。
5. BTSETUPの検索/接続先設定/復帰を確認。PCなしで本体操作も確認。

【注意】
コア移動でUART/I2C初期化やファイル処理の実行コアも変わる。
BT処理との競合、コア間同期、メモリ配置や処理タイミングの変化による退行は未検証。
OLED高速化や再生安定性の改善は保証しない。LIST再生中の問題は未対策。
異常時は07Kまたは実機確認済み07Iへ戻し、Arduino Runs OnもCore 1に戻す。
07MのCore1設定での比較試験も可能（WARNは試験条件の識別用）。
ZIP検査・ソース差分確認のみ。ESP32向けコンパイルと実機試験は未実施。
