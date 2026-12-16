# MSoniX 製作ガイド

対象はESP32 Rev.8.2とRP2350 Rev.8.1です。

MSoniXは、電子工作なしで試せる構成から、操作パネルを備えた独立型プレーヤーまで、段階的に楽しめます。まずは自分に合った構成を選んでください。

## どの構成で始める？

| 構成                      | 音声出力  | 操作方法             | 製作の目安            |
| ------------------------- | --------- | -------------------- | --------------------- |
| ESP32版（最小構成）       | Bluetooth | PCから操作           | 配線不要              |
| ESP32版（操作パネル付き） | Bluetooth | 本体操作パネル及びPC | 操作パネルの配線      |
| RP2350版                  | I²S DAC   | 本体操作パネル及びPC | DAC・操作パネルの配線 |

## 機種ごとの特徴

- **RP2350版**は、音質や楽曲の保存容量を重視する方向けです。I²SでPCM5102A DACにデジタル音声を送り、DACのアナログ出力をスピーカーやアンプへ有線でつなぎます。楽曲保存領域は約3MBです。
- **ESP32版**は、Bluetooth A2DP対応スピーカーで手軽に試したい方向けです。操作パネルを接続せずに、開発ボードをUSBでPCにつなぐだけで運用することもできます。この場合はManagerで選曲・再生します。楽曲保存領域は約900KBです。

<a id="esp32-quick-start"></a>

## 電子工作不要！ESP32版を配線なしで試す

**必要な機材は、対応する初代ESP32開発ボード（ESP32-DevKitC-32Eなど、Flash 4 MB）とBluetooth A2DP対応スピーカー、Windows PC、データ通信対応USBケーブルです。** ESP32の開発ボードをUSBでつなぐだけで給電できます。操作パネル、DAC、ジャンパ線、はんだ付けは不要です。

1. USBでESP32をPCにつなぎ、InstallerでESP32版ファームウェアを導入します。[Installerの操作説明書](https://tanatata-rgb.github.io/MSoniX/%E6%93%8D%E4%BD%9C%E8%AA%AC%E6%98%8E%E6%9B%B8/Installer_Rev2_0.html)
2. スピーカーをペアリング待機にし、Managerの「設定」から「Bluetooth機器管理…」を開きます。「検索」で見つけたスピーカーを登録し、「選択・再起動」を押します。
3. ManagerでBluetooth接続を確認し、手元の楽曲を転送・再生します。[Managerの操作説明書](https://tanatata-rgb.github.io/MSoniX/%E6%93%8D%E4%BD%9C%E8%AA%AC%E6%98%8E%E6%9B%B8/Manager_Rev8_1.html)

## 操作パネルを接続して独立型プレーヤーを作る

操作パネルを追加すると、楽曲転送後はPCを接続せずに選曲・再生できます。ESP32版を最小構成で試してから、操作パネルを追加することもできます。

組み立ては電源を外した状態で行い、通電前に端子名と配線を照合してください。

### 必要な部品

| 部品         | ESP32版                                                       | RP2350版                                                                   |
| ------------ | ------------------------------------------------------------- | -------------------------------------------------------------------------- |
| マイコン基板 | ESP32-DevKitC-32E<br/>（秋月電子通商 115673）                 | Waveshare RP2350-Zero（配線図の例）<br/>またはRaspberry Pi Pico 2          |
| 操作パネル   | OLED・エンコーダ・ボタン一体型<br/>（Amazon ASIN B0F31ZGVPL） | 同左                                                                       |
| 音声出力     | Bluetooth A2DP対応スピーカー                                  | PCM5102A DAC、3.5 mmステレオケーブル、AUX／LINE INのある電源付きスピーカー |
| 共通         | データ通信対応USBケーブル、接続線                             | 同左                                                                       |

[秋月電子通商](https://akizukidenshi.com/catalog/g/g115673/) · [指定パネル](https://www.amazon.co.jp/dp/B0F31ZGVPL) · [Waveshare RP2350-Zero](https://www.waveshare.com/wiki/RP2350-Zero) · [Raspberry Pi Pico 2の公式ピン配置](https://pip.raspberrypi.com/categories/1005-raspberry-pi-pico-2)

Pico 2を使用する場合も、信号線はRP2350-Zeroと同じGPIO番号へ接続してください。基板上の端子位置は異なります。USB給電時の5 VはVBUS端子から取ります。

指定の操作パネルは5 Vで給電します。異なるパネルを使用する場合は、電源電圧と3.3 V系GPIOへの信号電圧の適合を確認してください。

![ESP32実体配線図](配線図/H01.png)

図 H01　ESP32実体配線図（実機画面を合成）。[SVG版](配線図/H01.svg)

![RP2350実体配線図](配線図/H02.png)

図 H02　RP2350実体配線図（実機画面とSCKジャンパ拡大図を掲載）。[SVG版](配線図/H02.svg)

## 音声出力を接続する

- **ESP32**　スピーカーをペアリング待機にし、本体のBACKを約2秒長押しします。「Search Devices」で探し、対象を選んでCONFIRMを押します。
- **RP2350**　図 H02の拡大図に従ってDACのSCKジャンパをはんだ付けします。DACのLINE OUTを電源付きスピーカーのAUX／LINE INへつなぎます。

## 製作例

![ESP32版の製作例](操作説明書/画像/018.jpg)

図 H04　ESP32版の製作例（Bluetoothスピーカーを含む）。

![ESP32版のブレッドボード実装](操作説明書/画像/018a.jpg)

図 H04a　ブレッドボード実装の例。

![RP2350版の製作例](操作説明書/画像/019.jpg)

図 H05　RP2350版のユニバーサル基板実装例。

## ファームウェアの導入と最初の1曲

配線と電源を照合してから、[Installer](https://tanatata-rgb.github.io/MSoniX/%E6%93%8D%E4%BD%9C%E8%AA%AC%E6%98%8E%E6%9B%B8/Installer_Rev2_0.html)で導入します。[Manager](https://tanatata-rgb.github.io/MSoniX/%E6%93%8D%E4%BD%9C%E8%AA%AC%E6%98%8E%E6%9B%B8/Manager_Rev8_1.html)で利用可能なMGS／VGM／VGZ形式の楽曲を登録・転送し、[本体の曲一覧](https://tanatata-rgb.github.io/MSoniX/%E6%93%8D%E4%BD%9C%E8%AA%AC%E6%98%8E%E6%9B%B8/Player.html)で再生します。

## ハードウェア参照資料

- [ESP32-DevKitC V4 公式資料](https://documentation.espressif.com/esp-dev-kits/en/latest/esp32/esp32-devkitc/user_guide.html)
- [Waveshare RP2350-Zero 公式資料](https://www.waveshare.com/wiki/RP2350-Zero)
- [Raspberry Pi Pico 2 公式資料](https://www.raspberrypi.com/documentation/microcontrollers/pico-series.html)
- [PCM5102A データシート](https://www.ti.com/product/PCM5102A)
