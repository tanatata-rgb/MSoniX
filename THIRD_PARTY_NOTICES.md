# Third-party notices / 第三者コードと謝辞

TANAENG（Tanakatsu Engineering）のMSoniX独自開発部分のMITライセンスは、第三者由来コードの原ライセンスを置き換えるものではありません。下記の同梱ライセンス全文とソース内の著作権・許諾表記を維持してください。

## 同梱コード

RP = `RP2350/RP2350_VGM_B_SH1106/`、ESP = `ESP32/MSoniX_ESP32/`。

| ライブラリ | 原配布元・比較参照版 | ライセンス文書 |
|---|---|---|
| emu2149 v1.42 | [emu2149](https://github.com/digital-sound-antiques/emu2149) / `441f3dc295a9b82db16921461f0678b483db8304` | MIT / RP・ESPの `LICENSE-emu2149-main.txt` |
| emu2212 | [emu2212](https://github.com/digital-sound-antiques/emu2212) / `e1735c83707e6ee739a123476344659f7fa9fb18` | MIT / RP・ESPの `LICENSE-emu2212-main.txt` |
| emu2413 v1.6.4 | [emu2413](https://github.com/digital-sound-antiques/emu2413) / `a1d5120903b75f93d3eb7690e34a29c0b4add903` | MIT / RP・ESPの `LICENSE-emu2413-develop.txt` |
| miniz 3.1.2 | [miniz](https://github.com/richgel999/miniz) / 3.1.2 | RPの `LICENSE-miniz.txt`（MIT）およびソース内の個別権利表記（Unlicense等） |
| uzlib | [uzlib](https://github.com/pfalcon/uzlib) / `6d60d651a4499a64f2e5b21b4cc08d98cb84b5c1` | Zlib及び個別条件 / ESPの `LICENSE-uzlib.txt`、ソース内の個別表記 |

比較参照版は提供された上流ZIPを識別するもので、開発初期に取り込んだコミットの履歴を断定するものではありません。

音源3種の原作者は Mitsutaka Okazaki 氏（digital sound antiques）です。原ライセンスの著作権表記は emu2149・emu2212 が `Copyright (c) 2014 Mitsutaka Okazaki`、emu2413 が `Copyright (c) 2001-2019 Mitsutaka Okazaki` です。miniz は RAD Game Tools、Valve Software、Rich Geldreich、Tenacious Software LLC、Martin Raiber 等、uzlib は Joergen Ibsen、Simon Tatham、Paul Sokolovsky 等の表記を保持します。完全な権利者・条件は原文を参照してください。

## MSoniXによる改変

以下は RP2350 Rev.7.4 / ESP32 BT-Lite07Q4 について、上記参照版との差分から確認した変更です。音源エンジンの原作者の著作権表記と原MITライセンスは維持します。改変はMSoniX向けであり、原作者による改変・動作保証を意味しません。

| 対象 | RP2350 | ESP32 |
|---|---|---|
| emu2149.c / .h | 出力ミュート、GCCループ展開指定 | 左記に加えO3指定・ミュート初期化（構造体配置・ミックス実装は機種別） |
| emu2212.c / .h | 出力ミュート、HQ4モード（4サブステップ処理） | 左記に加えO3指定・ミュート初期化（構造体配置・ミックス実装は機種別） |
| emu2413.c / .h | 出力ミュート、sinc積和ループ展開 | 左記に加えO3指定、ミュート初期化、固定テーブルのconst化、44.1kHz用sinc係数共有、変換器再確保抑制、パッチコピー処理変更 |
| miniz.c / .h | .cの冒頭に `MINIZ_NO_STDIO` と `MINIZ_NO_ARCHIVE_APIS` を追加。.hは参照版とバイト一致 | 非同梱 |
| uzlib | 非同梱 | 同梱8ソース/ヘッダーは参照版とバイト一致。参照版との差分なし |

ESPの `msonix_fixed_tables.h`、`msonix_sinc.h`、`generate_fixed_tables.py`、`generate_sinc.py` は emu2413 のテーブル生成・利用に関係するMSoniX追加ファイルです。既存生成スクリプトを比較参照版に適用して両ヘッダーをバイト単位で再現できました。原著作権の表記年は上記 `LICENSE-emu2413-develop.txt` が正本です。元のライセンス文書と生成物の表記を保持します。

### Rev.8系の追加改変

RP2350 Rev.8.0aとESP32 Rev.8.0dでは、両機種の emu2212.c の SCC_reset() で全5チャンネル×32バイトの波形を初期化します。変更はMSoniX側で実施しており、元の著作権表記とライセンス文を保持しています。SCC/SCC+向けVGMのコマンド処理は各スケッチの scc_vgm.h にあります。

## 外部依存（ソース非同梱）

Arduino-Pico、Arduino-ESP32、ESP-IDF、ESP32-A2DP、U8g2（フォントを含む）、LittleFS、FreeRTOS、Python/Tkinter/Tcl/Tk、pySerial、NumPy等。各配布元の利用条件に従ってください。コンパイル済みファームウェアやManagerの実行形式を再配布する際は、それぞれに組み込まれる依存関係・フォント等の条件を別途確認してください。

## 外部変換ツール

[kss2vgm](https://github.com/digital-sound-antiques/kss2vgm)（Mitsutaka Okazaki 氏）は利用者が別途入手する外部ツールです。MSoniX Manager は実行ファイルを外部起動し、変換結果のVGMを扱います。変換ツール本体、内蔵ドライバー・ライブラリ、音楽データは同梱しません。

- 参照版：0.1.4（`521cc30df4ac583036cc044675932fbacfe3aed4`）。[ソース](https://github.com/digital-sound-antiques/kss2vgm/blob/0.1.4/src/kss2vgm.c) / [ライセンス](https://github.com/digital-sound-antiques/kss2vgm/blob/0.1.4/LICENSE.md)。
- kss2vgm本体のソースはISC型の許諾文（Copyright (c) 2016 Mitsutaka Okazaki）。ただしlibkssには同じ許諾が適用されない旨の注意書きがあります。公式配布バイナリにはlibkss・kss-driversに由来する商用利用・有償配布の制限があります。MSoniXのMITライセンスでこれらの制限が解除されることはありません。
- `Manager/MSoniX_Manager/vgm_loop.py` は、0.1.4の `main()` の終了挙動を参照し、外部ツールの出力に含まれ得る余分なサンプルを逆算・補正するPython処理です。原ソースを参照したことをコメントに記載しています。比較した範囲では変換ツールのC実装の直接転載・移植は確認されませんでした。
- 外部ツールおよび変換元・変換後の音楽データは、それぞれの権利者の利用条件に従ってください。

岡崎氏の音源エンジンに加え、kss2vgmとその関連技術の公開にも感謝します。

先人たちの優れた技術と知識の公開に感謝します。
