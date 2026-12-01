MSoniX ESP32 BT-Lite07I / 2026-11-29
07H起点 OLED描画高速化＋作業領域共用化（実験版）

基準07H実機報告: コンパイル・OLED表示・FZ08/SH選曲再生、
MEMINFO free=29092 largest=17396 min=1572、BTDIAG alloc_fail=0。
OLED更新が遅いとの報告あり。全機能の安定確認ではない。

変更1: U8g2 SH1106 full buffer (1024B)に変更。
旧07Hは128B page bufferで1画面の描画を8回繰り返した。
07Iは画面を1回描画し、updateDisplayAreaで1タイル行(128x8px)ずつ送信。
各行間に通常のloop処理（UART、操作、PLAYINFO）を実行する。
画面更新の目標間隔100ms、I2C 400kHz、画面構成と操作は維持。
LOADING/UPLOADINGは従来通り同期表示（sendBuffer）。
フルバッファ化だけでI2C総転送量が減るわけではない。改善量は実測する。
U8g2 API: https://github.com/olikraus/u8g2/wiki/u8g2reference#updatedisplayarea

変更2: VGM読込/PUTACK共用の専用2048B配列を廃止し、既存GzipState.input[2048]に統合。
VGZ再生/展開、非圧縮VGM再生、停止中PUTACKは排他的。
転送前stopTrackがrequestDoneを待ち、receiving中は選曲と描画/操作を抑止。
GD3解析も停止中にstateLock下で同じ領域を利用。
openTrackPathでcacheLen=0、VGZの場合はGzipState全体を再初期化。
closeTrackでloop snapshotを無効化する。辞書、出力、snapshot形式は変更しない。
追加mallocなし。旧PUT経路は変更なし。
RAM差: 専用配列 -2048B、OLEDバッファ +896B、診断変数4x4Bと行番号1B増。
設計上差し引き約1135B削減（アラインメント、リンク配置等は未確認）。

手動診断 OLEDINFO を追加（自動ログは出さない）。
OLEDINFO enabled=1 frames=... draw_us=... frame_ms=... row_max_us=...
OK OLEDINFO
frames: 通常の完了画面数（途中取消・BUSY同期画面は含まない）。
draw_us: 最後に開始した画面のRAM描画時間。frame_ms: 最後に完了した通常画面の開始〜終了時間。
row_max_us: 起動後の通常1タイル行転送時間最大値。
100msは開始間隔目標であり、実際のフレームレートではない。

維持: GPIO、UART RX 2048、PUTACK1024、PCM 16384、44.1kHz、SCC HQ4、
1/4計測、PLAYINFO、GD3、BT、音源、選曲/操作、ページ内表示内容。
GETACK、ファイル寿命整理、Manager同期の変更は別の改修にする。

試験: 07Hと同一楽曲・同一スピーカーでOLEDの速度、選曲と操作、PLAYINFO、
MEMINFO/BTDIAG/OLEDINFO、DEBUGの負荷/UNDER、GRA3-ST8、SHのループ境界。
PUTACKによるVGZ・非圧縮VGM転送、転送直後再生、VGM↔VGZ切替、GD3LIST/PLAY。
OLEDなし起動も確認。異常時は07Hまたは07Fへ戻す。
実機コンパイル/動作、正確なRAM差、描画高速化の効果は未確認。
