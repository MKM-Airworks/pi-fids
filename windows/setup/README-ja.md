# Windows セミインストーラー（ZIP版）

日英の見やすい手順書は [START-HERE.html](START-HERE.html) をブラウザーで開いてください。日本語・英語の切替と印刷に対応しています。

管理PCは `Install-Manager.cmd`、表示端末は `Install-Display.cmd` を、設置に使うWindowsアカウントで「管理者として実行」します。端末専用接続ファイルは管理PCの `Prepare-Display.cmd` で発行します。詳しい準備・順序・検収・保守は手順書に記載しています。

管理PC用ZIPの `INITIAL-LOGIN.html` で初期ログイン方法を確認します。個別配布版では管理者がセットアップ時に登録され、汎用版では初回の管理画面で登録します。⑥ユーザー管理でオペレーター・管理者を追加できます。オペレーターは①・②のみ、管理者は全項目を操作できます。⑦は時刻同期・修正、⑧は監査ログです。便の更新者と変更前後、Web取り込み元・実行ユーザーを記録します。

旧未署名EXE方式は廃止しました。ZIP方式でもWindowsの実行制限が適用される場合があります。保護設定を変更せず、ブロック内容を確認してください。2026-11-29にRORのWindows試験機2台で管理アプリの新規導入・自動ログイン後の自動起動を確認しました。表示端末接続を含む設置先の検収は別途実施します。

## 初期ログインと時刻修正サービス / Initial login and OS clock helper

管理PCのセットアップは、通常権限の管理アプリに加え、認証付き時刻補助サービスを管理者権限で登録します。補助サービスはSYSTEMで起動し、保護された `Program Files/MKM/PiFidsClockService` に配置され、IPv4ループバック127.0.0.1:8801のみで待受します。認証トークンは設置時にPCごとに生成します。⑦でOS Clock Serviceが利用可能、Windows TimeがRunning、NTPが有効であることを確認します。補助サービスを導入してもOS時刻そのものは変更しません。管理PCはローカル時計を表示端末へ配信する構成です。Windows Timeの既定トリガーと遅延起動を変更して、単独PCでも起動時から配信できるようにします。

Manager setup installs the normal-user application and a separate authenticated OS clock helper. The helper runs as SYSTEM from protected `Program Files/MKM/PiFidsClockService` and listens only on IPv4 loopback 127.0.0.1:8801. Each PC receives its own token. In section 7 verify OS Clock Service is Available, Windows Time is Running and NTP is enabled. Installing the helper does not change the current time. The manager distributes its local clock to displays; standalone Windows Time triggers and delayed startup are adjusted for startup availability.

初期認証情報を含む個別配布ZIPはファイル名に `-private-` が付きます。`INITIAL-LOGIN.html` を開いて確認し、公開サイト・GitHubへアップロードしないでください。初期管理者用の設定ファイルは `initial-admin.local.json` です。アプリにはパスワードハッシュだけを保存し、端末専用接続キーやWeb受信キーは共通ZIPへ含めません。

Private kits containing initial credentials have `-private-` in the filename. Open `INITIAL-LOGIN.html` and keep the kit off public sites and GitHub. The private setup input is `initial-admin.local.json`. Installed account data stores password hashes. Terminal keys and Web reception credentials are never bundled in common kits.

```sh
python v2/deploy/build-packages.py --windows-runtime python-embed.zip --output /private/build-output --version v2-YYYYMMDD.1 --windows-initial-admin-config /private/initial-admin.local.json
```

認証情報ファイルは `username` と `password` の2項目だけのJSONを指定します。この引数は追加の非公開Windows管理PC用ZIPだけへ適用し、汎用管理PC用・表示端末用・Ubuntu用パッケージには認証情報を含めません。

The JSON must contain only `username` and `password`. The argument creates one additional private Windows manager ZIP; generic managers, displays and Ubuntu packages remain credential-free.

## 古いWindows PCの起動待ち / Slow Windows startup

表示の起動処理は、受信アプリが対象端末のデータをHTTPで返すまで待機し続けます。上流の通信が切れていても、保存済みデータで表示できます。Edgeのウィンドウが開くまで確認し、起動失敗時も同じ専用プロファイルで再試行します。タスクに起動待ちの時間制限は設けません。個人用Edgeを終了する処理はありません。ログは表示アプリ保存先の `display-startup.log` に記録し、1MBを超えると1世代保管します。

The startup worker waits for the local receiver's HTTP responses and terminal identity, including on slow cold boots. Upstream connectivity is not required for cached display. It verifies that the dedicated Edge kiosk window opens and retries failed launches with the same profile. Startup tasks have no elapsed-time limit. See `display-startup.log` in the display directory (1MB, one rotated copy).

