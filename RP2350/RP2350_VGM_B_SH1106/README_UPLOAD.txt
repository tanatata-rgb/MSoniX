2350VGM: OLED layout + USB CDC VGM upload

FACTORY SAMPLE: Contrail is built into song.h and resides in program flash.
At first boot it plays automatically. An uploaded /track.vgm in LittleFS
supersedes it. After a restart the uploaded track plays automatically.
Send FACTORY to switch to the factory song for the current session.

Arduino-Pico IDE settings:
- Board: RP2350 Zero (select the exact board profile)
- CPU Speed: 300 MHz (as used by the tested original)
- Flash Size: choose a partition with at least 1 MB filesystem space
  (prefer >=2 MB if supported by your board's actual flash capacity).
- Libraries: I2S, U8g2, LittleFS (Arduino-Pico core).
- Uploading a firmware sketch with a different flash partition layout can
  erase or invalidate an uploaded song.

Windows uploader:
  py -3 -m pip install pyserial
  py -3 vgm_send.py COM7 contrail.vgm

CDC text commands (send CR/LF terminated):
  INFO       Show source, size, filesystem availability
  STOP       Stop playback
  PLAY       Restart current track
  FACTORY    Switch to the built-in Contrail sample
  LOAD <decimal_size> <hex_crc32> + LF, then raw VGM bytes after READY

The uploader accepts uncompressed VGM, not VGZ. The VGM parser is the
original limited parser: YM2413 0x51, AY8910 0xA0, SCC 0xD2, waits and end.
Not all general-purpose VGM files are supported.

NOTES:
- This version has not been hardware-tested. Save your known-good ZIP.
- The original synthesizers are retained. An uploaded VGM with different
  sound-chip clock frequencies may not sound correct: chips are initialized
  with the factory song clocks. Matching MSX clock rates are recommended.
- Flash file reads during playback can add latency; check UNDER on device.
