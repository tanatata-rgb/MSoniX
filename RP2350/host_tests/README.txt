RP2350 Rev.7.5 SCC+ host regression / 2026-12-02
Run from host_tests with GCC/G++ (Linux example):
  gcc -O2 -std=c99 -c ../RP2350_VGM_B_SH1106/emu2212.c ../RP2350_VGM_B_SH1106/emu2149.c ../RP2350_VGM_B_SH1106/emu2413.c
  g++ -O2 -std=c++11 -I../RP2350_VGM_B_SH1106 test_scc_vgm.cpp emu2212.o emu2149.o emu2413.o -lm -o test_scc_vgm
  ./test_scc_vgm
  ./test_scc_vgm /path/to/scsq.vgm
The optional original VGM is supplied separately by its author.
This tests the RP2350 audio cores and shared VGM mapping, not the Arduino
sketch, VGZ storage, I2S or real-time performance.
Result:
SCC unit: header boundaries, 160 independent wave bytes, mixed mode, test flags, reset, 100000 standard PCM comparisons PASS
SCSQ host: 5080982 samples, 272162 port4 writes, SCC peaks 1680 1120 1120 1120 784, mix peak 7091, clip 0, nonzero 5030059 PASS
