# 第三者ソフトウェア

この全ソースZIPにはPython、Qt、PySide6、PyInstallerのバイナリーを同梱していません。
Windowsビルド時はrequirements-build.txtに指定した外部パッケージを取得します。
PSDock本体にはGNU General Public License v3.0（GPL-3.0-only）が適用されます。詳細は同じフォルダーのDISTRIBUTION_TERMS.txtを参照してください。第三者の権利・利用条件は変更しません。

- Python: Python Software Foundation License。https://docs.python.org/3/license.html
- PySide6 / shiboken6 / Qt: Qt for Python / The Qt Company and contributors。
  使用するオープンソース版のライセンスと各コンポーネント条件に従います。
  https://doc.qt.io/qtforpython-6/licenses.html
  https://doc.qt.io/qt-6/licensing.html
  版対応のソースは https://download.qt.io/official_releases/QtForPython/pyside6/ および https://download.qt.io/official_releases/qt/ から取得。
- PyInstaller: GPLと配布例外。https://pyinstaller.org/en/stable/license.html

Windows版はonedirで動的ライブラリーをruntimeへ分離します。
本ZIPに含むビルドスクリプトはローカルで画面を確認するためのものです。
公開バイナリー配布前には、実際に収録したQt/Python/PySide6および付随ライブラリーのライセンス本文・著作権表示・対応ソース入手経路を収録し、使用モジュールに応じた条件を確認してください。
QtのSVG等の追加モジュールや画像コーデックを後から導入するときも見直しが必要です。
com0com、デコーダー、AMBE実装、サンプル画像・他人のコールサインデータは同梱していません。
Hamlibを同梱しています。下記の通知を参照してください。

## 数値処理・マルチメディア

- NumPy 2.3.5: NumPy Developers、BSD-3-Clauseと同梱バイナリー依存の条件。https://numpy.org/doc/stable/license.html
- tzdata: Apache-2.0、IANA timezone databaseの各条件。https://github.com/python/tzdata
- Qt Multimedia / FFmpeg: ビルド済み配布で実際に同梱されるFFmpegやコーデックのライセンス・対応ソース入手経路を確認してください。https://ffmpeg.org/legal.html

ビルド時は取得できる依存パッケージのLICENSE/COPYING/NOTICEと版一覧をdocs/third-party-licensesへ収録します。自動収集だけでQt・マルチメディアの条件をすべて確認できたとは扱いません。ソースZIPにそれらのバイナリーは含みません。

## Hamlib

Hamlib 4.7.2（LGPL-2.1-or-later）のWindows x64 DLLと対応ソースをruntime/hamlibへ収録。
PSRTTY 1.14参考配布と同じファイル構成です。元の著作権・ライセンス本文・依存物通知を保持しています。
libusb-1.0.dll（LGPL）およびlibwinpthread-1.dll（MinGW-w64 winpthreadsのMIT/BSD系通知）も同フォルダー。
各LICENSE/COPYING/THIRD_PARTY_NOTICES/WINPTHREADS_NOTICEを参照してください。
PSDock本体の再配布条件は、これら独立した第三者ソフトウェアの権利を制限しません。
DLLは動的ロードされ、互換版へ交換できます。版・各ファイルのSHA-256はbundle.json。
原配布：https://github.com/Hamlib/Hamlib/releases/tag/4.7.2
Hamlib対応ソースは同梱tar.gz。libusb・winpthreadsのソース入手先は元のTHIRD_PARTY_NOTICES.txtを保持。

## 同梱フォント

Noto Sans JP（日本語・英数字）をアプリ専用フォントとして同梱しています。
Copyright 2014-2021 Adobe (http://www.adobe.com/)

SIL Open Font License 1.1に従って配布します。フォント自体の利用・改変・再配布条件は
PSDock本体の配布条件ではなく、このOFLが適用されます。
著作権表示は `assets/fonts/NOTICE.txt`、ライセンス全文は `assets/fonts/OFL.txt` に収録しています。
公式の日本語用Regular／Boldファイルを、そのまま同梱しています。
OSへのインストールやネットワークからの起動時取得は行いません。
取得元・版・ハッシュ：`assets/fonts/manifest.json`。


## FTDI（FT-710 USBスコープ）

runtime/ftdiにWindows x64のLibFT4222-64.dllとftd2xx.dllを無改変で同梱。
Copyright (c) 2001-2015 / 2001-2021 Future Technology Devices International Limited。
元の利用条件・免責は同梱のLibFT4222.h / ftd2xx.h / FTDI_NOTICES.txtに保持。
FTDI製品と組み合わせて使用し、ライセンス情報を変更しないという条件が適用されます。
FTDIドライバーの原配布：https://ftdichip.com/drivers/d2xx-drivers/
LibFT4222：https://ftdichip.com/software-examples/ft4222h-software-examples/

取得元はPyPIのpython-ft4222 1.13.0 Windows x64 wheelと対応ソースアーカイブ。
両者のDLLバイトが一致することを検証し、元のパッケージURLとSHA-256をbundle.jsonに記録。
同パッケージのMIT通知も保持。Python用ラッパーそのものは使用せず、追加pip依存にもしていません。
OSのUSBドライバーやMicrosoft Visual C++ランタイムは自動インストールしません。
wfview / MRRCのアプリケーションコードやバイナリーは同梱していません。
