# POWER ARCHIVE COLLECTOR 1.0

2026-12-04 / 原本収集専用・初期版（未デプロイ）

## 目的
GitHub Actions上でPythonを定期実行し、公式大会結果の公開PDF・Excel・CSV・ZIPの候補を収集する。Google Driveの既存原本と取得台帳を再利用する。統合正本には接続せず、記録の正式採用・ランキング更新もしない。

## 既存環境（今回確認済み）
- 原本収集フォルダ: https://drive.google.com/drive/folders/1XWarWJd-jqqR1kIJ_DpTNar4OHe_JgTn
- 原本サブフォルダ: https://drive.google.com/drive/folders/1f0fVHjFf6PZ1XEGkmRyClGOeUsCxMtIu
- 取得台帳.csv: https://drive.google.com/file/d/1G0UFOIZNrnOdplPrDLcgQiqcHAIcwjxQ/view
- 唯一の統合正本: https://docs.google.com/spreadsheets/d/1MUlMF6o-uq2-IRSmNWQiyKovmaqGSfm_aeVU0N0fNrE/edit （本プログラムからは書き込みも読み取りもしない）
- 保存先: 既存「原本」内の `COLLECTOR_v1_追加原本` と、原本収集フォルダ内の `COLLECTOR_v1_取得証跡`。既存フォルダ内のファイルは変更しない。

## 導入手順（スマホのブラウザ。必要ならPC版サイトを表示）

### A. Google Drive受信部を新規作成
1. https://script.google.com/ を開き、新しいプロジェクトを作成。既存のPOWER ARCHIVEを上書きしない。
2. `DriveBridge.gs` の全コードをコピーし、新規の `コード.gs` に貼って保存。
3. 関数リストから `setupCollector` を選び「実行」。自分のGoogleアカウントのDriveアクセスを許可する。実行エラーの場合はそこで止める。
4. 左の歯車（プロジェクトの設定）→スクリプト プロパティで `COLLECTOR_TOKEN` を確認し、安全な場所に控える。トークンを公開したり、チャットに貼ったりしない。
5. 「デプロイ」→「新しいデプロイ」→種類「ウェブアプリ」。実行するユーザーは自分、アクセスできるユーザーは「全員」（匿名アクセス可）を選択。発行された `/exec` で終わるURLを控える。
   - この受信口は外部から到達できるが、ランダム秘密トークンでPOSTを認証し、固定フォルダへの保存と固定台帳の読取だけを提供する。Google Drive全体を公開する設定ではない。
   - 匿名アクセスを許可したくない／アカウントの規定で許可できない場合はデプロイしない。Google Drive OAuth等の別経路が必要。

### B. GitHubに収集プログラムを置く
1. https://github.com/new で **Private（非公開）** のリポジトリ `power-archive-collector` を作成する。READMEを追加して初期化すると作業しやすい。
2. ZIPをスマホで解凍。`collector.py`、`sources.json`、`requirements.txt`、`test_collector.py`、`.gitignore`、`state/queue.json`、`.github/workflows/collect.yml` を同じ階層で登録する。
   - ブラウザの `Add file` → `Create new file` を使い、ファイル名に `state/queue.json` や `.github/workflows/collect.yml` と入力すればフォルダ階層を作れる。ZIPそのものをリポジトリに置くだけでは動かない。
   - workflowは最後に登録するか、次の秘密情報設定後に有効化する。`DriveBridge.gs` はGitHubへ置く必要はない。
3. リポジトリ `Settings` → `Secrets and variables` → `Actions` → `New repository secret` から次の2項目を登録。
   - `DRIVE_BRIDGE_URL` : A-5で発行した `/exec` URL
   - `DRIVE_BRIDGE_TOKEN` : A-4の `COLLECTOR_TOKEN`
