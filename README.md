# MSoniX

レトロパソコンやゲーム機の音源を小型マイコン上で再現する独立型音楽再生システムです。録音済みPCMではなく、VGM/VGZの演奏命令から音を生成します。

このスナップショットはRev.8系の開発途中版です。正式FIX前で、組み合わせごとの実機回帰試験が残っています。Rev.8の通信は旧世代と非互換です。

## 構成

| 対象 | 開発スナップショット | 概要 |
|---|---|---|
| RP2350 | Rev.8.0a | I2S DAC、OLED、単体選曲・再生 |
| ESP32 | Rev.8.0d | Bluetooth Classic A2DP、OLED、単体操作 |
| Manager | Rev.8.0b | Windows / Python 3.13、楽曲管理・変換・転送・演奏可視化 |

対応音源：PSG、SCC/SCC+、OPLL。詳細は各ディレクトリのREADMEおよび docs/ を参照してください。現在の通信実装は [MSoniX_PROTOCOL.md](docs/MSoniX_PROTOCOL.md)、確認結果と残課題は [MSoniX_VERSIONS.md](docs/MSoniX_VERSIONS.md) を参照してください。Rev.8の構想・詳細設計案も docs/ に収録しています。

## 利用方法

各ファームウェアは対応するArduino開発環境と外部ライブラリを別途導入してビルドしてください。Managerは Python 3.13 を基準とし、Manager/MSoniX_Manager/requirements.txt の依存関係を導入して vgm_manager.py を実行します。対応するハードウェアと設定は各版の説明を参照してください。

## 公開方針とライセンス

MSoniXは、レトロ音源の魅力を共有し、ものづくりの新しい可能性につなげることを目指しています。

MSoniXの独自開発部分にはMITライセンス（LICENSE）が適用されます。個人・商用利用、改変、再配布、他作品への応用を歓迎します。再配布にあたっては適用される著作権表記とライセンス文を保持してください。派生作品などでMSoniXに由来することを紹介していただければ、作者として嬉しく思います（任意のお願いであり、追加のライセンス条件ではありません）。

第三者由来のコード・ライブラリには各原ライセンスが適用されます。詳細は THIRD_PARTY_NOTICES.md および各ソースディレクトリの既存ライセンス文書を参照してください。

## 外部ツール・楽曲データ

MGSからの変換には、Mitsutaka Okazaki氏の [kss2vgm](https://github.com/digital-sound-antiques/kss2vgm)（-l 対応の0.1.4以降）を別途入手してください。既存のVGM/VGZを再生する場合には、この変換ツールは不要です。

MSoniX Managerは変換ツールを外部プロセスとして起動します。変換ツール本体・その内蔵ドライバー類・楽曲データは同梱しません。これらにはMSoniXのMITライセンスは適用されません。

**kss2vgm 0.1.4の公式配布バイナリは、依存するlibkssおよびkss-driversの権利関係により、商用利用および有償配布が認められていません。** MSoniX独自開発部分の商用利用を認める方針は、この外部ツールの制限を解除するものではありません。外部ツールの入手・利用・再配布は、使用する版の配布元の条件（[0.1.4 LICENSE.md](https://github.com/digital-sound-antiques/kss2vgm/blob/0.1.4/LICENSE.md)）に従ってください。

変換元の楽曲や変換後の音楽データの利用・公開についても、原曲、データ制作者等の権利を尊重し、必要な許諾を確認してください。旧版READMEの内蔵楽曲に関する記述は過去の開発経緯です。

## 作者・謝辞

**TANAENG**（Tanakatsu Engineering / Tanakatsu Eng. / タナエン）

「技術を楽しみ、楽しさをつくり、ものづくりで人とつながる。」

Engineer、Engine、Entertainment、Encounter、縁を活動理念とします。

Copyright (c) 2026 Tanakatsu Engineering

音源エミュレーションエンジンを公開されているMitsutaka Okazaki氏をはじめ、関連する技術・ライブラリ・音楽文化に携わる皆様に感謝します。
