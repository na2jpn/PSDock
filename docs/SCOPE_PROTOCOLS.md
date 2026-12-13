# スコープ取得仕様と調査根拠 — 0.37

調査日：2026-10-17。機種名の新旧でなく、外部へ取得できる波形仕様で判定する。
本体スコープ表示・CATによるスコープ設定・外部へ波形出力・復調用IQ出力は別の機能。

| 機種 | この版の本体波形取得 | 仕様・制限 |
|---|---|---|
| IC-7300 / IC-7300MK2 / IC-705 / IC-9700 | CI-V / USB | 475点、0～160、11分割 |
| IC-905 | CI-V / USB | 同上。10GHz帯では6バイトの周波数 |
| IC-7610 | CI-V / USB | 689点、0～200、15分割。主側のみ表示 |
| FT-710 | USB FT4222 SPI（試験） | 850点。CENTERのみ。Yaesu USBドライバーが必要 |
| FTDX10 | 今回未対応 | SCU-LAN10でのリモート機能あり。USB直結波形経路は未確定 |
| FTX-1シリーズ | 今回未対応 | SSコマンドはスパン等の設定であり、波形本体とは別 |
| FT-991 / FT-991A | 今回未対応 | 確認した公開CAT資料に波形出力を確認できず |
| その他 | AF | 選択したRX録音機器の受信音声が必要 |

## ICOM一次資料

- IC-7300 firmware information（27 00、27 10、27 11、USB分割、波形点数）:
  https://boutique.icomfrance.com/wp-content/uploads/products/IC-7300/not-IC-7300_ENG_FirmUpInfo-en.pdf
- IC-7300MK2 CI-V Reference Guide（メーカー作成資料、Northcom配布）:
  https://www.northcom.se/downloadable/download/sample/sample_id/724/
- IC-7300MK2公式資料一覧:
  https://www.icomjapan.com/lineup/products/IC-7300MK2/
- IC-705 CI-V Reference Guide:
  https://www.icomeurope.com/wp-content/uploads/2020/08/IC-705_ENG_CI-V_1_20200721.pdf

27 00は非同期波形、27 10はスコープON/OFF、27 11はデータ出力ON/OFF。
27 14は表示モード、27 15はCENTER側の片側スパン。
USBの波形ヘッダーはreceiver/BCD分割番号/BCD総分割数/モード/周波数2個/範囲外フラグ。
後続はreceiver/BCD分割番号/BCD総分割数/波形の画素値。
USBの継続パケットは通常50点、最終パケットは残りの点数。
無線LAN/LANでは一括フレーム形式もあり、組み立て処理はその形式も検証済みだが、
PSDockのメーカー独自LANログイン・UDP接続はこの版には追加していない。

## Yaesu公式資料と確認した実装例

- FT-710のUSB設定（wfview開発元）:
  https://wfview.org/wfview-user-manual/yaesu-ft-710-setup/
- FTDX10 CAT:
  https://www.yaesu.com/jp/amateur_index/product/ftdx10/FTDX10_CAT_OM_JPN_2308-F.pdf
- FTDX10 SCU-LAN10:
  https://www.yaesu.com/jp/amateur_index/product/ftdx10/download_scu-lan10.html
- FTX-1 CAT:
  https://connect.yaesu.com/indivisual/wp-content/uploads/2025/11/FTX-1_CAT_OM_JPN_2512-D.pdf
- FT-991A CAT:
  https://connect.yaesu.com/indivisual/wp-content/uploads/2024/09/FT-991A_CAT_OM_JPN_1808-D.pdf
- wfview: https://github.com/wf-group/wfview
  確認コミット: 098568546731aff25c7e9ea93c0f009eeee19137
  `src/ft4222handler.cpp`, `src/radio/yaesucommander.cpp`, `include/packettypes.h`,
  `src/radio/icomcommander.cpp`, `rigs/IC-*.rig` / `rigs/FT-710.rig`。
- MRRC旧版: https://github.com/cheenle/mrrc_ft710
- MRRC現行: https://github.com/cheenle/mrrc_modern
  調査時HEAD: 6ce111bc043426119ff6b16d002c2499d25a6bc3。
  READMEのSメーター由来の擬似波形はPSDockに取り入れていない。
- FTX-1リモート例: https://github.com/captobie/ftx1-remote
  音声由来のウォーターフォールと本体RF波形の取得を混同しない。

参照プロジェクトのアプリケーションソース、GUI、バイナリーはPSDockへ取り込んでいない。
波形の公開仕様と通信フィールドの調査結果に基づき、PSDock側の処理を実装。
wfviewはGPL-3.0。将来コードを取り込む場合は、PSDock本体の配布条件との適合を別途判断する。

## FT-710で使用する通信フィールド

4096バイトのSPIフレーム、末尾マーカーFF 01 EE 01、先頭850点はビット反転して相対強度へ。
状態領域はオフセット2900、長さ150。状態領域内の64～68はVFO周波数の上位側からのBCD、
32はスパン番号（1k/2k/5k/10k/20k/50k/100k/200k/500k/1MHz）、52=0がCENTER。
状態領域22の送信フラグがある間は波形を表示しない。
FIX/CURSORの画素と周波数の対応は実機未確認のため推定表示しない。
同期喪失はバイト読込で有限回の再同期を試み、失敗時はAFへ切り替える。

FTDI API:
https://ftdichip.com/wp-content/uploads/2024/03/AN_329_User_Guide_for_LibFT4222-v1.8.pdf
https://ftdichip.com/drivers/d2xx-drivers/
https://ftdichip.com/software-examples/ft4222h-software-examples/

同梱DLLの由来とハッシュはruntime/ftdi/bundle.json。元のヘッダーでDWORD/ULONGは32ビット、
BOOLは32ビット、uint16は16ビット、WindowsはWINAPIであることを確認しctypes宣言を合わせた。
Windows以外では同梱DLLを使わず、利用者の環境にあるLibFT4222を動的に読み込む。
Linux/macOS/BSDの実機ドライバーとの組合せは未確認。
