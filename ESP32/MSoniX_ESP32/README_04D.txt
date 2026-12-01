BT-Lite04D: 04Cベースの開始待機実験版
楽曲準備成功後、switching=true のまま500ms待機。BTコールバックは無音を返す。
待機後は従来通りPCM充填・再生。音源、バッファ容量、タスク構成は変更なし。
MSONIX_START_SETTLE_MS を0/250/500/1000に変更して比較可能。
STARTDIAG は選曲後4秒以上待って実行。ready_us は待機込み、STARTWAIT prep_us は待機前の準備時間。
STARTBINS は待機終了後の準備完了時点から100ms刻み、prime_us/first_under_us は選曲処理開始基準。
SELECT応答は待機終了後になる。Arduino実機コンパイル未確認。
