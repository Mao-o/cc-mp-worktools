# Changelog

## 0.12.9

**修正 (patch bump)。** 先頭に BOM (U+FEFF) が付いた設定ファイルが「無い」扱いになっていたのを直した。

- `core/fs.py` の `load_json()` が UTF-8 で読んでいたため、BOM 付きの `package.json` は `JSONDecodeError` で「無い」扱いになり、purpose・`nextjs` / `react` のタグ・`major_dependencies`・`## Scripts`・script の `## Likely Commands` への昇格が消えていた (Node はこのファイルを読める)。`load_json()` と `read_text()` を `utf-8-sig` で読む。ファイルの途中にある U+FEFF は触らない
- `read_text()` を通る読み込みも同じ理由で影響を受けていたので、まとめて直る: `pyproject.toml` の description と主要依存・firebase 判定 (tomllib)、`composer.json`、`requirements*.txt`、`.env.example` の最初のキー、`.tool-versions` / `.python-version` の値 (BOM の文字が出力にそのまま混ざっていた)、`pytest.ini` の `python_files` など
- 読み込みの棚卸し: 設定ファイルを読むのは `core/fs.py` の 2 関数だけ。`core/dotnet.py` の `.sln` の読みは部分文字列の検索なので BOM に影響されず、対象外
- BOM なしのファイルの出力は変わらない。README に BOM の扱いを 1 段落足した
- 回帰テスト (`tests/test_bom.py`) を追加した。BOM の実文字はソースに入れず `chr(0xFEFF)` で作り、ソースに実文字が無いことも検査する

## 0.12.8

**修正 (patch bump)。** pytest の既定の名前 `test_*.py` が `tests/` の外にあると、テストとして数えられず `## Test Snapshot` が「tests: none detected」になっていたのを直した。

- `is_test_path()` がファイル名の `_test.` / `.test.` / `.spec.` とテスト用の dir 名しか見ておらず、名前が `test_` で始まる `.py` を見ていなかった。同じ出力の `## Likely Commands` は pytest の `python_files` の規則で探して `python -m pytest` を出すので、「テストが無い」と「pytest を流せ」が並んで矛盾していた。名前が `test_` で始まる `.py` (大文字小文字は区別しない) もテストとして扱う。`testing.py` / `test.py` / `attest_x.py` / `.py` 以外の `test_a.ts` は対象外のまま
- `is_test_path()` の呼び出し元で変わる出力: `## Test Snapshot` (`test_files` / `unit_tests` などの数が増え、`code_files` がその分減る)、`## Service Entry Points` (`test_*.py` が候補から外れる)、Domain Types (`--include-domain-types`) と Hub Files (`--include-hub-files`) の候補から `test_*.py` が外れる。ほかの呼び出し元は無い
- README の `## Test Snapshot` に、テストと数えるファイルの規則を足した
- 回帰テストを追加した (`is_test_path()` の表、`## Test Snapshot` の数と `## Likely Commands` が矛盾しないこと、4 つの呼び出し元それぞれ)

## 0.12.7

**修正 (patch bump)。** lockfile が repo の root にだけある JS workspace (pnpm / npm / yarn / bun の workspace の普通の形) で、workspace の package manager が消えていたのを直した。

- `detect_package_manager()` と workspace ごとの要約 (`describe_workspace()`) が lockfile を workspace の dir の中だけで探していたため、`apps/web` の中から起動すると `- package_manager:` の行・`## Scripts` の見出しの `(run: pnpm <name>)`・`## Likely Commands` の節が出なかった。root から起動したときも `- workspaces:` の行に pm が付かず、`cd apps/web && pnpm test` の形のコマンドも出なかった (README の記述・例と食い違っていた)
- workspace の dir に `package.json` があり、その dir 自身では pm が決まらないとき、repo の root まで遡った最も近い JS の lockfile (`pnpm-lock.yaml` / `pnpm-workspace.yaml` / `package-lock.json` / `yarn.lock` / `bun.lock` / `bun.lockb`) から取る。root を越えては遡らない。`uv.lock` / `poetry.lock` は遡らない (Python の project 自身の dir にあるのが普通)。workspace が自分の lockfile や他の pm (deno / cargo など) を持つ形の出力は変わらない
- README の workspace の節に、この解決の規則を足した
- 回帰テストを追加した (pnpm / npm / yarn / bun の lockfile × workspace の中から起動 / root から起動、入れ子、最も近い lockfile が勝つこと、workspace 自身の lockfile が変わらないこと、JS 以外の lockfile と package.json の無い dir は遡らないこと、repo の外へ遡らないこと)

## 0.12.6

**ドキュメントの修正 (patch bump)。** README を実際の出力に合わせた。実装・hooks・出力は変わらない。

- cwd が repo_root のサブディレクトリのとき、README は「既存ブロックは変更しない」と書いていたが、実際は `## Service Entry Points` が `(cwd: <dir>)` と `(repo-wide)` の 2 節に分かれ、`## Test Snapshot` は `(cwd: <dir>)` の範囲に切り替わる。説明と出力例を実際の見出しに書き直した
- `--max-output-chars` の節で `## Test Snapshot` / `## Service Entry Points` / `## Likely Commands` を「段階的削減の対象外」とだけ書いていたが、段階的な削減で収まらない極端な上限では最後の手段の打ち切りがかかり、これらの節も節の区別なく末尾から切れる (小さい上限では `## Test Snapshot` や `## Likely Commands` が消え、`## Service Entry Points` が途中で切れる)。この 1 文を足した
- README のこの 2 か所を読むテストを 4 件追加した (サブディレクトリのときの見出しと出力例、旧記述が戻っていないこと、極端な上限での打ち切りの記述)

## 0.12.5

**修正 (patch bump)。** 非 git ディレクトリの走査 (`walk_files`) が、`.git` がファイルの子ディレクトリ (git worktree / submodule) の中まで降りていたのを直した。

- 入れ子リポの境界判定が `.git` の存在をディレクトリ (`dirnames`) でしか見ておらず、worktree / submodule の `.git` (「gitdir: ...」を書いたファイル) は判定をすり抜けていた。通常の clone は直下のファイルだけで止まるのに、worktree だけが中まで展開され、Structure / Service Entry Points / workspaces がその 1 つに偏っていた
- `filenames` 側の `.git` も境界として扱い、marker gate 側 (`_is_candidate_dir`) の判定と揃えた
- 回帰テストを 3 件追加した (`.git` ファイルの子で降りない / `respect_subgit=False` では降りる / ルート自身が `.git` ファイルでも走査を止めない)

## 0.12.4

**テスト整理 (挙動の変更なし、patch bump)。** 製品コード・`hooks.json`・README の挙動は変わらない。

- 他のテストが同じ変異を殺す重複・包含の 5 件を削除した (`test_detectors` の firebase-functions タグなしの 1 件、`test_new_stack_detectors` の Swift / Scala / Elixir の package manager 3 件、`test_cli` の `--root` ヒントの 1 件)。各変異 (firebase-functions タグの無条件付与、pm の Swift / sbt / mix の脱落、ヒントの `--root` 欠落) は、削除後の suite も assertion の失敗で検出する
- 表駆動 + subTest に統合した (元のテスト名はケースのラベルとして残し、ケース数は維持): `test_detectors` の Firebase 検出、`test_pm` の優先順位、`test_new_stack_detectors` の dotnet の検出と package manager、`test_domain_types` の除外パスと候補ファイル上限
- `HasFirebaseMemoizationTest` を、`ctx.results` を直接読み書きする形から「2 回目の呼び出しの前にディスクを変えても結果が変わらない」という振る舞いの検査に書き換えた

## 0.12.3

icon と導入手順の追加 (挙動の変更なし、patch bump)。

- plugin の icon (`assets/icon.png`) を足した。`claude plugin validate` の plugin directory checks が出す `ICON_MISSING` を解消する

## 0.12.2

**テスト整理 (挙動の変更なし)。テストが作る git repo で、背景へ切り離される自動 maintenance を止めた (patch bump)。** 製品コード・`hooks.json`・README の挙動は変わらない。

### 背景

`git commit` は終わりに `git maintenance run --auto --detach` を起動する。git 2.55 は auto maintenance の既定の戦略が geometric で、小さな repo でも loose object が数件あるだけで repack が背景で始まりうる。その repack が `.git/objects/pack` に書いている間に、テストの `TemporaryDirectory` の後始末が走ると `Directory not empty` で落ちうる (object の hash 次第の偶発的な失敗)。この suite で repo を作るテスト (`test_cli` / `test_fs` / `test_git_progress`) は、この失敗の条件を満たしていた。修正前は、テストの git が開発者の `~/.gitconfig` と system の config も読んでいた。この suite での失敗はまだ観測していない (予防)。

### 変更 (テストのみ)

- `tests/_testutil.py`: repo を作る / commit する git は `git()` / `init_repo()` を通し、毎回 `maintenance.auto=false` / `maintenance.autoDetach=false` / `gc.auto=0` / `gc.autoDetach=false` を `GIT_CONFIG_COUNT` で渡す。`GIT_CONFIG_GLOBAL` は `tests/hermetic.gitconfig` (上の 4 設定と `receive.autogc=false` だけ) に向け、`GIT_CONFIG_NOSYSTEM=1` を当てる。`GIT_CONFIG_COUNT` はローカルの push の受け側 (`receive-pack`) に届かないため、global の fixture にも同じ設定を置く
- 製品コード (`core.git`) が起動する git は env を渡さず継承するので、`_make_repo` を使うテストクラスは新しい基底クラス `HermeticGitTestCase` を継承する
- 3 つの test module にあった `_git` / `_make_repo` の重複を、`_testutil` の helper に寄せた
- `tests/test_hermetic_env.py` (新規): 次を床として固定する
  - 起動された git の挙動 (`GIT_TRACE2_EVENT` の `child_start` で maintenance / gc の起動が 0 件)。陽性対照 (止めない commit では起動が見える) と、前提 (commit / `receive-pack` が trace に載る、上書きが起動の引数の env として helper に届く) を含む
  - 設定の出どころ別の検査 (env の `GIT_CONFIG_COUNT` が repo 自身の config に勝つ / global は fixture の 5 設定と完全一致 / system の config を読まない)。起動の仕方 (定数だけ・helper・製品コードの git) ごとに流し、外側の env に止めない側の値を置いて、当てる側が勝つことも見る
  - テストが `subprocess` で git を直接起動していないこと、`_make_repo` を使うクラスが基底クラスを継承していること
  - 測る道具 (起動を記録する spy、helper が env を引数で渡すこと) の自己確認
