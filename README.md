# MSoniX

MSoniXは、MSX音源の楽曲を小型マイコンで再生するプレーヤーを中心としたシステムです。FM音源（OPLL）、PSG音源、SCC音源の3種類全てをソフトウェアエミュレーションにて搭載し、マイコン内に保存した楽曲データを再生してI²S DACやBluetooth（A2DP）経由で出力します。OLED画面とロータリーエンコーダーやボタン類の操作パネルで独立して操作できるほか、接続したPCからも操作可能です。

## 再生デモンストレーション動画（協力 Harayokiさん）

[![RP2350版の再生デモ](https://img.youtube.com/vi/HWjfaPbpX-E/hqdefault.jpg)](https://youtu.be/HWjfaPbpX-E)

画像をクリックするとYouTubeで再生できます。

演奏曲：「killing time」（Harayokiさん作曲）

詳しくは[MSX音楽の参考サイト](#msx音楽の参考サイト)で紹介しています。

## 主な機能

- FM（OPLL）9ch、PSG 3ch、SCC 5ch、計17チャンネルの音源エミュレーション
- MGS／VGM／VGZ形式の楽曲に対応
- 楽曲を圧縮形式のVGZに変換して本体へ転送し、保存領域を有効活用
- ループ解析機能による楽曲の再生時間・ループ設定の支援
- チャンネル別・音源別のミュート、ソロ演奏
- OLEDおよびPC画面での演奏状況のリアルタイム表示
- リピート再生とフェードアウト
- PCからの楽曲管理、転送、一時試聴、再生操作

付属のWindows用アプリケーション「MSoniX Manager」は、楽曲の変換・管理から本体への転送、再生操作までを一元的に行うことができます。

## 対応機種

下記の2種類のマイコンに対応します。特にESP32版はマイコン単体とBluetoothスピーカーだけで電子工作なしに試すことができます。[配線なしで最初の1曲を聴く](docs/BUILD_GUIDE.md#esp32-quick-start)

| 機種         | 特徴                                                                                                             | 楽曲保存領域 |
| ------------ | ---------------------------------------------------------------------------------------------------------------- | ------------:|
| **ESP32版**  | Bluetooth A2DP対応スピーカーで手軽に始められます。                                                               | 約900KB      |
| **RP2350版** | I²S接続のDACから、電源付きスピーカーやアンプのAUX／LINE INへ有線で出力します。音質と保存容量を重視した構成です。 | 約3MB        |

## 製作例

![ESP32版の製作例](docs/操作説明書/画像/018.jpg)

ESP32版：Bluetoothスピーカーとブレッドボードによる製作例。

![RP2350版の製作例](docs/操作説明書/画像/019.jpg)

RP2350版：PCM5102A DACを使用したユニバーサル基板実装例。

## ダウンロード

**[MSoniX 最新版のダウンロード（Installer・Manager・ソースコード）](https://github.com/tanatata-rgb/MSoniX/releases/latest)**

## はじめて使う方

1. [製作ガイド](docs/BUILD_GUIDE.md)で機種を選び、部品と結線を確認します。
2. [ダウンロードページ](https://github.com/tanatata-rgb/MSoniX/releases/latest)に掲載する Windows x64 用の `MSoniX_Installer_Rev2_0_Package.zip` をフォルダーごと展開し、[Installerの操作説明書](https://tanatata-rgb.github.io/MSoniX/%E6%93%8D%E4%BD%9C%E8%AA%AC%E6%98%8E%E6%9B%B8/Installer_Rev2_0.html)に沿ってESP32はRev.8.2、RP2350はRev.8.1を導入します。
3. [Managerの操作説明書](https://tanatata-rgb.github.io/MSoniX/%E6%93%8D%E4%BD%9C%E8%AA%AC%E6%98%8E%E6%9B%B8/Manager_Rev8_1.html)に沿って、USBで本体を接続し、手元のMGS／VGM／VGZを登録し、本体へ転送します。MGSの変換には別途 `-l` 対応のkss2vgmが必要です。[kss2vgm](https://github.com/digital-sound-antiques/kss2vgm)
4. [本体の操作説明書](https://tanatata-rgb.github.io/MSoniX/%E6%93%8D%E4%BD%9C%E8%AA%AC%E6%98%8E%E6%9B%B8/Player.html)に沿って、OLEDの曲一覧から曲を選びます。

## MSX音楽の参考サイト

- **Harayokiさんのnote** — MSX音源を使った高品質なオリジナル楽曲を数多く発表されています。今回の再生デモでは「killing time」の使用を快諾いただき、さらにVGM化までしてくださいました。心より感謝します。 [Harayokiさんのnote記事](https://note.com/harayoki/n/n15bc30a0710e)
- **MSXplay** は、Mitsutaka Okazaki氏（Digital Sound Antiques）が開発した、ブラウザーでMSXの音源（PSG・SCC・OPLL）を再現するプレーヤーです。手元のMGSを試聴でき、MMLエディターでは曲を編集して再生したり、自作曲をVGMに書き出したりできます。MSoniXで使用している音源エミュレーションライブラリや楽曲変換ツールの多くは、Okazaki氏の開発成果を利用させていただいています。 [MSXplay](https://msxplay.com/) · [MMLエディター](https://msxplay.com/editor.html)
- **Gigamix Onlineの「MGSDRV：楽曲データ置き場まとめ」** は、MGSDRV向け楽曲の公開先を探すためのリンク集です。楽曲を動画や配布物で使う場合は、曲ごとに原曲・編曲・データの権利と利用条件を確認してください。 [MGSDRV：楽曲データ置き場まとめ](https://gigamix.hatenablog.com/entry/mgsdrv/music-resource)

## 技術資料

- [VGM仕様](https://vgmrips.theclassicgamer.net/VGM_Specification)（SCC関連コマンドを含む）

## 配布とクレジット

- [初回リリースノート](RELEASE_NOTES.md)
- [使用ライブラリ・謝辞](ACKNOWLEDGEMENTS.md)
- [第三者コンポーネントのライセンス](THIRD_PARTY_NOTICES.md)