導入アカウントでWindowsへログインする必要があります。表示後にAlt+F4で終了した場合は、意図した操作として扱い、この起動処理は再表示しません。

Windows sign-in with the installation account is required. This is a startup worker, not a permanent browser watchdog: Alt+F4 does not automatically reopen a successfully started kiosk.

接続確認だけなら導入先で `powershell -NoProfile -File .\Open-Display.ps1 -CheckOnly` を実行します。受信準備完了まで待ち、ブラウザーは開きません。

既存端末は新規インストーラーを再実行せず、更新パッケージ内の `Update-DisplayStartup.ps1` を、元の導入アカウントで実行します。起動スクリプトと画面起動タスクだけを更新し、元のファイルとタスクXMLを `startup-backup-日時` へ退避します。接続キー・便・画像・受信DBは変更しません。旧試験用 `PiFidsV2-Test` とZIP導入版 `PiFidsDisplay` に対応し、複数の導入先があれば `-Root` を明示します。更新前の確認には `-CheckOnly` を指定します。

For an existing display, run `Update-DisplayStartup.ps1` from the update package under the original installation account. It backs up and updates only the startup scripts and screen task. Connection credentials and operational data are preserved. Both legacy test and ZIP-installed displays are supported. Use `-Root` if more than one installation exists, or `-CheckOnly` to validate without changing the installation.

## 配布ZIPの作成

Windows用の検証済みPythonランタイムZIP（`runtime/` 配下のみ）と、tzdataを導入したビルド環境を用意します。

```sh
python Build-Payload.py --runtime windows-runtime.zip --output PiFids-Semi-Setup-Windows-x64.zip
```

ビルダーはアプリ・セットアップ・日英HTML手順書・タイムゾーンデータをまとめます。認証情報・端末接続ファイル・運用DBを配布ZIPへ含めません。

## MKM Flight Web — 自動／手動

①のWeb欄で管理者がモードを選択して保存します。初期設定は手動。連携には別途契約・接続設定が必要です。接続状態と確認日時、最終受信・Web公開日時を表示します。自動では画面を閉じても毎分確認し、新しい配信・運航日の便を受信・公開します。同じ配信・運航日は再公開しません。通信・認証・検証失敗や対象期間外では最後の公開を保持します。未公開の手動変更があれば確認・公開を待ちます。同一運航日の遅延・ゲート・実績時刻などは再取り込みでも保持します。自動処理も監査ログに記録します。

An administrator chooses Manual or Automatic reception & publication in section 1. Manual is the default. A separate subscription and connection settings are required. Automatic mode checks every minute even with the browser closed and publishes new versions or service dates. Repeated versions are not republished. Connection, credential, validation or applicability failures preserve the last published data. Unpublished manual edits pause publication until reviewed and published. Same-day local operational overrides are preserved. Automatic changes are audited.

## 監査ログの保存期間 / Audit retention

⑧監査ログで管理者が24・72・168・720時間を選択して保存します。初期値は72時間（3日）。管理画面を閉じても毎分確認し、期限を超えた記録を自動削除します。設定保存時にも期限超過分を削除します。削除した記録は復元できません。

In section 8, administrators select 24, 72, 168 or 720 hours. The default is 72 hours (3 days). Expired records are deleted every minute even with the browser closed, and when settings are saved. Deleted records cannot be restored.

## 便一覧の表示言語 / Flight board languages

③端末の設定でフライト情報表示の端末を選び、言語を追加し↑↓で順序を変更します。英語→日本語、英語→日本語→中国語（簡体・繁体）などを端末ごとに保存できます。切替間隔は3〜60秒（初期8秒）。初期順序は英語→日本語です。見出し・全便の言語を同時に切り替え、便ごとの従来言語指定は使いません。

In section 3, select a flight board terminal, add languages and reorder with ↑/↓. Each terminal rotates its headings and all flights together, for example English → Japanese → Chinese (Simplified or Traditional). The interval is 3–60 seconds (default 8), with English → Japanese as the default. Previous per-flight language overrides are no longer used for display.

## 時間指定とDefault画像 / Scheduled signage
②で端末の画面・開始・終了を設定します。時間外は③のDefault画像へ戻ります。日付未指定は毎日、日付指定はその日だけ。空港現地時刻で開始を含み終了を含みません。初期画像は犬付きMKMロゴです。
In section 2 set each terminal's layout and time window. Outside the window, section 3's default image appears. A blank date repeats daily; a date runs once. Airport local time, start inclusive/end exclusive. Initial default: MKM dog logo.