4. `Settings` → `Actions` → `General` でActionsが実行できるか確認。状態ファイルのコミットには書き込み権限が必要（workflowには `contents: write` 指定済み）。ブランチ保護でbotのpushが拒否される場合、許可範囲を確認する。公開リポジトリへ変更しない。
5. `Actions` → `POWER ARCHIVE collector` → `Run workflow`。成功後、`state/summary.json`、`state/queue.json` とGoogle Driveの取得証跡を確認。

## 初回の合格条件
- offline tests が成功し、collect stepが実行できる。
- summary.json の `processed` が増え、`master_writes` は常に0。
- 既存取得台帳のURLは `legacy_saved_unverified` になり、既存ファイルの所在・内容の再確認前に新規取得扱いしない。
- 新規候補の `saved` が存在する場合、Driveの原本・証跡を実際に開き、URL・SHA256・ファイルIDを確認する。
- 次回実行で状態が読み込まれ、同一内容の二重保存が発生しないことを確認する。
- `review` が多数の場合は理由を確認し、制限回避やCAPTCHA突破は行わない。

## 稼働・停止
- 毎時17分（UTC基準、日本時間でも毎時17分）のスケジュール。GitHubの混雑による遅延・欠落があり得る。手動実行も可能。
- 1回最大18件、収集ループの新規開始は75秒まで、ジョブの上限4分。個別通信は別途タイムアウト。毎時実行の料金や無料枠は実行時間・プランに依存する。最初は手動で実測し、Actionsの利用量を確認してから定期実行する。
- 同じworkflowは並列実行しない。状態は非公開リポジトリに保存する。`review` は失敗理由と再試行日時を持つ。失敗が続くと再試行間隔は最大30日。種URLは原則1日ごと、子ページは7日ごと、保存済みファイルは14日ごとに再確認。
- 停止はActionsのworkflowをDisableする。Drive受信を停止する場合はApps Scriptのデプロイを無効化する。トークン漏えい時はスクリプトプロパティを再生成してGitHub Secretを更新する。

## 初期収集先と拡張
`sources.json` に登録した13入口から開始。岡山、広島（2入口）、兵庫、鳥取、JPA（3入口）、大阪、長野、IPF（2入口）、APF。正本の収集先台帳・47都道府県台帳から段階的に追加する。独立URL未確認や共有プラットフォームはページ範囲を確認してから有効化。`Goodlift` は台帳で自動抽出禁止が確認されているためブロック。各サイトの利用条件を確認し、許可された公開資料のみ対象。robots.txtを確認し、取得不能時や拒否時は回避せず保留する。robotsの取得はリダイレクト非追従で、確認不能な場合は手動確認となる。

## 仕様と未実装
- 収集候補の識別はURL・リンク文字のルールベース。結果以外の資料を誤取得したり、無題リンク・JavaScript・画像・特殊形式の結果を取りこぼす可能性がある。大会結果であることの正式判定はしない。
- 同一内容はSHA-256で確認。既存台帳に同ハッシュがあり、実ファイルもハッシュ一致なら再利用。新規ファイルはハッシュ名で保存し、元ファイル名・URL・掲載ページ・取得日時はJSON証跡で保持。同一URLでファイルが変わった場合は別ハッシュとして保存する。ただし旧コレクターとはロックを共有していないので同時取得の競合は残る。既存台帳に未登録のファイル全体に対する完全な横断重複排除は未実装。
- 既存台帳に保存済みURLがあればまず14日間スキップする。これは既存収集成果の継承であり、原本の存在・ハッシュを確認したことにはならない。
- ファイル上限12MiB、HTMLの探索深度3。未対応CDN、12MiB超、動的ページ等は手動確認または次版で対応。ZIPは展開しない。PDFはヘッダー確認のみで全ページの正常性は保証しない。
- 発見したURLの重複を防ぐが、別ページから同一URLへのリンクがある場合、最初の掲載ページを保存する。全出典網羅は次版。
- ローカル試験は9項目、Python構文とApps Script JavaScript構文チェック済み。実際のGitHub Actions実行、Drive受信、外部HTTP収集、スマホ実機の導入は未検証。正本への新規登録は0件。