- 外側の env を外す (マージ前レビューの指摘): git の hook の中や `git -c` の配下から suite を流すと、外側の env に `GIT_DIR` / `GIT_WORK_TREE` / `GIT_CONFIG_PARAMETERS` / `GIT_TEMPLATE_DIR` などが入る。そのままだと helper の `init` / `config` / `commit` が外側の repo の config を書き換えて commit も足し、`GIT_CONFIG_PARAMETERS` は `GIT_CONFIG_COUNT` に勝って maintenance が黙って復活し、外側の template の pre-commit が helper の commit で走る
  - `tests/_testutil.py`: `OUTER_GIT_LEAK_ENV` (`GIT_DIR` / `GIT_WORK_TREE` / `GIT_INDEX_FILE` / `GIT_COMMON_DIR` / `GIT_OBJECT_DIRECTORY` / `GIT_ALTERNATE_OBJECT_DIRECTORIES` / `GIT_NAMESPACE` / `GIT_CONFIG` / `GIT_CONFIG_PARAMETERS` / `GIT_TEMPLATE_DIR`) と `hermetic_env()` (これらを外して `HERMETIC_GIT_ENV` を足す) を追加。`git()` は毎回 `hermetic_env()` を渡し、`HermeticGitTestCase` は env を当てたうえでこれらを外す
  - `tests/test_cli.py`: 非 git の root で製品コードを動かす 5 クラス (外側に `GIT_DIR` があると、製品コードがそちらの repo を読んで落ちていた) も `HermeticGitTestCase` を継承する
  - `tests/test_hermetic_env.py`: 外側の変数が helper の git と基底クラスの git に届かないこと、外側の repo の中身が前後で一致すること、外側の template が効かないことを床にした。helper が起動する git の全件 (`init` / `config` / `add` / `commit`) が `HERMETIC_GIT_ENV` の全項目を起動の引数として持つことも、起動を記録して見る (`init` だけ env を足さない形は maintenance の起動には差が出ないが、開発者の global の `init.templateDir` を読む)。設定の出どころ別の検査には外側の `GIT_CONFIG_PARAMETERS` を足した (定数だけの起動を除く)。製品コードのもう 1 つの起動経路 (`core.git.git_ls_files`) も、`core.git.run` と並べて env を継承することを見る

### 確認

空の HOME で suite 全体を `GIT_TRACE2_EVENT` 付きで 1 回ずつ流し、maintenance / gc の `child_start` を数えた。修正前は 30 件、修正後は 0 件。外側の env に `GIT_DIR` (別の repo を指す)・`GIT_CONFIG_PARAMETERS` (`maintenance.auto=true`)・`GIT_TEMPLATE_DIR` (失敗する pre-commit) を 1 つずつ置いて流した結果は、外側の repo の config と commit 数が不変で、suite が全件 OK、maintenance の `child_start` が 0 件。

## 0.12.1

### Fixed

- `hooks/hooks.json` の `${CLAUDE_PLUGIN_ROOT}` をダブルクォートで囲んだ。Codex 向けの `codex-hooks.json` の `${PLUGIN_ROOT}` も同様にクォートした。plugin の
  配置パスに空白が含まれると、コマンドが複数の語に分かれて hook が起動できなくなるため
  (Claude Code 2.1.281 の `claude plugin validate` が warning を出すようになった)。README 等の
  コマンド例も同じ形に揃えた。挙動の変更は無い

## 0.12.0

**monorepo / workspace 対応と巨大 repo の境界処理 (joa.2 / .15 / .25 / .31)**。
0.11.0 で導入した workspace manifest の発見を、検出・依存・env・コマンドの全経路に広げた。

### 改善

1. **root 直下に manifest が無い構成で stack / 依存 / env が欠落していた問題を修正**
   (joa.2, `core/context.py`, `core/workspaces.py` 新規, `detectors/*`,
   `collectors/dependencies.py` / `env_keys.py` / `nextjs_facts.py` / `scripts.py`,
   `renderer.py`, `core/firebase.py`) — dify (`api/pyproject` + `web/package.json`) は
   `stack: python, makefile` だけで next / react / typescript / docker と
   `major_dependencies` が出なかった。`ctx.all_deps` を全 package.json の union、
   pyproject は全件のテキスト、config file 由来の detector は root と各 workspace を
   探すようにした。ヘッダーに `- workspaces: api (uv: python, flask), web (pnpm: node,
   nextjs, react, typescript), ...` 行 (最大 8 件) を足し、2 workspace 以上で
   `monorepo` タグ。`## Env Keys` は全 workspace 合算、`## Next.js Facts` は Next.js の
   workspace を読んで `- app_dir:` を示す。Likely Commands に `cd api && uv run pytest` /
   `cd web && pnpm test` 形式で各 workspace の `test` / `dev` を最大 4 × 2 件。
   dify の stack: `node, typescript, nextjs, react, zod, jest, monorepo, python, uv,
   flask, pytest, makefile, docker`
2. **subtree モード (cwd が workspace の中) では manifest をその workspace に scope**
   (joa.2 (2)) — `package_manager` / `## Scripts` / `## Env Keys` の先頭 / script 昇格が
   cwd の manifest で出る。cwd 行は `(subdirectory of repo_root; manifests scoped to
   workspace api/)`。purpose だけは root の manifest / README のまま
   (`ctx.root_package_json`)。`cd <dir> &&` 形式の workspace コマンドは subtree モードでは
   出さない (scope 済みの manifest が本体のリストを担う)
3. **go.mod パーサ修正 + Gemfile / composer.json パーサ追加** (joa.15,
   `collectors/dependencies.py`) — 単行 `require github.com/x/y v1` が無視され、
   `github.com/labstack/echo/v4` の leaf が `v4` になっていた。`// indirect` を除外し
   `/vN` を落とす。`IMPORTANT_DEPENDENCIES` の `rails` / `rspec` / `laravel/framework` は
   これまで到達不能だったが、`gem 'rails', '~> 7.1'` と composer `require` を読んで
   有効化した。依存は manifest ディレクトリ順 (root → workspace) に集めるので、
   `api/` (Python) + `web/` (JS) では api の依存が先に並ぶ
4. **入れ子 marker 走査の「打ち切り」と「見られなかった」を区別** (joa.31, `core/fs.py`,
   `cli.py`) — `scan_nested_project_markers()` が `(found, complete)` を返し、訪問予算 /
   列挙上限 (ちょうど上限も含む) / `OSError` のいずれでも `complete=False`。gate は
   非ホームなら不完全を救済側 (フル解析) に倒す。順序非依存のテストで固定
5. **巨大 repo の上限** (joa.25, `cli.py`, `core/constants.py`, `collectors/hub_files.py`,
   `renderer.py`) — tracked files を `MAX_TRACKED_FILES` (100,000) で打ち切り、ヘッダーに
   `- tracked_files: 100000+ (truncated; counts below are lower bounds)`。Hub Files は
   候補が上限を超えると黙って消える代わりに `- skipped: N candidate files > --max-hub-scan
   M` の 1 行を出し、上限を `--max-hub-scan` で変えられるようにした

### テスト

`test_workspaces.py` (dify 型 fixture で stack / workspaces 行 / env / Next.js facts /
workspace コマンド / subtree scope) / `test_dependency_parsers.py` /
`test_scan_boundaries.py` を新設 (587 tests)。

## 0.11.0

**出力品質の一括改善 (2026-08 精査バックログ joa.1 / .5 / .6 / .7 / .13 / .14 / .18 /
.27 / .28 / .30)**。実 repo 7 件 (dify / sashida-qa-monorepo / affiliate01 /
everything-claude-code / worktools / lyrica / kighs) で修正前後の出力を比較して調整した。

### 改善

1. **Service Entry Points を 2 段 tier に再設計** (joa.1, `collectors/services.py`,
   `core/constants.py`) — 従来はディレクトリ名と名前トークンの加点だけで、テストパスの
   除外も無かった (dify では `api/services/errors/app.py` が先頭、`api/app.py` は 193 位。
   sashida では `__tests__/*.test.ts` が並んだ)。tier 1 (manifest が指すエントリ /
   `main.py` `__main__.py` `route.ts` 等のエントリ名 / `routes` `controllers` `handlers`
   と **top-level でない** `api/` 配下) を先に、tier 2 (`services` / `repositories` 等) は
   4 枠を確保して後に並べる。テストパス、`errors` / `types` / `models` / `components` /
   `static` / `config` 系ディレクトリ、dot-dir、`page.tsx` / `__init__.py` は候補外。
   同一ディレクトリは 4 件まで。dify: `api/app.py` / `api/controllers/*/app.py` +
   `api/repositories/*`。sashida: `apps/*/src/main.tsx` / `functions/src/index.ts` /
   `functions/src/api/**`。worktools: 8 plugin の `__main__.py` が先頭
2. **Structure ツリーのノイズ削減** (joa.7, `core/tree.py`, `core/constants.py`) —
   `DEFAULT_MAX_TREE_LINES` 100 → 60。`.github` / `.claude` / `.idea` / `tests` /
   `__tests__` 等 (`SKIP_TREE_CHILDREN`) は子を展開せず `…` で示し、root より下の
   dot-dir は出さない。1 ディレクトリの子は 10 件まで (`MAX_TREE_CHILDREN`、超過は
   `… (+N more dirs)`)。root 直下は上限を掛けない (dify の `web/` が隠れた事故から)。
   dify 87 → 49 行、sashida 88 → 45 行、worktools 56 → 45 行
3. **Likely Commands から Scripts の機械展開を外す** (joa.6, `collectors/scripts.py`) —
   `npm run <全 script>` の列挙で `## Scripts` と同じ 16 行が二重に出ていた。昇格するのは
   `dev` / `test` / `build` / `lint` / `typecheck` / `start` / `check` の最大 4 件。
   `## Scripts` の見出しに実行形 (`run: npm run <name>`) を示す。sashida 16+16 行 → 16+2 行
4. **Likely Commands の各コマンドに根拠条件** (joa.14 / joa.28 / joa.30,
   `collectors/scripts.py`, `core/pytest_config.py` 新規) — `docker compose up` は
   compose ファイルがあるときだけ (Dockerfile のみは `docker build .`)、`mise install` は
   mise config があるときだけ (`.tool-versions` のみは `asdf install`)。Python のテスト
   実行はテストファイル (pytest の `python_files`。pytest.ini / pyproject / tox.ini /
   setup.cfg の上書きを読む) と pytest の宣言 (manifest / requirements / pytest 設定)
   の両方があるときだけ。宣言が無ければ `python -m unittest discover -s <最浅の
   テストディレクトリ>` (同深度に複数あれば `-s` 無し)。everything-claude-code の
   `mise install` (asdf repo) → `asdf install`
5. **purpose 推定の優先順と README 解析** (joa.13, `cli.py`, `core/util.py`) —
   root の package.json → pyproject `[project]` / `[tool.poetry]` → pubspec / Cargo /
   composer → README。README は HTML ブロック (`<p align=center>` 〜 `</p>`) 内・
   `<a href` を含む行・記号/絵文字で始まる行を飛ばす。あわせて `truncate_purpose` の
   文末判定を「`.` は直後が空白か末尾のときだけ」に変更 (`Node.js` / `v2.0` で切れて
   `This is the Node.` になっていた)。dify: `📌 Introducing Dify Workflow ...` →
   `Dify is an open-source platform for developing LLM applications.`
6. **Repo-Specific Notes に根拠を埋め込む** (joa.18, `collectors/repo_notes.py`) —
   `api-related files are concentrated; inspect API layer early` を
   `api layer: functions/src/api/ (55 files)` に。top-level の `api/` は Structure で
   見えているので出さない。features/components は最大のディレクトリとファイル数を示し、
   firebase / integration-test の note にも件数を付ける
7. **test_dir 集約の退化判定を「先頭セグメントがワイルドカード」に** (joa.27,
   `core/util.py`) — `*/*/*/*/__tests__` のような位置情報の無い行が sashida で 2 本
   出ていた。先頭が literal のパターンだけ集約し、それ以外は先頭ディレクトリで再分割。
   あわせて `- test_dir:` 行は 5 本まで (超過は `… (+N more)`)
8. **SessionStart の matcher を `startup|clear|compact` に** (joa.5, `hooks/hooks.json`,
   `README.md`) — `resume` / `fork` では transcript に最初の注入が残っており二重化する
   だけだった。公式 hooks リファレンス (Matcher patterns / SessionStart 表) で
   matcher が source 値の完全一致リストとして評価されることを確認済み
