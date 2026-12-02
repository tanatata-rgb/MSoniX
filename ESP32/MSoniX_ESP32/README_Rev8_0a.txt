MSoniX ESP32 Rev.8.0a / 2026-12-02
基準: BT-Lite07Q4。Manager Rev.8.0a専用の先行開発版。旧Manager非互換。
スケッチ: MSoniX_ESP32/MSoniX_ESP32.ino（名称維持）。
Arduino IDE設定は従来通り初代ESP32、Huge APP、Arduino Runs On Core 0。
GPIO、音源Cソース、VGZ展開・ループ復元、PCMリング16KiB、A2DPの既存処理を維持。

新規:
- protocol=8、P（128B/200ms）、TRACK、M、要求ID付き応答、固定160B受信、行排他。
- 音量クラス、Q15従来演算、NVS msonix08/volume、初期値99。
  曲切替前に変更がある場合だけ保存。STOP単独では保存しない。
- A2DP出力の起動/接続/送信境界をクラス化。I2S DAC実装・GPIO変更なし。
- DEBUG D A/B/M/X、DIAGCAP、DEBUG?/RESET、1/5/10秒。OFF時は新規集計抑制。
- PUT/PUTACKのID対応。途中中断時の残バイナリは再起動まで隔離。
- BTSETUPのID対応。起動時の自動フォーマットを止め、明示FORMATのみ。

初版の制約:
- DEBUG peak_pre_fade/clip_pre_fadeは既存レンダラのフェード前。共通のフェード後指標は未実装。
- buf_cfgは設定容量、buf_minはprimed後のコールバック観測値。観測なしはNA。
- DEBUGの集計epochは曲切替・STOP・ON/OFF・RESET・周期変更で更新。
- GD3PLAYは安全な曲準備区間で候補gen付き送信。Managerは確定gen一致時だけ採用。
- USB STOPは従来どおり即時停止。本体フェード処理は維持。
- エラーコードの完全統一、出力バックエンドの実機I2S対応、ベンチマーク自動実行は次工程。

検査: 新規ヘッダのホストC++モックテスト、音源C構文検査合格。
ESP32 Arduinoビルド・実機・音質・RAM/性能は未確認。FIX版ではない。
テスト前に原本07Q4と楽曲のバックアップを保管すること。
