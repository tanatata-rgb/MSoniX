MSoniX ESP32 Rev.8.0b / 2026-12-02
起点: Rev.8.0a。Manager Rev.8.0aと組み合わせる。protocol=8を維持。
修正: Arduino ESP32 core 3.3.4 の Arduino.h にある #define DEFAULT 1 と
volume_control.h の VolumeController::DEFAULT が衝突したため、
定数名を DEFAULT_VOLUME に変更し、RAM初期値・保存値初期値・復元時の
フォールバックを同じ定数で初期化する。既定値99は変更しない。
PLAYER/BTSETUPのSTATUSおよび起動時の版表示をRev8.0bに更新。
その他の再生処理・通信・音量演算・NVS名前空間・GPIO・音源は変更しない。
検査: 旧版はホストの -DDEFAULT=1 で同じ衝突を再現。
ホストのArduino.hモックにもDEFAULTマクロを追加し、再発防止試験を実施。
全ヘッダ単体試験（音量演算50,000回比較を含む）合格。
実際のESP32 Arduino core 3.3.4でのスケッチ全体のビルドと実機確認は未実施。
Rev.8.0aの未確認事項は引き続き残る。README_Rev8_0a.txtと初版報告書を参照。