9. **workspace manifest の発見** (joa.2 の基盤、`core/context.py`) —
   `ctx.workspace_dirs` / `package_json_manifests()` / `pyproject_manifests()` を追加
   (tracked files から深さ 3 以内・12 件まで)。この版では Service Entry Points の
   manifest エントリと purpose 推定が利用する。stack / 依存 / env の workspace 対応は次版

### テスト

`test_tree_noise.py` / `test_purpose.py` / `test_pytest_config.py` /
`test_workspace_manifests.py` を新設し、services / scripts / collectors / path
aggregation の既存テストを新仕様に更新。

## 0.10.0

**言語サポート拡張 (Swift/.NET/Scala/Elixir/CMake) / dead option 整理 /
テスト実行体験・カバレッジ改善 (v0.10)**。2026-08 精査バックログの続き。

### 改善

1. **Swift/.NET/Scala/Elixir/CMake の detector が無く、該当スタックの
   repo では出力が Structure のみに退化していた問題を修正**
   (`detectors/swift_stack.py`, `detectors/dotnet_stack.py`,
   `detectors/scala_stack.py`, `detectors/elixir_stack.py`,
   `detectors/cmake_stack.py` 新規, `core/pm.py`, `collectors/scripts.py`,
   `core/constants.py`, `README.md`) — `CODE_EXTENSIONS` は既に
   `.swift`/`.cs`/`.scala` を数えており Test Snapshot には反映されるのに
   stack タグも Likely Commands も出ない非対称な状態だった。
   `Package.swift`/`*.csproj`+`*.sln`/`build.sbt`/`mix.exs`/
   `CMakeLists.txt` を判定条件に、`swift`/`dotnet`/`scala`/`elixir`/`cmake`
   の stack タグを追加し、`core/pm.py` にも `swift`/`dotnet`/`sbt`/`mix`
   package_manager 値を追加して `## Likely Commands` に `swift build`/
   `swift test`、`dotnet test`、`sbt test`/`sbt compile`、`mix test` を
   提案するようにした。**cmake だけは package_manager 化も Likely Commands
   への提案もしていない**: ビルドディレクトリ・generator の慣習
   (in-source か out-of-source か、CMake のバージョンによる差異) が
   標準化されておらず、単一のコマンドを安全に提案できないと判断したため
   (stack タグのみ付与)。`PROJECT_MARKERS` には `*.sln` が抜けていたため
   追加した (`*.csproj` は既存だが `*.sln` 単体のリポジトリが marker gate
   で落ちる非対称が残っていた)。`README.md` の検出スタック一覧を同期した

### 保守

2. **`--format` フラグの `json`/`human` が argparse の choices に定義される
   だけで値を参照する dispatch 経路が無く、指定しても常に markdown 固定
   だった dead option を整理** (`cli.py`, `README.md`,
   `skills/session-facts/SKILL.md`) — 同梱の `hooks/hooks.json` /
   `hooks/codex-hooks.json` / `SKILL.md` は元々 `--format markdown` のみを
   使っており、この変更で壊れる呼び出しは無い。choices を `("markdown",)`
   のみに縮小し、`--format json`/`--format human` は argparse エラーで
   明示的に拒否するようにした (機械可読な出力が必要な場合は既存の
   `--emit subagent-json` を使う旨を `--help` と README/SKILL.md に明記)
3. **共有テストヘルパー (`tests/_testutil.py`) がトップレベル名で
   import されているため、`python3 -m unittest discover tests` 以外の
   実行経路 (単体テスト指定・pytest) で `ModuleNotFoundError` になり
   1 件だけデバッグしたい場面で原因を誤認しやすかった問題を修正**
   (`tests/__init__.py`) — ディレクトリ探索は探索先自体を sys.path に
   追加するため通っていたが、`python3 -m unittest tests.test_cli` のような
   モジュールパス指定や `pytest` はテストディレクトリ自体を sys.path に
   追加しないため落ちていた。`tests/__init__.py` (元々空) が自分自身の
   ディレクトリを sys.path に足すようにし、呼び出し側 (ディレクトリ探索を
   使う機械ゲート・CI) を一切変えずに 3 経路すべてで解決するようにした
4. **services/env_keys/nextjs_facts/pm(優先順位)/walk_files(nested .git 含む)/
   主要 detector 群 (node_typescript, nextjs, python_stack, java_stack,
   docker, claude_plugin, deno, react_vite, testing, prisma, taskrunner)
   にユニットテストが無かった問題を修正**
   (`tests/test_services.py`, `tests/test_env_keys.py`,
   `tests/test_nextjs_facts.py`, `tests/test_pm.py`,
   `tests/test_main_detectors.py` 新規, `tests/test_fs.py`,
   `tests/test_cli.py` に `--format` の argparse エラーテストを追加) —
   flutter/mise/firebase 以外の detector と、services/env_keys/
   nextjs_facts/pm.py の優先順位表/walk_files の SKIP_DIRS・nested .git
   境界・件数上限が未検証だった (`--format` の argparse エラー・`- more:`
   ヒント・`custom/` 読込失敗の隔離は既存の `tests/test_cli.py`/
   `tests/test_registry.py` で既にカバー済みと判明したため、それぞれ
   本バッチの一部として追加/現状追認のみ行った)。合計 143 件のテストを
   追加 (344 -> 487)
5. **新設した Elixir/CMake detector が `stack: elixir`/`stack: cmake` や
   `mix test` を報告する一方、`CODE_EXTENSIONS` に `.ex`/`.exs`
   (および CMake が実際にビルドする C/C++ の `.c`/`.cc`/`.cpp`/`.h`/
   `.hpp`) が未登録のままで、Test Snapshot / Service Entry Points が
   対象言語のソース・テストファイルを黙って読み飛ばしていた問題を修正**
   (`core/constants.py`, `tests/test_new_stack_detectors.py`) —
   マージ前レビューの指摘。Swift/.NET/Scala は `.swift`/`.cs`/`.scala`
   が既に登録済みだったため上記 1 の対称性は破れていなかったが、Elixir
   は新規追加した拡張子が無く、`lib/*.ex`/`test/*_test.exs` が
   Test Snapshot に一切現れない状態だった。同じ構造の穴が CMake 側
   (CMakeLists.txt 自体はビルド定義でありソースではないため、実ソース
   である C/C++) にも無いか確認し、同様に登録した。`CODE_EXTENSIONS`
   への拡張子追加のみで既存 collector のロジックは変更していないため
   他スタックの出力には影響しない (`CODE_EXTENSIONS` の参照元は
   `collectors/services.py`/`collectors/tests.py` の 2 箇所のみで、
   `python_stack.py` のファイル比率判定や `hub_files.py` の走査は
   それぞれ独立した拡張子集合を使っており本変更の影響を受けないことを
   確認済み)。回帰テスト (`ExtensionRegistrationTest`) を追加し、
   Elixir/CMake それぞれの Test Snapshot が固定レイアウトで正しく
   ファイルを数えること、Elixir の Service Entry Points が
   `lib/app/services/*.ex` のような SERVICE_DIR_MARKERS 配下のファイルを
   拾うこと (`lib/app.ex` のような bare 配置は `lib` 自体が
   SERVICE_DIR_MARKERS に無いため本修正後も対象外のまま) を固定。
   5 件追加 (487 -> 492)
6. **マージ前レビューの指摘 2 件を修正**
   (`core/constants.py`, `collectors/scripts.py`, `README.md`,
   `tests/test_new_stack_detectors.py`, `tests/test_scripts.py`) —
   (a) 上記 5 の `CODE_EXTENSIONS` 追加が C/C++ の `.cc`/`.cpp`/`.h`/`.hpp`
   のみで、CMake プロジェクトで同様によく使われる `.cxx`/`.hxx`/`.hh` が
   抜けていたため追加し、`ExtensionRegistrationTest` に固定した。
   (b) `collectors/scripts.py` の `## Likely Commands` で Scala/Elixir/
   Swift/.NET (`sbt`/`mix`/`swift`/`dotnet`) の提案が `pm ==` の
   `elif` チェーンにぶら下がっていたため、`core/pm.py` が返す primary
   package manager が別スタックに奪われる root (例: `package-lock.json`
   と `App.sln` が同居し pm が `npm` になる) では `DotnetStackDetector`
   が `stack: dotnet` を報告していても `dotnet test` が一切出なかった。
   今回追加した 4 スタックの分岐のみ `pm` 判定から `ctx.stack` 判定
   (`if "dotnet" in stack:` 等、複数スタック共存時はそれぞれ加算) に
   差し替え、既存スタック (node/python/go/java 等) の分岐は変更していない。
   回帰テストは修正前に落ちることを確認済み。2 件追加 (492 -> 494)
7. **マージ前レビューの指摘 2 件を修正**
   (`collectors/scripts.py`, `detectors/dotnet_stack.py`, `core/pm.py`,
   `core/constants.py`, `README.md`, `tests/test_scripts.py`,
   `tests/test_new_stack_detectors.py`, `tests/test_fs.py`,
   `tests/test_cli.py`) —
   (a) 上記 6(b) の修正後も `## Likely Commands` の `_likely_commands()` は
   PM 由来のコマンド (npm scripts 等) を先に積み、Scala/Elixir/Swift/.NET
   由来のコマンドをその後ろに積んでから `deduped[:max_items]` で切り詰めて
   いたため、co-located な npm プロジェクトが `max_script_entries`
   (既定 16) 件以上の scripts を持つ root では `dotnet test` 等が切り詰め
   で再び消える回帰が残っていた。スタック由来コマンドを
   `priority_commands` という別リストに積み、最終結合を
   `priority_commands + commands` (スタック未検出時は空リストの結合=
   無変化) にして切り詰め前に優先配置するよう修正。回帰テストは
   npm scripts 16 件 + `App.sln` の fixture で `dotnet test` が
   修正前に落ちることを確認済み。
   (b) `DotnetStackDetector`/`core/pm.py`/`PROJECT_MARKERS` が
   `*.csproj`/`*.sln` しか見ておらず、ソリューションを持たない F#
   (`*.fsproj`)/VB.NET (`*.vbproj`) 単体の repo が dotnet と認識されな
   かったため、3 箇所に `*.fsproj`/`*.vbproj` を追加し、
   `CODE_EXTENSIONS` にも `.fs`/`.fsx`/`.vb` を追加して Test Snapshot /
   Service Entry Points が対象ソースを読み飛ばさないようにした。
   README の `.NET` marker 説明も同期。指摘 (b) は「non-git かつ marker gate
   経由でも弾かれうる」ことも指摘しており、`PROJECT_MARKERS` への追加だけ
   だと glob 判定側 (`core/fs.py::scan_project_markers()`) が実際に
   `*.fsproj`/`*.vbproj` を glob パターンとして拾うかは別問題のため、
   detector 単体テストとは別に non-git な marker gate 経由の end-to-end
   テスト (`tests/test_cli.py`) と `has_project_markers()` の glob テスト
   (`tests/test_fs.py`) を追加して閉じた。指摘 (a) の回帰テストは
   本修正直前バージョンの `collectors/scripts.py` を隔離コピーへ差し替えて
   実際に fail することを確認済み (ロジックの手動再実装ではなく実コード)。
   9 件追加 (494 -> 503)
