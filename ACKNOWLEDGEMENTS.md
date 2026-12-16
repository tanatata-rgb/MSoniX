# 使用ライブラリ・謝辞

MSoniXは、MSX音源のエミュレーション、ファイル形式、マイコン開発基盤を支える公開プロジェクトを利用しています。作者と保守者の皆さま、実機検収に協力してくださった皆さまに感謝します。

| プロジェクト | MSoniXでの役割 |
|---|---|
| Mitsutaka Okazaki氏（Digital Sound Antiques）の [emu2149](https://github.com/digital-sound-antiques/emu2149)、[emu2212](https://github.com/digital-sound-antiques/emu2212)、[emu2413](https://github.com/digital-sound-antiques/emu2413) | PSG、SCC／SCC+、FM音源のエミュレーション |
| olikraus氏と貢献者の [U8g2](https://github.com/olikraus/u8g2)、門真なむ氏の [美咲フォント](https://littlelimit.net/misaki.htm) | OLED描画、日本語の字形 |
| [miniz](https://github.com/richgel999/miniz)、[uzlib](https://github.com/pfalcon/uzlib) | RP2350版、ESP32版それぞれのVGZ展開 |
| Earle F. Philhower III氏と貢献者の [Arduino-Pico](https://github.com/earlephilhower/arduino-pico)、Raspberry Piの [Pico SDK](https://github.com/raspberrypi/pico-sdk) | RP2350版の実行基盤 |
| Espressifの [Arduino ESP32](https://github.com/espressif/arduino-esp32) と [ESP-IDF](https://github.com/espressif/esp-idf)、Phil Schatzmann氏と貢献者の [ESP32-A2DP](https://github.com/pschatzmann/ESP32-A2DP) | ESP32版の実行基盤、Bluetooth音声出力 |
| Digital Sound Antiquesの [kss2vgm](https://github.com/digital-sound-antiques/kss2vgm) と [libkss](https://github.com/digital-sound-antiques/libkss) | MGSからVGMへの変換。利用者が別途用意する外部ツール |
| [CPython](https://www.python.org/)、[Tcl/Tk](https://www.tcl-lang.org/)、[pySerial](https://github.com/pyserial/pyserial)、[NumPy](https://numpy.org/)、[PyInstaller](https://pyinstaller.org/) | Windows GUI、USBシリアル通信、Managerの解析、EXE化 |
| Espressifの [esptool](https://github.com/espressif/esptool)、Raspberry Piの [picotool](https://github.com/raspberrypi/picotool)、Arduino-Picoの [ツールチェーン](https://github.com/earlephilhower/pico-quick-toolchain) | Installerからの書き込みと検証 |

## 楽曲提供・特別協力

### Harayokiさん

MSXオリジナル曲の使用についてご相談した際に、HarayokiさんがVGM化までしてくださいました。MSoniXで聴ける形にしてくださったことに、心より感謝します。 [Harayokiさんのnote記事](https://note.com/harayoki/n/n15bc30a0710e)

各コンポーネントの使用条件については、[第三者ライセンス](THIRD_PARTY_NOTICES.md) をご参照ください。
