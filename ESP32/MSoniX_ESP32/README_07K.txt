MSoniX ESP32 BT-Lite07K / 2026-11-30
OLED一括転送・50ms更新実験版（07I起点。未検証07Jは起点にしない）

実機確認済み07I: GRA3-ST8再生中 free=30048 largest=20468 min=2556、alloc_fail=0。
OLEDINFO draw_us=1864 frame_ms=333 row_max_us=91159。FZ03ではframe_ms=215。
停止/GD3LIST後1019msという値も報告。停止時は最後の完了フレーム値を保持するため、
その値だけでは停止時のI2C速度は確定できない。

変更: 通常画面の8回updateDisplayAreaを1回sendBufferへ変更。
RP2350 Rev7.1の描画方式を参照。ただしESP32では既存loopタスクのまま。
UI_FRAME_MS=50: 再生画面の開始間隔の目標（最大20fps目安）。静止画面は変化時のみ。
レベル減衰は実際の開始間隔に応じて100msあたり3段/2段、ピークホールド設定1秒。
新規タスクなし、フルバッファ1024Bのまま、音源・PCM・BT・GD3・PLAYINFO・転送・GPIO維持。
描画中はloopがシリアル受信とエンコーダーをポーリングできないため、操作取りこぼしや
応答遅延の可能性がある。UART受信バッファ2048B、転送開始READY前のBUSY表示は従来通り。
高速化を保証しない。異常時は07Iへ復帰。GETACKは対象外。

OLEDINFO（手動のみ）: enabled,frames,draw_us,frame_ms,send_us,send_max_us,period_ms,age_ms。
frames: 通常完了フレーム数（BUSY同期画面除外）。draw_us: 最終通常RAM描画時間。
frame_ms: 通常フレーム処理全体の経過ms。send_us: 最後のsendBuffer関数経過us。
send_max_us: 起動後の通常sendBuffer最大経過us。旧row_max_usは廃止（測定単位が異なる）。
period_ms: 直近通常フレームの開始間隔（初回0、静止区間をまたぐと大きくなる）。
age_ms: 最終通常フレーム完了からの経過ms（初回完了前0）。
send_usは純粋なバス時間ではなく他タスクの割込みも含む。

試験: GRA3-ST8/SHで音質・ループ・UNDER・alloc_fail、PLAYINFOとOLEDの動き、
OLEDINFOを複数回、選曲・ボタン、楽曲転送、OLEDなし起動。
07Iと同じ条件で比較する。追加RAMは診断値等の小規模な差のみ（正確な値はビルドで確認）。
ESP32向けコンパイルと実機動作は未確認。
ホストC++模擬試験: 50ms更新間隔、静止画面、減衰、低速転送時の追従、受信中抑止を確認。
実際のI2C・FreeRTOS・音声出力の試験ではない。
