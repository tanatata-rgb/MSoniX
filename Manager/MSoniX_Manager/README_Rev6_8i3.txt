MSoniX Manager Rev.6.8i3
Rev.6.8i2を基準に転送後の処理順序のみ変更。
OK SAVED → LIST / OK LIST → STATUS / OK STATUS（GD3対応機種のみ）
→ GD3LIST / OK GD3LIST（対応機種のみ）→ SELECT / OK SELECT PLAY。
一覧取得またはGD3通信失敗時は転送済みファイルを残し、自動再生を中止。
GD3の曲単位status:none/errorは従来どおり扱う。
通常の一覧更新・停止時のGD3エラー処理、転送方式、音源処理、診断保存は維持。
RP2350などGD3非対応機種にはGD3LISTを送らない。
実機・Windows動作は未確認。
