BT-Lite07B / 2026-11-28
基準: 実機確認済み07A。通常再生のA2DP初期化・音源・PCM・VGZ・GPIOは変更なし。
設定モードはClassic GAPのみ。音源・PCM・FS・render taskを初期化しない。
115200bps LF/CRLF。STATUS mode=PLAYER/BTSETUP, btsetup=1, btname=1。
Manager Rev6.8fは07Aの版番号を固定判定しているため07B対応改修が必要。旧btmanageは通知しない。
PLAYER: STOP → BTSETUP → OK BTSETUP REBOOT → 再接続 STATUS。MODE? は MODE PLAYER/BTSETUP + OK MODE。
BTSETUP: BTSCAN → OK BTSCAN（受付）→ BTSTATUSを500ms程度で確認、scanning=0 stopping=0で終了。BTLIST → BTDEV MAC RSSI 名前 + OK BTLIST。
BTSCANSTOPは停止要求。検索中の保存・選択は禁止。検索上限16、Classic機器全般（音声対応は未判定）。名前不明は -、選択不可。
BTSAVE MAC → OK BTSAVE（登録のみ、最大16、重複更新）。BTHISTORY → BTHIST MAC 名前 + OK BTHISTORY。
BTREMOVE MAC / BTFORGET → OK BTREMOVE / OK BTFORGET（履歴のみ削除、起動先は維持）。
BTSELECT MAC → OK BTSELECT（検索結果または履歴の名前を07Aと同じNVSに保存）。BTNAME 名前 → OK BTNAME（設定モードでは再起動なし）。BTNAME? → BTNAME 名前 + OK BTNAME。
BTEXIT → OK BTEXIT REBOOT → PLAYER。電源再投入でもPLAYERへ戻る。保存済み設定は即時NVSに書くためBTEXITは取消ではない。
PLAYERのBTNAMEは07Aと同じ即再起動。MACは履歴識別用、再生は名前指定。同名機器の識別・接続試験は未対応。
設定モードのBTSTATUS state=0はA2DP未起動を示す。radio=0はGAP初期化失敗。停止通知が来ない場合はBTEXITで復帰。
設定専用検索バッファは動的確保。既存の静的領域と追加の小さな状態変数は両モードに残る。
コンパイル・実機未確認。GAP初期化はArduino ESP32 3.3.4を想定。音量・OLEDは今回対象外。
試験: まずPLAYERでGRA3-ST8、次に設定モードで検索・登録・選択・再起動、再度GRA3-ST8/PARO11/SH。
