MSoniX ESP32 BT-Lite07H / 2026-11-29
スタンドアロン操作・OLED 第一版（実験版、未実機確認）

基準: BT-Lite07F ZIP（GRA3-ST8再生、PUTACK 82865 bytes上書き、GD3PLAY、
転送後の再生、BTDIAG alloc_fail=0のユーザー実機報告あり）。
07GのSCC最高精度モードは不採用。07FのHQ4に戻している。
画面・操作の参考: MSoniX_RP2350_Rev7_1.zip のRP2350_VGM_B_SH1106.ino。

必要ライブラリ: 従来のESP32-A2DP、追加でU8g2 (Arduino IDEライブラリマネージャ)。
ボード: ESP32 Dev Module (初代ESP32 Classic BT)、240MHz、Flash 4MB、
Partition Scheme=Huge APP (3MB No OTA/1MB SPIFFS)、全Flash消去無効。

配線: SH1106 128x64 I2C 0x3C / 3.3V / GND
  SDA=GPIO21 SCL=GPIO22 (400kHz)
  ENC_A=GPIO32 ENC_B=GPIO33 ENC_SW=GPIO25 BACK=GPIO26 CONFIRM=GPIO27
  操作入力はINPUT_PULLUP、COM/スイッチ反対側はGND、LOW押下。
  UNDER LED GPIO5は従来通り。

操作:
- エンコーダー押下: 選曲一覧を開く/閉じる。回転: 循環選曲。
- CONFIRM: 選曲・再生、PLAY画面で曲頭から再演奏。
- BACK: 停止・READY。READYからCONFIRMは前曲があれば再生、なければ選曲。
- 音量制御と1秒フェードは移植しない。ESP32の従来停止・選曲方式を維持。
- READY/SELECT MUSIC/PLAY/LOADING/UPLOADING、17chバーと1秒ピークホールド、
  曲名（ASCIIファイル名）、経過時間、VGMループ記号、Flash使用率。
- 選曲は大文字小文字を区別しない順序（同名の大小文字差はstrcmpで決定）、
  4曲ごとのページ・循環。RP2350の全曲名配列は移植せず、境界でFSを走査する。
  hidden/不正名/temp.vgmは一覧から除外。GD3日本語OLED表示は未実装。

メモリ/負荷対策:
- U8g2 1ページ方式 (表示バッファ128B、全画面1024Bは使用しない)。
- 4曲x56Bの曲名領域、17Bピーク領域等。Wire/U8g2の管理領域は別途必要。
- 新規タスクなし。GPIO・OLED・選曲FS操作は既存loopタスクのみ。
- ピークは既存の1/4間引き済み計測結果をブロック単位で再利用。
  PLAYINFO送信の集計とは独立。mによる計測停止は両方に反映。
- PLAY画面は約100ms周期で開始し1ページずつ送信。UART優先。
  静止画面は変化時のみ描画。LOADING/UPLOADINGは一括描画し、UPLOADINGはREADY送信前。
  バイナリ転送中はOLED更新とボタン操作を行わない。
- OLED未検出時はWire.endで解放しManager専用動作（小さな静的領域は残る）。
  BTSETUPモードではOLED初期化・操作を行わない。
- 起動時MEM BEFORE_OLEDとBEFORE_A2DPでOLED初期化前後を比較可能。

維持: UART RX 2048、PCM 16384、44.1kHz、HQ4、展開器、ループ復元、
PUTACK共用バッファ、GD3形式、BT設定モード、通信コマンド。新規通信コマンドなし。
本体選曲も既存selectTrack()を使用するためGD3PLAYを送信するが、
ローカル操作ではコマンド応答と誤認されるOK SELECT/STOPを送信しない。
Managerの本体操作との曲名同期は別途検証（完全な同期は未保証）。

検証: 元07FとRP2350 Rev7.1を展開し静的確認。player_ui.hのホスト用スタブ
コンパイルと8曲/大小文字/1曲/0曲の前後循環選択テスト成功。
実際のArduino/ESP32/U8g2でのコンパイル、実機、正確なRAM差、CPU負荷は未確認。
表示中のI2C/FS操作が再生・シリアル・エンコーダ取りこぼしに影響する可能性あり。
試験順: 起動・READY表示→一覧/ボタン→単体再生→Manager接続→GRA3-ST8再生、
MEMINFO/BTDIAG/DEBUG、GD3/PUTACK、選曲中の再生、ループ境界、長時間、OLEDなし起動。
再生異常・alloc_fail増加があれば07Fへ復帰する。
