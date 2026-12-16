# MSoniX 初回リリースノート

対象はESP32プレーヤー Rev.8.2、RP2350プレーヤー Rev.8.1、Manager Rev.8.1、Installer Rev.2.0です。

- ESP32版は、操作パネルを付けず、対応ESP32開発ボードとBluetooth A2DP対応スピーカーのみで試せます。導入、機器登録、楽曲転送・再生はWindows PCから操作できます。 [配線なしで試す](docs/BUILD_GUIDE.md#esp32-quick-start)
- 操作パネルを接続したプレーヤーでは、OLED画面とロータリーエンコーダーとボタンで、独立して曲選択、再生などの各種操作ができます。
- ManagerはUSB経由の楽曲転送、一時再生と正式登録、楽曲管理、再生と音量の操作に対応します。MGS形式の楽曲を楽しむには、別途[kss2vgm](https://github.com/digital-sound-antiques/kss2vgm)（無料）が必要です。入手先と設定方法は[Managerの操作説明書](https://tanatata-rgb.github.io/MSoniX/%E6%93%8D%E4%BD%9C%E8%AA%AC%E6%98%8E%E6%9B%B8/Manager_Rev8_1.html)で紹介します。
- Installerは両機種の初回導入、対応版の更新、FSフォーマット、全消去・再インストールに対応します。正常完了を確認すると同梱のManagerが開きます。

## ダウンロード

| ファイル                              | 用途                                                  |
| ------------------------------------- | ----------------------------------------------------- |
| `MSoniX_Installer_Rev2_0_Package.zip` | 初回導入・更新・復旧。両機種のファームとManagerを同梱 |
| `MSoniX_Manager_Rev8_1_Package.zip`   | Managerのみを使う場合                                 |
| ソースZIP一式                         | 各製品のソースとビルド資材                            |

## 既知の制約

- ESP32版では、処理負荷の高い楽曲で音切れが発生する場合があります。
- 別の機器を書き込む際はManagerを閉じてInstallerを開き直してください。
- RP2350では停止・再生の前後に、まれにポップ音が生じる場合があります。

使い方は [README](README.md)、使用ライブラリと謝辞は [ACKNOWLEDGEMENTS](ACKNOWLEDGEMENTS.md) を参照してください。
