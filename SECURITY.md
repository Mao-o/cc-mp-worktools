# Security Policy

## 対象バージョン

サポート対象は **`main` の最新 commit** だけです。plugin は `plugin.json` の
`version` を bump した時点で配布されるため、修正は常に「最新版へ更新」で受け取ります。
過去バージョンへのバックポートはしません。

| 対象 | サポート |
|---|---|
| `main` の最新 | あり |
| 過去の tag / 古い installed version | なし (更新してください) |

## 報告方法

**GitHub の private vulnerability reporting を使ってください。** リポジトリの
**Security → Report a vulnerability** から非公開で報告できます。

これが使えない場合は public issue でも受け付けますが、次を守ってください:

- **実際の機密値を貼らない** (鍵・トークン・実在するアカウント名・社内パス)。
  再現に必要ならダミー値に置き換えるか、「`*.pem` を Read した」のように形だけ書く
- 影響を受ける plugin 名と version (`plugin.json` の `version`) を書く
- 再現手順は最小限で十分です。exploit の完成形は不要

## 対応方針

個人メンテナンスのプロジェクトなので SLA はありません。実際の運用は次のとおりです:

1. 受領したら内容を確認し、再現できるかを返信します
2. 再現した場合は、まず**回帰テストを追加**してから修正します (同じ穴を塞いだことを
   機械的に検証できる状態にするため)
3. 修正は該当 plugin の patch / minor リリースとして出し、その plugin の
   `CHANGELOG.md` に記載します。**どのような値が漏れ得たか**は書きますが、
   報告者の環境に由来する具体値は書きません
4. 報告者の氏名・ハンドルのクレジットは、希望を確認してから記載します

## 脅威モデルの前提 (報告前に読んでください)

この marketplace の hook は **「うっかり」を減らす予防線**であって、
**敵対的な攻撃者を止めるサンドボックスではありません**。以下は設計上の選択であり、
脆弱性としては扱いません。

### `sensitive-files-guardrail`

- 目的は **Vibe Coding 中のうっかり露出の予防**で、**敵対的バイパス対策ではありません**。
  hook を通らない経路 (利用者自身が書いたスクリプト、エンコードした間接参照、
  Claude Code 以外のツール) で機密ファイルを読めることは既知かつ想定内です
- PreToolUse hook は**コマンド文字列の静的解析**です。実行時に組み立てられる
  コマンドや解釈系を経由した参照は原理的に判定できません
- repo 同梱のパターン tier (`.claude/sensitive-files-guardrail/patterns.txt`) は
  commit された内容がそのまま効くため、**clone した repo の `!` 行が保護を弱め得ます**。
  これは「貢献者と CI で除外を共有できる」ことの裏側で、意図した trade-off です
  (利用者個人のファイルが常に上位なので個別に打ち消せます)。第三者のリポジトリを
  開くときは、このファイルの中身も差分レビューの対象にしてください

一方で、次は**脆弱性として報告してください**:

- 機密値が hook の出力 (deny reason / redaction 済みのはずの本文) に残る
- ログファイルに鍵名・パス・値が書かれる (書かない設計です)
- 通常の Read / Bash / Edit / Write 経路で、既定パターンに一致するファイルが
  検出されずに素通りする

### `cloud-account-guard`

- 目的は**アカウント誤爆の予防**で、認証情報そのものの保護ではありません。
  利用者が hook を無効化すれば検証は走りません (`CLOUD_ACCOUNT_GUARD_MODE=off`)
- Firebase の configstore などトークンを含むファイルを読みますが、使うのは
  プロジェクト識別子だけで、内容をメッセージに出しません。**ここに値が漏れる経路が
  あれば報告対象です**

### `external-ai-assist`

- この plugin は **plan 本文や `git diff` を第三者の AI CLI に渡します** (詳細は
  [README.md](README.md) の「Privacy & data flow」)。送信そのものは仕様です
- 送信内容の除外規則は「plugin が渡す差分」の範囲を絞るだけで、起動された外部 CLI が
  作業ツリー内の他のファイルを自ら読むことは防げません
- 第三者 CLI 側のデータ保持・学習利用の方針は各サービスの規約に従います。ここで
  管理できる範囲外です
- **既定で無効化されていない除外パターンの穴** (例: `.env` が除外されずに送信される)
  は報告対象です

