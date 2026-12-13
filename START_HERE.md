# PSDock 0.38 FIX1 評価用

最初に PATCH_0.38_FIX1_REVIEW.md と docs/VALIDATION_FIX1_REVIEW.md を参照してください。以下は旧版から継承した説明です。

本体スコープの接続条件は、ヘルプの「スコープ接続ガイド」を参照してください。
0.36からの差分については `PATCH_0.37.md` を参照してください。

# PSDock 0.37 — FULL SOURCE

PSDock（Parallel Station Dock）  
H.Tanaka（JH1HST）／AKIHABARA-GIKEN/PS Ham-ware  
2026-10-16

全ソース、Hamlib 4.7.2のWindows x64 DLL・依存DLL・ライセンス・対応ソースを収録。
Windows EXEは、このZIPを展開してビルドします。

## 今回の実装

- 上段の「無線機1／2／3／3台表示」で画面と操作対象を切り替え。重複したメイン画面のタブは撤去。
- 各無線機画面を、横3ブロックでスクロールしない左領域と、縦横スクロールできる右領域に分割。
  境界は10pxの細い隙間と谷型の陰影。右領域の画面外にパーツがある方向へ半透明の三角を表示。
- 通常表示と3台表示を、指定画像のサイズ・配置へ初期配置／リセット。以後のユーザー配置は別々に保存。
- ダイヤルを相対回転式に変更。時計回りで増加、反時計回りで減少。1刻みは選択したHz単位。
- IC-7300のRIT／ΔTX共通オフセット、SPLIT、VFO選択・コピー、フィルター番号／幅、
  チューナー／TUNE、IP+、ノッチ、TBW、トーンなどのCI-V操作・読取を補完。
- 接続直後の一括取得、以後6項目ずつの巡回取得、操作後の再取得。本体側で変えた値も反映。
- 機種非対応、PSDock未実装、応答拒否を区別。応答拒否で機種非対応と断定せず、30秒後から再確認。
- 詳しい操作範囲とCI-V上の制限は `docs/IC7300_CONTROL_AUDIT.md`。

## 既存設定の引継ぎ

0.34の位置・サイズ・表示状態は保持します。単独画面の旧座標は、左3ブロック内に収まるものを左、
それ以外を右へ振り分け、右側のX座標を左3ブロック分だけ補正します。
今回の基準配置へ揃えるときは、表示配置メニューで対象無線機の配置をリセットしてください。
1台／3台、実機／サンプルの配置は独立して保存されます。
機種・COM・音声機器などの設定は保持します。0.33以前の独立座標を持たない配置は初期配置となります。

## Windowsでビルド

64ビットPython 3.12以降。展開したフォルダーで、拡張子まで含めて実行します。

```powershell
.\build-windows.ps1
```

実行ポリシーで止まる場合：

```powershell
powershell -ExecutionPolicy Bypass -File .\build-windows.ps1
```

`python`、次に`py`を探し、既存の`.venv`を利用します。
自動テストと同梱DLL検証が通ってからビルドします。

- 起動する本体：`release/PSDock/PSDock.exe`
- 配布・更新用：`release/PSDock_0.37_WINDOWS.zip`
- `dist`は中間出力。完成品は`release`へ出します。

既存の`release/PSDock`にある設定・ログ・出力・バックアップは削除しません。
配布ZIPへ利用者データを混入させません。起動中のEXEは終了してから再ビルドしてください。

### 更新

0.33以降は、ヘルプ → バージョンアップ → **Windows配布ZIPを選択 → OK → 更新・自動再起動**。
この`FULL_SOURCE.zip`は更新用ZIPではありません。
旧版から直接起動し直す場合は、ビルド後の`release/PSDock/PSDock.exe`を使用します。
旧EXEと場所が変わる場合、終了した状態で旧EXE横の`config`を新EXE横へコピーすると設定を引き継げます。
元のフォルダーは残してください。

## 設定・操作

- 設定はPSRTTY準拠の3プロファイル×6項目タブ。Hamlibは機種・COM・速度を指定して同梱DLLへ接続。
- 設定しただけでは無線機へ自動接続しません。上部で対象無線機を選び、接続を押します。
- 設定した音声入力機器は自動で取得します。未選択時や未検出時に、既定機器へ置き換えません。
- ALC手前の青は、選択したPCマイクの入力監視です。マイク音声の無線機への中継機能ではありません。
- IC-9100の1200MHz、IC-905の10GHzは、無線機設定内の該当オプション搭載チェックで表示します。
- 見出しで移動、右下でサイズ変更。配置メニューのグリッド吸着を外すと連続的に調整できます。
- 非対応・未実装の実機操作は有効にしません。表示サンプルは実機通信を行いません。
- 設定は`config/settings.json`。原子的保存と10世代バックアップを維持。

## ソースから起動

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

## 実装範囲・検証

UIとIC-7300制御の改善です。SDR／IQ入力、スキマー本格復号、D-STAR画像復号、SSTV変復調、COM中継、マイク中継・スピーカー再生は今回も未実装です。
D-StarBeacon／D-StarReceiveはRS-MS1A連携による画像復元・表示の参考で、完成したPC単独画像デコーダーではありません。

- `docs/0.37.md`：今回の仕様
- `docs/SCOPE_PROTOCOLS.md`：スコープの機種別対応と調査根拠
- `docs/VALIDATION.md`：検証結果・未確認事項
- `docs/UNIMPLEMENTED.md`：実装範囲
- `docs/HAMLIB.md`：同梱DLLと接続構成
- `docs/UPDATE.md`：更新と復元
- `docs/DSTAR_REFERENCES.md`：D-STAR参考実装
- `docs/preview_035_*.png`：実際に起動した画面の確認画像
- [GNU General Public License v3.0](LICENSE)（`GPL-3.0-only`）・[PSDockの利用条件](docs/DISTRIBUTION_TERMS.txt)・[第三者ソフトウェアの利用条件](docs/THIRD_PARTY.md)

この環境ではWindows EXEのビルドと物理無線機での確認は行っていません。
