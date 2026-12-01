MSoniX RP2350 Rev.7.2 (2026/12/01) 実機未確認
基準 Rev.7.1。Manager Rev.6.9a は変更なし。
MEMINFO: Arduino-Pico rp2040.getTotalHeap/getUsedHeap/getFreeHeap、PCM設定、再生状態。
I2S setBuffers(32,512): 理論64KiB。実際の遅延・確保量は要測定。
GD3: ESP32 07Q4 のJSON形式、11項目、UTF-16LE、8192バイト上限。停止中に既存VGZ展開器を再利用。
GD3LIST、GD3PLAY（選曲時）、STATUS gd3=1、隠しキャッシュ、転送・削除時無効化。空き64KiB未満は生成しない。
キャッシュ未生成のフェード選曲では解析時間による曲間の無音・遅延に注意。旧版でファイルを書き換えた場合はキャッシュ削除または再転送。
音源・GPIO・ループ復元・Managerは変更なし。コンパイル、実機未確認。
