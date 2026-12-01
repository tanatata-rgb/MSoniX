RP2350 VGM B + SH1106 128x64 I2C OLED
Arduino-Pico core required (setup1/loop1). Install U8g2 library.
OLED: GP6 SDA, GP7 SCL, 3V3 VCC, GND GND. I2C1 Wire1 400kHz.
DAC unchanged: GP2 BCLK, GP3 LRCLK, GP4 DATA.
Display update 5Hz on Core1; audio remains on Core0.
Unverified on hardware; monitor total_under and listen for clicks.
If OLED not responding check I2C address 0x3C and 4-pin I2C SH1106 model.
