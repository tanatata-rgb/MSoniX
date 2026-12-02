ホスト単体試験用モック（Arduino ESP32ターゲットビルドではない）。
LinuxでZIP展開後:
  g++ -std=c++11 -Wall -Wextra -Ihost_tests -IMSoniX_ESP32 host_tests/test.cpp -o /tmp/msonix_rev8_test
  /tmp/msonix_rev8_test
Arduinoに書き込むスケッチはMSoniX_ESP32フォルダのみ。
Rev.8.0cの追加描画試験（Python 3 / g++、Linux）:
  python3 host_tests/test_part_ui.py
実際のCH描画部を抽出してモックで検査する。実機OLEDの試験ではない。

Rev.8.0d SCC/SCC+単体試験（Linux、gcc/g++、C99/C++11）:
  mkdir -p /tmp/msonix_scc_test
  for c in emu2212 emu2413 emu2149; do gcc -std=c99 -O3 -IMSoniX_ESP32 -c MSoniX_ESP32/$c.c -o /tmp/msonix_scc_test/$c.o || exit 1; done
  g++ -std=c++11 -Wall -Wextra -O2 -IMSoniX_ESP32 host_tests/test_scc_vgm.cpp /tmp/msonix_scc_test/emu2212.o /tmp/msonix_scc_test/emu2413.o /tmp/msonix_scc_test/emu2149.o -lm -o /tmp/msonix_scc_test/test
  /tmp/msonix_scc_test/test
  /tmp/msonix_scc_test/test /path/to/scsq.vgm
最後の試験には提供された原本が必要（本ZIPには楽曲を含めない）。
SCSQ全コマンド・全サンプルをPC上の同じ音源コアで処理する。
ESP32のVGM/VGZ読込、A2DP、実時間性能、聴感を検証する試験ではない。
