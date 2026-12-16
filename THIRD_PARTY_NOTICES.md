# 第三者ソフトウェアと素材

対象はESP32 Rev.8.2、RP2350 Rev.8.1、Manager Rev.8.1、Installer Rev.2.0です。配布時は対象コンポーネントのライセンス原文と著作権表示を各配布物に添付します。

| 配布部分 | コンポーネントと確認した条件 |
|---|---|
| 両プレーヤー | emu2149／emu2212／emu2413はMIT。美咲フォント（2021-05-05版）は独自の再配布許諾文。U8g2 2.35.30は同梱告知と使用部品に対応する表示を保持します。 |
| RP2350 | 採用minizのMIT系告知、Arduino-Pico 5.5.0のLGPL条件、Pico SDK・LittleFS等の個別条件。[Arduino-Picoのライセンス案内](https://github.com/earlephilhower/arduino-pico#licensing-and-credits) |
| ESP32 | uzlibの同梱告知、ESP32-A2DPのApache-2.0、Arduino ESP32 3.3.4のLGPL条件、ESP-IDFと個別リンク部品の条件。[Arduino ESP32 3.3.4](https://github.com/espressif/arduino-esp32/blob/3.3.4/LICENSE.md) · [ESP32-A2DP](https://github.com/pschatzmann/ESP32-A2DP/blob/main/LICENSE) |
| Manager EXE | CPython 3.13.1、Tcl/Tk 8.6、pySerial 3.5、NumPy 2.3.1と同梱ライブラリ、PyInstaller 6.22.3。NumPyはOpenBLAS等を含む配布版の通知を保持します。 |
| Installer EXE | esptool 5.1.0（GPL v2以降）をPython APIとして組み込みます。picotool、libwinpthread、CPython、Tcl/Tk、pySerial、PyInstaller、esptoolの依存物も対象です。PyInstallerの例外は各依存ライブラリの条件を免除しません。[esptool 5.1.0](https://pypi.org/project/esptool/5.1.0/) · [PyInstallerの例外](https://pyinstaller.org/en/v6.22.0/license.html) |
| Windowsランタイム | 両EXEにVisual C++ランタイムDLLが入っています。配布対象ファイルと再配布条件を照合します。[Microsoftの再配布資料](https://learn.microsoft.com/en-us/cpp/windows/redistributing-visual-cpp-files?view=msvc-170) |
| 外部ツール | kss2vgmは別途指定します。同梱を検討する場合は、libkssと、それとは別条件のkss-driversおよび個別ドライバーを確認します。[kss2vgm](https://github.com/digital-sound-antiques/kss2vgm) · [libkss](https://github.com/digital-sound-antiques/libkss) |
| 写真・図面 | 基板写真、ジャンパ拡大写真は支給画像。公開時の転載条件は確認待ちです。スピーカー図は生成したイメージです。 |


配布物に含まれるライセンス文と著作権表示は、各配布ZIP内の `Licenses` を参照してください。
