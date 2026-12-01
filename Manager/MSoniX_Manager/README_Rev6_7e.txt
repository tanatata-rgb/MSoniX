MSoniX Manager Rev.6.7e
6.7dベース。ESP32 BT-Lite05Bは変更不要。
シリアル受信をreadlineからin_waitingに基づく一括readに変更。
分割行を保持し、PLAYINFOはバッチ内最新の正常値のみ公開。
応答キューにはPLAYINFOを入れない。モニターログは最大256行の別バッファで一括描画。
DEBUG時間通知も最新値のみ。メーターの色が変わった項目だけ更新。
設定→通信診断: RX=通知数 BAD=不正通知 BATCH_SKIP=バッチ内省略数 DRAW=新規サンプル描画数 AGE_MS=PC解析から描画までの時間 RESPONSE_Q=応答待ち行 GUI_Q=制御イベント数 LOG_DROP=モニター省略数。
AGE_MSはマイコン送出からの遅延ではない。診断値は概算・累積値（セッションとGUIで集計範囲が異なる）。
送出100ms・描画50ms・外観維持。Windows実機未検証。
