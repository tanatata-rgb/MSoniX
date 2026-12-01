BT-Lite05A / 04D baseline
DEBUGとは独立したPLAYINFOテレメトリ。初期OFF。PLAYINFO ON (100ms)、PLAYINFO ON 500 (100～5000ms)、PLAYINFO OFF。
STATUS capability: playinfo=1
形式: PLAYINFO <playing:0/1> <rendered_ms> <loop_count> <68桁HEX> LF
HEXは4桁ずつ17chの未正規化絶対ピーク (0～65535)、F1～F6,R1～R3,P1～P3,S1～S5 (既存OPLL出力順)。mでメータ無効時は0。
時刻は生成済みサンプル累積、実際の聴取時刻ではない。ループ復帰回数は0から加算。選曲/停止で集計リセット。
UART空き不足、コマンド受信中、転送中、DEBUG途中出力中は送信を見送る。ピークは次回送信まで保持。
500ms待機、STARTDIAG、UNDER LED、PCM容量、音源・BT処理は維持。Managerの表示対応は次段階。
Arduino CLI設定: 旧READMEのESP32 Dev Module / Huge APPを暫定採用。config.batのCOM4は変更可。build.bat、upload.bat [COM番号]。CLI、ESP32 core 3.3.4、既存A2DPライブラリが必要。IDEがsketch.yamlを反映するかは未確認。
Arduinoコンパイル・実機未検証。
