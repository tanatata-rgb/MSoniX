MSoniX ESP32 Rev.8.0d / 2026-12-02
起点: Rev.8.0c（直前の配布ソース）。Rev.8.0dはSCC+対応の試験版。
組み合わせ: Manager Rev.8.0b / protocol=8（通信仕様変更なし）。

■ 変更理由
harayokiさん提供のSCSQ（scsq.vgm）が正しく再生されない件。
原本のVGMヘッダー: version=0x161, data=0x100, SCC clock=0x801B4F4D。
SCC書込み280261回のうちport 4が272162回（アドレス0x00～0x9F）。
旧版はport 4をtest registerとして扱い、port 5をCH5波形書込みとしていた。

■ 変更内容
1. scc_vgm.h: VGM D2のport 4をSCC+の5CH独立波形、port 5をtest registerへ修正。
   port 0はSCC互換波形（CH4への書込みをCH5へ共有）。既存のport 0直接レジスタ書込みも保持。
   SCC-Iは互換モードでも使用可能なため、実際の波形コマンドのport 0/4を優先する。
   port 4の有効範囲は0x00～0x9F。port 1/2/3と既存test register演算は変更しない。
2. MSoniX_ESP32.ino: VGM 1.61以降でデータ開始位置が0xA0以上の場合のみ0x9Cを読み、
   bit31をリセット後のSCC初期モードに反映。VGZのループ準備前に読み取る。
   VGM/VGZ共通処理。ループ復帰時は音源状態を維持する従来の設計を変更しない。
3. emu2212.c: SCC_reset()で5CH×32バイト全部をゼロクリア（旧版は各CHの先頭5バイトのみ）。
4. .inoとbt_setup.cppのバージョン表記をRev8.0dに更新。

■ 変更しないもの
44.1kHz、SCC 4倍オーバーサンプリング、従来の音源クロック設定、FM/PSGのコード、
ミックス、PCM音量、リング、VGZ展開/ループスナップショット、A2DP、OLED、17CH表示、
GPIO、NVS、Rev.8通信仕様、Manager、RP2350。機器別音量記憶は別案件。
追加の動的メモリ確保やサンプル単位の演算処理はなし。実際のCPU負荷は未測定。

■ 仕様確認
VGM仕様: https://vgmrips.theclassicgamer.net/VGM_Specification （0x9C）
openMSX VGM recorder: https://github.com/openMSX/openMSX/blob/master/share/scripts/_vgmrecorder.tcl

■ ホスト試験結果
- SCCモード、ヘッダー境界、160バイト独立波形、共有/独立切替、test register、全波形リセット: PASS
- 通常SCC port 0～3の旧レジスタ経路とのPCM/CH出力100000サンプル一致: PASS
  （同じ修正版コアで初期状態を揃えて比較。全既存曲の回帰試験ではない。）
- SCSQ原本の全コマンド走査＋3音源PCM生成: PASS
  5080982 samples / 115.215秒、port 4の全272162回の波形書込みを独立参照配列と逐次比較。
  SCC CH1～5のピーク: 1680 / 1120 / 1120 / 1120 / 784。
  ミックスピーク7091、クリップ0（ホストで音量99相当、フェード等なし）。
- Rev.8既存通信/音量ホスト試験、OLED描画ホスト試験: PASS
- 既存emu2413.cのGCC最適化時の警告（reg配列への書込み）が出る。
  Rev.8.0c原本の同一コードでも再現、範囲ガードあり。今回の変更対象外。

■ 実機確認（未実施）
Arduino ESP32 Core 3.3.4 / ESP32 Dev Module / Huge APP / Arduino Runs On Core 0。
本環境にArduino CLI/ESP32ツールチェーンがないため、スケッチ全体のコンパイル未確認。
1. 既存Managerで原本scsq.vgmを転送（通常通りVGZ化）。
2. 全曲約115秒を聴き、原曲と比較。SCC CH4/CH5、ミュート/SOLOを確認。
3. DEBUG計測でPCM負荷、under/missing、buffer min、clipを確認。CPU実時間性能を判断。
4. SCC+再生後、従来の通常SCC曲とワルキューレ等に切り替え、音質・ループを確認。
5. 問題発生時はRev.8.0cまたは実機確認済みRev.8.0bに復帰。
デュアルSCC、test registerの実チップ完全再現、任意クロック対応は本改修の範囲外。
SCSQの原本は提供された検証用データであり、ZIPには再配布しない。

■ RP2350版への引継ぎ
ESP32の実機確認後に同じVGMマッピング・初期モード・波形初期化の変更を移植候補とする。
RP2350版のソースは今回変更しない。
