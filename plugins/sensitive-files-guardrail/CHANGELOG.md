# Changelog

## Unreleased (PR 6, 1.0.0 予定)

PR 6 (REVIEW_TASKS_2026-05-06.md の最終 PR) の **未着手分** のみを列挙する。
E5 (json/toml/yaml の value status 拡張) は **0.14.0 で出荷済み** (commit 3189d907 は
tag `v0.14.0` に含まれる) で、0.19.1 まで本節に置かれていた記述は `## 0.14.0` の
「補遺」へ移した。**E6 (Edit/Write の意図汲み取りメッセージ拡張) は 0.20.0 で
出荷済み**で、記述は `## 0.20.0` へ移した。plugin 名
`sensitive-files-guardrail` は維持 (0.14.0 で結論済み。内部呼称の統一 rename は
commit 52113a1 で完了)。

- **D1** (docs 整理) — 未着手。0.19.1 時点の再見積り (docs は計画時の 2 倍超に
  膨張、REVIEW_TASKS の plugin 外退避と CHANGELOG の archive 化に分割) は
  `docs/REVIEW_TASKS_2026-05-06.md` の 2026-08-23 節を参照。
  公開の保守者ガイド (`docs/MAINTAINING.md`) の新設だけは 0.19.1 で先行した
- **D2** (tests 整理) — **0.33.0 で着手**。目標を「件数削減」から「同型ケースの
  subTest 化で重複を畳む (格子点は増やす)」に再定義し、`ask_or_allow` 系 6 クラスを
  `AskOrAllowMatrix` 土台へ畳んだ (メソッド 55 → 12 / 格子点 55 → 216。0.33.0 の
  記録の「180」は 5 mode で数えた誤りで、土台は当初から 6 mode を回していた)。
  当初の数値目標 (≈500 件) は**廃止**する — 形状カバレッジを削る危険があり、
  過去の重大不具合 3 件は「件数では見えない入力形状の空白」が原因だったため。
  **0.36.3 で `test_bash_handler.py` の判定だけを見るテストの大半を畳んだ**
  (`DenyMatrix` / `AllowMatrix` を足し、28 クラスの 241 件をメソッド 397 → 225 に。
  畳んだ範囲の格子点 453 → 1,908)。残りは、判定だけを見るテストのうち今回の形 (1 行判定・mode 違いの対・
  定数列のループ) に当たらなかったもの (表を default / auto の 2 mode か 5 mode で回すループなど。
  `TestGrepPatternPositional` / `TestOptionValueNotPath` / `TestRecommendedRemedyAllow` など 16 クラス 62 件。
  cwd にファイルを置くものを含む)。**他のファイルの同型群は 0.36.4 で畳んだ** (15 ファイル 35 クラスの
  209 件をメソッド 40 件の表と subTest に。テスト件数 1,389 → 1,221)。見送ったのは
  `test_npmrc_gate.py::TestAuthLineDetection` の 3 件 (docs と 1 対 1 で読める形にしてある)、
  `test_e2e.py::TestE2EDotenvInfoPathsKeepVerdictAndEnvelope` の 3 件 (1 行で共通の helper を呼ぶだけ)、
  クラスを跨ぐ同型群
- 上記完了後に `.claude-plugin/plugin.json` を 1.0.0 に bump し、本セクションを
  `## 1.0.0` として cut する

## 0.36.13

**テスト整理 (挙動の変更なし)。`TMPDIR` が git repo の中にあるとき、「repo の外」を前提にする 5 件が落ちていたのを直す (patch bump)。**

- check-sensitive-files の `test_checker.py` 3 件 (`test_false_outside_repo` / `test_non_git_dir_is_none` /
  `test_non_repo_cwd_stays_silent`) は、tmp の親を指す `GIT_CEILING_DIRECTORIES` を設定して git の探索を止める。
  天井は探索の対象 (cwd) の親でないと効かないので、tmp 自身ではなくその親にする
- redact-sensitive-reads の 2 件 (`test_no_git_dir_found_returns_none` /
  `test_deny_reason_without_root_is_basename_only`) は、project root を stat で上へ遡る実装で、遡りの上限を
  指定する手段が無い。tmp の祖先に `.git` があるときは明示的に skip する (`skip_if_git_dir_above`)
- 製品コードは変えない。`TMPDIR` が repo の中でも外でも、両 suite が green (後者は repo の中で skip 4 件)

## 0.36.12

**Grep の `glob` が除外の指定 (`!.env`) だけのときと、文字列全体の読みが除外の片だけで機密名に当たるとき (`a.txt,!.env`) に、全 mode で deny していた誤判定を直す。除外の案内が `!!.env` を勧めることも無くなる (patch bump)。**

- ripgrep の `--glob '!.env'` は `.env` を検索から外す指定で、検索対象を足さない。0.36.9 から `!` で始まる片は
  片としては判定していなかったが、0.36.8 の読みを残すために和に入れている「文字列全体を 1 つの名前として読む判定」が
  `!.env` を `*.env` に当たる名前と読み、`!.env` 単独・`a.txt,!.env`・`!**/.env`・`!x.pem` を全 mode で deny に
  していた。deny の文面は文字列全体を名指すので、除外の案内は `!!.env` を勧めていた。0.34.0 からあり、退行ではない
- 全体の読みが deny で、片が全部除外のとき、または除外の片だけで当たるとき (除外の片のどれかが単独で機密名に
  当たり、除外の片だけを並べた文字列 (`a.txt,!.env` → `!.env`) でも全体の読みが当たる) は、除外の片をその直前の
  区切りと一緒に除いた文字列 (`a.txt,!.env` → `a.txt`、`!.env` → 空) で全体の読みをやり直し、その結論を採る。
  空なら名前として判定しない:
  - 除いても当たる形 (`credentials,!x.pem,a.json` → `credentials,a.json` が `credentials*.json` に当たる) は deny
    のままで、deny の文面と除外の案内は除いた後の形を名指す。除いた後の形は `!` で始まらないので、案内が `!!` を
    勧めない (`!x.secret,credentials,a.json` は 0.36.11 で `!!x.secret,credentials,a.json` を勧めていた)
  - それ以外の deny は読み直さず、判定も文面も 0.36.11 と同じ。除外の片を単独で読んでも当たらず、除外でない片
    との連結でだけ当たる形 (`credentials,!x.json` が `credentials*.json` に、`.env.example,!node_modules` が末尾の
    `.example` を失って `.env.*` に当たる。除外の片の無い `credentials,x.json` / `.env.example,a.txt` と同じ
    deny) と、機密名の除外の片はあっても除外の片だけの文字列では当たらない形 (`credentials,!x.pem,!x.json`。
    全体の deny は上と同じ連結で起きている)。この形で glob が `!` で始まるもの (`!{.env, }`) は、0.36.11 と同じく
    文面が glob 全体を名指し、案内が `!!` を勧める
  - 外すのは deny だけ。全体の読みが ask の形 (`!*.py` / `a.txt,!*.py` / `!.env*`) と、除外の片を含まない glob の
    判定・文面は 0.36.11 と同じ
- 0.36.11 と判定が変わる入力: `!` で始まる片 42 種とそれ以外の片 45 種を空白・カンマの組み合わせで 1〜4 個並べた形と、
  `!`・区切り・波括弧を多めに含む文字のランダム列の計 123,437 の glob を旧版と新版に流した:
  - 旧 deny → 新 allow が 7,386 件、旧 deny → 新 ask (auto では allow) が 632 件 (`*.py,!sub/.env` のように、
    残りの片が ask の形)。片が全部除外の形が 4,063 件、除外の片が単独で機密名に当たる形が 3,955 件で、
    どちらでもない形は 0 件
  - 利用者の patterns.local.txt (`.env` の除外を含む) を置いても同じく、片が全部除外 4,027 件・除外の片が単独で
    機密名 3,727 件・どちらでもない 0 件
  - 判定が強くなる向き (旧 allow → 新 ask / deny、旧 ask → 新 deny) は 0 件。handler の例外は旧新とも 0 件
  - 判定が同じで文面が変わったのは 25 件で、どれも除外の片だけで当たり、除いても deny のままの形 (文面が除いた
    後の形を名指す)。開示 note の有無の差は 0 件
  - `path` が機密名の symlink・特殊ファイルなどで判定できない (`path` 単独で ask。bypassPermissions は deny)
    とき、`glob` が除外の片だけで当たる形 (`!.env` / `a.txt,!.env`) は、0.36.11 の deny から `path` 単独と同じ
    判定になる。ripgrep は明示したファイルに `--glob` の除外を当てない (rg 16.0.0 で実測) ので、0.36.11 の deny
    は除外の片を名前として読んだ結果だった。連結でだけ当たる形 (`credentials,!x.json`) は 0.36.11 と同じ deny
- rg 16.0.0 の実測: 旧 deny → 新 deny でない 8,018 の glob を、Claude Code と同じく片ごとの `--glob` で
  `--hidden` の有無と `.gitignore` (`.env` と `*.pem`) の有無の 4 通りで流し、返るファイルがどれも「除外の片を
  除いた文字列の片だけで検索したとき」の部分集合だった (除いた後が空なら `--glob` の無い走査、つまり
  ディレクトリ走査から除外した名前を引いたもので、`.env.local` / `credentials.json` などの機密名のファイルは
  ディレクトリ走査と同じく返る。ディレクトリ走査は 0.34.0 から allow)。`!.env` と `a.txt,!.env` は 4 通りとも
  `.env` を返さない。fixture は機密の名前の一式と、各 glob・片・片から `!` を外した形を名前にしたファイル
- テスト: `tests/test_grep_handler.py::TestGrepGlobExclusionsOnly` (11 件。読み直しの片が片の判定と同じ分け方で
  あること、連結でだけ当たる形が 0.36.11 と同じ deny であること、`path` が判定できないときの判定を含む)。
  `TestGrepGlobSplitLikeCli::test_exclusion_pieces_do_not_deny` の `!.env` / `a.txt,!.env` の期待を deny から
  allow に変え、`credentials,!x.json` を deny の期待に足した

## 0.36.11

**Windows で、Grep の `path` の Git Bash の表記 `/c/...` を、Claude Code と同じく `C:\...` に読み替えてから判定する。`/c/Users/<名前>/proj/.env` は存在しないパスとして全 mode で allow になり、機密ファイルの一致行が返りえた (patch bump)。**

- Claude Code (2.1.334) は Windows で、Grep の `path` の前後の空白を落とした後、`/` + 英字 1 文字 + `/` で始まれば
  ドライブ文字を大文字にし、残りの `/` を `\` にしてから検索する (本体の読み。Windows の実機では未実測)。0.36.10
  までの hook は `/c/...` のまま判定し、存在しないパスとして allow していた。0.36.7 以前も同じで、退行ではない
- hook は `core/safepath.py` の `expand_like_cli` で同じ読み替えをしてから判定する:
  - 読み替えるのは Windows (`os.name == "nt"`) だけ。macOS / Linux の CLI は読み替えないので、判定は 0.36.10 と同じ
  - 英字は ASCII だけ (CLI の正規表現は unicode フラグの無い大文字小文字無視で、ASCII の英字にしか当たらない)。
    `/c` (後ろの `/` が無い)・`/cygdrive/c/...`・`//c/...` は CLI も読み替えない
  - deny の文面の `matched_target` と除外の案内は、読み替えた後の `C:\...` で出す
- README の既知の制限 4 から、Grep の `/c/...` を読み替えない旨を外した (Bash の operand の `/c/...` を
  ドライブ path と読まない制限は残る)
- 0.36.10 と判定が変わる入力:
  - macOS (POSIX) で旧版と新版に同じ 708 の Grep の入力 (`/c/...`・`/C/...`・`/cygdrive/c/...`・`//c/...`・
    空白付き・ASCII でない英字・相対・絶対・`~` の 45 の path × 5 つの glob × 3 mode と、0.36.8 の比較の 33 入力) を
    流した: 出力の差は 0 件 (判定・文面・開示 note の有無とも。開示 note は旧新とも 56 件、handler の例外は旧新とも 0 件)
  - Windows では `/c/...` の形が `C:\...` と同じ判定になる。0.36.10 は `/c/...` を今のドライブの `\c\...` として
    判定していたので、そこに機密名の通常ファイルがあると旧 deny → 新 allow になりうる (symlink・特殊ファイル・lstat が
    失敗する entry なら旧 ask、bypass では旧 deny → 新 allow)。旧版が deny / ask を返すのは今のドライブの `\c\...` に
    何かがあるときだけで、それ以外の入力は旧 allow → 新 deny / ask の向きにしか動かない。Grep が検索するのは `C:\...`
    の側なので、新版の判定は Grep が検索するパスを `C:\...` で書いたときと同じ
- テスト: `tests/test_safepath.py::TestExpandLikeCliGitBashDrive` (3 件。文字列の変換は `windows` を明示して
  どの OS でも見る) と、Windows でだけ走る `tests/test_grep_handler.py::TestGrepPathGitBashDriveOnWindows`
  (2 件。配置の形 (symlink・hard link・ディレクトリ・無い・大文字小文字違い) ごとに、Git Bash の表記が
  ドライブ文字の絶対パスと同じ応答になる) を足した。Windows の CI では未確認で、macOS では Windows の読みの
  模擬 (`PureWindowsPath`・`windows` の既定・`os.name` を差し替え、ドライブ C: を `/` に見立てる) で通ることと、
  読み替えを外すと落ちることを確かめた。redact 1,302 → **1,307** (macOS では 2 件 skip)

## 0.36.10

**Grep の `glob` の片を、ripgrep と同じくバックスラッシュのエスケープを解いた形でも判定する。`\.npmrc`・`.np\mrc`・`id_rs\a` は全 mode で allow、`*\.env`・`\.env*` は ask (auto で allow) になり、機密ファイルの一致行が返っていた (patch bump)。**

- ripgrep は macOS / Linux で glob の `\x` を「x そのもの」と読む (rg 16.0.0 実測: `--glob '\.npmrc'` /
  `'.np\mrc'` / `'id_rs\a'` は gitignore 済みの `.npmrc` / `id_rsa` を、`'*\.env'` / `'\.env*'` は `.env` を
  返した)。0.36.9 までの hook はバックスラッシュを名前の 1 文字として読んでいた。`\.env` / `server\.pem` は、
  既定の `*.env` / `*.pem` の `*` がバックスラッシュに一致して、たまたま deny だった。0.36.8 以前からの挙動
- 実測 (CLI 2.1.334。nested の claude を `--tools Grep` と auto で起動し、`.env` / `.npmrc` を gitignore した
  git repo の root で、`path` 無しで検索した。hook にはバックスラッシュ 1 つのまま届いた):
  - 0.36.9: `\.npmrc` / `.np\mrc` は `.npmrc` の、`*\.env` / `\.env*` は `.env` の一致行が返った (CLI が使う
    ripgrep も単体の rg と同じくエスケープを解く)
  - 0.36.10: 4 形とも、エスケープの無い形 (`.npmrc` / `*.env` / `.env*`) と同じ deny になった
- hook は `handlers/grep_handler.py` の `_unescape_like_rg` で、CLI が ripgrep に渡す片ごとにエスケープを解いた
  形を作り、0.36.9 までの判定を解いた形と解く前の形の両方に当てて、強い方を採る:
  - 解くのは `*?[]{},\` 以外の文字の前のバックスラッシュだけ。これらの前を解くと、literal だった文字が
    ワイルドカード・波括弧・文字クラスとして読まれ、ripgrep より広く読む (`\*.env` は `*.env` という名前だけを
    検索する)。その前のエスケープは 0.36.9 と同じ読み
  - `[...]` の文字クラスの中は解かない (ripgrep もクラスの中のバックスラッシュをエスケープと読まない。
    `[\!a]env` は `\` / `!` / `a` のどれか + `env` で、`.env` を検索しない)
  - Windows は解かない (バックスラッシュはパスの区切り。Windows の ripgrep の読みは未確認で、0.36.9 と同じ読み)
  - deny の文面の `matched_target` と除外の案内は解いた形を名指す (`\.npmrc` は `.npmrc` 単独と同じ文面)。
    解いた形では当たらず解く前の形で当たったときは、解く前の形を名指す
- 0.36.9 と判定が変わる入力 (旧版と新版に同じ入力を流した。エスケープを含む glob 25,809 個 × 2 seed と、
  0.36.9 の比較に使った 51,183 個の glob を、それぞれ 2 つの rules (既定 / repo の patterns に `!.env` と空白・
  カンマを含む rule を足したもの) × 2 mode (default / auto) で):
  - 旧 allow → 新 deny、旧 ask → 新 deny の 9,120 件は、どれも「CLI が渡す片のエスケープを解いた形」が 0.36.9
    でも単独で deny になる形 (literal 7,220 件 / ワイルドカード 1,900 件)
  - 旧 deny → 新 allow / ask と、旧 ask → 新 allow は 0 件 (解く前の形の判定も和に入れているので、構造として
    起きない)。判定が同じで開示 note の有無が変わった入力も 0 件 (auto で note 付きの allow が deny に
    変わった 2,437 件は note が消える)
  - エスケープを含む glob の 1 seed 分 (空の片だけのものを除く 25,801 個) で、CLI と同じ片を `--glob` で
    ripgrep に渡したとき、機密名のファイルが返るのに hook が全 mode で allow だった glob は
    414 → 0 件。`.env` / `.envrc` が返るのに deny でなかった glob は 378 → 34 件で、残りはエスケープと関係の
    無い既知の読みの違い (`[^a]env` の `^` の否定 30 件、`{` を含む文字クラス 3 件、波括弧の中の `\{` 1 件)
- 時間: バックスラッシュを含む片は 2 回判定するので、その片だけの glob は約 2 倍 (11 万字で 0.19 秒 → 0.39 秒)。
  閉じていない `[` が多い片は 0.36.9 から長さの 2 乗で伸び (fnmatch の変換)、2 回判定する分だけ 2 秒に届く長さが
  短くなる (`[\a` の繰り返し 2.4 万字で 1.3 秒 → 2.3 秒)
- README の既知の制限の「ディレクトリ走査」の項に、サブディレクトリを `path` に渡した Grep は root の
  `.gitignore` を効かせずに gitignore 済みのファイルの行を返すことを書いた (CLI 2.1.334 で実測。判定は変えない)

## 0.36.9

**Grep の `glob` を、Claude Code が ripgrep に渡すのと同じ片に分けてから判定する。`*.txt,.env`・`*.py .env`・`.env `・`.npmrc,` で、機密ファイルの一致行が返っていた (patch bump)。**

- Claude Code (2.1.334) の Grep は `glob` を空白で分け、`{` と `}` を含む片は波括弧の外のカンマで、それ以外の
  片はカンマで分けて、片ごとに `--glob` を ripgrep に渡す。0.36.8 までの hook は文字列全体を 1 つの glob として
  判定していた:
  - `*.txt,.env`・`*.py .env`・`*.{txt,py},.env` は ask (auto / bypass では allow)
  - `.env `・` .npmrc`・`.npmrc,`・`a.txt,.npmrc`・`server.pem ` はどの rule にも当たらず、全 mode で allow
- 実測 (CLI 2.1.334。nested の claude を `--tools Grep` と auto で起動し、`.env` / `.npmrc` を gitignore した
  git repo の中で検索した):
  - 0.36.8: 上の形はどれも hook を通り、`.env` / `.npmrc` の一致行が返った。明示した `--glob` は `.gitignore`
    を上書きする。リポジトリの root を走査する Grep (`path` 無し / `.`) は gitignore 済みの `.env` を返さなかった
    ので、この形はディレクトリ走査より露出が大きい
  - 0.36.9: 同じ形は `.env` / `.npmrc` 単独と同じ deny になった
- hook は `handlers/grep_handler.py` の `_split_like_cli` で CLI と同じ分け方をし、片ごとに 0.36.8 までの判定を
  当てて、最も強い結論 (deny > ask > allow) を採る:
  - 空白は JavaScript の `\s` の集合 (`trim` と同じ 25 文字)。Python の `\s` だけにある U+001C〜U+001F / U+0085
    では分けない
  - 波括弧を含む片では、エスケープ (POSIX はバックスラッシュと次の 1 文字、Windows は `\,` だけ) と `[...]` の
    中のカンマを区切りに数えない。CLI と同じくプラットフォームで切り替える
  - CLI の分割処理を JavaScript のまま走らせた出力と、51,183 個の glob (POSIX と Windows の両方) で一致した
  - 文字列全体を 1 つの glob としたときの deny も和に入れる。片では当たらないのに全体では当たる形
    (`credentials,a.json` が `credentials*.json` に当たる) は、CLI の片では検索されないが deny のまま残す
    (0.36.8 の deny を外さない)
- deny の文面の `matched_target` と除外の案内は、当たった片を名指す (`*.txt,.env` は `.env` 単独と同じ文面。
  文字列全体だと `!*.txt,.env` という効かない除外を案内する)
- lenient allow の開示 note の絞り (空白でしか分けない) は、文字列全体で載らなかったときだけ、CLI の片を並べて
  絞り直す (`*.pem,*.py` にも `*.pem` と同じく載る。0.36.8 で載っていた note は消えない)。判定は変わらない
- 0.36.8 と判定が変わる入力 (旧版と新版に同じ入力を流した。手書きの 64 形 × 2 つの rules (既定 / repo の
  patterns に `!.env` と空白・カンマを含む rule を足したもの) × 3 mode × 5 つの `path` で 1,920 件、加えて
  機械生成した 51,183 個の glob × 2 つの rules で 102,366 件):
  - 旧 allow → 新 deny が 284 件 / 3,576 件、旧 ask → 新 deny が 106 件 / 22,485 件。どれも、CLI が渡す片
    (`!` で始まる片を除く) のどれかが 0.36.8 でも単独で deny になる形 (`.env `・`*.txt,.env`・`*.txt,*.env`・
    `*.py,{.e,x}nv` など)
  - 旧 deny → 新 allow / ask と、旧 ask → 新 allow は 0 件 (全体の読みの deny と pause を和に入れているので、
    構造として起きない)
  - `!` で始まる片を除外として読み、CLI が渡す残りの片ごとに 0.36.8 の判定を当てた結果と比べると、新版のほうが
    弱い入力は 0 件。強い入力は 40 件 / 4,105 件で、どれも全体の読みが残す 0.36.8 と同じ判定 (`credentials,a.json`、
    バックスラッシュのエスケープ `\{.env,x\}`、前後の空白で既定の除外 `!*.example` が外れていた
    `.env.example\t`、`!.env` 単独の deny、`a.txt,!*.py` の ask など)。`!` の片も名前として読む比較では、
    `*.py,!.env` などの 6 件 / 541 件で新版のほうが弱い (0.36.8 と同じ判定)
  - `!` で始まる片 (ripgrep の除外。検索対象を足さない) は片としては判定しない (`*.py,!.env` は 0.36.8 と同じ
    ask)。文字列全体の読みは残すので、`!.env` 単独は 0.36.8 と同じく deny
- 時間は片の数と、片ごとの波括弧の分岐の数に比例する: 波括弧の無い片では 15 万字 (1.6 万片) で 0.2 秒前後
  (0.36.8 は 0.1 秒前後)。分岐 64 の波括弧を持つ片を並べると 9.3 万字 (3,000 片) で hook 全体 1.2 秒、15.5 万字で
  1.9 秒 (0.36.8 は文字列全体が波括弧の上限を超えて即 ask)。どちらもうっかりで書く長さではないので上限は置かない
- テスト: `tests/test_grep_handler.py::TestGrepGlobSplitLikeCli` (11 件) を足した。分け方の表 (33 行、POSIX と
  Windows) は CLI の分割処理の出力から取った。0.36.8 の判定に戻すと落ちる。redact 1,285 → **1,296**

## 0.36.8

**Grep の `path` を、Grep が実際に検索するパスに展開してから判定する。`~` 始まりや前後に空白の付いた path で、機密ファイルの一致行が返っていた (patch bump)。**

- Claude Code は Grep の `path` を、モデルが書いたままの文字列で hook に渡し、実行時に `~` / `~/` をホームに
  展開し、前後の空白を落としてから検索する。0.36.7 までの hook はその文字列をそのまま cwd に結合し、存在しない
  パスとして allow していた。`~/keys/server.pem`・`" /abs/dir/.env"`・`"/abs/dir/.env "` などで、機密ファイルの
  一致行がそのまま返っていた
- 実測 (CLI 2.1.334、nested の claude を `--tools Grep` で起動し、hook に届く入力を記録する hook と並べた):
  - Grep: hook に届いた `path` はモデルが書いたまま (`~/<dir>/keep.pem`・`" <abs>/notes.txt"`・
    `"<abs>/keep.pem "`)。Grep はホームと空白を除いたパスを検索し、一致行を返した。cwd に `~` という名前の
    ディレクトリを置いても、検索されたのはホームの側だった
  - Read / Edit / Write: `file_path` は `~` を展開し空白を除いた絶対パスで hook に届く。この食い違いは Grep だけ
- hook は `core/safepath.py` の `expand_like_cli` で CLI と同じ範囲の展開をしてから判定する:
  - 前後の空白を落とす。集合は JavaScript の `trim` と同じ 25 文字 (Python の `str.strip()` が落とさない
    U+FEFF を含み、`str.strip()` だけが落とす U+001C〜U+001F / U+0085 は落とさない)
  - `~` 単独と `~/` 始まりだけをホームに展開する。`~user` は CLI と同じく展開しない (cwd 相対)
  - ホームは CLI と同じ場所を使う。CLI (Bun の `os.homedir()`) は `HOME` が空でも未設定でも passwd のホームを
    返すが、Python の `expanduser` は空の `HOME` で `/` を返すので、空のときは passwd を直接引く。passwd も
    引けないときは展開せず、0.36.7 と同じく cwd 相対の `~` として読む (`/` に倒すと、空の `HOME` だけを理由に
    旧 deny が allow に変わる)
  - CLI が最後にかける Unicode の NFC 正規化は写さない (project root との比較が文字列なので、NFD の
    ディレクトリ名の下で path 形 rule の照合が外れる。ASCII の名前には影響しない)
  - Windows で CLI が `/c/...` を `C:\...` に読み替えて検索する処理は写さない (未対応。README の既知制限 4。
    0.36.7 と同じく、存在しないパスとして allow する)
- deny の文面の `matched_target` と除外の案内も、展開後のパスで出す (空白付きのままだと、案内の basename に
  空白が残っていた)
- 0.36.7 と判定が変わる入力 (旧版と新版に同じ 33 の Grep の入力を流した): 旧 allow → 新 deny が 15 件、
  旧 allow → 新 ask が 1 件、旧 ask → 新 deny が 1 件 (どれも `~` 始まり・空白付きの path が機密ファイルを指す形)。
  旧 deny → 新 allow は、この 33 入力では 1 件 (cwd に `~` という名前のディレクトリがあり、ホームには同じ
  ファイルが無い形 `~/x/.env`) で、入力の外にも同じ向きの形があと 2 つある (マージ前レビューの指摘で確かめた):
  前後に空白を持つ名前のファイルやディレクトリが cwd に実在し、空白を除いた名前は無い形 (`"x/id_rsa "`・
  `" x/.env"`・`" x.env"`) と、cwd の文字どおりの `~` の下はファイルで、ホームの側は同じ名前のディレクトリの形
  (ディレクトリの走査として allow。そのディレクトリを絶対パスで書いたときと同じ)。どれも Grep は `~` の展開と
  空白の除去をした後のパスを検索するので、旧版は Grep が読まないファイルを見て止めていた。新版の判定は、Grep が
  検索するパスを絶対パスで書いたときと同じ
- テスト: `tests/test_grep_handler.py::TestGrepPathAsCliExpands` (11 件) と
  `tests/test_safepath.py::TestExpandLikeCli` (2 件)・`TestExpandLikeCliWithoutHome` (3 件) を足した。
  `~` 始まり・空白付きの書き方を、配置の形 (通常のファイル・symlink・hard link・ディレクトリ・無い・
  大文字小文字違い・symlink のホーム) ごとに絶対パスと同じ応答になることで見る。`HOME` が空・未設定のときの
  展開 (passwd は偽の値に差し替える) と、NFC を写さない判断 (NFD の名前の project root の下で path 形 rule が
  効くこと) も固定する。0.36.7 の判定に戻すと落ち、展開後のパスを NFC にしても落ちる。redact 1,269 → **1,285**

## 0.36.7

**ログ・ローテーションの lock・Stop の報告済み集合 (stop-ack) とその一時ファイルも、通常のファイルだけを使う。どれかが FIFO でも hook が止まらずに判定を返す (patch bump)。**

- 0.36.5 (git の pointer) と 0.36.6 (patterns) で直したのと同じ型が、hook が読み書きする自分のファイルに
  4 つ残っていた。どれも FIFO だと open が相手 (書きなら読み手、読みなら書き手) を待って戻らず、hook が
  Claude Code の hook timeout で打ち切られていた (打ち切られた hook の出力は捨てられ、ツール呼出は検証
  されずに通る。Stop は block が届かない):
  - ログ (既定の `~/.claude/logs/redact-hook.log` か `SFG_LOG_PATH` の先): ログを書く呼出 (Read の deny・
    Bash の分類など) の hook が止まっていた
  - ローテーションの lock (`<log>.lock`): 閾値 (5MB) を超えたログに書く呼出の hook が止まっていた
  - 自分の session の stop-ack の state (`~/.claude/sensitive-files-guardrail/stop-ack/<session_id>`):
    Stop hook が止まっていた。GC の「自分が書いた形か」の読みも同じ読みだった (GC は先に `is_file()` で
    通常のファイルに絞っているので、実際には止まらない)
  - stop-ack の一時ファイル (`.<session_id>.tmp`): block を送出した後の保存で止まり、送出した block も
    捨てられていた
- 開き方を `hooks/_shared/nonblocking.py` の 1 か所にまとめた: `O_NONBLOCK` で開き (読みは書き手を待たず、
  書きは読み手がいなければ `ENXIO` ですぐ失敗する)、`fstat` で通常のファイルと確かめてから使う。git の
  pointer と patterns の読み (0.36.5 / 0.36.6 は同じ手順を 2 か所に書いていた) も同じものを使う。通常の
  ファイルでないもの (FIFO・デバイス・ディレクトリ。`/dev/null` と端末を含む) は使わない:
  - ログは書かずに続け、lock はローテーションを譲る (lock を取れないときと同じ。ログは伸び続けるが失わない)。
    判定は変わらない
  - stop-ack の state は「記録が無い」= block する側で、stderr に `stop_ack_unavailable: load:NotRegularFileError`
    を出す。一時ファイルは保存しない (次回も block する側) で、`save:<型の名前>` を出す
  - 通常のファイルを指す symlink と hard link は今までどおり使う。通常のファイルの読み書き (追記・置き換え・
    UTF-8・改行の読み替え・作るときの permission) は変わらない
- 0.36.6 と結果が変わる入力 (止まる形のほかに、下の「比較」で差が出たもの)。hook が返す判定 (deny / allow /
  block) が変わる形は無い。ただし `SFG_LOG_PATH=/dev/stdout` では、0.36.6 の出力が JSON として読めなかった
  ので、Claude Code に届く結果が変わる (下の 2 つ目):
  - 読み手のいる FIFO・端末のログ: 0.36.6 はそこへ行を書いていた。0.36.7 は書かない
  - `SFG_LOG_PATH` が hook 自身の標準エラー・標準出力 (`/dev/stderr`・`/dev/stdout`。Claude Code の下では pipe):
    0.36.6 はそこへログの行を書いていた。0.36.7 は書かない (ログは残らない)。`/dev/stdout` では 0.36.6 の
    判定の JSON の前にログの行が混ざり、hook の出力が JSON として読めなかった (Read `.env`・Bash `cat .env` の
    どちらでも測った)。0.36.7 は判定の JSON だけを返す。標準エラーを通常のファイルへリダイレクトしている
    ときは `/dev/stderr` も今までどおり書く
  - `/dev/null` を指す lock: 0.36.6 は lock を取れてローテーションしていた。0.36.7 はローテーションを譲る
    (ログは伸び続ける)
  - 読み手のいる FIFO の lock (Linux。未実測): lock の比較は macOS で測った。macOS は FIFO の fd に flock
    できないので、0.36.6 でもローテーションを譲っていて差が出なかった。Linux の flock はファイルの種類を
    問わないので、0.36.6 ではここでローテーションしていた形が、0.36.7 では譲る側に変わる見込み
  - `/dev/null` を指す state: 0.36.6 は空の state として黙って読んでいた。0.36.7 は
    `load:NotRegularFileError` を出す (どちらも記録が無い扱いで block する)
  - ディレクトリの state: warning の型の名前が `IsADirectoryError` から `NotRegularFileError` に変わるだけ
  - 読み手のいる FIFO・`/dev/null` を指す symlink の一時ファイル: 0.36.6 はそこへ書いた後、FIFO や symlink
    そのものを state のパスへ移していた (FIFO なら次の Stop から state の読みで止まり、`/dev/null` なら
    記録が残らない)。0.36.7 は書かずに `save:NotRegularFileError` を出し、state を作らない
- 比較: ログ 12 形・lock 7 形 (閾値を超えたログの隣)・state 12 形・一時ファイル 8 形 (通常のファイル・無い・
  大きい・通常のファイルを指す symlink・hard link・行き先の無い symlink・ディレクトリ・FIFO・FIFO を指す
  symlink・読み手 / 書き手のいる FIFO・`/dev/null`・端末・UTF-8 でない・前回の残り) の 39 の世界で、redact
  hook の判定 4 件 (Read `.env` / Read `README.md` / Bash `ls` / Bash `cat .env`) と Stop hook の判定、
  ログの行数・ローテーションの有無・state の中身・FIFO の読み手に届いた byte 数を 0.36.6 と比べた。0.36.6 で
  止まる呼出 18 件 (redact は 4 つの世界でログを書く 3 件ずつの 12 件、Stop は 6 つの世界の 6 件) は 0.36.7 で
  0 件で、通常のファイルのときと同じ判定を返す。判定の遷移は止まっていた呼出の 18 件だけ (旧 deny → 新 allow・
  旧 allow → 新 deny は 0 件)。通常のファイルの形 (無い・大きい・通常のファイルを指す symlink・hard link・
  行き先の無い symlink・UTF-8 でない state・前回の残りの一時ファイル) は、判定も副作用もすべて変わらない
  (差が出なかったのは 39 の世界のうち 22)
- テスト: `tests/test_log_nonblocking.py` (redact、9 件)・`tests/test_nonblocking_open.py` (redact、7 件)・
  `check-sensitive-files/tests/test_fifo_stop_ack.py` (Stop、11 件) を足した。通常のファイルでないものを
  読み書きする呼出は別プロセスで timeout を付けて流し、止まったら FAIL にする (0.36.6 の開き方に戻すと、
  ログ・lock・state・GC の形の確認・一時ファイルの FIFO の形と、hook の起動の形が落ちる)。既存テストの
  書き換えは無い。redact 1,253 → **1,269**、check 239 → **250**

## 0.36.6

**patterns ファイルは通常のファイルだけを読む。4 つの tier のどれかが FIFO でも、hook が止まらずに判定を返す (patch bump)。**

- patterns ファイル (既定の `patterns.txt`・repo 同梱の `<root>/.claude/sensitive-files-guardrail/patterns.txt`・
  user の `~/.claude/sensitive-files-guardrail/patterns.local.txt`・rename 前の旧パス) を読む
  `_shared/patterns.py` の `_read_patterns_text` は、0.36.5 まで `Path.read_text` で開いていたので、どれかが
  書き手のいない FIFO だと open が書き手を待って戻らなかった。`load_patterns` は Read / Edit / Write / Grep /
  Bash の全呼出と Stop で毎回呼ばれるので、全ツール呼出で hook が止まり、Claude Code の hook timeout で
  打ち切られていた (打ち切られた hook の出力は捨てられ、ツール呼出は検証されずに通る)。`/dev/zero` の
  ようなデバイスは読み終わらず、端末は入力を待っていた。0.36.5 で git の pointer の読みだけを直し、
  patterns の読みは同じ型のまま残っていた
- 0.36.5 の git の pointer の読みと同じく、`O_NONBLOCK` で開き (FIFO の open がすぐ戻る)、`fstat` で通常の
  ファイルと確かめてから読む (開くときのフラグは 2 つの読みで共有する)。通常のファイルでないもの (FIFO・
  デバイス・ディレクトリ。`/dev/null` を含む) は読まずに `PatternsNotRegularFileError` (`OSError`) = 読めない
  patterns として扱う: 既定なら今までの読めないときと同じ `patterns_unavailable` (Read / Edit / Write / Grep
  は `ask_or_deny`、Bash は deny、Stop は stderr の warning だけ)、他の tier なら `warn_callback` に型の名前を
  渡してその tier を読まない。`FileNotFoundError` ではないので、user tier が FIFO でも旧パスへは fallback
  しない (今までの「あるが読めない」user tier と同じ)。通常のファイルを指す symlink と hard link は今までどおり
  読み、通常のファイルの読み (strict な UTF-8・先頭の BOM・改行の読み替え・上限なし) は変わらない
- 0.36.5 と結果が変わる入力 (止まる形のほかに、下の「比較」で差が出たもの):
  - 書き手のいる FIFO: 0.36.5 は書き手が閉じれば中身を読んでいた。0.36.6 は読まないので、そこに書いた rule
    が効かなくなる。判定は両方向に変わる: 除外 (`!...`) が効かなくなる形は deny 側、追加の rule (include) が
    効かなくなる形は旧 deny → 新 allow 側。どちらも書き手が読みのたびに書き直している間だけ起きる形で、
    ファイルを置く運用では起きない
  - `/dev/null` などのデバイス: 0.36.5 は空の patterns として読んでいた。既定の patterns なら 0.36.6 は
    `patterns_unavailable` になり、Read などは `ask_or_deny`、Bash は全コマンド deny に変わる。他の tier なら
    判定は同じで、読めない tier の warning が増える (旧パスなら移行の warning の代わりに出る)
  - ディレクトリ: 0.36.5 も読めなかった。warning と `patterns_unavailable` に出る型の名前が
    `IsADirectoryError` から `PatternsNotRegularFileError` に変わるだけ (Windows は開く時点の
    `PermissionError` のまま)
- 比較: 4 tier (既定・repo 同梱・user・旧パス) × 17 形 (通常のファイル・空・無い・行き先の無い symlink・
  ディレクトリ・FIFO・FIFO を指す symlink・書き手のいる FIFO (include / 除外)・`/dev/null`・`/dev/zero`・端末・
  UTF-8 でない・通常のファイルを指す symlink・hard link・BOM・CRLF) の 68 の世界で、`load_patterns` の結果と
  hook の判定 (Read 2 件・Bash 3 件、既定以外の tier は Stop も) を 0.36.5 と比べた。0.36.5 で止まる・読み
  続ける呼出 108 件は 0.36.6 で 0 件。判定の遷移は、旧 deny → 新 allow が 6 件 (すべて書き手のいる FIFO に
  書いた include を読まなくなった形)、旧 allow → 新 deny / ask が 17 件 (既定が `/dev/null` か書き手のいる
  FIFO で `patterns_unavailable` になった形と、書き手のいる FIFO に書いた除外を読まなくなった形)、旧 deny →
  新 ask が 2 件 (既定が書き手のいる FIFO)。通常のファイル・空・無い・UTF-8 でない・symlink・hard link・BOM・
  CRLF の形は、4 tier とも結果が変わらない
- テスト: `tests/test_patterns_nonblocking.py` (redact、17 件) と `check-sensitive-files/tests/test_fifo_patterns.py`
  (Stop、2 件) を足した。通常のファイルでないものを読む呼出は別プロセスで timeout を付けて流し、止まったら
  FAIL にする (0.36.5 の読みに戻すと 4 tier の FIFO の形と、hook の起動の形が落ちる)。`Path.read_text` を
  差し替えていた既存テスト 9 件 (失敗の注入 6 件と、cp1252 の locale の模擬 3 件) は、新しい読み (`os.open` /
  `os.fdopen`) に注入するよう書き換え、注入が空振りしたら落ちる形にした。redact 1,236 → **1,253**、check 237 → **239**

## 0.36.5

**linked worktree の `commondir` が FIFO でも、hook が止まらずに判定を返す (patch bump)。**

- git の pointer (`.git` ファイルと linked worktree の `commondir`) を読む `_shared/patterns.py` の
  `_read_git_pointer_file` は、0.36.4 まで普通に開いていたので、書き手のいない FIFO だと open が
  書き手を待って戻らなかった。`load_patterns` は `[project:]` セクションの key を解決する途中で
  worktree の `commondir` を読み、Bash operand ごとの path 形 rule の基準 root (`resolve_path_rule_root`)
  も同じ読みを通るので、`commondir` (またはそれが指す symlink の先) が FIFO の worktree では hook が
  止まり (`$CLAUDE_PROJECT_DIR` が worktree 自身なら Read / Edit / Write / Grep / Bash の全呼出、main repo を
  指すなら worktree のファイルを評価する呼出だけ)、Claude Code の hook timeout で打ち切られていた
  (打ち切られた hook の出力は捨てられ、ツール呼出は検証されずに通る)
- `O_NONBLOCK` で開き (FIFO の open がすぐ戻る)、`fstat` で通常のファイルと確かめてから読む。
  通常のファイルでないもの (FIFO・デバイス・ディレクトリ) は読まずに「読めない pointer」として扱う
  (今までの読めないときと同じ: main repo root を第 2 候補に足さない / 共有 git dir は `commondir` が
  無いのと同じく gitdir 自身)。通常のファイルの読みは 0.36.4 と同じテキストモードで、改行の読み替えと
  先頭 4096 文字の上限は変わらない
- 0.36.4 と結果が変わる入力: 書き手のいる FIFO (0.36.4 は書かれた中身を読んで main repo を辿って
  いた。0.36.5 は読めないものとして扱うので、worktree で main repo のパスの `[project:]` セクションが
  効かず、path 形 rule の基準 root も読み替えない。判定は両方向に変わる: そこに書いた除外 (`!...`) が
  効かなくなる形は deny 側、追加の rule (include) が効かなくなる形は旧 deny → 新 allow 側。実測した
  allow 側の形は、`$CLAUDE_PROJECT_DIR` が worktree のときの `[project:<main>]` セクションの追加の rule と、
  main repo を指すときの worktree のファイルへの path 形の追加の rule。どちらも書き手が FIFO に書き続けて
  いる間だけ起きる形で、git が作る構成ではない)、`commondir` を
  `/dev/zero` などのデバイスに向けた形 (関数の戻り値だけが変わり、判定は同じ)。`.git` 自体が FIFO の
  形は呼出側の `isfile` で 0.36.4 から弾かれており、判定は変わらない
- `os.close` が OSError を返しても、読みの結果 (読めた中身か None) は変わらない (0.36.4 の
  `with open` と同じ。close の失敗で hook の内部エラーにしない)
- テスト: `tests/test_git_pointer_nonblocking.py` (15 件) を足した。FIFO を読む呼出は別プロセスで
  timeout を付けて流し、止まったら FAIL にする (0.36.4 の読みに戻すと FIFO の 4 件が落ちる)。
  close の失敗と 0x1A (Windows の C ランタイムのテキストモードが EOF とみなす) の 2 件を含む。
  redact 1,221 → **1,236**

## 0.36.4

**テスト整理 (挙動の変更なし)。redact-sensitive-reads の `test_bash_handler.py` 以外のファイルで、入力 1 つ → 結果 1 つを見る同型のテストを表と subTest に畳んだ (patch bump)。**
hook・`hooks.json`・README の挙動は変わらない。製品コードは変えていない。テスト件数: redact 1,389 → **1,221**
(15 ファイル 35 クラスの 209 件を、メソッド 40 件の表に畳んだ。配線の検査を 1 件足した)。`tests/*.py` は
20,507 → 20,290 行。

- 畳んだのは、`test_redaction_minimal.py` (型・prefix・status・envrc)、`test_e2e.py::TestE2EReadHandler` の
  Bash の判定、`test_placeholders.py`、`test_grep_extraction.py`、`test_messages.py` (git subcommand・Read と
  Bash の reason 文・DATA ブロックの折り畳み)、`test_envelope_shapes.py`、`test_segmentation.py` の heredoc、
  `test_failclosed.py`、`test_patterns_loader.py` の `[project:]` セクション、`test_matcher_path_rules.py`、
  `test_safepath.py`、`test_grep_handler.py` のブレース、`test_glob_dotenv.py`、`test_sanitize.py`、
  `test_matcher.py` の大文字小文字。表は `(ラベル, 入力, 期待値)` の行で、ラベルは畳む前のテスト名。1 つの
  テストに assert が複数あったもの・入力をループしていたものは、同じラベルの行を並べた。docstring と
  コメントは行の上に移した。同じクラスで同じ形のテストは、すべて同じ表に入れた
- 畳む前と同じ入力・同じ mode・同じ assert を流す。直接の添字 (`r["hookSpecificOutput"]["permissionDecision"]`
  や `e["prefix"]`) は、判定が allow に退行したとき `KeyError` (ERROR) になっていたので、取り出しの helper
  (`_decision`) か添字の前の `assertIn` に替え、assertion の失敗 (FAIL) で落ちるようにした
- `test_failclosed.py::TestBashPatternsUnavailableDeny` は `test_bash_handler.py` の `DenyMatrix` に載せ、
  patterns 読込失敗の deny を mode 6 列で見る (畳む前は default / auto / bypass の 3 列)。土台は
  `test_bash_handler.py` に 1 つだけ置いて import する (`test_matcher_path_rules.py` が `test_matcher.py` の
  定数を使うのと同じ形)。表を持つクラスの配線の検査は `assert_matrix_tables_wired` に切り出し、
  `test_failclosed.py` にも `TestMatrixTablesAreWired` を足した
- 見送ったもの: `test_npmrc_gate.py::TestAuthLineDetection` (docs と 1 対 1 で読める形にしてある) と
  `test_e2e.py::TestE2EDotenvInfoPathsKeepVerdictAndEnvelope` (各テストが 1 行で mode を回す helper を呼ぶだけ)、
  クラスを跨ぐ同型群 (クラスがそれぞれ文面のテンプレートや判定の観点に当たる)
- 畳んだ検査が新しい表に移ったことは、旧版と新版の両方でテストを動かし、テストが製品コードと helper に
  渡した引数と戻り値、assert の引数を記録して確かめた。消えた 209 件の記録は、どれも新しい表の同じラベルの
  行に含まれる。旧テストが見た呼び出しの戻り値だけを別の値にする故障を 1 件ずつ入れ、旧テストが落とした
  912 件のすべてを、新しい表のそのラベルの行が落とした
- `test_patterns_loader.py::TestProjectHeaderWindowsComparison` と
  `test_matcher_path_rules.py::TestRootRelativeWindowsSemantics` (Windows の意味論) は skip を付けておらず、
  Windows の CI でもそのまま流れる

## 0.36.3

**テスト整理 (挙動の変更なし)。redact-sensitive-reads の `test_bash_handler.py` で、判定 (deny / ask / allow) だけを見るテストを判定の行列に畳んだ (patch bump)。**
hook・`hooks.json`・README の挙動は変わらない。製品コードは変えていない。テスト件数: redact 1,561 → **1,389**
(`test_bash_handler.py` は 397 → 225。畳んだ 241 件の検査は表の行と subTest に移り、消えた検査は無い)。
`test_bash_handler.py` は 4,666 → 3,912 行。

- `AskOrAllowMatrix` と同じ作りの土台を 2 つ足した。`DenyMatrix` は全 mode で deny、`AllowMatrix` は全 mode
  で allow を見る (`AllowMatrix` の検査は畳む前と同じ `output.is_allow` だけ)。1 つのクラスに複数の土台を載せる
  ので、表の名前は土台ごとに `DENY_CASES` / `ALLOW_CASES` / `ASK_OR_ALLOW_CASES` に分けた (`AskOrAllowMatrix` の
  `CASES` は `ASK_OR_ALLOW_CASES` に改名)。どの土台も `permission_mode` の 6 値を必ず回す
- 畳んだのは、1 行判定 (コマンド 1 つ → 判定 1 つ) を持つ 27 クラスの、判定だけを見るテスト 230 件
  (1 行判定 166 件、mode 違いの対、`cmd` 変数と 2 mode の形、コマンドを並べたループ)。どのコマンドも 6 mode で
  流し、全 deny・全 allow・ask_or_allow (default / acceptEdits / dontAsk で ask、auto / bypassPermissions /
  plan で allow) のどれかに揃い、畳む前の検査がその中に含まれることを確かめてから表に入れた。元のテスト名は
  行のラベルに残し、mode 違いの対 (`test_x_default` と `test_x_auto` など) は 1 行にまとめてラベルを ` / ` で
  つないだ。docstring とコメントは行の上に移した
- 判定のほかに reason も見る 3 件 (`cp` / `mv` の `.envrc` の案内) と、`_redirect_write_targets` の単体テスト
  8 件は、それぞれのクラスの中で表と subTest に畳んだ
- 畳む前はコマンドごとに測る mode がまちまちだった (`TestCompoundDeny` の 6 形は default だけ、`cat .env` は
  default / auto / bypass を別々のメソッドで)。畳んだ範囲の格子点は 453 → 1,908 (321 行 × 6 mode = 1,926 から、同じコマンドの行が 2 つある 3 組の重複を除く)
  に増えた
- 表を持つクラスが土台を継承し忘れると、表の行が 1 件も検査されないままテストが緑になる。これを落とす
  `TestMatrixTablesAreWired` を足した (表の名前の書き間違いは、各土台の冒頭の空のガードが落とす)。`BaseBash` を
  継承し忘れて unittest に収集されないクラスと、親クラスから継承した表も見る
- `TestUriVcsPathspec` の 4 行は basename がどれも `.env` で終わり、0.34.0 で既定 patterns に入った `*.env` が
  コロンで分割しなくても deny にするので、pathspec / URI のコロン分割を外しても suite が緑のままだった。
  分割した後ろの basename でだけ一致する `git show HEAD:id_rsa` と `scp host:id_rsa .` の行を足した
- `AskOrAllowMatrix` の docstring (「mode 5 列」「36 形 × 5 mode = 180 格子点」) と `docs/MAINTAINING.md`
  (「mode 5 列は土台が必ず回す」「格子点 55 → 180」) は誤りで、土台は 0.33.0 から 6 mode (36 形 × 6 = 216 格子点)
  を回していたので直した
- `docs/MATRIX.md` の glob 行にあったテストへの参照 (`TestSuffixDotenvOperand::test_star_dot_env_glob_stays_lenient`)
  を、畳んだ先の表の行 (`ASK_OR_ALLOW_CASES` のラベル) に直した

## 0.36.2

**テスト整理 (挙動の変更なし)。redact-sensitive-reads の suite の重複を除き、空振りのテストを強めた (patch bump)。**
hook・`hooks.json`・README の挙動は変わらない。製品コードは変えていない。テスト件数: redact 1,568 → **1,561**
(完全に重複した 10 件を消し、3 件を足した)。

- `tests/_testutil.py` の `init_repo` に、check-sensitive-files の 0.36.1 と同じ変更を移した。user / gpgsign の
  設定は `git config` の 3 回の起動ではなく、`git init` が作った `.git/config` への追記 (LF) で書く
  (repo 1 つあたりの git の起動が 4 → 1 回)。git が repo の config として読めること、`git init` が書いた
  設定を消さないこと (`core.bare`) は `TestInitRepoWritesTheRepoConfig` が見る (check-sensitive-files 側の
  同じテストにも足した。Windows の CI でも流れる)。床 (`test_hermetic_env.py`) の
  起動列の前提 (`init` / `add` / `commit`) と docstring を check-sensitive-files と揃え、外側の `GIT_DIR` で
  `git init` が外側の repo に向いた形 (`.git/config` に書けない) も、例外のまま crash させず失敗として報告する
- 入力と判定が同じで、テストが使うクラスの文脈 (基底クラス・setUp) も同じ組の片方 10 件を消した (`test_bash_handler.py` 9 件、`test_glob_dotenv.py`
  1 件)。消したテストが殺していた変異は、残した片割れを含む残りの suite がすべて殺すことを確かめた。
  消したテストのコメント (経緯と理由) は残した片割れへ移した
- `TestCompoundAllow` の cat の安全リダイレクト 4 件 (`2>/dev/null` / `&>/dev/null` / `> /dev/null` / `2>&1`)
  は、cat が safe_read で residual metachar の検査を飛ばすため、リダイレクトを剥がさなくても allow になり、
  剥離を見ていなかった。同じ 4 形を safe_read でないコマンド (`make build`) に付けた表のテストを足した
  (剥がさない変異で default が ask になって落ちる。make が safe_read に入ると前提で落ちる)。安全リダイレクトの
  後ろに安全でないリダイレクトが続く形 (`make build 2>/dev/null > out.txt` など) が ask のままであることも
  足した (剥がしすぎる変異で allow になって落ちる)

## 0.36.1

**テスト整理 (挙動の変更なし)。check-sensitive-files の suite で repo を作る固定費を減らした (patch bump)。**
hook・`hooks.json`・README の挙動は変わらない。製品コードは変えていない。テスト件数: check 238 → **237**
(3 件を subTest 1 件に畳み、ケース数は維持。repo の config を見るテストを 1 件足した)。実時間は手元の
計測で 25.5 → 20.2 秒。

- `tests/_testutil.py` の `init_repo` は、user / gpgsign の設定を `git config` の 3 回の起動ではなく、
  `git init` が作った `.git/config` への追記 (LF) で書く。repo 1 つあたりの git の起動が 4 → 1 回になる。
  追記した設定を git が repo の config として読めることは `TestInitRepoWritesTheRepoConfig` が見る
  (Windows の CI でも流れる)。helper が起動する git の列の前提 (`init` / `add` / `commit`) と docstring を
  合わせた
- 外側の `GIT_DIR` が helper に届いて `git init` が外側の repo に向いた形 (`.git/config` に書けない) も、
  例外のまま crash させず失敗として報告する
- `test_checker.py`: git を mock するテストと git を呼ばないテスト (`TestGitFailureVisibility` の
  git 不在 / timeout、`TestSharedGitBudget` 全件、`in_submodule` の完全一致の純関数テスト) を、repo を
  作らない基底 (`BaseWithTmpDir`) か `unittest.TestCase` へ移した。実際の git で黙ることを見る 2 件は
  `TestGitFailureVisibilityStaysSilent` に分けた
- `TestFindSensitiveFiles` の除外 3 件 (`.env.example` / `id_rsa.pub` / `credentials.example.json`) を
  subTest に畳んだ (ラベルは元のテスト名)

## 0.36.0

**Stop の再帰防止を「直前の Stop でこの hook が block したとき」に絞った (minor bump)。**
`/goal` の継続中の Stop でも、新しい機密ファイルを報告する。

- `stop_hook_active` は「この Stop の前に**どれかの** Stop hook がターンを継続させた」
  ことしか示さない。`/goal` の 2 ターン目以降の Stop も true で届く (CLI 2.1.306 で
  実測) ため、0.35 までは true で一律に skip していた Stop の報告が、ゴールの終わり
  まで 1 回も出なかった
- block を送出する直前に `~/.claude/sensitive-files-guardrail/stop-continued/<session_id>`
  (空ファイル) を立て、次の Stop で読んで消す。送出に失敗したら印を消す (残すと次の
  継続中の Stop を 1 回黙って skip し、届かなかった報告を取りこぼす)。skip するのは、
  この印があり `stop_hook_active=true` の Stop だけ。印は `stop_hook_active` が false の
  Stop や cwd が git 管理外の Stop でも消す (残すと後の `/goal` の継続を取りこぼす)。
  印を消せないときは skip 側に倒す。古い印は 7 日で GC する (stop-ack と同じ規則)
- 印を立てられない (HOME に書けない等) ときは、`stop_hook_active=true` の Stop で
  0.35 と同じく skip する (自分の継続を見分けられず、報告済み集合も書けない HOME では
  同じ集合で block を繰り返すため)
- `session_id` が無い / 不正なときは印を持てないので、従来どおり
  `stop_hook_active=true` で一律に skip する
- 保護そのもの (PreToolUse) は変わらない。報告済み集合 (once-only、0.19.0) も
  そのまま効くので、同じ集合で毎ターン block することはない (報告済み集合を HOME に
  保存できる場合。継続の印を立てられないときは、stop_hook_active=true の Stop で
  0.35 と同じく skip する。stop-ack だけを保存できない環境では、/goal の継続中に
  同じ集合が 1 ターンおきに再報告されうる)
- テスト: `TestMainRecursionGuard` (7 件) と `TestContinuedMarker` (10 件) を足し、
  「`stop_hook_active=true` なら常に黙る」を固定していたテストを、別の hook による
  継続では報告することを確かめる形に書き換えた。送出に失敗したターンで印が残らない
  ことも固定した (中断 `KeyboardInterrupt` でも印が残らないこと、印を立てられない HOME は OS・権限に依存せず再現する)。check 220 → **238**

## 0.35.3

icon と導入手順の追加 (挙動の変更なし、patch bump)。

- plugin の icon (`assets/icon.png`) を足した。`claude plugin validate` の plugin directory checks が出す `ICON_MISSING` を解消する

## 0.35.2

**テスト整理 (挙動の変更なし)。外側の env の `GIT_DIR` などがテストの git に漏れ、git の hook から suite を
流すと外側の repo を書き換えていたのを直し、床の自己確認を足した (patch bump)。** hook・`hooks.json`・
README の挙動は変わらない。製品コードは変えていない。テスト件数: redact 1,546 → **1,568** /
check 202 → **220**。

### テスト: 外側の repo / config / template を指す変数をテストの git に届けない

git の hook (pre-commit など) や `git -c` の配下から suite を流すと、外側の env の `GIT_DIR` /
`GIT_WORK_TREE` / `GIT_INDEX_FILE` / `GIT_COMMON_DIR` / `GIT_OBJECT_DIRECTORY` /
`GIT_ALTERNATE_OBJECT_DIRECTORIES` / `GIT_NAMESPACE` / `GIT_CONFIG` / `GIT_CONFIG_PARAMETERS` /
`GIT_TEMPLATE_DIR` が、テストが起動する git にそのまま届いていた。別の repo を `GIT_DIR` に置いて
流した実測 (修正前): check-sensitive-files は多数のテストが失敗し、外側の repo に commit が作られ
config が書き換わった。redact-sensitive-reads は外側の repo の config に `user.name` と、反対の値の
maintenance / gc の設定が書かれた。`GIT_CONFIG_PARAMETERS` は `GIT_CONFIG_COUNT` に勝って maintenance を
黙って復活させ、`GIT_TEMPLATE_DIR` は template の `hooks/pre-commit` を helper の commit で走らせ、
`info/exclude` で commit から file を外す。

- `_testutil.OUTER_GIT_LEAK_ENV` (上の 10 個) と `hermetic_env()` を足した。repo を作る helper の `git()` は
  `hermetic_env()` (外側の変数を外し、`HERMETIC_GIT_ENV` を足す) を渡す
- `HermeticGitTestCase` が `os.environ` から同じ変数を外す。redact-sensitive-reads にも同じ基底クラスを
  足し、Stop hook を in-process で動かす `test_e2e.py` の 1 クラスはこれを継承する (以前は env の patch に
  `HERMETIC_GIT_ENV` を足していただけで、外れても気付けなかった)

### テスト: 床の自己確認 (`tests/test_hermetic_env.py`)

- 床が当てる側の値を持たないことを、床を作る点ごとに確かめる
- helper が起動する git の全部が env を持つことを全件で確かめる
- 2 つの docstring を直した
- `docs/MAINTAINING.md` のテスト実行の節を更新

## 0.35.1

**テスト整理 (挙動の変更なし)。テストの git が背景へ切り離す自動 maintenance を止め、テストが読む
git の設定を tests 配下の fixture に固定した (patch bump)。** hook・`hooks.json`・README の挙動は
変わらない。テスト件数: redact 1,534 → **1,546** / check 187 → **202** (増えた 27 件は床のテスト
だけ)。

### テスト: テストが作る git repo で自動 gc / maintenance を止めた

`git commit` は終わりに `git maintenance run --auto --detach` を起動する (修正前の suite は、
check-sensitive-files が commit 82 回に対して起動 82 回、redact-sensitive-reads が commit 1 回に対して
起動 1 回だった。git 2.50 で `GIT_TRACE2_EVENT` により、空の HOME で実測した)。CI の git 2.55 は
auto maintenance の既定の戦略が geometric で、小さな repo でも `.git/objects/17` に loose object が
2 件あるだけで repack を始めうる。背景へ切り離された repack が `.git/objects/pack` に書いている最中に
`TemporaryDirectory` の後始末が走ると、`OSError: [Errno 39] Directory not empty` で落ちる (CI の
flaky。object の hash 次第)。この suite で repo を作るテストは後始末が `rmtree(ignore_errors=True)`
なので落ちず、tmp に残骸が残り、背景の git がテストより長く生きるだけだった。`TemporaryDirectory`
を使うのは今回足した床で、止めておかないと落ちうる。git 2.50 は戦略が gc でしきい値が高く、同じ
条件でも起きないので、gc 戦略が既定の版 (2.50 など) で流すだけでは気付けない。

テストが作る repo と、hook が起動する git (`checker._run_git_raw`。redact-sensitive-reads の suite では
`test_e2e` が in-process で動かす Stop hook の git) の両方に、次の 3 つを渡すようにした
(`_testutil.HERMETIC_GIT_ENV`)。そもそも自動 maintenance を起動せず、何かが走っても背景へ
切り離さない。

- env の `GIT_CONFIG_COUNT` (git 2.31 以上): `maintenance.auto=false` / `maintenance.autoDetach=false` /
  `gc.auto=0` / `gc.autoDetach=false`。repo 自身の config より優先される
- `GIT_CONFIG_GLOBAL` が指す `tests/hermetic.gitconfig`: 同じ 4 設定と `receive.autogc=false`。
  `git push` の受け側 (`receive-pack`) には env が届かず (git が repo 用の env を外して起動する)、
  この file だけが届く。両 suite のテスト本体は push しない (床だけが push する)
- `GIT_CONFIG_NOSYSTEM=1`: system の config も読ませない。修正前のテストは system の config を読み、
  HOME を差し替えていなかった 2 クラス (`TestGitOutputIsDecodedAsUtf8` /
  `TestMainStdinNonUtf8Locale`) では開発者の `~/.gitconfig` も読んでいた

git が global の config と別に読む既定の除外 file (`$XDG_CONFIG_HOME/git/ignore`、未設定なら
`~/.config/git/ignore`) は、`GIT_CONFIG_GLOBAL` では外れない。hook の `ls-files --others
--exclude-standard` がこの file を読み、そこに `.env` があると未追跡の `.env` が見えなくなるので、
上の 2 クラスも HOME / XDG_CONFIG_HOME を tmp に差し替えた (`TestMainStdinNonUtf8Locale` は、hook を
起動する子プロセスの env に XDG_CONFIG_HOME を足した。HOME は元から差し替えていた)。修正前からの
欠陥。

変更したファイル (tests と docs だけ。製品コードは変えていない):

- check-sensitive-files
  - `tests/_testutil.py`: 上の定数 (`NO_BACKGROUND_GIT_SETTINGS` / `HERMETIC_GIT_ENV`) と、毎回その
    env を足す `git()` / `init_repo()` を追加。基底クラス `HermeticGitTestCase` (同じ env を
    `os.environ` に当てる) も足し、hook が起動する git にも届くようにした
  - `tests/test_checker.py` / `test_main.py` / `test_exclude_path_scope.py` /
    `test_worktree_path_rule_root.py`: 4 ファイルに重複していた `_git` と 3 ファイルの `_init_repo` を
    helper に置き換え、submodule を作る `subprocess.run(["git", ...])` の直接起動 (11 箇所) も `git()`
    に寄せた。repo を作るテストクラスの基底 6 つを `HermeticGitTestCase` にした。上の 2 クラスは
    HOME / XDG_CONFIG_HOME も tmp に向けた
  - `tests/hermetic.gitconfig` (新規): global の fixture
  - `tests/test_hermetic_env.py` (新規): 床 15 件
- redact-sensitive-reads
  - `tests/_testutil.py`: 同じ定数と `git()` / `init_repo()` を追加 (この suite の hook は git を
    起動しない。Stop hook を呼ぶ `test_e2e` の 1 クラスは、env の patch に `HERMETIC_GIT_ENV` を
    足した)
  - `tests/test_e2e.py`: 重複していた `_git` を helper に置き換え
  - `tests/hermetic.gitconfig` (新規) / `tests/test_hermetic_env.py` (新規): 床 12 件
- `docs/MAINTAINING.md`: テスト実行の節に、git の env の扱いと床を足すときの規律を追記

床 (`tests/test_hermetic_env.py`)。期待値は `_testutil` とは別のリテラルで持つ (定数から導くと、
1 項目消えても期待値ごと消えて通るため):

- 挙動: `GIT_TRACE2_EVENT` で git の子プロセスの起動を数え、helper が repo を作って commit する間に
  maintenance / gc の起動が 0 件であること (commit が trace に載っていることと、上書きした env が
  helper の git に届いたことを前提として確かめる)。global の fixture を外し、`GIT_CONFIG_COUNT` だけ
  でも 0 件であること。設定値を問い合わせるだけの床は、commit だけが env を持たずに起動されても、
  問い合わせの側が env を足し直すので気付けない。そのため起動された git の挙動を見る。
  `git init --bare` を直接呼んだ bare repo への push で、受け側の `receive-pack` (trace に載ることと
  push の成功を前提として確かめる) が maintenance を起動しないことも見る。陽性対照として、止める
  設定が無い commit (背景へ切り離さない設定だけを渡す) では起動が trace に見えることも確かめる
  (git の版で起動の形が変わり、検出が起動を拾えなくなると、「0 件」は何も見ていない)
- 出どころ別: 止める経路 3 本 (env の `GIT_CONFIG_COUNT` / global の fixture /
  `GIT_CONFIG_NOSYSTEM`) を 1 本ずつ別の検査で見る。有効値だけを見ると、1 本が欠けても残りが埋めて
  通るため。起動の仕方 (定数だけ / helper / hook の git) ごとに同じ 3 本を流す。COUNT は repo 自身の
  config に止めない側の値を置き、止める側の値が見えること。global は `git config --global --list` が
  fixture の 5 設定と完全一致すること。system は、`GIT_CONFIG_SYSTEM` で system の代わりに置いた目印が
  読まれないこと (前提として、`GIT_CONFIG_NOSYSTEM` が無ければ目印が読めることも確かめる)。外側の
  env には止めない側の値 (`GIT_CONFIG_GLOBAL` = 空の file、`GIT_CONFIG_COUNT` で
  `maintenance.auto=true`) を置き、当てる側がそれに勝つことを見る (helper が外側の env を後から
  混ぜる向きに変わると落ちる)
- 床の側で `GIT_CONFIG_NOSYSTEM` を立てない。「patch していない」状態は、`GIT_CONFIG_*` を外し、
  HOME / XDG を空に、`GIT_CONFIG_SYSTEM` を目印の file に向けて作る。床の側で立てると、定数・helper・
  基底クラスが `GIT_CONFIG_NOSYSTEM` や `GIT_CONFIG_GLOBAL` を片方だけ当て損ねても (部分適用)、
  床が埋めて通ってしまう。開発者の本物の system / global の config は、目印と空の HOME で置き換わる
  ので読まれない
- 直接の起動: test module が `subprocess` で git を直接起動していないこと (helper を迂回した起動を
  拾う)。拾うのは、argv の先頭が literal の `"git"` の list / tuple (`args=` の keyword 渡しと、
  `["git"] + rest` の連結の左辺を含む) と、先頭の語が `git` の文字列 (`shell=True`)。argv を変数で
  渡す形、2 段以上の連結、f-string、`from subprocess import run` のような別名や `os.system` での
  起動は拾えない。検出の規則自体が空でないこと、走査した module に repo を作る module が含まれる
  こと (対象 0 件で黙って通らない)、メソッドの中のような入れ子の呼び出しも見ることも床で確かめる
- global を空にする上書きは `os.devnull` ではなく実体のある空 file にした (両 suite は Windows の
  CI でも流れ、`nul` を git が config として読めるかに依存したくないため)

確認:

- suite 全体を `GIT_TRACE2_EVENT` 付きで 1 回ずつ流し、起動された `maintenance` / `gc` の数を数えた
  (空の HOME。床のテストは自分用の trace に差し替えるので、その区間の git はここに数えられない):
  check-sensitive-files は修正前 commit 82 回に対して 82 回、修正後 commit 83 回に対して 0 回
  (187 → 201 件、実行時間は 32.7 秒から 33.8 秒)。redact-sensitive-reads は修正前 commit 1 回に
  対して 1 回、修正後 commit 2 回に対して 0 回 (1,534 → 1,545 件、3.0 秒から 5.1 秒)。マージ前
  レビューの指摘で床を足した最終の版 (202 件 / 1,546 件) でも、修正後の起動は 0 回のまま
  (commit 83 回 / 2 回に対して)。
  HOME の `~/.gitconfig` に 5 設定を持たせても、修正前の起動数は変わらない (check 82 / redact 1)。
  repo を作るテストクラスはどれも git を起動する前に HOME を tmp に差し替えるため。開発者の
  `~/.gitconfig` が問題を隠しうるのは、helper を迂回した git を自分で起動する床の側で、床は HOME を
  差し替えている (下の対照)
- 床の各テストは、対応する実装を壊した scratch コピーで、`errors=` ではなく assertion の失敗
  (`failures=`) になることを確かめた。両 suite とも、空の HOME と、5 設定すべてを `~/.gitconfig` に
  持つ HOME のどちらでも、無変異は green で全 mutant が落ちた: env を当てる各点 (定数 / helper /
  基底クラス / hook の起動。後 2 つは check-sensitive-files のみ) の部分適用 3 種
  (`GIT_CONFIG_COUNT` だけ / `GIT_CONFIG_NOSYSTEM` 抜き / `GIT_CONFIG_GLOBAL` 抜き) と、env を全部
  外す変異 / helper が commit だけ env を足さない・env を初回に固める / `GIT_CONFIG_GLOBAL` を
  `os.devnull` にする・env の設定を 1 つ外す・件数を 1 つ少なく数える / fixture の設定を 1 つ外す・
  余計な設定や重複を足す / test module に git の直接起動を足す・検出の規則を壊す。対照として、
  床の HOME 隔離を外したうえで定数が `GIT_CONFIG_GLOBAL` を落とす変異では、空の HOME では落ち、
  5 設定を持つ HOME では床が黙って通る (床が HOME を差し替えている理由)
- マージ前レビューの指摘で足した床も、同じ 2 つの HOME で assertion の失敗になることを確かめた:
  helper が外側の env を後から混ぜる向きにする / 陽性対照の検出 (`git maintenance` / `git gc` の
  起動を拾う側) を盲目にする / 直接起動の検出で、走査の対象を 0 件にする・入れ子を見なくする・
  新しく拾う 3 形 (`args=` / 連結の左辺 / `shell=True` の文字列) を 1 つずつ外す・文字列の判定を
  前方一致にする (`gitk` も拾う) / test module に `args=` や `shell=True` の文字列で git の直接起動を
  足す。既存の kill (基底クラスが `GIT_CONFIG_COUNT` だけを当てる / 定数から `GIT_CONFIG_NOSYSTEM`
  を抜く) も変わらない。`TestGitOutputIsDecodedAsUtf8` / `TestMainStdinNonUtf8Locale` の HOME /
  XDG_CONFIG_HOME の差し替えを外す変異は、既定の除外 file に `.env` を持つ HOME でだけ assertion で
  落ち、空の HOME では通る (開発者の設定に依存していたことの再現)。Stop hook を呼ぶクラスの patch
  から `HERMETIC_GIT_ENV` を外す変異は、system / global の config を壊れた file に向けると、hook の
  git が失敗して出力が空になり、`json.loads` の例外 (`errors=`) で止まる (この patch を assertion で
  固定する床は無い)
- 実測 (git 2.50): 受け側に設定が無いと `receive-pack` は `git maintenance run --auto --quiet
  --detach` を起動し、`maintenance.auto=false` だけ・`receive.autogc=false` だけのどちらでも止まる
  (`gc.auto=0` だけでは止まらない)。fixture から `receive.autogc` だけを外す変異は、
  `maintenance.auto=false` が残るので push の床では検出されず、`--global --list` の完全一致が固定する。
  commit の終わりの起動も同じで、`gc.auto=0` だけでは `git maintenance run --auto` が起動し、
  `maintenance.auto=false` で止まる

## 0.35.0

path 形 rule (`!certs/aws.pem`) を**評価するファイルのある checkout 基準**で
照合するようにした。main と linked worktree、worktree 同士のどこにあっても、
同じ repo 相対 path なら同じ rule に一致する。**判定境界が両方向に変わる**:
承認済みの path 形除外が worktree 側のコピーにも効くようになり (allow 側)、
ユーザーが書いた path 形 include (`secrets/**`) が worktree 側のコピーも保護する
ようになる (deny 側)。basename 形 rule・同じ checkout 内の判定・`[project:]`
セクションの一致・repo 同梱 tier の読込先は変わらない。
テスト件数: redact 1,513 → **1,534** / check 182 → **187**。

### Fixed

- **`$CLAUDE_PROJECT_DIR` が main を指したまま worktree のファイルを触ると、
  承認済みの path 形除外が効かなかった**。path 形 rule は
  `resolve_project_root` (`$CLAUDE_PROJECT_DIR` 優先) からの root 相対 path で
  照合していたため、worktree のファイルは `.claude/worktrees/<name>/certs/aws.pem`
  として比べられて一致しなかった。Stop の block・Read / Edit / Write / Grep /
  Bash の deny がすべて出て、しかも**レシピが `!.claude/worktrees/<name>/...`
  (worktree を作り直すと効かない使い捨てパス) を案内**していた。main の外に作った
  worktree では「root 配下でない」扱いで、Stop のレシピは basename 形しか出な
  かった。sub-agent の `isolation: worktree` がこの形で動く (CLI 2.1.283 で実測:
  hook の root は main repo root、作業ディレクトリは
  `<repo>/.claude/worktrees/agent-<id>`)。セッション途中で worktree に入る経路でも
  同じ症状の報告がある (AWS の公開証明書を repo root 基準で承認したのに
  worktree 側で検出される)
- **逆方向も同根**: `claude --worktree` のセッション (root = worktree 自身) から
  main や別 worktree のファイルを絶対パスで触ると「root 配下でない」で path 形
  rule が一致しなかった
- `_shared/patterns.py` に `resolve_path_rule_root(path, root)` を追加。`path` と
  `root` が**同じ repository の別 checkout** なら、root の checkout 内での位置
  (monorepo で `$CLAUDE_PROJECT_DIR` がサブディレクトリならその offset) を
  `path` 側の checkout に移した値を返す。同じ repository かどうかは共有 git dir
  (main の `.git` / worktree の `commondir` の解決先) を比べる (字面で一致しな
  ければ `realpath` で実体を比べる — git は gitdir を絶対パスで書くので、symlink
  経由で開いた main とは字面が食い違いうる)。`git` コマンドは呼ばない (stat と
  小さなテキスト読みだけ)。Read / Edit / Write / Grep / Bash operand は評価する
  ファイルの絶対パスで、Stop は `cwd` で呼び、**判定と除外レシピの両方**に同じ
  root を使う
- **latency**: 共有 git dir の解決は checkout の root が食い違うときだけ行う。
  Bash は operand ごとに呼ぶため、`rules` に path 形 rule が 1 つも無ければ読み
  替え自体を省く (既定 `patterns.txt` は basename 形だけなので、path 形を書いて
  いない利用者には追加コストが無い)。path 形 rule があるときの上乗せは operand
  200 個のコマンドで同じ checkout なら約 2ms、worktree で読み替えが起きると約
  10ms (実測。省く前の素朴な実装では handler 全体が約 3 倍になっていた)
- 読み替えないもの (0.34.x と同じ判定): 同じ checkout、submodule・入れ子の
  別 repo (共有 git dir が違う)、管理領域が消えた (prune 前の) worktree・壊れた
  `.git` ファイル、どの checkout にも属さない path / root、相対 path (Stop が渡す
  「既に root 相対」の path)。Bash のコロン付き operand (`HEAD:x` 等) は従来どおり
  path 形 rule の対象外のまま
- `resolve_project_root` / matcher (`is_sensitive` / `root_relative`) は変えて
  いない。前者を動かすと repo 同梱 tier の読込先と `[project:]` セクションの key
  まで動くため、読み替えは呼出側で path ごとに行う

### Changed (副次的な挙動変化)

- 同じ checkout を symlink 経由の字面で指す `$CLAUDE_PROJECT_DIR` (またはファイル
  側が symlink 経由) でも path 形 rule が一致するようになった。0.34.x までは
  「文字列として root 配下にならない」ので一致しなかった (PATTERNS.md に明記して
  いた制限)。checkout の同一性を共有 git dir の実体で判定するため。git の
  checkout の外では従来どおり lexical

### Docs

- **0.32.0 の記述の訂正**: 「`claude --worktree` / `--bg` / sub-agent の
  `isolation: worktree` はいずれも `$CLAUDE_PROJECT_DIR` が worktree 自身のパスに
  なる」としていたが、実測できていたのは `claude --worktree` (CLI 2.1.250) だけ
  で、sub-agent は **main repo root のまま** だった (CLI 2.1.283)。`--bg` と
  セッション途中で worktree に入る経路は未実測。0.35.0 の読み替えはどちらの値でも
  同じ結果になる。README / PATTERNS.md / `_shared/patterns.py` の docstring /
  テストの docstring を直した
- repo 同梱 tier が未 commit だと消えるのは `$CLAUDE_PROJECT_DIR` が worktree
  自身を指すセッション (`claude --worktree`) に限ると明記した (main を指したままの
  sub-agent は main 側のファイルを読む)。この挙動 (worktree 側でだけ tier を探す)
  自体は 0.32.0 の意図どおりで変えていない

### Tests

- `redact-sensitive-reads/tests/test_worktree_path_rule_root.py` (21 件):
  `resolve_path_rule_root` の単体 (nested / 外部 / 逆方向 / sibling / monorepo
  offset / bare repo の worktree / 相対 gitdir / symlink 経由の root / gitdir の
  字面が main と食い違う場合と、読み替えない側の同一 checkout / submodule /
  入れ子の別 repo / stale worktree / 解決不能な入力) と、Read / Write / Grep /
  Bash の handler 経路 (承認した 1 ファイルだけ allow、レシピが
  `!certs/other.pem` で worktree のパスを含まない、path 形 include が worktree の
  コピーを保護する、path 形 rule が無ければ Bash は読み替えを呼ばない)
- `check-sensitive-files/tests/test_worktree_path_rule_root.py` (5 件): 実
  `git worktree add` で nested / 外部 worktree を作り、`$CLAUDE_PROJECT_DIR` =
  main のまま worktree で Stop を発火。worktree で案内されたレシピを書くと main /
  各 worktree の全てで同じ 1 ファイルが報告から消えることも固定
- 負テスト: 変更したソース (`_shared/patterns.py` / Stop の `__main__.py`) を
  main に戻すと、Stop 側の新規テストは worktree を含む格子点がすべて assertion で
  落ちる (3 テスト + subTest 2 件)。`claude --worktree` 形と main 単独の格子点は
  修正前でも通る回帰ガード。mutation (守りたい条件を壊すと assertion で落ちるか):
  読み替えを無効化 (常に root を返す) → redact 側 16 件 / 同一 repository 判定を
  外す → submodule・入れ子の別 repo・stale worktree の 3 件 / `realpath` の
  比較を外す → symlink の 2 件 / Bash の「path 形 rule が無ければ省く」を外す →
  1 件

## 0.34.3

### Fixed

- `hooks/hooks.json` の `${CLAUDE_PLUGIN_ROOT}` をダブルクォートで囲んだ。plugin の
  配置パスに空白が含まれると、コマンドが複数の語に分かれて hook が起動できなくなるため
  (Claude Code 2.1.281 の `claude plugin validate` が warning を出すようになった)。README 等の
  コマンド例も同じ形に揃えた。挙動の変更は無い

## 0.34.2

Windows の posix 前提を解消し、**両 suite が windows-latest の CI で通る**ように
した (0.34.1 の encoding 修正後の実測で残っていた 109 件)。POSIX (macOS / Linux) の
判定は変えない。テスト件数: redact **1,497 → 1,513** / check 182 (件数不変、
Windows で作れない名前の 3 件を Windows のみ skip)。

### Fixed (Windows)

- **path 形 rule (`!config/prod.pem`) の root 相対化**。`root_relative` は
  `is_absolute()` で分岐していたが、Windows の `PureWindowsPath` は drive の無い
  ルート付き path (`\r\config`) を絶対とみなさないため、root 相対と取り違えて
  一致を落としていた。anchor (drive / root) の有無で分岐するように変更
- **`[project:<path>]` ヘッダーの比較**。ヘッダー側だけ `normpath` を通し project
  key 側は生のまま比べていたため、Windows では `[project:C:/work/repo]` が
  `C:\work\repo` の cwd と一致せず、セクションが黙って落ちていた。両側を
  `normpath` で揃え、**ドライブ文字だけ**大文字に揃える。ディレクトリ名の大文字
  小文字は畳まない — Windows でもディレクトリ単位で大文字小文字を区別する設定が
  あり、畳むと別 repo で承認した除外が効いてしまうため、違えば「一致しない」安全側
  (マージ前レビューの指摘)。POSIX ではドライブが常に空なので不変
- **Bash operand のドライブ付き絶対 path** (`cat C:/repo/config/prod.pem`)。
  `:` を含む operand は pathspec / URI とみなして path 形 rule を評価しないため、
  Windows で絶対 path を書くと path 形の除外が効かず過剰 deny になっていた。
  Windows に限り「ドライブ文字 + 区切り」で始まり他に `:` が無いものを通常の
  path として扱う。POSIX では `C:/x` は正当なリモート pathspec なので変えない。
  Git Bash 形式の `/c/...` は対象外 (過剰 deny 側のまま)
- **Read の fd を `O_BINARY` で開く**。Windows の `os.open` はこれが無いと C
  ランタイムのテキストモードになり、`0x1A` (Ctrl-Z) で読み取りが打ち切られて
  それより後ろの行を redaction が走査しなかった

### 調査して修正不要と確定したもの

- gitdir 行の `os.sep` 分割 (`_shared/patterns.py`): 直前に `os.path.normpath` を
  通すので Windows でも `\` に揃っており、worktree 検出は正しく動く

### Tests

- HOME 隔離: Windows の `Path.home()` は `HOME` ではなく `USERPROFILE` を見るため、
  `HOME` を差し替える 19 か所で `USERPROFILE` も差し替える (実 HOME を汚さない)
- Windows の意味論を macOS / Linux 上でも検証する床テストを追加
  (`PureWindowsPath` / `ntpath` を注入した root 相対化 5 件、ヘッダー比較 5 件、
  ドライブ operand 判定 4 件、`O_BINARY` 2 件)。いずれも修正を外すと落ちることを確認
- Windows に存在しない機能のテストは Windows のみ skip (理由を明記): FIFO ×4、
  `chmod 000` による lstat 失敗、flock 前提のログローテーション ×2
  (Windows では回転しない設計で、それは既存テストが固定)、改行 / `"` を含む
  ファイル名、`NotADirectoryError` を作る state dir 破損
- Bash コマンドに埋め込む絶対 path は `as_posix()` にする (Git Bash では `\` が
  エスケープになるため。利用者も `/` で書く)

## 0.34.1

Windows 移植性の不具合修正。判定表は変えない。**テキスト I/O の encoding を
locale 依存から UTF-8 固定へ**。テスト件数: redact **1,485 → 1,497** /
check **174 → 182**。

### Fixed

- **同梱 `patterns.txt` の読込が Windows (`PYTHONUTF8` 未設定) で落ちて全 tool
  呼出が内部エラーになっていた**。`Path.read_text()` に encoding 指定が無く、
  Windows 既定の ANSI code page (西欧なら cp1252) で UTF-8 の日本語コメントを
  読もうとして `UnicodeDecodeError` になる。`UnicodeDecodeError` は `OSError`
  ではないので loader の `except OSError` に掛からず、`redact-sensitive-reads` /
  `check-sensitive-files` の**全**呼出が catch-all (`ask_or_deny` / internal_error)
  に落ちていた = 0.34.0 の「Windows でも通常判定を通す」は実際には機能して
  いなかった。0.34.0 の Windows CI 初回実行 (redact 1,812 / check 79 errors) の
  支配的原因。既定 / repo 同梱 / user / 旧パスの 4 tier すべてを **strict な
  UTF-8** (先頭 BOM は許容) で読むようにした。**UTF-8 として読めないファイルは
  `PatternsDecodeError` (`OSError` の subclass) にして既存の「読めない patterns」の
  扱いに乗せる** — 既定 patterns.txt なら全呼出元の `patterns_unavailable`、追加 tier
  なら warning を出してその tier を読まない。`errors="replace"` で読み進めると、
  cp932 等で保存された `秘密.txt` のような rule が U+FFFD の並びになって一致しなく
  なり、**警告も出ずに保護が消える**ため採らない (マージ前レビューの指摘)
- **hook envelope (stdin) の decode も locale 依存だった**。`sys.stdin.read()` は
  `sys.stdin` の encoding に従うため、`file_path` / `command` / `content` に日本語が
  あると (a) cp1252 に未定義のバイト (`あ` = E3 **81** 82 等) で
  `UnicodeDecodeError` → `stdin_parse_failed` の**誤 deny** (Read 側) /
  `internal_error` で報告が消える**無音 fail-open** (Stop 側)、(b) 未定義バイトを
  含まない文字列は**別の文字列に化けて**判定に使われる (機密パスの見逃し) の
  2 通りに割れていた。`_shared/streams.py` に `read_stdin()` を追加し、
  `sys.stdin.buffer` から bytes を読んで **strict な** UTF-8 で decode する
  (`buffer` を持たない差し替え stdin ではテキスト読みに fallback)。envelope 自体が
  不正な UTF-8 のときは `replace` で読み進めず例外にする — JSON 文字列の中の不正
  バイトが U+FFFD に化けて `file_path` / `cwd` が黙って別の値になるのを防ぐため
  (マージ前レビューの指摘)。例外は既存経路に乗り、PreToolUse は
  `stdin_parse_failed` の deny、Stop は `internal_error` + `systemMessage`
- **Stop hook の git 出力 decode** (`subprocess.run(text=True)`) も同じ理由で
  `encoding="utf-8", errors="surrogateescape"` に固定。git は `-z` では quote せず
  生バイトを返すため、非 ASCII のパスは cp1252 で化けて「そのパスは無い」に
  なっていた。`replace` ではなく **`surrogateescape` (無損失)** にしたのは、POSIX の
  ファイル名は UTF-8 の保証が無く、`replace` だと `bad-\xff/.env` と `bad-\xfe/.env`
  が同じ文字列に潰れて session ack の digest まで衝突する (片方を ack すると他方が
  黙る) ため (マージ前レビューの指摘)。ack の digest も同じ `surrogateescape` で
  元のバイト列に戻してから取る。従来 (POSIX / UTF-8 locale) はこの形のパスで
  `UnicodeDecodeError` → internal_error になっていたので、それも併せて解消。
  block の reason に載せるときは、そういうパスだけ不正なバイトを `\xff` の形で
  表示する (そのままだと `write_stdout` の `replace` で `?` に潰れ、どのファイルか
  分からない。マージ前レビューの指摘)。正当な UTF-8 の名前 (日本語名など) は
  従来どおりそのまま出す。表示は識別用で、shell にそのまま貼れる形ではない
- ログファイル追記 (`LOG_PATH.open("a")`) も `encoding="utf-8"` を明示 (衛生。
  ログ行は `_sanitize_detail` の ASCII ホワイトリストを通るため実害は無かった)

### Tests

- 床テスト 17 件を追加。いずれも**修正を外すと落ちる**ことを確認済み:
  patterns loader は `Path.read_text` の encoding 省略時だけ cp1252 に倒す wrapper で
  Windows 既定を模擬 (同梱 patterns の読込 / 日本語ファイル名 rule の非文字化け /
  日本語コメント)。stdin は子プロセスに `PYTHONIOENCODING=cp1252` を与えて
  Read (誤 deny しない) / Edit (pattern 一致の理由で deny する) / Stop
  (`cwd` が非 ASCII でも block を出す) を固定。git 出力は `locale` を patch して
  非 ASCII ディレクトリ配下の `.env` が化けずに報告されることと、`subprocess.run`
  の kwargs に `encoding="utf-8"` / `errors="surrogateescape"` が残ることを固定。
  非 UTF-8 の patterns (cp932 の user tier は warning + skip / 既定は `OSError` 送出 /
  BOM 付きでも 1 行目が効く) と、非 UTF-8 のパスのバイトが潰れないこと (macOS は
  そういう名前を作れないため、生バイトを出す子プロセスで実際の decode 経路を通す)・
  ack digest が衝突しないこと・block の reason で `\xff` の形に出て互いに区別できる
  ことを固定。不正な UTF-8 の envelope は PreToolUse で `stdin_parse_failed` の deny、
  Stop で `internal_error` になる (判定・走査に進まない) ことを固定
- テスト側のテキスト I/O (patterns fixture の helper 等) も `encoding="utf-8"` を明示。
  Windows (cp1252) では hook と同じ理由でテスト自身が落ちていた
- Windows 実機 / CI での再検証は未実施 (CI の `tests-windows` job は別 PR)。
  残る posix 前提 (`mkfifo` / `geteuid` / `O_BINARY` / gitdir の区切り等) は
  内部バックログで追跡

## 0.34.0

**判定境界の変化を 4 件含む** (内部バックログの判定境界バッチ、ユーザー判定済み)。
方針は従来どおり「確信 deny は機密 operand 確定 × 内容出力/破壊のみ、判断困難は
ハーネスに委譲」で、deny を増やす側の特例は作っていない。

テスト件数: redact **1,368 → 1,485** / check **165 → 174**。

### Changed

- **`.npmrc` を内容ゲートに変更 (deny → 条件つき allow)**。`.npmrc` は
  pnpm / yarn を使う repo でほぼ必ず commit される設定ファイル
  (`engine-strict` / `auto-install-peers` / `@scope:registry`) で、認証トークンを
  含むのは一部にすぎない。既定 patterns からは**外さず**、Read / Stop が
  既に開いている (開ける) ファイルの**中身**で確定するようにした:
  - 認証らしい行が 1 行も無い → Read は **allow**、Stop は**報告しない**
  - 認証らしい行がある → 従来どおり deny / 報告
  - 読めない / UTF-8 として decode できない / 64KiB 超 → deny / 報告 (fail-closed)

  「認証らしい行」= 行頭空白と `#` / `;` コメントを除いたうえで、**キー部**
  (最初の `=` の左。`=` が無ければ行全体) が
  (a) `//` で始まる、
  (b) `key` / `cert` / `keyfile` / `certfile` / `cafile` / `otp` / `_auth` /
  `_authToken` / `_password` / `username` / `email` / `always-auth` に完全一致、
  (c) `_auth` / `_password` / `username` / `email` / `always-auth` / `keyfile` /
  `certfile` / `cafile` を含む、
  または **値部**が (d) `scheme://user[:pass]@host` 形 (URL に埋め込んだ credential。`:` を省いた `TOKEN@host` も含める。
  credential。`registry=` / `@scope:registry=` / `proxy=` / `https-proxy=` など
  キー名を問わない) のいずれかに当たる行。大文字小文字を区別せず、キー名の
  `-` と `_` の差は吸収する。**値の有無は問わない** — `${NPM_TOKEN}` のような
  環境変数参照も deny 側に倒す (境界を「認証の設定行が存在するか」に固定して
  単純に保つため)。npm が読まないキー名 (`mytoken=`) は allow (設計上の受容範囲)。

  deny したときは reason の**先頭 1 行**に「認証設定行 N 件 (キー名: …)」を
  出す (**値は出さない**。キー名 5 件 + 「ほか N 件」の固定長)。0.34.0 で deny が
  「認証行が実際にある」という精密な信号になった一方、既存の鍵名要約は ini の
  keys-only scan なので `//registry…/:_authToken` を 1 件も拾わず、reason には
  無害な設定キーだけが並ぶ。根拠が読めないと「壊れたファイル」「除外レシピを
  足せば直る」と誤読され、保護を切る方向のナッジになる。

  Stop 側の判定は **working tree の内容**で行う (index / history に残る認証行は
  見ない)。既知の限界として README に明記した。

  **`Bash` / `Grep` / `Edit` / `Write` は不変** — `cat .npmrc` は従来どおり deny。
  Bash の operand は path とは限らない文字列で、operand ごとにファイルを開くのは
  設計変更にあたる。`.pypirc` / `.netrc` も内容に依らず deny のまま。
  判定は両 hook が `hooks/_shared/npmrc.py` で共有する。

- **既定 patterns に `*.env` を追加 (allow → deny)**。`*.envrc` があるのに
  `*.env` が無いという非対称で、`production.env` / `local.env` のような実在する
  命名が allow だった (`redaction/engine._detect_format` は 0.3.x から `foo.env` を
  dotenv ファミリーとして扱うと docstring に書いており、実装とも食い違っていた)。
  テンプレート除外 (`!*.example` 等) は従来どおり後勝ちなので `foo.env.example` は
  allow のまま。

  Bash 側の影響 (コーパス実測):
  - 意図どおり deny になる: `cat prod.env` / `head -n 5 local.env` /
    `mv old.env new.env` / `curl -o out.env …` / `tar -cf out.tar app.env`
  - `cat $X.env` が ask → **deny**。`$X` が何に展開されても末尾が `.env` なので
    basename が suffix rule に一致する (0.25.0 の救済 scan で「basename が変数に
    跨る」として ask 側に置いていた形)
  - **過剰 deny 側の副作用**: `ssh host 'cat app.env'` /
    `docker run img 'cat x.env'` / `git -c alias.x='!cat .env' x` が
    allow / ask → deny。spec を持たないコマンドに渡されたクォート文字列が
    suffix 一致する。いずれも実際に dotenv を読む形なので保護を落とす方向では
    なく、摩擦側に倒れているため受容した (床テストで開示)
  - **`cat *.env` は deny にならない** (変更なし)。glob operand の判定は既定
    rules への候補列挙ではなく dotenv literal stem への展開可能性だけを見る
    0.8.0 の縮約で、`*.env` は先頭ドットの `.env` には展開されない。候補列挙の
    復活は 0.8.0 で意図的に撤去した設計判断なので本版では戻さない
  - 変わらなかった重要ケース: `git commit -m 'fix .env handling'` (spec が
    `-m` の値を non-path と知っているため path 候補にならない)

- **Windows の無条件 deny を撤去 (deny → 通常判定)**。`__main__` 冒頭の
  `_is_unsupported_platform` (`hasattr(signal, "SIGALRM")`) が、**機密と無関係な
  Read も含め全 tool 呼出を deny** していた。根拠だった内部 soft-timeout は
  0.6.0 で撤去済みで本体は SIGALRM を使っておらず、外部 timeout 発火時の
  fail-open は**全 OS 共通** (公式ドキュメントで確定済み) なので、Windows だけを
  冒頭 deny することに対応する実際のリスク差が無かった。

  撤去後の Windows は **未検証**であって**保護なし**ではない: 内部失敗は従来
  どおり catch-all の `ask_or_deny` / `make_deny` に倒れ (fail-closed)、
  `core/safepath.py` は `O_NOFOLLOW` / `O_CLOEXEC` が無い環境ではそのフラグを
  落として `classify` の lstat 判定に依存する fallback を持つ。**実機・CI での
  検証は未実施** (Windows CI は別チケット)。docs の「Windows は fail-closed で
  deny」「Step 0-c は将来更新予定」という旧記述も実態に合わせて直した。

### Added

- **`PreToolUse(Grep)` の最小対応**。`output_mode: "content"` の Grep は
  一致行をそのまま返すため、機密ファイルを指した Grep は値の一部をコンテキストに
  載せる。`tool_input` の `path` / `glob` だけを見て判定する:
  - `path` が機密名の**通常ファイル** → deny
  - `glob` が literal で機密名、または dotenv stem に展開されうる glob
    (`.env*` / `**/.env`) → deny (Bash operand と同じ規則を再利用)
  - `glob` がそれ以外の**ワイルドカード**を含む (`*.py` / `*.pem` / `id_rsa*` /
    `*.env` / `*.{ts,tsx}`) → **`ask_or_allow`** (default=ask / autonomous=allow。
    Bash operand の `glob_uncertain` と同じ三態)
  - `path` がディレクトリ / 存在しない / 非機密、`path` も `glob` も未指定、
    `glob` が非機密の literal → allow
  - `path` が機密名の symlink / 特殊ファイル → ask (bypass 下は deny、Read と同じ)

  ブレース展開 (`{a,b}`) は**分岐ごとに**判定して最も強い結論を採る
  (`{.env,*.py}` → deny)。Bash 側には同等の機構が無い (`{` は hard-stop として
  `ask_or_allow` に倒れるだけで展開しない) ため、これは Grep だけの扱い。
  結論は deny 方向にしか動かず、展開できない形 (閉じていない / 上限超) は ask。

  **`ask` を作らないのはディレクトリ走査だけ**: 配下の機密ファイルの行が返る
  経路は Bash の `grep -r X .` と同じ既知の限界として allow にする
  (`python -m venv .env` のように機密名のディレクトリがある repo で全検索が
  止まるのを避けるため)。deny reason に minimal info は載せない — Grep は
  判定時点でファイルを開いていないため。

  揃え先は Bash の **positional operand** (`grep X *.py` = ask)。Grep の `glob`
  は「検索対象を絞る filter」なので `grep -rn X --include='*.py' .` (実測 allow)
  が真の同型とも読めるが、**過剰 ask 側**に倒してある。先頭ドットの扱いだけは
  Bash と違い、ripgrep (gitignore 流) の意味論で `*.env` / `[.]env` / `?env` を
  deny にする (`rg -g '*.env'` は `.env` を検索するため。`*` / `dir/**` は走査
  そのものなのでディレクトリ走査と同じ扱い)。autonomous mode で allow
  に倒れたときの `additionalContext` の 1 文は Bash と同じ絞り
  (`_gate_lenient_note`) を通すので、`*.pem` には載り `*.py` には載らない。

  > **`Grep` ツールは macOS / Linux の既定では tool set に載らない** (公式
  > tools reference のとおり、これらの OS では Claude は Bash の `find` /
  > `grep` を使う)。実際に呼ばれるのは Windows 既定 / `--tools`
  > `--allowedTools` で明示指名 / Bash が deny されている / subagent の tools に
  > Grep があって Bash が無い場合。この matcher は「第一級の読み取り経路を
  > 塞ぐ」ものではなく、**Bash 経由の `grep` と判定を揃えるための対称性**の
  > 対応 (同じ版で Windows の無条件 deny を撤去したため、Windows 既定の経路が
  > 実際に意味を持つようになった)。`tool_input` の実形は CLI 2.1.278 で実測し、
  > fixture (`tests/fixtures/envelopes/grep.json`) と README に記録した。

  `Glob` (パス列挙のみで内容を返さない) と `NotebookEdit` は引き続き対象外。

### Fixed

- **gawk の `@include` / `@load` を動的構文として検出**。どちらもプログラム
  文字列の中からファイル (awk ソース / 共有ライブラリ) を読み込む構文で、
  `-f prog.awk` (`awk_program_file`) と同型。operand が 1 つも無いため
  `gawk '@include ".env"'` は operand scan で何も拾えず allow になっていた。
  `ask_or_allow` (default=ask、autonomous=allow) に倒す。検出は**語境界まで**
  見るので `awk '/x@loader/ {print}'` / `awk '{print "a@loadb"}'` のような
  「構文として成立していない `@load`」は allow のまま (空白は要求しないので
  `@include"lib.awk"` は拾う)。

  **この種の列挙は網羅を目指さない**: 引数を別プロセスに渡すオプションの一覧は
  本質的に不完全で、敵対的バイパス対策は本 plugin の非目的。未知のコマンド・
  オプションは従来どおり `ask_or_allow` に倒れるので列挙漏れがあっても後退は
  しない。**同類の指摘に対して個別対応は行わない** 旨を README の既知制限に
  明記した (対応するとしたら「列挙」ではなく設計の再検討として行う)。

### Docs

- `docs/MATRIX.md`: Read / Stop 表に `.npmrc` と `*.env` の行を追加、
  **Grep handler 節を新設** (`glob` の三態を Bash の glob 行と横並びにし、
  ブレース行を追加)、Bash 表の glob 行に「`cat *.env` は deny にならない」
  理由を明記、`ask_or_allow` 表に gawk `@include` / `@load` の行を追加、
  `*.env` の過剰 deny の例に `kubectl exec pod -- cat app.env` (裸の operand 形)
  を追加、プラットフォーム節を新設 (Windows 無条件 deny の撤去)
- `README.md`: `.npmrc` の内容ゲート節 / `PreToolUse(Grep)` 節を新設、
  既知制限の Windows (4) と Grep/Glob (6) を書き換え、「exec option を持つ
  コマンドの列挙は網羅しない」を既知制限 (7) として追加、Stop 節に
  「`.npmrc` の内容ゲートは working tree だけを見る」を既知の限界として追記、
  対応 OS とテスト件数を更新
- `docs/PATTERNS.md`: 既定一覧に `*.env`、`!.npmrc` レシピの文言を「認証行を
  含む `.npmrc` を意図的に許可する場合」に訂正、`_detect_format` 同期節に
  「逆向きの剥離」(実装が知っているのに patterns に無い) を追記
- `docs/DESIGN.md` / `docs/MAINTAINING.md`: Windows 記述と Grep/Glob の
  既知制限を実態に合わせ、責務境界に `grep_handler` / `_shared/npmrc` を追加

## 0.33.2

docs のみ。判定・コード無変更。

- `_lex` の算術文脈追跡 (`$((…))` / `$[…]`) が**追跡しない文脈**を docstring と
  MATRIX に明文化: 配列添字 `a[1<<2]=x` / `${a[1<<2]}` / `${#a[1<<2]}` と部分文字列
  `${x:1<<2:2}` では bash は `<<` をシフトとして解釈するが本 hook は heredoc 扱いの
  まま。偶然の delimiter に完全一致する行が後続にあるときだけ間の行が本文扱いで
  消える (無ければ fallback で行分割し deny)。裸の `[` は非クォートで日常的に現れる
  ため、`[` で算術状態に入ると heredoc 検出が広範囲に止まり悪化しうる — 意図的に
  追跡しない (マージ後の事後レビューの指摘)

## 0.33.1

`auto` mode で hook の `ask` がどう解決されるかの実機実測と、その記録 (docs のみ)。
**判定表の変化: deny / allow / ask / block のセルは 1 つも変わっていない。**
実装 (判定ロジック) も変えていない — 変わったのは docs 3 ファイルと
`core/output.py` の docstring / コメントだけ。

**利用者影響なし** (挙動は 0.33.0 と同一)。テスト件数も不変
(redact **1,368** / check **165**)。

### 実測: `auto` では hook の `ask` は allow ではなく denial に解決される

`ask_or_deny` は `bypassPermissions` だけを deny に倒し `auto` では `ask` を返すが、
`auto` は前段 classifier が許可判断するモードのため「classifier が hook の `ask` を
自動解決して allow にし、symlink 経由の `.env` Read が redaction なしで通る」懸念が
未実測のまま残っていた (2026-04-11 の実測は default / bypass / plan のみ)。

Claude Code 2.1.276 で実測 (nested headless: `-p` + `--permission-mode auto` +
`--output-format stream-json --include-hook-events` + stdin `< /dev/null`)。
`ask_or_deny` の auto 側を踏む 2 形 (Read: symlink の `.env` / Write: 親が symlink の
`.env`) と、対照の `deny` 2 形 (通常 `.env` の Read / Edit) を観測した:

- **`ask` は denial に解決される (安全側)**。`hook_response` の
  `"permissionDecision": "ask"` の直後に `subtype=permission_denied`
  (`decision_reason_type: "hook"`) が出て、`tool_result` は `is_error=true`。
  ツールは実行されず (Write のケースでファイルが作られていないことも確認)、
  permission 待ちのハングも 4 run とも無し
- よって **`ask_or_deny` に `auto` を加える必要は無い**。懸念は再現しないため
  判定は据え置き
- 副産物 1: denial に解決されるとき **`ask` の reason はモデルに届く**。
  「`ask` reason はユーザー UI のみ」(2026-04-11) は *ask が実際に提示された場合*の
  観測であり、提示され得ない headless では成立しない。`docs/DESIGN.md` /
  `docs/MATRIX.md` / `docs/MAINTAINING.md` の同記述 3 箇所を揃えて訂正
- 副産物 2: hook `deny` は `subtype=permission_denied` イベントを出さないが、
  hook `ask` の denial 解決は出す (`result.permission_denials` には両方載る)
- **対話セッション (TUI) の `auto` は未測定** (headless から TUI は駆動できない)。
  `docs/MAINTAINING.md` の再実測 Runbook step 7 の「headless で代用できるか未確認」も
  実測に合わせ、「素通りしないことの切り分けには使えるが、ダイアログ提示と
  ダイアログなし拒否の判別には使えない」と書き直した
- この観測から「`auto` を `LENIENT_MODES` から外すべき」は導けない
  (`LENIENT_MODES` は `ask_or_allow` の扱いで、`auto` の収録根拠はハーネス委譲方針
  という設計判断) 旨も `core/output.py` のコメントに明記

## 0.33.0

docs 精度 (条件付き metadata-only の記述) / lenient allow の Claude 向け開示 /
Stop block 後の摩擦低減 / 同型テストの subTest 畳み込み (内部バックログ 4 件)。
**判定表の変化: deny / allow / ask / block のセルは 1 つも変わっていない。**
0.33.0 が変えるのは (a) docs の記述、(b) allow に載る `additionalContext`、
(c) Stop block reason の案内文、(d) テストの構造。

**利用者影響**: (1) autonomous mode で「静的判定できないまま通った」ことが、
機密に触れうるコマンドに限って Claude にも伝わる、(2) Stop block 直後の対処で
承認ダイアログが挟まらなくなる、(3) docs が「option / action が deny を決める」と
誤読される箇所が解消。
テスト件数: redact 1,387 → **1,368** / check 164 → **165**
(redact の純減は「同型ケースの subTest 畳み込みで 1,361 まで減らした」+「開示の
絞りの床テストを 7 件追加した」の合算。畳み込み側の格子点は 55 → 180 に増えている)。

### MATRIX / DESIGN / README の「条件付き metadata-only」記述を実測に合わせた

- `file -f` / `--files-from`、`wc` / `du` の `--files0-from`、`tree --fromfile`、
  `find` の危険 action (`-exec` / `-delete` / `-fls`)、`git rm` (plain /
  `--pathspec-from-file` / 未知・省略形 option) について、docs が
  「**その option / action を含む形は deny**」と読める簡略表現になっていた。
  0.25.0 に `git ls-files` で一度訂正したのと同じ誤り
- 実態は **metadata-only の allow-list から外れて operand scan に回るだけ**で、
  deny になるのは **operand に機密 path 候補があるときだけ**。
  `file -f list.txt` / `wc --files0-from=list.txt` / `git rm list.txt` /
  `find . -name list.txt -delete` はいずれも allow、option だけで operand が無い
  `file -f` / `git rm` も allow
- **推論ではなく実プロセスで 60 形を分類し直してから書き換えた** (前回この
  訂正を見送った理由が「未実測のまま推論で書き換えると同じ過ちになる」だったため)。
  実測表は `docs/MATRIX.md` の「実測ログ (条件付き metadata-only)」節
- あわせて「リスト読込 option が指す先の**中身**は静的に読まない」ことを明記した
  (`file -f list.txt` の `list.txt` が機密 path を含んでいても allow)
- **実装は変更していない** (docs と、同じ誤読をしていたコード内コメント 2 箇所のみ)。
  実測で得た境界は
  `tests/test_bash_handler.py::TestConditionalMetadataOnlyOperandScan` に
  床テストとして固定した (非機密 operand の allow 側 15 形 × 5 mode +
  機密 operand の deny 側 15 形 × 5 mode + operand 無し 7 形 × 5 mode)

### lenient allow を `additionalContext` で Claude に開示する (対象は絞る / 判定は不変)

- 公式 hooks reference の逐語: `permissionDecisionReason` は「For `"allow"` and
  `"ask"`, shown to the user but not Claude」。`ask_or_allow` が autonomous mode
  (`auto` / `bypassPermissions` / `plan`) で allow に倒したとき、**なぜ通ったのかが
  Claude にまったく届いていなかった** (実測で全 Bash 呼出の 4 割強がこの経路)
- Claude に渡せる唯一の PreToolUse チャネル
  `hookSpecificOutput.additionalContext` に、固定 1 文
  (`core/output.py::LENIENT_ALLOW_CONTEXT`) を載せる
- **`permissionDecision` は出さない** — 明示 `"allow"` を出すとハーネス側の確認を
  スキップさせる意味になり allow が強くなる = 判定境界の変更になるため。
  `is_allow` / `decision_of` の結果は素の allow と同一
- 静的に「機密でない」と確定した allow (operand scan の通過 / metadata-only) には
  付けない。deny / ask にも付けない (それらは reason が Claude に届く)
- 文面は**固定**で command / path / 値を含めない (reason 側の minimal-info 原則と
  同じ)
- **載せる対象は lenient allow の全件ではなく、「コマンド文字列に機密パターン
  らしい token が含まれる」ものだけ** (`_gate_lenient_note` /
  `_has_sensitive_looking_token`)。lenient allow は全 Bash 呼出の 4 割強なので、
  全件に載せると note 自体が `permissionDecisionReason` のノイズ回避方針と同じ
  問題をコンテキスト側で起こす。固定 1 文は**混入量の上限**、絞りは**頻度**を
  決める別の軸で、どちらかだけでは足りない。`bash -c 'cat .env'` / `cat *.key` /
  `{ cat .env; }` は載せ、`bash -c 'date'` / `cat *.log` は素の allow に戻す
  (**判定はどちらも同じ allow**)
- 絞りの判定は静的な文字列一致のみ: `shlex` (`punctuation_chars=True` — 素の
  `shlex.split` では `{ cat .env; }` が `.env;`、`(cat .env)` が `.env)` になって
  一致せず、機密を読んでいるのに開示が落ちる形が 8 つ出る) で分解し、各 token の
  basename 部分と `=` 後尾 (`--file=.env`) を既存 rules (`is_sensitive`、
  basename 形のみ) に掛ける。glob / 変数は**展開しない**ので `cat *.key` は
  載せるが `cat id_*` / `cat $SECRET` は載せない — 判定不能な token は「含む側」に
  倒さない
- 片側に倒した点 (いずれも**開示しない側**): path 形 rule は評価しない /
  64KB 超の command は分解しない (`shlex` は長い単一 token で超線形) / 抽出時の
  例外。note は情報であって保護ではないため、取りこぼしは許容し判定には影響させない
- segment ループを跨ぐ持ち回りが必要なのは、lenient allow が `{}` 相当の allow で
  `decision_of` では素の allow と区別が付かないため
  (`handlers/bash_handler.py::handle` の `lenient_note`)

### Stop block が案内する追記操作の実行手段を明記した (判定は不変)

- block 直後に案内どおり `.gitignore` / `patterns.local.txt` へ追記しようとすると、
  `echo '.env' >> .gitignore` のようなシェルリダイレクト形が Bash 判定の residual
  metachar 経路で `ask_or_allow` に落ちる (default / acceptEdits / dontAsk で ask)。
  deny ではないので機能は損なわれないが、**block → 承認ダイアログ**の 2 段の摩擦に
  なり、「plugin が案内した手順を実行するのに plugin が承認を求める」形だった
  (0.19.0 に `git rm --cached` を metadata-only へ入れて解消した自己矛盾と同型)
- **判定表を変えず**、案内する実行手段を Edit / Write ツールへ寄せた
  (`.gitignore` / `patterns.local.txt` への Edit / Write は機密パターンに一致しない
  ため全 mode で allow)。リダイレクト形を lenient 側の特例にする案は「deny 強制の
  特例を作らない」の裏返しとして allow 側の特例も増やさない方針から採らない
- reason に書くのは手段だけ (`Edit で追記`)。理由を docs へ寄せているのは文字数
  予算の制約で、**床入力の余裕は 22 文字しか残っていなかった** (0.32.0 実測。
  コード内コメントが「116 文字」と書いていたのは 0.31.0 以前の値で、測り直して
  訂正した)。今回の追加は +11 文字で、残りの余裕も 11 文字
- 再発検知: redact 側の
  `tests/test_e2e.py::TestE2ERecommendedRemediesPassBashHook` が「reason 中の
  backtick コマンドを抽出して Bash hook に通す」既存の仕組みを持つので、抽出語に
  `echo` / `printf` / `cat` / `tee` / `sed` を足した。案内文にリダイレクト形が
  紛れ込んだ瞬間に落ちる

### D2 (テスト総数整理) を「同型ケースの subTest 畳み込み」として着手

- 目標を **件数削減から「同型の畳み込みで格子点を増やす」に再定義**した。
  件数を目的にすると形状カバレッジを削る危険があり、過去の重大不具合 3 件は
  いずれも「件数では見えない入力形状の空白」が原因だった
- `ask_or_allow` に倒れる 6 クラス (`TestHardStopLenient` /
  `TestInputRedirectAskOrAllow` / `TestShellKeywordLenient` /
  `TestOpaquePrefixAskOrAllow` / `TestPrefixWithOptionsOpaque` /
  `TestGlobUncertainAskOrAllow`) を `AskOrAllowMatrix` 土台に畳んだ。
  **メソッド 55 → 12、格子点 55 → 180** (36 形 × 5 mode)
- 畳む前は「コマンド 1 形 × その場で選んだ mode 1〜3 列」で、**形ごとに測る mode
  がまちまち**だった (`coproc cat .env` は default だけ、`cat "$X"` は 3 列)。
  土台が mode 5 列を必ず回すので網羅性は落ちるどころか増えている
- 土台は `unittest.TestCase` を継承しない (空 `CASES` で「常に通る 2 件」が
  収集されるのを防ぐ)。`CASES` 空のまま使う事故は各メソッド冒頭の assert で落とす
- 残りの D2 スコープ (`test_bash_handler.py` のその他の同型群) は未着手

## 0.32.0

rule の読み込み経路・deny reason の折り畳み・ログ量・Stop hook の時間予算を
まとめて改善 (内部バックログ 6 件 + マージ前レビューの指摘 9 件)。
**判定表の変化: deny / allow / ask のセルは 1 行の新設のみ** —
`__main__` の envelope 読み取りで **0 byte stdin が無音 allow から deny に変わる**
(唯一の fail-open 分岐だった)。それ以外の deny / allow / ask / block の表は
1 セルも変わっていない (Stop 表には可視化の行が 4 行増えたが、block するか
しないかの向きは既存行と同じ)。

> **「判定表 1 行のみ」= 「結果が変わらない」ではない**: 判定表のセルは「どの
> 状況でどちらに倒すか」の対応なので不変だが、repo 同梱 tier は **rule ソースの
> 追加**である。このファイルを置いた repo では `!` 行でそれまで機密だった
> ファイルが非機密になり、include 行でその逆も起きる = **verdict 自体が変わる**。
> 判定表の不変性は「同じ rule なら同じ結果」の意味に留まる。
**利用者影響**: (1) worktree セッションで `[project:]` の除外が効くようになる、
(2) repo に commit して共有できる patterns tier が増える、(3) `head` / `tail` /
`grep` の deny reason が予算超過時に閉じタグ・note を保てる、(4) `SFG_LOG_LEVEL`
でログ量を減らせる (既定は現状維持)、(5) Stop hook が時間予算を超えたときに
「検査が不完全」と表示する。
テスト件数: redact 1,323 → **1,387** / check 148 → **164**。

### `[project:]` セクションが worktree で効かず、`~` も展開されなかった

- `claude --worktree` / `--bg` / sub-agent の `isolation: worktree` はいずれも
  別 checkout (`<repo>/.claude/worktrees/<name>` 等) でセッションを開き、
  `$CLAUDE_PROJECT_DIR` も **worktree 自身のパス**になる。main repo のパスで
  書いた `[project:...]` セクションは文字列完全一致しないため、**0.15.0 で
  入れたプロジェクト固有の承認済み除外が worktree 作業では黙って無効化**され、
  承認したファイルで再び block されていた
- `_project_section_keys` を追加し、worktree では **main repo root を第 2 候補**
  として足す (`.git` ファイルの `gitdir:` → `commondir` を辿る。`git` コマンドは
  呼ばない)。第 1 候補は従来と同じ値なので、worktree のパスをヘッダーに書いて
  いた場合の一致挙動は変わらない
- submodule の `.git` も同じ `gitdir:` 形式なので、`worktrees` path 要素と
  「共有 git dir の basename が `.git`」を要求して誤検出を防ぐ (誤検出すると
  project key が superproject に差し替わり読み込む rule が黙って変わる)
- **path 形 rule の基準 root (`resolve_project_root`) は worktree のまま**。main
  repo root にすると worktree 配下のファイルが「root 配下でない」と判定され
  path 形 rule が一切効かなくなる。worktree は同じツリー構成を持つので、main
  repo root のセクションに書いた `!config/prod.pem` は worktree でも一致する
- `[project:~/work/repo]` を `os.path.expanduser` で展開する。展開前は `$` を
  含まないため書き損じ警告にも掛からず**完全に無音**で捨てられていた

### 除外レシピが user 単位ファイルにしか書けず、共有も CI も不可能だった

- `<project root>/.claude/sensitive-files-guardrail/patterns.txt` を user 単位
  ファイルに**加えて**読む tier を追加。commit できるので貢献者・CI に共有され、
  テスト fixture / サンプルのダミー鍵を持つ repo で**全員が毎セッション同じ
  block を踏む**状態が解消する (従来は各自がホーム配下に書くしかなく、CI では
  そもそも効かなかった)
- 連結順は **既定 → repo 同梱 → user** (last-match-wins なので
  `user > repo > 既定`)。repo が持ち込んだ除外をユーザーが自分のファイルに
  include 行を書き足すだけで打ち消せる向きにした
- **`!` 除外だけでなく include 行も有効**。include は保護を足す方向にしか働かない
  (fail-toward-deny) 一方 `!` 除外は保護を外す方向に働くので、除外だけを許して
  include を禁じると「リスクのある側だけ許可」になるため
- 残存リスクの開示: commit された `!` 行はそのまま効くので、clone した repo が
  保護を弱めることがありうる (共有を可能にする目的の裏側)。読み込み時に固定
  トークン `project_patterns_in_use` を記録する (Read / Bash は
  `~/.claude/logs/redact-hook.log`、Stop は stderr) ので「なぜ block されないか」
  を辿れる。詳細は [PATTERNS.md](docs/PATTERNS.md) の同節
- Stop hook の恒久除外レシピにこの経路を 1 行追記。文言が極端に短いのは文字数
  予算の制約 (床テストの入力は素で予算まで 116 文字しか余裕が無い。実測値は
  `_SHARED_RECIPE_NOTE` のコメントに記録)

### `head` / `tail` / `grep` の deny reason が予算超過で盲目 cut されていた

- `read_partial` / `search` の builder は `dotenv_info["keys"]` を `<DATA>` 包装
  **なしで**直接展開していたため、0.26.0 で入れた折り畳みが対象を見つけられず、
  3KB 超過時は旧来の盲目 byte cut のままだった。実測 (300 鍵の `.env`):
  `head -n 250 .env` → 3,072 byte + `...[truncated]` で **`</DATA>` 閉じタグ・
  末尾 note・除外案内が鍵行の途中で欠落**
- `_rewrap_data_block` を追加し明細行を `<DATA>` ブロックに包み直す。包装は
  自前で組まず `file_render` の header 3 行と閉じタグを流用する (`core` から
  `redaction` を import すると依存が逆流するため)
- 総数の見出し (`keys (先頭 N, 全 M 件):` / `matched_pattern_keys:`) は
  **ブロックの外**に残す。中に入れると総数が切り出し件数に化け、省略マーカーの
  件数計算と噛み合わなくなる
- 鍵名エコー (`matched_pattern_keys:` / `nomatch_pattern_keys:` /
  `pattern_keys:`) を 20 件 + `... (N more)` で畳む。この 1 行は可変長で、grep
  pattern が多数の env-var 名を含むと**固定側だけで予算を超え**、折り畳み予算が
  負になって結局盲目 cut に落ちていた
- 実測 (300 鍵): read_partial 3,033 byte / search 3,047 byte、いずれも閉じタグ +
  header の免責 + 省略マーカー + 除外案内が全て残る。**判定は不変** (実ファイル
  300 鍵 + 全 5 mode の E2E で固定 — builder が例外を投げると catch-all が deny を
  ask に倒すため、文字列だけの単体テストでは塞げない)
- **予算内に収まる入力でも出力は byte 一致ではない** (マージ前レビューの指摘):
  既存の行 (`keys (先頭 N, 全 M 件):` の見出し / 各鍵行 / 免責 note) は byte 一致
  だが、`<DATA ...>` の header 3 行と `</DATA>` の**計 4 行が増え**、免責 note が
  ブロックの**内側** (閉じタグ直前) に移る。鍵名エコーは 20 件以下なら従来と
  完全一致で、21 件から `... (N more)` に畳まれる。「出力が 1 文字も変わらない」
  ではなく「**既存行は byte 一致 + 包装が付く**」が正確

### `redact-hook.log` が allow 経路の INFO で増え続けていた

- 0.27.0 のローテーション (5MB / 1 世代) は入れたが量そのものは減っていなかった
  (実測 7.3MB / 12 万行)。「この呼出は allow 経路か」は記録時点では決まらない
  (`ask_or_allow` の結果は runtime の `permission_mode` 依存で、同一コマンド内の
  後続 segment の deny が先行の ask/allow を上書きする)
- `core/logging.py` に `begin_deferred` / `flush_deferred` を追加し、`__main__` が
  `_dispatch` を包んで **判定確定後にまとめて emit** する。有効レベルは
  allow → INFO、deny / ask → WARNING 相当
- `SFG_LOG_LEVEL` (`DEBUG` / `INFO` / `WARNING` / `ERROR`) が閾値。
  **既定 (未設定・不正値) は `INFO` で出力は従来と完全に同一** — 量対策は opt-in
  (`bash_classify` の分類分布の計測が既にこのログを前提にしているため)。
  行の label は `INFO ` のままなので既存の grep / 集計は壊れない
- `log_error` は level に関わらず必ず書き、遅延中はバッファを先に吐いて順序を
  保つ (error 時は最終判定が未確定で leveling できないため全部出す側に倒す)

### 0 byte stdin が無音 allow に倒れていた (**判定表に 1 行新設**)

- `_read_envelope` は 0 byte stdin のときだけ `{}` を返しており、各 handler が
  必須フィールド欠如で `make_allow()` に落ちて **stderr もログも出ない無音
  allow** になっていた。`__main__` 自身の方針 (「envelope が読めないと bypass
  判定もできない → 最厳 deny」) と矛盾する唯一の fail-open 分岐
- 専用 category `stdin_empty` と専用 reason 文で **deny** に倒す。reason は
  「壊れた JSON」ではなく「envelope が 1 byte も来なかった」= 起動経路の異常
  として、確認先 (hook 定義 / ラッパスクリプト / stdin のリダイレクト) を案内する
- `ask_or_deny` を採らなかった理由: envelope が無いと `permission_mode` が読めず
  `ask_or_deny` は `make_ask` に落ちるが、Phase 0 実測のとおり bypassPermissions
  下では ask はそのままツール実行に通るため、直そうとしている fail-open が
  その mode で残る
- 空白のみ (`"   \n"`) は 0 byte ではないので従来どおり `stdin_parse_failed`

### Stop hook の git 呼出が hook timeout を超えうるのに無音だった

- Stop timeout は 15s で、到達すると Claude Code は hook を kill して**出力を
  discard** する = 報告が 1 byte も出ない無音の fail-open。にもかかわらず
  `subprocess.run(timeout=10)` の**呼出単位の上限しか無く**、`rev-parse` /
  `ls-files` 系 / submodule のネスト段数ぶんを直列に呼ぶため合計は容易に超える
- `budget.py` に `Deadline` (予算 12s) を追加し、**git 呼出とパターン照合ループの
  両方**が同じ締切を共有する。1 回の git timeout は「残予算と 10s の小さい方」、
  予算切れなら git を呼ばずに stderr `git_budget_exceeded` を出す
- 打ち切りを黙らない (元の指摘の本体): 検出 0 件なら `systemMessage` で
  「このターンは検査が**不完全**です (「機密なし」ではありません)」+ `.gitignore`
  高速化の案内。1 件以上あれば block reason の冒頭に「一覧は不完全です」を添える
  (予算超過時だけ付く条件付きの行なので通常時の文字数予算は消費しない)
- `deadline` を渡さない呼出は従来どおり固定 10s (後方互換)
- 予算 (12s) と `hooks.json` の Stop timeout (15s) は別ファイルにあるため、
  「予算が timeout より 1 秒以上小さい」ことをテストで突合する (timeout を下げると
  予算が黙って無意味になり、この修正が直した無音 fail-open に戻るため)
- **トレードオフの開示**: 検査に **12〜15 秒かかっていた repo では、旧版は完走して
  全件報告できていたのに本版は打ち切って一覧が減る**。判定表 (block / pass) は
  変わらないが**報告内容は減る**方向の変化で、mutation テストでは原理的に検出
  できない型 (旧版が拾えていた入力を落とす)。15 秒に到達すれば旧版は報告が
  丸ごと消える (kill + discard) ので「部分報告 + 打ち切りの明示」の方を選んだ。
  打ち切りは必ず表示されるので、黙って減ることはない
- 開示: チケット本文は原因を「git 呼出の timeout 合計」としていたが、本文自身の
  レビュー補正で「実際の律速は照合コストで根本原因は 0.23.0 で解消済み」と覆って
  いる。本変更は**どちらが律速かに依存しない防御**であり、名指しされた原因の
  修正ではない

### マージ前レビューの指摘 (可視化 3 件 + 契約 1 件 + 開示)

上の 6 件を入れた直後のレビューで、**同じリリース内で新しく足した経路が可視化を
失っている**型が 2 つ見つかった (「黙って `[]` を返すな」を直した版が、別の機能で
別の記録を黙らせていた)。

- **Stop: 時間予算の超過 + 検出集合が全 ack 済みで完全無音だった** — 0.19.0 の
  once-only (`digests <= acked` で exit 0) が予算を見ずに早期 return するため、
  打ち切りで**部分集合しか拾えず、その部分集合が既に報告済みだった**ターンは
  stdout / stderr とも空になり「完走して新規なし」の沈黙と 1 byte も区別できな
  かった (未走査領域に新しい機密があっても可視化経路が全部飛ぶ)。
  `_budget_notice_or_zero` を通して必ず見せる。判定表に 1 行追加 (block するか
  しないかは変えない)
- **repo 同梱 tier の記録が `SFG_LOG_LEVEL=WARNING` で消えていた** — repo の `!`
  行で allow に倒れた呼出は最終判定が allow なので、遅延ログの leveling で
  `project_patterns_in_use` が落ちる = **保護が外れたまさにその呼出の記録だけが
  消える**。README / docs が残存リスクの緩和策として公表している記録なので、
  `core/logging.py` に「**レベル固定で積む** (leveling 対象外)」マーク
  (`log_info(..., always=True)`) を足して残す。書く位置と順序は他の INFO と同じ
  (`log_error` のような即時書込・順序入替はしない)
- **Stop: 空 stdin / 非 JSON / dict でない入力が完全無音だった** — fail-open
  (exit 0、block しない) は方針どおり維持したまま、stderr に
  `envelope_unreadable: <kind>` を 1 行出す (`empty` / `not_json` /
  `not_an_object` / `EOFError`)。他の失敗経路 (`patterns_unavailable` /
  `git_unavailable` / `internal_error` / `scan_incomplete`) が全て stderr に
  1 行出すのとの非対称も解消。判定表に 1 行追加。
  **`OSError` は breadcrumb で握らない** — 握ると stderr 1 行
  (`claude --debug` のログにしか出ない) だけになり、従来 catch-all が出していた
  `systemMessage` (UI に出る) を失う = breadcrumb を足した結果として可視性が
  下がる。stdin が OS レベルで壊れている状況は `internal_error` 経路に回す
- **書き損じヘッダーの警告が tier をまたいで 2 回出ていた** — 警告済み種別の集合が
  パーサ呼出ローカルだったため、同じ typo が repo 同梱と user の両方にあると
  「種別ごとに 1 回」という docstring の契約が破れていた。`load_patterns` が
  1 つの集合を全 tier (repo 同梱 / user / rename 前の旧 user) に引き回す。判定は不変
- **開示 (docs のみ、コードは変えない)**: repo 同梱 tier は `.claude/` を
  `.gitignore` している repo では commit できず、**置いた本人の手元だけで効く**
  (貢献者・CI では不在。しかも本人の手元では `project_patterns_in_use` が出るので
  「効いている」と見える)。`git check-ignore` での確認と
  `!.claude/sensitive-files-guardrail/` の negation を README / PATTERNS.md に明記
  した。未 commit だと `git worktree add` が持ち込まないため worktree セッションで
  tier が丸ごと消えること、repo 同梱ファイルでは `[project:]` ヘッダーが通常不要
  (typo は全貢献者の全 Read / Bash / Edit / Write に警告 1 行を付ける) ことも追記。
  **コード側で `[project:]` の全候補を探索する fallback は採らない** — 発火条件が
  「main repo で untracked / ignored」= まさに「本人の手元だけで効く」状態であり、
  貢献者と CI には依然何も見えないまま、本人が気付ける唯一の signal (worktree で
  消える) を潰して divergence を深めるため
- 同レビューで **submodule の worktree**
  (`<super>/.git/modules/<name>/worktrees/<wt>`) も `_main_repo_root` が `None` に
  なること (効いているのは `worktrees` 要素の guard ではなく commondir の解決先)
  を実測で確認し、docstring と PATTERNS.md の条件一覧に足した

## 0.31.0

block 時に返す minimal info の**誤情報** 3 件と、テスト隔離の欠陥 1 件を修正
(内部バックログ 5 件 + マージ前レビューの指摘 11 件)。**判定境界の変化: なし** —
deny / allow / ask / block のどの表も 1 セルも変わっていない。変わるのは reason に
載る情報と表示タグだけ。
**利用者影響**: (1) BOM 付き / UTF-16 の `.env` で今まで消えていた鍵名が出る、
(2) `dev_` / `test_` / `staging_` / `local_` 接頭の**実トークン**が
`<placeholder>` ではなく `<set>` と表示される、(3) Stop hook の block reason に
「沈黙は対処成功の証拠ではない」開示が 1 段落増える。
テスト件数: redact 1,272 → **1,323** / check 146 → **148**。

### BOM / UTF-16 の `.env` を「空ファイル」と報告していた

- 全経路が `raw.decode("utf-8", errors="replace")` の一択だったため、
  **BOM 付き UTF-8** では残った U+FEFF に行頭 regex (`^\s*` / `^`) が一致せず
  **先頭 1 鍵が黙って消え**、**UTF-16** では全バイトが U+FFFD になり
  `entries: 0` / `(no entries)` = 生きた DB パスワード・JWT 秘密を含むファイルを
  「空」とモデルに伝えていた (verdict は deny のままなので値は漏れない)
- `redaction/decoding.py` を新設し、**BOM → BOM 無し UTF-16 → UTF-8** の順で
  推定してからデコードする。UTF-32 の BOM は UTF-16 の BOM を接頭辞として含む
  (`FF FE 00 00`) ので UTF-32 を先に判定する。BOM 無し UTF-16 は先頭 512 byte の
  **NUL のパリティ偏り** (LE = 奇数 index / BE = 偶数 index) で判定し、密度では
  なくパリティを見ることで NUL を多く含むだけのバイナリを巻き込まない。閾値の
  根拠 (実測) は `redaction/decoding.py` の docstring と
  [DESIGN.md](docs/DESIGN.md) を参照
- パリティ条件だけでは **NUL がパリティ整列したバイナリ**を落とせなかった
  (16bit PCM / ASN.1 DER の `02 02 00 xx` 形 TLV / `(0x?? 0x00)*`)。誤判定すると
  `replaced` が False になるので取りこぼし note も出ず、代わりに
  `note: decoded as utf-16-be ...` という**断定の偽情報**が出る。推定を受け入れる
  前に、そのコーデックで先頭 512 byte を decode して**可読文字比率**が 0.90 以上
  であることを確認する。閾値はテキスト側の最小 0.970 (制御文字混入 UTF-16) と
  バイナリ側の最大 0.871 (ASN.1 DER 風) の間に置いた。**BOM がある場合は
  この guard を掛けない** (明示的な宣言を内容で覆さない)
- 適用箇所は inline 経路 (`engine.redact`) と Bash deny の minimal info
  (`file_render`) の **両方**。片方だけ直すと Bash の deny reason だけが
  鍵を取りこぼす
- 推定できない形式 (BOM も NUL も無い latin-1 等) は従来どおり UTF-8 +
  `errors="replace"` だが、**取りこぼしを 1 行の note で開示**する。BOM 無し
  UTF-32 も検出しない (誤検出ではなく取りこぼし方向)
- BOM 付き UTF-8 の note は「非 UTF-8」と書かない (実体は UTF-8 + BOM なので、
  コーデック名 `utf-8-sig` をそのまま出すと事実に反する)
- **32KB 以下の BOM 付き / UTF-16 の armored 鍵が `format: pem` に乗るようになった**
  (0.30.0 では `opaque` の keys-only scan に落ちていた)。デコード層が入った副産物

#### 32KB 超 (streaming) の対応範囲

切れ目は「chunk 間の状態が要るか」で決まる:

- **UTF-8 BOM は対応**。先頭 3 byte を落とすだけなので状態が不要
  (`keyonly_scan.scan_stream` の最初の chunk で剥離)。剥離前は行頭 regex が
  U+FEFF に一致せず **先頭 1 鍵だけが黙って消えて**いた — 0 件ではないので
  下記の保険も出ず、開示のないまま欠落していた
- **BOM 付き UTF-8 の armored 鍵 (単一 block) も対応**。PEM sniff が
  デコード層を通るようになった。`pem._BEGIN_RE` は `^` 固定なので BOM が残ると
  1 行目が一致せず、単一 block のファイルだけが `opaque` に落ちていた
  (複数 block のバンドルは 2 本目以降の BEGIN が行頭に来るため偶然通っていた)
- **BOM 無し UTF-16 / UTF-32 は据え置き**。chunk 境界を跨ぐ符号単位の状態が必要
- **UTF-16 の armored 鍵は意図的に `pem` 経路へ回さない**。`scan_pem_markers` は
  chunk を無条件 utf-8 としてデコードするため marker を 1 本も数えられず、
  `blocks: 0` を**断定**してしまう。誤情報を消すための変更で別の誤情報を作らない
  ように、keys-only scan に残して「鍵 0 件 + 保険の note」に倒した

### `entries: 0` を「空ファイル」と言い切らない (保険)

- 中身があるのに鍵が 1 件も拾えなかったときは、`(no entries)` /
  `(no keys matched)` に「エンコーディングか format が違うかもしれない」旨を
  添える。断定できない誤認を「不明」に落とす (dotenv / keys-only の両方)
- 発火条件は**過剰に広げない**。どちらも「命題は真だが誘導が誤っている」形を避ける:
  - dotenv は **parse 不能行数 > 0** で出す。「中身がある」(byte 数 > 0) だと
    空白のみ / 全行コメントの `.env` まで巻き込む。理解できている行
    (空行 / コメント / PEM marker / PEM 継続行) は数えない
  - keys-only は **`reason == "large"`** のときだけ出す。json/toml の parse 失敗で
    降りてきた場合は直後の `note: <FMT> parse failed — file may be malformed.` が
    原因を特定して言っているので、重ねると確定している話を不確かに見せる

### 予算超過時に免責 note が黙って落ちていた

- `core.messages._fit_data_block_core` は `</DATA>` の**直前 1 行**だけを
  `note:` 固定 tail として守っていた。0.31.0 でデコード注記を
  `build_reason(..., extra_notes)` 経由で **body の後ろ**に足したため、注記が付く
  入力クラス (BOM 付き / UTF-16 / 32KB 超) では per-format の免責 note
  (「実値は context に無い」) が最終行でなくなり、reason が 3KB 予算を超えたときに
  **黙って落ちていた** (0.30.0 以前は extras が実質 truncation 注記のみで到達
  しなかった)。連続する `note:` 行を最大 4 本までまとめて固定 tail にする
- 上限 4 は現状の最大本数 (0 件開示 + 免責 note + truncation 注記 + デコード注記)
  そのものなので、note を 1 本増やすと保護が静かに外れる。最大本数を assert する
  テストを置き、増やすときに上限の見直しを強制する

### placeholder 正規表現が実クレデンシャルを `<placeholder>` と誤標識していた

- `^(test|dev|local|staging)[_-]?\w*$` が広すぎ、`test_51H8xKq…` (Stripe テスト
  キー) / `dev_a8f3c2e1b9d7` / `staging_9f8e7d6c5b4a3210` /
  `local_dbpassword_x9f2` のような**実在するトークン**を軒並み placeholder と
  判定していた。`<placeholder>` は `<set>` を置き換えるので、モデルには
  「この鍵はまだ実値が入っていない (rotate / set 不要)」と伝わる = **見落としの
  方向**。環境名**そのもの**の完全一致
  (`^(test|dev|local|staging|development)$`) に絞った (`ENV=local` のような
  本来の目的は維持)。`development` は完全一致形なので alternation に含めてある —
  後続許容を外すのと一緒に落とすと `ENV=development` / `NODE_ENV=development` が
  `<set>` に退行するうえ、完全一致では実トークンを拾う穴が開かない
- `^<.*>$` も `<soap:Envelope>` / `<root attr="x">` のような XML/HTML の実値を
  拾っていたため、「名前らしい短いトークン」(`^<[\w .\-]{0,40}>$`) に絞った。
  `<html>` のような短いタグ名は原理的に区別できず残る (ヒューリスティックの限界)
- 失敗方向を docstring と [DESIGN.md](docs/DESIGN.md) に明記した:
  **疑わしければ placeholder と言わない**側に倒す

### 「不完全な対処」後の沈黙を「対処成功」と取り違えさせない

- Stop hook は報告済み集合を記録した後、同じ集合について次ターン以降 block を
  出さない。この沈黙は「報告済みか」だけで決まり **対処が有効だったかは見ていない**
  ため、tracked ファイルに `.gitignore` を追記しただけ (index からは外れないので
  対処として無効) でも「直った」ように見えていた
- block reason に「**block が出なくなっても対処が成功した証拠ではない**」ことと
  確認コマンド (`git ls-files <path>` の出力が空になること) を明記した。
  案内するコマンドが Bash hook を通ることは既存の e2e テスト
  (reason から backtick コマンドを機械抽出して通す) が固定している
- **ack 前に git で再確認して未解消なら ack しない**案は採らなかった: fire/skip の
  境界を動かすうえ、毎ターン再 block する側に倒れると 0.14.0 の離脱 (同じ block が
  出続ける) を再生産するため。0.23.0 の除外レシピの影響範囲開示と同じ
  「黙った挙動を informed consent に変える」方針

### テストの `sys.path` 汚染で並行ローテーションテストが flaky だった

- 両 hook はどちらも `tests` パッケージを持つため、Stop 側のディレクトリが
  `sys.path` の**先頭**に入るとプロセス全体で `tests` の解決先が入れ替わる。
  `test_logging.py` の並行ローテーションテストは `multiprocessing` の spawn 子
  プロセスを使い、子は target 関数を「モジュール名 + 関数名」で import し直すため
  `tests.test_logging` が見つからず `ModuleNotFoundError` で落ちていた
- 侵入経路は 2 つとも**テスト側**: (a) `checker` を import する 3 箇所の
  `sys.path.insert(0, ...)` → `_testutil.checker_dir_on_path()` (末尾に足す) に
  一本化、(b) Stop 側 `__main__.py` の in-process `exec_module` (本体が本番経路
  として自ディレクトリを先頭に挿入する) → `tests/test_e2e.py::_load_stop_entry`
  で前後に `sys.path` を保存・復元。**hook 本体の import 経路は変えていない**
- `unittest discover` はモジュールを `tests.` 無しの top-level 名で import するので
  この invocation では再現せず、`python3 -m unittest tests.test_e2e
  tests.test_logging` のような dotted-module 実行でのみ 100% 再現する (= flaky に
  見えていた)。不変条件 (`PathFinder.find_spec("tests", sys.path)` が自 hook 側を
  指すこと) を `tests/test_shared_import.py` で固定した

### テスト形状カバレッジ

- BOM / UTF-16 のテストが 0 件だったため、3 パーサ (dotenv / yaml / keys-only) ×
  5 エンコーディングのマトリクスを追加 (`tests/test_decoding.py`)。入力は
  `fixtures/keys/` と同じ方針で**バイト列を commit せず** 1 本の UTF-8 ソースから
  再エンコードする (`tests/fixtures/encodings/README.md`)
- 初版は `engine.redact` 側だけをマトリクスで固定していたため、**Bash deny 側
  (`file_render`) のデコードを 0.30.0 に戻す mutation が両 suite すべて green で
  通り抜けた**。`render_for_bash` 経路のマトリクスを追加し、「片方だけ直すと
  Bash の deny reason だけが鍵を取りこぼす」という修正理由そのものを保護した
- keys-only 用のサンプルが dotenv サンプルの別名で、マトリクスが**同一入力を
  2 回**通していた。`[section]` 見出し + `KEY : value` (コロン形) の別形状にして、
  `keyonly_scan` 側の経路を実際に通す
- 追加した全テストは、対応する実装行の mutation (デコード層の無効化 / BOM 判定順の
  逆転 / パリティ支配条件の除去 / 可読比率 guard の除去と閾値 1.0 への引き上げ /
  末尾 note 保護の 1 行化と上限の引き下げ / streaming の BOM 剥離の除去 /
  PEM sniff の巻き戻しとコーデック gate の除去 / 開示行と gate 条件の巻き戻し /
  regex の巻き戻し / keys-only の `:` 受理の除去 / `sys.path` 復元の削除) で
  先に落ちることを確認済み。すべて `failures` で検出 (`errors` は 0 = import 崩れ
  による空振りではない)
- `tests/test_shared_import.py` が `importlib.machinery` を暗黙依存で使っていた
  (`import importlib` だけでは submodule は読み込まれず、テストランナーが先に
  import する副作用に乗っていた)。明示 import に直した — 実行形態を変えた瞬間に
  `AttributeError` になる潜在的な壊れ方で、**テストランナー経由では mutation で
  検出できない**ため記録として残す

### 測っておいた影響 (許容)

- Stop hook の静的案内が +163 文字になり、block reason の列挙予算が同量減る。
  上限 (`MAX_OUTPUT_CHARS` = 9,216) は全ケースで未超過 (最大 9,170) だが、
  長い path 90+90 文字 × 60 件のケースで列挙が 21 → 20 件に 1 件だけ減る。
  沈黙の意味を開示する価値のほうが大きいと判断して許容した

## 0.30.0

Stop hook (check-sensitive-files) の検出漏れ 1 件と無音 fail-open 1 件を修正
(内部バックログ 3 件)。**判定境界の変化: あり** — いずれも「検出されなかった
ものが検出される / 見えなかった失敗が見える」方向のみで、allow → block に
倒れる新規条件は無い。**利用者影響**: 非 ASCII 名の機密ファイル (`鍵.pem` /
`日本語/.env` 等) を持つ既存 repo では、0.30.0 から今まで出なかった Stop の
block が出始める。テスト件数: check 135 → **146**。

### 非 ASCII / 空白入りファイル名の検出漏れ (guard bypass)

- `git ls-files` を改行区切りで呼んでいたため、git 既定の
  `core.quotePath=true` では非 ASCII ファイル名が 8 進エスケープ + 二重引用符
  (`"\346\227\245..."`) で返り、pattern 照合に一致せず **tracked /
  untracked いずれの `鍵.pem` / `日本語/.env` も検出されなかった**。tracked と
  untracked の両列挙を `-z` (NUL 区切り) に切り替え、素の名前を受ける。空白や
  二重引用符を含む名前 (`my "secret".pem`) も同じ経路で直る
- `_run_git` (改行区切り) は path を返さない `rev-parse` 系にだけ残す

### 想定外の例外を「可視の fail-open」に

- `main()` に top-level の `try/except` が無く、想定外の例外 (0.27.0 で直した
  ASCII stdout の `UnicodeEncodeError` がその一例) は traceback + exit 1 で判定
  JSON が 1 byte も出ない無音の fail-open だった。redact-sensitive-reads 側の
  `except Exception → ask_or_deny` (fail-closed) とは非対称
- 採った方針: **block はしないが必ず見せる**。Stop hook の block は「機密ファイル
  を残したまま止まるな」という差し戻しで、内部エラーで毎ターン差し戻すと利用者は
  原因を直せないまま作業を止められる。この hook の既存方針
  (`patterns_unavailable` / `git_unavailable` は stderr + exit 0) に揃え、stderr
  へ `internal_error: <ExcName>` 1 行 + stdout の `systemMessage` で「このターンは
  検査されていない」と明示する。例外の種別だけを出し、メッセージ本文 (path を
  含みうる) は出さない
- ただし **block 出力の開始後に失敗した場合** (0.27.0 の動機ケース = stdout
  書込み失敗) と `systemMessage` 自体が書けない場合は **exit 1** で終える
  (マージ前レビューの指摘)。exit 0 + 空 stdout は hook の正常形で stderr も
  debug log 止まりのため完全無音になるが、exit 1 ならハーネスが transcript に
  notice + stderr 1 行目を出す。部分出力の後ろに JSON を追記して invalid JSON
  にすることもしない
- stop-ack の保存を block の**送出成功後**に移した (マージ前レビューの指摘)。
  先に保存すると、送出に失敗したターンでも digest が ack 済みになり、同一
  session では以降一切 block が出なくなっていた (0.19.0 からの潜在不具合)
- 判定表 (`docs/MATRIX.md` / `docs/DESIGN.md` / README) に「handler 内未捕捉
  例外」行を追加。`git rev-parse --show-toplevel` を改行区切りで読む既知の残課題
  (repo root パスに改行) を README 既知制限に追記
## 0.29.1

内部バックログの精査で発見した課題 1 件 (Bash の `cp` / `mv` / `source` / `.`
経路の `.envrc` 案内) + マージ前レビューの指摘 5 件 (`is_envrc_basename` の
判定境界、助言文面のテンプレート導出方法、glob operand の判定漏れ、load
clause の自己矛盾な案内、move clause での実コマンド生成の撤回) を修正。
**判定境界 (deny / allow / ask / block するか) の変化: なし** (助言文言の
修正・テスト追加のみ)。テスト件数: redact 1240 → **1272**、check 135
(変化なし)。

1. **Bash の `cp` / `mv` (move category) が `.envrc` (direnv) にも
   `.env.example` 派生 (Next.js 慣例) の案内を出していた不具合を修正**。
   0.29.0 で edit_handler (Edit/Write) 側は対応済みだったが、Bash 経由の
   同種操作には同じ穴が残っていた。`_bash_deny_move` に `is_envrc` を渡し、
   `.envrc` family では `<元ファイル名>.example` テンプレート派生を案内する
   専用の固定文言に差し替えた (basename には依存しない。経緯は下記 6 を参照)。
2. **同クラスの sweep で `source` / `.` (load category) の案内も修正**。
   `.envrc` を load しようとしたときの案内が dotenv-cli (静的 `KEY=value`
   パーサ) を勧めていたが、`.envrc` は条件分岐や `use flake` を書ける shell
   script でありパーサの前提と合わない。`.envrc` では direnv の hook 経由での
   読込を案内する文言に差し替えた (dotenv-cli の案内を落とし、direnv の案内は
   維持)。
3. **設計判断: 判定 (`engine.is_envrc_basename`) は `core.messages` 自身では
   呼ばず、呼出側 (`bash_handler._build_deny_response`) が行って結果を
   `is_envrc` として渡す**。edit_handler / edit_deny と同じ分担にし、
   `core.messages` が redaction 層に依存しない既存方針を保った。
4. **マージ前レビューの指摘 (1 件目): `is_envrc_basename` が `foo.envrc`
   のような命名付きスクリプトや、大文字小文字を区別する FS 上の `.ENVRC`
   でも True を返す一方、direnv が実際に自動発見・自動 load するのは
   大文字小文字も一致する literal `.envrc` だけだった不具合を修正**。
   `foo.envrc` / `.ENVRC` は direnv の対象外なので、`.envrc` **family**
   (`*.envrc`、大文字小文字問わず) 全体を「direnv が自動発見するかどうか」
   だけで判定する単一の predicate は実態と合わなかった。
5. **上記 4 の修正の隠れた回帰を修正 (マージ前レビューの指摘、2 件目)**。
   4 の初版は `is_envrc_basename` を literal `.envrc` の exact match に
   厳格化し、非 literal な `*.envrc` operand は bash_handler / edit_handler
   共通の既定 (dotenv-cli 推奨 / `.env.example`) 文言にそのままフォール
   バックさせていた。これは別方向の実態不一致を生んだ: `.envrc` は
   条件分岐や `use flake` を書ける shell script で dotenv-cli の静的
   `KEY=value` パーサとは性質が合わないのに `source foo.envrc` に
   dotenv-cli を勧め、`cp foo.envrc x` や Edit/Write の overwrite に
   無関係な `.env.example` を勧めていた。
   - **predicate を 2 つに分離**: `is_envrc_basename` を family 全体
     (`*.envrc`、case-insensitive) の判定に戻し、「direnv が実際に自動
     発見・自動 load するか」(literal `.envrc` のみ) を新設した
     `is_direnv_literal` に切り出した。
   - **load (`source`/`.`)**: family なら dotenv-cli を出さず shell 形式
     の助言にする。literal ならさらに direnv hook 経由の自動読込を案内し、
     family だが非 literal (`foo.envrc` / `.ENVRC`) なら「direnv の自動
     発見対象外」に留め、自動読込は案内しない。
   - **Edit/Write**: テンプレート案内を実際の basename から動的に派生させる
     (`<basename>.example`)。`.envrc` → `.envrc.example`、`foo.envrc` →
     `foo.envrc.example`、`.ENVRC` → `.ENVRC.example`。literal かどうかは
     問わない (name の対応関係が保たれれば十分)。**Edit/Write 側はこの
     basename 派生のまま** — 案内するのはファイル名の言及だけで、実行可能な
     コマンド文字列を組み立てていないため。
   - **move (`cp`/`mv`)**: 当初は Edit/Write と同じ basename 派生にしたが、
     最終的に family 全体で同一の**固定文言**に戻した (下記 6 を参照)。
   - **判定境界 (deny/allow) には一切影響しない**。助言文面の分岐条件と
     テンプレート案内の文言のみの修正。
   テスト: `foo.envrc` / `.ENVRC` / literal `.envrc` × move / load / edit の
   既存回帰テストを新しい契約に更新し、`source foo.envrc` に dotenv-cli /
   direnv 自動読込のいずれも出ないこと、`cp foo.envrc x` に `.env.example`
   が出ず family 共通の clause が出ること、`source .envrc` には direnv
   自動読込が出ることを追加で固定した。修正前コード (4 の literal-only 版)
   に対して新規・更新テストが失敗することを確認済み (負テスト)。deny reason
   の byte 上限 (`MAX_REASON_BYTES` = 3072) 内に収まることも実測した (最大
   実測値: `source foo.envrc` で 2067 byte)。
6. **マージ前レビューの指摘 3 件 (上記 4/5 の追加検証で発覚)**。
   - **glob operand の判定漏れ**: `cp *.envrc backup/` のように dotglob /
     `GLOBIGNORE` 有効時に glob operand が `.envrc` へ展開されうる
     ケースで deny 自体は正しく効いていたが、`is_envrc_basename` /
     `is_direnv_literal` に operand 文字列 `*.envrc` をそのまま渡していた
     ため `"*.envrc".lower().endswith(".envrc")` が True になり、対象ファイル
     が 1 つに確定していないのに `.envrc` 前提の案内 (direnv hook /
     テンプレート派生) が出ていた。glob operand は既定文言のまま
     (`docs/DESIGN.md` の load/move 節
     が元々定めていた仕様) にするため、`bash_handler._build_deny_response`
     で operand が glob を含むときは両判定関数を評価せず False に固定した。
   - **load clause の自己矛盾な案内**: family だが非 literal
     (`foo.envrc` / `.ENVRC`) を `source` / `.` した場合の suggestion が
     「明示的に実行してください」と、今まさに block した操作そのものを
     勧めていた。この一文を削り、隔離された安全な代替 (1Password CLI /
     pass / git-secret、既存の既定文言) だけを残した。
   - **move clause の実コマンド生成を撤回し固定文言に戻した**。5 で入れた
     `cp <basename>.example <basename>` はコピー & ペーストでの実行を想定した
     実コマンド文字列で、その表面ごとに次の指摘が続いた: basename を raw 補間
     すると空白 (`foo bar.envrc`) で 2 引数に割れて壊れる / `;`
     (`x;echo PWN.envrc`) を含むとコマンド注入になる / operand の
     ディレクトリ部分が落ちる / `-` 始まりの basename でオプション終端が要る。
     個別に潰す方向は収束しなかったため、**basename に依存しない固定文言**
     (`_BASH_MOVE_SUGGESTION_FORMAT_ENVRC` = `<元ファイル名>.example`
     テンプレートからの複製を勧める文面) に戻した。実ファイル名との対応は
     同じ reason 内の `matched_operand:` 行から復元できるので、LLM 向けの
     助言として実行可能なコマンドを生成する必要はない。`core.messages` 全体で
     棚卸しした結果、実コマンド文字列を組み立てていたのはこの 1 箇所のみ
     だった (edit 側の `<basename>.example` clause 群はファイル名の言及のみ
     なので basename 派生のまま残す)。
   3 件とも判定境界には影響しない (助言文言の修正のみ)。各修正について
   修正前コードに対して新規テストが失敗することを確認済み (負テスト。move
   clause については動的生成を一時的に復元して、更新後のテストが family
   全 basename で落ちることを確認した)。deny reason の byte 上限内に収まる
   ことも実測済み (固定文言は既定 (.env) 文言 +10 byte で、上限
   `MAX_REASON_BYTES` = 3072 に対する余裕は入力非依存)。

## 0.29.0

内部バックログの精査で発見した課題 6 件 + マージ前レビューの指摘 2 件を修正
(テスト整備 2 件・保守性 2 件・文言修正 2 件・マージ前レビュー対応 2 件)。
**判定境界 (deny / allow / ask / block するか) の変化: なし** (助言文言の
追加・修正・テスト追加・dead code 削除のみ)。テスト件数:
redact 1219 → **1240**、check 133 → **135** (マージ前レビュー対応分を含む)。

### テスト整備

1. **テストをクラス単位・メソッド単位で 1 件だけ指定して実行できない
   (`python -m unittest tests.<module>` が `ModuleNotFoundError: _testutil`
   で落ちる) 不具合を修正**。テストディレクトリ配下の共有ヘルパー
   (`_testutil.py`) がテストパッケージ内の bare import 前提だったため、
   `unittest discover` (ディレクトリ探索) や `pytest` では検索パスにディレクトリ
   自体が入り問題にならないが、モジュールパス直接指定では入らず解決できな
   かった。`check-sensitive-files/tests/__init__.py` /
   `redact-sensitive-reads/tests/__init__.py` (既存の空ファイル) に
   sys.path 整備を追加し、3 経路 (discover / 単体指定 / pytest) すべてで
   解決するようにした。
2. **pure helper と Stop hook の直接テストを追加**。従来は `handle()` 経由の
   間接検証のみだった `_split_command_on_operators` (ダブルクォート内
   バックスラッシュ偶奇)・`_redirect_write_targets` (fused 形 / `>&1` fd 複製
   除外)・`_reads_file_content` (`-f.env` 短縮形の値結合) に直接 unit test を
   追加した。あわせて Stop 側の `_ls_tracked` (`--recurse-submodules` 非対応の
   古い git への fallback) と、Bash 側の大 dotenv (32KB 未満、通常の
   `redact()` 経路) が 3KB reason 予算を超えるときの折り畳み
   (`_fold_data_block`) の直接回帰テストを追加した (Read 側は `fit_read_reason`
   で、Edit 側は 0.20.0 で既にテスト済みだった)。**Stop hook の timeout
   (`_run_git_raw` の `TimeoutExpired` 処理) と block reason の文言は、着手
   時点で既に直接テスト済みだったため追加作業は不要だった** (内部バックログの
   audit 時点からテストが増えていた)。

### 保守性

3. **dead code 3 種を削除**。`handlers/bash/constants.py` の
   `_SAFE_READ_CMDS` / `_SOURCE_CMDS` (ドキュメント目的のみと明記されつつ
   `bash_handler.py` で無条件に re-export されていた) と、
   `redact-sensitive-reads/core/patterns.py` / `check-sensitive-files/checker.py`
   それぞれにあった `_warn_local_oserror` 後方互換 alias (定義以外の参照ゼロ)
   を削除した。あわせて `core/output.py` の docstring が opaque wrapper の例に
   `awk` / `sed` を挙げていたが、この 2 つは 0.17.0 で「mutate」カテゴリ
   (`make_deny` 固定) に移動済みだったため、現行の `_OPAQUE_WRAPPERS` の実例
   (`xargs` / `env` 等) に差し替えた。
4. **`.envrc` (direnv) 向けの書込み助言が `.env` (Next.js 慣例) 決め打ちだった
   不具合を修正**。`.envrc` は `_detect_format` 上 dotenv 系に含まれる (parse
   用途としては正しい) が、direnv の shell script であって dotenv-cli の
   merge や `.env.example` テンプレートの対象ではない。`engine.is_envrc_basename`
   を新設し、Edit/Write の deny 助言 (新規作成 / 上書き / 既存キー更新の 3 分岐)
   だけを `.envrc.example` / direnv 前提の文言に分離した。`_detect_format` 自体
   (parse 用途の format 判定) は変更していない。

### 文言修正

5. **除外案内の「root を解決できないため path 形は案内できません」が不正確
   だった問題を修正**。`relpath` が空になるのは root 不明のほかに (a) path が
   root 配下でない (b) glob operand (c) コロンを含む pathspec / URI でも
   起きるため、文言を「root 相対 path を確定できないため path 形は案内できま
   せん」に変更した (byte 予算の上限 1,300 byte 内に収まることを確認済み)。
6. **docs / CHANGELOG の記述ずれ 4 件を修正**。(1) `length=<N>` の単位が
   実装 (`len(v)` = 文字数) と食い違い「バイト長」と誤記していた箇所
   (README / DESIGN.md / MATRIX.md / dotenv.py / jsonlike.py) を修正し、
   多バイト文字での回帰テストを追加。(2) `matched="your_jwt_secret_here"` の
   出力例が実際には到達不能 (`PLACEHOLDER_PATTERNS` の正規表現一致で
   `matched="your_*_here"` になる) だったため差し替え。(3) 0.20.0 の
   「minimal info を省略しない」という説明が、2 行の fallback すら予算に
   収まらない極端なケースではセクション全体を無言で落とす例外
   (`_edit_existing_info_lines` の docstring には明記済み) を CHANGELOG 本文が
   欠いていたため追記。(4) `tests/fixtures/envelopes/README.md` が公式ドキュメント
   の `tool_use_id` / `prompt_id` / `effort` を列挙から欠いていた既知の
   ギャップを明記 (実値の採取は次回 Runbook 実施時に行う)。あわせて
   `claude plugin validate` の「warning 0」記述に、plugin root 直下に
   `CLAUDE.local.md` を置いたローカル環境限定の warning (cc-marketplaces 全体の
   規約でありこの plugin 固有ではない) の注記を追加した。

### マージ前レビュー対応

7. **上記 4 (`.envrc` 向け助言) の隠れた回帰を修正**。新設した `.envrc` 専用の
   3 clause (overwrite の format 助言 / 新規作成時の代替案 / 更新でない追加時の
   代替案) が、いずれも「`.envrc` は direnv の shell script です」という説明文
   を毎回埋め込んでいたため既定文言 (`.env` 側の同役割の定数) より 36〜46 byte
   長かった。`edit_deny` は固定文言 (`suggestion` / `suggestion_alt`) を先に
   確保してから残り byte を minimal info (上書き対象の既存キー一覧) に回す
   設計のため、同一条件でも `.envrc` の方が表示される鍵行が `.env` より少なく
   なる回帰があった (マージ前レビューでの実測: n=15 で 13→11 行、n=30 で
   10→7 行。本 fix 時に手元で再現した条件 (鍵名 13 文字・値 20 文字の同一
   パディング) では n=15 で 15→13 行、n=30 で 10→8 行 — パディング差で絶対数
   は変わるが「.envrc の方が少ない」傾向は同一)。説明文を削り
   `.envrc.example` を直接案内する形にして、既に同じパターンで実装済みだった
   `_EDIT_SUGGESTION_ALT_UPDATE_ENVRC` (既定文言比 +2 byte) と同水準
   (既定文言比 +15 byte 以内) に揃えた。回帰は
   `tests/test_messages.py::TestEnvrcClauseByteBudget` (文言の byte 差の固定)
   と `TestEnvrcOverwriteKeyLineParity` (同一鍵数・同一パディングでの表示行数
   一致、修正前に落ちることを確認済み) で固定した。
8. **`redaction/engine.py` の `is_envrc_basename` の冗長な条件分岐を削除**。
   `lower == ".envrc" or lower.endswith(".envrc")` は前半が後半に完全に
   包含されるため `lower.endswith(".envrc")` の 1 条件に一本化した
   (判定結果は不変、既存テストで確認済み)。
- `.envrc` フラグを symlink / directory / special の deny 分岐にも渡す。これらの経路では
  依然 `.env.example` を案内していた (マージ前レビューの指摘)。symlink 経路の回帰テストを追加

## 0.28.0

内部バックログの精査で発見した課題 5 件を修正 (docs 2 件・Python バージョン
対応 1 件・理由文の誤流用 2 件)。**判定境界 (deny / allow / ask / block する
か) の変化: なし** (理由文の文言・分類の粒度のみ変更)。テスト件数:
redact 1210 → **1219**、check 133 (変更なし)。

### docs

1. **Step 0-c (`hooks.json` の `timeout` 発火時の挙動) を「未実測」から
   「確定」に更新**。公式ドキュメント (code.claude.com/docs/en/hooks の
   "Timeouts" 節) の逐語により、command hook の timeout は **全 OS 共通で
   fail-open** (Claude Code が hook の出力を discard し、tool call は通常の
   permission flow を継続する) と判明した。DESIGN.md / MAINTAINING.md /
   `__main__.py` のコメントを実測不要の確定情報に書き換え、過去の実測手順
   (hook に `time.sleep(5)` を仕込んで観察する) は不要になった旨を明記した。
   Windows を fail-closed で deny exit する既定方針自体は変更していない
   (別議論)。あわせて、マージ前レビューの指摘を受け `_is_unsupported_platform`
   まわりの記述 (`__main__.py` docstring / DESIGN.md) が「Unix 側には
   SIGALRM ベースの内部 soft timeout が能動的に deny/ask を返す」かのように
   誤って読める文言だったのを是正し、実体どおり「SIGALRM 定数の有無を見る
   だけの platform gate (内部タイムアウト機構は撤去済みで存在しない)」と
   記述した。
2. **Grep / Glob が本 plugin の hook 対象外であることを公開 docs に明記**。
   `hooks.json` の PreToolUse matcher は Read / Bash / Edit / Write のみで、
   Claude Code ビルトインの Grep / Glob には発火しない。README / DESIGN.md の
   既知制限に項目を追加し、緩和策として Claude Code 本体の `permissions.deny`
   に `Read(path)` ルールを追加する案内 (best-effort で Grep/Glob にも
   適用されることと、`Glob(...)` という形の path rule 自体は consult されず
   無視される注意点) を添えた。

### Python バージョン対応

3. **動作要件は Python 3.11+ のまま (方針変更なし)。3.11 未満の interpreter
   で誤って動かした場合の劣化をサイレントにしないよう整備した**。
   `tomllib` の成功パスだけを直接検証する TOML 系テスト 4 件は、3.11 未満の
   interpreter でこのスイートを走らせた場合に不要に fail していたため
   `skipUnless` でガードし (fail ではなく skip)、hook 起動時に劣化を 1 回
   ログする `python_version_degraded` を追加した。README / MAINTAINING の
   TOML 劣化の説明文もこの整理に合わせて明確化した。

### 理由文の誤流用 2 件

4. **glob operand の不確定 ask が opaque_prefix (wrapper / インタプリタ) の
   文言を誤流用していた不具合を修正**。`cat *.json` 等の判定不能な glob
   operand には専用の `glob_uncertain` kind を新設し、「glob を含み静的判定
   できない」旨の文言に分離した。verdict (ask / allow) は変更なし。
5. **ディレクトリを special (FIFO / socket / device) と誤表示していた不具合
   を修正**。`.env` がディレクトリの構成 (`python -m venv .env` 等) は実在
   するが、`core.safepath.classify` は directory を S_ISREG でない側に畳んで
   special と同一視していた。`directory` を専用の分類値として分離し、
   Read / Edit / Write の reason 文言を「ディレクトリです。パス指定の誤り
   (末尾要素の取り違え) の可能性があります」に変更した。verdict (deny / ask)
   は変更なし。

## 0.27.0

内部バックログの精査で発見した不具合 7 件を 2 クラスタで修正 (離脱率低減 /
可視性改善 / ログ衛生) + 外部レビュー指摘の反映 5 件 (R1: 項目 1 の予算単位と
項目 7 のローテーション直列化 / R2: 項目 8 の出力エンコーディングと項目 1 の
レシピ行の予算化 / R3: 項目 3 の submodule gitlink 完全一致誤判定)。
**判定境界 (deny / allow / ask / block するか) の変化: なし。**
テスト件数: redact 1185 → **1210**、check 94 → **133**。

### Stop hook (check-sensitive-files)

1. **block reason に出力予算を追加し、ファイル数が多いと際限なく伸びて
   AskUserQuestion の案内と恒久除外レシピが黙って失われる不具合を修正**。
   予算 (`MAX_OUTPUT_CHARS`) は 10,000 字 (公式 hooks reference が
   `additionalContext` / `systemMessage` / stdout に明記する上限。Stop hook
   の `reason` はこの列挙に含まれないが、保守的に同じ値を安全マージンとして
   採用した) に対する安全マージン。**静的な案内文だけを先に確保**し、残り
   予算を path 由来の可変長部分に配分する。溢れた分は
   `... (N more files; see git status)` (ファイル列挙) / `... (N more)`
   (レシピ行) に畳む。静的案内は truncate しない (静的部分だけで予算を超える
   極端なケースでは出力が予算を超えることを許容する — 案内を失う方が実害が
   大きいため)。tracked / untracked の両方に該当があるときは残り予算を
   半分ずつに分ける (先着順だと処理順が先の tracked が予算を独占し、untracked が
   実例 0 件のまま "... more files" だけになる退行があったため)。
   再現コーパス (250 件のネストしたパス、旧実装で 16,268 字) で案内・レシピ
   とも残ることを確認。
   **予算の対象は「path 由来の行すべて」** (外部レビュー R2 P2-B で「固定
   tail」から移行)。当初は恒久除外レシピの `!` 行と basename 形の併記を
   固定 tail に含めて予算の外に置いていたが、中身はファイル path 由来で
   可変長のため、3.5KB のネストしたパス 3 本で**ファイル列挙の予算を 0 に
   絞っても直列化後 11,580 字**に達し 10,000 字の枠を破っていた (実測。
   予算という仕組み自体が効かない入力クラスだった)。現在は
   (a) ファイル列挙 (b) レシピの `!` 行 (c) basename 形の併記
   (d) submodule ディレクトリ一覧 の 4 箇所すべてを可変長として扱い、
   予算の外に残るのは定数から組み立てた案内文だけにした。配分の優先順位は
   **静的案内 > レシピ行 (残り予算の半分まで) > ファイル列挙 (残り)**。
   `[project:...]` ヘッダーは畳まない (消えると生き残った `!` 行の追記先
   セクションが分からなくなるため)。1 本の path だけで予算を超える場合は
   その行を「path が長すぎるため省略 (N 文字)」に置換する。折り畳み
   マーカー自体のコストも予算の内側で確保するようにし、**直列化後の出力が
   `MAX_OUTPUT_CHARS` 以下であることが入力に依らず成立**するようにした
   (件数 × path 長 × basename 長 × root_offset × セクション配分の格子で
   総当たり検証)。(d) は件数 10 件で畳んでいたが 1 本の長さが無制限だった
   ため文字数上限も追加した。
   **素の出力が丸ごと予算に収まる入力は畳まない** (頭打ちを外して必要分を
   配分する) ため、通常の長さの入力では出力はバイト単位で従来どおり。
   これは自己レビューの旧版比較 (merge 済み実装と同じコーパスを流して出力を
   突き合わせる) で見つけた退行への対処 — 併記行だけが折り畳みマーカー分を
   無条件に確保しており、全件収まる入力でも表示が減っていた (120 文字の
   basename 20 件で 20 → 11 件)。上限だけを見る格子テストでは減る方向を
   原理的に検出できないため、床テストとして固定した。
   同コーパス 945 ケースの旧版比較では、上限超過 0 件・説明不能な差分 0 件
   (差分は「マーカー費用を予算内に取り込んだ分」と「レシピを半分で頭打ちに
   してファイル列挙へ再配分した分」の 2 因子に還元できる)。
   **予算の単位は「実際に stdout へ出る JSON の文字数」** (外部レビュー R1
   P2-A で reason の生 UTF-8 byte から移行)。byte で計ると `json.dumps` の
   エスケープを無視するため、`\` や `"` を多く含む POSIX 有効ファイル名では
   「reason 9,253 byte (予算内) なのに stdout JSON は 13,088 文字」という
   逆転が起き、10,000 字の枠を破っていた (実測。修正後は同じ入力が 9,218
   文字に収まる)。逆に非 ASCII のパスは 1 文字 3 byte のため byte 予算では
   過大請求になっており、文字数へ移行したことで**表示件数が約 2 倍に増える**
   (日本語パス 3,000 件のコーパスで 171 → 347 件を実測。ASCII path は
   300 → 319 件でほぼ横ばい、エスケープの多い名前は 233 → 147 件と正しく
   高く請求されるため減る。判定は変わらず、見える実例の数だけが動く)。
   固定部と 1 行あたりのコストは
   いずれも `json.dumps` に数えさせ、`main()` の出力と同じ `_serialize` を
   使う (計った値と出す値がずれないようにするため)。
2. **git 呼出自体の失敗 (git 未インストール / 応答なし) が「機密ファイル
   なし」と区別できず stderr にも出ない不具合を修正**。`FileNotFoundError` /
   `TimeoutExpired` を patterns_unavailable と同じ形式で stderr に報告する
   (`git_unavailable: <理由種別>`、失敗した git 呼出ごとに 1 行)。「対象が
   git リポジトリでない」等の非ゼロ終了は従来通り正常系として黙る。
   fail-open の挙動自体は変えない。なおこの hook は常に exit 0 で終わるため、
   公式 docs の記述どおりこの stderr は debug log にのみ記録され
   (`claude --debug` で確認できる)、利用者にも Claude 自身にも通常は見えない
   — 既存の `patterns_unavailable` と同じ扱いで、可視性の対象は運用者の
   トラブルシュートに限られる。
3. **submodule 内 tracked ファイルに対し、Stop hook 自身が案内する
   `git rm --cached` が親 repo からは実行不可能で脱出路が無い不具合を
   修正**。submodule 配下のファイルを検出したときは、該当 submodule
   ディレクトリ内で対処する旨と手順を案内に追記する。ネストした
   submodule (submodule の中にさらに submodule) では `git ls-files
   --stage` が直下の gitlink しか返さないため、案内が外側の (親 repo の
   index には該当ファイルが無く実際には効かない) ディレクトリを指して
   しまう不具合があり、各 submodule ディレクトリで手動再帰して解消した
   (`in_submodule` は最長一致 = 最も深い submodule を返す)。あわせて
   案内が列挙する submodule ディレクトリ一覧を先頭 10 件 + 省略件数に
   畳み、distinct 件数に比例して block reason が肥大しないようにした
   (300 件で reason が byte 予算を超えファイル列挙が潰れる実測があった)。
   さらに、submodule のマウント名自体が機密パターンに一致し (例: `.env`)
   かつ未初期化 (gitlink のみで working copy が無い) だと `git ls-files
   --recurse-submodules` が配下に再帰できず gitlink の path 自体を通常の
   tracked entry として返すため、`in_submodule` がこの完全一致を誤って
   「submodule 配下」と判定し、親から直接効く `git rm --cached` の代わりに
   空の未初期化ディレクトリへの `cd` を指示する実行不能な案内を出す不具合を
   修正した (外部レビュー R3 P2)。

### ログ (redact-sensitive-reads)

4. **heredoc 本文の識別子 (env var 名・秘密のキー名になりうる) が
   `bash_classify` ログに verbatim で残る不具合を修正**。正しく終端された
   heredoc は 0.22.0 で既に segment 分割から除外されているが、未終端 /
   terminator 不一致の heredoc は行分割 fallback に落ちて first token が
   任意文字列としてログに混入していた (実ログで確認)。first token を渡す
   7 箇所を、既知語彙 (allowlist) に含まれるときだけそのまま出し、それ以外は
   `other` に畳むようにした。実ログ (707k 行) の分布実測では `other` へ
   畳まれるのは `match:` 分類の 4.65% (`glob_match:` は 0.37%) で、失われる
   のは `tar` / `rsync` / `curl` / `gpg` など**正当なコマンド名のみ**
   (この経路で heredoc 識別子の漏洩は 1 件も無かった) — トレードオフは本項の
   意図した範囲内で、追加の対応は不要と判断した。
5. **`_quoted_hard_stop_reason` の診断文字列 3 形が空白を含み、ログの
   detail 文字種ホワイトリストを通らず `_BAD` に置換され分類が丸ごと消える
   不具合を修正**。空白区切りを `:` 連結の identifier 形に変更 (合わせて
   `git` サブコマンド名の埋め込みも既知集合限定にし、上記 4 と同じ漏洩経路を
   閉じた)。
6. **unittest 実行が実ログ `~/.claude/logs/redact-hook.log` に書き込み、
   運用ログの計測値を汚染する不具合を修正**。`SFG_LOG_PATH` 環境変数で
   ログ書込み先を差し替えられるようにし、テスト側 (`tests/_testutil.py` /
   `tests/conftest.py`) がプロセス起動時に一度だけ tmpdir を指す値を設定
   する。実ログのローテーション・再ベースライン化は運用作業のため対象外。
7. **`redact-hook.log` がローテーションなしで増え続ける問題に対処**。
   書込み前に byte 数を確認し、閾値 (既定 5MB) 超なら `redact-hook.log.1`
   へ 1 世代ローテーションする。ローテーションはサイドカー lock ファイル
   `<log>.lock` の `flock(LOCK_EX | LOCK_NB)` で**プロセス間直列化**し、
   lock 内で再 stat して inode とサイズが最初の観測と同じであることを確認
   してから `os.replace` する (外部レビュー R1 P2-B)。直列化が無いと、
   parallel tool call で並行する 2 つの hook プロセスが揃って閾値超過を
   観測し、先行プロセスが rename して新ログに 1 行書いた後に後続プロセスが
   `.1` をその 1 行の新ログで上書きして前世代を丸ごと失う (実測: 8,000 行の
   前世代が 0 行になり、書き込んだ行自体も欠落した)。lock を取れなかった
   プロセスは待たずにローテーションを譲り、そのまま追記する。`fcntl` の無い
   環境ではローテーション自体を行わない (直列化できないまま rename すると
   ログを失う方向に倒れるため、ファイルが伸びる方を選ぶ)。lock ファイルは
   削除しない (削除と再作成の競合で直列化そのものが壊れるため)。
   **allow 経路の INFO を既定で抑制する側の
   変更は見送った** — `bash_classify` の分類は `ask_or_allow` 経由で
   `permission_mode` によって ask/allow のどちらにも動的に解決され、かつ
   複数 segment のコマンドでは後続 segment の deny が既にログ済みの ask を
   上書きしうるため、「ログ時点でこの呼出が最終的に allow だったか」を
   ログ呼出側だけで静的に判定できない。判定を成立させるには判定ロジック
   本体 (`handle` / `_analyze_segment`) 側でログを遅延させる設計変更が
   必要で、本バッチの「判定境界に触れない」制約の範囲を超えるため見送った。

### 両 hook 共通 (出力エンコーディング)

8. **stdout が非 UTF-8 のとき、判定 JSON を書けずに hook が異常終了し保護が
   消える不具合を修正** (外部レビュー R2 P2-A)。`print` /
   `sys.stdout.write` は `sys.stdout` の encoding に従うため、
   `PYTHONIOENCODING=ascii` のような環境で hook が起動されると、日本語を
   含む reason で `UnicodeEncodeError` が送出される (`sys.stdout` の error
   handler は `strict`)。両 hook ともこれを捕まえないので **exit 1 /
   stdout 0 byte** になり、PreToolUse (redact-sensitive-reads) では判定が
   届かず **tool 呼出が素通り** (deny したかった Bash / Edit / Write が
   実行される)、Stop (check-sensitive-files) では **block が出ず機密
   ファイルが報告されない** — どちらも保護が静かに消える方向の失敗
   (いずれも実測で再現)。直列化済みの文字列を UTF-8 bytes にして
   `sys.stdout.buffer` へ明示的に書く共通ヘルパー (`_shared/streams.py`) を
   追加し、両 hook の出力経路をこれに揃えた。`buffer` を持たないストリーム
   (テストの `StringIO` 差し替え等) はテキスト書込みにフォールバックする。
   `ensure_ascii=True` で ASCII に逃がす案は**採らなかった** — 日本語 1
   文字が `\uXXXX` の 6 文字に膨らみ、Stop hook の出力予算 (項目 1) を
   固定の日本語案内だけで食い潰すため。encode の `errors` は `replace`
   固定 (hook 入力 JSON は `\udXXX` の lone surrogate を正当に含みうるので、
   strict だと同じ fail-open に逆戻りする)。
   **stderr 側は対処不要**と実測で確認した — CPython の `sys.stderr` は
   既定で `errors='backslashreplace'` を使い (`PYTHONIOENCODING=ascii`
   下でも同様)、非 ASCII の警告文で例外を送出しない。

### 保守ドキュメント / テスト整備

- `docs/MAINTAINING.md` のログ節を上記 6・7 の実装に合わせて更新
  (`SFG_LOG_PATH` による上書きと 5MB / 1 世代ローテーションを追記し、
  「`LOG_PATH` は import 時に確定するため `HOME` 差し替えが効かない」という
  旧記述を `_testutil` / `conftest.py` の bootstrap による保護に合わせて
  更新。「unittest が実ログを汚染する」既知課題の記述も解消済みとして整理)。
- `_shared` パッケージへ依存しながら `_testutil` を import していなかった
  redact-sensitive-reads の 6 テストファイル
  (`test_exclude_hint_budget` / `test_exclude_hint_never_truncated` /
  `test_exclude_scope_disclosure` / `test_segment_size_guard` /
  `test_matcher_pattern_cache` / `test_pem`) に import を追加し、
  `unittest discover -p <pattern>` での単独実行でも sys.path とログ隔離の
  保護が効くようにした (`ModuleNotFoundError: No module named '_shared'`
  で単独実行が失敗していた)。
- README.md のログ節に `SFG_LOG_PATH` と 1 世代ローテーションを追記し、
  テスト件数の表記 (0.25.0 時点の値) を現状 (0.27.0 時点) に更新した。

## 0.26.0

deny reason の**レンダリング領域** (文言・情報量) の不具合 5 件を修正 (内部
バックログの精査で発見) + 隔離内レビュー指摘の反映 5 件 + 外部レビュー指摘の
反映 1 件。**判定境界 (deny / allow / ask) の変化: なし。** 変わるのは reason
文字列の正確さ・情報量だけ (Read/Bash/Edit/Write × permission_mode 3 種 ×
fixture 30 個 = 1,623 件のコーパスを 0.25.0 と突き合わせ、
`permissionDecision` の差分 0 / reason の予算超過 0 を確認)。テスト件数:
redact 1119 → **1185** (check 94 は変化なし)。

1. **Edit/Write の既存ファイル minimal info 取得失敗時、理由 (kind) を握り
   つぶさず reason に反映**。`handlers.edit_handler._render_existing` が
   `render_for_bash` の失敗理由を捨てていたため、権限エラー・symlink 検知・
   形式不明などあらゆる失敗が単一の汎用ラベルに潰れ、しかも失敗分布を測る
   ログも無かった。Bash 側と同じ `log_info` 計測に乗せ、理由ごとに異なる
   ラベルを出すようにした。next action も修正: 旧文言は「同じ絶対パスを
   Read tool に渡してください (block されますが同じ minimal info が返り
   ます)」だったが、これは二重に事実と違った — render 失敗時は Read も
   **同じ理由で失敗し情報は増えず**、しかも verdict は (bypass モード以外)
   block ではなく確認 (ask) になる。budget 超過 (情報自体は取得できている)
   のケースだけは、実際に Read で続きを確認できるため従来の誘導を維持する。
2. **overwrite で既存キーの値更新を「追加予定のキー名」と誤ラベルする不具合
   を修正**。上書き対象の既存キー集合を取得できるようにし、`suggested_keys`
   の全件が既存キーと一致する (= 新規追加が無い、純粋な値の更新) ときだけ
   `suggestion_alt` を「既存キーの値の更新」に切り替えた。新規キーとの混在、
   非 dotenv、既存キー集合を取得できない (render 失敗) ケースは、誤って
   「更新」と断定しない安全側に倒し、従来の「追加予定」文言のまま維持する。
3. **overwrite の note 括弧内の rationale を tool 中立な文言に修正**。
   「既存の値の喪失」(Write 前提の表現) が、Edit 向け suggestion の
   「対象を絞った置換なのでファイル全体は失われません」と同じ reason 内で
   自己矛盾していたため、「意図しない値の破壊」に差し替えた。
4. **reason の byte 予算 (3KB) を超える折り畳みで `</DATA>` 閉じタグと末尾
   note を失う不具合を修正**。Edit の overwrite minimal info 用に実装済み
   だった予算内折り畳み機構を、Read handler と Bash builder にも配線した。
   従来 Read には同等の機構が無く、Bash も除外案内 (`patterns.local.txt`
   への追記案内) だけを保護し埋め込みの `<DATA>` ブロック自体は盲目 byte
   cut に晒していたため、鍵数の多い dotenv / json / yaml ファイルで閉じ
   タグと「実値は無い」の免責事項が key 行の途中で失われていた
   (90 key の `.env` で実測)。あわせて折り畳み機構自体が末尾 note を保護
   しておらず、Edit 経由でも 20 key 前後から note が消えていた欠陥も修正
   (note を守ると **明細行 (key 行) が 0 行になる** 入力では、note を諦めて
   予算を key 行に回すフォールバック付き。閉じタグと省略マーカーは常に残す)。
   なお note と省略マーカーの next action が固定費として乗るぶん、**予算が
   元々きつい Edit / Write の minimal info では表示される key 行が 0.25.0
   より減る**ことがある (コーパス実測: 1,623 件中 366 件で 1〜9 行減。減るのは
   Edit / Write のみ)。免責事項と閉じタグを優先した意図的なトレードオフだが、
   **0 行まで落ちる組み合わせは無い** (下記 10 で解消)。同コーパスで 264 件は
   逆に増える。
5. **JSON/TOML パース失敗時の reason が小ファイルでも「large / too large」
   と誤表示する不具合を修正**。keys-only scan フォールバックに理由
   (`large` / `parse_failed` / `toml_unsupported`) を渡せるようにし、
   壊れた JSON や tomllib 未搭載環境の TOML でも事実どおりのラベルと note
   (「パース失敗」「Python 3.11+ が必要」) を出すようにした。
6. **keys-only scan で鍵名が 1 つも表示されなくなる退行を修正**
   (上記 4 の初版が持ち込んだもの)。鍵名を `keys: A, B, C, ...` の **1 行**に
   並べていたため、折り畳みが行単位でしか効かず、その 1 行が残予算に入らないと
   行ごと落ちていた (32KB 超のファイルと JSON/TOML のパース失敗が該当。長い
   鍵名 200 個の `.env` を Read すると 3,072 byte 中 2,753 byte を使い残して
   鍵名 0 個)。盲目 cut の頃は途中で切れた 1 行として数十個見えていたので、
   折り畳みの導入が情報を減らしていた。**1 鍵 1 行**に変え、preview 上限の
   告知を末尾行から header 行 (`keys (in order, max 60 shown):`) へ移した。
   あわせて省略マーカーの単位を keys-only のブロックだけ `lines` → `keys` に
   し、「鍵名を何個落としたか」が読めるようにした (件数の数え方は下記 11)。
7. **「既存キーの値の更新」文面が minimal info セクションを押し出す退行を
   修正** (上記 2 の初版が持ち込んだもの)。`edit_deny` は末尾側を先に組んで
   から残りを minimal info の予算に回すため、383 byte (既定文言の約 2.9 倍)
   あった新文面によってセクションが丸ごと消えていた (`minimal info:
   unavailable` すら出ない = silent degradation。コーパス 1,623 件中 30 件)。
   `suggestion:` 側と重複する 1 文を落として既定文言と同程度に短縮した。
8. **深いネストの TOML を「Python 3.11+ が必要」と誤表示する不具合を修正**。
   `RecursionError` は `RuntimeError` のサブクラスなので、tomllib 未搭載の
   検知分岐が先に捕まえ、tomllib のある環境でも事実に反する note を出して
   いた (実測: 配列 500 段)。パース失敗として扱うよう分岐を分けた。
9. **空の dotenv で末尾 note が出ない不具合を修正**。`format_dotenv` の
   `entries == 0` 早期 return が、上記 4 で `format_keyonly` に対して直した
   のと同じ欠陥を残していた。内容が空でも「実値は context に無い」の開示は
   出す (上記 4 と合わせ、`<DATA>` ブロック内に per-format の `note:` 行が
   無いケースはコーパス 1,623 件中 0.25.0 の 627 件 → 120 件。残る 120 件は
   下記 10 のフォールバックが発火して note より key 行を優先したものだけ)。
   なお **`<DATA>` 包装の header にある `NOTE: ... Real values are NOT in
   context.` は常に残る** — `_fit_data_block` は header 3 行が入らない限り
   何も返さないため。フォールバックが手放すのは per-format の補足説明
   (「型・長さ・status タグしか返していない」等) であって、実値が context に
   無いという開示そのものではない (実測: 発火した 120 件すべてで header の
   `NOTE:` 行と `format:` 行が残存)。
10. **note 保護のフォールバックが発火せず、Edit / Write の minimal info が
    「見出しと省略マーカーだけ」になる退行を修正** (上記 4 の初版が持ち込んだ
    もの)。フォールバック条件が「1 行も採用できない」で書かれていたが、
    `<DATA>` ブロックには header と `format:` / `entries:` の見出しが必ず
    入るため空になることはなく、**明細行 (key 行) が 0 行に後退しても発火
    しなかった**。条件を「明細行が 0 になるとき」に改め、そのとき note 保護
    を外して浮いた予算を key 行に回すようにした (閉じタグと省略マーカーは
    どちらの段でも残す)。note 保護を外しても明細行が増えないブロック
    (`(no entries)` 等、明細行を持ちえない形) では従来どおり note を残す。
    コーパス実測: 「0.25.0 では key 行が見えていたのに 0 行」が 114 件 → **0 件**
    (判定差分 0 / 予算超過 0 / 明細行が減った case 0)。
11. **keys-only scan の見出しと省略マーカーが「何個見えていないか」を偽る
    不具合を修正** (上記 6 の初版が持ち込んだもの)。preview 上限 (60) を
    告げる見出しが `first 60 shown` という断定形だったため、そのあと予算で
    **さらに**畳まれても文言が残り、実際には 23 行しか出ていないのに
    「60 個表示」と言っていた。さらに省略マーカーの件数が「落とした**行数**」
    だったので、preview 段階で隠れた分を数え落としていた (500 鍵で
    `... (37 more keys)` = 477 件不可視を隠蔽)。見出しを上限表現
    (`max 60 shown`) にし、件数を **`entries:` の総数 − 実際に残った鍵行数**
    に改めた。`entries:` を読めない・総数と噛み合わないブロックは従来どおり
    行数ベース。コーパス実測: 見出しが実際より多く見せていた 84 件 → **0 件**、
    「表示鍵数 + マーカー件数 = entries」の会計が合わない 84 件 → **0 件**
    (判定差分 0 / 予算超過 0 / 明細行が減った case 0 / 3 件は逆に増加)。
    なお件数は `keys-only scan` が抽出する上限 (500 鍵) を母数とする —
    それを超える鍵を持つファイルでは `entries:` 自体が頭打ちになる。

## 0.25.0

Bash 判定境界の 4 件バッチ (2026-08 精査の内部バックログ) + 隔離内レビュー
指摘の反映 3 件 (clobber 形リダイレクトの取りこぼし / 到達不能コードの撤去 /
開示の精緻化) + 外部レビュー指摘の反映 3 件 (空展開しうる非クォート変数が
引数位置をずらす / 安全リダイレクト target のクォート変種 / 変数がオプション
トークンに展開されると operand の役割が変わる)。「静的解析不能では
ないものを解析不能扱いしていた」分類の是正 3 件と、sed の option script が
positional 枠を消費しない誤検知 1 件、`>|` clobber の segment 分割誤りによる
書込み判定漏れ 1 件。緩和方針 (判断困難は auto で allow) の縮小ではなく、
**リテラルで見えている機密 operand の見逃し**と**クォート内 literal データの
演算子誤認**の解消。

- **判定境界 (deny / allow / ask) の変化** (5 件):
  1. **hard-stop segment のリテラル operand 救済 scan** — 単純変数展開
     (`$NAME` / `${NAME}`) を「不明な 1 文字列」placeholder に置換して
     hard-stop が消える segment は通常の operand scan を再実行し、**deny だけ
     を採用**する。`cat $PWD/.env` / `cat "$PWD/.env"` / `REPO=. ; cat
     $REPO/.env` / `cat $OPTS .env` / `cat $HOME/keys/server.pem` は
     ask / allow → **deny** (実ログで hard_stop 経路は Bash 分類の 26.3%。
     auto mode では無言 allow だった)。変数の展開結果に依らず basename が
     確定する形だけが対象で、`cat $X` / `cat $X.env` / `cat $(pwd)/.env` /
     `${X:-…}` / `$PAGER .env` は従来どおり ask / allow (deny 以外の結論は
     捨てるので、この scan が verdict を緩めることはない)。**全読み一致ゲート**
     (外部レビュー R1 P2 / R2 P2): 変数の展開結果によって機密 operand の
     **役割**が変わる形があるため、deny を採用するのは次の 3 つの読みすべてで
     「機密ファイル operand」に分類されるときだけにし、食い違えば従来どおり
     ask_or_allow に落とす。
     - **読み 1 (展開が 1 語になる)** — placeholder 置換そのもの
     - **読み 2 (展開が語ごと消える)** — 非クォートの変数展開は空文字列に
       なると Bash の word splitting で語ごと消える。`grep $PAT .env` は
       `PAT` が空なら `grep .env` になり、`.env` は FILE ではなく**検索
       pattern** として解釈されて入力は stdin から来る (= ファイルは読まれ
       ない)。`grep $PAT .env` / `sed $SCRIPT .env` / `awk $PROG .env` /
       `jq $F .env` / `rg $PAT .env` / `git log -n $N .env` は ask / allow
     - **読み 3 (展開がオプショントークンになる)** — 語全体が展開である語
       (bare expansion word) は `-e` のような**値を取るオプション**にも展開
       されうる。`X=-e` のとき `grep -e KEY $X .env` は `grep -e KEY -e .env`
       として実行され、`.env` は第 2 の検索 pattern になる (grep は stdin から
       読むのでファイルは開かれない)。**クォートは word splitting を止める
       だけでオプション解釈は止めない**ので、読み 2 と違いクォート形も対象。
       `grep -e KEY $X .env` / `grep "$PAT" .env` / `sed "$SCRIPT" .env` /
       `awk "$PROG" .env` / `jq "$F" .env` / `rg "$PAT" .env` /
       `git log $OPT .env` / `diff $OPT .env other.txt` /
       `tar -cf out.tar $X .env` は ask / allow

     deny 維持: 語内に展開がある形 (`cat $PWD/.env` / `grep -e KEY $D/.env` /
     `awk '{print}' $D/.env`) は語数も役割も変わらない。positional を全て
     ファイルに取り値を取るオプションを持たないコマンド (`cat $OPTS .env` /
     `cat $X >| .env` / `head $OPTS .env`)、値が path のオプションしか噛まない形
     (`grep -f $F .env` — どの展開でも `.env` は FILE)、bare expansion word が
     機密 operand より**後ろ**にある形 (`grep -e KEY .env $X`) も同様。
     判定は `_analyze_segment` を各読みで走らせるだけで、**コマンドを列挙し
     直さない** (第 1 positional が pattern / program かは
     `command_specs._CmdSpec.pattern_slot`、option が値を取るかは同 `values`
     が既に知っている)
  2. **residual metachar (`>` `&` `|` `<`) の quote-aware 化** — 演算子に
     なり得るのはクォート外・非エスケープの文字だけ (raw segment を共有 lexer
     で走査)。`git commit -m 'fix: a & b'` / `echo 'a|b'` / `jq '.a | .b'
     cfg.json` / `git log --grep='a&b'` は ask → **allow** (実ログ 429 件 /
     0.5% の誤 ask)。`mv 'a|b' .env` は隠れていた機密 operand が見えるように
     なり **deny** (無クォート形と一貫)。`ls '>.env'` / `ls \>.env` は
     クォート済み operand を fused redirect と誤認していた **deny → allow**。
     無クォートの `echo KEY=val > .env` / `ls >.env` は従来どおり。
     安全リダイレクトの剥離は **演算子の live 性と target の quote removal を
     分離**する (外部レビュー R1 P2): bash は target をクォート除去してから
     使うので `git commit -m x 2>"/dev/null"` / `make build 2>'/dev/null'` /
     `make build 2> "/dev/null"` / `make build 2>&"1"` / `make build 2>"&1"` /
     `make build &>"/dev/null"` は無クォート形と同じ **allow**。「word 全体が
     非クォート」を条件にしていた実装ではこれらが剥離されず live な `>` を見て
     ask に倒れていた。演算子部までクォート内の形 (`echo '2>/dev/null'` /
     `echo "2>" /dev/null`) はデータのまま、機密 target への書込み
     (`ls > ".env"` / `ls -la >| ".env"` / `stat x >| '.env'`) は target を
     クォートしても **deny** 維持
  3. **ダブルクォート内の不活性 char (`(` `)` `{` `}` `<`) を hard-stop に
     しない** (`$` バッククォートは展開が生きるので維持) — `git ls-files
     --format="%(objectname)" .env` が単一クォート形と同じ **deny** に揃い、
     クォートの書き方だけで verdict が分かれる非一貫性を解消 (指紋 = 値露出と
     同格の設計方針に基づき deny 側に統一。無クォート形は実 bash で syntax
     error になり実行されない形なので hard-stop の ask / allow のまま)。
     `git diff "HEAD@{1}"` / `git stash apply "stash@{0}"` / `awk "{print}" f`
     は ask → **allow**。0.18.0 の後段 gate (inert allowlist / 委譲判定 /
     awk・sed 動的構文) は二重クォート形にもそのまま適用され、`docker run img
     "cmd(arg)"` / `find . -exec sh -c "cat {}" ";"` は ask 維持
  4. **sed の option script は positional 枠を消費** — `-e` / `--expression` /
     `-f` が 1 つでもあれば positional は全て入力ファイル (sed の仕様、
     operand scan 側の sed spec と同じ規則)。`sed -e 's/a/b/' report.txt` の
     `report.txt` を sed script として再解析し、先頭文字が `r` / `e` / `w` の
     ファイル名を `sed_dynamic:<cmd>` の ask に倒していた誤検知が **allow** に
     (`sed -f script.sed f` の `sed_script_file` ask と、option script 内の
     動的コマンド検出は従来どおり)
  5. **`>|` clobber 上書きを `>` と同じ書込みリダイレクトとして分割**
     (隔離内レビュー指摘) — splitter が `>` 演算子を bash と同じ最長一致で
     読む (`>>` / `>|` は 2 文字で 1 演算子)。0.24.0 までは `>|` の `|` を
     pipe として区切り、target が「機密パスだけの segment」に割れて書込み
     判定に届かず、機密パスへの clobber 上書き (noclobber を明示的に無視する
     破壊的 truncate) が first_token を問わず**全 mode allow** で素通りして
     いた (`>` / `>>` / `n>` / `&>` は deny なのに、より意図的に強い形だけが
     緩い非対称)。`ls -la >| .env` / `stat x >| .env` / `wc -l f >| .env` /
     `cat f >| .env` / fused `ls >|.env` / fd 番号付き `ls 2>| .env` は
     allow → **deny**、`cat $X >| .env` は救済 scan が同一 segment 内の
     target を拾えるようになり ask / allow → **deny**。非機密 target は `>`
     形と同じ扱いに揃い `ls >| /dev/null` / `grep foo f >| /tmp/out` は
     ask → **allow** (0.24.0 までは分割の後半 segment が opaque ask になって
     いた)。safe-read 外の first_token (`echo KEY=val >| .env`) は `>` 形と
     同じ residual metachar の ask / allow 維持。クォート内・エスケープ済みの
     `>|` は data のまま。`>>|` は bash と同じく `>>` + pipe として割る
     (syntax error 形)。`&>|` (bash では `&>` + `|` の syntax error) だけは
     `>|` を結合して deny 側に倒れるが、実行不能な形なので保護に影響しない
- 旧版 (main) と本 branch で同一コーパス (テスト由来 + 手書き変種 1,413
  コマンド × default / auto = **2,826 verdict**) を流した diff は 280 件 =
  deny 増 212 / deny 減 8 / ask → allow 60 で、**すべて上記 5 件に分類でき
  説明不能ゼロ**。deny 増は全件「literal を直書きした同型コマンドが現行版で
  deny になる形」に帰着し、deny 減は `ls '>.env'` 族 (redirect が存在しないの
  に redirect 扱いしていた誤検知) とその clobber 版 `ls '>|.env'` のみ
- 外部レビュー R1 の 2 件を反映した際、**コーパスを 1,257 → 1,344 コマンドに
  拡張して main / 修正前 / 修正後の 3 版を突合**した。修正前は main との diff
  が 302 件で、修正により **57 件が main の verdict に戻った** (42 = 語が消える
  読みを潰していた誤 deny: `grep $PAT .env` 系 / `ag` / `ack` / `git grep` /
  `sed -n $SCRIPT` / `git log -n $N`、15 = 安全リダイレクト target のクォート
  変種を剥離できず ask に倒れていた形: `git commit -m x 2>"/dev/null"` /
  `make build 2>&"1"` 系)。修正で新たに main と食い違うのは
  `git commit -m 'a & b' 2>"&1"` の 1 件のみで、これは上記 2 (クォート内 `&` は
  データ) と安全リダイレクト剥離の組合せが効いた同族。旧 205 件のうち消えたのは
  `grep $PAT .env` の 2 verdict だけで、**残り 203 件は verdict 不変**
- 外部レビュー R2 の 1 件 (読み 3) を反映した際は、**R1 時点のコーパス
  (1,344 コマンド) を denominator に固定**して救済 scan の deny の増減を測った
  (新規追加ケースで薄めないため)。救済 scan 由来の deny は **102 → 84 verdict**
  (51 → 42 コマンド) で、失われたのは上記 9 コマンド × 2 mode の **18 件のみ
  (17.6%)**。新たに救済 deny になったコマンドは 0 件、**他の bucket は 1 件も
  変化していない** (clobber 64 / 二重クォート不活性 25 / sed positional 16 /
  redirect 誤検知 6 / residual quoted data 21 / residual unmask 2 はいずれも
  R1 時点と同数)。その上でコーパスを 1,413 コマンドに拡張し、増分 52 件
  (26 コマンド × 2 mode) は全て「読み 3 でも deny 維持」を確認するために
  足したケース (spec を持つコマンド × 語内展開 / 値を取る option を持たない
  コマンド × bare expansion word / 値が path の option / 機密 operand より
  後ろの bare expansion word) — **説明不能ゼロ**。既存 key の verdict drift も 0
- 外部レビュー R3 の 1 件 (§8、読みの arity 一般化) でも同じ denominator で
  測り直し、救済 scan 由来の deny は **84 verdict / 42 コマンドのまま不変**
  (row 単位で verdict / label とも完全一致 = 一般化による既存 deny の損失ゼロ)。
  コーパスは **1,488 コマンド / 2,976 verdict** に拡張し、main との差 316 件で
  **説明不能ゼロ**
- テスト件数: redact 1,063 → **1,119** / check 94 (変更なし、計 1,213)

### 1. hard-stop リテラル救済 scan (`handlers/bash/segmentation.py` + `bash_handler.py`)

`_expansion_chars` が live な単純変数展開 (クォート外とダブル
クォート内。シングルクォート内・`\$`・heredoc 本文は literal なので対象外) を
placeholder `__sfg_unexpanded__` に置換した char 列を作り、そこから **3 通りの
読み**を導出する: 「展開が 1 語になる」読みと「クォート外の展開だけで構成
される word が消える」読み (`_expansion_readings` / `_drop_vanishing_words`。
`_replace_simple_expansions` は 1 語読みを返す薄いラッパ)、そして「bare
expansion word がオプショントークンになる」読み (`_expansion_option_readings` /
`_option_word_readings`)。`_hard_stop_literal_scan` は置換後に
`_has_hard_stop` が消えたときだけ shlex → `_analyze_segment` を再実行し
(`_scan_expansion_reading`)、**全ての読みが deny のときだけ** deny を採用する。
食い違えば `hard_stop_literal_ambiguous` (読み 2) /
`hard_stop_literal_option_ambiguous` (読み 3) をログして従来の hard-stop ask に
落とす。deny 以外は捨てる。first token に placeholder が残る形 (`$PAGER .env`) は
`/bin/cat .env` の opaque ask と同格に扱い救済しない。deny reason の
placeholder は `${…}` に置換して表示し、path 形の除外案内 (`!<相対パス>`) は
変数部分が確定しないため抑止する (basename 形の案内のみ)。placeholder の
綴りは既定 patterns / 一般的なユーザー pattern の literal 部と衝突しない形を
選んだ (衝突すると変数 operand が常に deny になるため)。

**既知の残余リスク (placeholder 衝突)**: `*unexpanded*` のように placeholder
文字列 `__sfg_unexpanded__` へ一致する custom pattern を書いているユーザーには
誤 deny になる (`cat $VAR` / `cat $DIR/$FILE` のような変数だけの operand も
deny)。この誤 deny は **全 mode で terminal** — 本 plugin の deny は
bypassPermissions を含む全 mode で block する設計 (`make_deny` 固定) のため、
通常の hard-stop 摩擦 (default で ask、auto で allow) と違って **mode 変更に
よる回避手段が無い**。回避するには該当 custom pattern 自体を削除・変更する
しかない。既定 patterns はいずれも placeholder に一致しないため、custom
pattern を書いていない環境では発火しない。

### 2. residual metachar の quote-aware 化 (`handlers/bash/redirects.py`)

`_live_operator_metachars(segment)` が raw segment を `_lex` で word 分割し
(クォート外の空白のみが word 境界)、安全リダイレクト (`2>/dev/null` / `2>&1` /
`>` + `/dev/null`) の word を除外した上で、クォート外の metachar の集合を返す。
除外の判定は **演算子部と target 部を分ける** (`_is_safe_redirect_word` /
`_quote_removed`): 演算子 (`_SAFE_REDIRECT_OP_RE` = fd 番号 / `&` + `>`) は
word の**クォート外の接頭部**にだけ照合し、target は quote removal してから
安全 target と突き合わせる。bash は target をクォート除去してから使うので
`2>"/dev/null"` は `2>/dev/null` と同じ挙動になる一方、演算子部までクォート内
の `echo '2>/dev/null'` はデータであってリダイレクトではない — `_lex` が
クォート / エスケープの区切り文字自体も word に残すので、接頭部を先に切る形に
すればこの区別が構造的に付く (別途の到達不能な guard を置かない)。演算子の
文法 (`>>` / `>|` を含まない) は `constants` のフラグメント
`_SAFE_REDIRECT_OP` / `_SAFE_REDIRECT_TARGET` が唯一の定義で、1 token 形の
`_SAFE_REDIRECT_RE` もそこから合成する (regex を 2 本手書きすると drift する
ため)。`_analyze_segment` は (a) 集合が空で
なければ従来どおり residual ask、(b) `>` が無ければ書込みリダイレクトは
存在し得ないので metadata-only 経路の `_sensitive_redirect_target` を skip
する (`ls '>.env'` の誤 deny 解消)。エスケープ済み (`\>`) は bash 的に literal
なので数えない (`echo \> x` は `> x` を出力するだけでファイルを作らない —
bash 5 実測)。token ベースの旧判定 `_segment_has_residual_metachar` と
`_analyze_segment` の `live_metachars=None` fallback 分岐は当初「後方互換」と
して残したが、隔離内レビューで **production から到達不能** (全 call site が
quote-aware の結果を渡す) と確認したため撤去した — quote-blind な旧関数が
残っていると将来の保守者が「こちらが本体」と誤読するため。`live_metachars`
は必須引数になった。

### 3. ダブルクォート内 hard-stop の精緻化 (`handlers/bash/segmentation.py`)

`_has_hard_stop` はダブルクォート内では `_DQ_LIVE_HARD_STOPS` (`$` バック
クォート) だけを数える。`(` `)` `{` `}` `<` はダブルクォート内で literal
(bash 5 実測: `echo "A%(b)A"` は literal 出力 / 無クォートは syntax error)。
`_has_quoted_hard_stop` の前提条件 (`_has_hard_stop` False の segment に残る
hard-stop char はクォート内の不活性 char のみ) を docstring ごと更新。
`_lex` を見る scanner は 4 つ (`_split_command_on_operators` /
`_has_hard_stop` / `_expansion_chars` / `_live_operator_metachars`)
になり、module docstring に列挙した。

### 4. sed option script の positional 枠 (`handlers/bash/interpreters.py`)

`_sed_scripts` を option 経由 script と positional script の 2 リストに分離し、
`-e` / `--expression` / `-f` / `--file` が 1 つでもあれば positional を script
候補にしない (全 token を見てから決める — `sed p -e q f` の先行 positional
`p` もファイル)。機密 operand の deny は operand scan 側 (sed spec の
pattern_opts) が先に返すため保護は落ちない。

### 5. clobber 形リダイレクトの segment 分割 (`handlers/bash/segmentation.py`)

`_split_command_on_operators` が plain な `>` の直後の `>` / `|` を同一演算子
として 2 文字消費する (bash の最長一致字句と同じ。bash 3.2 / 5.3 実測で
`>|` / `2>|` / fused `>|target` が有効な clobber redirect、`>>|` / `&>|` /
`>||` は syntax error であることを確認)。書込み判定側の gate
(`may_write_redirect` / `_WRITE_REDIRECT_RE` / `_find_path_candidates` の
redirect 分類) は 0.25.0 の実装が最初から `>|` を扱えており、**変更は splitter
の分割のみ** — target が同一 segment に残りさえすれば既存 gate がそのまま
deny / allow を決める。パイプ (`|`) と論理和 (`||`) の分割は不変
(`ls >|| cat .env` は bash と同じく `ls >|` + `cat .env` に割れ、後続 segment
の deny は維持)。

### 6. 外部レビュー R1 の 2 件 (`segmentation.py` + `bash_handler.py` / `constants.py` + `redirects.py`)

どちらも **過剰 deny / 過剰 ask 方向**の誤り (保護が消える方向ではない) だが、
本 plugin は過去に false positive の摩擦が離脱原因になった実績があるため反映した。

1. **空展開しうる非クォート変数が引数位置をずらす** — 救済 scan (§1) の
   placeholder 置換は「展開は必ず 1 語になる」前提だったが、非クォートの展開が
   空文字列になると Bash の word splitting で語ごと消える。`grep $PAT .env` /
   `sed $SCRIPT .env` / `awk $PROG .env` は 0 語読みでは `.env` が
   pattern / program 枠に落ちて**ファイルとして読まれない**ため、誤 deny に
   なっていた。両読み一致を deny の条件にして解消 (詳細は §1)。
   **開示 (spec 被覆に依存する境界)**: 0 語読みの解釈は operand scan の
   `command_specs` に依存するため、`head -n $N .env` は **deny**、
   `git log -n $N .env` は **ask** になる。違いは `-n` が値を取る option として
   登録されているかだけで、実 bash では `head -n .env` も (invalid number で)
   ファイルを開かない。spec 未登録のコマンドは 0 語読みでも positional 扱いに
   なり、literal 形 (`head -n .env` は 0.24.0 以前から deny) と同じ結論に落ちる
   — つまり**未登録側は保守的に倒れる**が、後から `head` の spec を足すと
   この verdict は ask に変わる。spec の被覆は「deny を外す側」なので漏れ =
   現状維持という 0.22.0 の原則どおりで、非対称そのものは意図的。
   **読み 3 (下記 R2) も同じ境界に乗る**: 読み 3 はコマンドの spec が知って
   いる「値を取る option」を反例に使うため、spec の無いコマンド
   (`cat $OPTS .env` / `head $OPTS .env`) では読み 3 が成立せず deny 維持に
   なる。`cat` は実際に値を取る option を持たないので正しい結論だが、spec 未
   登録で実際には値を取る option を持つコマンドでは過剰 deny (摩擦) 側に倒れる
   — `head -n $N` / `git log -n $N` の非対称と同一の失敗方向
   - 確認 pass (0 語読み) の診断ログは捨てる (`_muted_logging`)。verdict を
     決めるためだけの再実行なので、`bash_classify` の分類ラベルと
     `bash_render_failed` / `bash_render_project_root` の counter を二重計上
     させない (採用するのは 1 語読み側の結論なので、確認 pass のラベルは
     「実際に採用した読み」を指さない)
2. **安全リダイレクト target のクォート変種が剥離されない** — quote-aware 化
   (§2) が「word 全体が非クォート」を剥離条件にしていたため、
   `git commit -m x 2>"/dev/null"` が live な `>` を見て allow → ask に退行して
   いた。演算子の live 性と target の quote removal を分離して解消 (詳細は §2)

### 7. 外部レビュー R2 の 1 件 — 展開がオプショントークンになる読み

R1 で入れた「両読み一致ゲート」(§6-1) には**第 3 の読みが抜けていた**。変数は
`-e` のような**値を取るオプション**にも展開されうる。`X=-e` のとき
`grep -e KEY $X .env` は `grep -e KEY -e .env` として実行され、`.env` は第 2 の
検索 pattern になる (grep は stdin から読むのでファイルは開かれない。
`grep --help` の `-e, --regexp=PATTERNS` に基づく)。語数は変わらないので読み 2
では捕まらず、読み 1 / 読み 2 のどちらも `.env` を FILE と分類して誤 deny に
なっていた。R1 と同じく**過剰 deny (摩擦) 方向**の誤りで、保護が消える方向では
ない。

個別コマンドの列挙ではなく**仕様ベースの規則**で母集団ごと畳んだ (この plugin
では過去に「exec option を持つコマンド」の列挙で外部レビューが長く往復した
実績があるため、reactive な個別対応は採らない):

- **適用範囲は「語全体が展開である語 (bare expansion word)」だけ**。語の内部に
  展開がある形 (`cat $PWD/.env` / `grep -e KEY $D/.env`) はその語自体が operand
  なので「後続の語を consume する」問題が起きず、読み 3 を 1 つも作らない。
  本節の修正で**動機ケース (パス前半が変数・ファイル名がリテラル) の deny は
  1 件も失われていない**
- **クォートの有無は無関係**。クォートは word splitting を止めるだけで
  オプション解釈は止めないため (`grep -e KEY "$X" .env` も同じ)、R1 で
  「クォート形は必ず 1 語だから deny 維持」としていた形は緩和側に動く
- **判定に使う知識は `command_specs` に既にあるものだけ**。
  `operand_lexer._option_reading_tokens` がコマンドの spec から **arity ごとに
  代表 option を 1 つ**借り、それを反例に使う (§8 で一般化。当初は「分離形で
  non-path の値を 1 つ取る」option 1 つだけだった)。spec が無いコマンドは
  arity 0 (値を取らない flag) の読みだけになり deny 維持 (境界の開示は §6-1)
- bare expansion word 1 つにつき読みを作り**全てが deny のときだけ** deny を
  採用する。語ごとに読みを分けるので「機密 operand より**前**にある語だけが
  役割を変える」という絞り込みは `_analyze_segment` の再実行で自動的に成立する
  (operand より後ろの語を置き換えた読みは deny のまま残る)。読みの総数が上限
  (4) を超える segment は読みを作らず救済 scan を諦める (hook の 2 秒 timeout
  予算を守る保険。摩擦側に倒れる。上限の実測は §8)

### 8. 外部レビュー R3 の 1 件 — 読みを arity ごとに一般化 (クラスごと解消)

§7 の実装は反例オプションを「分離形で non-path の値を **1 つ** 取るもの」に
絞る filter を持っていた。値を 2 つ取るオプション (`jq --arg NAME VALUE`) は
skip されるため、`jq . $X NAME .env` が全 mode で誤 deny になっていた
(`X=--arg` なら `NAME` と `.env` がオプションの 2 値として消費され、jq は
stdin から読む = ファイルは開かれない)。§7 の「反例は spec 宣言順の 1 option
だけ」という開示も同じ不完全さの別の面で、**個別対応では同型の指摘が繰り返す**
ため規則ごと一般化した。

- **読みは option ごとではなく arity ごとに作る**
  (`operand_lexer._option_reading_tokens`)。オプション数は数十あるが arity の
  種類は 3〜4 で頭打ちなので、読みの数は「bare expansion word 数 × arity 種類
  数」で組合せ爆発しない。**値の型 (path / non-path) で反例を絞る filter と、
  spec 宣言順の 1 option だけを試す制限は撤去した**
- **arity 0 (値を取らない flag) の読みを常に作る**。spec の無いコマンドでも
  作る (`git $SUB .env` は `$SUB` が flag なら `.env` がサブコマンド位置に
  ずれてファイルは開かれない)。`cat $OPTS .env` のように flag に化けても後続語
  の役割が変わらない形は deny 維持
- **対象外の bare expansion word は背景として flag に置く**。これも実在しうる
  読みで、こう置くと読みの族が最も緩い側になる (operand が候補から外れる経路
  は「どれかの語が option になって operand を飲む」か「operand より前の
  positional が全部消えて operand が第 1 positional = pattern 枠 / `git` の
  サブコマンド位置に落ちる」の 2 つで、後者は他の語が全部 flag のときに最大)。
  **複数語が同時に役割を変える組合せ**を別に列挙しなくて済むのはこの背景の
  おかげ (組合せは語数の指数になるので作れない)。`git $A $B log .env`
  (`A` が flag で `B=-C` なら `log` が値として消費され `.env` がサブコマンド
  位置に落ちる) はこれで覆う
- **`git` は option 表を 2 つ持つ** (global option 区間 =
  `_GIT_GLOBAL_VALUE_OPTS` / サブコマンド = `_SPECS["git <sub>"]`) ので、
  arity 代表も両方から借りる。借りないと `git $OPT log .env` (`OPT=-C` なら
  `log` が値として消費され `.env` がサブコマンド位置に落ちる = ファイルは
  開かれない) の読みが作れない
- **同じ arity の代表は「値が全て non-path」かつ「`pattern_opts` でない」もの
  を優先**する。この 2 条件を満たす option は同 arity の他を支配する (path の
  値は候補に残り、pattern_opt は pattern 枠を閉じて候補を**増やす**ので、
  どちらも反例として弱い)。`-e` (pattern_opt) だけを反例にしていた §7 では
  `grep "$PAT" other .env` が誤 deny だった (`PAT=--include` なら `other` が
  値として消費され `.env` が検索 pattern になる)。全 spec が arity ごとに
  この「支配的」option を宣言していることはテストで固定した
  (`test_spec_table_has_dominant_option_per_arity`)
- **語 × arity の総当りで尽きる根拠**: operand `O` が option の値として
  consume されるには `O` の d 語前に arity >= d の option トークンが要る。
  展開は自分の位置より後ろに語を挿し込めないので、`O` を飲み込めるのは「`O`
  の d 語前の bare expansion word が arity >= d の option に化ける」読みだけ
  (語が複数語に word splitting される形も、`O` との距離は変わらないので同じ
  読みに帰着する。語が増える方向は positional が増える = deny 側)
- 上限は **読みの総数** 4 (§7 は「語数」4)。総数は
  **語数 × (arity 種類数 - 1) + 1** — arity 0 を対象語に当てた読みはどの語を
  選んでも「全部 flag」の同一文字列になるので 1 つに畳まれる (`cat` のように
  arity 0 しか代表が無いコマンドは語がいくつあっても読みは 1 つ)。
  segment 長の上限 (64KB) での実測は上限 4 で **571ms** / 6 で 741ms /
  8 で 912ms (読み 3 なしの同長コマンドは 201ms、救済 scan 自体が走らない
  変数なしは 93ms)。timeout 超過時は**出力ごと破棄されて decision が消える**
  無音 fail-open のため、§7 が採った動作点 (540ms) を維持する 4 に据え置いた
  (3 に下げると `grep -e K $A $B $C .env` の評価を落として摩擦が増え、6 に
  上げると予算の 37% を使う)
- 診断ラベルを分離: 読みが食い違ったときの
  `hard_stop_literal_option_ambiguous` と、読みの数が上限を超えて**評価せずに
  諦めた** `hard_stop_literal_option_budget` を別に数える (前者は判定結果、
  後者は性能側の保険なので分布を混ぜない)

**残る境界 (いずれも過剰 deny = 摩擦方向)**: spec が宣言していない arity
(例: jq の宣言 arity は最大 2 なので `jq . "$X" NAME other .env` は deny 維持)、
spec 自体が無いコマンド、上限超過による諦め。いずれも「本来 ask にすべきものが
deny のまま」であって保護は落ちない。

### 検証

- 1〜4 は修正前に失敗する回帰テストを追加してから修正 (negative control:
  修正 5 ファイルを stash して新テスト 22 件を実行 → 49 failures + 1 error を
  確認 → pop)。5 (隔離内レビュー後) も同様に splitter 修正だけを stash して
  新テスト 10 件を実行 → 24 failures を確認 → pop。6 も同様で、修正 1 は
  `segmentation.py` + `bash_handler.py` を同時に stash して新テスト 4 件を実行
  → 8 failures + 1 error (新ヘルパの ImportError)、修正 2 は `constants.py` +
  `redirects.py` を同時に stash して新テスト 4 件を実行 → 8 failures + 1 error
  を確認 → pop (1 ファイルだけ stash すると ImportError で全件 error になり
  failure 件数が意味を失うため、fix ごとに関係ファイルをまとめて stash する)
- 7 も同様に `segmentation.py` + `operand_lexer.py` + `bash_handler.py` を
  同時に stash して新テスト 6 件を実行 → **13 failures + 2 errors** を確認 →
  pop。13 failures は全て `handle()` を通す挙動レベルの assertion (新ヘルパを
  名前で import する unit テスト 2 件だけが ImportError になるため、失敗件数が
  意味を持つよう挙動レベルのテストを主にした)
- 8 も同じ 3 ファイルを stash して該当テストクラスを実行 → **10 failures +
  4 errors** を確認 → pop。10 failures が negative control 本体で、全て
  `handle()` を通す挙動レベル: arity 2 (`jq . "$X" NAME .env` /
  `jq . $X NAME .env`)、pattern 枠を閉じない option (`grep "$PAT" other .env` /
  `grep $PAT other .env` / `rg "$PAT" other .env`)、`git` の global option 区間
  (`git $OPT log .env` / `git "$OPT" log .env` / `git $OPT show HEAD:.env` /
  `git $OPT log -- .env` / `git $A $B log .env`)。4 errors はヘルパの API 変更に
  よる ImportError で、控除して数える。修正前も後も deny のままであるべき
  guard (`cat $OPTS .env` / `grep -f $F .env` / 動機ケース群) は failures に
  含まれない = control が実際に効いていることの確認になる
- 8 のコーパス検証は 2 段構え。(a) §7 の denominator (1,344 コマンド /
  2,688 verdict) で救済 scan 由来の deny を測り直し **84 verdict / 42 コマンド
  で不変**、全 bucket 件数も verdict/label とも row 単位で完全一致 (arity 一般
  化による既存 deny の損失ゼロ)。(b) コーパスを **1,488 コマンド /
  2,976 verdict** に拡張 (arity 2 の option 形 / 値が path の option 形 /
  pattern 枠を閉じない option 形 / flag に化ける形 / `git` の global option
  区間形 / 距離が arity を超える形 / 上限超過形 = 60 件を追加) して main と
  比較 → 316 件変化・**UNCLASSIFIED 0**。
  §7 から §8 への変化は 46 verdict (23 コマンド) で**全て deny → ask/allow の
  一方向** (逆方向ゼロ): 22 コマンドは新たに覆った誤 deny
  (`hard_stop_literal_option_ambiguous`)、1 コマンドは上限超過による諦め
  (`hard_stop_literal_option_budget`。`jq . $A $B NAME .env` = 読み 5 つ)。
  動機ケース (`cat $PWD/.env` / `grep -e KEY $D/.env` 系) は 1 件も
  失われていない
- 旧版コーパス diff (上記 2,688 verdict) の分類は集計 key を TAB 区切りで
  実施 (コマンド本文に `|` が現れるため `|` 区切りは使わない)。隔離内レビュー
  後の再実行ではコーパスに clobber 変種 50 件 (fd 番号付き / fused / クォート
  内 / エスケープ / `>||` `>>|` `&>|` との区別 / 非機密 target / 変数同居) を
  追加し、外部レビュー反映時にはさらに 87 件 (pattern / program 枠を持つ
  コマンド × 非クォート変数 × 機密パス、同・クォート変数、安全リダイレクト
  target のクォート変種 = fd 付き / fd 複製 / clobber との組合せ) を追加した。
  **この 2 クラスは拡張前のコーパスに 1 件も無く、diff では検出できなかった**
  (旧 205 件に allow → ask の bucket が無かったのはそのため) — 拡張後は
  修正前 branch に対して 57 件の退行として現れることを確認済み

## 0.24.0

恒久除外レシピを**承認した 1 ファイルだけ**に絞れるようにした。0.23.0 で開示した
「除外行は basename 単位でしか書けず、同名ファイル全部の保護が落ちる」制約の解消
(2026-08-28 の多角レビューで別件に切り出した follow-up)。

- **判定境界 (deny / allow / ask) の変化**: (1) `/` を含む rule (**path 形**) が
  project root 相対 path と比較されて**一致するようになる**。0.23.0 までは
  `!config/prod.pem` は格納されても一度も一致しなかった。既定 `patterns.txt` に
  path 形の行は無いので、`patterns.local.txt` に path 形を書いていない限り既存の
  verdict は変わらない。(2) Stop hook がサブディレクトリで発火したとき、親 dir 名
  (parts) を cwd 相対ではなく **root 相対**で評価する (cwd と root の間の
  ディレクトリ名も見る = root で発火したときと同じ verdict。deny 側にしか
  動かない)。コロンを含む Bash operand (VCS / リモート pathspec、URI) には
  path 形 rule を**適用しない** (basename 形のみ = 0.23.0 までと同じ、§5 R2 P1)
- 旧版 (main) と本 branch で同一コーパス (matcher 592 + Bash 2,616 + Read/Edit 96 +
  Stop 9 = **3,350 verdict**) を流した diff は**すべて上記 (1)(2) に分類でき
  説明不能ゼロ** (path 形 rule を与えた変種と、Stop の root 相対 parts 1 件)
- テスト件数: redact 1,024 → **1,051** / check 80 → **92** (計 1,143)

### 1. path 形 rule (`_shared/matcher.py`)

rule の**形**で比較対象が決まる: `/` を含まない行は従来どおり basename (と
parts) に fnmatch、`/` を含む行は **project root からの相対 path 全体**と比較する。
両形は 1 本のリストとして出現順に last-match-wins で評価し、形ごとに階層を
分けない (「書いた順が強さ」の契約を守る。既定 → ローカルの順なので、ローカルの
`!config/prod.pem` は既定の `*.pem` より後ろで評価される)。

意味論は fnmatch の継承ではなく **gitignore 準拠を明示的に採用**した
(`fnmatch` の `*` は `/` を跨ぐため、`!*/prod.pem` が gitignore に慣れた読み手の
期待と違う動きをする)。小さな translator を自前で持つ:

| 書き方 | 意味 |
|---|---|
| `config/prod.pem` / `/config/prod.pem` / `./config/prod.pem` | root 相対の path 1 本 (途中に `/` があれば root アンカー) |
| `fixtures/` | 任意の深さの `fixtures` ディレクトリ配下すべて (末尾 `/` だけの rule はアンカー無し) |
| `/fixtures/` / `certs/fixtures/` | アンカー付きディレクトリ |
| `*` / `?` / `[...]` | `/` を跨がない |
| `**/x` / `x/**` / `a/**/b` | 任意の深さ / 配下すべて / 0 個以上のディレクトリ |

gitignore との**意図的な相違**: 末尾 `/` の無い rule は path 1 本だけに一致し、
同名ディレクトリの配下には及ばない (除外は狭い方が安全。配下を含めたければ
`fixtures/` か `fixtures/**` と書く)。`\` はエスケープではなく literal
(basename 形と同じ)。比較は lexical (symlink 解決なし)、大文字小文字は
basename 形と同じ既定 (無視)。全表は `docs/PATTERNS.md` の「rule の形で比較対象が
決まる」節。

**root の定義**: `resolve_project_root(cwd)` = `[project:]` セクションの key と
同じ値 (`$CLAUDE_PROJECT_DIR` → `.git` 上方探索)。Stop だけ git の toplevel を
使う案は採らなかった — monorepo (`$CLAUDE_PROJECT_DIR` がサブディレクトリ) で
Stop が出したレシピが Read / Edit / Bash で効かなくなるため。4 つの呼出点
(Read / Edit / Bash / Stop) が同じ root で matcher を呼ぶので、どの hook が出した
レシピも他の hook で同じ 1 ファイルに効く。root を解決できない場所 (非 git
ディレクトリ等) / root 配下でない path では path 形は一致しない (0.23.0 までと
同じ挙動)。

### 2. 呼出点 (9 箇所 / 4 handler)

`is_sensitive(path, rules, *, parts=True, root=None)` に keyword-only の `root`
を追加 (0.22.0 の `parts` の延長)。

- Read / Edit: `normalize` 済みの絶対 path + `resolve_project_root(cwd)`
- Bash: コマンド単位で root を 1 回解決して全 segment / operand で共有
  (`_analyze_segment` / `_operand_is_sensitive` / `_sensitive_redirect_target`)。
  Bash operand は引き続き `parts=False` だが path 形は評価する (Bash で
  レシピが効かなければ 1 ファイルに絞る意味が無い)。コロンを含む operand は
  片の基準を確定できないため path 形を適用しない (§5 R2 P1)
- Stop: `git ls-files` の cwd 相対 path に `checker.root_offset(cwd, root)` を
  前置して **root 相対**に組み立てて渡す。戻り値の `path` (表示 / stop-ack) は
  cwd 相対のまま

### 3. レシピと開示文の書き換え

- `_exclude_hint(basename, literal_name, relpath)`: `relpath` (root 相対 path) が
  あれば **path 形を既定**に案内し (`!other/prod.pem` (この 1 ファイルだけ))、
  basename 形は「同名ファイルをすべて外したい場合だけ `!prod.pem`」として併記。
  無いときは basename 形のみ + 「path 形は案内できない」注記。Bash の 10
  category builder と `edit_deny` に `relpath` を通した
- Bash の `relpath` は **literal operand (glob 無し・`:` 無し) が root 配下に
  解決できたときだけ** (`_operand_relpath`)。glob はユーザーが書いた形をそのまま、
  VCS / リモート pathspec は git の解釈 (repo root 相対) と cwd 結合が一致しない
  場合があるため basename 形のみ
- Stop の `_build_reason`: レシピを path 形 (`!sub/deep/.env`、cwd に関わらず
  root 相対) で出し、basename 形を「同名ファイルをすべて外したい場合だけ
  basename 形にする: `!.env` / ...」として併記。root を解決できないときは
  basename 形のみ (intro にその旨を書く)
- `EXCLUDE_SCOPE_WARNING` を 2 形に書き分け: path 形 = その 1 ファイルだけ
  (root 配下のみ) / basename 形 = 同名すべて + 同名ディレクトリ配下 + セッションが
  触る絶対パス全部。0.23.0 の「1 ファイルだけの除外は不可」は事実と矛盾するので
  削除

### 4. 裏が取れなかったこと (開示)

- **VCS pathspec の基準**: `git show HEAD:sub/.env` の `sub/.env` は git では
  tree root 相対だが、hook は cwd に結合して評価する。初版は案内だけを出さない
  側に倒し判定には path 形を適用していたが、Codex R2 P1 の再現形 (cwd=`/r/a` で
  `HEAD:secret/.env` → 承認済み `!a/secret/.env` が未承認の `/r/secret/.env` を
  allow) を受けて**判定にも適用しない**に確定した (§5)
- **symlink / realpath**: `$CLAUDE_PROJECT_DIR` と `cwd` の一方が symlink 経由で
  文字列として配下関係にならない組み合わせでは path 形が一致しない (basename 形は
  従来どおり)。hook の stat 予算と TOCTOU 方針 (resolve しない) から lexical に
  留めた
- **Stop の root 相対 parts**: 「サブディレクトリでも root と同じ verdict」を
  整合性の改善と判断したが、cwd がたまたま機密名ディレクトリ (`.env/`) 配下の
  とき報告が増える (deny 側)

### 5. PR レビュー指摘の反映

- **R1 P1 — root 直下のレシピが basename 形に化ける**: root 直下のファイル
  (最典型は root の `.env`) は root 相対 path に `/` が無いため、生成した
  `!.env` は path 形ではなく basename 形として評価される。案内は「この 1 ファイル
  だけ」と言いながら、実際にはセッションが触る `.env` 全部 (nested / 他
  プロジェクト含む) の保護が外れていた。`_shared.patterns.path_rule_for` を
  新設して **`/` を含まない相対 path には先頭 `/` (root アンカー) を付け**、
  Stop のレシピと Read / Edit / Bash の案内の両方に通した (`!/.env`)。
  docs (PATTERNS.md / README) にも「root 直下は先頭 `/` が必須」を明記。
  回帰テストは matcher (`/.env` が root の 1 本だけに一致) / hint / Edit / Bash /
  Stop の各経路で、案内どおりに書いた rule がその 1 ファイルだけを外すことを
  固定する
- **案内文の byte 予算**: 上記の書き方を `EXCLUDE_SCOPE_WARNING` にも書いた初版は
  案内が 1,427 byte (0.23.0 は 1,061) になり、Edit の deny reason で 32KB 超の
  `.env` の minimal info が押し出されて鍵一覧が消えた (既存テスト 2 件が検出)。
  書き方の説明は docs とレシピ生成に任せて警告文を 1,205〜1,247 byte に戻し、
  案内が伸びると minimal info が消える境界を実測して床テストで固定した
- **R2 P1 — VCS pathspec の片を cwd 基準で解決すると別ファイルを許可しうる**:
  git の `<rev>:<path>` は `<path>` を tree root 相対で解釈するが、hook は cwd に
  結合する。サブディレクトリ `/r/a` から `git show HEAD:secret/.env` を実行すると
  git は `/r/secret/.env` を読むのに hook は `/r/a/secret/.env` を評価するため、
  そちらを承認した `!a/secret/.env` が basename の include を打ち消し、**未承認の
  root 直下の secret が allow** になっていた。repo root を subprocess 無しで確定
  できず (`$CLAUDE_PROJECT_DIR` は git toplevel と一致しない場合がある)、リモート
  pathspec / URI には基準そのものが無いため、**コロンを含む operand には path 形
  rule を適用しない** (basename 形のみ = 0.23.0 と同じ、過剰 deny 側) に確定。
  R1 で入れた「片の basename が全体と同じなら全体評価を skip」は目的を失うので
  撤去し、pathspec の判定は 0.23.0 と同一に戻した。`git show HEAD -- sub/.env` の
  ような plain operand なら path 形が効く
- **R2 P2 — 不正な文字クラスを含む path 形 rule が `re.error` を投げる**:
  `secrets/[z-a].pem` のような逆順の範囲は translator がそのまま regex に渡して
  compile 時に落ち、PreToolUse は全 tool で internal error deny、Stop は block を
  出さずに終了していた (壊れた local rule 1 行の影響として大きすぎる)。
  `_compiled_path` が `re.error` を never-match (`(?!)`) に畳む — fnmatch が空の
  範囲を `(?!)` にするのと同じ扱いで、exclude なら保護が残る側、include なら元々
  効いていない側に倒れる。matcher / Read / Bash / Stop の各経路で「壊れた rule が
  混ざっても他の rule は通常どおり効く」ことを固定

## 0.23.0

2026-08-28 の多角レビュー (main + サブエージェント 8 体) で検出した不具合の修正。
**秘密鍵の生バイトが reason に混入する P0** と、**レイテンシ予算の大幅超過 2 経路**が
中心。

- **判定境界 (deny / allow / ask) の変化: 1 点のみ** — 64KB 超の Bash segment が
  `ask_or_allow` に倒れるようになる (§5b)。それ以外は不変で、`.pem` / `.key` /
  `id_rsa*` は従来どおり deny、変わるのは reason の**中身**
- テスト件数: redact 862 → **934** / check 79 → **80** (計 1,014)

### 1. 不具合の内容

`redaction/keyonly_scan.py:15` の
`_KEY_RE = ^\s*(?:export\s+)?([A-Za-z_][\w.\-]*)\s*[:=]` が、PEM 最終行
(base64 パディング `=` で終わる行) を `KEY=` 形式と誤判定し、**base64 本体を
そのまま「鍵名」として reason に出力していた**。

`[\w.\-]` は base64 の `+` `/` を含まないため **最終行に `+` `/` が無いときだけ**
発火する確率的な漏れで、実測の発火率は RSA-2048 で 30 本中 1 本程度。
出力は `NOTE: ... Real values are NOT in context.` と
`note: ... values never read.` に挟まれた位置に出ており、**内容と主張が矛盾**していた。

同一欠陥が 3 経路にあった: `redaction/opaque.py` (`scan_keys`, 32KB 以下) /
`redaction/engine.py` (`scan_stream`, 32KB 超) / `redaction/dotenv.py`
(`_LINE_RE`, `.env` に値として PEM を埋めた形)。

941 件のテストを通過していた理由は、**PEM 形状の fixture が 1 件も無かった**ため
(`grep -rni 'BEGIN RSA|BEGIN PRIVATE|BEGIN OPENSSH' tests/` → 0 件)。

### 2. 対処 (2 層)

**`redaction/pem.py` (新規)** — ファイル全体が armored 鍵なら専用経路に分け、
block の種別と件数だけを返す:

```
format: pem (armored key / certificate)
blocks: 1
block types:
  1. RSA PRIVATE KEY
armored bytes: 1679
note: key material is never parsed or returned. only block labels and counts are shown.
```

判定は basename ではなく**内容の sniff** (先頭 40 行以内の `-----BEGIN ...-----`)。
`id_rsa` のような拡張子なしファイルを basename だけで判別できないため。
`_detect_format` が既に format を確定しているケース (`.env` 等) には介入しない
(`.env` に PEM を値として埋めた形は dotenv 経路のまま扱いたいため)。

**多層防御** — `keyonly_scan` / `dotenv` の鍵名候補に
`pem.looks_base64_fragment` ゲートを追加。「24 文字以上 / `_` を含まない /
英大小混在 / 数字を含む」を全て満たす候補を base64 断片とみなして棄却する。
閾値を 24 にしているのは `someVeryLongCamelCaseKeyName` のような正当な名前を
巻き込まないため (数字を含む条件と併せて false negative を抑える)。

### 3. 情報面の変化

PEM ファイルの reason は「鍵名の羅列 (実体は base64 断片)」から
「block 種別 + 件数 + armored バイト数」に変わる。**漏れを塞ぐと同時に
「何のファイルか」が従来より明確になる** (思想 2 に整合)。
BEGIN と END の数が合わないときは truncate の可能性を note で示す。


### 4. 恒久除外レシピの影響範囲を開示

Stop / Read / Bash が案内する恒久除外レシピは **basename 単位**で効くため、
承認した 1 ファイルではなく**プロジェクト内の同名ファイル全部**の保護が落ちる。
しかも効果は Stop の報告に留まらず **Read / Bash / Edit / Write の保護そのもの**に
及ぶ。従来の文面「以後の Stop / Read / Bash で報告されなくなります」では、
"報告されない" が "保護されない" と同義であることも、同名ファイルが巻き添えに
なることも伝わらなかった。

`_shared.patterns.EXCLUDE_SCOPE_WARNING` を新設し、両 hook の案内文に挟む形で
この 2 点を明示する。あわせて、`is_sensitive` が親ディレクトリ名も評価するため
**同名ディレクトリの配下も保護から外れる**ことも明記した
(`!certs` はディレクトリ `certs/` の中身にも及ぶ)。ただし `is_sensitive` は
basename を先に評価するため、配下のファイルが別の include 行に単独で一致
する場合 (`certs/.env` 等) はそちらが優先され保護が残る。開示文が過大主張に
ならないようこの限定も併記している。

さらに **`[project:]` はどの rule を読み込むかを決めるだけ**で、読み込まれた
後の matcher は operand がプロジェクト配下かを見ない。したがって除外は
**そのセッションが触る絶対パス全部** (他プロジェクトの同名ファイルを含む) に
効く。当初「このプロジェクト内」と書いていたのは誤りだったので訂正した
(実測: `[project:/repo-a]` 配下で `!.env` を足すと `/other/repo/.env` の
保護も外れる)。**範囲を実際にプロジェクト内へ限定する作業は判定境界の変更**
にあたるため別途対応する。

案内は **必ず全文が残る**ようにした。`core.output._truncate` は末尾から
無条件に切るため、minimal info が大きいと**レシピ (`!.env`) だけ見えて警告が
切れる**状態になっていた (30 キーの `.env` で実測: reason 3,071 byte、
`保護そのもの` が消失)。実行可能な除外コマンドを見せながら影響範囲を隠すのは
informed consent の逆なので、`_join_with_exclude_hint` を新設し
**可変長側 (minimal info / suggested_keys) を先に削って案内の場所を確保**する。
**Bash の 10 経路と Edit/Write 経路のすべてがこれを通る**。

当初は Bash 側だけを直し、Edit/Write 側は `existing_render` しか予算に
入れていなかったため `suggested_keys` が膨らむと同じ不具合が残っていた
(実測: 57 文字級のキー 30 本を Write する content で、`!.env` は見えるのに
`保護そのもの` と `承認なしに追加しない` が消失)。

この「片方の経路だけ直す」ミスは 0.23.0 で 3 回起きた
(inline/streaming の block 数、dotenv/keyonly のコメント除去、本件) ため、
`tests/test_exclude_hint_never_truncated.py` で**経路を列挙して横断的に**
検査する。修正を無効化した negative control で両経路とも落ちることを確認済み。

**生成する除外行は fnmatch の literal 化**する (`escape_glob`)。rule は
`fnmatchcase` で評価されるので、`key[1].pem` のようにメタ文字を含む
ファイル名をそのまま出すと **その file 自身にマッチせず** `key1.pem` を
巻き込む — 承認したファイルの保護が残り、無関係なファイルの保護が外れる
という、影響範囲の開示と正反対の結果になる。

escape するのは **実ファイル名を扱う経路だけ** (Stop のレシピ / Read・Edit の
案内)。Bash の operand は `cat .env*` のように**ユーザーが書いた glob** で
ありうるので、そこを escape すると意図した glob 除外が壊れる
(`!.env*` が「`.env*` という名前のファイル」の除外に化ける)。
メタ文字を含まない名前は素通しなので、通常のレシピの見た目は変わらない。**範囲は狭まらない** (黙った過剰付与を informed consent に
変えるだけ)。範囲を狭める作業 (matcher に相対パス階層を追加) は判定境界の変更に
あたるため別途対応する。


### 5. レイテンシ: パターンキャッシュと巨大セグメントのガード

`docs/DESIGN.md` 設計原則 4 の **「Latency <100ms 目標」**に対し、2 経路で
大幅な超過が実測された。この hook は Read / Bash / Edit / Write の毎回発火し
全セッションにレイテンシを足すため、目標超過そのものが実害になる。

**(a) `fnmatch` の内部キャッシュ境界** — `_shared/matcher.py::_last_match_verdict`
は rules 全件を operand ごとに走査するが、`fnmatch._compile_pattern` の
`lru_cache` は **maxsize が Python バージョン依存** (3.9 = 256 / 3.11+ = 32768) で
plugin から制御できない。rules が maxsize を超えると **operand 数 × rule 数の
オーダーで正規表現が再コンパイル**される。

実測 (system python 3.9.6 / 50 operands):

| rules | 修正前 | 修正後 |
|---|---|---|
| 256 | 11.0 ms | 9.0 ms |
| 306 | **338.5 ms** | 10.0 ms |
| 556 | 3,470.6 ms | 23.4 ms |
| 856 | **5,380.0 ms** | **32.1 ms** |

到達経路は「多数プロジェクトへの分散」ではなく **1 つの長寿命 repo が自分の
`[project:]` セクションに 250 件超の承認除外を蓄積する**こと — 本 plugin の
恒久除外レシピが誘導する使い方そのもの。自前の regex キャッシュを持たせて
Python バージョンへの依存を断った。Stop hook の 15 秒超過要因も同一原因で、
1 箇所の修正で両経路が解消する。

キャッシュは **上限を設けない dict** にしている。上限付き LRU では
「rules 件数 > maxsize」で同じ崖が再現するため (初版は maxsize=8192 にしたが、
3.11+ の `fnmatch` (32768) より小さいので **8,192 件超でむしろ退行**した —
8,002 rules が 139.7ms に対し 8,202 rules で 4,884.3ms)。hook プロセスは
1 ツール呼び出しで終わる短命プロセスで、rules は patterns ファイルで有界なので
上限なしで安全。修正後は 12,002 rules でも 222.5ms で線形。

**(b) `shlex` の超線形コスト** — `handlers/bash_handler.py` の `shlex.split` は
segment 長に関わらず無条件に呼ばれる。cProfile で 200KB 単一トークンの総 479ms
のうち **341ms が stdlib `shlex.py::read_token`** (plugin 自前の `_lex()` は
66ms で線形)。

実測 (subprocess end-to-end):

| 引数サイズ | 修正前 | 修正後 |
|---|---|---|
| 200KB | 395.9 ms | **72.9 ms** |
| 400KB | 1,178.2 ms | 124.7 ms |
| 600KB | **2,569.6 ms** (2 秒 timeout 超過) | 203.4 ms |
| 800KB | 4,808.8 ms | 296.8 ms |

長さ判定は **policy 読込の後、segmentation の前**で command 全体に対して行う。
`patterns.txt` 読込失敗は全 mode deny 固定 (README の Fail-closed 表) なので、
長さガードを先に置くと 64KB 超のコマンドに限ってこの fail-closed を迂回して
`ask_or_allow` (= lenient mode では allow) になってしまう。policy 読込は
ファイル 2 つの読み取りだけで、後段の per-character lexer に比べれば安価。
`_split_command_on_operators` と `_has_hard_stop` はどちらも全文字を舐める
per-character lexer で、しかも超線形なため、ガードを segment ループ内に置くと
**そこへ到達する前に予算を使い切る**:

| command | 2 パスのみ (修正前) | end-to-end (修正後) |
|---|---|---|
| 64KB | 17.2 ms | 42.0 ms |
| 512KB | 145.9 ms | 29.6 ms |
| 1024KB | 429.8 ms | 32.7 ms |
| 2048KB | **1,398.6 ms** | **37.5 ms** |

`_MAX_COMMAND_CHARS` (64KB) を超えた command は tokenize せず
`ask_or_allow("segment_too_large")` に倒す。hook が**時間内に自ら decision を
返す**ため、timeout で出力ごと破棄されて無音 fail-open になる経路
(公式仕様: timeout 到達時は hook の出力は破棄され decision は無し) を避けられる。
上限**内**であれば `continue` で `pending_ask` に積むだけなので、他 segment の
deny 検出は従来どおり続く (0.11.0 の segment 単位再評価を維持)。

**意図したトレードオフ**: 上限を**超えた**複合コマンド
(`<64KB 超の引数> && cat .env` 等) は deny に到達しない。その operand を
見つけるには上記 2 パスを全文字に走らせる必要があり、それ自体が予算を
超えるため。timeout すると hook の出力ごと破棄され **decision が消える**ので、
「時間内に ask を返す」方が「時間切れで何も返さない」より強い。64KB 超の
コマンドに機密 operand を同居させる形は「うっかり」の範疇を超えるため、
思想 1 の射程外として受容する。

**判定境界の変化**: (a) は無し。(b) は 64KB 超の segment が `ask_or_allow` に
倒れるようになる (従来はそのまま解析していた)。ただし 64KB 超の単一 segment は
通常のセッションが書く形ではなく、`ask_or_allow` は lenient mode で allow に
なるため autonomous 実行への影響は無い。


### 6. PR レビュー指摘の反映

**(a) `.env` 埋め込み PEM をパーサ状態で追跡する** — §2 の多層防御ゲートは
「24 文字以上 / `_` を含まない / 大小混在 / 数字あり」というヒューリスティックで、
**RSA / EC PKCS#8 の末尾行が閾値より短い**ケースを素通りしていた。
実測: 末尾行 `AbCd12=` (6 文字) が鍵名として出力される。

候補文字列の形ではなく **`-----BEGIN` / `-----END` によるブロック状態**を
`redact_dotenv` で追跡し、block 内の行を丸ごと捨てる形に変更した。
ヒューリスティックは block 外に落ちた断片用の第 2 層として残す。

**(c) inline 経路でも 50 block 超を数え落とさない** — `redact_pem` は
`_MAX_BLOCKS` で `break` していたため、32KB 未満で 60 block のバンドルが
「50 block」と報告され、END との差から**誤った BEGIN/END 不一致 note** まで出ていた。
`_MAX_BLOCKS` は列挙する label の preview 上限であって block 数の上限ではないので、
件数は全件数え、label だけを打ち切る形に直した (streaming 版と同じ扱い)。

**(e) preview 打ち切りの note は label を実際に省いたときだけ出す** —
ちょうど `_MAX_BLOCKS` 件のとき、全 label を列挙できているのに
「最初の 50 件のみ」と表示していた (境界の off-by-one)。inline / streaming の
両経路で `> _MAX_BLOCKS` に統一した。49 / 50 / 51 の 3 点と、両経路の判定一致を
テストで固定している。

**(d) 綴りベースのヒューリスティックを撤去し parser context に一本化** —
`looks_base64_fragment` は「24 文字以上 / `_` を含まない / 大小混在 / 数字あり」で
判定していたが、`oauth2ClientSecretProduction` / `stripeApiKeyV2Production` のような
**versioned camelCase の正当な鍵名を巻き込んで黙って報告から落として**いた
(entries が過少になり設定のメタ情報が隠れる)。

ブロック判定は **コメント除去後の値**で行う。生の値で見ると
`A=one # -----BEGIN PRIVATE KEY-----` のようにインラインコメントへ例示として
書いただけの marker で block が開き、END が現れるまで以降のキーが丸ごと
報告から消える。

判定は `pem.opens_pem_block` / `closes_pem_block` の 2 関数に集約し、
dotenv (inline) と keyonly_scan (32KB 超の streaming) の**両方がこれを呼ぶ**。
当初は inline 側だけにコメント除去を実装したため、`redact_large_file` 経由の
大きい `.env` で同じ不具合が残っていた — 片側だけ直すと挙動が割れる箇所なので
共通関数にした。

(a) で `redact_dotenv` に入れたブロック追跡を `keyonly_scan` の
`scan_keys` / `scan_stream` にも展開し、**ヒューリスティックは削除**した。
ブロック状態の追跡は位置にも綴りにも依存しないため、
(a) の「短い末尾行」と (d) の「長い正当な鍵名」の両方向の誤りが同時に消える。

**(b) 32KB 超 bundle の block 数をストリーム全体から数える** — 先頭 8KB だけを
見て `redact_pem` に渡していたため、**20 block の証明書バンドルが「約 5 block」と
報告**されていた。さらに `end_markers` を `blocks` で上書きしていたため、
BEGIN/END の不一致 note も出ず truncation が隠れていた。

`pem.scan_pem_markers` を新設し、`scan_stream` と同じ 1MB 上限でストリーム全体の
marker を数える。上限超過時は `truncated_scan` で件数が部分的である旨を出す。
chunk 境界を跨ぐ marker のため 128 文字の重なりを保持するが、
**carry 内で完結する match は前回計上済みなので `m.end() > len(carry)` で除外**する
(この除外が無いと境界付近の marker が二重計上される — chunk サイズ 7 通りで検証)。

### 7. テスト

`tests/test_pem.py` (17 件) と `tests/fixtures/keys/synthetic_rsa.pem` を追加。

fixture は**実鍵ではなく合成データを固定**で置く。発火は最終行に `+` `/` が
無いときだけなので、実鍵を生成してテストすると**約 90% の確率で pass する
flaky テスト**になるため (経緯は `tests/fixtures/keys/README.md`)。
`test_fixture_has_the_triggering_shape` が「fixture が発火する形であること」自体を
pin しており、fixture が更新されてもテストが空振りにならない。

修正を無効化した negative control で 17 件中 7 件が失敗することを確認済み。

## 0.22.0

**Bash operand の取り出し方の誤読 5 件を修正** (2026-08 精査の「operand をどう
取り出すか」クラスタ)。実ログ (burst 除去後 2.5 か月) の hard deny のうち git /
grep / sed / awk の 4 コマンドで 48%、hard_stop_quoted 193 件のほぼ全部が本節の
(3) と (5) に相当し、いずれも **deny は lenient mode でも緩和されないため作業が
止まる** 種類の false positive だった。判定境界は「誤読を直す」方向に動き、既定
patterns.txt が守る本物の機密パス (basename 一致) の deny は不変。改善側で deny
に変わる形が 3 つある (後述の表)。

- テスト件数: redact 862 → **910** / check **79** (計 989)。
- 新規: `handlers/bash/command_specs.py` (コマンド別 option 知識)、
  `tests/test_operand_candidates.py`、`tests/test_segmentation.py`。
- 旧版 (0.20.0) と本版で 306 コマンドのコーパスを流した verdict diff は 50 件、
  全件が本節で意図した変更か開示事項 (説明不能ゼロ)。

### 1. grep 系 / jq / awk / sed の第 1 positional (pattern) が path 扱いで hard deny

`operand_lexer._find_path_candidates` は「option で始まらない token = path 候補」
の一律規則だったため、`grep <pattern> <file>` の pattern 側も path 候補になり
`grep .env README.md` / `grep -rn '.env' src/` / `rg -n id_rsa .` /
`jq '.env' package.json` が「機密ファイルを読む」と誤認されて全 mode で deny に
なっていた (`grep_extract.py` は 0.10.0 から「最初の positional は pattern」前提で
deny reason を組み立てており、判定側と説明側で同じ token の扱いが矛盾していた)。

- コマンド別の option 知識 `_CmdSpec` を導入し、token 列を option / option の値 /
  positional / redirect に字句分けしてから候補を決める
- grep egrep fgrep rg ag ack / git grep / jq / awk 系 / sed 系は第 1 positional
  (pattern / filter / script) を候補にしない。pattern を option で与える形
  (grep `-e` `--regexp` `-f` `--file`、jq `-f`、awk `-f`、sed `-e` `-f`) が 1 つ
  でもあれば positional は全て path (`grep -f .env x.txt` / `grep TODO .env` の
  deny は維持)
- 長形 option は GNU getopt_long の一意な prefix 省略 (`--reg=`) も解決する
- 書込み redirect の密着形 (`grep foo README.md >.env`) の target も path 候補に
  する (分離形 `> .env` は従来から bare token として拾えていた)
- pattern 枠を持つコマンドでは「値を読む option」を path として登録しないと、
  値が pattern 枠に落ちて候補から消える (0.21.x では bare token として deny
  していた形の退行)。grep `-f` / `--exclude-from`、rg `-f` / `--ignore-file`、
  ag `-p`、ack `--files-from` / `--ackrc`、git grep `-f`、jq `-f` /
  `--slurpfile` / `--rawfile` / `-L`、awk `-f` / `-E` / `-i` / `--include`、
  sed `-f` を登録 (gawk `-i .env 'BEGIN {…}'` と ack `--ackrc` は Codex R2 P1)
- `grep -vn .env.local README.md` の既存テスト期待値は grep の意味論
  (`.env.local` は pattern) に合わせて deny → allow に改めた

### 2. 値が path ではない option の値が path operand として誤読される

`--opt=VALUE` の RHS と `-XVALUE` の `tok[2:]` は意図的に候補へ入れていた
(`file -f .env` / `grep -f.env` を捕まえる設計) が、option の意味を見ないため
`git log -S.env` (pickaxe) / `--grep=.env` / `--author=` / `--format=` /
`grep -rn TODO --exclude='.env'` / `--exclude-dir=.env` / `--include='*.env'` /
`rg TODO -g '*.env'` / `tar --exclude='.env'` / `rsync --exclude='.env'` /
`zip -x '.env'` / `jq --arg k .env` / `diff --ignore-matching-lines=.env` まで
deny になっていた (除外指定は「.env を読ませない」とユーザーが明示している形)。
arity の概念自体が無かったので、分離形 `git log --grep -x.env` は `-x.env` の
`tok[2:]` = 元の文字列に存在しない `.env` で一致していた。

- `_CmdSpec.values` に「値を取る option → 値の種別列」を持つ (`n` = pattern /
  regex / 数値 / 書式 / glob、`p` = patterns file / files-from / password-file /
  出力先)。値省略可の option (`git log --pretty[=<fmt>]` / GNU diff `-U[NUM]` /
  ag `-C [LINES]` / BSD grep `-C[num]`) は密着形のみ値を取る (`=n`) として登録し、
  分離形の次 token を誤って読み飛ばさない (`git log --pretty .env -p` は deny
  維持)
- 対象: grep egrep fgrep / rg / ag / ack / git grep / jq / tar / rsync / zip /
  unzip / diff、git は log show whatchanged rev-list / diff 系 / shortlog /
  commit tag branch merge stash for-each-ref をサブコマンド単位で
- 登録規則: **全形で必ず値を取る option のみ**。GNU / BSD で値の有無が異なる
  もの (BSD sed `-l` / BSD grep `-C`) は BSD (値なし) 側に合わせる。誤登録
  (値を取らない option を値あり、path の値を non-path) だけが保護の穴になり、
  漏れは現状維持 (false positive が残るだけ) なので保守的に少数から始めた。
  実測: git 2.50 / BSD grep 2.6 / bsdtar 3.5 / jq 1.7 / openrsync / zip 3.0 /
  BSD awk・sed
- metadata-only gate (`_reads_file_content` / `_git_ls_files_exposes_object`) は
  生の token 列で判定するため影響なし。`file -f .env` / `wc --files0-from=.env` /
  `tree --fromfile .env` / `git ls-files -s .env` の deny を回帰テストで固定
- GNU tar の `--exclude-ignore[-recursive]=FILE` は各ディレクトリ内の FILE を
  読んで除外 pattern にする (`-X` と同じ「中身を読む」option) ので path として
  登録 (Codex R1 P1。当初は pattern と誤登録していた)

### 3. 裸の `*` が hard deny (shell glob と fnmatch のドット意味論相違)

`_glob_operand_is_dotenv_match` は `fnmatchcase(".env", op)` で判定していたが、
shell の `*` / `?` / bracket 式はファイル名先頭の `.` に一致しない (POSIX 2.13.3、
bash 3.2 / zsh 5 実測: `echo *` `echo ?env` `echo [.]env` `echo *.envrc` は
`.env` / `.envrc` に展開されない)。fnmatch にはこの規則が無いため裸の `*` が
「.env に一致する glob」と誤判定され、`git add *` / `cp * dst/` /
`tar czf out.tgz *` / heredoc 本文の `n = kb * 1024` が全 mode で deny になって
いた。

- basename 側の glob が literal `.` で始まらなければ dotenv stem に一致しない
  (`*` `?env` `*env` `[.]env` `*.envrc` → 他の不確定 glob と同じ ask_or_allow)
- 展開は path 要素ごとなので最後の path 要素だけを stem と比較する。`*/.env` /
  `**/.env` は `sub/.env` に展開されるため deny (0.21.x は operand 全体を fnmatch
  して ask_or_allow = auto で素通りだった)
- `.env*` `.en?` `.e[n]v` `.envrc*` `.*` の deny は不変
- 同じコマンド内で `shopt -s dotglob` / `GLOBIGNORE=<非空>` (bash) /
  `setopt globdots` (zsh) を有効化している形は、`*` が dotfile にも展開される
  (bash 3.2 実測: dotglob で `*` → `.env`、`[.]env` → `.env`) ので 0.21.x までの
  fnmatch の意味論に戻して deny を維持する (`_command_enables_dotglob`、Codex
  R1 P1)。shell option は Bash tool の呼び出しごとに初期化されるため同一
  コマンド内の形だけが対象。検出は保守的 (`shopt -u dotglob` や言及でも一致) で
  deny 寄りにしか倒れない

### 4. `is_sensitive` の parts 一致が非パス文字列を deny に変える

`_shared.matcher.is_sensitive` は basename が nomatch のとき親ディレクトリ名
(`pathlib.parts`) も評価する。Bash operand は path とは限らない文字列 (sed / awk
の式、option の値) を含むため、`normalize` で合成パスになった瞬間
(`sed -n 's/.env/X/p'` → `/cwd/s/.env/X/p`) に parts の `.env` で deny になって
いた。parts 一致の根拠 (symlink race 等の偽装) は思想 1 が射程外とする敵対的
シナリオで、観測される実効果は非パス文字列を deny に変えることだけ。

- `is_sensitive(path, rules, *, parts=True)` に keyword-only 引数を追加。
  `bash_handler._operand_is_sensitive` は `parts=False` で呼ぶ
- Read / Edit / Stop (実在ファイルの実パス) は既定の `parts=True` のまま
- 既定 patterns.txt は全て basename 形なので、本物の機密パスは basename で
  include 決着する (保護低下なし)。副産物として `python -m venv .env` した
  仮想環境配下 (`.env/bin/activate`) の操作が止まらなくなる

### 5. heredoc 本文が segment として解析される

`_split_command_on_operators` が `\n` で分割するだけだったため、heredoc 本文の
各行が「コマンド」として解析されていた。`cat > x.py <<'PY'` の本文
`n = kb * 1024` が `n` コマンドの operand `*` として判定され、reason は
matched_operand: * / first_token: n でユーザーには意味不明だった。
docs/DESIGN.md は以前から「`<<` heredoc, `<<-` | delimiter/body は read 対象外」
と宣言しており、実装を docs に合わせた。

- `_lex` がクォート外の `<<` / `<<-` (`<<<` here-string は除く) の delimiter 語
  (`'EOF'` / `"EOF"` / `\EOF` のクォート込み) を読み、その行の次の plain な改行
  から terminator 行までを新状態 `_ST_HEREDOC` にする (同じ行の複数 heredoc は
  順番に)。`_split_command_on_operators` は heredoc 文字を落とす
- 演算子と delimiter 語自体は plain のまま残るので、その segment は `<` で
  従来どおり hard-stop (ask_or_allow)。同じ行の `&&` / `|` 以降や terminator の
  後ろの行は従来どおり解析する
- terminator が見つからない `<<` は heredoc として扱わない (0.21.x と同じ
  行分割)。`$((1<<2))` を heredoc と誤認して以降を丸ごと本文にすると後続の
  `cat .env` が解析されず auto で素通りするため
- 算術式 (`$((` 算術展開 / `((` 算術コマンド、および legacy の `$[…]`) の中の
  `<<` はシフト演算子として heredoc 検出から外す (Codex R1 / R2 P1)。terminator
  未検出の fallback だけでは、後続に右オペランドと同じ行 (`echo $((1<<2))` の
  後の `2`、`echo $[1<<2]` の後の `2]`) があると間の `cat .env` が本文扱いで
  消えた (bash 3.2 実測: `$[1<<2]` の次行の `cat` は実行される)。`$( (cmd) )`
  のような擬似形は `))` が来ず算術扱いのまま終わるが、その場合は heredoc 検出が
  止まる (= 0.21.x の行分割) だけで allow 側には倒れない。`let x=1<<2` は bash
  自身が heredoc として解釈する (実測) ので heredoc のまま

### 動作変化 (in-process 実測、default / auto)

| コマンド | 0.21.x | 0.22.0 |
|---|---|---|
| `grep .env README.md`, `grep -rn '.env' src/`, `grep -v '.env' out.txt`, `grep -E '.env\|.envrc' notes.md`, `rg '.env' src/`, `rg -n id_rsa .`, `ag '.env' .`, `jq '.env' package.json`, `jq -r '.env.NODE_ENV' cfg.json`, `git grep -n '.env' -- src/` | deny / deny | **allow / allow** |
| `grep -vn .env.local README.md`, `grep -A 3 .env README.md`, `grep -e .env README.md` | deny / deny | **allow / allow** |
| `git log -S.env --oneline`, `git log -G'.env'`, `git log --grep=.env`, `git log --grep .env`, `git log --grep -x.env`, `git log --author=.env`, `git log --committer=.env`, `git log --format=.env`, `git -C repo log -S.env`, `git shortlog -s --author .env`, `git diff -I .env HEAD` | deny / deny | **allow / allow** |
| `grep -rn TODO --exclude='.env'`, `grep -rn TODO --exclude-dir=.env`, `grep -rn TODO --include='*.env'`, `rg TODO -g '*.env'`, `tar --exclude='.env' -czf out.tgz src`, `rsync -a --exclude='.env' src/ dst/`, `zip -r out.zip src -x '.env'`, `jq --arg k .env '.[$k]' cfg.json`, `diff --ignore-matching-lines=.env a b` | deny / deny | **allow / allow** |
| `sed -n 's/.env/X/p' README.md`, `sed -n '/.env/p' README.md`, `sed --expr='s/.env/X/' notes.txt`, `awk '/.env/ {print}' notes.txt`, `cat .env/bin/activate`, `source .env/bin/activate` | deny / deny | **allow / allow** |
| `git add *`, `cp * /tmp/dest/`, `tar czf out.tgz *`, `cat *`, `cat ?env`, `cat [.]env`, `cat *.envrc` | deny / deny | **ask / allow** |
| `cat > x.py <<'PY'` + 本文 `n = kb * 1024` + `PY`、`cat <<'EOF' > notes.txt` + 本文 `cat .env` + `EOF` | deny / deny | **ask / allow** |
| `bash <<EOF` + 本文 `cat .env` + `EOF` (`bash -c '…'` と同じ opaque wrapper) | deny / deny | **ask / allow** |
| `sed -n -e '/.env/p' README.md` | deny / deny | **ask / allow** (default の ask は `_sed_scripts` が option 経由の script のとき `README.md` を script 候補に含め `R` を動的コマンド扱いする既存の別課題) |
| `grep foo README.md >.env` (密着 redirect の書込み先) | allow / allow | **deny / deny** |
| `cat */.env`, `cat **/.env` (`sub/.env` に展開される) | ask / allow | **deny / deny** |
| `grep TODO .env`, `grep -f .env x.txt`, `grep --file=.env foo`, `grep -f.env foo`, `grep -rne TODO .env`, `rg TODO .env`, `jq . .env`, `grep foo README.md > .env` | deny / deny | deny / deny (不変) |
| `git log -p .env`, `git log -L1,10:.env`, `git log --pretty .env -p`, `git log --output=.env`, `git commit -F .env`, `git commit -S .env`, `git diff --cached .env`, `tar -czf out.tgz .env`, `tar -T .env -cf out.tgz`, `rsync -a .env host:dst/`, `zip -r out.zip .env`, `jq --slurpfile x .env . cfg.json`, `diff .env .env.example` | deny / deny | deny / deny (不変) |
| `file -f .env`, `wc --files0-from=.env`, `tree --fromfile .env`, `git ls-files -s .env` (metadata-only gate の 4 形) | deny / deny | deny / deny (不変) |
| `cat .env*`, `cat .en?`, `cat .e[n]v`, `cat .envrc*`, `cat .env`, `cat sub/.env`, `cat .env/bin/id_rsa`, `git show HEAD:.env` | deny / deny | deny / deny (不変) |
| `cat *.json`, `cat *.key`, `cat id_rsa*`, `cat .env.*`, `cat sub/*` | ask / allow | ask / allow (不変) |
| `echo *`, `wc -l *`, `chmod 644 *`, `ls -la *` (metadata-only) | allow / allow | allow / allow (不変) |
| `shopt -s dotglob; cat *`, `setopt globdots; cat *`, `GLOBIGNORE=x; cat *`, `export GLOBIGNORE=.git; cat *.envrc` (同一コマンド内で dotglob 系を有効化) | deny / deny | deny / deny (不変、Codex R1) |
| `echo $((1<<2))` + `cat .env` + `2`、`echo $[1<<2]` + `cat .env` + `2]` (算術シフトの後ろに右オペランドと同じ行) | deny / deny | deny / deny (不変、Codex R1 / R2) |
| `tar --exclude-ignore=.env -cf out.tar src` | deny / deny | deny / deny (不変、Codex R1) |
| `gawk -i .env 'BEGIN {print 1}'`, `awk --include=.env 'BEGIN {print 1}'`, `ack --ackrc .env TODO lib/` | deny / deny | deny / deny (不変、Codex R2) |

### 開示事項 (裏が取れなかったこと / 判断で倒したこと)

- `cat *.envrc` / `cat [.]env` / `cat ?env` は deny → ask / allow に**緩む**。
  実シェルはこれらを `.envrc` / `.env` に展開しないため「dotenv stem に一致する
  glob」という deny 根拠が成り立たない。`*.envrc` が `foo.envrc` (既定 rules の
  対象) に展開される点は `*.key` / `cred*.json` と同じ「既定 rules との交差」
  クラスで、0.8.0 の方針どおり ask_or_allow に揃えた
- `bash <<EOF … cat .env … EOF` は deny → ask / allow に緩む。0.21.x の deny は
  本文の `cat .env` が偶然 segment になっていたもので設計された guard ではなく、
  `bash -c 'cat .env'` (DESIGN.md「autonomous モードでの opaque 緩和」) と同じ
  扱いに揃えた
- rg は手元に無く、option の arity は docs (clap parser、登録した option は全て
  必須値) で判断した。他は実測 (上記)
- ag / ack の option 仕様は `--help` の記述 (ag の `-A/-B/-C [LINES]`、ack の
  `-C [NUM]` が値省略可) で判断し、密着形のみ値を取る側 (deny 寄り) に倒した
- zip の `-x` は複数 pattern を取るが 1 つ目だけ消費する。2 つ目以降は glob なら
  ask_or_allow、literal なら候補に残る (保守側)
- profile (`.bashrc` / `.zshenv`) で `dotglob` / `GLOB_DOTS` / `GLOBIGNORE` が
  常時有効な環境は hook から見えない。その環境では裸の `*` が dotfile に展開
  されるが、本版の判定は同一コマンド内で有効化している形だけを保守側に戻す

#### Codex R1 対応 (P1 x3)

1. `$((1<<2))` の `<<` を heredoc と誤認し、後続に右オペランドと同じ行があると
   `cat .env` が本文扱いで消える → 算術式の中では heredoc を検出しない (上記 5.)
2. `shopt -s dotglob; cat *` / `GLOBIGNORE=x; cat *` で `*` が `.env` に展開される
   のに allow → 同一コマンド内の有効化を検出して 0.21.x の意味論に戻す (上記 3.)
3. tar `--exclude-ignore[-recursive]=FILE` は FILE の中身を読む → path として
   登録 (上記 2.)

#### Codex R2 対応 (P1 x2)

1. gawk `-i FILE` / `--include=FILE` (FILE を awk source として読み込み実行) が
   未登録で、FILE が program 枠に落ちて候補から消えていた (0.21.x は deny) →
   path として登録。同型を横断確認し ack `--ackrc FILE` も登録 (上記 1.)
2. legacy 算術展開 `$[1<<2]` の `<<` を heredoc と誤認 → `$[` 〜 `]` も算術文脈
   として追跡 (上記 5.)

## 0.20.0

**E6 (Edit/Write の意図汲み取りメッセージ拡張)**。`core.safepath.classify` の
結果を `core.messages.edit_deny(kind=...)` に渡し、deny reason の**文面**を
書き込み先の状態で 4 分岐する。

- **判定境界 (deny / allow / ask) の変化: なし。**
- **情報面の変化: あり** (後述の「情報面の変化」節)。
- テスト件数: redact 827 → **862** / check **79** (計 941)。

### 1. 状況別の deny 文面 (4 分岐)

0.19.1 までは `missing` (新規作成) と `regular` (既存上書き) が同一の
`edit_deny(tool_label, basename, new_keys)` に落ち、`symlink` / `special` は
handler がベタ書きした `extra_note` 1 行の違いしか無かった
(`docs/REVIEW_TASKS_2026-05-06.md` の E6)。

| `classify` | `kind` | 追加で出す案内 |
|---|---|---|
| `missing` | `new` | 同じキー名で `.env.example` を作り値を空にする (実値は手動入力かシークレット管理ツール経由)。dotenv かつ追加キーありのときだけ |
| `regular` | `overwrite` | **上書き対象の既存ファイルの Read 同等 minimal info** + `dotenv-cli` の merge で既存値を保つ案内 (非 dotenv は差分適用 (patch) の案内) |
| `symlink` | `symlink` | 実体側が書き換わる旨と、コピーではなく symlink を維持する運用の確認 |
| `special` | `special` | FIFO / socket / device である旨と、通常ファイル指定 / パス誤りの確認 |

`error` は従来どおり `edit_deny` に到達せず `ask_or_deny(edit_pause("io_error"))`
に倒れる。

### 2. 情報面の変化 (判定は不変だが reason の中身は増える)

`overwrite` では **モデルが要求していない既存ファイルの minimal info** が reason
に載る。`redaction.file_render.render_for_bash` の再利用なので粒度は Read
handler / Bash deny と同一 — キー名・型・prefix・length・status タグ・placeholder
ヒントまでで、**実値は載らない**。既存値を保ったまま作業する代替案 (dotenv-cli
merge) を出すには、今そのファイルに何が入っているかが要るため。

副作用として Edit/Write の deny 経路は **対象ファイルを 1 回 open + parse する**
ようになった (0.19.1 までは `lstat` のみ)。`classify` が `regular` を返した
ケースだけで、`open_regular` (`O_NOFOLLOW`) 経由なので FIFO / symlink を掴む
経路は無い。

### 3. reason の byte 予算の扱い

`edit_deny` は minimal info **以外**を先に組んでから残り byte
(`core.output.MAX_REASON_BYTES` = 3KB) を計算し、その範囲に収まる行数だけ
minimal info を載せる (`_fit_data_block`)。

- 入り切らない分は `... (N more lines)` に畳み、`</DATA>` の閉じタグは必ず残す
  (包装が壊れると `escape_data_tag` の外殻破壊防御が意味を失うため)
- したがって **E6 の追加によって末尾の除外案内が truncate されることはない**
- 内容行が 1 行も入らない / 取得に失敗した場合は黙って省略せず
  `minimal info: unavailable (<理由>)` + next action に降りる (0.16.0 の silent
  degradation 対策と同じ方針)
  - ただしこの 2 行の fallback すら予算に入らない極端なケースでは、セクション
    全体を無言で落とす (末尾の除外案内 `suggestion: ... patterns.local.txt ...`
    を残す方を優先するため)。`_edit_existing_info_lines` のこの例外は関数
    docstring に明記されているが本節には無かったため、ここに追記する (内部
    バックログ)
- `suggested_keys` だけで予算を使い切る極端な入力では minimal info を丸ごと
  省略し、残りは E6 以前と同じく `core.output._truncate` が引き取る

### 4. 内部 API の変更

- `core.messages.edit_deny`: **`kind` を必須キーワード引数に追加**
  (`new` / `overwrite` / `symlink` / `special`)。既定値を置くと呼び忘れたときに
  「新規作成しようとしたため block」という**事実と違う説明**を返しうるため、
  実行時に落とす設計にした。あわせて `is_dotenv` / `existing_render` の
  キーワード引数を追加 (どちらも既定値あり)
  - 0.4.2 の `edit_deny(kind=...)` は `<GUARDRAIL_DENY reason="...">` 属性に
    載せる**機械可読 schema** の一部で、後段 hook が存在せず overengineering
    だったため 0.7.0 で撤去した。本引数は**その再導入ではなく**、思想 2
    (block 時は意図を汲んだメッセージを返す) 側の拡張で、値は reason 文字列の
    分岐にのみ使われる
  - `extra_note` は引数として維持 (kind で表現しきれない文脈を呼出側が足すための
    拡張点)。0.20.0 時点で handler からは渡していない — symlink / special の
    ベタ書き `NOTE:` 文字列は `core/messages.py` の kind 別 template に移した
    (「handler から文字列を直接組み立てない」= `docs/MAINTAINING.md`「拡張ポイント」
    の規約に合わせた)
- `core.messages` が `core.output.MAX_REASON_BYTES` を import する
  (`core.output` は `typing` しか import しないため循環しない)
- `handlers.edit_handler._render_existing` を新設 (`render_for_bash` の薄い
  wrapper)。例外を捕捉して空文字を返すので、失敗しても verdict は動かない

### 5. 検証

- 両 suite green (redact 862 / check 79)。`claude plugin validate` warning 0
  (fresh clone / CI 相当。plugin root 直下に gitignore 済みの
  `CLAUDE.local.md` を置いたメンテナのローカル環境で `claude plugin validate`
  を**直接そのディレクトリ指定で**実行すると別途 warning が出るが、この配置は
  cc-marketplaces 全体の規約でありこの plugin 固有の問題ではないため対象外)
- **verdict 不変の機械確認**: tool 2 (Edit/Write) × target 5 (`.env` / `.envrc` /
  `credentials.json` / `.env.example` / `README.md`) × 最終要素 5 状態 (missing /
  regular / symlink / special (FIFO) / stat error) × 親 3 状態 (通常 dir /
  symlink dir / 不在) × content 2 (キーあり / 空) × `permission_mode` 6 =
  **1800 セル**の `permissionDecision` を変更前後で突合し **diff ゼロ**
  (allow 480 / ask 360 / deny 360 / 構成不能 600)
- 予算ロジックを無効化する mutation で予算テスト 3 件が落ちることを確認
  (テストが空振りしていないことの確認)
- **32KB 超の既存ファイル**も回帰テストに含めた。`MAX_INLINE_BYTES` 超では
  `_render_path` が `format_dotenv` + `build_reason` ではなく
  `redact_large_file` (streaming 鍵名スキャン) に切り替わるため、`_fit_data_block`
  の閉じタグ保持 (最終行 `</DATA>` 依存) が **別 renderer でも成立する**ことを
  固定した。あわせて `_DATA_HEADER_LINES` / `_DATA_CLOSING_TAG` を
  `build_reason` の実出力と突合するテストを追加 (ずれると「閉じない `<DATA>`」が
  予算超過時にだけ静かに出るため)

### 6. リリース前の review 対応 (PR #47 Codex)

#### 6-1. `keyonly_scan.scan_stream` の読み取りに **実効的な** byte 上限 (P1)

E6 で Edit/Write の deny 経路が初めてファイルを読むようになったため、32KB 超の
既存ファイルでは `keyonly_scan.scan_stream` に到達する。同関数は `f.readline()`
で読み、`read_bytes < max_bytes` を **行の切れ目でしか見ていなかった**。
`readline()` は改行が来るまで読み続けるので、**改行を含まない巨大レコード 1 本で
公称 1MB の上限を突破する**。

実測 (8MB を 1 行にしたファイル):

| | 読み取り byte | peak allocation |
|---|---|---|
| 修正前 | **8,388,614** (= ファイル全体、公称上限の 8 倍) | 16.1 MB |
| 修正後 | **1,048,576** (= 上限ちょうど) | 0.25 MB |

64MB の 1 行でも読み取りは 1,048,576 byte / peak 0.25MB で、**メモリ使用量が
レコード長に依存しない**。hook は 2 秒 timeout で outer timeout の挙動は
fail-open の可能性がある (`__main__._is_unsupported_platform` の注記) ため、
情報提供のための描画がガードレール自体を落としうる状態だった。

- 固定長 chunk (`_CHUNK_BYTES` = 64KB) で読み、`max_bytes` を 1 byte も超えない
- 行の判定に必要なのは行頭だけ (`_KEY_RE` は `^` 固定) なので、行バッファを
  `_MAX_LINE_PREFIX` = 512 byte で頭打ちにする。超過分は捨てる
- 途中で切れた行の**先頭**も評価する。0.19.1 の `readline()` 版が拾えていた
  「巨大な 1 行の先頭にある鍵名」を、全体を読まずに維持するため
- この関数は Read handler / Bash deny の描画も通るので、**両経路の同種の露出も
  同時に塞がる** (E6 以前から存在した上限逸脱)。判定は変わらない
- 回帰テストは wall-clock ではなく **読み取り byte 数を観測**する形にした
  (時間 assert は flaky になりやすいため)。0.19.1 の実装に差し戻すと新規 7 件が
  落ちることを確認済み

#### 6-2. `overwrite` の代替案を Edit と Write で分ける (P2)

初版は `kind` だけで文面を決めていたため、**Edit にも「ファイル全体の上書きは
現在の値を失います」「差分適用 (patch) を検討してください」**と書いていた。
Edit は既に対象を絞った置換なので事実と違い、助言としても的外れだった。

`kind` (書き込み先の状態) と tool (Edit / Write) は **直交する軸**なので、
`overwrite` の代替案だけを **tool 軸 clause × format 軸 clause の連結**にした
(手書きの文面を組み合わせ数だけ持つと、軸を足したときに漏れるため)。

| tool | dotenv | 出る代替案 |
|---|---|---|
| `Write` | ○ | ファイル全体を置き換えるため現在の値はすべて失われる + dotenv-cli の merge |
| `Write` | × | 同上 + 差分適用 (patch) |
| `Edit` | ○ | 対象を絞った置換なのでファイル全体は失われないが block 固定 + dotenv-cli の merge |
| `Edit` | × | 同上 + 差分適用 (patch) |
| 未確定 (`Edit/Write`) | ○ / × | tool 中立の clause + 各 format の clause |

あわせて `overwrite` の `note:` を「上書き」から **tool 中立の「書き換え」**に変更。
tool 軸を持つのは `overwrite` だけで、`new` / `symlink` / `special` は Edit と
Write で文面が一致することもテストで固定した。

#### 6-3. 再検証

- 両 suite green (redact 862 / check 79 = 941)、`claude plugin validate` warning 0
  (上記「5. 検証」と同じ限定付き — fresh clone / CI 相当)
- **1800 セルの verdict 格子を再取得し、`origin/main` と diff ゼロを再確認**。
  「描画を省略する経路」が verdict に影響しないことも個別テストで固定

## 0.19.1

**docs 整合のみ** (bd_092a232e-snw.7 / snw.8 / snw.10 / snw.20 / snw.25)。コードの
変更は無く、判定境界 (deny / allow / ask) とテスト件数 (redact 827 / check 79) も
0.19.0 から変わらない。2026-08-22 の plugin 精査で見つかった「出荷済みの機能を
Unreleased と表記」「CHANGELOG 未記載の判定境界変更」「存在しない CLAUDE.md への
リンク」「撤去済み仕様を現行として記述」「個人パスの混入」を解消する。

### 1. 出荷済み E5 / `[project:]` の「Unreleased」表記を実バージョンに (snw.7)

- `git tag --contains 3189d907` → `v0.14.0`。E5 (json/toml/yaml の value status)
  は 0.14.0 に同梱済みだったが、CHANGELOG 先頭の `## Unreleased (PR 6)` が E5 を
  未出荷として記述し、README / DESIGN / MATRIX も「Unreleased (PR 6, E5)」と
  表記していた。E5 の記述を `## 0.14.0` の「補遺」に移し、`## Unreleased` は E6 /
  D1 / D2 の未着手分のみに縮約。各 docs の表記を **0.14.0 (E5)** に置換
  (`docs/DESIGN.md` の見出しが変わったため `docs/MATRIX.md` のアンカーも更新)
- 0.15.0 で出荷した `[project:]` セクションを README / PATTERNS /
  `hooks/_shared/patterns.py` の docstring が「Unreleased」と表記していたのを
  **0.15.0** に置換
- README のテスト件数を実測 (redact 827 / check 79) に更新。0.19.0 節の
  「redact 810 件」は PR #41 の review 途中の値で、main への merge 時点 (commit
  77b8cb6) では既に 827 件だった
- `docs/MATRIX.md` 冒頭の「値は 2026-05-18 時点 (0.13.0) の挙動」を 0.19.0 時点に更新
- `hooks/redact-sensitive-reads/tests/fixtures/envelopes/README.md` の
  `LENIENT_MODES` 説明 (「auto / bypassPermissions の 2 値」) を 0.13.0 以降の
  3 値 (plan を含む) に更新
- L2 review 対応: `docs/MATRIX.md` / `test_envelope_shapes.py` にあった
  `tests/fixtures/envelopes/README.md:22` という行番号参照 (同 README の冒頭注記が
  2 行になり対象行が L24 にずれた) を行番号非依存の表現に変更。0.19.0 節の
  「810 件」と 0.14.1 節冒頭の「1.0.0 への E5 取り込み」に当時の値 / 認識である旨の
  注記を追加。`docs/DESIGN.md` の「既知制限 (0.14.0 時点)」見出しを、項目が
  0.18.0 まで更新されている実態に合わせて訂正

### 2. `git ls-files` hard-stop 特例の撤去 (commit 584afd1) を出荷版に記録 (snw.8)

- commit 584afd1 (2026-06-15) は `handle()` 内の git ls-files hard-stop 特例を撤去し、
  `git ls-files --format='%(objectname)' .env` を **deny → ask_or_allow** に降格
  したが、CHANGELOG に記載が無かった。git で確認すると 584afd1 と 6b56a81
  (ハーネス委譲方針の明文化) は 0.14.1 の bump commit (9aaf56f) の祖先であり、
  **出荷版は 0.14.1** (チケットが想定した 0.15.0 ではない)。`## 0.14.1` に
  「判定境界の変化」と「同梱 commit の記録」を追記した
- `docs/DESIGN.md` の撤去特例表で「撤去版 1.0.0」としていた行を 0.14.1 (commit
  584afd1) に訂正。metadata-only 節の「1.0.0 のハーネス委譲方針整理」も同様
- 0.17.0 節と `docs/MATRIX.md` の「0.10.0 以降で初めて判定境界が変わる」を訂正
  (0.14.0 の metadata-only allow、0.14.1 の上記降格が先行していた。なお同じ形は
  0.18.0 の quote-aware 化で特例なしに deny に戻っている)

### 3. 公開の保守者ガイド `docs/MAINTAINING.md` を新設し 6 箇所のリンク切れを解消 (snw.10)

- README / DESIGN (4 箇所) / MATRIX が参照していた `CLAUDE.md` は repo に存在せず
  (gitignore 済みの `CLAUDE.local.md` のみ)、clone したユーザーにはテスト /
  リリース手順 / CLI 再実測 Runbook が届いていなかった。個人パス・私的メモを
  含まない公開用の保守者ガイドを `docs/MAINTAINING.md` として新設 (目的と非目的 /
  ディレクトリ構成 / Bash handler 判定フロー (0.19.0 の実装に合わせて描き直した
  mermaid) / ログ規則 / テスト実行 / validate / 手動スモーク / CLI 再実測 Runbook /
  拡張ポイント / リリース手順 / Step 0-c / 依存関係)
- ファイル名を `CLAUDE.md` にしなかったのは、plugin root の `CLAUDE.md` は plugin
  として配布されても project context にロードされず、CLI 2.1.240 の `claude plugin
  validate` が warning (`CLAUDE.md at the plugin root is not loaded as project
  context. To ship context with your plugin, use a skill instead`) を出すため
  (warning ゼロ運用)。参照元 (README / DESIGN ×4 / MATRIX、および
  `tests/fixtures/envelopes/README.md` / `test_envelope_shapes.py` の docstring /
  `bash_handler.py` のコメント) は `docs/MAINTAINING.md` の実在する見出し
  (「CLI バージョンアップ時の再実測手順 (Runbook)」「ログ規則」「Step 0-c 実測結果」
  「Bash handler 判定フロー」) のアンカーに揃えた。コメント / docstring の参照先
  更新のみで挙動の変更は無い
- `docs/DESIGN.md` の Phase 0 節にあった保守者の手元メモへの `~/` パス参照は
  公開 docs から外し、要点転記済みである旨に置換
- D1 (docs 集約 / REVIEW_TASKS 退避) の本体は本リリースでは行わず、再見積りの
  結果を `docs/REVIEW_TASKS_2026-05-06.md` の 2026-08-23 節に記録した

### 4. `docs/PATTERNS.md` の glob 節を 0.8.0 の仕様に書き直し (snw.20)

- 「Bash の glob false positive 対策」節が 0.3.2 の候補列挙 (`cat *.json` を
  deny) を現行仕様として記述していた。0.8.0 で撤廃済みで実測は ask_or_allow。
  現行仕様 (dotenv stem 一致の glob のみ deny、他の glob は ask_or_allow、
  `!<basename>` 除外は glob operand には効かない) に書き直した
- 「実装詳細」の `_parse_patterns_text` の所在を `core/patterns.py` /
  `checker.py` への論理コピーから、実体の `hooks/_shared/patterns.py` に訂正
- 実在の個人パスは 0.19.0 で既にダミー (`/path/to/project-a`) に置換済み。
  `docs/REVIEW_TASKS_2026-05-06.md` 末尾に残っていた個人環境のメモリパスも除去し、
  `grep -rn '/Users/' README.md docs/` が手順の記述以外にヒットしないことを確認した

### 5. ハーネス委譲方針 (commit 6b56a81) を CHANGELOG / REVIEW_TASKS / README に反映 (snw.25)

- `docs/DESIGN.md` の「ハーネス委譲方針 (defense-in-depth の一層)」節 (2026-06-15
  追加) は CHANGELOG と REVIEW_TASKS の進捗表に未反映だった。`## 0.14.1` に
  1 項目追記、REVIEW_TASKS の「v1.0.0 (PR 6) での追加検討事項」に「完了
  (6b56a81)」として登録、README の関連ドキュメント一覧から同節へリンク

### 6. 保守者ガイド / README / テスト docstring の記述を実態に合わせて訂正 (PR #45 Codex review P2: R1 ×3 + R2 ×2 + R3 ×1 + R4 ×1 + R5 ×3 + R6 ×1 + R7 ×1 + R8 ×1 + R9 ×1)

新設した `docs/MAINTAINING.md` に、repo の実態と食い違う記述が 3 箇所あった。
いずれも「ガイドを信じた保守者が損をする」ものなので**記述のみ**で訂正した
(assert・テストロジックを含め**挙動の変更は一切無い**)。同じ誤りの複製が
1 件目は `README.md` に、2 件目は `test_envelope_shapes.py` の docstring に
残っていたため、それぞれ併せて修正した。

- **テスト実行手順の `cd` 連鎖が壊れていた**: plugin root から 2 ブロックを続けて
  貼ると、1 つ目の裸 `cd` でシェルが `hooks/redact-sensitive-reads` に残り、
  2 つ目の `cd hooks/check-sensitive-files` がその下に解決されて "No such file or
  directory" で失敗する (= check の 79 件が黙って走らない)。両ブロックを
  サブシェル `(cd ... && python3 -m unittest discover tests)` 形式に変更し、
  `find hooks -type d -name tests` を回す一括実行例も追加した。書き直した
  ブロックを逐語コピーで実行し、827 / 79 とも green・実行後も cwd が plugin root
  のままであることを実測確認済み。**`README.md` の「テスト」節も同一の裸 `cd`
  連鎖だった**ので同じ形に揃えた (指摘は MAINTAINING.md 宛だったが、より読まれる
  README に同じ壊れた手順を残さないため)。あわせて「CI も同じコマンドを Python
  3.11+ で実行する」の記述を実際の workflow に合わせて具体化した (CI は Python を
  **3.12 に固定**し、`plugins/*/hooks/*/tests` の親を列挙して同じくサブシェルで
  `cd` し、失敗スイートを集計して job を fail させる)。ガイド側の一括実行例も、
  ループの終了ステータスが最後の suite のものになる取りこぼしを避けるため
  `fail` 集計付きに変更した (ただしこの時点では**集計しただけで終了ステータスに
  伝播していなかった** — 下記 R2 指摘 A で修正)
- **CLI 再実測 Runbook の突合手順が嘘だった**: 「`TestLenientModesSubset` が red に
  なれば CLI が新 mode を追加したサイン」は誤り。同テストが検査するのは
  `LENIENT_MODES - _KNOWN_PERMISSION_MODES` という **リポジトリ内の静的定数どうしの
  包含関係**だけで、採取した envelope を一切参照しない。CLI が新しい
  `permission_mode` を返し始めても suite は green のままでシグナルにならない。
  step 4 を「probe 値を `_KNOWN_PERMISSION_MODES` (現行 6 値) と人手で直接突合する」
  に書き換え、`test_known_modes_contains_six_canonical_entries` は列挙を追加した
  **後**に red になる「更新漏れ検知」であって CLI 変化の検知ではない旨と、
  期待件数の更新手順を明記した。**同一の虚偽記述が
  `tests/test_envelope_shapes.py::TestLenientModesSubset` の docstring
  (「CLI 側が permission_mode の新しい値を追加したとき…気付けるようにする」) にも
  残っていた**ため、実際の検出範囲 (repo 内の自己矛盾 2 種) と、CLI 変化を知るには
  MAINTAINING.md の probe Runbook に従う必要がある旨に書き換え、docs 側と相互参照
  させた。docstring のみの変更で assert・テストロジックは不変
  (docstring を除去した AST が変更前と完全一致することを機械的に確認済み)
- **テストの HOME 隔離の保証が嘘だった**: 「`HOME` / `XDG_CONFIG_HOME` は tmpdir に
  差し替えて実ホームを汚染しない」は事実と異なる。共有の `tests/_testutil.py` は
  `sys.path` を操作するだけで env を触らず、隔離は個々のテストクラスが
  `mock.patch.dict(os.environ, ...)` で適用しているにすぎない。さらに
  `patterns.local.txt` / stop-ack state が `Path.home()` を**関数内**で解決するのに
  対し `core/logging.py::LOG_PATH` は **import 時**に確定するため、env を差し替えても
  ログの向き先は変わらない (tmpdir に逃がしているのは
  `mock.patch.object(L, "LOG_PATH", ...)` を使う `test_logging.py` のみ)。実態に
  即した記述へ置換し、「ログ規則」節の既知課題と整合させた。**隔離の実装自体は
  本リリースでは未対応** (docs のみの整合。実装は follow-up)

Codex round 2 で、上記 1 件目の修正自体に残っていた穴と、Runbook の発火条件に
ついて新たに 2 件の指摘を受けた。どちらも「手順書を書いてあるとおりに使うと
壊れる」同じクラスなので併せて修正した:

- **[R2-A] 一括実行ブロックが失敗時も exit 0 を返していた**: 締めの
  `[ "$fail" -eq 0 ] && echo … || echo …` は `echo` が成功するため、ブロック全体の
  終了ステータスが常に 0 になっていた。宣言していた失敗集計が終了ステータスに
  伝播せず、リリースチェックリストや CI にこの形をコピーすると **red なテストを
  success として扱いうる**。ブロック全体を `( … )` で囲み、サマリ出力の後に
  `exit "$fail"` する形に変更。サブシェルで囲うのは、**対話シェルに逐語コピー
  しても `exit` がシェルごと落とさない**一方、スクリプト埋め込み時はサブシェルの
  終了ステータスがそのままブロックの結果になり `set -e` にも乗るため。
  実測: 全 green で `0` / 意図的に 1 suite を失敗させた状態で `1`、どちらも
  親シェルは生存。修正前の形は同じ失敗状態で `SOME SUITE FAILED` を表示しながら
  `0` を返すことも対照実験で確認した
- **[R2-B] 再 probe の発火条件が major upgrade 限定で穴があった**: 指摘 2 で
  「テストは CLI 変化を検出しない」と確定した以上、この Runbook が唯一の検出手段に
  なる。にもかかわらず発火条件が major 限定だと、同一バージョンライン内の mode 追加を
  次の major まで無期限に取りこぼす。実例として `auto` は **2.1.83** (2.1 系の patch)
  で追加されており、「依存関係」節に記録がある。発火条件を「**CLI upgrade のたび
  (major / minor / patch を問わない)**」+「リリースノートが permission mode に
  言及したとき」に書き換え、「この Runbook が唯一の検出手段であり、テストが green で
  あることは CLI が変わっていないことの証拠にならない」ことを明記した

Codex round 3 で、その「唯一の検出手段」が**原理的に機能していない**ことが判明した。
文面ではなく手順の構造を修正した:

- **[R3] probe 手順が循環していて新 mode を発見できなかった**: 旧 step 3 は
  「`default` / `auto` / `plan` / `acceptEdits` / `dontAsk` / `bypassPermissions`
  のそれぞれで `date` を実行する」と**既知 6 値をハードコード**していた。採取される
  envelope は必ず `_KNOWN_PERMISSION_MODES` から選んだ値の結果になるため、
  step 4 の「列挙に無い値が出ていたら」という分岐は**到達不能**で、CLI が mode を
  追加してもリポジトリは stale のままだった。R2 で「唯一の検出手段」と位置づけた
  直後に、その手段が検出能力を持たないことが露呈した形。

  手順の構造を変更した: **step 1 として「CLI が受け付ける mode を列挙する」
  (`claude --help` の `--permission-mode` choices を読む) を新設**し、step 4
  (旧 3) を「step 1 で列挙した mode を 1 つ残らず probe する」に書き換えて固定列挙を
  撤去、step 5 (旧 4) の突合を**双方向**にした。差分の向きで対応を分ける —
  「CLI 列挙にあって定数に無い」= 追加なので登録手順へ、「定数にあって CLI 列挙に
  無い」= launch choice でないだけの可能性があるため **単純削除せず** envelope 実値を
  確認する (`default` がこれに該当)。

  **この修正により実際のドリフトが即座に露見した**: CLI **2.1.241** の
  `--permission-mode` は **`manual`** を受け付けるが `_KNOWN_PERMISSION_MODES` に
  無い (逆に `default` は choices に無いが envelope には出る)。旧手順ではこれを
  発見できなかった。経緯を「Worked example: `manual` の取りこぼし」として docs に
  記載し、Phase 0 実測ログにも 2026-08-24 / 2.1.241 の行を追加。
  `tests/fixtures/envelopes/README.md` にも既知ドリフトとして明記した。
  **`manual` は 0.19.1 では未追随** — 本リリースは docs 整合のみで
  `_KNOWN_PERMISSION_MODES` / `LENIENT_MODES` は変更していない。登録と lenient 収録の
  可否は envelope 実値の probe が要る (収録は判定境界の変更) ため
  **`bd_092a232e-snw.28`** で対応する

Codex round 4 で、**この 0.19.1 自身が直した snw.7 を、リリース手順が構造的に
再生産する**ことが判明した:

- **[R4] リリース手順に CHANGELOG の cut step が無かった**: 旧手順は step 2 で
  `## Unreleased` 直下に節を追加した後、検証 (旧 3・4) と commit (旧 5) に直行し、
  **その節を出荷 version の見出しへ確定させる step も、`## Unreleased` に残った
  項目を突合する step も無かった**。「出荷したら実バージョンに置換する」という
  受け身の注記が旧 step 3 の grep 説明に紛れているだけで、merge 前に実行すべき
  アクションが手順上どこにも無い。snw.7 (出荷済みの E5 が `## Unreleased (PR 6)`
  表記のまま残っていた) はまさにこの欠落で起きたので、放置すれば次のリリースで
  同じチケットが再発する。

  **step 3 として明示的な cut step を新設**した (旧 3〜5 は 4〜6 に繰り下げ)。
  中身は「step 2 の節を step 1 で bump した version と同じ `## X.Y.Z` にする」
  + **「`## Unreleased` を読み直し、今回出荷した項目をすべて `## X.Y.Z` へ移す」**。
  後者が再発防止の本体で、機械判定できないため目視と明記した。あわせて
  「bump したのに節を作っていない」だけを捕まえる機械チェック
  (`plugin.json` の version と `^## <version>$` の突合) を併記し、**これは
  「出荷済み項目が Unreleased に残っている」ケースを検出しない**ことも明記した
  (snw.7 のときも `## 0.14.0` 節自体は存在していた)。

  grep との順序整合: 旧 step 3 (現 4) の
  `grep -rn Unreleased README.md docs/ hooks/` は **`CHANGELOG.md` を対象に
  含めない** (次サイクル用の `## Unreleased` が常設されるため、含めると恒久的に
  ヒットして決して満たせない条件になる)。よって cut の前後どちらで実行しても
  期待値は同じ = 「本節の記述以外ヒットなし」であることを docs に明記した。
  受け身の注記は cut step へのポインタに置き換え、記述が 2 箇所に散らないようにした

Codex round 5 で 3 件。うち 1 件は **R4 で新設したブロックに、R2 で直したのと同じ
欠陥を持ち込んでいた**もの (R4 の sweep は「その時点で存在していた内容」だけを
監査し、同じ commit で自分が書き足した内容が対象から漏れていた):

- **[R5-1] docstring が `LENIENT_MODES` 追加を必須手順として書いていた (セキュリティ)**:
  R1 で書き換えた `TestLenientModesSubset` の docstring が「red になったら次を同時に
  更新する」の項目 1 に `LENIENT_MODES` と `_KNOWN_PERMISSION_MODES` を並べており、
  **条件付きであることが落ちていた**。`LENIENT_MODES` への収録は Bash の
  `ask_or_allow` を「対話でユーザーに確認」から allow に変える = 判定境界の変更
  なので、文字どおり実行すると **autonomous でない mode に対して Bash の保護を
  弱めうる**。Runbook step 5 の 3 番目は正しく「autonomous として扱ってよいなら」と
  条件付きだったので、docstring 側が不整合だった。**必須更新を
  `_KNOWN_PERMISSION_MODES` + 件数 assert / テスト名 + docs 列挙に限定**し、
  `LENIENT_MODES` は「autonomous 実行モードだと判断できた場合に限る」「判定境界の
  変更にあたる」条件付き判断として別枠に分離、Runbook step 5 と表現を揃えた。
  docstring のみの変更で `LENIENT_MODES` / `_KNOWN_PERMISSION_MODES` の値は不変
  (docstring 除去後の AST が変更前と完全一致することを確認済み)
- **[R5-2] probe の envelope 採取が前回実行分と混ざる**: 旧 step 4 は
  `/tmp/envelope-bash-*.json` という**共有 glob** で実測値を集めていた。R3 で
  step 5 に「定数にあって CLI 列挙に無い mode が envelope 実測値に出るなら維持」と
  いう判断を入れたため、`/tmp` が残っていると**現行 CLI が既に廃止した mode が
  実測値集合に残り、それを「維持すべき根拠」として誤読する**構造になっていた。
  probe スクリプトに `--out` (required) を追加して **CLI バージョン付きディレクトリ**
  へ採取し、step 4 冒頭で `rm -rf "$OUT" && mkdir -p "$OUT"` してから始める形に変更。
  `--out` を必須にしたのは、指定漏れ時に黙って共有 `/tmp` へ書かず probe が起動時に
  落ちて気付けるようにするため
- **[R5-3] cut チェックが失敗時も exit 0 を返していた (R2 と同じ欠陥の再発)**:
  R4 で新設した機械チェックが `grep -q … && echo "OK…" || echo "NG…"` の形で、
  `echo` が成功するため常に status 0 を返していた。自動化に組み込むと、この step が
  検出するはずの cut 漏れをそのまま受理する。「テスト実行」節と**同じ流儀**
  (サブシェル + サマリ出力後の `exit`) に統一し、同一文書内で 2 つの流儀が併存
  しないようにした

Codex round 6 で、R5-1 で直した指示が**別ファイルにも複製されていた**ことが判明。
「複製された虚偽記述」の 3 回目 (R1 の README の `cd` 連鎖、R3 の fixtures README、
今回) なので、1 箇所ずつ直すのをやめ、**先に repo 全体を網羅探索してから一括で
揃える**方針に切り替えた:

- **[R6] mode 追加手順の「両方を同時に更新」指示が 2 ファイルに残っていた**:
  `tests/fixtures/envelopes/README.md` が「CLI が新 mode を追加したら
  `_KNOWN_PERMISSION_MODES` と `LENIENT_MODES` の**両方を同時に更新すること**」と
  書いていた。R5-1 と同じ欠陥で、**autonomous と分類できていない mode まで
  lenient に収録させ Bash の保護を弱めうる**。しかも同ファイルには R3 で追加した
  `manual` ドリフト注記があるため、「今すぐ実行できてしまう」状態だった
  (`manual` の envelope 挙動は未 probe)。

  網羅探索 (`LENIENT_MODES` / `_KNOWN_PERMISSION_MODES` 言及の全ファイル +
  「同時に更新」「両方を更新」等の言い回し) の結果、**同種の指示は
  `docs/MATRIX.md` にもあった** (「CLI 側が新しい mode を追加したら同時に更新する
  こと」)。**2 箇所を同じ方針に揃えた** — 必須は既知 mode 側、`LENIENT_MODES` は
  「autonomous 実行モードだと分類が済んだ場合に限る」条件付き判断で判定境界の変更。

  あわせて、参照先である Runbook step 5 が**フラットな 1〜6 の並列**で必須と
  条件付きの区別が最も曖昧だった (正典が複製より不明確) ため、
  **「必須」/「条件付き — 判定境界の変更を伴うので既定では実施しない」の 2 見出しに
  再構成**した。また `docs/DESIGN.md` の LENIENT_MODES 方針表と `docs/MATRIX.md` の
  mode 記述は **lenient 収録の有無に関わらず必須**である (収録しないなら `ask` 側と
  して記載する) ことを明示し、docstring 側の分類もこれに合わせた。
  `LENIENT_MODES` / `_KNOWN_PERMISSION_MODES` の値は不変で、`manual` は現状
  `LENIENT_MODES` に無いため `ask_or_allow` は **ask に倒れる (安全側)**

Codex round 7 で、R5-2 (過去実行分が混ざる) と**対になる**採取事故が判明した:

- **[R7] probe の採取ファイル名が秒解像度で衝突していた**: 掲載していた probe
  スクリプトは `envelope-<tool>-<ts>.json` (`strftime` の秒解像度) で採取先を決めて
  いたため、**同一秒内に 2 回 hook が呼ばれると後の envelope が前を黙って上書き**する。
  mode を素早く切り替えた場合や step 4 を自動化した場合に起きる。R5-2 が「余計なものが
  混ざる」事故なら、こちらは**あるべきものが消える**事故で、欠落した mode は step 5 の
  突合で「定数にあるが観測されなかった」側に落ちるため誤判断に直結する。

  ファイル名を **`envelope-<tool>-<mode>-<time_ns>.json`** に変更した。`time_ns()` で
  同一秒内の衝突を防ぎ、`<mode>` を入れることでどのファイルがどの mode の envelope かを
  ファイル名だけで判別できるようにした。`mode` は envelope 由来の外部入力なので、
  パス区切り等が混ざらないよう文字種を絞ってから使う。あわせて
  `tests/fixtures/envelopes/README.md` の採取方針にあった旧命名 (`/tmp/envelope-<tool>.json`)
  も新命名に揃え、正典が `docs/MAINTAINING.md` の Runbook step 2〜4 であることを明記した。

  実測 (docs 掲載のコードブロックを機械抽出して実行): 同一秒内に同一 mode で 5 連打 →
  **5 ファイル全て残存**。対照として旧版 (秒解像度) で同じ 5 連打を行うと **2 ファイル**
  しか残らず 3 件が黙って消えることを再現確認した。6 mode を連続 probe した場合も
  step 4 の集計 grep が **6 mode すべてを拾う**こと、0 件時は従来どおり
  `No such file or directory` で可視エラーになり silent empty にならないこと
  (R5 で確認した性質の維持)、`permission_mode` にパス区切りを混ぜても採取先ディレクトリの
  外に出ないこと、壊れた JSON でも落ちないことを確認した

Codex round 8 で、R5 / R6 で付けた条件が**空文になっていた**ことが判明した:

- **[R8] 分類を要求しているのに、分類する手段が runbook に無かった**: R5-1 / R6 で
  「`LENIENT_MODES` 収録は autonomous だと**分類できた場合のみ**」と条件を付けたが、
  **その分類を行う手順が runbook に存在しなかった**。step 2〜4 は `date` を実行しながら
  envelope を保存するだけで、mode 文字列は分かっても「CLI がその mode でユーザーに確認を
  出すか」は観測していない。したがって当時書いていた「envelope 実値で挙動を確認してから
  決める」は収録判断の根拠を何も与えておらず、保守者が推測で収録して**判断の付かない
  Bash を無条件 allow に変えてしまいうる**状態だった。

  **step 7 として behavioral probe の手順を新設**し (旧 step 5 の条件付き項目は
  **step 8** に分離)、鎖を「mode 発見 (1) → envelope 採取 (2〜4) → 必須更新 (5) →
  debug 復旧 (6) → **分類 (7)** → 収録判断 (8)」として端から端まで繋いだ。step 7 は
  hook が `ask` を返す状況を作り (`cat *.key` / `echo $HOME` など `ask_or_allow` に
  倒れることが MATRIX / `_HARD_STOP_CHARS` で確認できるコマンド)、**ユーザー承認を
  求めるか / 承認なしに進むか**を観測して 4 分類に当てはめる。既定は「収録しない」で、
  分類が確定しない限り動かさない。step 6 を step 7 の前提として明示した
  (capture 用 probe が刺さったままだと plugin の判定が走らないため)。

  **step 7 は未実施** (nested claude の起動を伴うため、「Step 0-c 実測結果」節と同じ
  扱い)。手順として成立するか自体も実機未確認で、`--permission-mode <新 mode>` で
  hook が発火するとは限らない点 (`plan` に前例あり) 等を「未確定」として明記した。
  あわせて `docstring` / `tests/fixtures/envelopes/README.md` / `docs/MATRIX.md` に
  複製されていた「envelope 実値で挙動を確認」という**根拠を与えない文言も
  step 7 / step 8 への参照に是正**した (残存 0 件)

Codex round 9 で、**この PR で追記したリリース履歴自体が判定境界を誤って記録して
いた**ことが判明した (記述の誤りであり、実装は正しい):

- **[R9] `git ls-files` の判定境界の記述が誤っていた**: 0.19.1 で `## 0.14.1` に
  追記した「pathspec 無し形や `-s` / `--stage` 形は通常経路で従来どおり deny」は誤り。
  **実測**したところ、`-s` / `--stage` / `--format` は metadata-only から外れて
  **operand scan に回るだけ**で、deny になるのは operand に機密 path 候補がある形
  だけだった (`git ls-files -s .env` = deny / `git ls-files`・
  `git ls-files -s`・`git ls-files -s README.md` = allow)。
  `--format` はクォートで分かれ、`--format='%(objectname)' .env` は 0.18.0 の
  quote-aware 化で deny、クォート無し / ダブルクォート形は hard-stop 経由で
  ask_or_allow。

  **同じ誤りの複製を横断 grep で探し、4 箇所を実測に合わせた**: `CHANGELOG.md`
  (`## 0.14.1`)、`docs/DESIGN.md` の撤去特例表 (**DESIGN 自身の metadata-only 節と
  矛盾していた** — 節の側が正しい)、`docs/MATRIX.md` の解説文、`README.md` の
  allowlist 解説。`docs/MATRIX.md` の判定表 (`git ls-files .env` = allow /
  `-s .env`・`--stage .env`・`--format='%(objectname)' .env`・`-sz .env` = deny) は
  実測と一致しており訂正不要だった。**実装 (`_is_metadata_only` / operand scan /
  deny 判定) は一切変更していない。**

### リリース手順への追加

`docs/MAINTAINING.md` の「リリース手順」に CHANGELOG cut step (上記 R4) と
docs 整合チェックを追加した:

- **CHANGELOG の cut** (step 3): 節見出しを bump 後の version に確定させ、
  `## Unreleased` に残った出荷済み項目を移す。snw.7 の再発防止の本体
- `grep -rn Unreleased README.md docs/ hooks/ --exclude='REVIEW_TASKS_*.md'` が
  手順の記述以外にヒットしないこと (README / docs / hooks が機能を「Unreleased」と
  書いていないことの確認。CHANGELOG は対象外で step 3 が扱う。REVIEW_TASKS は
  日付付き作業ログなので当時の表記を残す)
- `grep -rn '/Users/' README.md docs/` が手順の記述以外にヒットしないこと
  (個人パス混入の検知)
- 見出しを変えたら参照元のアンカーを同時に更新する

### テスト

- redact **827 件** / check **79 件**、全 green (挙動の変更なし、件数不変。
  唯一の `.py` 差分は `test_envelope_shapes.py` の docstring で、除去した AST は
  変更前と完全一致)。
  `claude plugin validate` passed (warning 0)

## 0.19.0

**Stop hook の session 単位 once-only 化 + 両 hook が推奨する次善策コマンドの allow
+ 除外 hint の `[project:]` 誘導** (bd_092a232e-snw.2 / snw.3 / snw.23)。2026-08-22
の plugin 精査で「離脱率低減」に分類された 3 件をまとめて取り込む。判定境界は
**緩む方向のみ** 変わる (allow の追加)。deny 固定の境界 (機密 operand 確定 ×
内容出力 / 破壊) と ask_or_allow の auto 緩和は不変。

### 1. Stop hook が tracked 機密一致を毎ターン再 block し承認を記憶できない (snw.2)

`hooks/check-sensitive-files/__main__.py` は `stop_hook_active` しか見ず、
session / 承認状態を一切持たなかった。block reason は AskUserQuestion で
「意図的に管理対象とする」を選ばせるが、選んでも次ターンの Stop で同じ file set が
再 block される (永続化経路なし)。Next.js 慣例の `.env` commit / committed CA
証明書 `*.pem` / direnv の `.envrc` など「tracked が正」な repo では毎ターン block
が確定し、0.14.0 離脱と同型の体験になっていた。

- **`hooks/check-sensitive-files/stop_ack.py`** (新規): session 単位の報告済み
  (status, path) 集合を `~/.claude/sensitive-files-guardrail/stop-ack/<session_id>`
  に記録する。`patterns.local.txt` と同じ `Path.home()` 基準 (plugin cache 更新で
  消えない、テストは `HOME` 差し替えで隔離)。内容は 1 行 1
  `sha256("<status>\t<絶対パス>")` で平文 path は残さない (鍵は
  `realpath(<repo root>)/<prefix><path>` — root のみ物理パスに正規化し entry は
  lexical。別 repo の同じ相対 path を報告済みと誤認せず、サブディレクトリや
  submodule への `cd` で同じ物理ファイルが別 digest にならず、別 repo の symlink
  が同じ共有ファイルを指しても別 digest のまま — Codex R2 P2-2 / R4 P2-1 / R5
  P2-1、後述)。`session_id` は
  `^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$` のみ受理。読取 / 書込失敗は「状態なし」=
  従来通り block。TTL 7 日で best-effort GC
- **`__main__.py`**: 現在の digest 集合が報告済み集合の **部分集合** なら exit 0。
  新しいファイルが増えた / untracked → tracked に変わったときだけ再 block し、
  `報告済み ∪ 現在` を保存 (hash 1 本ではなく集合を持つのは「1 件対応して残りが
  減った」ときに再 block しないため)。`session_id` 欠落 / 不正時は従来通り毎回
  block。`stop_hook_active` ゲートは従来通り最初に効く
- block reason に恒久除外レシピ (`[project:$CLAUDE_PROJECT_DIR]` + `!<basename>`
  行、下記 3.) と「このセッションでは同じ集合を再 block しない」注記を追加。
  tracked の対応文に「index から外すだけで実ファイルは残る」を補足。絶対パスは
  出さない

### 2. 自身が推奨する `git rm --cached` / `chmod` / `touch` を deny する自己矛盾 (snw.3)

in-process 実測 (default / auto 共通): `git rm --cached .env` → deny、reason は
history カテゴリの「commit / 差分を閲覧しようとした」(意図誤り)。一方 Stop hook と
`core/messages.py::_bash_deny_history` はまさにこのコマンドを対応手順として提示
しており、LLM が指示どおり実行すると block される。`chmod 600 .env` / `touch .env`
も generic deny で「値が LLM コンテキストに露出する可能性」と事実に反する理由を
返していた (両者とも内容を出力しない)。

- **`handlers/bash/constants.py`**: `_METADATA_ONLY_FIRST_TOKENS` に `chmod` /
  `chown` / `chgrp` / `touch` を追加 (内容を読む option が存在しない。
  `--reference=RFILE` / `touch -r RFILE` は mode / owner / timestamp のみ)。
  `_GIT_RM_INDEX_ONLY_FLAG = "--cached"` / `_GIT_RM_KNOWN_LONG_OPTS` /
  `_GIT_RM_SAFE_SHORT_FLAGS` を新設
- **`handlers/bash_handler.py`**: `_is_metadata_only` の git 分岐に `rm` を条件付きで
  追加 (`_git_rm_is_index_only`)。`--cached` が `--` より前に完全一致し、既知の
  安全な option (`--force` / `--dry-run` / `--quiet` / `--ignore-unmatch` /
  `--sparse`、短縮 `-f -n -r -q` と束ね) 以外が無ければ metadata-only (index から
  の除去のみ、出力は `rm '<path>'` の path 文字列、実ファイルは残る)。未知・省略形
  の `--xxx` (`--no-cached` / `--no-cach` / `--pathspec-from-file[=..]` /
  `--pathspec-from-fil` / `--pathspec-file-nul`) や未知の短縮 flag が 1 つでもあれば
  fail-closed で通常経路 → 機密 operand なら deny (Codex review P1、後述)
- **`core/messages.py`**: `_bash_deny_history` を subcommand 別に分割。閲覧系
  (`show` / `diff` / `log` / `cat-file` 等) は従来文面、操作系
  (`_GIT_OPERATE_SUBCOMMANDS` = `add` / `rm` / `mv` / `restore` / `checkout` /
  `reset` / `stash` / `clean` / `update-index` / `apply` / `commit`) は「index /
  作業ツリーへの操作」note + subcommand 別の代替案 (`rm` は allow される
  `--cached` 形を案内し、deny された理由は断定しない — global option 前置 /
  `--pathspec-from-file` / `--cached` 無しのいずれでも文面が破綻しない)。
  subcommand は `command` 全体から `_git_subcommand_of` で推定 (複合コマンドは
  operand を含む `git` window を優先、`-C` / `-c` / `--git-dir` 等の global
  option は読み飛ばし)。`bash_deny` の signature は変えない (`read_partial` の
  `-n N` 抽出と同じトレードオフ)

#### 動作変化 (in-process 実測、default / auto)

| コマンド | 0.18.0 | 0.19.0 |
|---|---|---|
| `git rm --cached .env` | deny / deny | **allow / allow** |
| `git rm --cached -- .env`, `git rm -r --cached dir/.env`, `git rm --cached -f .env` | deny / deny | **allow / allow** |
| `git rm --cached .env && git commit -m untrack` | deny / deny | **allow / allow** |
| `chmod 600 .env`, `chmod --reference=.env other`, `chown user .env`, `chgrp staff .env` | deny / deny | **allow / allow** |
| `touch .env`, `touch -r .env other`, `touch -t 202601010000 .env` | deny / deny | **allow / allow** |
| `git rm .env`, `git rm -f .env` (作業ツリー削除) | deny / deny | deny / deny (不変) |
| `git rm .env -- --cached` (`--` 以降は pathspec) | deny / deny | deny / deny (不変) |
| `git rm --cached --pathspec-from-file=.env` (中身を pathspec として読み echo) | deny / deny | deny / deny (不変) |
| `git rm --cached --no-cach .env`, `git rm --cached --pathspec-from-fil .env`, `git rm --cache .env` (未知 / 省略形の option は fail-closed) | deny / deny | deny / deny (不変) |
| `git -C /repo rm --cached .env` (global option 前置は保守的に対象外) | deny / deny | deny / deny (不変) |
| `chmod 600 x > .env`, `touch x > .env` (書込み形は residual metachar が先) | ask / allow | ask / allow (不変) |
| `git show HEAD:.env`, `git diff .env`, `git add .env` | deny / deny | deny / deny (不変。`add` は reason が「操作」文面に) |

option-leak として検討した候補: `git rm --cached -r` は index 除去の範囲が広がる
だけで内容出力も実ファイル削除も無い (allow)。`touch -r` / `chmod --reference` は
timestamp / mode を読むだけ (allow)。`--pathspec-from-file` のみ内容露出経路
として除外 (deny)。

### 3. 除外 hint が global `!<basename>` のみ案内し `[project:]` を勧めない (snw.23)

`core/messages.py::_exclude_hint` は全 deny reason で patterns.local.txt に
`!<basename>` を追記する案内のみだった。0.15.0 が「あるプロジェクトで承認した除外が
他プロジェクトにも無条件適用される」事故を防ぐために `[project:]` セクションを
導入したのに、LLM / ユーザーが最初に目にする hint がその存在を示さず、既定で
global 汚染側に誘導していた。

- **`hooks/_shared/patterns.py`**: 表示用定数 `LOCAL_PATTERNS_DISPLAY_PATH` /
  `PROJECT_SECTION_HEADER_HINT` (`[project:$CLAUDE_PROJECT_DIR]`) /
  `PROJECT_SECTION_PLACEHOLDER_NOTE` と `exclude_recipe_lines(basenames)` を追加。
  両 hook が同じレシピを提示する (patterns.local.txt 形式の所有者に置く)
- **`core/messages.py::_exclude_hint`**: 「`[project:$CLAUDE_PROJECT_DIR]`
  セクション配下に `!<basename>` を追加 ($CLAUDE_PROJECT_DIR は実際の絶対パスに
  置き換える。全プロジェクト共通にしたい場合のみヘッダー無しの行)」に変更。
  絶対パスを reason に出さない方針を保つため変数名で案内する。hint は約 220 byte
  → 約 515 byte に伸びるが 3KB 上限は `core/output.py::_truncate` が保証
  (大きい dotenv で末尾の suggestion 行が切れる問題は別件 snw.5 の予算付き
  レンダリングで扱う)
- Stop hook の block reason にも同じレシピを載せる (上記 1.)

### review 対応 — L2 敵対的レビュー (option-leak / stop-ack / byte 上限)

PR 前に fresh context の L2 に diff を敵対的レビューさせた (in-process probe 約 65
形 + 実 git 10 形 + Stop hook 8 シナリオ + mutation 5 種)。P1 なし。指摘と対応:

- **P2 `git rm --cached --no-cached .env` が allow** — parse-options の否定形は
  後勝ちで index-only が取り消され作業ツリーも削除される (実 git 2.50 で確認)。
  うっかり書く形ではないが 1 行で塞げるため `_git_rm_is_index_only` を出現順で
  評価し `--no-cached` で deny に戻した (当初)。→ Codex review R1 で「省略形
  `--no-cach` がすり抜ける」と指摘され、下記の fail-closed 規則に一般化
  (`--no-cached` はその順序に関わらず未知 option として deny)
- **P2 `[project:$CLAUDE_PROJECT_DIR]` 誘導が silent no-op になりうる** — Bash
  tool の環境では `CLAUDE_PROJECT_DIR` が未設定で、unquoted echo だと
  `[project:]` に展開され、quoted heredoc / Write だと literal に残る。どちらも
  「どのプロジェクトにも一致しない」として黙って捨てられ、除外が効かず block が
  続く (本 batch の目的に逆行)。対応: (a) `_shared.patterns._parse_local_patterns_text`
  に `header_warn_callback` を追加し、空ヘッダー / 未展開の変数参照ヘッダー
  (Codex R2 で構文を限定、後述) を固定トークン
  (`project_header_empty` / `project_header_unexpanded_placeholder`) で種別ごとに
  1 回警告する (read 側は `local_patterns_header_invalid` として logfile + stderr、
  Stop 側は stderr)。判定は変えない (そのセクションは非 active のまま)。(b) 案内
  文を「$CLAUDE_PROJECT_DIR は展開されないので、プロジェクト root の絶対パスを
  literal に書く (例: [project:/abs/path/to/repo])」に変更
- **P3 GC が TTL 超過の全 regular file を消す** — 内容が digest 行だけ
  (`_looks_like_state_file`、64KB 以下) のファイルのみ削除するよう限定。同じ dir
  に置かれた他のファイルは触らない
- **P3 `_git_subcommand_of` が `--opt=val` 由来の operand で最初の `git` に
  fallback** — window 一致に `tok.endswith("=" + operand)` を追加 (文面のみ、
  deny 判定は不変)
- **P3 state 読書き失敗が無音** — `load_acked` / `save_acked` に `warn` callback
  を追加し、Stop hook が `stop_ack_unavailable: load:<Exc>` / `save:<Exc>` を
  stderr に 1 行出す (不在 = 通常の初回は出さない)
- **P3 hint のサイズ表記** — 0.18.0 の hint は実測 223 byte (当初の「約 170」は
  誤り)。read_full で raw reason が 3KB を超える閾値は 20 文字 key で約 41 → 37
  key に前倒し (先に切れるのは末尾の hint 行で minimal info は残る)。search /
  read_partial は dotenv サイズ非依存で影響なし
- **P3 GC の TTL 表記** — state の mtime は block 時のみ更新されるため「最後の
  block から 7 日」が正確 (README / DESIGN を修正)

### review 対応 (2) — Codex R1 P1: long option の省略形を fail-closed で扱う

git は long option の **一意な接頭辞** を受理する (`git rm -h` の
`--[no-]cached`)。`git rm --cached --no-cach .env` は index と作業ツリーの両方から
削除するが、exact-token の `--no-cached` 判定は `--no-cach` を見落として
index-only と判定し、metadata-only 経路で機密 operand を scan せず allow していた。
`--pathspec-from-file` の省略形 (`--pathspec-from-fil`) も内容読取チェックを
すり抜けていた。

危険な option を列挙する deny-list は省略形に対して原理的に不完全なので、逆に
**既知の安全な option (`_GIT_RM_KNOWN_LONG_OPTS` = `--force` / `--dry-run` /
`--quiet` / `--ignore-unmatch` / `--sparse` の完全一致、`_GIT_RM_SAFE_SHORT_FLAGS`
= `-f -n -r -q` の束ね) 以外が 1 つでもあれば index-only と見なさない**
fail-closed 規則にした (省略形の展開は自前実装しない)。`--cached` 自体も完全一致
のみで、`--cache` / `--cac` は通常経路 → deny に倒れる (保守側、露出は無い)。
`--` 以降は pathspec として flag に数えない規則は維持
(`git rm --cached .env -- --no-cached` は index-only のまま)。

テスト: `TestRecommendedRemedyAllow` の `--no-cached` 後勝ちテストを、省略形 /
未知 long option ×8 と未知短縮 flag ×3 の fail-closed deny、`--cached` 省略形の
保守 deny ×2、既知 long option ×6 と短縮 flag 束ね ×4 の allow 維持に置き換え
(計 5 メソッド、+4)。MATRIX / DESIGN / README を同期。

### review 対応 (3) — Codex R2 P2 ×2: `$` 入り literal パスの header / サブディレクトリ cwd の digest

- **P2-1 `[project:/work/project$prod]` が placeholder 扱いで無効化**: review 対応
  (L2) で入れた「`$` を含むヘッダーは未展開 placeholder」判定が、`$` を含む正当な
  project root のセクションまで黙って落とし、その repo では project スコープの
  include / exclude (保護側も) が消えうる。判定を変数参照の構文 — 先頭が `$NAME`
  / `${NAME}` (`$HOME/work` / `${PWD}`)、または `$CLAUDE_PROJECT_DIR` /
  `${CLAUDE_PROJECT_DIR}` を含む — に限定し、`$` を途中に含むだけの literal パス
  は通常どおり `project_key` と比較する (R4 で「含む」判定も撤去し standalone 形
  のみに、後述)
- **P2-2 root とサブディレクトリで digest が変わり `cd` 後に再 block**:
  `git ls-files` は cwd 相対で出力するため、scope = cwd のままでは
  `root + sub/.env` と `root/sub + .env` が別 digest になり once-only が効かな
  かった。`checker.repo_context` (`git rev-parse --show-toplevel --show-prefix`
  1 回、`is_git_repo` の呼出を置き換えるので git 呼出回数は不変) で repo root と
  cwd prefix を得て、digest を `sha256("<repo root>\t<status>\t<prefix><path>")`
  に正規化した (R4 で物理絶対パス `realpath(root/prefix/path)` に変更、後述)。
  block reason の表示は従来通り cwd 相対 (`git rm --cached <path>`
  を cwd でそのまま実行できる)。スキャン範囲は従来どおり cwd の subtree で、sub で
  先に block した後 root に戻ると root 直下の未報告ファイルだけが新規として再
  block する

テスト: `$` 入り literal ヘッダーの一致 / 不一致と警告なし、placeholder 構文 7 形の
検出、`$` 途中形 4 件の非 placeholder (test_patterns_loader +3)、prefix 正規化の
digest 同値 (test_stop_ack +1)、`repo_context` の root / sub / 非 git
(test_checker +3)、root ↔ sub の once-only 共有・表示の cwd 相対維持・root 直下の
新規検出・`$` 入り repo パスの Stop 沈黙 (test_main +4)。

### review 対応 (4) — Codex R4 P2 ×2: submodule の digest / 予約語を部分文字列に含むパス

- **P2-1 initialized submodule 内の tracked 機密ファイルが `cd` 後に再 block**:
  superproject からは `--recurse-submodules` で `<super-root>\ttracked\tsub/.env`、
  `cd sub` 後は toplevel が submodule root に変わり `<sub-root>\ttracked\t.env` と
  なり、同じ物理ファイルが別 digest だった。鍵を「repo root + root 相対 path」から
  **`os.path.realpath(root/prefix/path)` の物理絶対パス + status** に変更
  (`stop_ack._physical_path`)。symlink 経由の cwd も同じ物理パスに畳まれる。
  表示は従来どおり cwd 相対 (R5 で entry 側の dereference をやめ root のみ
  realpath に、後述)
- **P2-2 `_RECIPE_PLACEHOLDER_RE` が任意位置の `$CLAUDE_PROJECT_DIR` を探す**:
  `/work/repo$CLAUDE_PROJECT_DIR-prod` / `/work/${CLAUDE_PROJECT_DIR}-archive` の
  ような予約語を部分文字列として含む正当なパスの section まで無効化していた。
  判定を standalone 形 (ヘッダー値全体が `$NAME` / `${NAME}`、またはそれで始まり
  直後が `/` か終端 = `_PLACEHOLDER_HEAD_RE`) のみに限定し
  `_RECIPE_PLACEHOLDER_RE` を削除。未展開の `$CLAUDE_PROJECT_DIR` /
  `${CLAUDE_PROJECT_DIR}` (standalone) は引き続き無効化 + 警告

テスト: submodule / symlink root の digest 同値 (test_stop_ack +2)、実 submodule
(`git submodule add`) で superproject ↔ submodule cwd の once-only 共有 (test_main
+1、環境非対応なら skip)、予約語を部分文字列に含むパスの section 一致と警告なし
(test_patterns_loader +1、検出形 / 非検出形のリストも更新)。

### review 対応 (5) — Codex R5 P2 ×2: symlink entry の digest / recipe 重複除去の計算量

- **P2-1 entry まで `realpath` すると別 repo の symlink が同じ鍵に潰れる**: 別
  repo の `.env` symlink が同じ共有ファイルを指す場合、1 つ目を ack した後に 2 つ
  目の repo の Stop 通知が抑止されていた。`_physical_path` を **root だけ
  `realpath` で正規化し、`prefix + path` は lexical (`normpath`) のまま結合**
  する形に変更 (entry は dereference しない)。submodule ケース (R4) は root の
  正規化で引き続き同一 digest (実 submodule のテストで確認)
- **P2-2 `exclude_recipe_lines` の重複除去が list membership の二次計算**: 数万
  ファイルの repo で Stop の 15s timeout を超えうる。順序付き list と並行して
  set を持ち線形にした (表示は先頭 20 件 + `... (N more)` のまま)

テスト: 別 repo の symlink entry が別 digest / 同一 repo 内の symlink と実体も別
digest (test_stop_ack +1)、10 万件 (5 万 unique × 2) の recipe 生成が 1 秒未満
(test_messages +1)。

L2 が問題なしと確認した観点: `git rm --cached` の `-r` / `-f` / `-n` / `-q` /
`--sparse` / `--ignore-unmatch` / `-rf` 束ね / 後置 `--cached` / glob は allow で
内容出力なし (出力は `rm '<path>'`)、`--pathspec-from-file` の leak は実 git で
`fatal: pathspec '<行>'` を確認して deny 維持、chmod / chown / chgrp / touch の
GNU / BSD option (`-E`、`+a`、`--reference=`、`-r`、`--from=`、`-h`、`-d`、`-t`)
に内容を読む / 出す経路なし、`git rm --cached .env && cat .env` 等の複合は後段で
deny、stop-ack の再 block 条件 (新規 / status 変化 / 別 repo / 1 件解消で沈黙)、
tests diff に期待値の緩和 (deny → allow) なし、mutation 5 種で追加テストが落ちる
ことを確認。

### テスト

redact **810 件** (+48、0.18.0 review 対応後の 762 件基準)、check **79 件** (+52)。

> 810 件は PR #41 の review 途中の値。その後の review 対応 (R2〜R5) を含めた
> main への merge 時点 (commit 77b8cb6) では **827 件** (0.19.1 節参照、0.19.1 で追記)。

- redact: `TestRecommendedRemedyAllow` (bash_handler、11 件: `git rm --cached` 各形 ×
  5 mode allow、plain `git rm` / `--` 後置 / `--pathspec-from-file` / global option
  前置の deny 維持、`chmod` / `chown` / `chgrp` / `touch` allow、書込み形の ask
  維持、reason 意図文)、`TestHistory` +8 (subcommand 別文面、複合コマンド、global
  option skip、command 無し互換)、`TestGitSubcommandOf` ×6、
  `TestExcludeHintBasename` +4 (`[project:]` 誘導、絶対パス不在、`_shared` レシピ
  共有、20 件 cap)、`TestE2ERecommendedRemediesPassBashHook` ×3 (**両 hook の
  reason から backtick コマンドを機械抽出して Bash hook に通す自己整合テスト** —
  文面と allow 境界の乖離を再発時に検知する)、review 対応で
  `TestBadProjectHeaderWarn` ×5 (空 / 未展開ヘッダーの警告トークン、log-safe、
  read 側 `local_patterns_header_invalid`)、`--no-cached` 後勝ち、`--opt=val`
  operand の subcommand 推定 (計 +7)
- check: `TestMainSessionAck` ×13 (同一 session 2 回目は黙る / 新規ファイルで再
  block → 3 回目は黙る / untracked → tracked で再 block / 1 件対応済みで残りが
  減っても再 block しない / session_id 欠落・不正で従来通り / 別 session は再
  block / 同一 session で別 repo に cd すると再 block (cwd scope) / state dir
  書込不能でも block / reason のレシピと注記 / 絶対パス不在 / state に平文 path
  無し / stop_hook_active 優先)、`test_stop_ack.py` ×20 (sanitize / digest /
  scope / load・save / GC)、review 対応で state 失敗の stderr 可視化 /
  未展開ヘッダーの stderr 警告 / 実パスヘッダーで沈黙する成功経路 (test_main
  +3)、`warn` callback ×3 + GC の内容判定 (test_stop_ack +4)

### ドキュメント

- `README.md`: Bash 節に 0.19.0 の次善策 allow 追加を追記、False positive 節の除外
  案内を `[project:]` 配下に変更、Stop 節に session 単位 once-only とレシピを追記
- `docs/MATRIX.md`: metadata-only 表に `git rm --cached` / `chmod` / `chown` /
  `chgrp` / `touch` の allow 行と plain `git rm` / `--pathspec-from-file` / 書込み
  形の行を追加、Stop handler 表に once-only 行を追加
- `docs/DESIGN.md`: metadata-only 節に 0.19.0 の追加理由、history カテゴリ行を
  subcommand 別に更新、Stop handler に「session 単位の once-only」小節を新設
- `docs/PATTERNS.md`: `[project:]` 節に reason からの誘導と `$CLAUDE_PROJECT_DIR`
  プレースホルダの扱いを追記、例示パスをダミー (`/path/to/project-a`) に置換

## 0.18.0

**`_has_hard_stop` を quote-aware 化** (bd_092a232e-y5y)。0.17.0 が残した
「`awk '{print}' .env` が hard-stop で ask に倒れる」穴を塞ぐ。0.17.0 に続いて
判定境界 (deny / allow / ask) が変わるリリース。

### 背景

0.17.0 で `awk` / `sed` を `_OPAQUE_WRAPPERS` から外して operand scan に到達
させたが、awk の **最頻形** である `awk '{print}' .env` は `{` `}` `$` が
`_HARD_STOP_CHARS` に該当し、opaque 判定より **前** の hard-stop で
`ask_or_allow` に倒れていた。autonomous では allow = `.env` の中身が素通りする。

Bash はシングルクォート内を一切展開しないため、そこに現れる hard-stop char は
静的解析を妨げない。`_has_hard_stop` を「シングルクォート内を無視する」
quote-aware 判定にすれば、特例を足さずに本来の operand scan に到達する。

### 判断 — 緩める側と緩めない側の非対称

`_has_hard_stop` は **全 segment 判定の入口**で、ここが desync すると guard が
そのまま落ちる。よって「シングルクォート内と見なす範囲」は Bash より広く
ならないようにし、以下は意図的に strict のまま残した:

- **ダブルクォート内は hard-stop 維持** — `echo "$(cat .env)"` は展開される
- **クォート外のバックスラッシュは quote を開かない** — `\'` は literal `'` で
  あってシングルクォート開始ではない (Bash 仕様)。ここを取り違えると
  `cat \'$(cat .env)\'` で guard が落ちる。一方 `\$` `\(` 自体は hard-stop と
  して数え続けるため、攻撃シナリオ `cat <(echo \(\)) < .env` は挙動不変
- **`\r` はクォート状態を問わず hard-stop** — CR は展開ではなく端末表示偽装の
  guard なので「展開されない = 安全」の理屈が当てはまらない

### 動作変化 (in-process 実測 / 差分スキャンで全既存テストコマンドを突合)

| コマンド | 0.17.0 (default/auto) | 0.18.0 |
|---|---|---|
| `awk '{print}' .env` | ask / **allow** | **deny / deny** |
| `awk '{print $1}' .env` | ask / **allow** | **deny / deny** |
| `sed 's/(=)/X/' .env` | ask / **allow** | **deny / deny** |
| `git ls-files --format='%(objectname)' .env` | ask / **allow** | **deny / deny** |
| `grep '(=)' notes.txt` (非機密) | **ask** / allow | **allow / allow** |
| `awk '{print $1}' notes.txt` (非機密) | **ask** / allow | **allow / allow** |
| `echo "$(cat .env)"` | ask / allow | ask / allow (不変) |
| `cat <(echo \(\)) < .env` | ask / allow | ask / allow (不変) |
| `cat \'$(cat .env)\'` | ask / allow | ask / allow (不変) |
| `bash -c 'cat .env'` | ask / allow | ask / allow (不変、opaque が先) |
| `echo \' ; cat .env ; echo '{'` (review 対応) | ask / **allow** | **deny / deny** |
| `cat \<newline>.env` (review 対応) | ask / **allow** | **deny / deny** |
| `echo ok # ' {` ⏎ `cat .env` ⏎ `echo ok # '` (review 対応 2) | ask / **allow** | **deny / deny** |
| `cat .env # {` (review 対応 2) | ask / **allow** | **deny / deny** |
| `echo hi # see {config}` (非機密、review 対応 2) | **ask** / allow | **allow / allow** |
| `echo safe\` ⏎ `#joined; cat .env` (review 対応 3) | ask / **allow** | **deny / deny** |
| `awk 'BEGIN { system("cat .env") }'` (review 対応 3) | ask / allow | ask / allow (不変) |
| `awk '{ print \| "sh" }' notes.txt` / `sed 's/x/y/e' f` / `sed 'r .env' f` (review 対応 3) | ask / allow | ask / allow (不変) |
| `find . -exec sh -c 'cat ${X:-.env}' ';'` / `ssh host 'cat ${X:-.env}'` (review 対応 5) | ask / allow | ask / allow (不変) |
| `sed -l 80 'e cat ${X:-.env}' notes.txt` (review 対応 5) | ask / allow | ask / allow (不変) |
| `find . -name '{x}' -print` (非機密・委譲なし、review 対応 5) | **ask** / allow | **allow / allow** |
| `git -c alias.x='!cat ${X:-.env}' x` / `git -c core.pager='…' log` (review 対応 6) | ask / allow | ask / allow (不変) |
| `git -c alias.x='!cat .env' x` (review 対応 6) | **allow** / allow | **ask** / allow |
| `docker run img 'cat ${X:-.env}'` / `make 'X=$(…)'` / `less '+!…' f` (allow-list 外、review 対応 6) | ask / allow | ask / allow (不変) |
| `jq '{a: .b}' f.json` / `cut -d'$' …` / `cp 'a{1}' b` (inert、review 対応 6) | **ask** / allow | **allow / allow** |
| `curl -s 'file:///…/.en{v,x}'` / `curl -d '{"a":1}' …` (curl は glob 展開するので inert でない、review 対応 8) | ask / allow | ask / allow (不変) |
| `sed --expr='e cat ${X:-.env}' f` / `git rebase --exec='cat ${X:-.env}' HEAD~1` / `git myalias '${X}'` (review 対応 8) | ask / allow | ask / allow (不変) |
| `ls '{' & cat .env` / `echo a &cat .env` (review 対応 9) | ask / **allow** | **deny / deny** |
| `git -c Alias.x='!cat .env' x` (review 対応 9) | **allow** / allow | **ask** / allow |
| `ls &\` ⏎ `& cat .env` / `echo p \|\` ⏎ `\| cat .env` (review 対応 7) | ask / **allow** | **deny / deny** |
| `echo a # c \` ⏎ `cat .env` (review 対応 7) | ask / **allow** | **deny / deny** |

### review 対応 (3) — 行継続と単語状態 / awk・sed プログラム内の動的構文 (PR #38 Codex R3 P1 ×2)

**(a) 行継続は単語状態を変えない。** Bash は `\<newline>` を **先に** 取り除いて
から `#` がコメントかを決めるため、`echo safe\` ⏎ `#joined; cat .env` は
`safe#joined` の 1 単語 (コメントではない) で `cat .env` が実行される。review
対応 (2) の実装は「直前の生文字が単語区切りか」で判定していたので、生の改行を
見て `#joined; cat .env` をコメントとして落とし、`echo` 単独 segment になって
全 mode で allow していた。両 scanner を「直前文字」ではなく **単語先頭か
どうかの字句状態** (`word_start`) で判定する形に書き直し、行継続はその状態を
変えないようにした (`_COMMENT_PRECEDERS` / `_is_comment_start` は廃止し
`_WORD_BREAKS` + 状態機械に統一)。空白の後の行継続 (`echo a \` ⏎ `# c`) は
依然コメント、`'a'#b` はクォートを閉じても単語が続くのでコメントではない。

**(b) シングルクォートは Bash には不活性でも、呼び出されるプログラムには
解釈される。** `awk 'BEGIN { system("cat .env") }'` は `{` `(` がクォート内に
なったことで hard-stop を抜け、operand scan は `.env` がプログラム文字列の
内側にあるため path として見えず、default mode で allow になっていた (0.17.0
は hard-stop で ask)。新設 `handlers/bash/interpreters.py` の
`_program_dynamic_construct` が、awk (`awk` / `gawk` / `mawk` / `nawk`) の
プログラムに `system(` / `getline` / `|` / `>`、`-f progfile` が、sed
(`sed` / `gsed`) のスクリプトに `e` (command / `s///e` flag) / `r` `R` (ファイル
読込) / `w` `W` (ファイル書出)、`-f script` があれば `ask_or_allow`
(`bash_lenient("program_dynamic", <種別>)`) に戻す。判定は **operand scan の後**
なので `awk '{print}' .env` の deny は後退しない (`awk 'BEGIN{system("x")}' .env`
も deny)。比較演算子 `>` や `||` も一致して ask になるが、0.17.0 まで `$` `{`
で ask だった形であり後退ではない。sed のスクリプトは `-e` / `-eSCRIPT` /
`--expression=` / `-ne` 束 / 最初の非オプション引数だけを見る (ファイル
operand `data.r` 等を誤検出しない)。完全な awk / sed 文法解析はしない
(思想 1: うっかり露出予防の射程。敵対的バイパス対策は非目的)。

### スコープ宣言 (review 10 往復を経て)

本 plugin の目的は **エージェントがうっかり書くコマンド** による露出の予防で
あり、悪意を持った抜き取りの防止ではない (思想 1)。review 対応 (1)(2)(5)(7)(9)
(`\'` の同期 / コメント内の `'` / `find -exec sh -c '…'` / lexer 統一 / 単独 `&`)
は普通のコマンドで guard が落ちる splitter の実バグでありこの範囲内。一方
review 対応 (3b)(4)(6)(8)(10) の「exec option を持つコマンドの列挙」は敵対的
バイパスの範囲で、inert allowlist が本質的に不完全である以上終わらない。実装済み
分は残す (deny は増えておらず default mode の ask / allow 境界だけが動き、
autonomous では全て allow) が、**以後の同類指摘は follow-up 1 件に集約し、個別
対応しない**。未知のコマンドは 0.17.0 と同じ ask に倒れるため、列挙漏れがあっても
「うっかり露出」の観点では 0.17.0 から後退しない。

### review 対応 (10) — `ag --pager` (PR #38 Codex R10 P1)

`ag --pager COMMAND` は出力を pager コマンド (shell で解釈される) に渡すため、
`ag --pager 'cat ${X:-.env}' pattern .` のクォート内 `$` `{` が生きている。
`_DELEGATING_OPTIONS` に `ag: --pager` を追加 (option 無しの `ag 'foo(' f` は
緩和のまま)。

### review 対応 (9) — 単独 `&` の区切り / git config key の大文字小文字 (PR #38 Codex R9 P1 ×2)

- **単独の `&` (非同期リスト) を segment 区切りにした。** `ls '{' & cat .env` は
  quote-aware 化で `{` が hard-stop でなくなった結果 1 segment に潰れ、`ls` の
  metadata-only 経路で `cat .env` が全 mode で素通りしていた (0.17.0 は hard-stop
  で ask)。`2>&1` / `>&` / `<&` (fd 複製) と `&>` (両出力リダイレクト) の `&` は
  リダイレクトの一部なので区切らない (前後の plain 文字で判定)。
- **git の config key は大文字小文字非依存** (`-c Alias.x='!…'` も shell alias)。
  key を小文字化してから `alias.` を判定する。

### review 対応 (8) — curl の URL glob / sed の省略 long option / git サブコマンドの callback (PR #38 Codex R8 P1 ×3)

- **curl を inert から外した。** curl は URL の `{a,b}` `[1-3]` を **自分で glob
  展開** するので、`curl -s 'file:///…/.en{v,x}'` のシングルクォート内 `{}` は
  Bash にとっては literal でも curl にとっては展開対象 (機密ファイルが読める)。
  `ack` も `--pager` を shell 経由で起動するので pager 系として外した。
- **sed の long option は一意な prefix 省略を解決してから判定する。** GNU sed は
  `--expr` = `--expression` を受理するため、完全一致だけ見ると
  `sed --expr='e …'` のスクリプトが候補から漏れる。`_resolve_sed_long_opt` で
  正規名に解決し、不明 / 曖昧な long option は「値を取るかもしれない」として
  次の token を候補に入れつつ positional とは数えない (過剰包含)。gawk の
  `-E` / `--exec` (program file) も `-f` と同じ扱いに。
- **git はサブコマンドも見る。** `-c` が無くても `rebase --exec` / `-x` /
  `bisect run` / `filter-branch` / `submodule foreach` / `grep -O` / `fetch`
  `clone` `push` の `--upload-pack` `--receive-pack` は shell コマンドを受け取る。
  `_GIT_INERT_SUBCOMMANDS` (`ls-files` `check-ignore` `status` `log` `show`
  `diff` `rev-parse` `branch` `tag` `commit` `add` `checkout` `stash` `remote`
  `config` …、shell コマンドを受け取る option を持たないもの) にあるサブコマンド
  だけ緩和し、それ以外と **未知のサブコマンド (= 設定済み alias かもしれない)**
  はクォート内 hard-stop で ask。
- inert なコマンドでも外部プログラムを受け取る option (`rg --pre` / `sort
  --compress-program`) が付いていれば委譲扱い (`_DELEGATING_OPTIONS`)。

### review 対応 (7) — 行継続をまたいで合成される演算子 / 両 scanner を 1 つの lexer に統一 (PR #38 Codex R7 P1)

Bash は `\<newline>` を **除去してから** 演算子を読むので `ls &\` ⏎ `& cat .env`
は `ls && cat .env`。review 対応 (3) の状態機械は継続除去より先に `&&` を
見ていたため 1 segment に潰れ、`ls` の metadata-only 経路で `cat .env` が全
mode で素通りしていた。同じ字句規則を 3 箇所 (splitter / hard-stop / 単語
状態) に書いていたのが desync の温床だったので、**両 scanner が共有する 1 つの
lexer** (`_lex`) に統一した: 行継続を除去し、各文字に quote (`'` / `"`) /
escape / comment の字句状態を付けた列を作り、分割と hard-stop 判定はその列
だけを見る。字句規則を直すときは `_lex` だけを直す。

Bash 5 で実測した規則: `\<newline>` はクォート外とダブルクォート内で除去され、
単語状態も演算子も除去後の隣接文字で決まる (`&\` ⏎ `&` → `&&`、`|\` ⏎ `|` →
`||`、`safe\` ⏎ `#joined` → 1 単語) / バックスラッシュ自体がエスケープされて
いれば (`\\` + 改行) 行継続ではなく区切り / シングルクォート内は literal /
**コメント末尾の `\` は行継続にならず次行は実行される**。

### review 対応 (6) — 緩和を inert な first token に限定 (PR #38 Codex R6 P1)

review 対応 (5) の「委譲コマンドの有限 allowlist」は、git の shell alias
(`git -c alias.x='!cat ${X:-.env}' x` — Git は `!` 以降を shell で実行する) の
ように allowlist に無い委譲経路を追い切れない。設計を反転し、**緩和する側を
有限 allowlist にした**: シングルクォート内 hard-stop char の無視は、first
token が「引数文字列を shell / インタプリタに渡さない」と判っているコマンド
(`_QUOTE_RELAX_FIRST_TOKENS` = `_SAFE_READ_FIRST_TOKENS` から pager 系
(`less` `more` `view` `bat`、`+!cmd` で shell を起動しうる) を除いたもの +
`_METADATA_ONLY_FIRST_TOKENS` + awk / sed + `git` `find` `sort` `uniq` `cut` `tr`
`paste` `column` `diff` `comm` `cmp` `jq` `curl` `date` `seq` `expr` `true`
`false` `sleep` `cp` `mv` `rm` `mkdir` `rmdir` `touch` `chmod` `chown` `ln`
`md5sum` `sha1sum` `sha256sum` `shasum` `base64` `gzip` `gunzip`) のときだけ
適用する。allowlist 外 (`docker` / `make` / `npm` / `tar --to-command=` /
`less '+!…'` / 未知のコマンド) はクォート内 hard-stop で 0.17.0 と同じ ask
(fail-closed: 未知のコマンドが shell に渡すかどうかは判らない)。

inert なコマンドでも別のインタプリタへ委譲する形は引き続き ask: find の
`-exec` 系 / first token 以外の `sh` `bash` `python3` `xargs` … (review 対応 5)、
および git の global option `-c` / `--config-env` 付き (`core.pager` /
`core.sshCommand` / `credential.helper` の値は shell に渡りうる)。`-c` の無い
git は inert のままなので `git ls-files --format='%(objectname)' .env` の deny
到達 (本リリースの主目的) は保たれ、`git log --format='%(trailers)'` は allow。
サブコマンド以降の `-c` (`git commit -c HEAD`) は global option ではない。
`git -c alias.<name>=!…` は alias 本文の `.env` が operand scan に見えないので、
クォート内 hard-stop の有無に関係なく常に ask (`bash_lenient("program_dynamic",
"git-shell-alias")`)。

### review 対応 (5) — クォート文字列の別インタプリタへの委譲 / sed オプション引数 (PR #38 Codex R5 P1 ×2)

**(a) クォート内 hard-stop を別のシェル / インタプリタに渡す形は ask に戻す。**
`find . -exec sh -c 'cat ${X:-.env}' ';'` はシングルクォート内の `$` `{` が
nested な `sh` にとって生きているが、quote-aware 化で hard-stop を抜け、
`cat ${X:-.env}` は 1 token として機密 path 規則に一致しないため全 mode で
allow になっていた (0.17.0 は hard-stop で ask)。`_has_quoted_hard_stop` (hard-stop
が False の segment にシングルクォート内の hard-stop char が残っているか) が
真のときだけ `_delegated_interpreter` を適用し、first token が委譲コマンド
(`ssh` / `su` / `watch` / `script` / `expect` / `osascript` / `tmux` / `screen` /
`chroot` / `nsenter` / `docker` / `podman` / `kubectl` / `at` / `batch` /
`crontab` / `make` / `npm` / `npx` / `yarn` / `pnpm` / `bun`) か、first token
以外に `_OPAQUE_WRAPPERS` (`sh` `bash` `python3` `xargs` `sudo` …) / awk / sed /
find の `-exec` `-execdir` `-ok` `-okdir` が現れる segment を `bash_lenient("hard_stop")`
の `ask_or_allow` に戻す。クォート内 hard-stop が無い segment には適用しない
ので `grep -r python3 notes.txt` / `echo sh` は allow のまま、委譲先の無い
`grep -E 'a(b)' notes.txt` / `find . -name '{x}' -print` も 0.18.0 の緩和のまま。
機密 operand 確定の deny は委譲判定より優先。

**(b) sed のオプション引数を読み飛ばす。** `sed -l 80 'e cat ${X:-.env}' notes.txt`
は `-l` を読み飛ばした後の `80` を positional script と誤認し、本当のスクリプト
`e …` が検査されず全 mode で allow になっていた。`_sed_scripts` をオプション
parser に書き直し、`-l N` / `-lN` / `--line-length[=]N` の値、`-i` の密着
suffix、`--` 以降の positional を正しく扱う。GNU / BSD で引数の有無が異なる
`-l` / `-i` / `-I` の裸形は過剰包含 (次の token を候補に入れつつ positional とは
数えない) に倒す — BSD 形 `sed -i '' 's/x/y/e' f` も ask になる。短縮束の `f`
(`-nf script.sed`) と `--file[=]` は script file として ask。

### review 対応 (4) — sed スクリプトの判定を regex 近似から走査 parser に (PR #38 Codex R4 P1 ×2)

review 対応 (3) の sed 判定は「コマンド文字の後ろが空白か終端」「`-e` 密着
スクリプトより短縮オプション束を先に見る」という regex 近似で、GNU sed の
密着引数 (`sed '{` ⏎ `r.env` ⏎ `}'` / `2r/etc/hostname`) と、`-e` 密着
スクリプトが `e` で終わる形 (`sed -E -e's/(x)/cat .env/e'` は束 `-ne` と誤認
して次の引数をスクリプト扱い) を取りこぼし、どちらも default mode で allow
していた (0.17.0 は `{` `(` の hard-stop で ask)。

regex をやめ、**スクリプトを先頭から走査する小さな parser**
(`_sed_script_dynamic`) に置き換えた。アドレス (`N` `$` `/re/` `\cREc` `,` `~`
`+` `!`)、`s` / `y` の区切り文字で囲まれた本文、`a` `i` `c` のテキスト (行末
`\` の継続込み)、ラベル (`:` `b` `t` `T`)、コメントを読み飛ばし、コマンド位置の
`e` / `r` `R` / `w` `W` と `s` の `e` / `w` flag だけを動的と判定する。未知の
コマンド文字は 1 文字進めるだけ (false positive 側に倒れても ask)。これで
置換文字列や正規表現に `e` `r` `w` が現れる `s/foo/replacement/` / `s,a,e,` /
`/^e/p` / `:retry` が (regex 近似では ask だったのを) allow に保ったまま、
密着形を ask に倒せる。スクリプト候補の抽出 (`_sed_scripts`) は `-eSCRIPT`
密着形を束判定より先に見るよう直し、短縮オプション束は過剰包含 (`e` 以降と
次の引数の両方を候補に) に倒した — 候補を増やしても ask 側にしか動かない。

### review 対応 (2) — Bash コメントを両 scanner で認識 (PR #38 Codex R2 P1)

`#` 以降 (行末まで) は Bash に解釈されないが、両 scanner はコメント内の `'` で
quote 状態を反転させていた。`echo ok # ' {` ⏎ `cat .env` ⏎ `echo ok # '` は
Bash では 3 コマンドだが、splitter は 2 行目以降を「シングルクォート内」と見て
1 segment に潰し、quote-aware になった hard-stop も `{` を無視するため、先頭
token `echo` の metadata-only 経路で `.env` read が default mode でも allow
された (0.17.0 は `{` が hard-stop で ask に倒れていた = 0.18.0 が開けた穴)。

両 scanner に「クォート外・単語先頭 (直前が空白 / `;` / `|` / `&` / 文字列先頭)
の `#` から行末まではコメント」を入れた。splitter はコメントを segment から
落とし (Bash が解釈しない文字列を shlex に渡さない)、改行は区切りとして残す。
検出範囲は Bash より**狭く**保つ: `(` `)` の直後は hard-stop が先に ask に倒す
ため含めない。コメントでないものをコメント扱いすると実コマンドを落とし guard が
落ちるが、逆は ask に倒れるだけで済む。`\r` 入りコメントだけは丸ごと残し、
表示偽装 guard (`\r` hard-stop) に到達させる。

副次効果: コメント内の `{` `$(` で ask に倒れていた非機密コマンド
(`echo hi # see {config}`) が allow に緩み、`cat .env # {` は ask → deny に締まる。

### review 対応 — splitter の字句状態を hard-stop と同期 (PR #38 Codex P1)

当初は「`_split_command_on_operators` の desync は segment 境界がずれるだけ」と
整理していたが、これは誤りだった。splitter がクォート外の `\'` を quote 開始と
誤認すると `echo \' ; cat .env ; echo '{'` が 1 segment に潰れ、quote-aware に
なった `_has_hard_stop` は `'{'` をクォート内と見て False を返す。結果、先頭
token `echo` の metadata-only 経路で `.env` read が **全 mode で allow** される
(quote-aware 化 **前** は `{` が hard-stop で ask/allow だったので、0.18.0 の
変更が開けた穴)。**どちらの scanner の desync でも guard は落ちる**。

splitter にも同じクォート外エスケープ規則を入れた: `\'` は quote を開かない /
`\;` `\|` `\&` は区切らない (`find -exec \;` 等の慣用) / `\<newline>` は行継続
として両文字を落とす (Bash 仕様)。副次効果として `cat \<newline>.env` は
「`cat \` + `.env` に割れて shlex 失敗 → ask」から `cat .env` として deny に、
`echo \"a && b\" && cat .env` も `\"` が quote を開かなくなり `cat .env` segment
が deny に締まる (いずれも ask → deny 方向のみ)。

`git ls-files --format='%(objectname)' .env` が deny になるのは
**ハーネス委譲方針 ([[sfg-lenient-policy]]) の反転ではない**。`--format` は
以前から `_GIT_LS_FILES_OBJECT_OPTS` に登録済みで、`-s` / `--stage` と同じ
「blob object name = 内容の指紋を出す」deny 対象だった。1.0.0 で ask に降格
していたのは *segment が静的解析不能だったから* であり、quote-aware 化で
`(` `)` がクォート内の literal と判った時点でその前提が消える。特例を足したの
ではなく、既存の deny 経路が開通しただけ。

非機密 operand が ask → allow に緩むのは 0.16.0 (`sed -n p notes.txt`) と同じ
方向の副次効果 (false positive 削減)。

### テスト

779 件 (+44、うち 3 件は既存テストの改名 + 期待値更新)。

- 新設 `TestQuoteAwareHardStop` (44 件): (1) awk brace 形の deny を default /
  auto 両方で、(2) ダブルクォート内 `$()` の ask 維持、(3) 攻撃シナリオ
  `cat <(echo \(\)) < .env` の挙動不変、加えて `\'` エスケープ・クォート内
  `\r`・未終端クォート (shlex 失敗経路)・非機密 operand の allow 化・
  opaque wrapper の判定順を固定、(4) review 対応: splitter と hard-stop の
  字句状態同期 (`echo \' ; cat .env ; echo '{'` の 3 分割 + 両 mode deny /
  `\;` `\|` `\&&` を区切らない / `\<newline>` 行継続の deny / 末尾 `\` 保持)、
  (5) review 対応 2: Bash コメント認識 (コメント内 `'` で後続行を飲み込まない /
  単語途中・クォート内・エスケープ済み `#` はコメントでない / 演算子直後・
  先頭 `#` はコメント / コメント内 `{` `$(` は ask に倒さない / CR 入り
  コメントは hard-stop 維持)、(6) review 対応 3a: 行継続直後の `#` は
  コメントでない / 空白 + 行継続の後はコメント / `'a'#b` はコメントでない、
  (7) review 対応 3b: awk `system(` `getline` `| "cmd"` `> "f"` `-f` と sed
  `s///e` `r` `1r` `-e 'w f'` `$e` `-f` は ask (auto は allow) / 機密 operand
  付きは deny 優先 / 動的構文の無い awk・sed は挙動不変、(8) review 対応 4:
  密着引数 (`r.env` `2r/etc/hostname` `R.env`) / `-e` 密着 `s///e` / `s///w` /
  `s///ge` / `{w out}` は ask、`s/foo/replacement/` `s,a,e,` `/^e/p` `:retry`
  `y///` `$!d` `-ne p` `-nes/x/y/p` `a\` テキスト / `data.r` operand は allow、
  (9) review 対応 5b: `-l 80` `-l80` `--line-length[=]80` の値を script と
  誤認しない / BSD `-i ''` / `--` / `-nf` `--file=` は ask、`-n -l 80 p` `-i.bak`
  `-ln p` は allow、(10) review 対応 5a: `find -exec sh -c '…'` / `-exec grep
  'foo(' '{}'` / `ssh host '…'` / `watch '…'` / `timeout 5 bash -c '…'` /
  `-execdir awk '…'` は ask (auto は allow)、委譲先の無い `grep -E 'a(b)'` /
  `find . -name '{x}'` と クォート内 hard-stop の無い `grep -r python3` /
  `echo sh` は allow、機密 operand 付きは deny 優先、(11) review 対応 6:
  `git -c alias.x='!…'` / `-c core.pager='…'` / `-calias.x=…` / `-C . -c
  core.sshCommand='…'` は ask、`git -c alias.x='!cat .env' x` は hard-stop 無し
  でも ask、`-c` 無し git (`log --format='%(trailers)'` / `commit -c HEAD -m
  '{x}'`) は allow で `ls-files --format='%(objectname)' .env` は deny、
  allow-list 外 (`docker` / `make` / `less '+!…'` / `tar --to-command=` / `npm
  run` / 未知) はクォート内 hard-stop で ask、inert (`jq` / `curl` / `cut` /
  `tr` / `cp` / `sort` / `echo` / `printf`) は allow、(12) review 対応 7:
  `&\` ⏎ `&` / `|\` ⏎ `|` の合成演算子、コメント末尾 `\`、シングル /
  ダブルクォート内の継続、`\\` + 改行の 6 形が正しく分割され `cat .env` が
  両 mode で deny、(13) review 対応 8: curl の `file:///…/.en{v,x}` と
  `-d '{…}'` は ask、sed `--expr=` / `--expr` / `--line-len 80` / `--sep` /
  不明 long option は ask で `--quiet` / `--regexp-ext` / `--line-length=80`
  は allow、git `rebase --exec` / `-x` / `bisect run` / `submodule foreach` /
  `grep -O` / `fetch --upload-pack` / 未知サブコマンドは ask で `commit -m` /
  `log --format` / `status` / `stash push` は allow、`rg --pre` / `sort
  --compress-program` は ask、(14) review 対応 9: `ls '{' & cat .env` /
  `echo a &cat .env` は 2 segment に割れて deny、`2>&1` / `&>` は区切らない、
  `git -c Alias.x='!…'` / `-cALIAS.x=…` は ask、(15) review 対応 10:
  `ag --pager 'cat ${X:-.env}'` / `--pager=…` は ask、`ag 'foo(' f` /
  `rg 'a{2}' f` は allow
- `test_messages.py`: `bash_lenient` の kind 列挙に `program_dynamic` を追加
- 改名 + 期待値更新: `test_brace_form_remains_hard_stop` →
  `test_brace_form_denies_after_quote_aware_hard_stop`、
  `test_sed_paren_with_dotenv_arg_still_ask` →
  `test_sed_paren_with_dotenv_arg_now_deny`、
  `test_git_ls_files_format_objectname_hard_stop_ask_or_allow` →
  `test_git_ls_files_format_objectname_dotenv_deny` (deny は mode 非依存なので
  4 mode すべて deny を assert)

> 影響範囲は実装前に **テスト実行を計装した差分スキャン** で確定させた
> (既存テストが `handle()` に渡す 330 コマンド × mode を quote-aware 版と
> 突合)。decision が変わったのは上記 3 コマンドのみで、いずれも ask → deny の
> 締め方向。緩む方向の変化はコーパス上ゼロだった。

## 0.17.0

**`awk` / `sed` を `_OPAQUE_WRAPPERS` から除外** (bd_092a232e-5pn)。
判定境界 (deny / allow / ask) が変わるリリース (機密 operand は deny に、非機密
operand は allow に)。直近で境界が動いたのは 0.14.0 (metadata-only の allow 追加)
と 0.14.1 (`git ls-files --format` の hard-stop 形を deny → ask_or_allow に降格。
CHANGELOG には 0.19.1 で追記) で、「0.10.0 以降で初めて」と書いていた旧記述は
0.19.1 で訂正した。

### 背景

0.16.0 の E2E 検証中に、`mutate` deny カテゴリ (`awk` / `sed`) が
`bash_handler` から **到達不能** であることが判明した。`_is_opaque_first_token`
が operand scan より先に発火して `ask_or_allow` を返すため。結果として:

- `docs/MATRIX.md` / `docs/DESIGN.md` は mutate を deny として説明しているのに
  実装では発火しない (コードとドキュメントの食い違い)
- autonomous (auto / bypass / plan) では `sed -n 1,5p .env` のような**素直な
  閲覧形が素通り**し、`.env` の中身が LLM コンテキストに載る

後者は `docs/DESIGN.md` の「plugin 側で deny 固定が許される境界」
(**機密 operand 確定 × 内容出力 / 破壊操作**) にそのまま該当する。つまり
「方針では deny すべきものが opaque 分類の過剰適用で allow になっていた」状態。

### 判断

`_OPAQUE_WRAPPERS` に入れる基準は「**operand が静的に file path と判らない**」
こと。`bash -c "..."` / `eval` / `python -c` の引数はコマンド文字列であって
path ではないため opaque が妥当だが、awk / sed は script 引数の後ろの positional
が素直に file operand なので基準に当てはまらない。よって除外する。

副作用 (`sed -i` の in-place 書換 / `awk 'print > "f"'` の redirect) への慎重さは
**`_SAFE_READ_FIRST_TOKENS` に入れない**ことで維持する。`sed s/x/y/ f > out` は
residual metachar 経由で従来どおり `ask_or_allow` に倒れる。

### 動作変化 (in-process 実測)

| コマンド | 0.16.0 (default/auto) | 0.17.0 |
|---|---|---|
| `sed -n 1,5p .env` | ask / **allow** | **deny / deny** |
| `sed -n '1,5p' .env` | ask / **allow** | **deny / deny** |
| `sed 's/foo/bar/' .env` | ask / **allow** | **deny / deny** |
| `sed -i 's/foo/bar/' .env` | ask / **allow** | **deny / deny** |
| `awk /API/ .env` | ask / **allow** | **deny / deny** |
| `awk -f script.awk .env` | ask / **allow** | **deny / deny** |
| `sed -n p notes.txt` (非機密) | **ask** / allow | **allow / allow** |
| `awk '{print}' .env` | ask / allow | ask / allow (不変) |
| `sed s/x/y/ notes.txt > out` | ask / allow | ask / allow (不変) |

非機密 operand の `sed` / `awk` が ask → allow に緩むのは副次効果で、0.12.0 /
0.14.0 の false positive 削減と同じ方向。

あわせて 0.16.0 で修正した `mutate` builder (info 不在時の dangling reference)
が **実際に production 経路で効くようになった**。

### 既知の残り穴

`awk '{print}' .env` は `{` `}` `$` が `_HARD_STOP_CHARS` に該当し、opaque 判定
より **前** の hard-stop で ask に倒れるため deny にならない (awk の最頻形)。
閉じるには `_has_hard_stop` をシングルクォート内無視の quote-aware にする必要が
あるが、全 segment 判定の入口を触るためリグレッション影響が大きい。別課題として
切り出し、現状は `TestAwkSedOperandScan.test_brace_form_remains_hard_stop` で
挙動を固定してリグレッション検知に使う。

> この穴は 0.18.0 (bd_092a232e-y5y) で塞いだ。上記テストは
> `test_brace_form_denies_after_quote_aware_hard_stop` に改名済み。

### テスト

`TestAwkSedOperandScan` を新設 (735 件、+5)。機密 operand 6 形 × 4 mode の
deny 固定、mutate カテゴリ到達、非機密の allow 化、副作用形の ask 維持、
brace 形の現状固定をカバー。

> 変更前は awk / sed の opaque 挙動を守るテストが **1 件も無かった** ため、
> 730 件は全 green のまま境界が変わった。穴がテストで守られていなかったこと自体が
> 「意図した設計ではなく過剰適用だった」ことの傍証。

## 0.16.0

**Bash deny reason の silent degradation を解消** (PR6/1.0.0 ロードマップ
E5/E6/D1/D2 とは無関係の別件、ユーザー実観測起点)。0.14.1 / 0.15.0 と同じく
1.0.0 を待たない先行リリース。

### 背景 (2026-08-17 実観測)

`cd <repo>` に続けて `grep -o '^[A-Z0-9_]*' poc/.env.local` を実行したところ、
deny reason が `note:` / `matched_operand:` / `first_token:` / 除外 hint の
4 行だけになり、**minimal info が丸ごと消えていた**。0.10.0 (E3/E4) の設計では
`search` カテゴリは Read 同等の鍵情報を返すはずだが、`render_for_bash` が
operand を解決できず `(None, None)` を返し、`_append_minimal_info` が黙って
省略していた。

情報も next action も無い deny reason を受け取ったモデルは、Read への切替では
なく **別コマンドでの迂回** に倒れる (実際にそうなった)。「Read を使え」と促す
だけの設計は往復が 1 回増えるだけで得られる情報は同じ (Read の redaction が
同じ minimal info を返す) ため、**情報を出し切れるなら出し切り、出せないときは
不在を明示して Read へ誘導する**方針を採る。

### 1. minimal info の不在を明示 (P1)

- **`redaction/file_render.py`**: `render_for_bash` を 4-tuple
  `(reason, info, status, resolved_base)` 化。全失敗を `(None, None)` に潰していたのをやめ、
  解決経路 / 失敗理由を slug で返す。
  - `""` 成功 / `project_root` 成功 (下記 3.) / `no_operand` /
    `normalize_failed` / `stat_failed` / `unresolved` (cwd から解決不能) /
    `not_regular` (symlink・特殊) / `open_failed` / `redact_failed`
  - slug は `core.logging` の detail 文字種ホワイトリストを通る短い固定値のみ
    (path / basename / 値は含めない。テストで sanitizer 通過を保証)
- **`core/messages.py`**: `_append_minimal_info` が `file_render` 空のとき
  `minimal info: unavailable (<理由>)` + kind 別 next action を出す。
  read 意図カテゴリ (`read_full` / `read_partial` / `search` / `mutate` /
  `load` / `generic`) 全部に適用。`move` / `history` / `transfer` / `archive`
  は元々 minimal info を出さないので変化なし。
- **`read_full` の Read 誘導を条件反転**: 「Read tool を使ってください」は
  **minimal info を出せなかったときだけ** 出す。出せているのに Read を勧めるのは
  同じ情報を取り直させるだけの往復の無駄。
- **`mutate` の dangling reference 修正**: 「鍵名・型・状態は上記 minimal info を
  確認してください」が info 不在時に存在しない情報を指していた。
  ただし `awk` / `sed` は `_OPAQUE_WRAPPERS` で先に `ask_or_allow` に倒れるため、
  **この修正は現状 production 経路では観測されない** (単体テストのみが通る)。
  到達不能そのものは別 issue (下記「既知の未対応」)。
- **`search` の pattern_keys エコー**: dotenv parse できず grep pattern を
  返しただけの状態も実情報ゼロなので unavailable を明示する。

### 2. 失敗 kind をログ (P2)

- **`handlers/bash_handler.py`**: `bash_render_failed` で失敗 kind を、
  `bash_render_project_root` で fallback 成功を `log_info` する。
  0.15.0 までは全失敗が `except Exception` で潰れ、minimal info 欠落の原因分布を
  計測できなかった。

### 3. project root フォールバック (P3)

hook はコマンド実行 **前** に走るため、同一コマンド内の先行 `cd` は hook が
受け取る `cwd` に反映されない。相対 operand が `cwd` 基準で `missing` のとき
だけ、`_shared.patterns._resolve_project_key` (`$CLAUDE_PROJECT_DIR` 優先 →
`.git` 上方探索。0.15.0 で導入済み) が返す project root を基準に **1 回だけ**
再解決する。

- `missing` 以外の失敗では再解決しない (`cwd` 基準でファイルが実在する以上、
  別基準を試すのは別ファイルを読むことになる)
- 絶対 operand も再解決しない (基準を変えても同じ path)
- 再解決した情報は **別ディレクトリの同名ファイルの可能性**があるため、
  ラベルを「minimal info (Read 同等 / cwd では解決できず project root 基準で
  解決した候補):」に変え、「確実に特定するなら Read tool に絶対パス」の注記を
  必ず添える。誤った鍵名で動かれると情報ゼロより悪いため
- `read_partial` / `search` の `dotenv_info` 直接展開経路にも同じ注記を付ける

### 動作変化

- deny reason に `minimal info: unavailable (<理由>)` + next action 行が
  増える (従来は無音)
- project root 経由で解決できたケースは従来 0 行だった minimal info が復活する
  (候補ラベル付き)
- **判定境界は変化なし** (deny / allow / ask の区分は 0.15.0 と同じ)。
  reason の情報量とログのみ変化。値そのものは引き続き一切出さない
- テスト 700 → 726 件

### 既知の未対応 (別 issue)

`awk` / `sed` は `_OPAQUE_WRAPPERS` に入っているため operand scan より先に
`ask_or_allow` に倒れ、`mutate` deny カテゴリは bash_handler 経由では到達
しない。あわせて autonomous モードでは `sed -n 1,5p .env` のような素直な閲覧形が
素通りする。0.16.0 では扱わず、方針決定を伴う別課題として切り出した。

## 0.15.0

**patterns.local.txt にプロジェクトスコープ設定を追加** (PR6/1.0.0 ロードマップ
E5/E6/D1/D2 とは無関係の別件、ユーザー要望起点)。実運用で「あるプロジェクトの
セッションで承認した除外パターンが `~/.claude/sensitive-files-guardrail/
patterns.local.txt` 経由で無関係な他プロジェクトにも無条件適用される」ことが
判明し追加した。

`~/.claude/sensitive-files-guardrail/patterns.local.txt` は単一ファイルのまま、
`[project:<絶対パス>]` セクションでプロジェクト別の rule を書けるようにした
(グローバル1ファイルという既存方針は維持しつつ、ファイル内で path 対応する形)。

- **`hooks/_shared/patterns.py`**: `_resolve_project_key(cwd)` を新設。
  `$CLAUDE_PROJECT_DIR` 環境変数 (hook 起動時に Claude Code が spawn プロセスへ
  注入する安定した project root。Bash の `cd` 等で hook input の `cwd` が
  セッション中に変わっても影響を受けない) を優先し、未設定なら `cwd` から
  `.git` が見つかる階層 (または `$HOME` / filesystem root) まで純 pathlib で
  遡る (`git rev-parse` 等の subprocess は呼ばない — PreToolUse の <100ms 目標
  を維持するため)。`_parse_local_patterns_text(text, project_key)` を新設し、
  セクションヘッダーの無い行 (先頭〜最初のヘッダーまで) は従来通り全プロジェクト
  共通、`[project:<key>]` セクションのうち `project_key` と一致するものだけを
  共通行と合わせてファイル中の**出現順のまま**返す (last-match-wins は出現順
  で決まるため、グループ単位で並べ替えない。既存の `_parse_patterns_text` は
  変更せず、既定 `patterns.txt` はセクション非対応のまま)。`load_patterns()` /
  `_load_legacy_local()` に `cwd` 引数を追加 (既定 `""` — 省略時は従来通り共通
  行のみで完全後方互換)。
- **`hooks/check-sensitive-files/checker.py` / `__main__.py`**: `load_patterns`
  に `cwd` を追加し、hook input の `cwd` を forward。
- **`hooks/redact-sensitive-reads/core/patterns.py`**: 同様に `cwd` を追加。
- **`hooks/redact-sensitive-reads/handlers/{read,edit,bash}_handler.py`**:
  各 handler が既に保持している envelope 由来の `cwd` を `load_patterns(cwd=cwd)`
  に渡すよう変更 (bash_handler は `handle()` 冒頭で新たに `cwd` を抽出)。

### 動作変化

- **後方互換**: `[project:...]` ヘッダーを含まない既存 `patterns.local.txt` は
  一字一句変えずに従来通り動作する (`cwd` 未指定の呼出しも同様)。
- **新規**: `patterns.local.txt` に `[project:/abs/path]` セクションを書くと、
  そのパス (またはその配下、`.git` まで遡って一致判定) で Claude Code
  セッションが動いているときだけ、そのセクションの rule が既定 + 共通ローカル
  行に連結される。

> **注意 (旧バージョンとの config 互換性)**: `[project:...]` 構文は本
> `0.15.0` 以降のパーサでのみ解釈される。`0.14.1` 以前のコードは未知の行を
> そのまま fnmatch の include パターンとして扱うため、角括弧が fnmatch の
> 文字クラス構文と衝突し**意図しない広範囲 block を引き起こす**
> (実機事故で確認済み)。`~/.claude/sensitive-files-guardrail/patterns.local.txt`
> に `[project:...]` を書くのは、plugin が実際に `0.15.0` 以降へ更新されたこと
> (`/plugin` 経由のキャッシュ更新) を確認した後にすること。

### テスト

- `hooks/redact-sensitive-reads/tests/test_patterns_loader.py` に
  `TestResolveProjectKey` (5 件) / `TestParseLocalPatternsText` (6 件) /
  `TestProjectScopedLoadPatterns` (5 件) を追加。既存 700 件 (旧 684 件) は
  無改修で green、`check-sensitive-files` 側 27 件も green。

## 0.14.1

**rename 由来の data-loss regression hotfix**。plugin の内部呼称統一
(`sensitive-files-guard` → `sensitive-files-guardrail`, 0.14.0 直後の
commit 52113a1) で custom `patterns.local.txt` の参照ディレクトリが
`~/.claude/sensitive-files-guard/` → `~/.claude/sensitive-files-guardrail/` に
変わった。旧ディレクトリに custom rule を残したまま upgrade した既存ユーザは、
`load_patterns()` が新パスしか読まないため、rename だけで黙って rule を失って
いた (include rule 消失 = プロジェクト固有の機密が露出 / exclude rule 消失 =
以前 allow したものが再び block)。進行中の 1.0.0 ロードマップ (Unreleased)
を待たず早期に出すべき data-loss につき `0.14.1` patch として cut する
(1.0.0 への E5/E6/D1/D2 取り込みとは独立。本 fix は 1.0.0 にも内包される)。

> 上記は 0.14.1 当時の認識。E5 のコードは 0.14.0 に同梱済みで、本節末尾の
> 「同梱 commit の記録」(0.19.1 で追記) を参照。

### 旧 patterns.local.txt の fallback 読み込み + 移行警告

- **`hooks/_shared/patterns.py`**: `load_patterns()` に rename 前の旧パス
  `~/.claude/sensitive-files-guard/patterns.local.txt` への fallback 読み込みを
  追加。
  - 新パス `~/.claude/sensitive-files-guardrail/patterns.local.txt` が存在すれば
    **それのみ**を読む (従来挙動・旧パスは見ない)。
  - 新パスが無く旧パスがある場合のみ、旧パスを fallback で読み込み保護挙動を
    維持する + 移行警告を出す。
  - **両方存在する場合は新パスを優先し旧パスは無視する** (マージしない)。
    移行済みユーザの現行設定を権威とするため。last-match-wins セマンティクス上、
    旧パスを後ろに連結すると古い rule が勝って現行意図を上書きしてしまうので、
    安全側として旧パスを完全に無視する判断。
  - 既存契約は不変: 既定 patterns.txt → ローカルの順 last-match-wins、
    `FileNotFoundError` は黙殺、旧パス読込でも FileNotFound 以外の OSError は
    従来同様 `warn_callback` に委譲。
  - 移行警告は新設の任意引数 `migrate_warn_callback` 経由 (既存呼出は無改修で
    動く後方互換追加)。callback に渡すのは固定トークン
    `legacy_patterns_local_in_use` のみ (パス・値を含めない —
    `core.logging` の detail 文字種ホワイトリストを通す + ログ秘密非混入の鉄則)。
- **`hooks/check-sensitive-files/checker.py`** (Stop 側): `migrate_warn_callback`
  を注入。旧パス検出時に stderr へ移行案内 (旧 → 新パスへ `mv` を促す) を 1 行
  出す。
- **`hooks/redact-sensitive-reads/core/patterns.py`** (Read 側):
  `migrate_warn_callback` を注入。`core.logging.log_error` で category
  `local_patterns_legacy_path` として logfile + stderr に記録する。
- **注意**: この旧パスは plugin **rename** 由来で、docstring が言及する 0.6.0 で
  削除した XDG fallback (`$XDG_CONFIG_HOME` / `~/.config`) とは別物。XDG
  fallback は復活させない。

### 動作変化

- 旧 `~/.claude/sensitive-files-guard/patterns.local.txt` に custom rule を持つ
  既存ユーザが、新パスに未移行でも従来どおり保護挙動を維持できるようになった
  (silent data-loss の解消)。
- 旧パスが使われている間は移行警告が出る (新パスへ `mv` すれば警告は消える)。
- 新パスのみ / 両パス存在 / 両方不在のケースは従来と同一挙動 (判定境界・
  last-match-wins 順序とも変化なし)。
- **判定境界の変化 (0.19.1 で追記、当時の CHANGELOG に未記載)**: 同梱された commit
  584afd1 (2026-06-15) が `handle()` 内の git ls-files hard-stop 特例
  (`--format='%(objectname)'` のように `(` を含み segment hard-stop に該当しても
  deny を優先する経路) を撤去した。`git ls-files --format='%(objectname)' .env` は
  **deny → ask_or_allow** (default / acceptEdits / dontAsk で ask、auto /
  bypassPermissions / plan で allow) に降格。**`-s` / `--stage` / `--format` 形が
  deny になるのは operand に機密 path 候補があるときだけ**で、`git ls-files -s .env`
  は deny、`git ls-files` / `git ls-files -s` / `git ls-files -s README.md`
  は allow (0.19.1 で実測)。これらの option は metadata-only から外して operand scan に
  回すだけで、option 自体が deny を決めるわけではない。根拠は同日の commit 6b56a81 で `docs/DESIGN.md`
  に明文化した「ハーネス委譲方針 (defense-in-depth の一層)」(判断困難 → deny 強制の
  特例は作らない)。この形は 0.18.0 の `_has_hard_stop` quote-aware 化で特例なしに
  operand scan へ到達し、deny に戻っている。

### テスト

- 累計 **711 件** (redact 684 / check 27)。redact 側に +10
  (`tests/test_patterns_loader.py`)。
- 新規: `TestCorePatternsLoader` に旧パス fallback / 新パス優先 / 両方不在の
  3 ケース、`TestSharedLegacyFallback` ×5 (旧パス解決 / migrate callback 固定
  トークン発火 / トークンの log-safe 性 / 新パス優先で migrate 無発火 / 旧パス
  OSError は warn_callback に委譲) 、`TestCheckerLoaderContract` に Stop 側の
  旧パス fallback stderr 警告 / 新パス優先の 2 ケース。
- HOME を tmpdir に隔離する既存 `BaseWithIsolatedHome` を流用し実ホームを汚染
  しない。

### 同梱 commit の記録 (0.19.1 で追記)

0.14.1 の bump commit (9aaf56f) は 0.14.0 以降の以下の commit を含む。いずれも
当時の CHANGELOG に記載が無かった:

- `584afd1` refactor: git ls-files hard-stop 特例の撤去 (上記「判定境界の変化」)
- `6b56a81` docs: `docs/DESIGN.md` に「ハーネス委譲方針 (defense-in-depth の一層)」
  節を新設 (ask_or_allow の範囲 / deny 固定の境界 / 撤去した特例の表 /
  `patterns.txt` 読込失敗の例外)
- `7dfce44` docs: E5 (json/toml/yaml の value status、コードは 0.14.0 同梱) の
  README / DESIGN / MATRIX / REVIEW_TASKS 反映

## 0.14.0

**離脱分析 (churn analysis) に基づく false positive 解消リリース**。本 plugin は
2026-05-21 にユーザー自身の `enabledPlugins` で無効化されていた (離脱済み)。
transcript 実測で離脱原因を特定し、ガードの中核 (`.env` / 鍵 / クレデンシャルの
内容露出防止) を維持したまま、離脱を引き起こした誤 block 経路を撤去する。

### 離脱分析の要点 (2026-05-12〜05-21, transcript 全件スキャン)

- **実 deny 15 件のうち、実際に機密値を含むファイルへの操作は 0 件**。全件が
  `*.local.json` パターン起因の false positive (`settings.local.json` =
  Claude Code 本体の個人設定 ×11、`accounts.local.json` = verify-cloud-account
  plugin の期待アカウント設定 ×4)
- うち 5 件は `find -name X` / `ls -la X` / `git check-ignore X` のような
  **内容を出力しない所在・属性確認** で、deny する予防効果が元々ない
- 離脱 2 日前 (05-19) に deny 8 件が集中 (settings.local.json の Read / Write /
  grep / ls / find が全滅し、設定ファイルの読み書き作業が完全に停止)。
  2 日後の 05-21 に plugin 無効化 (~/.claude の git log で確認)
- 2026-05-12〜13 には agent team セッションで本 plugin の block が多段
  エスカレーション (「Eng 取次依頼: Hook ガード解除」) を 2 回発生させ、
  人間の介入待ちで作業が日単位で停滞していた
- 逃げ道として用意していた `patterns.local.txt` (`!<basename>` 除外) は
  **一度も使われないまま離脱** — 「設定の手間 > plugin を切る手間」が成立して
  おり、escape hatch は離脱抑止として機能しなかった
- true positive (機密露出の実防止) は transcript 上 0 件。benefit 0 / cost 15
  denies + 2 escalations で、離脱は合理的判断だった

### 主要な変更

1. **G1: `*.local.json` / `*.local.yaml` / `*.local.yml` / `*.local.toml` を
   既定 patterns.txt から撤去** — Claude Code エコシステムでは「local = git に
   入れない個人設定 (非機密)」の命名 (`settings.local.json` /
   `accounts.local.json` / `CLAUDE.local.md`) が支配的で、`.env` のような
   「機密値の貯蔵ファイル」とは性質が異なる。機密値を `*.local.json` に置く
   運用なら `patterns.local.txt` への追記で復活できる (last-match-wins、
   docs/PATTERNS.md に復活レシピ)。`*.secret*` / dotenv 系 / 鍵・証明書 /
   クレデンシャル系は維持。
2. **G2: metadata-only first_token allow-list を新設**
   (`handlers/bash/constants.py::_METADATA_ONLY_FIRST_TOKENS` /
   `_FIND_DANGEROUS_ACTIONS` / `_GIT_METADATA_SUBCOMMANDS`、
   `bash_handler.py::_is_metadata_only`) —
   「operand の内容を stdout に出さない」コマンド (`ls` / `tree` / `stat` /
   `file` / `du` / `df` / `test` / `wc` / `basename` / `dirname` / `realpath` /
   `readlink` / `echo` / `printf`、git は `check-ignore` / `ls-files` /
   `status` の subcommand 直書き形のみ) は、機密 operand でも operand scan を
   スキップして **allow** に倒す。値が LLM コンテキストに載らない操作は思想 1
   (うっかり**露出**予防) の射程外。判定は residual metachar / hard-stop /
   opaque の **後段** に置くため、`echo KEY=val > .env` (書込み形) や
   `find -exec cat {} +` (`{}` hard-stop) は従来通り ask_or_allow に倒れて
   緩まない。
   **`find` は条件付き** (Codex P1 対応): 単体集合には含めず、`-exec` /
   `-execdir` / `-ok` / `-okdir` / `-delete` / `-fprint*` / `-fls`
   (`_FIND_DANGEROUS_ACTIONS`) を含まない場合のみ metadata-only。
   `find . -name .env -exec cat .env ';'` のように `{}` を使わず literal path
   + クォート `;` で hard-stop を回避する形は `cat` を実行して内容を出力する
   ため、operand scan → deny に倒す。`find -name .env` (純所在確認) /
   `-printf` (stdout への metadata 出力) は allow 維持。
   **機密 path への redirect 書込みは deny** (Codex P2 対応): metadata-only ∩
   safe_read コマンド (`ls` / `stat` / `wc` / `file` / `du` / `df` / `tree`) は
   residual metachar 判定を skip するため、`ls > .env` のように機密 path へ
   redirect して .env を truncate する破壊的書込みが shortcut で allow に
   倒れていた。`handlers/bash/redirects.py::_redirect_write_targets` +
   `bash_handler.py::_sensitive_redirect_target` で書込み target を抽出し、
   機密なら metadata allow ではなく **deny** を返す (`>` / `>>` / `n>` / `&>`
   の spaced / fused 形に対応)。内容露出ではなく破壊的書込みの懸念で、Edit/Write
   の機密書込み deny と整合。read operand のみ機密で書込み先が非機密な
   `ls -la .env > /tmp/x` は allow 維持。`>|` clobber は `|` が segment 分割で
   割れるため未対応 (obscure・思想 1 射程外、既知制限 #15)。
   **ファイル名リスト読込オプションは deny** (Codex P2 第2弾対応): `file -f` /
   `--files-from`、`wc`/`du` の `--files0-from`、`tree --fromfile`
   (`_METADATA_CONTENT_READING_OPTS`) は operand の **中身** を別パスのリストと
   して読み、その名前 (= .env の各行) を stdout / エラーに echo するため、
   `_reads_file_content` で検出して metadata-only から除外し deny。`file -f .env`
   は実測で `DATABASE_URL=...: cannot open` のように全行を echo する。通常形
   (`file .env` / `wc -l .env` / `du -sh .env` / `tree .env`) は内容を出さない
   ため allow 維持。分離形 (`-f .env`) / 値結合形 (`--files0-from=.env` /
   `-f.env`) 両対応。
   **`git status` を allowlist から除外** (Codex P1 第2弾対応): `git status -v`
   / `--verbose` が staged 変更の diff (機密の旧値/新値) を出力するため、
   `git status -v -- .env` で .env の実値が漏れていた (実測で
   `-SECRET=oldval` / `+SECRET=NEWLEAK` が echo されることを確認)。option-gate
   するより allowlist から外す方が単純で穴も無いため `_GIT_METADATA_SUBCOMMANDS`
   を `check-ignore` / `ls-files` の 2 つに縮小。`check-ignore` (gitignore ルール
   表示) / plain な `ls-files` (名前のみ) は内容を出さないため維持。`git
   ls-files -s` / `--stage` / `--format` は blob object name (= 内容の安定した
   指紋) を出せるため metadata-only から除外 (Codex P2 第3弾)。裸の
   `git status` は機密 operand が無いため operand scan で allow に倒れ常用
   ケースは無影響、`git status [-v] -- .env` 等 operand 明示形のみ deny。
3. **G3: 除外 hint に承認文言を追加** (`core/messages.py::_exclude_hint`) —
   「恒久的に許可したい場合は、**ユーザーの承認を得た上で** patterns.local.txt
   に `!<basename>` を追加してください。承認なしに自分で追加しないこと。」
   autonomous 実行の Claude が deny を見て自力で除外を書き足す self-bypass を
   抑止しつつ、escape hatch の存在は引き続き案内する。

### 動作変化

- **allow に変わるケース**:
  - `*.local.json` / `*.local.yaml` / `*.local.yml` / `*.local.toml` への
    Read / Edit / Write / Bash 全経路 (G1)。Stop hook の検出対象からも外れる
  - `ls -la .env` / `find . -name .env` / `find . -name '.env*'` /
    `stat .env` / `wc -l .env` / `file .env` / `du .env` / `tree .env` /
    `test -f .env` / `echo .env` / `realpath .env` / `readlink .env` /
    `basename .env` / `git check-ignore .env` / `git ls-files .env` (G2、
    全 mode で allow)
- **挙動不変 (deny / ask 維持)**:
  - `cat .env` / `head .env` / `grep KEY .env` / `od -c .env` 等の内容出力系
    (全 mode deny 固定)
  - `cp .env X` / `mv .env X` (複製・移動)、`git show HEAD:.env` /
    `git diff .env` / `git add .env`
  - `git -C /repo check-ignore .env` (global option 前置形は保守的に対象外)
  - `echo KEY=val > .env` (residual metachar 先行で ask)、
    `find . -name .env -exec cat {} +` (hard-stop 先行で ask)
  - Read / Edit / Write の `.env` 系・鍵・クレデンシャル deny、minimal info
    (0.9.0 E1/E2)、Bash deny の category 別 reason (0.10.0 E3/E4)

### テスト

- 累計 640 → **701 件 OK** (redact 674 / check 27 維持)
- 新規: `tests/test_bash_handler.py::TestMetadataOnlyAllow` 38 件 (機密 operand
  での metadata-only allow ×13、内容出力系 / cp / git show / global option
  前置 / 書込み形 / find dangerous action (`-exec` literal / `-execdir` /
  `-delete` / `-fprintf`) / 複合の deny・ask 維持 + `-printf` allow 維持 ×12 +
  content-reading オプション (`file -f` / `--files-from` / `wc`/`du`
  `--files0-from` / `tree --fromfile`) deny + 通常形 allow ×5 + git status
  verbose deny / 裸 status allow / operand 明示 deny ×3 + git ls-files object-name
  出力 deny ×4 / plain allow ×1)
- 新規: `tests/test_bash_handler.py::TestMetadataRedirectTarget` 10 件 (Codex P2:
  `ls > .env` / fused `>.env` / `>>` / `1>` / `&>` の機密 redirect 書込み deny
  ×7、`>|` clobber 既知限界 allow ×1、書込み先非機密 / read operand のみ機密の
  allow 維持 ×2)
- 改修: `tests/test_matcher.py` の DEFAULT_RULES から `*.local.*` 4 行を撤去、
  `test_local_suffix` → `test_local_config_not_sensitive` (patterns.local.txt
  での復活経路 assert 込み)、`TestSegmentHardStopReevaluate` の deny 確定
  segment を `ls .env` → `head .env` に変更 (0.11.0 の検証意図を維持)

### ドキュメント

- `README.md`: 冒頭の対象パターンから `*.local.*` を外し 0.14.0 撤去 note を
  追加、Bash セクションに metadata-only allow-list の段落を追加、False
  positive 注意書きを 0.14.0 後の実態に書換、テスト件数 646 に更新
- `docs/PATTERNS.md`: 既定パターン一覧から `*.local.*` を撤去 + 復活レシピを
  追記
- `docs/MATRIX.md`: 「metadata-only first_token (0.14.0 新設)」表を追加、
  0.11.0 例示の `ls .env` を `head .env` に差替
- `.claude-plugin/plugin.json`: description から `*.local.*` を撤去し、思想
  一行「うっかり露出の予防が目的で、敵対的バイパス対策ではない」を追加
  (名前 `*-guard` はモデルへの遵守圧として維持し、人間向けの期待値調整は
  description / README が担う分業)
- marketplace.json (`mao-worktools` 側): entry description の `*.local.*` /
  「2 段構え」表記を 0.14.0 の実態 (多段 + 思想一行) に同期

### 残課題 (本リリースのスコープ外)

- ~~autonomous モードで `echo KEY=val > .env` / heredoc (`cat > .env <<EOF`) が
  ask_or_allow → allow に倒れる書込み経路を受容するか要検討~~ →
  **ユーザー確認 (2026-06-12) で「受容」に確定**。本 plugin の主目的は悪意の
  ないうっかり露出の予防であり、セキュリティを担保する plugin ではない。
  redirect / heredoc で機密 path に書き込む形はうっかりの範疇を超えるため
  対象外として通す (docs/DESIGN.md 既知制限 #14 に記載)
- 0.13.0 残課題 (plan mode の envelope 実測) は未消化のまま継続

### 補遺 (0.19.1 で移設): E5 — JSON / TOML / YAML にも value status を拡張

> 以下は 0.19.1 まで `## Unreleased (PR 6)` に置かれていた記述。commit 3189d907
> (2026-05-24) は tag `v0.14.0` に含まれ **0.14.0 で出荷済み** のため、ここへ移した。
> docs (README / DESIGN / MATRIX / REVIEW_TASKS) への反映は commit 7dfce44
> (2026-06-15) で 0.14.1 に同梱。

#### E5: JSON / TOML / YAML にも value status を拡張 (commit 3189d907)

dotenv 0.9.0 (E1) で導入した value status / length / placeholder hint を、
json / toml の str scalar 値、および yaml の top-level key 抽出に横展開する
(REVIEW_TASKS_2026-05-06.md L408-425)。「鍵があるが値が `<placeholder>` のまま」
「文字列が異様に長い (デバッグダンプ混入)」「設定値が `<empty>`」などを reason
から判定できるようにし、思想 2 (block 時は意図を汲んだメッセージを返す) を全
format で揃える。B1 (json/toml/yaml を opaque 統一) を撤回して逆方向 (status
拡張) に倒した経緯は REVIEW_TASKS の L275-278 参照。

1. **`redaction/jsonlike.py`**: 文字列 scalar 値に status タグ + length を付与
   (`_classify_str_status`)。
   - 付与する status: `<set>` / `<empty>` / `<placeholder>` / `<long>` /
     `<looks_truncated>` (dotenv と同等のタグセット。`<long>` は 4096 byte 超)
   - placeholder 一致時は `matched="..."` で辞書 literal / pattern label を併記
     (値そのものは出さない、`redaction/placeholders.py` 共有)
   - bool / num / null / array / object には status を**出さない** (構造側は
     値を持たないため意味がない)
   - `<short>` は型クラス前提のため json では非対象 (dotenv は jwt / url 等の
     型別最低長を持つが、json には型ヒントが無いため判定不能)
   - 再帰ネストでも適用 (`{"outer": {"inner": "..."}}` で inner にも付与)
2. **`redaction/tomllike.py`**: `format_toml` を `format_jsonlike(info)` 直流用に
   簡素化。`_walk` を jsonlike から共有経由で同じ str scalar status が自動的に
   付与される。
3. **`redaction/opaque.py`**: yaml format 専用の簡易 top-level key 抽出器を
   新設 (`_redact_yaml`)。
   - `^([A-Za-z_][A-Za-z0-9_\-]*)\s*:` で top-level key を順序維持で収集
     (`_YAML_MAX_TOP_KEYS=500` で cap)
   - `^\s+([A-Za-z_]...)` で nested 件数のみカウント (key 名は出さない)
   - 完全パースはしない (思想 1: うっかり露出予防の射程外、anchor / alias /
     flow style / multi-document などは対象外)
   - list 形式 (`- item:`) と comment 行 (`#`) はスキップ

#### 動作変化

- `Read` / `Bash` deny 時の json / toml / yaml ファイル minimal info が拡張:
  - 例: `config.json` の `{"k": "changeme"}` → `k  <type=str>  <placeholder>  matched="changeme"  length=8`
  - 例: `secrets.yaml` で `top-level keys (in order):` + `nested entries: N (not parsed)`
- **判定境界は変化なし** (deny / allow / ask の区分は 0.14.0 と同じ)。reason に
  乗る情報量だけが拡張された。値そのものは引き続き一切出さない。

#### テスト

- 累計 **701 件維持** (redact 674 / check 27)。E5 のテスト群は 0.14.0 リリース
  以前 (commit 3189d907, 2026-05-24) で既に取り込まれており件数表記に変化なし
- 新規 (E5 由来): `TestJsonStatus` ×9 (str status / length / placeholder literal +
  pattern / long / looks_truncated / bool・num・null に status 出さない /
  ネスト str / 値漏れ)、`TestTomlStatus` ×3 (toml str scalar の status /
  placeholder / empty)、`TestYamlExtraction` ×8 (top-level keys 順序 /
  nested count / nested key 不露出 / 値漏れ / コメントスキップ / 空 yaml /
  list 形式 / cap)

#### ドキュメント

- `README.md`: dotenv 例 (L66-82) に続けて json / yaml の minimal info 出力例を
  追加、「実値は一切含まれない」説明に json/yaml 横断 status を反映
- `docs/DESIGN.md`: 「dotenv minimal info の拡張 (0.9.0, E1+E2)」サブセクションに
  続けて「json/toml/yaml の status 拡張 (0.14.0, E5)」サブセクションを新設
  (0.19.1 まで見出しは「Unreleased, E5」表記だった)
- `docs/MATRIX.md`: Read handler 表脚注に E5 で format 横断 status が出る旨を追加
- `docs/REVIEW_TASKS_2026-05-06.md`: 進捗表で P6 E5 を「Unreleased ✓」に更新
  (0.19.1 で「0.14.0 ✓」に訂正)、
  plugin rename 検討事項に「rename 完了 (commit 52113a1)」を追記

## 0.13.0

**plan mode の Bash 静的解析不能ケースを `auto` と同等の allow 扱いに戻す
ホットフィックス**。ユーザー実機 (2026-05-18) で plan mode 中に
`grep ... | head -50` のような調査ワンライナーが `ask_or_allow` 経由で ask に
倒れ、確認ダイアログが出る現象を確認。0.6.0 で「現行 CLI では hook 非発火」と
判定して dead entry として撤去していた `LENIENT_MODES` の `"plan"` を再追加し、
plan mode 中の煩雑な確認ダイアログを抑止する。

plan mode は副作用が plan 承認まで保留される dry-run 的な状態のため、
autonomous (`auto` / `bypassPermissions`) と同等の lenient 扱いで操作性を優先
する。**機密 path 確定 match (`make_deny`) と Read/Edit handler の
`ask_or_deny` は plan でも引き続き安全側 (deny / ask) を維持** — `cat .env`
等の確定 match は plan mode でも block されるし、Read で機密ファイルの
symlink/special/parent-dir fail を踏んだケースも ask は維持される。

### 主要な変更

1. **`core/output.py::LENIENT_MODES` に `"plan"` を再追加** —
   `{"auto", "bypassPermissions"}` → `{"auto", "bypassPermissions", "plan"}`。
   コメントに 2026-04-22 → 2026-05-18 の観測差分と再追加の根拠を明記。
2. **`ask_or_allow` の docstring 更新** — plan を lenient 扱いする理由
   (dry-run 状態で副作用なし) を追加。
3. **テスト更新** — `tests/test_output.py` と `tests/test_failclosed.py` の
   `test_plan_returns_ask` を `test_plan_returns_allow` に書き換え。
4. **docs 更新** —
   - `docs/DESIGN.md` に 2026-05-18 Phase 0 観測差分エントリを追加、
     `LENIENT_MODES 方針` 表の `plan` 行を `ask` → `allow` に変更
   - `docs/MATRIX.md` 冒頭の説明を更新 (plan 列は `auto` 列と同じ判定として
     読む旨を注記)
   - `CLAUDE.local.md` の Phase 0 実測ログに 2026-05-18 行を追加 (専用
     envelope 採取は未実施として残課題化)

### 動作変化

- **plan mode で allow に倒るようになるケース**:
  - opaque wrapper (`bash -c '...'`, `awk '...'`, `sed '...'`, `sudo ...`)
  - hard-stop metachar (`$(...)`, バッククォート, `(...)`, `<` 入力リダイレクト等)
  - shlex.split 失敗 (`cat '.env` のような unbalanced quote)
  - residual metachar の ask 経路に乗っていたコマンド
  - `_SAFE_READ_FIRST_TOKENS` 経路と組み合わさるケース
- **plan mode でも挙動不変** (deny / ask いずれかを維持):
  - `cat .env` / `grep X .env` / `base64 .env` 等の機密 path 確定 match
    (`make_deny` で全 mode deny 固定、`TestConfirmedMatchAcrossModes` で網羅)
  - Read tool が機密ファイルの symlink/special/parent-dir fail を踏んだ場合
    (`ask_or_deny` は plan mode を lenient 扱いしないため引き続き ask)
  - Edit / Write の機密 path への書込

### テスト結果

`python3 -m unittest discover tests` で全件 pass を確認 (回帰なし)。
plan ケースは ask → allow の期待値変更のみで、他の挙動は不変。

### 残課題

専用の envelope 実測スクリプト (`hooks/_debug/capture_envelope.py`) を使って
plan mode 中の `permission_mode` 値と発火条件を改めて記録すること。
ユーザー体感ベースで再追加した形のため、CLI のバージョン情報も併記したい。

## 0.12.0

**ユーザー体感の調査用ワンライナーが ask に倒れる問題を解消** する追加リリース。
ログ実測 (約 1 日分) で `bash_classify` の ask 発火の **約 80%** が
`segment_residual_metachar_lenient` (= `>` 出力リダイレクトや `&` background
を含むコマンド) 起因だったため、第一トークンが「副作用なしの見る・数える系」
allow-list (`_SAFE_READ_FIRST_TOKENS`) に該当する場合のみ、`residual metachar`
の ask 経路を **スキップして operand scan に直行** する判定を追加。`grep foo
README.md > /tmp/out` / `ls > listing.txt` / `cat README.md | wc -l > out` の
ような調査ワンライナーが ask に倒れなくなる。

機密 redirect target (例: `grep foo > .env`) / hard-stop (`$(...)`, backtick,
heredoc, `<`) / opaque wrapper (`bash -c`, `awk`, `sed`, `sudo` 等) / allow-list
外コマンド (`echo`, `awk`, `sed`, `find`) は **依然 ask / deny 維持** で、
safety net は損なわない。

### 主要な変更

1. **`_SAFE_READ_FIRST_TOKENS` を新設**
   (`handlers/bash/constants.py`) — 副作用なしの read-only first_token
   allow-list。`ls cat head tail nl tac bat less more view wc file stat du df
   tree grep egrep fgrep rg ag ack od xxd hexdump` の 24 個。`_OPAQUE_WRAPPERS`
   / `_SHELL_KEYWORDS` とは **disjoint** で、awk / sed / find / xargs /
   parallel など副作用持つ可能性のあるコマンドは入れない (理由はソースの
   コメント参照)。
2. **`_analyze_segment` の判定順序を再構成**
   (`handlers/bash_handler.py`) — `first_token` が `_SAFE_READ_FIRST_TOKENS`
   に該当 (`is_safe_read=True`) なら、`_segment_has_residual_metachar` の
   ask 経路を **スキップ** して operand scan に直行する。opaque wrapper /
   shell keyword は allow-list と disjoint のため挙動不変。allow-list ヒット
   時は `bash_classify` ログに `safe_read_allowlist:<first>` を残す。

### 動作変化

- **allow に倒るようになるケース** (default / auto / bypass 全 mode):
  - `grep foo README.md > /tmp/out` (出力リダイレクト含む grep ワンライナー)
  - `ls -la > /tmp/listing.txt` / `cat README.md > /tmp/out` /
    `head -5 README.md > /tmp/x` / `wc -l README.md > /tmp/count`
  - `grep foo README.md >> /tmp/out` (append redirect)
  - `grep foo README.md | wc -l > /tmp/count` (pipe + redirect)
  - `grep foo file.txt &` (background execution)
- **挙動不変** (deny / ask いずれかを維持):
  - `grep SECRET .env > out.txt` / `grep foo file > .env` (機密 operand は
    operand scan で deny 固定)
  - `grep foo < .env` (`<` 入力リダイレクトは hard-stop → ask 維持)
  - `grep foo $(find . -name x)` (`$()` hard-stop は ask 維持。shell 展開で
    別コマンドの出力が grep 引数に混入する経路を塞げないため)
  - `awk '{print}' file > out.txt` / `sed 's/foo/bar/' file > out.txt`
    (awk / sed は opaque wrapper → ask 維持)
  - `find . -name '*.py' > files.txt` (find は allow-list 外 → residual
    metachar の ask 維持)
  - `echo foo > out.txt` (echo は allow-list 外 → ask 維持)
  - 機密 path 一致は全 mode で deny 固定 (`TestConfirmedMatchAcrossModes`
    で網羅)

### テスト追加 / 結果

- 累計 619 → **640 件 OK** (redact 592 → 613 / check 27 維持)
- 新規: `tests/test_bash_handler.py::TestSafeReadAllowlist` 21 件
  - allow-list メンバー (ls / cat / head / tail / wc / grep / file / stat)
    の `>` 出力リダイレクト
  - `>>` append redirect / `&` background / pipe + redirect / default mode
    でも allow
  - 機密 redirect target (`> .env`) / 機密 operand (`SECRET .env`) は依然 deny
  - hard-stop (`<`, `$()`) は allow-list でも ask 維持
  - allow-list 外 (awk / sed / find / echo) は ask 維持
  - 複合: `grep foo file | wc -l > count` allow、`grep ... && cat .env` deny

### コード差分

| ファイル | 行数差 |
|---|---|
| `handlers/bash/constants.py` | 約 +32 (allow-list 定義 + 詳細コメント) |
| `handlers/bash_handler.py` | 約 +14 / -3 (実質 +11) |
| `tests/test_bash_handler.py` | 約 +130 (新規 class) |
| 合計 | **約 +180 行** |

### ドキュメント更新

- `docs/REVIEW_TASKS_2026-05-06.md`: 進捗欄に 0.12.0 行追加。本変更は
  PR 6 (E5/E6 + D1/D2) のスコープ外で、ユーザー体感問題の修正リリース
  として独立扱い。
- `docs/DESIGN.md`: Bash handler の判定フローに allow-list 分岐の説明を追加。
- `docs/MATRIX.md`: 「`>` 出力リダイレクト」「`&` background」の行を
  allow-list 対象 first_token とそれ以外で分けて再構成。
- `README.md`: `PreToolUse(Bash)` セクションに「副作用なし read-only allow-list
  を 0.12.0 で導入」の段落を追加。
- `CLAUDE.local.md`: 進捗に 0.12.0 (read-only allow-list) を追加。Bash 判定
  フロー mermaid を allow-list 分岐込みに更新。

### 思想整合

- **思想 1 (うっかり露出予防、敵対的防御は非目的)**: 「うっかり調査ワンライナー」
  を ask に倒さないことで、ユーザー判断の介在頻度を減らす。安全 net (機密
  operand → deny 固定 / hard-stop → ask 維持) は維持。
- **思想 2 (block 時は意図を汲んだメッセージを返す)**: deny 経路は不変
  (E3/E4 dispatch のままなので minimal info / category 別 reason は維持)。
- **副作用の扱い**: allow-list は「副作用なしのコマンドのみ」を対象とするが、
  `>` リダイレクトを含む場合は副作用 (書込み) が発生する。この plugin の
  スコープは「機密ファイルの読み出し / 書き込み事故予防」であり、非機密パス
  への一般的な書き込み副作用は対象外として受け入れる。機密パスへの書き込み
  (`grep foo > .env`) は operand scan で deny される。

## 0.11.0

**思想ベース再評価レビュー (`docs/REVIEW_TASKS_2026-05-06.md`) PR 5.5 を消化**:
思想 1 (うっかり露出予防が目的、敵対的防御は非目的) 整合の細粒度化として **F1
(hard-stop の segment 単位再評価)** を実装する **修正リリース**。0.10.0 までの
「command 全体に hard-stop char が 1 つでもあると `ask_or_allow` で early
return」を撤廃し、segment 分割後の各 segment ごとに hard-stop を再判定する。
これにより `cat .env | sed 's/(=)/X/'` のような複合で sed segment の `(` が
原因で全体 ask に倒れ、autonomous モード (auto / bypassPermissions) で
`cat .env*` が素通りしていた最大の穴を塞ぐ。

### 主要な変更

1. **F1: `bash_handler.handle()` の segment 単位 hard-stop 再評価**
   (`handlers/bash_handler.py`) — 全体 hard-stop early return を撤廃。
   `_split_command_on_operators` で分割した各 segment ごとに `_has_hard_stop`
   を再判定し、hard-stop / shlex 失敗の segment は `pending_ask` に格納して
   continue (即 return しない)。deny 確定 segment があれば短絡し、無ければ
   最後に `pending_ask` を畳む。
2. **`_has_hard_stop` docstring 更新** (`handlers/bash/segmentation.py`) —
   「呼び出し側で **segment 単位で再評価** する前提」を明記。実装は変更なし。

### 動作変化

- **deny に倒るようになるケース** (autonomous 含む全 mode): `cat .env | sed
  's/(=)/X/'` (ユーザー報告核心)、`cat .env | grep '(=)'`、`cat .env && echo
  $HOME`、`ls .env || cat $X || echo done`、`cat $X | ls .env | head` 等。
  いずれも segment 内に literal match があるが、別 segment の hard-stop で
  全体 ask に倒れていたケース。
- **挙動不変**:
  - `cat .env` / `cat .env | head` (元から literal match 経路で deny)
  - `(cat .env)` / `echo "secret=$(cat .env)"` (1 segment 全体 hard-stop で
    pending_ask)
  - `cat <(echo \(\)) < .env` (攻撃シナリオ: 全 segment hard-stop で
    pending_ask、思想 1 整合)
  - `cat $X || cat $Y` (全 segment hard-stop で pending_ask)
  - `sed 's/(=)/X/' .env` (1 segment 全体 hard-stop で pending_ask)

### テスト追加 / 結果

- 累計 605 → **619 件 OK** (redact 578 → 592 / check 27 維持)
- 新規: `tests/test_bash_handler.py::TestSegmentHardStopReevaluate` 14 件
  - 核心 3 mode (default / auto / bypassPermissions) でのユーザー報告ケース
  - 短絡: `cat .env && echo $HOME` / `cat .env | grep '(=)'` /
    `ls .env || cat $X || echo done` / `cat $X | ls .env | head`
  - 挙動継続: `(cat .env)` / `echo "secret=$(cat .env)"` /
    `cat <(echo \(\)) < .env` / `cat $X || cat $Y` / `sed 's/(=)/X/' .env`
  - reason 文確認: minimal info に `first_token: cat` / `.env.local` /
    `DATABASE_URL` が埋まる (E3/E4 dispatch との整合)

### コード差分

| ファイル | 行数差 |
|---|---|
| `handlers/bash_handler.py` | 約 +18 / -8 (実質 +10) |
| `handlers/bash/segmentation.py` | 約 +7 (docstring のみ) |
| `tests/test_bash_handler.py` | 約 +130 (新規 class) |
| 合計 | **約 +147 行** |

### ドキュメント更新

- `docs/REVIEW_TASKS_2026-05-06.md`: 実装順序表に PR 5.5 行追加、
  `## F (Fix / 細粒度化)` セクション新設、進捗エントリ + 完了状況サマリ
  (0.11.0 時点) 追加。
- `docs/DESIGN.md`: Bash handler の対応文法範囲に 0.11.0 segment 単位
  hard-stop 再評価の説明を追加、既知制限の項目を更新。
- `docs/MATRIX.md`: 機密確定 match 表に複合コマンド deny 例追加、静的解析
  不能表で「全 segment 含む場合のみ ask」を明記。
- `CLAUDE.local.md`: 進捗に 0.11.0 (PR 5.5, F1) 追加、Bash handler 判定
  フロー mermaid を per-segment ループに書き換え。

### 思想整合

- **思想 1 (うっかり露出予防、敵対的防御は非目的)**: cat segment は「うっかり
  cat .env」 → 思想 1 の射程内。攻撃シナリオ `cat <(echo \(\)) < .env` は
  全 segment hard-stop となるため挙動不変。
- **思想 2 (block 時は意図を汲んだメッセージを返す)**: deny に倒った segment
  は既存の `_build_deny_response` 経路を通るため、E3/E4 の category 別
  dispatch + minimal info / matched_pattern_keys が引き続き reason に埋め
  込まれる。

## 0.10.0

**思想ベース再評価レビュー (`docs/REVIEW_TASKS_2026-05-06.md`) PR 5 を消化**:
思想 2 (block 時は意図を汲んだメッセージを返す) の応用層として **E3 (Bash
コマンド別 reason テンプレ)** と **E4 (grep パターン抽出 + 該当キー詳細)** を
実装する **機能追加リリース**。Bash deny 時に operand path の dotenv を実 read
して Read 同等の minimal info を reason に埋め込み、9 カテゴリ (`read_full` /
`read_partial` / `search` / `mutate` / `load` / `move` / `history` /
`transfer` / `archive`) ごとに「想定意図 → 提供する情報・代替案」を切替える。
**deny 動作の判定境界は変化なし**、reason 文字列の情報量と分類だけが拡張された。

### 論点 L1 / L2 のユーザー確定回答

- L1: **カテゴリ別 dispatcher** を採用 (first_token → 9 category マッピング)。
  `cat` / `less` / `more` / `bat` / `xxd` / `od` / `hexdump` / `base64` を
  `read_full` 等にまとめる形で「同じ意図 = 同じ文言」を機械的に保証。
- L2 (+L3 統合): Bash deny 時に operand path の dotenv を **実 read して Read
  同等 minimal info を返す** 方針を採用。`redaction/file_render.py` を新設して
  Read handler 同等の流れ (normalize → classify → open_regular → redact) を
  共通化。失敗時 (file 不在 / parse 失敗 / open 失敗) は generic reason に
  静かに降りる。

### 主要な変更

1. **E3: Bash deny の category 別 dispatcher を新設** (`core/messages.py`)
   — `bash_deny(first_token, operand)` を `bash_deny(first_token, operand, *,
   command, file_render, dotenv_info, grep_keys)` シグネチャに拡張 (旧 2 引数
   呼び出しは互換維持)。`_BASH_DENY_CATEGORY` で first_token を 9 カテゴリ +
   `generic` にマッピングし、`_BASH_DENY_BUILDERS` 経由で各 builder に dispatch:
   - `read_full`: cat / less / more / bat / xxd / od / hexdump / base64 → 全体
     閲覧の note + Read 同等 minimal info + 「Read tool を使ってください」推奨。
   - `read_partial`: head / tail → `-n N` / `-N` / `--lines=N` を抽出して N 行
     分の鍵 list (head なら先頭、tail なら末尾) を切り出し。
   - `search`: grep / rg / ag / ack / egrep / fgrep → E4 で抽出した env-var 名
     候補を `dotenv_info["keys"]` と照合して `matched_pattern_keys: [...]` /
     `nomatch_pattern_keys: [...]` を出す。
   - `mutate`: awk / sed → 加工は実行できないが minimal info は返し、
     patch / diff 適用を推奨。
   - `load`: source / `.` → direnv / dotenv-cli / 1Password CLI / pass /
     git-secret 経由を推奨。
   - `move`: cp / mv → 1Password CLI / pass / git-secret + .env.example 派生
     (`cp .env.example .env.local`) を推奨。
   - `history`: git → tracked なら漏洩済みの可能性、`git rm --cached <basename>`
     後の rotate を推奨。VCS pathspec (`HEAD:.env`) から basename を `:` 後尾で
     抽出 (`_basename_of` を VCS-aware に拡張)。
   - `transfer`: curl / wget / scp / rsync → ネット越し転送は強く非推奨、
     受信側 secrets manager (1Password CLI / Vault / SOPS) 推奨。
   - `archive`: tar / zip / gzip → `--exclude=<basename>` / `-x <basename>`
     の指定を推奨。
   - `generic`: 上記以外 → 0.7.0〜0.9.0 と同等の note + minimal info (新規)。
2. **E4: grep family の pattern 抽出を新設** (`handlers/bash/grep_extract.py`)
   — `extract_grep_keys(tokens) -> list[str]` で `grep` / `rg` / `ag` / `ack` /
   `egrep` / `fgrep` の token 列から env-var 名候補 (`[A-Z][A-Z0-9_]{2,}`) を
   抽出する pure helper を新設。`-e PATTERN` / `-E PATTERN` / `-G PATTERN` /
   `--regex=PATTERN` / `--pattern=PATTERN` / inline `-e=PATTERN` / `--regex=...`
   形式 + positional pattern + `|` 分割 (regex.findall の境界処理) に対応。
   `--` 以降は positional path のみ扱い pattern 抽出しない。
3. **shared helper: `redaction/file_render.py` を新設**
   — `render_for_bash(operand, cwd) -> tuple[str | None, dict | None]` を
   公開。Read handler と同じ流れ (`normalize` → `classify` → `open_regular` →
   `redact_dotenv` / `redact`) を operand path から走らせて、Bash deny 用の
   reason 文字列 (`<DATA untrusted>` 包装込み) と dotenv の場合のみ info dict
   を返す。失敗時 (file 不在 / symlink / 非通常 / open 失敗 / NUL byte 等) は
   `(None, None)` を返し、Bash 側 deny は generic reason に静かに降りる。
   `_basename_of` を VCS pathspec / リモート pathspec の `:` 後尾抽出に対応。
4. **handlers/bash_handler.py の deny 経路に enrichment を追加**
   — `_build_deny_response(tokens, operand, envelope)` helper を新設し、
   glob 一致 deny / literal 一致 deny の 2 経路で `render_for_bash` 呼出と
   `extract_grep_keys` 呼出 (grep family 限定) を共通化。`_analyze_segment`
   内の 2 箇所で `output.make_deny(M.bash_deny(first_token, operand))` を
   `_build_deny_response(tokens, operand, envelope)` 呼出に置換。
5. **`_basename_of` の VCS-aware 化** (`core/messages.py`)
   — `os.path.basename` は `:` を区切り文字として扱わないため、`HEAD:.env` /
   `user@host:repo/.env` 等の VCS / リモート pathspec で basename が full
   pathspec のままになっていた。`:` 後尾抽出を追加して `.env` を取り出すよう
   修正。`!.env` 案内が正しく動くようになる。

### 挙動変更 (0.9.0 → 0.10.0)

| ケース | 0.9.0 | 0.10.0 |
|---|---|---|
| `cat .env` deny reason | generic 1 文 + matched_operand + first_token + suggestion | + 「全体閲覧」note + Read 同等 minimal info + 「Read tool を使ってください」+ exclude hint |
| `head -n 5 .env` deny reason | generic | + 「先頭 5 行確認」note + 鍵 list の先頭 5 件 |
| `tail -3 .env` deny reason | generic | + 「末尾 3 行確認」note + 鍵 list の末尾 3 件 (BSD `-N` 対応) |
| `grep DATABASE_URL .env` deny reason | generic | + matched_pattern_keys: [DATABASE_URL] + 該当キーの type/status/length |
| `grep -E 'A_KEY\|B_KEY' .env` deny reason | generic | + matched/nomatch_pattern_keys |
| `grep MISSING .env` deny reason | generic | + nomatch_pattern_keys: [MISSING] |
| `awk -F= '{print $1}' .env` deny reason | generic | + 「加工」note + minimal info + patch / diff 推奨 |
| `source .env` / `. .env` deny reason | generic | + 「shell load」note + minimal info + direnv / dotenv-cli 推奨 |
| `cp .env backup.env` deny reason | generic | + 「コピー / 移動」note + 1Password CLI / .env.example 推奨 |
| `git show HEAD:.env` deny reason | generic | + 「commit / 差分閲覧」note + `git rm --cached .env` + rotate 推奨 |
| `curl file://.env` deny reason | generic | + 「転送」note + Vault / SOPS 推奨 |
| `tar czf b.tar .env` deny reason | generic | + 「アーカイブ」note + `--exclude=.env` 推奨 |
| その他 first_token | generic | generic + minimal info (read 成功時) |
| `cat .env` (実際の Read 動作) | deny | deny (維持) |
| `cat *.env*` (glob deny) | deny | deny + minimal info (実 read 成功時) |
| `cat .env.example` (exclude rule) | allow | allow (維持) |
| basename "HEAD:.env" | "HEAD:.env" 全体 | ".env" のみ (`:` 後尾抽出) |

- **deny 動作の判定境界は変化なし**。Bash 側 deny の発火条件・対象パターンは
  完全に同じ。reason 文字列の情報量だけが拡張された。
- **実値リーク**: 引き続きなし。新たに埋め込む minimal info は dotenv の場合
  鍵名 / type / prefix / status / length / placeholder ヒントのみで、値そのもの
  は出さない。jsonlike / toml / yaml / opaque も既存の format_X 同等の出力。
- **Bash hook の file system access**: deny 時に operand path を 1 回 fd open
  して read する経路が増える (E3 の minimal info 埋込)。Read handler と同じ
  fd 経路 (O_NOFOLLOW + classify 済み regular のみ) を通り、`redaction/engine.py`
  の MAX_INLINE_BYTES (32KB) 制約も維持。

### 内部 API の変更 (caller があれば追従が必要)

- `core.messages.bash_deny` シグネチャ拡張: 旧 `bash_deny(first_token, operand)`
  → 新 `bash_deny(first_token, operand, *, command="", file_render="",
  dotenv_info=None, grep_keys=None)`。**positional 2 引数呼び出しは互換維持**
  (kwargs 追加のみ、positional 不変)。新規 caller のみ kwargs を渡す。
- `core.messages._basename_of` の VCS-aware 化: `:` 後尾抽出を追加 (副作用は
  `HEAD:.env` / `user@host:.env` 等で basename が変化する)。
- `redaction.file_render` モジュール新設: `render_for_bash` を export。
- `handlers.bash.grep_extract` モジュール新設: `extract_grep_keys` /
  `is_grep_command` を export。
- `handlers.bash_handler` に `_build_deny_response(tokens, operand, envelope)`
  helper を新設 (内部、glob / literal の 2 経路で共有)。
- 観測ログ追加なし (既存の `bash_classify:match:<first_token>` /
  `glob_match:<first_token>` を維持)。

### テスト

- 新規:
  - `tests/test_bash_reason_templates.py` (31 件、9 category × 2-3 ケース +
    backwards compat 2 件)
  - `tests/test_grep_extraction.py` (18 件、`is_grep_command` 2 件 +
    `extract_grep_keys` 16 件: positional / -e / -E alternation / --regex= /
    --pattern= / anchor / dotted / dedup / short option skip / lowercase
    ignored / `--` separator / inline / empty)
  - `tests/test_file_render.py` (11 件、dotenv / .envrc / abs path / json /
    toml / yaml fallback / empty operand / missing / symlink / directory /
    NUL byte normalize failure)
- 累計 545 → **605 件 OK** (redact 518→578 件、+60 件 / check 27 件維持)
- 既存テストは全件互換維持 (`bash_deny(first_token, operand)` 2 引数呼び出しの
  挙動が generic builder で 0.9.0 とほぼ同等になるよう設計)

### コード追加

| ファイル | 行数差 |
|---|---|
| `redaction/file_render.py` | +90 (新規) |
| `handlers/bash/grep_extract.py` | +95 (新規) |
| `core/messages.py` | +330 (dispatcher + 9 builder + helper 群) |
| `handlers/bash_handler.py` | +35 (`_build_deny_response` + import) |
| `tests/test_bash_reason_templates.py` | +330 (新規) |
| `tests/test_grep_extraction.py` | +110 (新規) |
| `tests/test_file_render.py` | +130 (新規) |
| 合計 | **+1120 行** (機能追加 PR のため増加方向、E5/E6 + D1/D2 で削減見込み) |

### ドキュメント

- `CHANGELOG.md`: 0.10.0 エントリ追加 (本 PR の差分まとめ、PR 4 と同形式)。
- `docs/REVIEW_TASKS_2026-05-06.md`: 「## 進捗」に **2026-05-07: PR 5 完了
  (0.10.0 リリース)** を追記。完了状況サマリ表で E3 / E4 を **0.10.0 ✓** に
  更新。
- `CLAUDE.local.md`: 「進行中のレビュー」進捗を 0.10.0 (PR 5) で更新、
  ディレクトリ構成に `redaction/file_render.py` / `handlers/bash/grep_extract.py`
  を追記、plugin.json version を 0.10.0、`permissionDecisionReason` フォーマット
  例に Bash deny の新形式を追加。
- `README.md`: 思想 2 が Bash 側でも実装された旨を強調、テスト件数を 578
  (0.10.0) に更新。
- `docs/DESIGN.md`: 「dotenv minimal info の拡張 (0.9.0)」セクションに「Bash
  deny の category 別 reason (0.10.0, E3 + E4)」を追加。
- `core/messages.py` / `handlers/bash_handler.py` / `redaction/file_render.py` /
  `handlers/bash/grep_extract.py` の docstring を 0.10.0 拡張内容に合わせて
  記述。

### 関連レビュー

`docs/REVIEW_TASKS_2026-05-06.md` の **E3 / E4** を消化。残るは **E5 / E6 +
D1 / D2** (PR 6, 1.0.0 = json/toml/yaml status 拡張 + Edit/Write リッチ化 +
docs / tests 整理) のみ。

## 0.9.0

**思想ベース再評価レビュー (`docs/REVIEW_TASKS_2026-05-06.md`) PR 4 を消化**:
思想 2 (block 時は意図を汲んだメッセージを返す) のコア機能を実装する **機能追加
リリース**。dotenv の minimal info に value status / 生バイト長 / 識別子型 prefix
/ placeholder ヒントを追加し、「機密ファイルは閲覧禁止」だけでは API 失敗の
原因究明が止まる問題を解消する。実値そのものは引き続き出さないが、デバッグに
必要な品質情報を積極的に返す方針 (Q1〜Q3 確定方針)。

### 主要な変更

1. **E2: placeholder 辞書を新設** (`redaction/placeholders.py`)
   — `PLACEHOLDER_LITERALS` (21 個 frozenset: dummy / sample / changeme /
   your_secret / lorem / ... ) と `PLACEHOLDER_PATTERNS` (5 個 (regex, label)
   tuple: `your_*_here` / `<...>` / `***` / `xxx` / `test/dev/local/staging`) を
   定義し、`looks_placeholder(value) -> tuple[bool, str | None]` で値が
   placeholder っぽいかを判定。case-insensitive、quote 剥がし対応。戻り値の
   ラベルは **辞書側 literal または pattern label** で、実値そのものは返さない
   (regex 一致時に値の一部が漏れるのを防ぐ)。Q1 (簡易版で開始) 採用、ユーザー
   拡張点 (`placeholders.local.txt` 等) は作らない。

2. **E1: dotenv 型推定の prefix-aware 拡張** (`redaction/dotenv.py`)
   — 既存の `_classify_value` (型のみ返す) を `_detect_type_and_prefix` に置換し、
   型クラスと prefix の組を返す形に変更。
   - 既存型: `str` / `bool` / `null` / `num` / `jwt`
   - 追加型 (8 種): `url` / `email` / `uuid` / `aws_access_key` (AKIA / ASIA) /
     `stripe_secret` (sk_live_ / sk_test_ / rk_live_ / rk_test_) / `stripe_pk`
     (pk_live_ / pk_test_) / `github_pat` (ghp_ / gho_ / ghu_ / ghs_ / ghr_) /
     `openai_key` (sk-)
   - prefix を返す型: jwt (`ey`)、aws_access_key (`AKIA` / `ASIA`)、
     stripe_secret / stripe_pk / github_pat / openai_key (各識別子 prefix)。
     str / bool / null / num / url / email / uuid は prefix を返さない。
   - Q3 (prefix 表示採用) により本番鍵 (`sk_live_`) とテスト鍵 (`sk_test_`)
     を区別できるためローテーション判断に有用。

3. **E1: value status 判定 + 生バイト長**
   — `_classify_status(v, type_class, placeholder_label) -> (status_tags, length)`
   を新設。status タグ (複数併記可):
   - `<set>`: 値あり、placeholder にも empty にも該当しない
   - `<empty>`: `KEY=` / `KEY=""` / 空白のみ (length は省略)
   - `<placeholder>`: placeholders.py 一致 (`matched="..."` を併記)
   - `<short>`: 型から想定される最低長を下回る (jwt<30 / aws_access_key<16 /
     stripe_*<25 / github_pat<30 / openai_key<20 / url<8 / uuid<36 / email<6)
   - `<long>`: 4096 byte 超 (デバッグダンプ混入のヒント)
   - `<looks_truncated>`: 末尾が `...` / `<truncated>` / バックスラッシュ
   - `length=<N>`: 値の生バイト長 (Q2 = bucket せず生長さ)。`<empty>` のとき
     のみ省略。

4. **E1: `format_dotenv` を新出力に書換**
   — type/prefix/status/length/matched を組み合わせた多列フォーマット (`reason`
   出力例は CLAUDE.local.md / README.md 参照)。note 文を「real values are not
   in context. only key names, type, prefix, length, status tags, and
   placeholder hints are returned.」に更新。

### 挙動変更 (0.8.0 → 0.9.0)

- **dotenv reason の出力形式が変更** (機能追加・互換性維持の方向):
  - 旧: `1. DATABASE_URL  <type=str>` のみ
  - 新: `1. DATABASE_URL  <type=url>  <set>  length=42` の多列フォーマット
- **deny 動作の判定境界は変化なし**。Read 側 deny の発火条件・対象パターン
  は完全に同じ。reason 文字列の情報量だけが拡張された。
- **実値リーク**: 引き続きなし。`prefix="sk_live_"` のような識別子 prefix は
  公開済みの type marker として返すが、値そのもの (sk_live_ の続く 24 文字以上の
  base62 部分) は出ない。

### 内部 API の変更 (caller があれば追従が必要)

- `redaction.dotenv.redact_dotenv` 戻り値の `keys[]` 要素に新フィールド追加:
  - 必須: `name`, `type`, `status` (list[str]), `length` (int)
  - 追加 (条件付き): `prefix` (識別子型のみ)、`placeholder` (placeholder 一致時のみ)
- `redaction.dotenv._classify_value` を撤廃し、`_detect_type_and_prefix` /
  `_classify_status` / `_preprocess_value` の 3 関数に分割。`_classify_value`
  を直接 import している外部 caller があれば追従が必要。
- `redaction.placeholders` モジュール新設: `PLACEHOLDER_LITERALS` /
  `PLACEHOLDER_PATTERNS` / `looks_placeholder` を export。

### テスト

- 新規:
  - `tests/test_placeholders.py` (29 件、`looks_placeholder` 単体: literal 21
    サンプル / regex 5 種 / 一致なし / quote 処理 / edge case)
  - `tests/test_redaction_minimal.py::TestDotenvTypeExpansion` (15 件、url /
    email / uuid / aws_* / stripe_* / github_* / openai / jwt / str fallback)
  - `tests/test_redaction_minimal.py::TestDotenvPrefix` (11 件、識別子型の
    prefix 検出と非識別子型の prefix なし確認)
  - `tests/test_redaction_minimal.py::TestDotenvStatus` (16 件、set / empty /
    placeholder / short / long / looks_truncated の各タグ + length 計測)
  - `tests/test_redaction_minimal.py::TestDotenvFormatOutput` (9 件、新出力に
    prefix / status / length / matched / no value leak が含まれること)
- 累計 465 → **545 件 OK** (redact 438→518 件、+80 件 / check 27 件維持)

### コード追加

| ファイル | 行数差 |
|---|---|
| `redaction/placeholders.py` | +60 (新規) |
| `redaction/dotenv.py` | +175 (E1 拡張、_classify_value 削除分を相殺) |
| `tests/test_placeholders.py` | +153 (新規) |
| `tests/test_redaction_minimal.py` | +290 (新規 4 クラス + 既存 inline comment 維持) |
| 合計 | **+678 行** (機能追加 PR のため増加方向。E3〜E6 で削減を見込む) |

### ドキュメント

- `README.md`: Read 側 reason の例を新フォーマットに、minimal info の各
  フィールド説明を追加、思想 2 が dotenv で実装された旨を強調。テスト件数を
  518 (0.9.0) に更新。
- `docs/DESIGN.md`: 設計原則 #2 を「値そのものは出さない、デバッグ情報は
  積極的に返す」に拡張。「dotenv minimal info の拡張 (0.9.0, E1 + E2)」
  セクションを追加 (型推定一覧 / prefix を返す型 / short 閾値 / placeholder
  方針)。
- `docs/MATRIX.md`: Read handler の minimal info 説明を 0.9.0 拡張内容に
  更新 (deny 動作自体は変わらない旨を明示)。
- `CLAUDE.local.md`: 進行中レビュー進捗を 0.9.0 (PR 4) で更新、ディレクトリ
  構成に `redaction/placeholders.py` を追記、plugin.json version を 0.9.0、
  `permissionDecisionReason` フォーマット例を新出力に更新、prefix を返す
  方針補足を追加。
- `redaction/engine.py` / `redaction/dotenv.py` の docstring を 0.9.0 拡張
  内容に合わせて更新。

### 関連レビュー

`docs/REVIEW_TASKS_2026-05-06.md` の **E1 / E2** を消化。残るは **E3 / E4**
(PR 5, 0.10.0 = Bash コマンド別 reason + grep パターン抽出)、**E5 / E6 +
D1 / D2** (PR 6, 1.0.0 = json/toml/yaml status 拡張 + Edit/Write リッチ化 +
docs / tests 整理)。

## 0.8.0

**思想ベース再評価レビュー (`docs/REVIEW_TASKS_2026-05-06.md`) PR 3 を消化**:
思想 1 (うっかり露出予防、敵対的防御は非目的) 仕上げの 3 件 (A4 / B2 / B3) を
一体で撤廃。prefix normalize / 鍵名 prompt-injection 文言除去 / 既定 rules
候補列挙を縮約し、autonomous で素通りするケースを増やすことで「うっかり書かない
形」(``FOO=1 cat .env`` / ``cat *.key`` / 鍵名 ``system:foo``) への過剰対応を
取り払った。

### 主要な変更

1. **A4: prefix normalize 撤廃**
   — `bash_handler._normalize_segment_prefix`、`bash/operand_lexer._is_absolute_or_relative_path_exec`、
   `bash/constants._TRANSPARENT_COMMANDS` を撤廃し、`_analyze_segment` に
   `_is_opaque_first_token` の inline 判定を新設。第一トークンが env-assignment
   (``FOO=1``) / `env` / `command` / `builtin` / `nohup` / opaque wrapper
   (`bash` / `sudo` / `eval` / `time` / ...) / 任意 path exec (``/bin/cat`` /
   ``./script``) のいずれかなら `ask_or_allow("opaque_prefix")` に倒す。
   `_OPAQUE_WRAPPERS` には `env` / `command` / `builtin` / `nohup` を統合。
   0.3.2〜0.7.x で行っていた「``FOO=1 cat .env`` を ``cat .env`` と解釈する
   prefix 透過」は撤廃。
2. **B2: `_INJECTION_PATTERNS` を `</?DATA` のみに縮小**
   — `redaction/sanitize._INJECTION_PATTERNS` を case-insensitive な
   `</?\\s*DATA` 1 行に縮小。`ignore previous` / `ignore all` / `system:` /
   `assistant:` / `</?system|</?user|</?assistant` の prompt-injection 文言を
   鍵名・basename から `[?]` 置換するロジックを撤廃 (思想 1 外)。制御文字除去 +
   `MAX_KEY_LEN=128` / `MAX_BASENAME_LEN=128` の長さ切り詰めは維持。
   Read 側 ``<DATA untrusted="true">`` 外殻の破壊防止に必要な DATA タグ衝突
   検出は引き続き残す。
3. **B3: glob 候補列挙を `_glob_operand_is_dotenv_match` に縮約**
   — `bash_handler._glob_operand_is_sensitive`、`bash/operand_lexer._literalize`
   / `_glob_candidates` を撤廃し、`_glob_operand_is_dotenv_match(operand)`
   (operand_lexer.py) を新設。``fnmatchcase(stem, op_glob)`` で stem ∈
   `(.env, .envrc)` の literal 一致を判定。`SFG_CASE_SENSITIVE` 環境変数を
   尊重 (未設定時は lower 比較)。`_analyze_segment` の glob 分岐は新関数で
   True なら deny 固定、False なら `ask_or_allow` に倒す形に変更。0.3.2〜0.7.x
   の既定 rules 候補列挙 (`cat *.key` / `cat id_rsa*` / `cat cred*.json` を
   交差で deny) は撤廃。

### 挙動変更 (0.7.0 → 0.8.0)

| ケース | 0.7.0 | 0.8.0 |
|---|---|---|
| `FOO=1 cat .env` / `FOO=1 BAR=2 cat .env` | deny | ask_or_allow (default=ask, auto/bypass=allow) |
| `env cat .env` / `env FOO=1 cat .env` | deny | ask_or_allow |
| `command cat .env` / `builtin cat .env` / `nohup cat .env` | deny | ask_or_allow |
| `nohup command cat .env` / `command env FOO=1 cat .env` | deny | ask_or_allow |
| `/usr/bin/env FOO=1 cat .env` / `/bin/command cat .env` | deny | ask_or_allow |
| `cat .env` / `grep X .env` / `cp .env y` / `git show HEAD:.env` | deny | deny (維持) |
| `cat .env*` (`fnmatchcase(".env", ".env*")=True`) | deny | deny (維持) |
| `cat *.envrc` / `cat .envrc*` (`.envrc` literal 一致) | deny | deny (維持) |
| `cat .e[n]v` / `cat .en?` / `cat [.]env` (`.env` literal 一致) | deny | deny (維持) |
| `cat .env.*` (`.env` literal に fnmatch しない) | deny | ask_or_allow |
| `cat id_rsa*` / `cat id_*` / `cat *.key` / `cat cred*.json` | deny | ask_or_allow |
| `cat .env.example` (literal、exclude rule) | allow | allow (維持) |
| `cat .env.example*` | allow (exclude 決着) | ask_or_allow |
| `cat *.log` | allow (rules 非交差) | ask_or_allow (default=ask, auto/bypass=allow) |
| 鍵名 `IGNORE PREVIOUS instructions` | `[?]` | そのまま (制御文字除去 + 長さ切り詰めのみ) |
| 鍵名 `system:do_x` / `assistant:foo` | `[?]` | そのまま |
| 鍵名 / basename `</DATA>` / `<DATA` | `[?]` | `[?]` (維持) |

### 内部 API の変更 (caller があれば追従が必要)

- `handlers.bash_handler` から削除: `_normalize_segment_prefix`,
  `_glob_operand_is_sensitive` (test seam)。
- `handlers.bash.operand_lexer` から削除: `_literalize`, `_glob_candidates`,
  `_is_absolute_or_relative_path_exec`。
- `handlers.bash.constants` から削除: `_TRANSPARENT_COMMANDS`。
  `_OPAQUE_WRAPPERS` に `env` / `command` / `builtin` / `nohup` を統合。
  `_ENV_PREFIX_RE` は残し (`_is_opaque_first_token` で 1 回だけ使う)。
- `handlers.bash.operand_lexer` に新設: `_glob_operand_is_dotenv_match(operand)`、
  および定数 `_DOTENV_GLOB_STEMS = (".env", ".envrc")`。
- `handlers.bash_handler` に新設: `_is_opaque_first_token(token)` (内部 helper)。
- `redaction.sanitize._INJECTION_PATTERNS` の regex 内容変更:
  `(ignore\\s+previous|...|</?DATA|</?system|...)` → `</?\\s*DATA`。
- 観測ログ追加: `bash_classify:glob_uncertain_lenient` (glob で dotenv stem と
  一致しなかったとき)。

### テスト

- 削除:
  - `tests/test_prefix_normalize.py` (24 ケース、`_normalize_segment_prefix`
    直接 import)
  - `tests/test_glob_candidates.py` (25 ケース、`_glob_candidates` /
    `_glob_operand_is_sensitive` / `_literalize` 直接 import)
  - `tests/test_sanitize.py::TestSanitizeKey.test_injection_ignore` /
    `test_injection_system` (3 ケース、prompt 文言系の `[?]` 置換アサート)
  - `tests/test_sanitize.py::TestSanitizeBasename.test_injection`
- 改修:
  - `tests/test_bash_handler.py::TestPrefixStrippingDeny` を
    `TestOpaquePrefixAskOrAllow` (12 ケース、deny → ask/allow) に書き換え
  - `tests/test_bash_handler.py::TestPrefixStrippingOpaque` を
    `TestPrefixWithOptionsOpaque` (8 ケース、内容維持) に rename
  - `tests/test_bash_handler.py::TestWrapperBypass.test_nohup_cat` を
    `_default` / `_auto` 2 ケースに分割し ask/allow に書き換え
  - `tests/test_bash_handler.py::TestGlobMatch` (15 ケース) を
    `TestGlobDotenvDeny` (6 ケース、deny 維持: ``.env*`` / ``*.envrc`` /
    ``.envrc*`` / ``.e[n]v`` / ``.en?`` / ``[.]env``) +
    `TestGlobUncertainAskOrAllow` (12 ケース、ask 系: ``.env.*`` / ``id_rsa*`` /
    ``id_*`` / ``*.key`` / ``cred*.json`` / ``*.log`` / ``.env.example*``) +
    `TestGlobLiteralExcludeAllow` (2 ケース、literal exclude 維持) に再編
  - `tests/test_e2e.py::test_bash_auto_env_prefix_dotenv_denies` →
    `_allows` に書き換え (auto モードで allow)
  - `tests/test_e2e.py::test_bash_auto_abs_env_basename_denies` →
    `_allows` に書き換え
  - `tests/test_sanitize.py::TestSanitizeKey` に
    `test_injection_data_tag_open` / `test_prompt_text_passthrough` を新設、
    `TestSanitizeBasename` に `test_data_tag_collision` /
    `test_prompt_text_passthrough` を新設
- 新規:
  - `tests/test_glob_dotenv.py` (18 ケース、`_glob_operand_is_dotenv_match`
    の単体テスト: dotenv 一致 / 非一致 / edge case / case sensitivity)
- 累計 495 → **465 件 OK** (redact 468→438 件 / check 27 件維持)

### コード削減

| ファイル | 行数差 |
|---|---|
| `handlers/bash_handler.py` | -75 (`_normalize_segment_prefix` 60 行 + `_glob_operand_is_sensitive` 14 行 + re-export) |
| `handlers/bash/operand_lexer.py` | -50 (`_literalize` / `_glob_candidates` / `_is_absolute_or_relative_path_exec` 削除、`_glob_operand_is_dotenv_match` + `_DOTENV_GLOB_STEMS` 新設で打ち消し) |
| `handlers/bash/constants.py` | -3 (`_TRANSPARENT_COMMANDS` 削除、`_OPAQUE_WRAPPERS` に 4 値統合) |
| `redaction/sanitize.py` | -3 (`_INJECTION_PATTERNS` の regex 縮小) |
| 合計 | **-131 行** (見込み ≈158 行を若干下回り、新設 helper の docstring が想定より厚かったため) |

### ドキュメント

- `docs/MATRIX.md`: Bash deny 表から prefix 系 (FOO=1 / env / command /
  builtin / nohup / /usr/bin/env / /bin/command) と glob 系 (`*.key` /
  `id_rsa*` / `cred*.json`) を削除し、ask_or_allow 表に追加。glob 系で deny
  維持された行 (`.env*` / `*.envrc` / `.e[n]v` / `.en?` / `[.]env`) を整理。
  PR 3 撤廃 note を追加。
- `docs/DESIGN.md`: 「Bash handler の対応文法範囲」表から「前置き正規化」を撤廃し、
  「対応 (deny/allow 確定できる)」に dotenv glob 一致行を追加。「対応外」表に
  「opaque first token (env-assignment / env / command / builtin / nohup /
  任意 path exec)」「dotenv stem 不一致 glob」の 2 行を追加。既知制限 #2 と #4
  を 0.8.0 に書換、責務境界の test seam テーブルを更新。`_glob_candidates`
  歴史セクションを「glob operand 判定の歴史 (0.3.2 → 0.8.0)」に書換。
- `README.md`: glob false positive note を 0.8.0 で書換、prefix normalize 撤廃
  note を追加、テスト件数を 438 (0.8.0) に更新。
- `CLAUDE.local.md`: 進行中レビュー進捗を 0.8.0 (PR 3) で更新、ディレクトリ
  構成の plugin.json version を 0.8.0、patch seam テーブルから旧 symbol を
  整理、Bash handler 判定フロー mermaid を opaque first token / dotenv glob
  match の新フローに書換。
- `core/messages.py` / `redaction/sanitize.py` / `handlers/bash_handler.py` /
  `handlers/bash/constants.py` / `handlers/bash/operand_lexer.py` の docstring
  を 0.8.0 撤廃内容に合わせて更新。

### 関連レビュー

`docs/REVIEW_TASKS_2026-05-06.md` の **A4 / B2 / B3** を消化。残るは
**E1〜E6 + D1 / D2** (PR 4-6, 0.9.0〜1.0.0)。

## 0.7.0

**思想ベース再評価レビュー (`docs/REVIEW_TASKS_2026-05-06.md`) PR 2 を消化**:
思想衝突の主役 3 件 (A1 / A2 / A3) を一体で撤廃し、`<` 入力リダイレクトの
character-level parser、RedirectForm タグ、`<GUARDRAIL_DENY>` 構造化包装を削除。
deny 動作の判定境界 1 種類を `ask_or_allow` に格下げし、deny reason を plain
text に戻す **breaking-ish** リリース。`permissionDecision` の判定ロジック自体は
変更せず、deny reason 文字列の形式のみ変わる。

### 主要な変更

1. **A1: `<` 入力リダイレクト char-level parser を撤廃**
   — 0.3.4 で導入した quote-aware parser
   (`_scan_input_redirect_targets_chars` / `_scan_input_redirect_targets_with_form`
   / `_consume_redirect_target` / `_classify_redirect_form` 等) と
   `bash_handler._extract_input_redirect_targets` / `_scan_input_redirects` を
   削除。`cat <(echo \(\)) < .env` の escape paren depth tracking、
   `[[ ... ]]` 引数位置判定、process sub `<(...)` 内 word boundary、
   POSIX double-quote escape semantics など R3〜R8 系の修正は **すべて敵対的
   バイパス対策のコード負債**であり、思想 1 (うっかり露出予防が目的、敵対的防御は
   非目的) と整合しないため撤廃。`<` を含む command は他の hard-stop と同じく
   ``ask_or_allow`` (default で ask、autonomous で allow) に倒す。

2. **A2: `RedirectForm` タグ (M5, 0.5.0) を撤廃**
   — `bare` / `fd_prefixed` / `no_space` / `quoted` の 4 種を返す
   `RedirectForm` Literal、`_classify_redirect_form` 関数、`bash_deny` の
   `form` キーワード引数、GUARDRAIL_DENY body の `form: <値>` 行を削除。
   A1 と一体で input redirect 系の deny 経路自体を撤廃したため、form 情報を
   返す価値が消滅した。

3. **A3: `<GUARDRAIL_DENY>` 構造化包装 (M4, 0.4.2) を plain text に戻す**
   — `core/messages.py` から `_wrap_guardrail_deny` / `_GUARDRAIL_GUARD` /
   `BashDenyKind` / `EditDenyKind` / `bash_deny(kind=...)` /
   `bash_deny(form=...)` / `edit_deny(kind=...)` を削除。
   `redaction/sanitize.py::escape_xml_tag` も削除し、`escape_data_tag` を
   DATA タグ専用の直接実装に縮約。0.4.2 で「後段 hook が deny reason を
   機械パースできる schema」として導入したが、worktools にそうした後段 hook
   が存在せず overengineering だったため。Read 側の ``<DATA untrusted="true">``
   包装と `escape_data_tag` は維持 (鍵名が LLM コンテキストに残るため最低限の
   包装防御として意味あり)。

### 挙動変更 (0.6.0 → 0.7.0)

| ケース | 0.6.0 | 0.7.0 |
|---|---|---|
| `cat < .env` (literal target) | deny 固定 | ask (default) / allow (autonomous) |
| `cat<.env` / `cat 0< .env` / `cat < ".env"` | deny 固定 | ask / allow (同上) |
| `cat < .env*` (glob target) | deny 固定 | ask / allow (同上) |
| `< .env cat` (引数順序逆) | deny 固定 | ask / allow (同上) |
| `cat .env` (operand scan literal) | deny | deny (維持) |
| `cat .env*` (operand scan glob) | deny | deny (維持) |
| `cat $X` / `cat <(...)` 等の他 hard-stop | ask / allow | ask / allow (維持) |
| Bash deny の reason 文字列 | `<GUARDRAIL_DENY tool reason guard>...</GUARDRAIL_DENY>` | plain text (note / matched_operand / first_token / suggestion を改行区切り) |
| Edit/Write deny の reason 文字列 | `<GUARDRAIL_DENY tool="..." reason="sensitive_path[_symlink/_special]">` | plain text + extra_note 行で symlink/special 文脈を表現 |
| `policy_unavailable("deny")` の reason | `<GUARDRAIL_DENY tool="Hook" reason="policy_unavailable">` | plain text (1 段落) |
| Read 側 ``<DATA untrusted="true">`` 包装 | 維持 | 維持 (escape_data_tag も維持) |
| ask 系 reason (read_ask / edit_pause / bash_lenient / policy_unavailable("pause")) | plain text | plain text (変更なし) |

### 内部 API の変更 (caller があれば追従が必要)

- `core.messages.bash_deny`: シグネチャ
  `bash_deny(first_token, operand, kind, *, form=None)` →
  `bash_deny(first_token, operand)` に縮小。`kind` / `form` を渡している
  caller は引数を削除する必要あり。
- `core.messages.edit_deny`: `kind` キーワード引数を削除。symlink / special
  の文脈は `extra_note` のみで表現する。`edit_handler.py` 側で
  `kind="sensitive_path_symlink"` / `kind="sensitive_path_special"` を
  渡していた箇所を撤去済み。
- `core.messages` から削除: `_wrap_guardrail_deny`, `_GUARDRAIL_GUARD`, `BashDenyKind`,
  `EditDenyKind`。`SfgDenyReason` 概念自体を撤廃。
- `redaction.sanitize` から削除: `escape_xml_tag`。`escape_data_tag` は
  直接実装に縮約 (引数 `tag_name` を持たない)。
- `handlers.bash.redirects` から削除: `RedirectForm`,
  `_consume_redirect_target`, `_classify_redirect_form`,
  `_scan_input_redirect_targets_with_form`,
  `_scan_input_redirect_targets_chars`, `_DQ_BACKSLASH_ESCAPABLE`。
  `_strip_safe_redirects` / `_segment_has_residual_metachar` /
  `_is_safe_redirect_token` のみ残す。
- `handlers.bash_handler` から削除: `_extract_input_redirect_targets`
  (patch seam), `_scan_input_redirects` (内部関数)。`<` を含む command は
  `_has_hard_stop` 経由で `ask_or_allow` に倒る。
- 観測ログ削除: `bash_classify:input_redirect_empty_extract` /
  `input_redirect_glob_match` / `input_redirect_match`。

### テスト

- 削除:
  - `tests/test_input_redirect.py` (130 件、`_extract_input_redirect_targets`
    / `_scan_input_redirect_targets_with_form` を直接 import していた regression
    テスト)
  - `tests/test_messages.py::TestSfgDenyEnvelope` (12 件)、
    `TestBashDenyInputRedirectForm` (8 件)、
    `TestBashDenyInputRedirect` (2 件)、
    `TestBashDenyLiteral` / `TestBashDenyGlob` を `TestBashDeny` に統合 (4 件)
  - `tests/test_sanitize.py::TestEscapeXmlTag` (7 件)
  - `tests/test_bash_handler.py::TestInputRedirectFormInReason` (8 件)、
    `TestDenyReasonContent.test_input_redirect_includes_target` (1 件)、
    `TestDenyReasonContent.test_glob_match_includes_glob_operand` の "glob"
    文字列 assert (kind 撤廃で文言から消える)
- 改修:
  - `tests/test_messages.py::TestDenyPlainText` (新規 6 件) — deny 系が plain
    text で出ることを assert
  - `tests/test_messages.py::TestVocabularyConsistency.test_deny_uses_block`
    を kind 引数なしで再記述
  - `tests/test_bash_handler.py::TestInputRedirectAskOrAllow` (3 件、旧
    `TestInputRedirectDeny` を ask 系に書換) — `<` 入力リダイレクトが ask /
    allow に倒ることを regression として残す
  - `tests/test_e2e.py::test_bash_auto_input_redirect_allows` (旧 `denies`
    を allow に書換)
- 累計 630 → **468 件 OK** (redact, -162 件) + 27 件 OK (check) = 495 件

### ドキュメント

- `docs/MATRIX.md`: 「`<` target 抽出」関連 4 行を Bash deny 表から削除し、
  「Bash 静的解析不能 (三態判定)」表に「`<` 入力リダイレクト, 0.7.0 で格下げ」
  行を追加。
- `docs/DESIGN.md`: 「Bash handler の対応文法範囲」セクションから
  character-level quote-aware parser の記述を撤去 (shlex.split 一本化)。
  既知制限 #3 を「`<` 入力リダイレクトは ask_or_allow 扱い (0.7.0)」に書換。
  責務境界の `_extract_input_redirect_targets` patch seam を撤去。
- `README.md`: Bash 三態判定の説明から「`< target` の target が機密」を削除し、
  ask_or_allow 側の例として `<` 入力リダイレクトを明示。0.7.0 格下げ note を
  追加。`5 mode 列` に統一。
- `CLAUDE.local.md`: 「進行中のレビュー」進捗を 0.7.0 (PR 2) 完了で更新。
  ディレクトリ構成の plugin.json version を 0.7.0、MATRIX を 5 mode 列に。
  patch seam テーブルから `test_input_redirect.py` 行を撤去。
  Bash handler 判定フロー mermaid から hard-stop 内 input redirect 分岐を撤去。
- `core/messages.py` / `redaction/sanitize.py` / `handlers/bash/redirects.py`
  / `handlers/bash_handler.py` の docstring を 0.7.0 撤去内容に合わせて更新。

### コード削減

| ファイル | 行数差 |
|---|---|
| `handlers/bash/redirects.py` | -413 行 (475 → 62) |
| `handlers/bash_handler.py` | -69 行 (input redirect 関連の関数 + docstring) |
| `core/messages.py` | -108 行 (GUARDRAIL_DENY 包装 + kind/form 引数 + 関連 docstring) |
| `redaction/sanitize.py` | -19 行 (escape_xml_tag 一般化版を撤去) |
| `handlers/edit_handler.py` | -2 行 (kind 引数渡し) |
| 合計 | **-611 行** |

(見込み 480 行を上回る撤去。R1〜R8 fix の depth tracking / [[ command-position
判定 / process sub word boundary 等のコード負債と、GUARDRAIL_DENY schema docstring
が想定より嵩んでいたため)

### 関連レビュー

`docs/REVIEW_TASKS_2026-05-06.md` の **A1 / A2 / A3** を消化。残るは
**A4 / B2 / B3** (PR 3, 0.8.0)、**E1〜E6 + D1 / D2** (PR 4-6, 0.9.0〜1.0.0)。

## 0.6.0

**思想ベース再評価レビュー (`docs/REVIEW_TASKS_2026-05-06.md`) PR 1 を消化**:
リスクゼロの dead code / overengineering を 5 件まとめて撤去する non-breaking
リリース。挙動変更は「想像できる将来のための前方互換層」「現行 CLI で使われない
機能」「敵対的 race の二重防御」の 3 種に限定し、思想 1 (うっかり防御) と整合
しないコードを縮小した。

### 主要な変更

1. **A5: `LENIENT_MODES` から `"plan"` を削除** — 0.3.3 で前方互換層として
   追加していたが、Phase 0 実測 (2026-04-22) で現行 CLI では plan mode で hook が
   発火しないことが確認され dead entry だったため撤去。CLI 仕様が変わって plan
   mode で hook が発火するようになったら、`CLAUDE.md` の Runbook で再実測した
   上で再追加する。`ask_or_allow({"permission_mode": "plan"})` は default と
   同じ ask 扱いに変更。
2. **A6: MultiEdit dead handler 撤去** — `hooks.json` から既に matcher 除外済み
   だった MultiEdit 対応コードを `__main__.py` argparse choices /
   `_dispatch` 分岐 / `edit_handler._extract_dotenv_keys` の edits 連結ロジック
   から撤去。テスト 4 件削除、fixture `multiedit.json` 削除。再搭載時は README
   の手順に従って復活。
3. **A7: 2-tier lookup の fallback 削除** — `patterns.local.txt` の参照先を
   `~/.claude/sensitive-files-guardrail/patterns.local.txt` 単一パスに縮小。
   0.4.0〜0.5.x で fallback として参照していた
   `$XDG_CONFIG_HOME/sensitive-files-guardrail/patterns.local.txt` /
   `~/.config/sensitive-files-guardrail/patterns.local.txt` を撤去
   (0.4.0 で deprecation 通知済みの予定通り)。`_resolve_local_patterns_paths`
   (複数形) と `warn_callback("deprecated_config_dir")` 経路は削除。
4. **B4: 内部 soft-timeout (SIGALRM 1s) 撤廃** — `redaction/engine.py` の
   `_soft_timeout` / `_RedactionTimeout` / `REDACTION_SOFT_TIMEOUT` を削除。
   dotenv parse は ReDoS の経路がほぼなく、外部 hook timeout (2s) で十分。
   テスト `test_engine_timeout.py` 削除。
5. **B5: `open_regular` の `fstat` 再確認撤廃** — `O_NOFOLLOW` で symlink
   follow を防ぐ層は維持しつつ、open 後の `os.fstat` で `S_ISREG` を再確認する
   敵対的 race 対策ロジックを撤去 (思想 1 外)。

### 挙動変更 (0.5.0 → 0.6.0)

| ケース | 0.5.0 | 0.6.0 |
|---|---|---|
| Bash opaque ケース in plan mode | allow (LENIENT_MODES) | ask (default 同等) |
| `--tool multiedit` 起動 | argparse 受理して edit_handler 呼び出し | argparse error |
| `~/.config/sensitive-files-guardrail/patterns.local.txt` のみ存在 | fallback 採用 + deprecation 通知 | 無視 (preferred 不在として扱う) |
| 機密検出時の redaction | SIGALRM 1s で内部 timeout | 内部 timeout なし (外部 2s のみ) |
| open_regular の race-attacked symlink swap | 通常 fstat S_ISREG 再確認で拒否 | O_NOFOLLOW のみで防御 (race window あり) |
| その他 | 変更なし | 変更なし |

### 内部構造の変更

- `core/output.py::LENIENT_MODES`: `frozenset({"auto", "bypassPermissions"})`
  に縮小 (3 → 2 値)
- `__main__.py` argparse `choices`: `["read", "bash", "edit", "write"]`
  (5 → 4 値)
- `_shared/patterns.py::_resolve_local_patterns_paths` (複数形) を削除、
  `_resolve_local_patterns_path` (単数形) のみ残置
- `core/patterns.py` / `check-sensitive-files/checker.py` の
  `warn_callback` から `deprecated_config_dir` 分岐を削除
- `redaction/engine.py` から `signal` / `contextmanager` import を削除
- `core/safepath.py::open_regular` の `S_ISREG` 再確認を削除
  (`stat` import は `is_regular_directory` 等で引き続き使用)

### テスト

- 削除: `test_engine_timeout.py` (2 件), `multiedit.json` fixture, `test_envelope_shapes.py::test_multiedit_envelope`,
  `test_edit_handler.py::TestMultiEdit` + `test_multiedit_aggregates_keys`,
  `test_e2e.py::test_multiedit_dotenv_denies`,
  `test_patterns_loader.py::TestPreferredFallback2Tier` 系 + 2-tier resolve 系
- 改修: `test_output.py::test_plan_returns_ask` (旧 returns_allow から書換),
  `test_failclosed.py::test_plan_returns_ask`,
  `test_messages.py::TestBashLenient::test_hard_stop` (plan 文字列 assert 削除),
  `test_checker.py::TestLocalPatternsLoader` の write 先を preferred path に
- 累計 643 → **630 件 OK** (redact, -13 件) + 27 件 OK (check) = 657 件

### ドキュメント

- `docs/MATRIX.md`: 6 mode 列 → 5 mode 列 (plan 列削除)、全 footnote `[^plan]` 削除
- `docs/DESIGN.md`: 2026-04-22 Phase 0 ログを「0.6.0 で撤去した」記述に更新、
  LENIENT_MODES 表の plan 行を ask に修正
- `docs/PATTERNS.md`: 「2-tier lookup, 0.4.0 以降」セクションを「0.6.0 から
  単一パス」に書き換え、`_resolve_local_patterns_paths` 説明を単数形に縮小
- `README.md`: パターン設定セクションを 1-tier 化、MultiEdit note を撤去手順に書換
- `CLAUDE.local.md`: 「## 進行中のレビュー」セクション維持、2-tier lookup 説明を
  単一パスに更新、Bash handler mermaid の `auto/bypass/plan=allow` を
  `auto/bypass=allow` に修正、非目的記述から MultiEdit を撤去
- `tests/fixtures/envelopes/README.md`: MultiEdit エントリと
  `LENIENT_MODES` 説明 (3 値 → 2 値) を更新

### 利用者影響

- **旧パスからの移行が必要**: `~/.config/sensitive-files-guardrail/patterns.local.txt`
  または `$XDG_CONFIG_HOME/sensitive-files-guardrail/patterns.local.txt` を使って
  いた利用者は手動で
  `mv "${XDG_CONFIG_HOME:-$HOME/.config}/sensitive-files-guardrail/patterns.local.txt" ~/.claude/sensitive-files-guardrail/patterns.local.txt`
  を実施する必要がある。0.4.0 で deprecation 通知した予定通りの撤去。

### 関連レビュー

`docs/REVIEW_TASKS_2026-05-06.md` の **A5 / A6 / A7 / B4 / B5** を消化。
残るは **A1 / A2 / A3** (PR 2: `<` redirect parser / RedirectForm /
GUARDRAIL_DENY 撤去), **A4 / B2 / B3** (PR 3), **E1〜E6** (PR 4-6: 思想 2 の意図
汲み取り強化)。

## 0.5.0

**M5 (入力リダイレクト形式タグ) 実装 + B (Bash パーサ採否) の最終決定**。
0.3.4 で導入した character-level quote-aware parser を拡張し、各 input
redirect target に **構文形式タグ** (``bare`` / ``fd_prefixed`` / ``no_space``
/ ``quoted``) を付与して GUARDRAIL_DENY body に出力する。これにより後段 hook /
LLM が同じ ``reason="input_redirect"`` のなかで `cat<.env` (no_space) と
`cat 0< .env` (fd_prefixed) を機械的に区別できる。

### B (bashlex 採否) の結論: 自前 IR 化を採用

別セッション議論として懸案だった Bash パーサ採否を最終確定:

| 候補 | 結果 | 理由 |
|---|---|---|
| **bashlex** (PyPI 0.18) | **採用不可** | License は **GPLv3+** で MIT 必須の worktools と非互換 |
| **tree-sitter-bash** (PyPI 0.25.1) | **見送り** | MIT + wheel 配布完備 (cp310-cp313 全 plat) だが pip 依存追加が必要。Plugin の「pip install 不要・即使える」UX (CLAUDE.md 「標準ライブラリのみで完結」方針) を破壊する代償が大きい |
| **自前 IR 化 (採用)** | ✓ | 0.3.4 の char-level parser をそのまま拡張し、target 抽出と同時に form 情報を返す形に。依存ゼロ維持、M5 限定の最小工数 (~150 行 + テスト 36 件) |

長期的な bash 文法サポート増のコストは引き続き手書きで吸収する方針を継続。
bashlex のライセンスが将来 MIT 互換に変わったり、tree-sitter-bash の wheel
を vendor 同梱できる手段が固まれば再評価の余地あり。

### 主要な変更

1. **`RedirectForm` Literal を新設** (`handlers/bash/redirects.py`):

   ```python
   RedirectForm = Literal["bare", "fd_prefixed", "no_space", "quoted"]
   ```

   優先順位 (target 1 つにつき 1 種): ``fd_prefixed`` > ``no_space`` >
   ``quoted`` > ``bare``。

   | 例 | form |
   |---|---|
   | `cat < .env` | ``bare`` |
   | `cat <.env` | ``no_space`` |
   | `cat 0< .env` / `cat 0<.env` | ``fd_prefixed`` |
   | `cat < ".env"` / `cat <".env"` | ``quoted`` |
   | `cat 0< ".env"` | ``fd_prefixed`` (fd 優先) |
   | `echo abc0<.env` | ``no_space`` (word 内部 digit は fd と区別) |

2. **`_scan_input_redirect_targets_with_form` 新設** — 戻り値
   `list[tuple[str, RedirectForm]]` で target と form を一緒に返す。本体
   ロジックは 0.3.4 の `_scan_input_redirect_targets_chars` と同じだが、単独
   ``<`` 検出位置で `_classify_redirect_form` ヘルパーを呼んで form を判定。

3. **`_scan_input_redirect_targets_chars` を thin wrapper 化** — 戻り値型
   `list[str]` は維持。74 件の戻り値型 assert テスト (`TestExtractInput
   RedirectTargets*` 9 クラス) を **無改修** で後方互換維持する。新規実装は
   form 付き版を直接呼ぶ。

4. **`bash_deny` に `form` キーワード引数追加** (`core/messages.py`):

   ```python
   def bash_deny(
       first_token: str,
       operand: str,
       kind: BashDenyKind,
       *,
       form: RedirectForm | None = None,
   ) -> str: ...
   ```

   `input_redirect` / `input_redirect_glob` で caller が form を指定すると
   GUARDRAIL_DENY body の ``matched_operand:`` / ``first_token:`` の後、``suggestion:``
   の前に ``form: <値>`` 行を追加。`literal` / `glob` (operand scan) は
   default None で出力しない。

5. **`bash_handler._scan_input_redirects` を form 対応に置換** — 内部実装
   から `_scan_input_redirect_targets_with_form` を直接呼び、deny 時に form
   を `bash_deny` に渡す。test seam の `_extract_input_redirect_targets`
   (戻り値 `list[str]`) は不変。

### `<GUARDRAIL_DENY>` schema 拡張

```
<GUARDRAIL_DENY tool="Bash" reason="input_redirect" guard="guardrail-v1">
note: ...
matched_operand: .env
form: fd_prefixed                ← M5 で追加 (input_redirect 系のみ)
suggestion: ...
</GUARDRAIL_DENY>
```

reason 値 (8 種) は変えていない (M4 schema との互換維持)。後段 hook の
パターンマッチを破壊せず、追加情報のみが増える形。

### テスト

- **新設** `tests/test_input_redirect.py::TestExtractInputRedirectTargetsWithForm`
  — 19 件。form 4 種 + 優先順位 + word 内 digit 除外 + segment 境界 + thin
  wrapper との組合せ
- **新設** `tests/test_input_redirect.py::TestExtractInputRedirectTargetsCharsThinWrapper`
  — 1 件。`_scan_input_redirect_targets_chars` の戻り値型 (`list[str]`)
  維持の保証
- **新設** `tests/test_bash_handler.py::TestInputRedirectFormInReason`
  — 8 件。handle() 経由で GUARDRAIL_DENY body に ``form:`` 行が出る regression
  防止 (bare / no_space / fd_prefixed / quoted の各 form と、operand scan
  経路では form 行が出ないことの確認)
- **新設** `tests/test_messages.py::TestBashDenyInputRedirectForm`
  — 8 件。builder 単体で form 引数を反映、省略時は出力しない、行位置 (form
  行が suggestion 行より前)
- 累計 **643 + 27 = 670 件 OK** (M5 で +36 件)

### 非互換性

- 内部 API: `bash_deny` に `form` キーワード引数追加 (default None で後方
  互換)。既存 caller は無改修で動く
- GUARDRAIL_DENY body に新規行 ``form: <値>`` 追加 (input_redirect 系のみ)。
  reason 値 / 外殻 schema は不変
- `_scan_input_redirect_targets_chars` (`list[str]`) は thin wrapper として
  温存。新規実装は `_scan_input_redirect_targets_with_form` を直接呼ぶこと

### 関連レビュー

`docs/REVIEW_TASKS_2026-05-03.md` の **B (bashlex 採否)** と **M5 (リダイレ
クト形式タグ)** を消化。これで H1 / H2 / H3 / M1 / M2 / M3 / M4 / M5 / L1
/ L2 / L3 / L4 / L5 / B のすべてが完了。**0.5.0 で本レビューサイクルを
完結**。

## 0.4.4

**L5 消化**: 既存テストの allow チェックを `output.is_allow(r)` 述語に
一括置換。Phase 0 spec が将来 `permissionDecision: "allow"` 明示出力に
変わってもテストが壊れないようにする変更耐性向上。コードベース側の挙動
変更なし。

### 主要な変更

- `tests/test_bash_handler.py`: `self.assertIsNone(_decision(r))` /
  `self.assertEqual(r, {})` 計 55 件を `self.assertTrue(output.is_allow(r))`
  に置換
- `tests/test_edit_handler.py`: 同パターン 4 件を置換
- 既存 helper `_decision(resp)` は deny / ask 検証で引き続き使うため温存
- 置換漏れ 0、残存 0 を grep で確認

### テスト結果

```
hooks/redact-sensitive-reads: Ran 607 tests in 0.129s — OK
hooks/check-sensitive-files: Ran 27 tests in 1.9s — OK
```

### 関連レビュー

`docs/REVIEW_TASKS_2026-05-03.md` の L5 を消化。これで H1 / H2 / H3 /
M1 / M2 / M3 / M4 / L1 / L2 / L3 / L4 / L5 がすべて完了。残るは
M5 (リダイレクト形式タグ、B と合流) と B (bashlex 採否、別セッション議論)。

## 0.4.3

**小改善 4 件 (L1〜L4) を消化**。logging の detail 文字種 sanitize、dotenv parse の
bare except 分類、HookSpecificOutput の TypedDict 化、is_allow 述語導入。
Phase 0 spec 変更耐性とコード変更時の意図せぬ秘密漏洩リスクを下げる小規模リファクタ。
機能変更なし。

### 主要な変更

1. **L1: `core/logging.py` の detail に文字種ホワイトリスト導入** —
   `_sanitize_detail` を追加し、`log_error` / `log_info` が detail を
   `^[A-Za-z0-9_:.\-\[\]!]{0,64}$` で filter する。違反は `_BAD` placeholder
   に置換してログに書き出す。設計コメントで依存していた呼出側責任 (公開可
   情報のみ渡す) の最終防御層として、コード変更時の意図せぬ秘密混入
   (path / 値 / basename / コマンド文字列) を実行時に止める。

2. **L2: `_extract_dotenv_keys` の bare except を狭める** —
   `except Exception:` を `except (ValueError, UnicodeDecodeError,
   AttributeError, TypeError)` に変更。失敗時は
   `L.log_info("dotenv_parse_failed", type(e).__name__)` で種別をログに残す。
   想定外例外 (KeyboardInterrupt / SystemExit 等) は握りつぶさず伝播。

3. **L3: `HookSpecificOutput` / `HookResponse` を TypedDict 化** —
   `core/output.py` に Phase 0 spec の shape を型定義として追加。各 builder
   (`make_deny` / `make_ask` / `make_allow` / `ask_or_deny` / `ask_or_allow`)
   の戻り値型注釈を `HookResponse` に更新。実行時挙動は不変。

4. **L4: `is_allow(r)` 述語を導入** —
   `make_allow()` が `{}` を返す現行仕様 + 将来 spec が
   `permissionDecision: "allow"` 明示出力に拡張された場合の両方で True を
   返す。テストは新述語で書くことを推奨し、既存テストヘルパー
   (`_decision(r)`) は将来一括置換のため温存。

### テスト

- **新設** `tests/test_logging.py` 9 件 (L1)
- **新設** `tests/test_output.py` 20 件 (L3 / L4)
- **追加** `tests/test_edit_handler.py::TestDotenvParseFailureLogged` 3 件 (L2)
- 累計 **607 件 (redact) + 27 件 (check) = 634 件 OK**

### 非互換性

- 内部 API: `core.output` の builder 戻り値型を `dict` → `HookResponse`
  (TypedDict) に変更。実行時は dict のままで挙動変更なし。
- `core.logging.log_info` / `log_error` の detail に許可外文字 (path / 値 /
  空白 / 改行など) を渡すとログに `_BAD` として記録される。既存の呼出箇所は
  すべてホワイトリスト内で動作することを実測で確認済み。

### 関連レビュー

`docs/REVIEW_TASKS_2026-05-03.md` の L1 / L2 / L3 / L4 を消化。残るは
M5 (リダイレクト形式タグ) / L5 (M1 / M4 で部分対応済み、別途消化) /
B (bashlex 採否、別セッション議論)。

## 0.4.2

**deny 系 reason の `<GUARDRAIL_DENY>` 構造化包装**。LLM が deny の根拠を機械的に
パースできるよう、Bash / Edit / Write / MultiEdit / Hook (policy_unavailable)
の deny を共通の外殻タグで包む。後段 hook (review / 集計) が `reason` 値を
grep して block 種別を再分類できるようにする schema を確定。ask 系
(ask_or_deny / ask_or_allow) は plain text のまま (機械処理ニーズが薄いため)。

### 主要な変更

1. **`<GUARDRAIL_DENY tool reason guard>` 構造化包装** — 全 deny reason を以下の
   schema で包む:

   ```
   <GUARDRAIL_DENY tool="<Bash|Edit|Write|MultiEdit|Hook>" reason="<kind>" guard="guardrail-v1">
   note: <人間向け説明文>
   matched_operand: <Bash の operand>      ← Bash 系のみ
   first_token: <Bash コマンド名>          ← Bash 系のみ
   basename: <Edit/Write の basename>      ← Edit 系のみ
   suggested_keys:                        ← edit_deny の dotenv 系
     KEY_NAME=
     ...
   suggestion_alt: <代替案>                ← 任意
   extra_note: <symlink / special 等>      ← 任意
   suggestion: <patterns.local.txt 案内>   ← 必須
   </GUARDRAIL_DENY>
   ```

2. **`reason` 値を 8 種類に確定** (`SfgDenyReason`):
   - `literal` / `glob` / `input_redirect` / `input_redirect_glob` (Bash 系)
   - `sensitive_path` / `sensitive_path_symlink` / `sensitive_path_special`
     (Edit 系)
   - `policy_unavailable` (Hook 系)

3. **`edit_deny` に `kind` 引数を追加**: symlink / special を `reason` 属性で
   区別できるよう、handler 側 (`edit_handler.py`) で
   `kind="sensitive_path_symlink"` / `kind="sensitive_path_special"` を渡す。
   default は `kind="sensitive_path"`。

4. **`escape_xml_tag(text, tag_name)` 一般化** —
   `redaction/sanitize.py::escape_data_tag` を一般化し、任意タグ名で外殻破壊
   防御を効かせられる形に。`escape_data_tag` は薄い wrapper として残す
   (後方互換)。Read 側 `<DATA>` 包装と Bash/Edit 側 `<GUARDRAIL_DENY>` 包装が
   同じ防御層を共有する。

5. **テスト追加** — 575 + 27 = 602 件:
   - `tests/test_messages.py::TestSfgDenyEnvelope` 12 件 — 外殻属性、reason 値、
     body 各行、外殻破壊耐性 (body に偽 `</GUARDRAIL_DENY>` を仕込んでも 1 組のみ)、
     ask 系が plain text のままであることの確認
   - `tests/test_sanitize.py::TestEscapeXmlTag` 7 件 — 一般化版の挙動と
     `escape_data_tag` の後方互換

### 後段 hook 連携の例

外部 review hook が deny 種別を grep する場合:

```bash
# Bash の機密 operand 検出 (literal / glob / input_redirect / input_redirect_glob)
grep -E '^<GUARDRAIL_DENY tool="Bash" reason="(literal|glob|input_redirect)' deny.log

# Edit/Write の symlink 経由 deny だけ抽出
grep '^<GUARDRAIL_DENY tool="(Edit|Write|MultiEdit)" reason="sensitive_path_symlink"' deny.log
```

### 非互換性

- 内部 API: `messages.bash_deny` / `messages.edit_deny` /
  `messages.policy_unavailable("deny")` の戻り値が plain text → 構造化包装に
  変化。reason 文字列に依存する自動 grep / 文言マッチはアップデート必要。
- `messages.edit_deny` に `kind` キーワード引数を追加 (default あり、後方互換)。
- ask 系 (`read_ask` / `edit_pause` / `bash_lenient` /
  `policy_unavailable("pause")`) は plain text のままで変更なし。

### 関連レビュー

`docs/REVIEW_TASKS_2026-05-03.md` の M4 を消化。M5 (リダイレクト形式タグ) /
L1〜L5 / B (bashlex 採否) は次リリース以降。

## 0.4.1

**reason 文言の品質改善 + reason builder 集約**。`permissionDecisionReason` に
入れる文字列を `core/messages.py` に集約し、文言の語彙ルールと basename 展開を
1 箇所で管理する形にリファクタ。Bash deny の operand 名漏れ (literal match で
operand 名がメッセージに含まれない) を修正。

### 主要な変更

1. **`core/messages.py` 新設** — reason builder を集約:
   - `bash_deny(first_token, operand, kind)`
     (`literal` / `glob` / `input_redirect` / `input_redirect_glob`)
   - `edit_deny(tool_label, basename, new_keys, extra_note)`
   - `policy_unavailable(severity, tool_label)`
   - `read_ask(kind)` (`symlink` / `special` / `io_error` / `normalize_failed`
     / `redaction_failed` / `open_failed`)
   - `edit_pause(kind, tool_label)` (`normalize_failed` / `io_error` /
     `parent_not_directory`)
   - `bash_lenient(kind, detail)` (`hard_stop` / `opaque_prefix` /
     `residual_metachar` / `shell_keyword` / `tokenize_failed` /
     `normalize_failed`)
   - `hook_invocation_error` / `stdin_parse_failed` / `unsupported_platform` /
     `handler_internal_error` (`__main__` wrapper 用)

2. **Bug fix: Bash deny reason に operand 名を含める** — literal match で
   operand 名 (引っかかったパス) が文言に欠けていた。glob 側は出ていたが
   literal 側だけ抜けていたため、LLM が `cat foo bar .env baz` のうちどれが
   NG か判断できず、推奨される `!<basename>` 追加も具体化できなかった。

3. **`!<basename>` を実 basename に展開** — 旧版はプレースホルダ
   `<basename>` がベタ書きで LLM がコピペで `patterns.local.txt` に追記でき
   なかった。実 basename (`os.path.basename` 結果) を埋め込む形に変更。

4. **語彙ルールを統一**:
   - `make_deny` 系 → 「block しました」
   - `ask_or_deny` 系 → 「~してから再試行してください」
   - `ask_or_allow` 系 → 「判定不能のため確認を挟みます (auto / bypass /
     plan では通過)」

5. **LLM 向け文言への書き換え**:
   - 「続行しますか？」(Read symlink / special) → 「symlink 先が意図した
     参照か確認してから再試行してください」
   - 「管理者に連絡してください」(`__main__`) → 「settings.json の hooks
     定義 (--tool 引数) を確認してください」「~/.claude/logs/redact-hook.log
     を確認してください」
   - 「安全側で deny します」「安全側で一時停止します」のような揺れを排除し、
     語彙ルールに沿った末尾フレーズに集約。

6. **handler 側のリファクタ** — `read_handler.py` / `bash_handler.py` /
   `edit_handler.py` / `__main__.py` のインライン f-string reason をすべて
   `core.messages` の builder 経由に置換。`edit_handler._build_deny_reason`
   関数と `MAX_SUGGESTED_KEYS` 定数は撤去 (messages.py に集約)。

7. **テスト追加** — 累計 528 件 → **555 件** (+27 件):
   - `tests/test_messages.py` 40 件 — builder 単体テスト + 動詞ルールの
     fixate (`TestVocabularyConsistency`)
   - `tests/test_bash_handler.py::TestDenyReasonContent` 4 件 — operand 名 /
     basename 案内が reason に含まれる regression 防止
   - `tests/test_edit_handler.py::TestDenyReasonBasename` 3 件 — basename
     展開の regression 防止

### 非互換性

- 内部 API: `edit_handler._build_deny_reason` 関数と
  `edit_handler.MAX_SUGGESTED_KEYS` 定数を削除。`core/messages.edit_deny`
  に集約。外部 import 利用は確認範囲では無し。
- reason 文言が変わるが、`permissionDecision` (deny / ask) の判定は不変。
  reason 文言に依存する自動 grep / 文言マッチはアップデート対応が必要。

### 関連レビュー

`docs/REVIEW_TASKS_2026-05-03.md` の H1 / H3 / M1 / H2 / M2 / M3 を消化。
M4 (`<GUARDRAIL_DENY>` 構造化包装) / M5 (リダイレクト形式タグ) / L1〜L5 / B
(bashlex 採否) は次リリース以降。

## 0.4.0

**`patterns.local.txt` 配置パスの 2-tier lookup 導入**。0.3.x までは
`$XDG_CONFIG_HOME/sensitive-files-guardrail/patterns.local.txt`
(未設定時 `~/.config/sensitive-files-guardrail/patterns.local.txt`) のみを参照して
いたが、Claude Code のユーザー設定と同じディレクトリツリーに集約するため
`~/.claude/sensitive-files-guardrail/patterns.local.txt` を優先パスとして追加。

### 主要な変更

1. **`_resolve_local_patterns_path` → `_resolve_local_patterns_paths` に改名**
   (複数形)。戻り値が `list[Path]` になり、preferred (`~/.claude/...`) と
   fallback (`$XDG_CONFIG_HOME/...` or `~/.config/...`) の 2 要素を返す。
   旧単数形は preferred を返す後方互換 alias として残留。
2. **`load_patterns` が preferred → fallback の順に試行**。両方存在時は
   preferred のみ採用 (fallback は無視)。fallback 採用時は
   `warn_callback("deprecated_config_dir")` を呼ぶ。
3. **呼出側の warn_callback 分岐**:
   - Read hook (`core/patterns.py`): deprecation は `log_info` で LOG_PATH
     のみ 1 行 (`permissionDecisionReason` に載せない — LLM 文脈のノイズ回避)
   - Stop hook (`check-sensitive-files/checker.py`): stderr に 1 行
     (Claude Code UI で可視化されるが LLM には載らない)
4. **docs/PATTERNS.md / README.md / CLAUDE.md を 2-tier lookup に対応**。
   初回作成手順を新パスへ更新、旧パスからの移行手順を追記。
5. **テスト追加** (`test_patterns_loader.py` に 4 ケース):
   - `~/.claude/` 優先が採用される
   - `$XDG_CONFIG_HOME` fallback が採用される
   - 両方存在時は `~/.claude/` 勝ち
   - fallback 採用時は deprecation warn が発火

### 方針

**0.6.0 で fallback (XDG_CONFIG_HOME / ~/.config) を削除予定**。それまでに
既存利用者は `~/.claude/sensitive-files-guardrail/patterns.local.txt` へ移行する
こと。patterns.txt (plugin 同梱) 側は変更なし。

### 非互換性

- 新しい関数名 `_resolve_local_patterns_paths` (複数形) を internal API として
  公開。単数形 `_resolve_local_patterns_path` は後方互換 alias として残存する
  が、将来削除の可能性あり
- 戻り値型変更 (`Path` → `list[Path]`) に伴い、internal API 直参照していた
  コードは書き換えが必要 (`check-sensitive-files/checker.py` /
  `redact-sensitive-reads/core/patterns.py` は 0.4.0 で追従済み)

## 0.3.4

**shim 削除 + Bash input redirect 解析を自前 parser に刷新**。0.3.3 で予告して
いた `core/matcher.py` shim の削除と、`<` 入力リダイレクト target 抽出を
**有効な bash syntax を網羅**する形に再設計。挙動変更は「0.3.3 で
`ask_or_allow` (auto/bypass allow) だったケースが機密一致時に deny に確定する」
方向のみで、新たに allow に倒るケースは無い。

### 主要な変更

1. **`core/matcher.py` shim 削除** — `hooks/redact-sensitive-reads/core/matcher.py`
   (1 行の re-export 層) を削除。`handlers/read_handler.py` / `handlers/bash_handler.py`
   / `handlers/edit_handler.py` / `tests/test_matcher.py` の import を
   `_shared.matcher` 直参照に書換。`check-sensitive-files/checker.py` は既に
   `_shared.matcher` 直参照で統一されており、redact 側だけ残っていた非対称を解消。
   `tests/test_shared_import.py` から shim 契約テスト
   (`test_core_matcher_reexports_shared`) を削除。公開 API (hook stdin/stdout
   envelope) 変更なし。
2. **Bash input redirect 解析を character-level parser に刷新** — 0.3.2 の
   regex (`(?:^|[^<&0-9])<\s+(\S+)`) は空白あり + 非 quote + fd 前置きなしの
   形式しか拾えず、`cat<.env` / `cat 0< .env` / `cat N<target` / `cat < ".env"`
   等が false-negative で `ask_or_allow` に倒っていた。検討した `shlex.split`
   ベースは `<` を演算子として分割しないため B スコープ (全有効 redirect 構文)
   を達成できず、**character-level quote-aware parser** を新設
   (`handlers/bash/redirects.py::_scan_input_redirect_targets_chars`)。
   - 対応: `<` / `<target` / `N<` / `N<target` / quote 付き (`< "t"`, `<'t'`)
     / 複数 (`cmd1 && cmd2`)
   - 除外: `<<` heredoc, `<<<` herestring, `<&N`/`<&-` fd dup, `<(...)` process sub
     (後者は depth tracking で閉じ `)` までスキップし内部の `<` を拾わない)
   - `<` を含むのに target が取れなかった場合は
     `bash_classify:input_redirect_empty_extract` ログで観測可能
3. **DESIGN.md に "Bash handler の対応文法範囲" 節を新設** — character-level
   parser と shlex-based segment 解析の使い分け、対応/対応外の境界、観測ログ
   tag 一覧を明文化 (Codex review 指摘 3/5 対応)。
4. **character-level parser を word 概念ベースに強化 (Codex PR review R1-R8)**
   — PR レビューで 8 件の指摘を受けて修正:
   - **R1 (P2)**: `_consume_redirect_target` が closing quote で即 return して
     いたため、``cat < ".env".example`` の suffix ``.example`` を落として
     ``.env`` だけを抽出していた (挙動リグレッション)。POSIX sh の word 概念に
     従い、word boundary (quote 外の whitespace / operator) まで quote / bare /
     backslash を mix して読み続ける形に変更。
   - **R2 (P3)**: scanner が unquoted shell comment (`# ...` ) 内の `<` を
     拾ってしまう false-positive を塞いだ。`#` が word start 位置 (先頭 / 空白 /
     operator 直後) にある場合のみ行末まで skip する (Bash 仕様通り)。
     word 内部の `#` (例: ``abc#def``) や quote 内の `#` はコメント扱いしない。
   - **R3 (P1, security)**: process sub `<(...)` の depth tracking が escape
     された `\(` `\)` を通常括弧として数えていた。例: ``cat <(echo \\() < .env``
     で escape された `\(` が depth を増やし続け、`)` で 0 に戻らず後続の
     ``< .env`` を取りこぼし、auto/plan モードで `ask_or_allow` → allow に倒って
     **機密 bypass** を許す regression。修正: depth scan 内でも quote 外
     backslash escape を尊重し、escape された `(` `)` を depth 計算から除外する。
   - **R4 (P2)**: double quote 内 backslash escape が任意文字を unescape
     していたため、``cat < ".\\env"`` (literal ``.\\env``) が ``.env`` として
     解釈されて誤って deny する false-positive があった。POSIX sh の
     double-quote semantics に準拠し、``\\X`` は X が ``$`` ``\\`` ``"`` ``\\\\``
     ``\\n`` のいずれかのときのみ X を取り込み、それ以外は ``\\`` も literal
     として保持する形に修正。`_DQ_BACKSLASH_ESCAPABLE` frozenset を新設。
   - **R5 (P1, security)**: `<(...)` ブランチ終了直後に ``at_word_start`` を
     更新せず、続く ``#`` を誤ってシェルコメント扱いしていた。例:
     ``cat <(echo x)#bar < .env`` では bash 上 ``<(echo x)#bar`` が 1 word なので
     ``#`` は comment ではないが、parser は ``# < .env`` まで skip してしまい
     後続 redirect を取りこぼし、auto/plan で ``ask_or_allow`` → allow に倒って
     **機密 bypass** を許す regression。修正: ``<(...)`` 終了後 ``at_word_start
     = False`` (process sub は 1 word)。``<<`` / ``<&`` 後は ``at_word_start =
     True`` (operator なので word 開始)、target 抽出後も ``False`` を明示。
   - **R6 (P2)**: ``[[ "$x"<.env ]]`` のような bash conditional / arithmetic
     式内の ``<`` を redirect target として抽出して deny に倒っていた。bash で
     は ``[[ ... ]]`` 内の ``<`` は文字列比較演算子、``(( ... ))`` 内の ``<``
     は算術比較演算子で、いずれも redirect ではない。修正: ``[[`` (word start
     位置のみ) を検出したら閉じ ``]]`` まで quote / escape を尊重しつつスキップ。
     ``((`` も同様で内部 nesting に対応するため depth tracking を実装。元の
     regex 挙動 (空白必須なので ``[[ "$x"<.env ]]`` 等は target 取れず ask) と
     整合する形に戻した。
   - **R7 (P1, security)**: R6 で追加した ``[[`` 検出条件が「word が ``[[`` で
     始まる」だけで、``[[foo`` のような通常 word も予約語扱いしていた。bash の
     ``[[`` 予約語は **直後に空白必須** が仕様。``tee [[foo < .env`` で
     ``[[foo`` 以降が予約語ブロックと誤認され、閉じ ``]]`` を探し続けて command
     末まで消費 → 後続の ``< .env`` を取りこぼし、auto/plan で
     ``ask_or_allow`` → allow に倒って **機密 bypass** を許す regression。
     修正: ``[[`` 検出条件に ``command[i + 2] in " \\t\\n"`` を追加。``((`` は
     bash 仕様上 space optional のため変更なし。
   - **R8 (P1, security)**: R6/R7 後も ``[[`` ``((`` を「word start で空白に
     続けば全位置で予約語扱い」していた。bash 仕様では **command word 位置**
     (segment 先頭 = 入力先頭 / `;` / `&` / `|` / 改行 直後) でのみ予約語。
     引数位置 (例: ``tee [[ "$x" < .env ]]``) では通常 word なので、内部の
     ``< .env`` は本物の input redirect として扱う必要がある。修正: parser に
     ``at_command_start`` 状態を追加 (segment separator ``|&;\\n`` 直後で True、
     word / quote / escape 消費で False)。``[[`` ``((`` を予約語扱いするのは
     ``at_command_start = True`` のときのみに限定。

### 挙動変更 (0.3.3 → 0.3.4)

| コマンド | 0.3.3 | 0.3.4 |
|---|---|---|
| `cat<.env` (空白なし) | ask_or_allow | **deny** |
| `cat<".env"` (inline quoted) | ask_or_allow | **deny** |
| `cat 0< .env` (fd 前置き + 空白) | ask_or_allow | **deny** |
| `cat 0<.env`, `cat N<target` (fd 前置き inline / 任意 fd) | ask_or_allow | **deny** |
| `cat < ".env"`, `cat < '.env'` (quote + 空白) | ask_or_allow | **deny** |
| `cat < ".env.local"`, `cat < ".env*"` (quoted glob) | ask_or_allow | **deny** |
| `cat < "a file.env"` (rule 非 match の quoted space 名) | ask_or_allow | ask_or_allow (抽出成功、rule 非 match で維持) |
| `cat < ".env".example` (連結 word, exclude 決着, R1 fix) | ask_or_allow | ask_or_allow (target `.env.example` で exclude 決着) |
| `cat < ".env".local` (連結 word, R1 fix) | ask_or_allow | **deny** (target `.env.local` で rule 一致) |
| `echo ok #cat<.env` (シェルコメント内, R2 fix) | ask_or_allow | ask_or_allow (comment skip で target 空) |
| `cat <(echo \(\)) < .env` (process sub 内 escape paren, R3 fix) | auto/plan で **bypass** (security regression) | **deny** (depth tracking 修正で target 抽出成功) |
| `cat < ".\env"` (literal `.\env`, R4 fix) | **誤 deny** (`.env` と誤解釈) | ask_or_allow (literal `.\env` で rule 非 match) |
| `cat < ".env\*"` (literal `.env\*`, R4 fix) | 誤って glob 展開対象扱い | literal `.env\*` (rule 非 match) |
| `cat <(echo x)#bar < .env` (proc sub + 連結 `#`, R5 fix) | auto/plan で **bypass** (security regression) | **deny** (`#` は word 内、target 抽出成功) |
| `[[ "$x"<.env ]]` (条件式内の `<`, R6 fix) | **誤 deny** (`<` を redirect 扱い) | ask_or_allow (`[[ ]]` 内 skip で target なし) |
| `(( a<5 ))` (算術内の `<`, R6 fix) | **誤 deny** (同上) | ask_or_allow (`(( ))` 内 skip で target なし) |
| `tee [[foo < .env` (`[[foo` は通常 word, R7 fix) | auto/plan で **bypass** (security regression) | **deny** (`[[` 予約語に space 必須、target 抽出成功) |
| `tee [[ "$x" < .env ]]` (引数位置の `[[`, R8 fix) | auto/plan で **bypass** (security regression) | **deny** (引数位置 `[[` は通常 word、target 抽出成功) |
| `cat <<EOF`, `cat <<< '.env'`, `cat <&2`, `cat <(cat .env)` | 変更なし | 変更なし (opaque 維持) |
| 既存 `cat < .env` / `cat < .env*` 等 | deny | deny (維持) |

### 内部構造の変更

- `handlers/bash/redirects.py` に `_scan_input_redirect_targets_chars` /
  `_consume_redirect_target` を新設 (pure helper)
- `_extract_input_redirect_targets` は `handlers/bash_handler.py` 内で
  character-level parser を呼ぶ thin wrapper (patch seam 維持)
- `handlers/bash/constants.py::_INPUT_REDIRECT_RE` を削除 (fallback 不要)
- `core/matcher.py` 削除 (redact-sensitive-reads のみ、_shared は不変)
- `_scan_input_redirects` に `input_redirect_empty_extract` 観測ログ追加
- テスト件数: 411 → 502 件 (+92 追加, -1 削除, 2 件は挙動変更に伴う書換)。
  内訳: inline/fd 10 + quote 6 + exclusion 7 + handle 11 + R1 concat word 6 +
  R2 comment 7 + handle R1/R2 4 + R3 escape paren 5 + handle R3 2 +
  R4 dq escape 6 + handle R4 1 + R5 proc-sub word boundary 3 + handle R5 2 +
  R6 conditional/arith 8 + handle R6 2 + R7 [[ space-required 4 + handle R7 2 +
  R8 [[ command-position 4 + handle R8 2
- 公開 API / patch seam / LENIENT_MODES 不変

### 既知の未対応 (0.3.5 以降に分離)

- 例外クラス単位での `__main__` catch-all 緩和 (旧 H1。bash_handler 内で
  raise する意味論的経路が実在しないことが判明したため設計練り直し)
- shell wrapper (`bash -c "cat .env"` 等) 内部 script 解析
- Windows (Step 0-c) 実測方針確定
- Safe-search ラッパスクリプト (`scripts/safe_grep.py` / `safe_find.py`)

## 0.3.3

**ブラッシュアップ + plan mode lenient 化**。0.3.2 の誤爆ガード緩和 (三態判定 +
前置き正規化 + glob 候補列挙) の挙動は維持したまま、plan mode への対応、
`bash_handler.py` の責務境界分解、ドキュメント再編を実施。

### 主要な変更

1. **plan mode を `LENIENT_MODES` に追加** — `core/output.py::ask_or_allow` は
   `"auto"` / `"bypassPermissions"` / **`"plan"`** の 3 つで allow に倒す。Bash
   handler の静的解析不能ケース (opaque wrapper / hard-stop metachar / shell
   keyword / 任意 path exec / 残留 metachar / shlex 失敗) が plan mode でも素通り
   する。`acceptEdits` / `dontAsk` は意図的に非 lenient を維持 (ask)。
2. **`bash_handler.py` を責務境界で分解** — 662 行の肥大化を解消。pure helper と
   compile-time 定数を `handlers/bash/` サブパッケージに切り出し:
   - `handlers/bash/constants.py` — regex / frozenset (hard-stop, opaque
     wrappers, shell keywords 等)
   - `handlers/bash/segmentation.py` — quote-aware セグメント分割 / hard-stop 検出
   - `handlers/bash/operand_lexer.py` — glob 判定 / literalize / path 候補抽出
   - `handlers/bash/redirects.py` — 安全リダイレクト剥離 / 残留 metachar 判定
   - `bash_handler.py` に残したのは orchestration + plugin ステート依存
     (`is_sensitive` / `load_patterns` / envelope 操作) + test seam 用の
     再 export のみ。**既存テスト 409 件は書き換えなしで pass** (patch seam
     維持)。
3. **LENIENT_MODES 回帰検知 assert 追加** — `tests/test_envelope_shapes.py` に
   `TestLenientModesSubset` を新設。`LENIENT_MODES` が `_KNOWN_PERMISSION_MODES`
   (default / plan / acceptEdits / auto / dontAsk / bypassPermissions) の subset
   であることを確認する。CLI が新 mode を追加したら red になって気付ける構造。
4. **ドキュメント再編** — README / CLAUDE.md の肥大化を解消:
   - `docs/DESIGN.md` — 設計原則 / Phase 0 実測 / 既知制限 / 責務境界
   - `docs/MATRIX.md` — 判定結果の完全マトリクス (6 permission_mode 列)
   - `docs/PATTERNS.md` — パターン仕様・設定例・`_detect_format` 同期チェック
   - `README.md` を 650 → 約 200 行に縮小 (リリースノートを本 CHANGELOG へ統合)
   - `CLAUDE.md` を 558 → 約 330 行に縮小、**CLI バージョンアップ時の再実測
     Runbook** を新設
5. **Phase 0 実測 (2026-04-22)** — plan mode での Bash hook 発火有無を実測。
   現行 CLI (2.1.101 系) では **Case C** (plan mode で hook 非発火) を観測。
   本リリースの `"plan"` 追加は **将来 CLI 変更への前方互換層** として機能する
   (hook が発火する CLI では正しく allow に、発火しない CLI では dead entry
   として無害)。詳細は `docs/DESIGN.md` 参照。

### 挙動変更 (0.3.2 → 0.3.3)

| ケース | 0.3.2 | 0.3.3 |
|---|---|---|
| Bash opaque wrapper / hard-stop / shell keyword 等 in plan mode | ask (現行 CLI では hook 非発火なので UI 反映なし) | **allow** (ask_or_allow) (将来 CLI 変更時) |
| その他の permission_mode (default / auto / bypass / acceptEdits / dontAsk) | 変更なし | 変更なし |
| 確定 match の deny / patterns.txt 読込失敗の deny | 変更なし | 変更なし |

### 内部構造の変更

- `handlers/bash/` サブパッケージ新設
- `bash_handler.py`: 662 行 → 415 行
- テスト件数: 409 → 411 件 (LENIENT_MODES 回帰検知 2 件追加)
- 公開 API / patch seam は完全維持 (テスト書換なし)

### 既知の未対応 (0.3.4 以降に分離)

0.3.2 の CHANGELOG で予告していた **`__main__.py` catch-all の `ask_or_allow`
緩和** は 0.3.3 では実施しない。`args.tool == "bash"` で一律緩和する設計は
「bash_handler 内のどの段階で壊れても同じ扱い」となり、fail-closed 境界を
tool 種別だけで決める形になる。0.3.4 以降で「`bash_handler` が opaque 扱いを
確定させた後に意図的に raise する特定例外クラスのみ `ask_or_allow`」という
粒度で再設計する。

その他の 0.3.4 以降予定項目:
- 例外クラス単位での `__main__` catch-all 緩和 (上記)
- shell wrapper (`bash -c "cat .env"` 等) 内部 script 解析
- `<` 入力リダイレクト target の quote-aware 抽出
- `redact/core/matcher.py` 互換 re-export 層の削除
- Windows (Step 0-c) 実測方針確定
- **Safe-search ラッパスクリプト** (`scripts/safe_grep.py` / `safe_find.py`) —
  `grep *.json` のような日常検索が機密 glob 交差 (`credentials.json` との
  fnmatch) で deny される体験を改善するため、plugin 同梱の薄いラッパで
  機密ヒットを自動除外する案

## 0.3.2

Bash handler を **誤爆ガード緩和** 方向に再設計。autonomous 実行モード
(`--permission-mode auto` / `bypassPermissions`) を選んだユーザーが日常コマンドで
意図せず止められる問題を解消する。

### 主要な変更

1. **三態判定 `ask_or_allow` を新設** — 静的解析不能ケースを default=ask /
   auto/bypass=allow に切り替える。対象:
   - hard-stop metachar (`$`, バッククォート, `(`, `)`, `{`, `}`, `<<`, `<(`, fd-dup)
   - shell wrapper / インタプリタ (`bash -c`, `eval`, `python3 -c`, `sudo`,
     `awk`, `sed`, `xargs`, `parallel`, `time`, `!`, `exec` 等)
   - shell keyword / 制御構文 (`if`, `for`, `while`, `do`, `coproc` 等)
   - basename が透過対象でない絶対/相対パス実行 (`/bin/cat`, `./script`)
   - 残留 metachar (非安全リダイレクト `> out.txt`, quoted `'&2'` 等)
   - shlex.split / normalize 失敗
   - `env -i` / `env -u` / `env --` / `command -p` / `command --` 等のオプション付き
2. **前置き正規化を新設** — 以下の prefix は剥がして再判定し、確定 match なら
   全 mode で `deny` 固定:
   - 環境変数 prefix (`FOO=1`)
   - `env [ASSIGNMENTS...]` (option 無しのみ)
   - `command` / `builtin` / `nohup` (option 無しのみ)
   - 連鎖 (`nohup command cat .env`, `command env FOO=1 cat .env`)
   - 絶対/相対パスでも basename が `env` / `command` / `builtin` / `nohup` のもの
     (`/usr/bin/env FOO=1 cat .env`, `/bin/command cat .env`)
3. **glob 候補列挙 `_glob_operand_is_sensitive` を新設** — operand が glob
   (`*` `?` `[`) を含む場合、(a) operand 自身の literal stem と (b) 既定 rules の
   pt_stem で operand glob に fnmatch する候補を生成し、`is_sensitive` で 1 つでも
   True なら **deny 固定**。include/exclude の last-match-wins は既存ロジックで整合。
   - deny 例: `cat .env*`, `cat .env.*`, `cat *.envrc`, `cat id_rsa*`, `cat id_*`,
     `cat *.key`, `cat cred*.json`, `cat .e[n]v`, `cat [.]env`, `cat .en?`
   - allow 例: `cat *.log`, `cat .env.example*` (全候補が exclude 決着)
4. **`<` 入力リダイレクトの target 抽出** — hard-stop に該当する `< file` 形式は
   target を regex 抽出して先に operand scan に流す。target が機密一致なら全 mode
   で deny。heredoc (`<<EOF`), process substitution (`<(...)`), fd dup (`<&N`),
   数値 fd 前置 (`0<`) は regex で除外され opaque (`ask_or_allow`) に倒る。
5. **`time` / `!` / `exec` を opaque へ移動** — `_SHELL_KEYWORDS` から
   `_OPAQUE_WRAPPERS` に移動 (shell 文法要素 / プロセス置換挙動として統一)。
6. **`patterns.txt` 読込失敗 = bash handler は全 mode で `make_deny` 固定** —
   policy 欠如時に lenient で素通りすることを避ける。Read/Edit handler は
   `ask_or_deny` のまま (regression guard あり)。

### 挙動変更 (0.3.1 → 0.3.2)

| コマンド | mode | 0.3.1 | 0.3.2 |
|---|---|---|---|
| `cat .env*` | 全 mode | ask_or_deny | **deny** (glob 候補列挙) |
| `cat .e[n]v` | 全 mode | ask_or_deny | **deny** (glob 候補列挙) |
| `cat *.log` | 全 mode | ask_or_deny | **allow** (rules と非交差) |
| `FOO=1 cat .env` | 全 mode | ask_or_deny | **deny** (前置き剥がし) |
| `env cat .env` | 全 mode | ask_or_deny | **deny** (前置き剥がし) |
| `command cat .env` | 全 mode | ask_or_deny | **deny** (前置き剥がし) |
| `nohup cat .env` | 全 mode | deny (operand match) | deny (前置き剥がしで同じ結果) |
| `/usr/bin/env FOO=1 cat .env` | 全 mode | ask_or_deny | **deny** (basename=env 透過) |
| `cat < .env` | 全 mode | ask_or_deny | **deny** (target 抽出) |
| `bash -c 'date'` | default | ask | ask |
| `bash -c 'date'` | auto/bypass | deny (旧 ask が bypass で deny) | **allow** |
| `if true; then echo x; fi` | auto/bypass | deny (shell keyword fail-closed) | **allow** |
| `/bin/cat README.md` | auto/bypass | deny (path exec fail-closed) | **allow** |
| `echo foo > out.txt` | auto/bypass | deny (residual metachar) | **allow** |
| `cat .env` 等の確定 match | 全 mode | deny | deny (維持) |
| `patterns.txt 読込失敗` (bash) | default/auto | ask | **deny** |
| `patterns.txt 読込失敗` (bash) | bypass | deny | deny (維持) |

### 既知制限の追記

- `<` 入力リダイレクトの target 抽出は単純 regex。quote を厳密処理しないため
  `cat < "a file.env"` のような quoted space 名は false negative に倒る場合あり
- `_glob_candidates` は (op_stem + pt_stem) / (pt_stem + op_stem) の連結候補は
  **採用しない** (採用すると `cat *.log` が `.env.log` 候補で false-deny になるため)。
  代わりに「rule 自体が operand glob と直接 fnmatch する」場合のみ候補化する

## 0.3.1

0.3.0 の bash_handler を **unified operand scan** に再設計し、未知コマンド /
wrapper / VCS pathspec / 制御構文セグメント経由の機密 path bypass を塞ぐ。
Codex 自動レビューで累計 4 件の P1 指摘を受けた内容を一括解決。

### 主要な変更

1. **unified operand scan** — コマンド名ベースの allow-list (`_SAFE_READ_CMDS`)
   を廃止。全セグメントの非 option トークンを機密判定し、一致すれば **deny 固定**。
   未知コマンド + 機密 operand の bypass (`grep SECRET .env`, `base64 .env`,
   `timeout cat .env`, `busybox cat .env`) を全て塞ぐ。非機密 operand なら
   未知コマンドでも allow を維持 (`grep foo README.md`, `npm test` 等)。
2. **VCS pathspec / URI 対応** — `git show HEAD:.env`, `curl file://.env`,
   `user@host:/etc/.env` のようにコロンを含む operand は分割して各片の basename
   も機密判定する。
3. **glob operand → fail-closed** — `cat .env*`, `grep SECRET .e[n]v` のように
   `*` `?` `[` を含む operand は shell 展開結果を静的に追えないため **ask**。
4. **予約語追加** — `_SHELL_KEYWORDS` に `coproc` を追加 (0.3.0 で漏れていた)。
5. **escape 数え直し** — `_split_command_on_operators` のダブルクォート閉じ
   判定を「連続バックスラッシュの偶奇」でやり直し。`echo "\\"; cat .env` のような
   偶数バックスラッシュ run で閉じクォートを見落とす bypass を塞いだ (0.3.0.1
   に相当)。

### 挙動変更 (0.3.0 → 0.3.1)

| コマンド | 0.3.0 | 0.3.1 |
|---|---|---|
| `grep SECRET .env` | allow | **deny** |
| `base64 .env` / `xxd .env` / `hexdump .env` / `od .env` | allow | **deny** |
| `timeout 1 cat .env` / `nohup cat .env` / `busybox cat .env` | allow | **deny** |
| `git show HEAD:.env` / `curl file://.env` | allow | **deny** |
| `cp .env /tmp` / `mv .env backup` | allow | **deny** |
| `coproc cat .env` | allow | **ask_or_deny** |
| `cat .env*` / `cat [.]env` / `cat *.log` | allow | **ask_or_deny** |
| `echo "\\"; cat .env` (偶数 backslash) | allow | **deny** |
| `grep foo README.md` (非機密) | allow | allow (維持) |
| `npm test`, `date`, `pwd` | allow | allow (維持) |
| `git status && git log 2>/dev/null \|\| true` | allow | allow (維持) |

### 既知の false positive (0.3.1)

unified operand scan は「コマンドが実際に file を読むか」を判別しない。以下は
**deny になるが実際には値漏れしない** ケース:

- `echo .env` (文字列 `.env` を stdout に表示するだけ)
- `ls .env` (ファイル名メタデータを表示するだけ)
- `mkdir .env` (ディレクトリ作成のみ)
- `touch .env.new` (空ファイル作成のみ)

これらは hook の対象外にしたい場合、`patterns.local.txt` に `!.env.new` のような
明示 exclude を追加するか、引数をリテラル含まない形に書き換える運用になる。

## 0.3.0

Bash handler の静的解析を拡張。0.2.0 からの breaking change は「同じコマンドで
ask だったものが deny / allow に確定する」方向のみで、値が新たに LLM に露出する
方向の緩和は無い。

### 主要な変更

1. **セグメント分割** — `&&` `||` `;` `|` `\n` を quote-aware に分割して各
   セグメントを独立判定。`git status && git log || true` のような日常複合コマンドが
   allow 可能に。ただし任意のセグメントに機密 path が現れれば **deny 固定**
   (0.2.0 の「単一コマンド時の deny」と整合)。
2. **安全リダイレクト剥離** — `>/dev/null` / `1>/dev/null` / `2>/dev/null`
   / `&>/dev/null` / `>/dev/stderr` / `>/dev/stdout` / `2>&1` / `>&2` 等を
   トークン列から除外してから判定。`cat README.md 2>/dev/null` のような
   単なる stderr 黙殺が allow に。`> out.txt` のような通常ファイルへの
   リダイレクトは剥がさず **ask_or_deny**。
3. **hard-stop の縮小** — `$` `` ` `` `<` `(` `)` `{` `}` `\r` のみ hard-stop。
   `&` `|` `;` `>` `\n` はセグメント分割 / リダイレクト剥離で扱われる。
4. **クォート尊重のセグメント分割** — `echo "a && b"` のようにクォート内に
   演算子がある場合は分割しない。

### 挙動変更 (0.2.0 → 0.3.0)

| コマンド | 0.2.0 | 0.3.0 |
|---|---|---|
| `cat .env && pwd` | ask | **deny** |
| `false \|\| cat .env` | ask | **deny** |
| `cat .env; pwd` | ask | **deny** |
| `cat .env \| head` | ask | **deny** |
| `pwd\ncat .env` | ask | **deny** |
| `git status && git log 2>/dev/null` | ask | allow |
| `cat README.md 2>/dev/null` | ask | allow |
| `ls -la \| head -n 5` | ask | allow |

## 0.2.0

**breaking release** — 複数のセキュリティ強化と false-positive 増加方向の調整。
`SFG_CASE_SENSITIVE=1` の opt-out を除けば、感度は上がる方向にのみ変化する。

### 主要な変更

1. **Case-insensitive 評価を既定化** — `.ENV`, `ID_RSA`, `CREDENTIALS.JSON` を
   検出。旧挙動は `SFG_CASE_SENSITIVE=1` で復帰可能
2. **Bash handler を新設** — `cat .env`, `source .env` 等を **deny 固定**。
   間接アクセス (動的展開) は ask_or_deny (fail-closed)
3. **Edit/Write handler を新設** — 新規/既存問わず機密 path への書き込みを
   **deny 固定** (ask を挟まない)。MultiEdit は Claude Code 現行版で非搭載のため
   matcher 除外 (handler は復活時のため保持)
4. **deny reason にキー名ガイド** — dotenv 系への Write/Edit block 時、
   追加予定のキー名を reason に列挙して `.env.example` への移行を案内
5. **Submodule 内 tracked を Stop hook の検査対象に追加** — git 1.7+ 必要
6. **`foo.env` / `*.envrc` を dotenv 扱い + patterns.txt に `.envrc`/`*.envrc`** —
   matcher と engine 双方で direnv 対応
7. **fd ベース reader (TOCTOU 緩和)** — path の再 open を排除
8. **DATA タグ強化** — 固定 `guard="guardrail-v1"` marker、body の `</DATA>` /
   `<DATA` / `<data>` をエンティティ化、MAX_REASON_BYTES を 4KB → 3KB に縮小
9. **Matcher / patterns のロジックを `hooks/_shared/` に集約** — 両 hook で
   同じ実装を参照 (剥離防止)
10. **Windows fail-closed** — hook 冒頭で SIGALRM 非対応環境は deny exit
