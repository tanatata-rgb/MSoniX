# ソースとビルド

| 製品 | ソース | ビルド条件 |
|---|---|---|
| ESP32 Rev.8.2 | `ESP32/MSoniX_ESP32` | Arduino ESP32 3.3.4、ESP32 Dev Module、4 MiB、Huge APP、QIO 80 MHz、240 MHz、Loop Core 0、Events Core 1、PSRAM無効、全体 `-Os`、U8g2 2.35.30 |
| RP2350 Rev.8.1 | `RP2350/RP2350_VGM_B_SH1106` | Arduino-Pico 5.5.0、Waveshare RP2350-Zero、ARM、Flash 4 MiB・LittleFS 3 MiB、250 MHz、Small、Pico SDK USB、U8g2 2.35.30 |
| Manager Rev.8.1 | `Manager/MSoniX_Manager` | Windows x64、CPython 3.13.1、NumPy 2.3.1、pySerial 3.5、PyInstaller 6.22.3。ソースフォルダーで `py -3.13 -m PyInstaller MSoniX_Manager_Rev8_1.spec` |
| Installer Rev.2.0 | `Installer` | Windows x64、CPython 3.13.1、PyInstaller 6.22.3、esptool 5.1.0。添付のInstallerソースZIPで実行します |

Installerを再構築するときは、ソースZIPを展開し、そのルートでPowerShellを開いて次を実行します。ソースZIPにはビルド用の `vendor` と `Picotool` が含まれます。

```powershell
$env:PYTHONPATH = (Resolve-Path .\vendor).Path
py -3.13 -m PyInstaller MSoniX_Installer_Rev2_0.spec
```

Installerの実行には `manifest.json` と `Firmware` が必要です。Managerへの移行を使う場合は、配布ZIPと同じ相対位置にManagerも配置します。

各ライセンスの範囲は[ライセンス適用範囲](../LICENSE_SCOPE.md)を参照してください。
