# Pi-FIDS V2 — 試験版 / Preview

空港の便一覧とチェックイン・ゲート案内を管理・表示するシステムです。
V2の開発・導入資料はこのブランチ `develop/v2` にまとめています。

Airport flight boards and check-in/gate signage management. V2 development and setup documentation are on `develop/v2`.

## 導入・ダウンロード / Setup & downloads

- **[最新版ZIP・配布ページ / Releases](https://github.com/MKM-Airworks/pi-fids/releases)**
- **[日英セットアップ手順書 / Japanese & English setup guide](v2/deploy/windows/setup/START-HERE.html)** — ZIP展開後、`START-HERE.html` をブラウザーで開いてください。言語切替・印刷に対応しています。Download/extract the ZIP and open `START-HERE.html` in your browser.
- [Windowsセットアップの概要 / Windows setup overview](v2/deploy/windows/setup/README-ja.md)
- [V2の概要 / V2 overview](v2/README.md)

## オペレーター用 / For operators

- [Quick Guide 日本語](v2/docs/operator-quick-guide-ja.md)
- [Operator Quick Guide English](v2/docs/operator-quick-guide-en.md)
- [更新内容・検証範囲 / Release notes and validation](v2/docs/release-20261207.md)

## V2でできること / Features

- 管理PCから出発・到着便一覧、ロゴ、カウンター・ゲート画像を管理
- 登録済み表示端末の一覧・表示切替・設定変更・削除
- 表示端末のローカル受信、保存済み画面、Edge Kiosk表示
- 管理者・オペレーターのログインと権限管理（③以降は管理者のみ）
- 便の更新者・変更前後とMKM Flight Web取り込みを記録する監査ログ
- Windowsログイン後の自動起動と管理PCへの時刻同期
- 設置空港の3レターコード・IANAタイムゾーンを指定

Flight boards, airline logos, counter/gate signage, registered terminal management, local display receivers, cached screens, Edge kiosk, startup after Windows login, and time synchronization. Configure a three-letter airport code and IANA time zone for each installation.

## 現在の状態 / Status

**V2配布版 v2-20261207.1。ROR実機で確認した表示・通信復帰・USB導入の修正を統合しています。新しく再構築した配布物の現地導入検収は別途実施してください。** 現在稼働している試験環境への上書き導入には使わないでください。Windows用の配布はZIP形式のセミインストーラーです。旧未署名EXE形式は廃止しました。

**V2 distribution v2-20261207.1 consolidates ROR-verified display, recovery and USB-setup changes. Complete site installation acceptance separately for newly rebuilt kits.** Do not install over the existing working trial environment. Windows distribution uses ZIP setup; the previous unsigned installer EXE has been retired.

端末専用接続ファイル・運用認証情報・運用DBは公開配布物やGitへ含めません。設置担当者向けの非公開Windows管理PC用ZIPだけに、別途指定した初期管理者情報を組み込めます。ファイル名の `-private-` と `INITIAL-LOGIN.html` を確認し、公開版と区別して保管します。MKM Flight Webの利用権限・接続設定は別途必要です。

Terminal credentials, operational secrets and databases are excluded from public distributions and Git. A separately built private Windows manager kit can provision an initial administrator from a private input file. Keep kits marked `-private-` separate from public downloads and read `INITIAL-LOGIN.html`. MKM Flight Web permissions and connection settings are separate.

## ブランチ / Branches

- `develop/v2`：V2の開発・試験版。既定ブランチ / V2 development and preview; default branch.
- `main`：従来版。V2はまだマージしていません / Legacy version; V2 has not been merged here.

## Renderの用途 / Render usage

RenderはMKM社内開発、デモ、ユーザーガイドなどの資料作成専用です。現地の管理PC・配信先としては使用しません。現地IP、端末接続設定、認証情報はGoogle Driveの管理資料で別途管理します。

Render is used only for MKM internal development, demonstrations and documentation preparation. It is not an airport production manager or display-feed source. Site addresses, terminal connection settings and operational credentials are managed separately in Google Drive.

### December ROR field baseline

The [19 December field record](v2/docs/release-20261219.md) covers manager changes, display preparation and outstanding field acceptance.
