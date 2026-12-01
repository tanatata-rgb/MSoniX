Rev.6.8e / 2026-11-28
6.8dを基点にESP32 BT-Lite07AのBTNAME方式を追加。
07Aは機能フラグがないためmodel/fwの完全一致で判定。
BTNAME?で起動時設定名を取得。STOP、PLAYINFO OFF、BTNAME、再起動後に同じCOMで再接続・設定名確認・一覧更新。
PC側manager.jsonに設定確認済みの名前を履歴保存。削除はPC履歴のみ。
実際のBluetooth接続成功は07Aの通信仕様では確認できないため、表示はBT設定名とする。
旧BT管理・RP2350の通信経路を維持。ファームウェア変更なし。
自動テスト17件、構文確認済み。Windows GUI・実機・EXE再生成は未確認。