8. **マージ前レビューの指摘 2 件を修正**
   (`core/constants.py`, `core/fs.py`, `detectors/swift_stack.py`,
   `collectors/scripts.py`, `README.md`, `tests/test_fs.py`,
   `tests/test_new_stack_detectors.py`, `tests/test_scripts.py`,
   `tests/test_cli.py`) —
   (a) 上記 7 で `.fs`/`.fsx`/`.vb` を `CODE_EXTENSIONS` に追加した際、F# の
   signature file 拡張子 `.fsi` (同名 `.fs` の公開宣言を分離する慣習的な
   ペア) が抜けており、`.fsi` にしか無い公開宣言が Test Snapshot /
   Service Entry Points から見えなくなっていた。`.fsi` を追加し、
   `ExtensionRegistrationTest` に固定した。
   (b) `Package.swift` の無い Xcode-only な Swift app (`App.xcodeproj`/
   `App.xcworkspace` + `.swift` ソースのみ) が `detectors/swift_stack.py`
   でも `PROJECT_MARKERS` でも一切認識されず、non-git root では marker
   gate で facts が丸ごと消え、git root でも `stack: swift` が出ない
   非対称があった。`*.xcodeproj`/`*.xcworkspace` はどちらも Xcode の
   バンドル形式でディレクトリだが、`core/fs.py::scan_project_markers()`
   の glob 判定はエントリ名のみで file/dir を区別しないため gate 側は
   ディレクトリでもそのまま動くことを実測で確認済み (marker gate 自体への
   追加コード変更は不要、`PROJECT_MARKERS` へのタプル追加のみ)。detector
   側は `Path.glob()` で判定 (同じ理由で file/dir 区別不要)。
   `## Likely Commands` の `swift build`/`swift test` は SwiftPM 専用の
   コマンドで、Xcode-only project には scheme 指定が要る `xcodebuild` の
   代わりにはならないため、`"swift" in stack` だけでなく `Package.swift`
   の実在 (`package_manager == "swift"`、または直接の exists() チェック)
   も条件に加えて絞り込んだ。README の Swift 行・Likely Commands 節にも
   この非対称を明記した。
   **修正中に副作用を追加検出**: `*.xcodeproj`/`*.xcworkspace` を
   `PROJECT_MARKERS` に足すと、git 管理外の Xcode-only root がこれまで
   拒否されていた marker gate を素通りし、`core/fs.py::walk_files()`
   (非 git 経路のファイル走査) が bundle 内部
   (`project.pbxproj`/`xcuserdata/`/`xcshareddata/xcschemes/` 等、
   ソースではなくビルドメタデータ) まで丸ごと拾ってしまい、`##
   Structure` が本来のソースツリーを差し置いてこのノイズで埋まる回帰を
   実機確認で発見した (git root は `.gitignore` が大半を除外するため
   影響が薄いが、非 git root にはそれが無い)。`SKIP_DIRS` は完全一致の
   ディレクトリ名集合で、bundle のディレクトリ名は stem がプロジェクト
   固有 (拡張子のみ固定) のため表現できず、`walk_files()` に
   `.xcodeproj`/`.xcworkspace` 接尾辞での descend 抑止を追加して閉じた
   (dotdir 抑止と同じく `skip_dirs` 引数を介さない無条件ロジック)。
   回帰テストは (1) `App.xcodeproj` のみの fixture で `stack: swift` が
   修正前は空リストになること、(2) 同 fixture で `## Likely Commands` に
   swift コマンドが出ないこと、(3) `.fsi` が `CODE_EXTENSIONS` に無いこと、
   (4) `.fsi` ファイルが Test Snapshot の `code_files` から漏れること、
   (5) `App.xcodeproj`/`App.xcworkspace` が non-git marker gate で修正前は
   「no project markers found」になること、(6) `walk_files()` が bundle
   内部のファイルを拾ってしまうこと、(7) 実際の `## Structure` に
   bundle 内部が出てしまうこと、の 7 点が修正前に fail することを、
   本修正直前バージョンの `core/constants.py`/`detectors/swift_stack.py`/
   `collectors/scripts.py`/`core/fs.py` を隔離コピーへ差し替えて確認済み。
   `Package.swift` 単体の既存挙動は変更前後で同一であることも同じ隔離
   コピーで確認済み (2 件は元々 pass)。10 件追加 (503 -> 513)
9. **マージ前レビューの指摘 2 件を修正 + 新設 5 stack の標準ファイル形式棚卸し**
   (`detectors/swift_stack.py`, `detectors/dotnet_stack.py`, `core/pm.py`,
   `core/constants.py`, `README.md`, `tests/test_new_stack_detectors.py`,
   `tests/test_scripts.py`, `tests/test_fs.py`, `tests/test_cli.py`) —
   (a) `detectors/swift_stack.py` の Xcode-only 分岐 (`*.xcodeproj`/
   `*.xcworkspace` の存在のみで `stack: swift` を付ける経路) は Xcode
   project/workspace 自体が Swift 専用ではないため、`.m`/`.mm` のみの
   legacy Objective-C project でも Xcode bundle さえあれば誤って `swift`
   と判定していた。tracked files (`ctx.tracked_files`) に `.swift` が
   1 件以上あることをこの分岐の追加要件にし、`Package.swift` 分岐は
   変更していない。Objective-C 専用 fixture (`.m`/`.mm` のみ、tracked
   files が空のケースも含む) で修正前に実際に `["swift"]` を返してしまう
   ことを確認してから修正。
   (b) `detectors/dotnet_stack.py`/`core/pm.py`/`PROJECT_MARKERS` が
   `*.sln` (classic 形式) のみを見ており、.NET SDK 9+/Visual Studio
   17.10+ が生成する新しい XML ベースの solution 形式 `*.slnx` を認識
   できなかった (member `*.csproj`/`*.fsproj`/`*.vbproj` がサブディレクトリ
   にあり root に `*.slnx` のみのレイアウトが `dotnet` と判定されず、
   `dotnet test` の提案も出ない)。3 箇所すべてに `*.slnx` を追加し、
   `*.fsproj`/`*.vbproj` 追加時 (上記 7(b)) と同じ形で detector 単体・
   `core/fs.py::has_project_markers()` の glob マッチ・non-git marker gate
   経由の end-to-end の 3 層でテストを固定した。
   あわせて、新設 5 stack (swift/dotnet/scala/elixir/cmake) それぞれについて
   「公式ツールチェーンが生成・認識する標準的な project/manifest/solution
   形式とソース拡張子」の棚卸しを行った。採否 (理由付き):
   - **採用**: dotnet `*.slnx` (上記 (b))。scala `.sc` (`CODE_EXTENSIONS` の
     み) -- Scala のスクリプト/worksheet 拡張子 (`scala script.sc`、
     Ammonite、scala-cli) で、`.scala` 単体では拾えないソースが Test
     Snapshot/Service Entry Points から漏れていた同型の穴。
     `detectors/scala_stack.py`/`core/pm.py`/`PROJECT_MARKERS` へは
     意図的に**追加していない** (次項参照)。
   - **除外 (理由付き)**: dotnet `*.slnf` (solution filter) はそれ単体では
     成立せず常に既存の `.sln` を参照する副次ファイルであり、それ自体が
     project/solution ファイルではない。dotnet `Directory.Build.props` も
     同様に、配下の project 群に設定を暗黙 import させる共有プロパティ
     ファイルであって project/solution ファイルそのものではない。
     `detectors/dotnet_stack.py`/`core/pm.py` は go/rust/ruby/php/java の
     各 detector と同じ「root 直下のみを見る」規約 (`test_nested_csproj_is_
     not_detected` で固定済み) を採っており、この規約は
     `PROJECT_MARKERS` の nested search 有無とは独立した stack タグ側の
     設計判断のため、いずれもこの規約に照らして「project/solution
     ファイルそのものではない」ことを理由に見送った (marker gate 側の
     nested search 到達可否は、この決定とは別の話であり根拠にしていない)。
     scala `build.sc` (Mill のビルドファイル) は `detectors/scala_stack.py`
     に追加すると `collectors/scripts.py` の既存 `if "scala" in stack:`
     分岐が無条件で `sbt test`/`sbt compile` を提案するため、sbt を
     使わない Mill 専用 project に対して**誤ったコマンド**を提案して
     しまう (未検出ではなく誤検出という質的に異なる害のため、
     `scripts.py` 側の build-tool 分岐追加を伴わない今回のスコープでは
     見送り、拡張子の `.sc` のみ登録するに留めた)。elixir `.heex`
     (Phoenix テンプレート) は `CODE_EXTENSIONS` が他スタックでも
     テンプレート/マークアップ形式 (`.html`/`.erb` 等) を含めていない
     線引きに合わせ除外。cmake `CMakePresets.json` は CMake の仕様上
     常に同じディレクトリの `CMakeLists.txt` とセットでしか機能せず、
     既存の `CMakeLists.txt` の直接チェックで既にカバーされるため
     追加の gate 効果が無い。cmake 由来での `.m`/`.mm` (Objective-C)
     追加は根拠が薄いため見送り (指摘 (a) の Swift 側修正と対称の判断)。
     swift は `Package.swift`/`*.xcodeproj`/`*.xcworkspace` が既に登録済み
     で `Package.resolved` は lock file のため marker 化不要と判断し、
     既存のまま変更なし。dotnet の `.fs`/`.fsi`/`.fsx`/`.vb`/`.cs` は
     `CODE_EXTENSIONS` に既登録で変更なし。
   9 件追加 (513 -> 522)

10. **マージ前レビューの指摘 1 件を修正 (solution のみの root が member
    project の中身を見ずに dotnet 判定されていた問題)**
    (`core/dotnet.py` 新規, `detectors/dotnet_stack.py`, `core/pm.py`,
    `README.md`, `tests/test_new_stack_detectors.py`, `tests/test_pm.py`,
    `tests/test_scripts.py`) — root 直下の `*.sln`/`*.slnx` は、それ単体
    では .NET の証拠にならない。Visual Studio の solution は native C++
    project (`*.vcxproj`) のみで構成できるため、C++ 専用 solution の
    root でも `stack: dotnet`/`package_manager: dotnet` が付き
    `dotnet test` まで提案されてしまっていた (`*.vcxproj` のみを参照する
    `.sln` 固定 fixture で修正前に実際に `["dotnet"]`/`"dotnet"` を
    返すことを確認してから修正)。root 直下に `*.csproj`/`*.fsproj`/
    `*.vbproj` があれば従来通り即 dotnet とし、solution ファイルしか
    無い場合だけ solution 本文を読み、managed project の参照
    (`*.csproj`/`*.fsproj`/`*.vbproj` いずれかの拡張子文字列、大小文字
    区別なし) を含むときのみ dotnet と判定するようにした。classic
    `.sln` の `Project(...) = "Name", "path\App.csproj", ...` 行、
    `.slnx` の `<Project Path="src/App.csproj" />` 要素のどちらも同じ
    部分文字列一致で拾える。solution が読めない/空の場合は dotnet と
    判定しない (fail-closed)。この判定はこれまで
    `detectors/dotnet_stack.py`/`core/pm.py` に別々に手書きされ重複して
    いたが、`core/dotnet.py::has_dotnet_project()` に一本化し両方から
    呼ぶようにした (2 箇所が独立にドリフトする方が、gradle の単純
    `exists()` 重複より実害が大きいと判断したため — gradle 側は
    `core/pm.py`/`detectors/java_stack.py` のまま変更なし)。
    3 件追加 (522 -> 525)

## 0.9.0

**Firebase 判定の一本化 / Domain Types の代表性改善 / README 同期 (v0.9)**。
2026-08 精査バックログの続き。

### 不具合修正

