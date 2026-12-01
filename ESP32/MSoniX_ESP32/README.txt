Phase 2.3c / ESP32 Dev Module / Huge APP / Arduino ESP32 3.3.4
Manager Rev6.4 unchanged. Standard VGZ, uzlib bundled.
PCM ring 8KiB mono, A2DP 44.1kHz 16-bit dual mono stereo; pcm_bytes stereo equivalent, buffer metrics physical bytes.
BTDIAG media state and cumulative allocation failures.
Track switching and OPLL table reuse unchanged from 2.3a.
Arduino build and hardware not tested.

DEBUG ON/OFF; default interval 5 seconds. DEBUG 1 / DEBUG 5 / DEBUG 10 changes interval. BTDIAG queries cumulative failures even with DEBUG OFF. Periodic output uses fixed buffer and UART capacity checks; command replies remain synchronous. Counters are per reporting interval.

Phase 2.4: STATUS に putack=1024 を追加。PUTACK は1024バイト単位で受信し、LittleFS書き込み後に累積バイト数 ACK を返す。最終ブロックは CRC・サイズ・形式確認と保存後に OK SAVED。旧PUTも維持。Manager Rev6.5推奨。音源・VGZ・A2DP処理は変更なし。実機ビルド・転送は未検証。

Phase 2.5b: Phase2.4 baseline. VGZ embedded loop only: reuse existing open file and decoder, validate gzip end, rewind to loop offset without resetting sound or PCM. No extra decoder or diagnostics. Long rewind may exceed PCM buffer. Arduino build/hardware untested.


BT-Lite01A / Phase2.5b baseline
BLE release API: esp_bt_controller_mem_release
MEMINFO: manual heap snapshot. Compare after connection and during same track.
No playback changes. Arduino compile and hardware test pending.

BT-Lite02A: BT-Lite01A baseline; only OPLL sinc table moved to const flash for 3579545 Hz / 44100 Hz. Other rates retain original dynamic generation. Expected heap saving 8224 bytes plus allocator overhead. Host-generated coefficients; target equality and timing require hardware verification. Original license retained.

BT-Lite02B: precompute full/half sine, TLL, RKS and default patches from 02A original initialization. Runtime patch copies remain writable. Expected static RAM saving 11176 bytes (plus unused initialization data if retained). Generator requires 02A source. No changes to playback or BT.
