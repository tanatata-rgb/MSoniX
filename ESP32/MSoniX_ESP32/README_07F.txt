BT-Lite07F / 2026-11-29
基準: 登録済み BT-Lite07D ZIP。ユーザーの手元の改修済みソース原本は未取得のため、報告された2変更を再現した。
07EのMEMTRACEは採用しない（実機で再生不良・シリアル応答停止の報告あり）。

実機試験済みの構成（ユーザー報告、07Fそのものの試験ではない）:
・UART RX 8192 → 2048 bytes。
・17chピーク計測を4サンプルに1回に間引く。mによるON/OFFは維持。
・PLAYINFO、PCM 16384 bytes、44.1kHz、音源演算、GD3、gzip辞書、GPIO、A2DPは維持。
・再生・停止・GD3LIST取得後にBTDIAG alloc_fail=0、dropped=0を確認した報告あり。
  上記2変更の個別効果・長時間安定性・転送試験は未確認。

07Fの追加変更（未実機確認）:
・VGM読込キャッシュreadCache[2048]を停止中のPUTACK受信（1024 bytes）に共用。
・uploadChunk[1024]の専用静的配列を廃止。追加mallocなし。
・PUT/PUTACK開始時はstopTrack()が再生タスクのrequestDoneを待つ。
  closeTrack()で再生停止・cacheLen=0。receiving中はpollUSBが転送のみを処理し、pollRepeatも抑止される。
  転送完了/中断後にのみ次コマンドを処理。完了後GD3生成は同期実行し、openTrackPathでcacheLen=0。
  したがってVGM読込とPUTACK受信を時間的に分離する。バッファサイズの静的assertを追加。
・旧PUT経路、ACK単位・CRC・保存手順、再生・gzipスナップショットの構造は変更しない。
・版表記をPLAYER/BTSETUP/起動ログでBT-Lite07Fに更新。

RAM削減設計値: 07D原版比 UART RX 6144 bytes + 専用配列1024 bytes = 7168 bytes (7 KiB)。
UARTドライバの管理領域、リンカ配置、ヒープの連続空き領域等により実測値は異なる。
レベル計測回数75%減はCPU負荷全体の75%減を意味しない。

検証: 元ZIPとの差分とZIP整合性は確認。Arduinoコンパイル・07F実機は未確認。
試験: STATUS（両モード）、MEMINFO/BTDIAG（起動後・再生中・停止後）、
      PUTACKのVGM/VGZ転送（1024の倍数・端数・CRC/中断）、GD3取得、転送直後の再生、
      VGM/VGZ切替、GRA3-ST8/PARO11/SH、REPEAT ONE/ALL、長時間再生、旧PUT互換性。
      ManagerのPLAYINFO・メーター表示も確認する。
問題があれば手元で正常確認した07D改へ戻す。07D原版・07Eは別保管。