1. **FirebaseDetector が firebase.json/.firebaserc・firebase-admin・Python/Flutter
   依存を見ておらず、Cloud Functions 専用 repo や Python バックエンドで
   `firebase` スタックタグが常に欠落していた問題を修正**
   (`detectors/firebase.py`, `core/firebase.py` 新規,
   `collectors/repo_notes.py`) — 従来は root package.json の
   `firebase`/`@firebase/*` のみを見ており、`collectors/repo_notes.py` 側は
   別途もう少し広い条件 (firebase.json 存在・firebase-admin・pyproject の
   firebase-admin) を独自に持っていて 2 実装が乖離していた (実測: root に
   firebase.json、functions/ に firebase-functions を置くモノレポで
   `stack` から firebase が丸ごと欠落するのに `## Repo-Specific Notes` 側
   は検出していた)。判定を `core/firebase.py::has_firebase(ctx)` に一本化
   し、firebase.json/.firebaserc の存在、npm の
   firebase-admin/firebase-functions/@firebase/*、Python の firebase-admin
   (pyproject.toml に加えて requirements*.txt も走査)、Flutter の
   firebase_core (pubspec.yaml) を検出条件に追加した。stack タグは
   `firebase` に加え、root package.json に `firebase-functions` が直接
   依存として入っている場合は `firebase-functions` も区別して付与する
   (Cloud Functions 専用リポジトリと判別できるように)。`has_firebase()` は
   detector・collector の両方から 1 回の解析につき呼ばれるため
   `ctx.results` にメモ化し、Python 依存の requirements*.txt 走査 (最大 6
   ファイル) が二重に走らないようにした。**Python 側の判定は当初
   pyproject.toml/requirements*.txt 全文に対する部分一致だったため、
   `name = "firebase-admin-helper"` のような無関係な記述や
   `not-firebase-admin` のような類似パッケージ名でも `firebase` タグが
   誤って付いていた。pyproject.toml は `tomllib` (0.6.0 では環境間の
   挙動差を避けるため見送っていたが、本プロジェクトが Python 3.11+ を
   前提にしたことで見送り理由が解消) で構造的に解析し、`[project]
   dependencies`・`[project.optional-dependencies]` 各グループ・
   `[tool.poetry.dependencies]`・レガシー
   `[tool.poetry.dev-dependencies]`・`[tool.poetry.group.*.dependencies]`・
   PEP 735 `[dependency-groups]` 各グループに加え、`[tool.uv]` の
   `dev-dependencies`・`[tool.pdm.dev-dependencies]` 各グループ・
   `[tool.hatch.envs.*]` の `dependencies`/`extra-dependencies` を対象に
   宣言済み依存名を集める。requirements*.txt 側は各行から PEP 508 の
   名前部分のみを抽出する (`#` コメント・`-r`/`-e`/`--` オプション行・
   `;` marker・`[extras]`・バージョン指定子・`@ url` を除去)。両方とも
   名前を PEP 503 正規化 (小文字化 + `-`/`_`/`.` の連続を `-` に統一) した
   上で `firebase-admin`/`firebase-functions` と完全一致するかで判定する
   (npm 側の `ctx.all_deps` は元々 dict のキー一致であり同種の穴は無い
   ことを確認済み)。TOML の parse 失敗 (壊れた構文、深いネストによる
   `RecursionError` 含む) は例外を握りつぶし「検出しない」に倒す**。
   **requirements*.txt のレガシー VCS 形式
   (`git+https://.../pkg.git#egg=pkg`、`-e` 付き editable 行も含む) は
   名前トークンが `#egg=` fragment にしかなく上記の行頭抽出では拾えず
   検出漏れになっていた (旧来の全文部分一致ではこの断片ごと拾えていたため、
   ここは退行) ため、`#egg=` の値 (`&`/`[` の手前まで) を通常の抽出より
   優先して名前として採用するよう追加修正した**。
   **Flutter 側 (pubspec.yaml) の判定もファイル全体に対する `firebase_core:`
   行の正規表現一致だったため、`dependencies` 配下かどうかを区別せず、
   無関係な top-level セクション (独自ツール設定や `flutter:` セクションなど)
   直下や、その配下のさらに深いネストにある同名キーにも誤ってマッチして
   いた (実測: 無関係な top-level セクション `custom_tool:`/`flutter:` の
   直下、および `flutter:` 配下にネストした `dependencies:` の子、の
   いずれに `firebase_core:` キーを置いても `firebase` タグが誤って付く
   ことを確認)。pubspec.yaml の
   `dependencies`/`dev_dependencies`/`dependency_overrides` セクション直下
   (セクション最初の子行のインデント幅を基準とする 1 階層のみ) にある
   `firebase_core:` キーだけを対象にするよう走査範囲を限定した (フロー形式
   `dependencies: { firebase_core: ... }` のインライン依存宣言は対象外の
   まま非検出に倒す)**
2. **出力に埋め込むコマンドヒントのうち `--help` を指す方が解析対象
   ディレクトリを引数に含んでおらず、別ディレクトリからコピー実行すると
   ヘッダーに表示されているディレクトリとは異なる (実行したエージェントの
   cwd の) 結果が返る問題を修正** (`renderer.py`) — `--force-walk` を指す
   ヒント側は既に別リリースで `--root` 込みに直っていたが、`--help` を
   指すヒントは同じ構造のまま残っていた。ヒント生成を
   `renderer.py::build_rerun_hint()` に一本化し、両方のヒントが解析対象の
   `--root` を必ず含むようにした (このヒントの実行可能性の修正はこれで
   3 度目 — 過去に「python3 プレフィックス欠落」「パス未クォート」を
   それぞれ直している。1 箇所に集約したことで今後の同種の欠落は 1 回の
   修正で両方に効く)。**外部レビュー追加指摘**: この `--help` ヒントは
   サブディレクトリを `--root` に指定して解析した場合でも埋め込む値が
   `ctx.root` (git top level) のままで、ヒントをコピー実行するとリポジトリ
   全体が再解析され元の cwd スコープ (`## Subtree` や絞り込み) を黙って
   失っていたため、埋め込む値を解析した元のパス (`ctx.cwd` がリポジトリ内
   ならそれ、スコープ付きパスが無い場合のみ `ctx.root`) に変更した
   (`core/context.py::RepoContext.rerun_root` 新設)

### 改善

3. **Domain Types が候補ファイルを先頭から順に走査し件数上限に達した時点で
   打ち切るため、型定義が集中している 1 ファイルにだけ表示が偏っていた
   問題を修正** (`collectors/domain_types.py`) — ファイルあたりの表示上限
   (3 件) を設け、候補ファイル群をラウンドロビンで走査して複数モジュールから
   集めるようにした (>= 5 件の cluster ゲート自体は表示上限と独立に判定
   するため、1 ファイルだけで genuine な cluster を持つリポジトリの検出は
   後退しない)。`.d.ts`・`vendor/`・`generated/`・`*.generated.*`・
   `*.pb.*` を候補から除外 (外部 SDK の型宣言や生成コードが枠を占有していた
   実例あり)。出力を `- <path>: A, B, C` のファイル単位にまとめ、同じ件数
   でも行数を削減した。**表示上限により、以前は 1 ファイルから
   `--max-domain-types` 件フルに出ていたケースでも、他に候補が乏しい
   リポジトリでは合計の表示件数がそれより少なくなることがある**
   (複数モジュールにまたがる代表性を優先するトレードオフ)。この collector
   は hooks.json で `--include-domain-types` が常時付与されており事実上
   opt-in ではないため、候補ファイル数にも上限 (20 ファイル) を設けて
   1 回の hook 呼び出しあたりの走査コストを抑えている。**この 20 ファイル
   の上限は走査コストにのみ効く soft cap であり、>= 5 件の cluster ゲートが
   未充足の間は 20 ファイルを超えても走査を続ける (ゲートが先に満たされた
   場合だけ、それ以降の候補ファイルを開かずに打ち切る)** — 事前に候補
   リストそのものを 20 件へ切り詰めていた版では、モノレポで genuine な
   型定義ディレクトリが `git ls-files` 順で 20 番目より後ろに来ると
   `## Domain Types` セクションが丸ごと出力されなくなる問題があった。
   **ただしこの soft cap はゲート充足時にしか新規ファイルのオープンを
   止めないため、domain-path には一致するが型宣言が少なく >= 5 の
   cluster ゲートが最後まで満たされない repo では、候補ファイルを毎回の
   hook 呼び出しで全件オープンしてしまい走査コストの上限が実質無かった。
   ゲートの充足有無に関わらず打ち切る hard cap
   (`_MAX_SCANNED_FILES` = 開いたファイル数で 200) を追加し、この裾ケースの
   走査コストにも上限を設けた** (200 は 1 回の hook 呼び出しで許容できる
   I/O の目安として設定。20 の soft cap より十分大きいため、soft cap を
   超えてから見つかる genuine cluster の検出は後退しない)

### ドキュメント

4. **README の CLI オプション表・検出スタック一覧・SubagentStart 拡張手順が
   実装と乖離していた問題を修正** (`README.md`) — 「検出できるスタック /
   依存」節が JS/TS・Python・Flutter・Go・Makefile のみの記載で、
   detectors/ 配下の rust/ruby/php/java/deno/docker/claude_plugin/prisma
   を含む全 18 detector を網羅していなかったため、`detectors/` 一覧表
   (判定ファイル・stack タグ・判定条件) に置き換えた。「hook から呼ぶときは
   `--format markdown --include-domain-types` のみ指定」という記載は
   実際の hooks.json (`--no-recent-commits` / `--emit subagent-json` が
   timing ごとに付く) と矛盾していたため、冒頭の正しい表を参照する記述に
   修正した。SubagentStart は hooks.json で `Explore`/`Plan` に固定されて
   いるが、公式の `matcher` はカスタム subagent の frontmatter `name` にも
   マッチするため、独自 agent へ同じ facts 注入を広げる settings.json の
   例を追加した。なお CLI オプション表自体は `--include-hub-files`/
   `--max-hub-files` を含めて既に最新化されていたため (この点は差分なし)、
   `--help` の全フラグが README に含まれることを検証するテストを追加して
   再発を防止した (`cli.py` の引数パーサ構築を `build_parser()` に切り出し、
   `tests/test_cli.py` から parser を直接検査できるようにした)

### 保守

5. **未使用のヘルパー関数と重複ロジックを整理**
   (`core/git.py`, `core/context.py`, `collectors/scripts.py`,
   `core/util.py`, `collectors/repo_notes.py`, `collectors/nextjs_facts.py`,
   `collectors/cwd_subtree.py`) — 参照ゼロを確認したうえで、`core/git.py`
   の `git_root`/`is_git_repo` (呼び出し側はどちらも `git_root_or_none` を
   使用)、`core/context.py` の Python 3.8 未満向け `typing_extensions`
   fallback import (3.11+ 方針のため不要)、`collectors/scripts.py` の
   1 行ラッパー `_detect_package_manager` を削除した。app/pages ルータ判定
   が `collectors/repo_notes.py` と `collectors/nextjs_facts.py` に、cwd
   フィルタが `collectors/cwd_subtree.py` と既存の
   `core/util.py::filter_to_cwd()` に、それぞれ重複していたのを
   `core/util.py::has_app_router()`/`has_pages_router()` と
   `filter_to_cwd()` の呼び出しに統一した (`cwd_subtree.py` はツリーを
   cwd 基点で描画する必要があるため、共有フィルタの結果からさらに prefix
   を剥がす箇所だけは独自のまま残した)

テスト 326 件 (新規 69 件: `core/firebase.py`/`FirebaseDetector` の検出条件別
テストとメモ化テスト (`tests/test_detectors.py` 新設)、Python 依存判定の
exact-match テスト (`name = "firebase-admin-helper"` / `not-firebase-admin`
等の誤検出 2 例、npm 側に同種の穴が無いことの確認、PEP 621/Poetry (レガシー
dev-dependencies・group 含む)/PEP 735/uv/PDM/Hatch 各テーブルの正検出、
requirements*.txt の extras・marker・アンダースコア表記・コメント/オプション行、
壊れた TOML と深いネスト (`RecursionError`) でクラッシュしないこと)、
`collectors/domain_types.py` のラウンドロビン分散・cluster ゲートと表示上限
の独立性・除外パターン・候補ファイル数上限 (gate 充足後のみ打ち切る soft cap
であることの境界値、および gate の充足有無に関わらず打ち切る hard cap
との境界値) のテスト、
`collectors/repo_notes.py`/`collectors/nextjs_facts.py`/
`collectors/cwd_subtree.py` の router/firebase/subtree フィルタ (従来
カバレッジが無かった箇所)、`- more:` ヒントの `--root` 込み再検証と実
サブプロセスでの実行可能性チェック、README の CLI オプション表同期チェック
(表の行だけを対象にし、他節のサンプルコマンドや説明文中の同名フラグを
誤って合格させないよう範囲を厳密化)。

## 0.8.0

**出力サイズ上限 / 非プロジェクトディレクトリ抑止 / test_dir 集約修正
(v0.8)**。2026-08 精査バックログの続き。隔離内レビューと PR の外部レビューで
見つかった指摘を各項目に統合済み。

Likely Commands の根拠強化 (テスト実行コマンドの提案条件) は、外部レビューで
5 巡にわたり同領域の指摘が続き収束しなかったため本リリースから切り離した。
pytest / unittest / mise の解決規則を正確に模す必要があり、ヒューリスティックな
判定では扱いきれないと判断している。別途対応する。

### 不具合修正

1. **test_dir 集約が全ワイルドカードに退化する問題、および退化後の再分割
   自体が出力行数無制限だった問題を修正** (`core/util.py`) —
   `aggregate_paths()` は同じセグメント数のパス群を位置ごとに比較し、異なる
   位置を `*` に置き換えて集約するが、全位置が異なると `*/*` のような
   情報量ゼロのパターンになっていた (実測:
   `['api/tests','web/__tests__','sdks/spec']` → `['*/*']`)。集約結果に
   literal セグメントが一つも残らない場合は先頭ディレクトリで再分割して
   から集約し直すが、この再分割で得られる「集約できたパターン行」自体に
   上限が無く、同型パッケージの多いモノレポ (例: 25 パッケージ ×
   (tests/, e2e/)) で 25 行がそのまま出ていた。パターン行 + 集約できない
   残りの元パス列挙を合算した件数を上限 4 件 + `... (+N more)` に揃えた
2. **出力全体の文字数上限が無かった問題、cwd スコープ時に削減余地が最大の
   `## Subtree` が段階的削減の対象外だった問題、削減ステップが実際の上限
   より 17 文字 (マーカー分) 厳しい目標を使っていたため軽微な超過でも
   セクションを余分に落としていた問題を修正**
   (`cli.py`, `core/context.py`, `core/util.py`, `collectors/scripts.py`) —
   `AnalysisConfig` に `max_output_chars` (既定 8,000。CLI:
   `--max-output-chars`) を追加し、超過時は `## Subtree` / `## Structure`
   の末尾行 (cwd スコープ時は構造セクションが depth=1 に自己縮小し本体が
   Subtree に移るため両方を対象) → `## Scripts` → `## Env Keys` →
   `## Repo-Specific Notes` の順で段階的に削る (`## Test Snapshot` /
   `## Service Entry Points` / `## Likely Commands` は対象外)。各ステップ
   は上限そのものを目標にし、削除が実際に発生したかどうかで
   `... (truncated)` マーカーの付与を決める (以前は上限より 17 文字厳しい
   窓で判定していたため、削除が起きたのにマーカーが付かない/不要な追加
   セクションまで落ちる、の両方が起き得た)。個々の script command も
   120 文字で切り詰める。`truncate_text()` は上限 1 未満で空文字を返す
   よう修正 (以前は上限 0 でも省略記号 1 文字を返し、「上限を超えない」
   という自身の契約の反例になっていた)
