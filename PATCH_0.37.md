# PSDock 0.37 差分ソース

適用元：PSDock 0.36。0.36を適用済みの作業フォルダーへ、このZIPの中身を上書きしてください。
`build-windows.ps1` と同じ階層に `psdock` / `runtime` / `docs` が並ぶ構成です。
設定・ログ・バックアップはZIPに含みません。既存設定を削除する必要はありません。

```powershell
.\build-windows.ps1
```

完成品：`release\PSDock\PSDock.exe`
アプリ内更新用：`release\PSDock_0.37_WINDOWS.zip`
この差分ソースZIP自体はアプリ内の更新機能には指定できません。

本体スコープ、AFへの切替、左パネルの表示範囲制限、未接続時のオレンジ表示を追加しています。
操作・接続条件はアプリの「ヘルプ → スコープ接続ガイド」を参照してください。

IC-7300はUSB接続、CI-V USBポートの切り離し、USB通信速度115200bpsを確認し、
PSDock側の通信速度も一致させてください。既存の接続設定を無断変更しません。

FT-710はCENTER表示の試験対応です。本体のSCU-LAN10をONにします。
Windows x64のFTDIライブラリーを同梱していますが、OSのUSBドライバーはYaesu公式版を別途導入してください。
FTDX10・FTX-1・FT-991/991AのUSB直結RF波形取得は今回未対応で、受信音声のAF表示となります。

検証範囲・未検証事項：`docs/VALIDATION.md`、仕様と参考資料：`docs/SCOPE_PROTOCOLS.md`。
Windows実機・無線機実機での動作確認はこの環境では実施していません。
