# 検証記録 — PSDock 0.32

2026-10-16。Linux／Python 3.12／PySide6 6.12.0／NumPy 2.3.5／Qt offscreen。

## 自動テスト

```bash
QT_QPA_PLATFORM=offscreen python -X faulthandler -m unittest discover -s tests -v
```

57件が通過。結果全文はtests/validation_032.txt。
0.31 FIX2の45件（同時刻バックアップの衝突防止を含む）に、0.32向け12件を追加しました。

- PSRTTY準拠の３プロファイル×６項目タブ、グループ、機種変更と標準CI-Vアドレス補助。
- 同梱Hamlibのモデル選択、FT-891=1036、外部exe選択不要の通常設定。
- 設定の編集コピー、全項目の取消、保存と接続の区別。
- 接続テストは送信許可なし・周波数取得専用。条件変更で接続許可を無効化。
- 別COMで本接続中のHamlib無線機がある場合も、別の無線機を独立してテスト可能。
- 未検出COMと４音声機器の安定ID保持。既存audio_in/outの意味の維持。
- 同一実COMのCI-V／DLL間衝突、HamlibのAUTO拒否、ICOM AUTOでCOMなしの終了。
- 設定の0.31未構成Hamlib→DLL補完、明示構成済みTCPの保持。
- DLL子プロセス起動エラー時の終了回収と、待機中のGUIイベント処理。
- 見出しのテーマ色と上下横線なし、ドラッグ領域最小38px。
- 同梱ファイルのSHA-256・x64 PE、モデル番号とC API機能列挙を同梱版ヘッダーに照合。
- 凍結したworkerからのDLLパス、release出力・ユーザー設定保持・ZIPへの混入防止。
  PyInstaller呼出しはこのテストでは模擬です。

Windowsでは従来のPOSIX実行ファイル試験３件と、Linux専用のDLL起動エラー試験１件をskipします。
Windowsビルド・実COMでの確認を代替するものではありません。

## 実Hamlib C APIの追加確認

同梱の対応ソースHamlib 4.7.2をLinuxでビルドし、その実際の共有ライブラリーのDummy backendを使用しました。
模擬Python関数への置換ではありません。物理COMは開きません。

```bash
python tools/check_hamlib_dummy.py --library /path/to/hamlib-4.7.2/src/.libs/libhamlib.so
```

周波数、モード、floatレベル、機能ON/OFF、RIT、PTT ON/OFFと読戻し、対応機能列挙が通過。
13のYaesu/Kenwood機種名（FT-991/A、FTX-1両モデルの同一backendを含む）を実ライブラリーで初期化し、名称取得を確認しました。
結果はtests/validation_032_hamlib_native.txt。
Windowsでも同じ検証スクリプトへ同梱DLLパスを渡せますが、この環境では実行していません。

## 日本語画面確認

実際のQt画面を起動し、１台・３台・無線機設定・マイク・スピーカータブを確認しました。
画像はdocs/preview_single.png、preview_triple.png、preview_032_settings_*.png。
日本語フォントIPAexゴシックは検証時だけ追加し、配布物には収録していません。
OSタイトルバー、実マウスのネイティブなドラッグの手触り、Windows DPI・複数画面は未確認です。

## この環境で未確認

- Windows EXEビルド、同梱Windows DLLのロードと物理無線機接続。
- 実COMの各速度・機種、実機PTT、USB音声機器・カメラ・キャプチャー。
- Windows上の更新EXE置換・再起動・ロック解除。
- 各デコーダー、マイク中継・スピーカー再生など、UNIMPLEMENTED.mdに記した未実装機能。

Windows EXEは本納品に含みません。Windowsでbuild-windows.ps1を実行して生成します。
0.31時点の検証記録はVALIDATION_031.mdとvalidation_fix*.txtへ保持しています。
