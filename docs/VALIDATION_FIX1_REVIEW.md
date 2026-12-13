# PSDock 0.38 FIX1　検証記録

2026年12月14日。0.34 FULLに0.35、FIX1～FIX3、0.36、0.37、0.38の差分を順に適用し、元の0.38の管理対象186件がSHA-256と一致することを確認しました。

評価候補はLinux、Python 3.12.16、PySide6 6.8.3、NumPy 2.3.5、QT_QPA_PLATFORM=offscreenで、19モジュールを別プロセスで実行し161件成功。すべて終了コード0。元の147件と今回追加した14件を含みます。Hamlib、FTDI、同梱フォントのファイル検証も成功しました。

初回の旧ソース試験では、隔離したホームで子プロセスからQtを読めなかったため、標準のPython環境で再試験しました。また、旧ソースと修正途中の一括試験でメニュー参照の無効化を再現し、修正後に対象試験と各モジュールを確認しました。最終版の一括実行とWindowsの指定依存環境（PySide6 6.12.0）での再検証は残っています。Windows標準のbuild-windows.ps1ではビルド前に一括試験を行います。

Windowsでのビルド・無線機・物理COM・音声機器・実際の送信は未検証です。アプリ内の更新履歴と送信許可の初期値は変えていません。

| テストモジュール | 成功件数 |
|---|---:|
| test_audio | 3 |
| test_core | 6 |
| test_features | 4 |
| test_font_layout_035 | 1 |
| test_hamlib | 7 |
| test_panels_034 | 17 |
| test_preview | 7 |
| test_radio | 7 |
| test_recovery | 1 |
| test_review_038 | 14 |
| test_revision_035 | 13 |
| test_revision_036 | 5 |
| test_revision_038 | 13 |
| test_rx_rows_035 | 2 |
| test_scope_037 | 24 |
| test_settings_032 | 12 |
| test_ui | 8 |
| test_update_ui_033 | 15 |
| test_updater | 2 |
