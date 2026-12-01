BT-Lite05B / 05A baseline
コマンド応答完了後100msはPLAYINFOを抑止。受信中・転送中の既存抑止を維持。転送完了・中断にも適用。同期コマンド処理中は従来から通知処理に入らない。
通知形式・既定周期100ms・音源・BT・PCM・開始待機・ビルド設定は変更なし。
検証: PLAYINFO ON 100 の後 LIST, STATUS, SELECT, MEMINFO, PLAYINFO OFF。応答完了と通知再開、UNDERを確認。旧Managerの通知振り分けは未改修。タイムアウト解消は未確認。Arduinoコンパイル・実機未検証。