3. **非プロジェクトディレクトリ (ホーム等) で起動すると走査由来の無意味な
   facts を大量注入していた問題、および project marker 一覧が自 plugin の
   detector 群を網羅しておらず Dockerfile 単体・uv.lock 単体などの正当な
   プロジェクトも同じ最小ヘッダーに落ちていた問題を修正**
   (`cli.py`, `core/constants.py`, `core/fs.py`, `core/runtime.py`) —
   非 git かつ root 直下に project marker が一つも無い場合は最小ヘッダー
   のみを出力する仕組みは維持しつつ、`PROJECT_MARKERS` を detectors/・
   collectors/ の実装から機械的に洗い出し直して 25 件超を追加
   (Dockerfile/uv.lock/nx.json/tsconfig.json/vite.config.ts/prisma/ など
   自 plugin の detector が認識するファイル・ディレクトリに加え、
   CMakeLists.txt/Package.swift など detector 非対応だが一般的な
   project root も false negative 回避のため追加)。固定ファイル名を
   持たない `*.csproj`/`*.tf` のため `has_project_markers()` に glob
   対応を追加。最小ヘッダー自体にも解析対象ディレクトリ (`repo_root`) と
   `--force-walk` へのヒント行を追加し、従来の無条件走査に戻す経路を
   ヘッダー単体からも辿れるようにした。あわせて `.config/mise/config.toml`
   (XDG グローバル設定) は root が $HOME のときのみ除外するようにした
   (グローバルな tool pin が repo のものと誤認されるのを防ぐ)。
   **隔離内レビュー追加指摘**: この $HOME 除外は `core/runtime.py::
   mise_config_path()`（stack 検出等が使う経路）にのみ実装されており、
   marker gate 自体は 3 つの mise config 名を素の `exists()` で判定して
   いたため、$HOME 直下にユーザーの XDG グローバル mise 設定
   (`~/.config/mise/config.toml`) があると「project marker あり」と
   誤判定され、抑止したかった当の $HOME で全走査が復活していた
   (自己適用の失敗)。marker gate 側もこの 3 名だけは `mise_config_path()`
   を経由するように変更し、判断ロジックを 1 箇所に統一した
   (`cli.py::_has_relevant_project_markers()`)。同レビューでもう1件、
   `requirements.txt` マーカーが厳密一致のみで、非 git な Python
   プロジェクトのマニフェストが `requirements-dev.txt` のような一般的な
   変種しかない場合に facts を丸ごと失っていた問題も見つかった。
   `collectors/dependencies.py` の `_tracked_requirements()` は
   `requirements` で始まり `.txt` で終わる basename を既に幅広く認識して
   いるため、マーカー側も `requirements*.txt` の glob に変更して同じ規則
   を表現した。さらにもう1件、この最小ヘッダーの早期 return は
   `_enforce_output_budget()` (項目 3) を経由していなかったため、
   `--max-output-chars` がこの経路では実際の上限として働いていなかった
   (上限 100 を指定しても `--root` が長い環境では 200 文字超のヘッダーが
   そのまま出ていた)。最小ヘッダーもこのカスケードに通すように変更し
   (セクションが空なので通常は無変更、上限超過時のみマーカー無しで
   ハードカットする)、上限適用経路を一本化した

4. **SKILL.md が Codex 専用の `${PLUGIN_ROOT}` を Claude Code 向けの案内
   としてそのまま書いていた問題を修正** (`skills/session-facts/SKILL.md`) —
   Claude Code は `${CLAUDE_PLUGIN_ROOT}`、Codex は `${PLUGIN_ROOT}` と
   両ハーネスを併記し、どちらも未定義な場合のフォールバック順序
   (環境変数 → 自動注入された `- more:` 行の絶対パス → SKILL.md 自身の
   場所を起点にした相対パス) を明確化した
5. **SKILL.md の主要オプション表に `--max-output-chars` / `--force-walk`
   が抜けていた問題を修正** (`skills/session-facts/SKILL.md`) — README には
   既に記載済みだった 2 フラグを追記し、「使い方」節にも既定 8,000 文字の
   自動上限が既にかかっている旨を追記した。あわせて
   `hooks/session-facts/CLAUDE.md` の実行フロー説明を、marker gate に
   よる早期 return と `_enforce_output_budget()` の適用を反映した内容に
   更新した

- 最小ヘッダーの復帰ヒントに解析対象 root を明示するようにした。`--root` を
  指定して別ディレクトリから起動された場合、ヒントをそのまま実行すると
  カレントディレクトリが解析され、ヘッダーが示す対象と食い違っていた
- 出力上限に負値を渡せてしまう問題を修正。ハードカットが負インデックスの
  slice になり「ほぼ全文」が返るため、上限として機能していなかった
  (0 は「すべて削る」の意味で従来どおり許容)
- ランタイム固定ファイル (`.python-version`) だけを持つ非 git の Python
  プロジェクトが marker gate で落ち、facts が丸ごと消えていた問題を修正
- 解析が予期せず失敗したときのフォールバック出力も出力サイズ上限を通す
  ようにした。通っていなかったため上限が出力全体に対して成立していなかった
- ホームディレクトリ直下のランタイム固定ファイルを marker gate の対象から
  外した。ユーザー全体の既定を意味するため、これを通すと gate が守ろうと
  している当のホームディレクトリで全走査が復活していた (mise 設定と同じ例外)
- 出力サイズ上限を、非 UTF-8 のファイル名が出力時に展開される後の長さで
  判定するようにした。判定時 1 文字・出力時 6 文字となるため、上限内に
  収めたつもりの出力が実際には超えうる状態だった
- ルート直下にマニフェストを置かないワークスペース (サブディレクトリ側に
  だけマニフェストがある構成) が marker gate で落ちていた問題を修正。
  深さ 2・訪問ディレクトリ数 64 で打ち切る探索を追加した (gate が避けたい
  無関係な巨大ディレクトリの全走査には戻らない)
- lockfile だけを持つディレクトリが marker gate で落ちていた問題を修正。
  パッケージマネージャ検出側が認識する lockfile とマーカー一覧がずれない
  ことをテストで固定した
- 標準出力経路で末尾の改行 1 文字が上限計算に入っていなかった問題を修正。
  外部ハーネスの上限ちょうどを指定した呼び出しが必ず 1 文字超えていた
- ホームディレクトリでは入れ子のマニフェスト探索を行わないようにした。
  配下のどこかにプロジェクトがあるのが常態のため、探索を許すと gate が
  必ず素通りし、抑止したい当の環境で全走査が復活していた
- 出力上限 0 のとき改行 1 文字を出していた問題を修正 (上限ちょうどで
  「出力全体が上限以内」という約束を破っていた)
- 入れ子マーカー探索が、独立した repo (clone) を置いただけのディレクトリを
  ワークスペースと誤判定していた問題を修正。ファイル走査側と同じ境界で刈る
- 同探索が打ち切り前にディレクトリ全体を列挙・ソートしていた問題を修正。
  子が大量にあるディレクトリで訪問数の上限が意味を失っていた
- 入れ子マーカー探索の打ち切りを、候補ディレクトリ件数ではなく列挙件数に
  かけるようにした。候補が 1 つも無い巨大ディレクトリで stat が全件に
  及んでいた (実コストは列挙と stat のため上限が効いていなかった)
- セクションを丸ごと落として上限に収まったが省略の印を置く余地だけが
  無い場合に、印が付かず「完全な出力」に見えていた問題を修正
- 入れ子マーカー探索の列挙をストリーミング API に変更した。従来の API は
  内部で全エントリをスナップショットするため、何件目で打ち切っても巨大な
  ディレクトリを丸ごと読むコストが避けられなかった
