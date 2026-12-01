BT-Lite07D / 2026-11-29
基準: BT-Lite07B。Manager/RP2350/音量/OLED/音源/GPIO/A2DPは変更なし。
PLAYER STATUS: fw=BT-Lite07D gd3=1。BTSETUPではgd3を通知しない。
GD3LIST: 停止中のみ。各楽曲につき GD3 <JSON> を1行、最後に OK GD3LIST。
再生中は ERR GD3LIST PLAYING。FS未マウントは ERR FS。
SELECT/PLAY/REPEAT ALLの曲切替準備時に GD3PLAY <JSON> を1行自動送信。
SELECT/PLAYの成功応答より前に送るため、Managerは成功応答で再生確定すること。
曲内ループ・REPEAT ONEの自動再開では再送しない。
JSON例: {"file":"TEST.vgz","status":"ok","title":"Test","title_jp":"テスト","game":"","game_jp":"","system":"","system_jp":"","author":"","author_jp":"","date":"","creator":"","notes":""}
status=none (タグなし), error (取得失敗) はfile,statusのみ。UTF-8、JSONエスケープ、LF終端。
GD3 v1.00の11項目。UTF-16LEのサロゲートペア対応。タグ本体上限8192バイト。
キャッシュ: /.曲ファイル名.vgz.gd3 (VGMも同様)。LIST/選曲対象外。JSON本体のみ。
転送成功後に生成。OK SAVEDは従来通り先に返す。生成中は次のコマンド処理が遅れる。
上書き前/削除前に旧キャッシュを無効化。無効化できない場合は操作を拒否する。
未生成の既存曲はGD3LIST/再生準備で生成。タグなしも保存。失敗は保存せず次回再試行。
空き容量が約78KB未満の場合は新規キャッシュ生成を見送る（ループ用領域を保護）。
キャッシュ生成は停止中に既存の展開器を借用し、追加の32KB辞書は確保しない。
一時ファイルからrename。起動時は一時ファイルのみ削除し、全曲解析はしない。
キャッシュ生成失敗で楽曲の保存・再生を中止しない。キャッシュのない曲はerrorを通知。
旧版に戻して楽曲を上書きした場合はキャッシュ整合性を保証しない。再度07Dで転送すること。
コンパイル・実機未確認。長いタグ/大量曲/低空き容量/電源断/再生開始遅延は要検証。
試験: STATUS, GD3LISTを2回, SELECT, STOP, PUTACK上書き, DELETE, 再起動, GRA3-ST8/PARO11/SH。
