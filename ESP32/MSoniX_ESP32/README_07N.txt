MSoniX ESP32 BT-Lite07N / 2026-11-30
起点: 実機確認済みBT-Lite07M（OLED周期51ms、alloc_fail=0の報告）。

変更: 本体マスター音量および本体操作のフェードアウト。
・PLAY画面でエンコーダー1デテントごとに0～99を増減。起動時99、保存なし。
・3音源ミックス後、クリッピング前にQ15の32bit乗算、約10msの平滑化。
  99で平滑化完了後は演算をバイパスし07Mと同一PCM。0では完全無音。
  PLAYINFO/OLEDの各チャンネルピークは音量の影響を受けない。
・PLAY画面右上にスピーカー記号と2桁音量を表示。
・本体BACKで停止、本体選曲画面で別曲を確定すると約1秒のリニアフェード。
  A2DPへのPCM引き渡し時に減衰し、完了後に既存停止/切替処理を実行。
  リングバッファ内でフェードの終端を切らない。BT受信側の遅延は別途存在する。
  FADE表示中もOLED/USB処理継続。自然終了/BT切断/1600msタイムアウト時は停止または切替。
・同曲再演奏、Manager STOP/SELECT/PLAY、転送・削除・FORMAT・自動リピートは従来通り。
  Managerの即時停止・切替を優先し、本体の保留フェードは取り消す。
・自然終了を自動フェードさせる機能ではない。MGS変換時のフェードは変更なし。
・Manager音量コマンド/AVRCP/NVS音量保存なし。GPIO・コア・優先度・PCMリング・音源は変更なし。
・追加固定状態は数十バイト程度（選曲保留名56Bを含む）。新規バッファ/タスクなし。

IDE: 07Mと同じ。ESP32 Dev Module、240MHz、Huge APP、Arduino Runs On: Core 0。
起動で COREMAP loop=0 render_target=1 を確認。Events Run On等も07Mのまま。

試験: PC上でQ15の全0～99の組合せの収束/等倍/32bit範囲と44100サンプルのフェード演算を確認。
Arduino環境でのコンパイル・実機試験は未実施。
1. GR3-ST1再生、99で音質・メーターが07Mと同じか確認。
2. 99→50→0→99、ノイズ・音量・OLED表示を確認。
3. 本体BACK、別曲確定でフェード、切替後の音量保持を確認。
4. GRA3-ST8でDEBUG ON、DEBUG 1、OLEDINFO/MEMINFO/BTDIAG。UNDER、dMissing、alloc_fail、更新周期を比較。
5. ManagerのSTOP/SELECT/PUTACK、自然終了、自動リピートとBT切断時の動作を確認。
不具合時は07Mへ復帰（Core0設定維持）。
