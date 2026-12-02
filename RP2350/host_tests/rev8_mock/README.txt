Rev.8.0a host mock test (not Arduino-Pico or hardware validation).
Run from host_tests/rev8_mock on Linux (GCC/G++):
  R=../../RP2350_VGM_B_SH1106
  gcc -O2 -I "$R" -c "$R"/emu2149.c "$R"/emu2212.c "$R"/emu2413.c "$R"/miniz.c
  g++ -O2 -std=c++11 -I. -I "$R" test.cpp emu2149.o emu2212.o emu2413.o miniz.o -lm -o mocktest
  ./mocktest
  ./mocktest /path/to/scsq.vgz
Mocks are only for USB, I2S, filesystem, clocks and OLED; do not copy into sketch.
The actual .ino, audio engines and miniz are compiled and executed.
Optional SCSQ VGZ is not redistributed. The test uses the supplied original VGM compressed with gzip.
No real-time measurement or actual USB/DMA operation is simulated. Heap/time numbers are dummy values.