- ローカル venv だけを持つ非 git の Python プロジェクトが marker gate で
  落ちていた問題を修正 (ホーム直下の venv は従来どおり対象外)
- glob 形式のマーカー判定がパターンごとにルートを全列挙していた問題を修正。
  マーカー無しの巨大なフラットディレクトリ (この gate が抑止したい対象) で
  実行時間上限を食い潰しうる状態だった。1 パス・件数上限つきに変更
- 検出側が根拠にするファイル名と gate のマーカー一覧がずれないことを、
  パッケージマネージャ検出とランタイム検出の両方についてテストで固定した
- env テンプレートだけを持つ非 git プロジェクトが marker gate で落ちて
  いた問題を修正 (実体の .env は機密のためマーカーに含めない)
- 収集側が root 直下で探すファイル名の候補一覧が、すべて gate のマーカーに
  入っていることをテストで固定した。候補一覧という単位で固定したので、
  今後この種の取りこぼしは CI で落ちる
- マーカー判定が「件数上限で打ち切った」ことと「マーカーが無い」ことを
  区別するようにした。区別せず skip すると、ルートのファイル数が多い実在の
  プロジェクトで facts が丸ごと消える。打ち切り時は後続の走査 (これ自体に
  件数上限がある) に判断を委ねる。ホームは gate の存在理由なので救済対象外

## 0.7.0

**Hub Files / `--help` ポインタの正式反映 + 例外隔離・エンコーディング耐性 (v0.7)**。
0.6.0 の bump 後、version を上げないまま Hub Files collector と `- more:` ヒント /
`invoked_as` の 2 コミットが main に積み上がっていた (CHANGELOG・README・version が
未追従)。本 version でこれらを正式に取り込んで記載し、あわせて 2026-08 精査
バックログで見つかった不具合を修正する。

### 新機能 (0.6.0 bump 後、無 version のまま先行 merge されていたものを正式反映)

1. **Hub Files collector** (`core/imports.py` 新規, `collectors/hub_files.py` 新規) —
   opt-in `--include-hub-files` で、JS/TS・Python の import 文を正規表現で抽出して
   相対 import を解決し、被参照数の多い順に `## Hub Files` セクションへ表示する。
   件数上限は `--max-hub-files`。リファクタ前に「どのファイルが中心的か」を
   把握する用途で、AST は使わない軽量ヒューリスティック (tsconfig の path alias や
   node_modules 解決、複雑な Python package 構成は対象外)
2. **`- more:` --help ポインタ** (`core/context.py`, `renderer.py`, `cli.py`) —
   自動注入された Project Facts を読むだけでは opt-in オプションの存在に気付けない
   問題に対処。`RepoContext.invoked_as` (= `sys.argv[0]`) 経由で、ヘッダー末尾に
   実行可能な追加コマンドを案内するようにした。`SKILL.md` の description も
   フラグ列挙をやめ what/when の記述に戻した

### 不具合修正 (2026-08 精査バックログ)

2. **`- more:` ヒントの案内コマンドが実行不能だった問題を修正**
   (`renderer.py`, `core/context.py`, `skills/session-facts/SKILL.md`) —
   実際の hook 起動 (`python3 <dir>`) では `sys.argv[0]` がディレクトリを指すため、
   案内された `<invoked_as> --help` をそのまま実行すると `permission denied`
   になっていた (ディレクトリを直接実行しようとするため)。`python3 <invoked_as>
   --help` の形に修正し、`tests/test_cli.py` に実行可能な形で始まることを
   検証するテストを追加
3. **collector/detector の例外が隔離されず出力が丸ごと消える問題を修正**
   (`cli.py`, `registry.py`) — 1 つの detector/collector が例外を投げると
   traceback 付きで exit 1 になり、facts が全セクション消えていた。
   `detector.detect()` と `collector.should_run()`/`collect()` の呼び出しを
   それぞれ try/except で隔離し、失敗した plugin 名を `[session-facts] WARNING:
   ...` として stderr に出しつつ他のセクションは継続するよう変更。
   `registry.py` 側のモジュール import / `register()` 呼び出しも同様に隔離し、
   1 モジュールの読み込み失敗が同ディレクトリの他モジュールの検出を道連れに
   しないようにした。`summarize_repo()` 自体が上記以外の理由で失敗した場合の
   最終防御として、`main()` が最低限 `## Project Facts` ヘッダーのみ出力して
   exit 0 にするフォールバックも追加
4. **非 UTF-8 ファイル名・非 UTF-8 stdout ターゲットでの `UnicodeEncodeError` を修正**
   (`core/git.py`, `cli.py`) — `git ls-files` が返す非 UTF-8 バイト列を
   `errors="surrogateescape"` で decode するとローンサロゲート (U+DCxx) になり、
   標準出力への `print()` が `UnicodeEncodeError` で失敗して facts が丸ごと
   失われていた。decode を `errors="replace"` (表示用途のため元バイトへの
   往復は不要) に変更。あわせて `main()` 冒頭で
   `sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")` を
   行い、`PYTHONIOENCODING=ascii` のような非 UTF-8 stdout ターゲットでも
   ツリー罫線 (`├──` 等) や日本語テキストで落ちないようにした

### 保守

5. **Codex 向け manifest との version 統一 + bump 手順の明文化**
   (`.claude-plugin/plugin.json`, `.codex-plugin/plugin.json`, `README.md`) —
   Claude 向けと Codex 向けの 2 manifest の version が乖離しうる (bump 漏れ事故)
   問題に対応。両 manifest の version を統一し、README に「リリース手順」節を
   新設して「2 manifest 同時 bump」を明記した。あわせて `.codex-plugin/plugin.json`
   の `interface.longDescription` (Codex 向け UI 表示文言) が Hub Files 機能を
   欠いたままだったのも更新し、既存の「ドメイン型」と同じ扱いに揃えた
6. **Python 互換性表記を 3.11+ に統一** (`README.md`,
   `skills/session-facts/SKILL.md`) — marketplace 全体の 3.11+ 方針
   (旧 3.8+ 表記からの統一) に合わせて修正
7. **CHANGELOG に 0.1.0〜0.3.0 を追補** — 本ファイル下部を参照。plugin.json の
   version 履歴はあったが CHANGELOG の記録が 0.4.0 からしか無かったため、
   git log から要約を補った。以後「機能コミット = version bump + CHANGELOG
   同時更新」を [hooks/session-facts/CLAUDE.md](./hooks/session-facts/CLAUDE.md)
   に明記し、本 version のような後追い記録を防ぐ

テスト 177 件 (新規 14 件: `tests/test_registry.py` 新設 (5 件、registry.py の
import/register 隔離)、`tests/test_fs.py` 新設 (4 件、非 UTF-8 decode と
stdout エンコーディング耐性)、`tests/test_cli.py` に `- more:` ヒント・
例外隔離・フォールバックのテストを追加 (5 件))。

## 0.6.0

**実行コンテキスト (runtime/venv) の可視化 + 依存収集のハイブリッド化 (v0.6)**。
実セッションで「kaggle は入っているか」を調べた際、`.venv` 内に kaggle が
インストールされていたにもかかわらず Project Facts に venv/依存/runtime の情報が
無く、エージェントがグローバル基準で「未インストール」と誤検出した。出力に
実行コンテキストと主要依存を載せ、グローバル基準での誤判定を防ぐ。

> **制約**: session-facts は `.venv`/`venv` 内部 (インストール済みパッケージ) を
> git ls-files でも walk_files でも見られない (SKIP_DIRS)。よって依存検出は
> `requirements.txt` / `pyproject.toml` 等の**宣言**経由のみ。venv は「存在」を
> `pyvenv.cfg` で確認し、エージェントに確認を促す形で伝える。

1. **runtime/venv 検出** (`core/runtime.py` 新規, `collectors/runtime_env.py` 新規,
   `detectors/mise.py`, `renderer.py`, `core/context.py`) — mise/asdf のツール
   バージョン (`.mise.toml` / 旧 `mise.toml` / `.config/mise/config.toml` /
   `.tool-versions`)、`.python-version`、`.venv`/`venv` の存在 (`pyvenv.cfg`
   ガードで `venv/` という名のソースディレクトリ誤検出を防止) を検出し、header に
   1 行追加:
   `- runtime: mise (python 3.12); venv .venv present (python 3.12.3); run tools via .venv/bin/`。
   mise detector は共有 `has_mise()` 経由に変更し、従来拾えなかったドット無し
   `mise.toml` と `.config/mise/` を認識するようになった (返り値 `["mise"]` は不変)。
2. **major_dependencies のハイブリッド化** (`collectors/dependencies.py`) —
   従来の allow-list (IMPORTANT_DEPENDENCIES) マッチのみだと kaggle 等の宣言依存が
   出なかった。allow-list マッチを最優先 (tier 0) に並べ、枠 (`--max-major-deps`,
   既定 8) が余れば `requirements`/`pyproject` の直接宣言 runtime 依存で埋め (tier 1)、
   dev 依存 (pytest 等) は後置 (tier 2) する方式に変更。枠埋めは **Python のみ**に
   スコープ (JS package.json / pubspec / go.mod は uncurated なため allow-list 据置)。
   cap は tier 安定ソート**後**に適用し、source 順で遅く現れる allow-list マッチが
   切られないようにした。あわせて pyproject を tomllib 不使用の table-scoped パーサ
   (`[project] dependencies` / `[project.optional-dependencies]` / poetry 各テーブル /
   Pipfile グループ) で正確化。副次的に、旧「どこでもマッチ」正規表現が poetry の
   dev グループ依存を runtime と誤表示していた潜在バグも解消した。
2. **Likely Commands の runtime 補正** (`collectors/scripts.py`) — venv があれば
   `.venv/bin/python -m pytest`、mise-python なら `mise exec -- python -m pytest` を
   出す (venv 優先)。`uv run` / `poetry run` は自前 env 管理のため不変。pyproject も
   lockfile も無い bare-python (.py 比率検出) でも、runner が確定するときだけ pytest
   行を補う。

テスト 138 件 (新規 48 件: `test_runtime.py` / `test_scripts.py` 新設、
`test_dependencies.py` にハイブリッド/parser テスト追加)。

### Codex plugin 兼用対応 (hook + skill)

session-facts を **Codex plugin としても**配布できるよう、エージェント非依存の
コア (`hooks/session-facts/`) を無改造のまま、Codex 用の配線レイヤを追加した。
Codex の hooks framework は Claude Code とほぼ同型 (`SessionStart` +
`hookSpecificOutput.additionalContext`、plain stdout も additionalContext として
受理) のため、コアの再利用が成立する。

- **`.codex-plugin/plugin.json`** — Codex plugin manifest。`skills` / `hooks` /
  `interface` フィールドを持つ (`hooks: "./hooks/codex-hooks.json"`)。
- **`hooks/codex-hooks.json`** (新規) — `SessionStart` (matcher `startup|resume`)
  で `${PLUGIN_ROOT}/hooks/session-facts` を実行し自動注入 (Claude の SessionStart
  自動注入と同等)。Claude の `hooks/hooks.json` とは別ファイルで干渉しない。
  Claude 側の `--no-recent-commits` は付けない (Codex が git 情報を自動注入するか
  未確認のため、subagent と同じく recent_commits を残す保守側に倒す)。
- **`skills/session-facts/SKILL.md`** — オンデマンド再生成用の skill (構成変更後の
  手動更新)。自動注入は hook が担うため両者は補完関係。
- **`.agents/plugins/marketplace.json`** — ローカル marketplace 登録
  (`codex plugin marketplace add <repo>` 用)。