### `verify-plugin-release`

- この hook は `gh pr create` / `gh pr ready` の前に、**repo 内のテストコードと、repo の
  設定ファイル (`.claude/verify-plugin-release.json`) の `test_command` を実行します**。
  実行に permission prompt は挟まりません。`gh pr create` を permission rule で許可して
  いる場合、それらも暗黙に実行されることになります。信頼できない repo では
  `VERIFY_PLUGIN_RELEASE_MODE=off` で無効化してください
- 目的は**リリース漏れの予防**で、PR の作成を強制的に禁止する仕組みではありません
  (環境変数で止めずに通すこともできます)
- **意図的なすり抜けへの対策ではありません。** shell の書き方をすべて静的に解析することは
  できないため、検出できない形は止める側に倒していますが、スクリプトファイル経由や
  `gh api` での PR 作成など、`gh pr create` / `gh pr ready` を通らない経路は対象外です
- 通常の書き方の `gh pr create` / `gh pr ready` で、検査が完了できないのに PR 作成が素通り
  する経路 (fail-open) は報告対象です

### `worktree-cwd-guard`

- 目的は**並列 agent のうっかりした書き換えの予防**で、意図的なすり抜けへの対策ではありません。
  行き先が変数で決まる操作は止めずに注意だけ出し、Bash のリダイレクトや `cp` / `mv` による
  書き込みは対象外です
- `bash -c` / `sh -c` / `eval` の文字列、shell 関数・alias・script ファイル、コマンド置換の中の git は
  読みません (README の「目的と限界」に列挙)。これらを使ったすり抜けは報告対象外です
- 利用者は環境変数で無効化・緩和できます (`WORKTREE_CWD_GUARD_MODE` / `WORKTREE_CWD_GUARD_ALLOW`)
- 通常の書き方の git の書き込み操作や Write / Edit で、別の checkout への書き込みが止まらずに
  通る経路は報告対象です

### `cc-devtool`

- hook は、編集された manifest のパスから決めたディレクトリを `claude plugin validate` に **argv で**渡します
  (shell を通しません)。ファイルのパスの文字列が shell のコマンドとして解釈される経路は報告対象です
- hook は block しない通知だけの hook です。validate の error / warning を伝えそこなうこと (`claude` が無い・
  時間切れのときは何も出さない) は仕様で、報告対象外です
- hook は validate を `DISABLE_TELEMETRY=1` と `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1` を足した環境で起動します。
  hook が起動する validate がこの 2 つを付けずに走る経路は報告対象です。この 2 つを付けても CLI が外へ接続する
  ことは CLI 側の挙動で、利用者の環境のまま動く同梱スクリプトの validate とあわせて、報告対象外です
- ひな形の生成と再 probe はファイルを書きます。指定したディレクトリ (再 probe は自分で作った一時ディレクトリ) の
  外へ書き込む経路、既に在る plugin のファイルに上書きする経路 (marketplace.json への entry の追記を除く)、失敗時の
  片付けで実行の前から在ったファイルやディレクトリを消す経路は報告対象です

### `humanq`

- 画面のサーバーは 127.0.0.1 だけで待ち受けます。**同じ端末で動く別のプロセス**は、
  `GET /` のページからトークンを読んで回答を書き込めます。これは前提で、報告対象外です
- 守るのは、ほかの Web サイトからの書き込み (トークン・Host の検査・CSP・`frame-ancestors 'none'`) と、
  人の回答の取り違え・二重書き込み (`qsig` の照合・送り直しの判定) です。ブラウザで開いた
  ほかのサイトから回答を書き込める経路、書き換わった問いへの回答が記録される経路は報告対象です
- 画面に出す文字列 (チケットの題・本文・問い) は textContent で描きます。HTML や script として
  解釈される経路は報告対象です

### 共通

- hook の出力は Claude Code の会話に入ります。**Claude Code 本体が Anthropic の API へ
  送ること**は、どの plugin の設定でも変えられません
- テスト fixture に含まれるダミー鍵・サンプル `.env` は**合成データ**です。実鍵では
  ないため報告不要です

## 依存関係

hook は Python 3.11+ の標準ライブラリと `git` だけで動きます (サードパーティの
Python パッケージを追加しません)。したがって依存パッケージ由来の脆弱性通知は
対象外です。
