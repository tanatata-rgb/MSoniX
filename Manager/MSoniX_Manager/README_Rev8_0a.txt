MSoniX Manager Rev.8.0a / 2026-12-02
基準: Rev.6.9a。ESP32 Rev.8.0aとの先行統合開発版。旧FWは接続不可。
Python 3.13 / Tkinter / pyserial / numpy。既存変換ツール設定、MGS/VGM/VGZ処理を維持。
実行:
  py -3.13 -m pip install -r requirements.txt
  py -3.13 vgm_manager.py
既存設定: %APPDATA%/MSoniX/manager.json（従来通り）。必要ならバックアップ。

- P/TRACKによる同期、M Vnn/P/X/R/M/T/S/C、要求ID、単一受信スレッド。
- VOLスライダーは本体確定値から初期化。50ms以上間隔、最新値を優先。
- 本体/Manager音量・リピート同期。ファイル一覧/転送/GD3/BT設定を継承。
- 診断 / Benchボタン: 51項目・8グラフ・RAW・CSV・条件JSON。未計測は---、実測0と区別。
- DEBUG ON/OFF、1/5/10秒、RESET、DIAGCAP。診断画面の閉鎖だけではDEBUGを停止しない。
- ベンチマーク開始/停止/比較は未実装プレースホルダー。手動測定・ログ保存は可能。
- 逆転送(GETACK)は未対応。vgm_send.pyの単体CLIは旧FW専用、変換補助関数は従来利用。
- FORMATは明示確認付き、FWが未マウント時だけ受理。
- 転送失敗時は本体再起動後に再接続。

検査: Python 3.13.5で39件のユニットテスト合格。Linux/XvfbでTkinter起動、51項目/8グラフ、模擬P/D表示・音量同期を確認。
Windows実機・ESP32実機通信・転送・Bluetooth・音質・EXE化は未確認。FIX版ではない。
