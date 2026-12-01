07Q3基準の通信実験版。STATUS partmute=1 (PLAYERのみ)。
MUTE? / MUTE TOGGLE <17bit hex mask> / SOLO <1..17> / MUTE CLEAR
応答 MUTESTATE <通常mask hex5> <実効mask hex5> <solo 0..17> と OK MUTE。
操作は再生中のみ。SOLO中のミュート操作は本体と同じく復元後に切替。
既存UI状態と実効マスクを共有。音源・PCM・GPIO・PLAYINFO変更なし。
Arduinoビルド・実機未確認。