実機 `codex-cli 0.142.2` で検証済み (隔離 `CODEX_HOME`): `plugin add` で
`installed, enabled 0.6.0`、manifest/marketplace/hook を error なく受理。version は
plugin.json から解決。

> **保留**: `SubagentStart` hook は Codex の subagent matcher 値が未確認のため
> 見送り (誤 matcher での silent 失敗 / 全 subagent への過剰注入を避ける)。
> SessionStart 自動注入で主要価値はカバー。`--emit subagent-json` モードは
> Codex SubagentStart にも流用可能 (将来対応)。

### 見送り

- **tomllib fast-path** (Python ≥ 3.11 の構造的パース) — house style の正規表現
  一本を優先し、バージョン間差異リスクを回避。将来の選択肢。
- **setup.cfg `[options.extras_require]` の dev 取り込み** — dev 後置の主目的は
  他ソースで達成済みのため YAGNI。

## 0.5.0

**harness 注入との棲み分け + SubagentStart 注入修復 (v0.5)**。実セッションでの
出力評価フィードバック (実行者視点) を受け、harness が無条件注入する情報との
重複排除と、機能していなかった SubagentStart 注入の修復を行った。

1. **SubagentStart 注入修復** (`cli.py`, `hooks/hooks.json`) — SubagentStart では
   plain stdout がモデルに届かない (公式仕様: plain stdout の自動注入は
   SessionStart のみの特権。SubagentStart は `hookSpecificOutput.additionalContext`
   JSON が必須)。`--emit subagent-json` を追加し、hooks.json の SubagentStart
   (Explore/Plan) 側を JSON 包装に切替。従来登録は dead config だった
   (Explore subagent 自身にコンテキストを報告させる実測で確認)。
2. **recent_commits の SessionStart 抑制** (`core/context.py`,
   `collectors/git_progress.py`, `cli.py`, `hooks/hooks.json`) — main セッション
   には harness が gitStatus (直近 5 commit) を常時注入しており、recent_commits
   (3 件) はその完全サブセットだった。`--no-recent-commits` を SessionStart 側に
   のみ付与。subagent には harness の git 情報が一切注入されない (実測) ため、
   SubagentStart 側では維持する。
2. **purpose の dirname fallback 廃止** (`cli.py`) — fallback chain
   (package.json description → README 先頭行 → ディレクトリ名) の最終段は
   repo_root の再掲で情報量ゼロのため、field ごと省略する。
3. **Test Snapshot の「テスト無し」明示** (`collectors/tests.py`) —
   test_files=0 のとき code_files 単独表示 (ミスリード) をやめ、
   `- tests: none detected` の 1 行に置換。

テスト 90 件 (新規 9 件: `test_cli.py` 新設、git_progress / collectors に追加)。

## 0.4.0

**出力品質改善 (v0.4 ロードマップ P1〜P3、計 10 件)**。SessionStart injection の
選定基準 (`~/.claude/rules/claude/sessionstart-injection.md`) に沿って、出力の
圧縮・ノイズ削減・言語サポート拡張・進行情報の追加を行った。session-facts 初の
ユニットテスト一式 (77 件) を同梱。

### P1: 出力圧縮・ノイズ削減

1. **Structure ツリーの dynamic depth** (`core/tree.py`, `collectors/structure.py`) —
   固定 depth=3 をやめ、`--max-tree-lines` を超えない範囲で最も深い depth を
   自動選択 (1〜5)。`build_dir_tree` は MAX で 1 回だけ走らせ、`render_tree` を
   depth ごとに試して超過直前を採用する方式 (行数は depth に対し単調増加)。
   採用 depth は見出し `## Structure (dirs only, depth=N)` に反映。
2. **subtree モードの Structure 圧縮** (`collectors/structure.py`) —
   cwd != repo_root のとき、repo 全体の Structure は top-level dir 名のみ
   (depth=1) に圧縮し、詳細は cwd 配下の Subtree 側に寄せる。
2. **chain 圧縮** (`core/tree.py::render_tree`) — 子が 1 つだけの中間ディレクトリ
   を `a/b/c/` の 1 行に畳む。行数を稼ぎつつ可読性を維持。
3. **Repo-Specific Notes の汎用 note 抑制** (`collectors/repo_notes.py`) —
   `api-related files...` の閾値を `>= 5` から `>= 20` に引き上げ。ほぼ全 repo で
   出てノイズ化していたため、本当に api-heavy な repo でのみ出すようにした。
4. **test_dir の共通祖先集約** (`core/util.py::aggregate_paths`, `collectors/tests.py`) —
   sibling な test ディレクトリを `plugins/*/hooks/*/tests` のような glob 1 行に
   集約。単一の test_dir はそのまま個別表示。

### P2: 言語サポート拡張

5. **Flutter/Dart 対応** (`detectors/flutter.py` 新規, `core/constants.py`,
   `collectors/dependencies.py`, `collectors/scripts.py`) — tracked な
   pubspec.yaml 検出 (monorepo の `apps/<name>/pubspec.yaml` 等、repo root 直下
   以外も対象) で `stack: flutter, dart`、`.dart` を CODE_EXTENSIONS に追加
   (Service Entry Points / Test Snapshot に反映)、pubspec の主要依存
   (firebase_core / riverpod / dio 等) を
   major_dependencies に、`flutter pub get` / `flutter run` / `flutter test` を
   Likely Commands に追加。
6. **Python requirements/Pipfile/setup.cfg の依存取得** (`collectors/dependencies.py`) —
   従来 pyproject.toml のみだった major_dependencies を requirements*.txt /
   Pipfile / setup.cfg からも取得 (優先度 pyproject > Pipfile > requirements >
   setup.cfg)。celery / alembic / redis / gunicorn / httpx 等を IMPORTANT_DEPENDENCIES
   に追加。
7. **Makefile target の抽出** (`core/makefile.py` 新規, `collectors/scripts.py`) —
   `make` 1 行だけでなく、Makefile の conventional target (`make test` /
   `make build` / `make dev` 等) を優先度順に Likely Commands へ。変数代入・
   `.PHONY`・recipe 行・非定型 target は除外。

### P3: 価値の高い情報の追加

8. **git 進行情報** (`core/git.py`, `collectors/git_progress.py` 新規,
   `renderer.py`) — Project Facts に `branch` (ahead/behind vs upstream) と
   `recent_commits` (直近 3 件、subject + 相対日時) を追加。デフォルトブランチ
   (main/master) で差分が無いときは branch 行を省略。detached HEAD / upstream
   無し / 非 git は silent skip。
9. **Domain Types 検出のパス緩和** (`collectors/domain_types.py`) —
    対象パスに `/repositories/` `/services/` `/schemas/` `/dto/` 等を追加、
    走査をファイル先頭 200 行に限定、stop_names 拡張 + infra suffix
    (`*Repository` / `*Service` 等) 除外、「unique 型名 5 個以上」を表示条件に
    追加してノイズを抑制。クラスタ判定は打ち切り前の件数で行うため、
    `--max-domain-types` を 5 未満にしても (リポジトリが実際に 5 型以上持つなら)
    型が表示される。

### その他

- **テスト新設** — `hooks/session-facts/tests/` に unittest 一式 (77 件)。
  `python3 -m unittest discover tests` で実行。`_testutil.py` / `conftest.py` が
  sys.path を整備。
- **CLI** — `--tree-depth` は固定深さの override (未指定で dynamic)、
  `--min-tree-depth` / `--max-tree-depth` を追加。未使用化した `DEFAULT_TREE_DEPTH`
  定数を削除。
- **後方互換** — 既存の出力構造・既定挙動は維持。dynamic depth と chain 圧縮は
  全 repo に効くが、セクション構成は不変。

### 見送り

- **P4 (`--exclude-if-in-claudemd`)** — CLAUDE.md 既出情報の出力抑止モードは、
  受け入れ基準に複数プロジェクトでの false-positive ゼロ検証を含むため将来対応に
  見送り。

## 0.3.0

**出力品質改善 7 件**。エージェント文脈への注入精度を 7 軸で改善した (0.7.0 時点の
追記: 本節以下 0.1.0 までは git log からの要約で、リリース当時に CHANGELOG へは
未記載だった)。

1. **purpose 長さ上限** (140 chars) + Markdown 強調・HTML タグ・YAML frontmatter の
   strip、先頭文優先の抽出に変更。
2. **`claude_plugin` detector 新設** — `.claude-plugin/plugin.json` /
   `marketplace.json` を検出し、stack に `claude-code-plugin` /
   `claude-code-marketplace` を追加。
2. **`python_stack` の fallback 追加** — `pyproject.toml` が無くても `.py` 比率
   20% 以上かつ 10 ファイル以上で python を検出するようにし、plugin repo 等の
   検出漏れを解消。
3. **Service Entry Points のノイズ抑制** — `__init__.py` / `index.*` / `types.*`
   を減点、`__main__.py` / `main.*` / `app.py` / `server.*` を加点するスコアリング
   を追加。
4. **cwd スコープの分離** — cwd != repo_root のとき Service Entry Points を
   cwd-scoped + repo-wide に分離、Test Snapshot も cwd-scoped に切替
   (cwd 配下に code が無ければ repo-wide にフォールバック)。
5. **firebase 判定の根拠強化** — `firebase.json` / `.firebaserc` / 依存 /
   pyproject の evidence を要求し、件数に応じて minimal/moderate/substantial の
   段階表現に変更。meta-tooling 由来の誤検出 note を抑制。
6. **`walk_files` に `respect_subgit=True`** — 非 git な親ディレクトリで子 git
   repo に侵入しないようにし、子 repo のファイルが親の Service/Test セクションに
   混入する問題を解消。

## 0.2.0

**cwd != repo_root 時に cwd 行と Subtree ブロックを追加**。monorepo /
サブプロジェクト構成で呼び出したとき、リポジトリ全体のファクトしか注入されず
「カレントの作業範囲」と「リポジトリ全体」をエージェントが区別できない問題を
解消した。

- `core/context.py`: `RepoContext` に `cwd` フィールドと `cwd_relative`
  プロパティを追加。
- `cli.py`: `main()` で `cwd` を保持し `RepoContext` に渡すよう変更。
- `renderer.py`: `cwd != root` のとき `- cwd: <relative> (subdirectory of
  repo_root)` をヘッダーに追加。
- `collectors/cwd_subtree.py` (新規): priority=15 で `## Subtree (cwd: ...)` を
  `## Structure` の直後に出力。
- `README.md`: 「cwd != repo_root のとき」節を新設。

cwd == repo_root のときは追加出力なし、従来挙動と完全に一致する。

## 0.1.0

**初回リリース**。git tracked files ベースでリポジトリを分析し、スタック検出・
主要スクリプト・env キー・ディレクトリ構造・Test Snapshot・ドメイン型などを
Markdown でまとめる中核パイプラインを実装した。

- `cli.py` / `registry.py` / `renderer.py` / `__main__.py` によるオーケストレーション
  (引数解析 → detector 実行 → collector 実行 → header + セクション結合 → 出力)。
- `core/`: `context.py`（`RepoContext`）, `constants.py`,
  `pm.py`（パッケージマネージャ検出）, `fs.py`, `git.py`, `tree.py`, `util.py`。
- `detectors/`: deno / docker / firebase / go / java / mise / nextjs /
  node_typescript / php / prisma / python / react_vite / ruby / rust /
  taskrunner / testing の各スタック検出。
- `collectors/`: dependencies / domain_types / env_keys / nextjs_facts /
  repo_notes / scripts / services / structure / tests の各セクション。
- テストはまだ同梱していない (unittest 一式は 0.4.0 で新設)。
