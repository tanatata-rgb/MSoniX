2350VGM / SH1106 - 3-source level meters

Core0 computes instantaneous peak amplitudes for each source (OPLL/PSG/SCC)
using the already-calculated PCM samples; Core1 renders three bars at 5 Hz.
Levels are linear and normalized to a fixed scale (peak 16384 = full bar).
They are NOT calibrated dBFS meters and do not represent final mixed output level.

GPIO: GP2 I2S BCLK, GP3 I2S LRCLK, GP4 I2S DATA, GP6 OLED SDA, GP7 OLED SCL.

Requires Arduino-Pico + U8g2. No other sound engine changes.
Check render64_us, max64_us, total_under vs prior B+OLED baseline.
