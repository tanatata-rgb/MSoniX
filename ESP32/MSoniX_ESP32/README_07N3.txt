MSoniX ESP32 BT-Lite07N3 / 2026-11-30
起点: 07N2（実機で感度を4遷移/ステップに戻す要望、選曲時under報告）。
変更: GPIO割込み捕捉を維持し、loopで4有効遷移を1操作ステップへ変換する。
端数は符号付きのまま持ち越し、従来の画面遷移時クリアも維持する。
音量・選曲の両方に適用。音源・フェード・GPIO・OLED・通信・コア配置は変更なし。
選曲時underは別件として未修正。panelOpenList/panelMoveのLittleFS走査およびusedBytes呼び出しが原因候補。
選択画面を開く時、4曲ページ内移動、ページ境界、決定時のどこでunderが増えるか確認する。
IDE: Arduino Runs On: Core 0。コンパイル・実機未確認。
