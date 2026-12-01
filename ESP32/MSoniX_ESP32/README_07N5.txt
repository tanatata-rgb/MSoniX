MSoniX ESP32 BT-Lite07N5 / 2026-11-30
起点: 実機確認済み07N3。GRA3ST3A.vgz再生時 period_ms=53、free=29036、largest=14324、min=1544、alloc_fail=0。
07N4は同曲でperiod_ms=296、free=21984、alloc_fail=4（4112B）。07N3への復帰でOLED正常化。
目的: 再生中の選曲ページ境界でのUNDERを防ぎ、07N3のOLED更新速度を維持する。
変更: 固定長64曲×56Bではなく、512BのNUL終端文字列の連結。追加静的RAMは512B＋管理変数5B（配置のパディングを除く）。07N4比で名前領域3072B削減。追加タスク、一覧用malloc、音声領域の共用なし。
起動時（BT開始前）と一覧変更後の停止中・次回再生開始前にキャッシュを作る。PUT/PUTACK保存成功、DELETE成功、FORMATで無効化。
4曲抽出とソート順・折返しは07N3のアルゴリズムを維持し、完全なキャッシュなら再生中の一覧表示・ページ移動はFSアクセスなし。FLASH%は停止中取得値。
512Bに収まらない場合は停止中のみ従来FS方式で全曲選択可能。再生中はStop to browse filesを表示。不完全な一覧を選ばせない。
OLEDINFO追加: list_cache=0:未準備/無効、1:完全、2:容量超過。list_count=格納件数、list_bytes=使用量/512。
Manager LIST、REPEAT、決定時のFSアクセスは今回対象外。音源、音量、フェード、割込み4遷移、GPIO、コア配置、OLED描画・転送・50ms周期は変更なし。
IDE: Arduino Runs On: Core 0。実機確認: 同曲でOLEDINFO/MEMINFO/BTDIAG、ページを何度もまたぎUNDER確認、転送・削除後の一覧。
PC検証: 実際の選曲関数を抽出しC++モックFS、ASan/UBSanで0～40曲、大小文字、正逆折返し、512Bちょうど・超過、無効化・再構築、再生中一覧FS呼出しゼロを確認。Arduinoコンパイルおよび実機未確認。
