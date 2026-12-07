# Changelog

All notable changes to this plugin will be documented here.

## [0.57.8] - 2026-12-07

### 修正: `-ies` で終わる camelCase の識別子が、単数でも複数でも索引で当たらない (`additionalProperties`)

- **症状**: 索引の点数 (`search-index` と `search` の候補選び) は、検索語の `-ies` を `-y` に畳む (`properties` → `property`) が、camelCase の識別子は畳まない (大文字小文字の混じった語の保護。`iOS` を `io` にしないため)。そのため `additionalProperties` / `maxRetries` / `fromEntries` のような、`-y` の語の複数形で終わる識別子は `ies` のまま残り、`property` でも `properties` でも 0 点だった。ほかの複数形 (`-s` / `-es`) は末尾を削るだけなので、畳んだ検索語が識別子の部分の頭に当たる (`hook` → `useHooks`)。文字を書き換えるのは `-ies` → `-y` だけだった。手元のキャッシュの Next.js の写しでは、`search-index entries` で `onDemandEntries` のページが上位 5 件に出なかった
- **変更**: 畳むと `-y` になる検索語 (`property` と `properties` のどちらも) は、その `-ies` の綴り (`properties`) でも照らす。欄 (タイトル・tags・説明・見出し) ごとに 2 つの綴りの良い方の点を取るので、今まで当たっていた一致は失わない (点は上がるだけ)。`additionalProperty` と、小文字で打った `additionalproperties` は、`additionalProperties` のタイトルに完全一致 (10 点) で当たる。識別子の検索語を書いたとおりに照らす今までの一致 (`maxRetries` → `maxRetriesPerRequest` / `` `maxRetries` ``) は変わらない
- 同じ仕組みで、複数形の直後に記号が続いて畳まれずに残った語 (`retries,` / `strategies.` / `` `registries` ``) にも当たるようになった。照らす先を大文字小文字の混じった語に絞る案は採らない。絞るための規則が 1 つ増えるうえ、同じ原因で当たらない語を残すため。順位の比較 (下) では、絞る案で 14 組、採った案で 58 組の上位 5 件が変わり、どちらも旧版の上位 3 件から消えたページは 0 だった
- **残した限界**: camelCase の検索語は今までどおり書いたとおりに照らすので、複数形の識別子で単数形の識別子は引けない (`maxRetries` で `maxRetry` は 0 点。逆の `maxRetry` で `maxRetries` は当たる)
- 旧版との比較 (点数): 手元のキャッシュのタイトル・説明・H1〜H4 (52,398 件) × 検索語 42,040 (タイトルの語と、その単数・複数・`-ies`・先頭 3〜5 字・camelCase の末尾の語などの形。うち `-ies` の綴りを持つもの 2,346) の約 421 万組で、点が変わったのは 216 語・1,134 組。すべて 0 点から上がる側 (0 → 5 が 1,126 組、0 → 10 が 8 組) で、下がった組は 0。内訳は、大文字小文字の混じった語 (camelCase と、`projects.histories.…perfSampleSeries` のように camelCase を含む名前) の中の `-ies` が 289 組、複数形の直後に記号が続く語が 845 組。同梱の fixture の索引では差 0
- 順位の比較 (Next.js / Cloudflare Workers / AI SDK / Vercel / Zod / Claude Code / Claude Platform の写し × 対照の 62 クエリ): 上位 5 件が変わったのは 58 組で、どれも `-y` / `-ies` の語を含むクエリ (含まない対照の 35 組は不変)。旧版の上位 3 件にあって新版の上位 5 件から消えたページは 0。新しく上位 5 件に入った 58 行は、`onDemandEntries` / `bundlePagesRouterDependencies` / `` `maxRetries` `` / `Object.fromEntries` のような識別子に当たったもの (15 行) と、説明の `retries,` / `strategies.` のような語に当たったもの (43 行)。期待するページを先に決めた 10 組は、旧版・新版とも上位 3 件に入っている
- 時間: 手元のキャッシュの Vercel の写しの `search-index` (3 回ずつの最良) で、`-y` の語を含むクエリは 4〜8% 遅くなる (`retry` 317 → 331 ms、`policy query` 330 → 357 ms)。含まないクエリ (`hooks`) は差が揺れの範囲に収まる
- テスト: `additionalProperties` / `maxRetries` / `fromEntries` が、単数・複数・先頭大文字・全部大文字の検索語で、タイトル・tags・説明・H1-H2・H3 の各欄に当たることを固定した。単数形の綴りの識別子 (`additionalProperty` / `max_retries` / 小文字) がタイトルに完全一致すること、長い識別子 (`getPropertiesList`) と記号の続く語にも当たること、欄ごとに良い方の点を取ること (閉じた複合語の一致を失わない・同じ欄で 2 重に数えない・H3 の加点の扱い)、`ty` / `cooky` は `-ies` の綴りを持たないこと、識別子の検索語の今までの一致が残ることも固定した。H1 で分ける `llms-full.txt` を `--file` で読み、`search-index` の `property` / `retry` / `entries` などが識別子のページを出すことも固定した。1 つの綴りの点を出す処理を関数にまとめたので、閉じた複合語の一致が「どの欄も書いたとおりには当たらないとき」だけ働くことのテストも足した

## [0.57.7] - 2026-12-07

### 修正: 末尾の `s` を外した略語・名前が別の語の頭に当たる (`redis` が `Redirects` に当たる)

- **症状**: 索引の点数 (`search-index` と `search` の候補選び) は、検索語の末尾の `s` を複数形として外してから語の頭で照合する。そのため `s` が複数形でない語も、縮めた形で別の語の頭に当たっていた。`redis` (`redi`) が `Redirects` に、`CORS` (`cor`) が `Core` / `correct` に、`AWS` (`aw`) が `Await` / `aware` に当たる。手元のキャッシュの Next.js / Cloudflare Workers / Vercel の写しでは、`search-index redis` の上位 5 件が redirect のページで埋まり、Vercel の `Redis on Vercel` は圏外だった
- **変更**: 全部大文字の検索語 (`CORS` / `AWS` / `REDIS`) と、`-is` / `-us` で終わる検索語 (`redis` / `axis`) は、`s` を外した形では別の語の頭に当たらないようにした。当たるのは次の 2 つ。1 つは、語 (または camelCase・`-` / `_` で区切った語の部分) がその形で終わるとき (`Redis` / `Hook events` / `useHooks`)。もう 1 つは、語が書かれたとおりの綴りで続くとき (`redisClient` / `cors-anywhere` / `DNSSEC`)。単数と複数の対応 (`HOOKS` と `Hook`) は変わらない
- それ以外の検索語は、今までどおり縮めた形で語の頭に当たる (`tests` → `Testing`、`configs` → `Configuration`、`apps` → `application`、`envs` → `Environment variables`)。縮めた検索語すべてに同じ扱いを当てる案は採らない。手元のキャッシュの順位の比較で、旧版の上位 3 件にあったページが 112 行消え、その多くがこれらの正しい一致だった
- **残した限界**: 小文字で書いた略語 (`aws` / `cors`) と `news` は、語の形だけでは `apps` / `envs` と区別できない。そのため今までどおり `Await` / `Core` / `Newer` に当たる。大文字で書けば当たらないので、3 つの SKILL.md の検索語の案内に「略語は大文字で書く」を 1 行足した。全部大文字の複数形は、別の形の長い語に当たらなくなる (`TESTS` → `Testing`、`OPTIONS` → `Optional`。小文字なら当たる)。`-is` / `-us` で終わる複数形 (`menus` / `apis`) は、閉じた複合語の頭に当たらなくなる (`menus` → `Menubar`。`Menu bar` には当たる)
- 旧版との比較 (点数): 手元のキャッシュの索引のタイトルと H1・H2 (25,048 件) × 縮めた形を持つ検索語 2,572 (タイトルの語と、その `s` を足した形) で、点が変わったのは 16 語・4,985 組だった。すべて下がる側で、すべて全部大文字か `-is` / `-us` で終わる語だった (`RES` → `Reference`、`CAS` → `cache`、`redis` → `redirect`、`CORS` → `Core`、`AWS` → `away`、`OPTIONS` → `optional`、`AGENTS` → `agentic`、`TLS` → `TLDs` など)。検索語を機械的に作った比較 (タイトル・説明・H1〜H4 の 52,398 件 × 語とその複数形・先頭 3〜5 字などの 47,038 語、約 377 万組) でも、変わった 54,247 組はすべて下がる側で、すべて全部大文字か `-is` / `-us` で終わる語だった (多くは `fis` / `confis` のような、語の頭に `s` を付けた作り物の語)。同梱の fixture の索引では 38 組で、同じくすべて対象の語だった
- 順位の比較 (Next.js / Cloudflare Workers / AI SDK / Vercel の写し × 対照の 58 クエリ): 上位 5 件が変わったのは 19 組で、どれも `redis` / `Redis` / `CORS` / `AWS` を含むクエリだった。旧版の上位 3 件にあって新版の上位 5 件から消えた 39 行は、どれも `redi|rect`・`cor|e`・`cor|rect`・`aw|ait`・`aw|are` の誤一致で当たっていたページだった (Next.js の `redis cache` の Glossary は、`Redirect` の見出しで得ていた全語一致の加点を失った)。正しい一致で消えたページは 0。Vercel の `redis` では `Redis on Vercel` が 1 位になった
- テスト: `redis` / `Redis` / `REDIS` / `CORS` / `AWS` / `axis` / `thus` が別の語の頭に当たらないことを、タイトル・tags・description・H1-H2・H3 の各欄で固定した。名前そのもの、語の部分、書かれた綴りで続く語 (`redisClient` / `my-redis-client` / `cors-anywhere`) には当たることも固定した。`tests` → `Testing`・`configs` → `Configuration`・`apps` → `application`・`hooks` / `hook`・`auth` → `Authentication`・`cookie` / `cookies` は当たったままであること、小文字の `aws` / `cors` / `news` が今までどおり当たること (残した限界) も固定した。H1 で分ける `llms-full.txt` を `--file` で読み、`search-index` の `redis` / `Redis` / `REDIS` が redirect のページを出さないことも固定した

## [0.57.6] - 2026-12-07

### 修正: 索引の点数で `cookie` と `cookies` が互いに当たらない

- **症状**: 索引の点数 (`search-index` と `search` の候補選び) の複数形の畳み方が、`-ies` をいつも `-y` に戻していた。そのため `cookies` が `cooky` になり、`cookie` で引くと `cookies` のページが 0 点、`cookies` で引くと `cookie` を含むタイトルが 0 点だった。手元のキャッシュの Next.js の写しでは、`search-index cookie` で `cookies` の API ページが上位 5 件に出なかった (`cookies` で引くと 13 点の 1 位)。`movies` / `calories` も同じ形
- **変更**: 単数形が `-ie` で終わる語の短い表 (`cookies` / `movies` / `calories` / `zombies` / `selfies` / `rookies` / `newbies` / `freebies` / `smoothies` / `brownies` / `hoodies` / `techies`) を持ち、語の末尾がこれらのどれかなら `s` だけを外す (`cookies` → `cookie`)。末尾で照合するので、`set-cookies` や `unsafe_unwrapped_cookies` のような識別子も同じに畳む (camelCase の識別子はもともと畳まない)。`-y` の語 (`policies` / `queries` / `libraries` など) は今までどおり `-y` に戻す。表には、末尾が `-y` の語の複数形と重ならない語だけを入れた (`genies` は `progenies` と、`goodies` / `hippies` は単数形が `-y` の語とも重なるので入れない)
- 手元のキャッシュ (67 ファイル) の `-ies` で終わる語 276 種のうち、単数形が `-ie` の綴りでだけ現れるのは `cookies` / `movies` / `calories` の 3 つだった
- 旧版との比較: 手元のキャッシュの索引のタイトルと H1・H2 (33,165 件) × 検索語 27,853 (タイトルの語と、その単数・複数・`-ies`・`-es`・先頭 3〜5 字の形) の約 202 万組で、点が変わったのは 109 組。上がった 101 組はすべて `cookie` / `cookies` / `movie` の系統 (大文字の綴りと、`cooki` / `movi` のような頭の部分を含む)。下がった 8 組は、語として実在しない `cooky` (`cookies` の旧い畳み先) で引いたものだけ。同梱の fixture の索引では差 0
- 順位の比較 (Next.js / Cloudflare Workers / AI SDK / Vercel の写し × 対照の 58 クエリ): 上位 5 件が変わったのは 10 組で、どれも `cookie` / `cookies` / `movie` を含むクエリ。旧版の上位 3 件にあって新版の上位 5 件から消えたページは 0
- テスト: `-ie` の 12 語が単数・複数のどちらからも 10 点で当たること、識別子の末尾の `cookies` に両方の綴りで当たること、`-y` の 11 語が今までどおり当たることを固定した。H1 で分ける `llms-full.txt` を `--file` で読み、`search-index` の `cookie` / `cookies` / `Cookie` / `COOKIES` が `cookies` のページを 1 位に出すことも固定した

## [0.57.5] - 2026-11-28

### テスト整理 (挙動の変更なし): suite を速くし、重複 1 件を消す

- 製品: `parse-llms-txt.py` の `main()` から `build_parser()` を切り出しただけ (CLI の引数・出力・終了コードは変えない)
- suite の時間: `_loader.run_cli` が CLI を実行するたびに argparse の parser (7 subcommand) を作り直していたのを、parser を作るときに読むもの (prog・`default_cache_dir()`・束ねる `cmd_*` 関数・`_common` の `DEFAULT_*`・3.14 の色の有無) をキーに覚えるようにした。parser を覚えた後で `cmd_*` や `DEFAULT_*` を patch したテストも、patch した値を見る (回帰テスト 2 件)。`LLMS_DOCS_TEST_VERIFY_PARSER_MEMO=1` で流すと、覚えた parser と新しく作った parser の両方で `parse_args` し、Namespace・終了コード・stdout・stderr が一致することを毎回確かめる検証版になる
- テスト用 HTTP サーバーの `serve_forever` に `poll_interval=0.01` を渡し、`shutdown()` が 0.5 秒待つのをやめた。待ちの定数も短くした (robots の barrier 0.5 → 0.1 秒、page fetch の delay 0.2 → 0.05 秒と sleep 0.3 → 0.05 秒)。`SkillCommandTableTest` の `--help` は subprocess ではなくプロセス内で呼ぶ
- 削除 1 件 (重複): `CorpusHintArgsTest.test_missing_max_age_attribute_is_treated_as_absent` (同じクラスの `test_default_cache_dir_and_no_file_yields_nothing` と本体が同じ)。殺していた変異を残りのテストが殺すことを確かめた。`TestSingleTestInvocation.test_unittest_single_class` は README のクラス単位の実行例を走らせる実障害の回帰テストなので残す
- テストのメソッド 1,221 → 1,222 (削除 1 件、足した回帰テスト 2 件)、assert 3,645 → 3,647 (`test_*.py` 中の `.assert` の出現数)、suite の実行件数 1,373 → 1,374。suite の実時間は約 25 秒から約 10 秒

## [0.57.4] - 2026-11-25

### 文書: PixAI の日・韓のページの URL の引き方を SKILL.md に追記

- PixAI の日本語・韓国語のページにも `URL:` 行を付けるために `index_url` を複数持てる形へ広げる案は、増えるのが検索結果の URL 行だけで読めるページは変わらず、改修 (複数のファイル・200 行前後) と取得回数の増加 (1 回から 3 回) に見合わないため採らない
- 代わりに SKILL.md の「PixAI」の注意へ 1 行を足した。日・韓のページの URL が要るときは `/ja/llms.txt` / `/ko/llms.txt` を見る (コードと preset の挙動の変更なし)

## [0.57.3] - 2026-11-24

### 修正: `url_base` の source で、ホストを読めない相対 URL のページが全コマンドを traceback で止める

- **症状**: `url_base` を持つ preset (Vite / Vitest) で、`llms-full.txt` のページの `url:` が、ホストを `urllib.parse.urlparse` が読めない形 (`//[name].example.com/guide/x.md` のような IPv6 アドレスでない角括弧のホスト、閉じない `[`、対の無い `]`、NFKC で `/` に変わる文字を含むホスト) だと、`urljoin` が `ValueError` を投げ、`fetch-index` / `search-index` / `search` / `sections` / `content` / `search-content` のすべてが、そのページだけでなくコマンド全体で終了コード 1 の traceback になった。0.57.2 の `urlsplit` と同じ種類の `ValueError`。手元のキャッシュの `llms-full.txt` に該当するページは無い (上流にこの形が入ったときに起きる)
- **方針**: 結合できない URL は、書かれたまま残す (相対 URL のまま)。ページは本文もタイトルも見出しも今までどおり使え、`page_ref` に書かれたままの URL を渡せばそのページを引ける (結合した URL を渡しても当たらないだけで、エラーの扱いになる)。0.57.2 の「ホストを読めない URL は取得の失敗と同じ扱い」に揃えた。URL を捨てる案 (ページの URL を無しにする) は取らない。`url_base` を持つ同梱 preset は `llms-full.txt` の本文だけを読み、ページの取得をしないので、別の traceback は出ない
- ホストを読める相対 URL の結合は変わらない (`/x.md`・`x.md`・`//cdn.example.com/x.md`・`//[::1]/x.md`・絶対 URL は旧版と同じ。`loop/stage` と手元のキャッシュ全ファイル × 同梱 preset の URL を比べて差 0)
- テスト: `test_unreadable_url_base.py` を足した。ホストを読めない 5 形 (角括弧のホスト・閉じない `[`・対の無い `]`・NFKC の `/`・`//[name]`) を先頭のページに置いた 2 ページのファイルで、vite と vitest の両方について、URL が書かれたまま残りもう 1 ページは今までどおり結合されること、6 つのコマンドがどれも終了コード 0 で traceback を出さずもう 1 ページを返すこと、悪いページがあってもほかのページの一覧の行が変わらないこと、ホストを読める 5 形の結合が変わらないことを固定した

## [0.57.2] - 2026-11-24

### 修正: `respect_robots` の source で、ホストを読めない URL の項目が `search` / `sections` を traceback で止める

- **症状**: `respect_robots` を持つ `body: fetch` の preset (Firebase / Zed / Amp) で、`llms.txt` の項目のホストを `urllib.parse.urlsplit` が読めない (IPv6 アドレスでない角括弧のホスト `https://[your-instance].example.com/…` は Python 3.11.4 以降、閉じない `[` と対の無い `]` は全版、NFKC で `/` などに変わる文字を含むホスト) と、そのページを取る `search`・`sections`・`content`・`search-content` が `ValueError` の traceback で終了コード 1 になった。`search` は候補の 1 件でこれが起きると、ほかの候補も出さずに止まった。`robots.txt` を読む前の URL の分解が、取得の失敗として扱われていなかった。手元のキャッシュの `llms.txt` 8 本 (9,325 URL) には該当する項目は無い
- **変更**: ホストを読めない URL は、読む `robots.txt` が決まらないので取得せず、`robots.txt` の拒否と同じく取得の失敗として扱う (`the host of the URL cannot be read (…), so there is no robots.txt to check and it is not fetched`)。`search` と `search-content` はその候補だけを `(skip: fetch failed …)` で飛ばしてほかの候補を続け、`sections` / `content` はそのページについて `Error: Failed to fetch …` で終了コード 1 になる。古いキャッシュがあれば、拒否のときと同じく WARNING を出してそれを返す。`index_url` を読めない sources.json の profile も同じ扱いになる。ページにもそのホストの `robots.txt` にも要求は出さない。読める URL の判定は変わらない (手元のキャッシュの 9,325 URL × 2 通りの `robots.txt` で旧版と一致)
- 転送先のホストを読めないとき (urllib が転送先を分解する時点で `ValueError`) は、0.57.1 でも取得の失敗だった。挙動は変えずにテストで固定した
- テスト: 同梱の 3 preset それぞれで、ホストを読めない 4 形の項目を先頭に置いた `llms.txt` に対して、`search` がその候補だけを飛ばしてほかの候補の本文を出すこと、`sections` / `content` / `--page-ref` の `search-content` がそのページを取得の失敗にし、ほかのページの `sections` は開くこと、firebase の全ページの `search-content` がその 1 件だけを飛ばすこと、どのコマンドもそのホストに要求を出さないことを固定した。`robots.txt` を読む同梱 preset がこの 3 つであることも確かめる。汎用の profile では、`index_url` を読めないときの終了と、古いキャッシュを WARNING 付きで返すこと、読めない転送先が取得の失敗になることを固定した

## [0.57.1] - 2026-11-18

### 修正: render を読むたびに、`llms.txt` と比べるページ数の警告が誤って出る

- **症状**: 0.49.0 の比の警告 (ページ数が `llms.txt` の異なる URL 数の半分を下回ると stderr に WARNING) が、render の preset を読むたびに出ていた (`split into 137 pages, but its llms.txt lists 411`)。`render.com/docs/llms.txt` は docs のほかに記事・ブログ・変更履歴を並べ (ローダーが読む 411 項目のうち `/docs/` の下は 225)、`llms-full.txt` は docs だけを持つ。壊れていないファイルで「上流で壊れているかもしれない、続くなら報告を」と案内していた。stdout と終了コードは正しかった
- **変更**: 比べる URL を、profile の `url` のディレクトリ (パスの最後の `/` まで。render なら `https://render.com/docs/`) の下にあるものに限る。ディレクトリそのもの (`/docs`・`/docs.md`) も数え、`/docsearch` のように接頭辞だけ同じパスは数えない。ホストは大文字小文字を区別せず、スキーム・ポート・パスは書かれたまま比べる。WARNING の行は `… lists 225 under https://render.com/docs/` のように数えたディレクトリを添える。ディレクトリの下に 1 件も無い索引 (`llms-full.txt` をサイトの別の場所やミラーに置く source) は今までどおりすべてを数える (0 件を数えると警告が出なくなるため)。preset のキーは足していない。render の `index_url` は外さない (`page_url` が無く、ページの URL を `llms.txt` との突き合わせで付けている)
- `index_url` を持つ同梱 preset の手元の写し 16 組 (`body: fetch` の 3 つはこの警告を出さない) で、警告が変わるのは render だけ (比 0.33 → 0.61)。数える URL が減るのは render 411 → 225、codex 210 → 203 (`/docs/` の外の `/guides/` などの項目。うち 5 つは `llms-full.txt` のページで、閾値は 105 → 101.5 ページ)、hono 92 → 91 (GitHub の 1 項目)。出る → 出ないになるのは、ページ数が 0.57.1 の閾値以上・0.57.0 の閾値未満の写しだけ (閾値は数える URL × 0.5。手元の写しでは render 112.5〜205.5 ページ (きれいな写しの 137 ページを含む)、codex 101.5〜105 / 96.5〜99 ページ。ほかの preset は数える URL が変わらないか、hono (閾値 46 → 45.5) のように間に整数が無い)。手元の写しを壊した 256 件 (先頭で切った写し・閉じ記号を連結した写しなど) では 3 件、別の壊れ方の 784 件では 26 件 (render 23・codex 3。codex の分はどれもページの約半分が消えた写し) で、どちらも出ない → 出るは 0 件 (数える URL は減るだけ)、ほかの警告の行の差も 0 件。実測は `docs/generic-llms-txt-source.md` の「2026-11-18 実測 (0.57.1)」
- `urlsplit` が読めない URL (IPv6 アドレスでない角括弧のホスト `https://[service-name].onrender.com/…`、閉じない `[`) の項目はディレクトリの下に数えず、profile の `url` が読めないときはすべてを数える (比の警告は診断なので、URL の読みの失敗でコマンドを止めない)。テスト: そうした 2 項目を足した索引でも数える範囲が変わらず 3 つのコマンドが stderr に何も出さないこと、`url` が読めない profile ではすべてを数えて警告することを固定した
- README の `index_url` の定義を「`url` の `llms-full.txt` のページを並べる `llms.txt`」にし、docs の一部の節しか並べない索引 (Next.js の `/docs/llms.txt`) は指さないこと、docs の外の節も並べる索引 (Render) と 1 つの言語のページだけを並べる索引 (PixAI) は使えること、比の警告が数える範囲を書いた
- テスト: render の 2026-11-18 の `llms.txt` と `llms-full.txt` から切り出した fixture で、`/docs/` の下の 11 項目 (全 29 項目) だけを数え、キャッシュと `--file` の両方で 3 つのコマンドが stderr に何も出さないこと。5 ページで切った写しでは出て、行の件数がその行の名指すディレクトリの下の項目から数え直せること。比の境目が `url` のディレクトリの下の項目で決まり、`index_url` のディレクトリ (サイトのルートの `llms.txt`) では決まらないこと。ディレクトリの下かどうか (ディレクトリそのもの・`.md`・クエリ・`#…`・ホストの大文字小文字・接頭辞だけ同じパス・パスの大文字小文字・別のスキーム・別のホスト・ポート・`-` や `\_` で始まる段) と、ディレクトリの切り出し (クエリと `#…` の中の `/`、パスの無い URL)。ディレクトリの下に 1 件も無い索引はすべてを数え、行がディレクトリを名指さないことを固定した。同梱の render の preset の `url` が `/docs/` の下にあることも固定した (render はサイトのルートにも同じファイルを置き、ファイル自身はルートを案内する。`url` をルートに移すと 411 項目をすべて数えて警告が戻る)

### docs・テスト: nextjs / vite / vitest / vercel に `index_url` を足さない判断を残す

- 0.49.0 の比の警告を nextjs でも効かせるため `index_url` (`https://nextjs.org/docs/llms.txt`) を足す案を測り、4 preset のどれにも足さないことにした (presets.json は変えていない)。nextjs の `/docs/llms.txt` は 474 ページ中 299 しか並べず (Pages Router の 167 は `/docs/pages/llms.txt`)、比の警告は 150 ページ未満でしか出ない。既知の崩れ方 (閉じ記号の連結) は既存の警告が捕まえ、足すと全コマンドが `llms.txt` を読むようになる。vite / vitest の `llms.txt` はリンクがすべて相対で、読める項目が 0。vercel の `/docs/llms.txt` はサイト全体の `/llms.txt` への 308
- `docs/generic-llms-txt-source.md` に「2026-11-17 実測: llms.txt を index_url にできるか (nextjs / vite / vitest / vercel)」の節 (取得結果・nextjs の範囲・壊れ方ごとの警告の表・vite / vitest / vercel・見送った案・測り方) を足した。壊れ方ごとの警告と `index_url` を足した写しの前後比較は 0.57.1 のコードで測り直した。0.49.0 の追記は 2 か所を直した (`nextjs` に `index_url` が無いことに新しい節への参照を足し、「捕まえられない例」に `index_url` があっても比 0.5 では 2〜3 割の欠落は捕まらないことを足した)
- テスト: 4 preset が `index_url` を持たないことを、preset ごとの理由と見直すときの手順をコメントに書いて固定した (`scripts/tests/test_parse_llms_txt.py`)

## [0.57.0] - 2026-11-18

### 追加: ページの頭がコードブロックの中にあるとき stderr へ警告する

- **症状**: 入れ子の同じ長さの fence の見本 (内側の閉じで外側が閉じ、最後の記号の行が新しいブロックを開く) や閉じの無い開きがあると、後ろのブロックで閉じ直すまでの間にあるページの頭がコードブロックの中に入り、前のページの一部になる。ファイルの末尾までに閉じ直すと、0.49.0 の警告はどれも出なかった (`llms.txt` と比べる警告も、欠落がページの半分に届かなければ出ない)
- **変更**: 分割の規則は変えず、検出だけ足した。`split: frontmatter` / `split: h1` では `page_url` の規則でページの URL まで揃う frontmatter か H1、`split: line` では見本として読み飛ばした区切りの行がコードブロックの中にあるとき、件数・最初の 1 件の行・それを含むブロックが開いた行を WARNING の 1 行で出す。URL は同じコードブロックの中だけで探す (外に出ると次のページの本物の `Source:` 行を拾う)。ファイルがコードブロックの中で終わるとき (0.49.0 の警告) はそちらだけを出す。stdout・終了コード・ページの並びは変わらない
- `page_url` の無い `split: frontmatter` / `split: h1` では出さない。コードブロックの中に URL まで揃ったページの頭の見本がある source (`llms-full.txt` の書式を説明するページなど) では、壊れていなくても出る (取り直した同梱 preset の 43 ファイルでは 0 件)。壊れた版 49 件では 23 件で出て、21 件は件数が欠落ページ数と一致した。分割の時間の増え方は 1 ファイルあたり 5% 以内 (実測は `docs/generic-llms-txt-source.md`)
- テスト: 3 つの splitter それぞれで出る形と出ない形 (frontmatter の `page_url` のキー (`url` と、長い横線で囲む Vercel の形の `source`)・`link:`、h1 の `line:`・`h1-link`・`page_url` なし、シェルの `# コメント`、閉じの無い開き、frontmatter の中でブロックを閉じる行の後ろのリンク (直後に開く別のブロックの中のリンクを含む)、`link:` の 20 行の先読みの境目)、6 つのコマンドで 1 行ずつ出ること、`index_url` があるときは 1 ページの欠落でもこの行だけが出ること、`skip_empty` と `split: auto` での出方を固定した

### 修正: 先頭にコメントや XML 宣言がある HTML と、`<head>` / `<body>` で始まる HTML を本文としてキャッシュする

- **症状**: 0.51.0 の soft 404 の判定は、先頭 1 KiB の BOM と空白の後が `<!doctype html` か `<html` のときだけ HTML とみなした。doctype の前にコメントがある HTML、XML 宣言で始まる XHTML、`<html>` を省いて `<head>` / `<body>` から始まる HTML、1 KiB を超える前置きの後の doctype、空白の無い `<!DOCTYPEhtml>` は本文としてキャッシュされ、良いキャッシュを上書きした (`llms-full.txt` / `llms.txt` は `--max-age` の間 `format may have changed` の終了コード 2 になり、`body: fetch` のページは HTML がそのまま本文として出る)。逆に、`<Html lang="en">` (MDX / React のコンポーネント) で始まる本文を HTML とみなした
- **変更**: 先頭の BOM・空白・HTML のコメント (`<!-- … -->`)・`<?xml … ?>` を読み飛ばし (先頭の 64 KiB まで)、次が doctype (大文字小文字と空白の有無を問わない) か、すべて小文字かすべて大文字の `<html>` / `<head>` / `<body>` のときだけ HTML とみなす。`<div>`・`<SYSTEM>`・MDX のコンポーネント (`<Note>`・`<Html>`・`<Head>`)・`<meta>`・`<title>` で始まる文書は本文として読む (本物の文書を HTML とみなす誤りの方が重いため)。読み飛ばしは正規表現 1 本ではなくループで書いた (コメントのくり返しを 1 本の正規表現で書くと、コメントの数に対して指数時間になる)
- 実例の soft 404 は観測していない。手元の本文 125 本 (`llms-full.txt`・`llms.txt`・ページ・`robots.txt`) の判定は変わらない
- テスト: 読み飛ばすもの・数えるタグ・数えないタグ (大文字小文字の混ざった `<Head>` など)・空白 (フォームフィードと垂直タブ、doctype の中の改行、タグ名の後ろの改行)・64 KiB の境目の判定、コメント 30 個と 64 KiB を埋めるコメントが時間をかけないこと、コメント始まりと `<head>` 始まりの HTML がキャッシュされず良いキャッシュが残ること、先頭がコメントの Markdown がキャッシュされることを固定した

### 変更: firebase の preset も robots.txt を読む

- 同梱 presets のうち `body: fetch` の preset (Firebase / Zed / Amp) は、すべて `respect_robots: true` にした (ページをたどる取得は `robots.txt` に従う)。`body: full` の preset は profile の `url` / `index_url` の 1〜2 ファイルを `--max-age` ごとに取得するだけでページをたどらないので対象外。今の Firebase の `robots.txt` は、`llms.txt` に並ぶ 7,475 URL のどれも拒否しない
- 費用: キャッシュに無い firebase のファイルを取得する実行で、`robots.txt` の要求が 1 回増える (ページの cache に置き、`--max-age` の間は読み直さない)。`robots.txt` だけが読めない (接続の失敗・5xx・応答なし) とき、そのキャッシュが無ければ、その実行ではキャッシュに無い firebase のファイルを 1 つも取得しない (Zed / Amp と同じ。一度でも読めていれば、古い `robots.txt` を WARNING 付きで使う)
- テスト: `body: fetch` の同梱 preset がすべて `respect_robots` を持つこと、firebase の要求が `robots.txt`・`llms.txt`・ページの順で `robots.txt` は 1 回だけになること、`robots.txt` が読めないときの終了コードと要求を固定した。移行の比較は、firebase の corpus を置く一時のキャッシュに合成の `robots.txt` を置く (専用 script の出力の記録は変えていない)

### テスト: テストが利用者の既定のキャッシュ (`~/.cache/llms-docs`) に書かない

- **症状**: テストが既定のキャッシュの置き場を解決すると、利用者の実際のキャッシュ (`LLMS_DOCS_CACHE_DIR` / `$XDG_CACHE_HOME/llms-docs` / `~/.cache/llms-docs`) を指した。案内のコマンドを書かれたまま実行する往復テストは、コマンドから `--cache-dir` が落ちる誤りがあると、fixture の本文でそのキャッシュを上書きし、skill は `--max-age` (既定 7 日) の間その内容を読む
- **変更**: すべてのテストが読み込む `scripts/tests/_loader.py` が、読み込まれた時点で `HOME` と `XDG_CACHE_HOME` を suite の一時ディレクトリに向け、`LLMS_DOCS_CACHE_DIR` を外す (プロセスごとに 1 回。終了時に消す)。`unittest discover` でも単体のテスト指定でも効き、テストが起こす子プロセスも同じ env を受け継ぐ。`PYTHONUSERBASE` は元の値を渡す (子の Python が同じ user site の package を見るため)。既定の置き場の解決規則のテストは今までどおり動き、手元の全件のキャッシュで確かめる任意のテスト (`LLMS_DOCS_PARITY_CORPUS=1`) は、置き換える前の env から置き場を解決して読むだけ
- テスト: suite の中で既定の置き場が一時ディレクトリの中にあること、外側の env を別の一時ディレクトリに向けた子プロセスで `--cache-dir` を落とした案内のコマンドを実行しても、そこに何も書かれないこと (`unittest discover` と単体のテスト指定の 2 つの起動形) を固定した

## [0.56.0] - 2026-11-18

### 修正: ai-sdk の search で、H3 の加点が本文ヒットのあるページを一覧から消す

- **症状**: `ai-sdk` は 0.51.0 から H3 も索引に読む。H3 の加点 (キーワード 1 語ごとに +1) があると、H1 / H2 だけの索引 (`index_heading_level: 2`) なら一覧に出ていた本文ヒットのあるページが消えた。型は 2 つ: H3 の +1 で上がったページが候補 (`--top-n`) の枠を取り、元の候補が消える (押し出し)。H3 の +1 で枠に入ったページがタイトルなど H3 以外にも当たり (H3 だけの候補ではない)、本文ヒットを持つと、全文検索の補いが止まって `[body-only]` の行が付かない (補いの停止)。`Chatbot Tool Usage` では、`Chatbot` (H1 / H2 で 11 点、H3 で 12 点) が同点で文書順が前の `tool` (12 点、26 ヒット) の枠を取り、その本文ヒットで補いが止まって、補いの `Tool Calling` (31 ヒット) と `Generating Text` (6 ヒット) も消えていた
- **変更**: profile のキー `h3_keeps_h2_results` を足し、同梱 presets では `ai-sdk` だけで有効にした。有効な source の `search` は、今の行 (行・順・補いの判定) をそのまま出し、H1 / H2 だけの索引なら出る本文ヒットのある行のうち一覧に無いものを、その索引での並びと表示のまま (その索引の `index_score`、`[body-only]`)、ヒットのある行の下、ヒット 0 の行の上に足す。H1 / H2 の索引の候補が今の候補と同じページなら、その索引の行は求めない。戻した行があるときは見出し行 (members の alias では member ごとの件数の行) に `; N more from the H1/H2 index after the rows with hits` を添える。`Next:` 行は本文ヒットのある上位 3 行から選ぶので、戻した行に付くのは、今の行で本文ヒットのある行 (`--include-changelog-priority` が無ければ Changelog / Release notes のページは数えない。戻した行はその行より上に入る) が 3 未満のときだけ。今の索引の先頭の候補が `Next:` 行を持つ規則は、戻した行には当てない。Changelog / Release notes のページは、戻した行でも `--include-changelog-priority` が無ければ最後
- キーは bool で既定 `false`。`rank_from: pages` (既定) かつ `index_heading_level: 3` でだけ書け、`body: fetch` と members の alias では書けない (`h3_only_keeps_full_search` と同じ検査)。`search-index` と、キーの無い source は変わらない
- H1 / H2 の索引の順位付けは毎回するが、H3 の索引が読んだ見出しの H1 / H2 を使う (全ページの見出しを読むのが順位付けの時間の大半のため)。1 クエリの順位付けと本文の照合 (プロセスの起動とファイルの読み込みを除く) は 143 → 188 ms (無作為の 100 クエリ。見出しを読み直す形では 233 ms)
- 実測 (2026-11-03 の `ai-sdk` のキャッシュ 541 ページ、タイトル・H2・H3・H3 にだけある API 名・H2 + その下の H3 の組から作った 4,109 クエリ、0.55.0 との比較) は `docs/generic-llms-txt-source.md` の「悪化の型 (3)」。本文ヒットのあるページを失うクエリは 795 (1,259 ページ。押し出し 1,011、補いの停止 248) → 0。1 行目・今の行・順が変わるクエリは 0。戻した 1,259 行のうち上位 5 行に入るのは 412。持ち主 (そのタイトル・見出し・API 名を持つページ) の最良順位は延べ 4,280 件で上がる 18 / 下がる 0。行数は平均 5.31 → 5.61、最大 10 → 13。今の上位 3 行のうちヒット 0 の行 79 件が、戻した行の下になって 6 行目以降に下がる (どれも持ち主のページではない)。H1 / H2 の索引の行を求めるのは、候補の集合が変わる 1,535 クエリ (37%) だけ
- テスト: 調査の合成 corpus (押し出しと補いの停止を 1 回ずつ起こす 4 ページ) と、実キャッシュから `After (Anthropic)` の 6 ページを切り出した corpus (H3 の `After (Anthropic)` で `Reasoning` が候補に入り、9 ヒットの `HarnessAgent` が枠から出る) で、`--file` とキャッシュの両方で行・順・見出し行を固定した。合成 corpus の 14 クエリ (`-` で始まる語・エスケープ・機能語・記号を含む) × 4 つの `--top-n` で、H1 / H2 の索引の本文ヒットのある行が 1 回ずつ含まれ、今の行の順と 1 行目が変わらないことと、戻した行の位置を確かめる。戻した行の番号の `content` と、出力の `Next:` 行を書かれたまま (shell の規則で分割して) 実行してそのページと節を開くこと、候補の集合が同じクエリでは H1 / H2 の索引の行を求めないこと (比べるのは今の行のうち `[body-only]` でない行のページ。今の行に `[body-only]` の行がある `beta notes` でも求めない)、見出しを読むのは 1 ページ 1 回であることも固定した。0.51.0 の `citations` のテストは、H1 / H2 の索引の側で全文検索の補いの判定が 1 回増えるので、期待を 2 → 3 回に直した

### 修正: ai-sdk で、複数のタイトルの一部に当たる参照が、URL の末尾なら 1 ページに決まるのに曖昧エラーになる

- **症状**: `ai-sdk` の `<page_ref>` は int / タイトルの部分一致 / 完全 URL / slug の順に試し、前の形が複数に当たると後ろの形に進まない。`openai` は 8 件のタイトル (`Azure OpenAI` / `OpenAI Compatible Providers` など) の一部なので、URL が `/openai` で終わるのは `OpenAI` のページだけなのに、`Ambiguous title substring` で止まっていた。2026-11-03 のキャッシュの全ページを URL の最後の 1 段で引くと、自分を開くのは 541 のうち 429 で、53 がタイトルの曖昧エラーだった
- **変更**: `page_ref_forms` で `title` より後ろに `slug` がある profile (同梱では `ai-sdk` だけ) で、参照が 2 件以上のタイトルの一部に当たったときは、同じ参照を `slug` の形と同じ照合で解き直す (URL がその段で終わるページ。複数なら `/<lang>/<slug>` ちょうどの 1 ページ)。1 ページに決まればそれを開き (終了コード 0)、stderr に 1 行の `Note:` を出す: 参照が何件のタイトルの一部か、開いたページ、他のタイトルのページ (最大 5 件の `[N] URL`。URL の無いページはタイトル) と、その先頭を開くコマンド (`Next:` 行と同じ部品で組み立てた、番号を入れた完全なコマンド。サブコマンドと既定でないオプションを引き継ぐ)。`/<lang>/<slug>` ちょうどで選んだときは、続けて slug の形の `Note: '<slug>' also matches …` も出す。決まらなければ (URL がその段で終わるページが無いか、選べない複数) 今どおり `Ambiguous title substring` で終了コード 1。「前の形が複数に当たると後ろの形に進まない」の、title → slug に限った例外。照合は slug の形と同じで大文字小文字を区別するので、`OpenAI` は今どおり曖昧エラー (タイトルがちょうど `OpenAI` のページが候補の先頭)。URL の末尾の照合は、slug の形・タイトルに 1 件当たったときの `Note: '<ref>' matched the title of [N] …`・この段の 3 か所で同じ関数を使う
- 今ページを開く参照は、すべて同じページを開く。2026-11-03 のキャッシュで、全ページの URL の最後の 1 段は自分 429 → 469 / 別のページ 1 → 1 (タイトルで先に開く `acp`) / タイトルの曖昧 53 → 13 / slug の曖昧 58 → 58、2 段は 535 / 6 (変わらない)、3 段 528、完全 URL 541、自分のタイトル 421 → 426。前に開いていた参照が別のページを開くようになったものは 0
- テスト (`tests/test_ai_sdk_preset.py`): 複数のタイトルの一部で URL がその語で終わるページが 1 つの語は、そのページを開いて `Note:` を 1 行出す。URL が 2 つ・0 で終わる語は今どおりの曖昧エラー。タイトルに無いページも開く。他のタイトルが 5 件を超えると件数を添える。URL の無いページはタイトルで名指す。他のタイトルは曖昧エラーの候補と同じ並び (タイトルがちょうど参照のページが先) で、`Note:` のコマンドはその先頭のページを開く。`/<lang>/<slug>` ちょうどで選んだときの 2 つの `Note:`。`slug` が無いか `title` より前にある profile は今どおり。今ページを開く参照は同じページを開く。`Note:` のコマンドを `sections` / `content <見出し>` / `search-content --page-ref` のそれぞれで出させ、書かれたまま実行して名指しのページを開き、オプションが同じ出力の `Next:` 行と同じであることを、キャッシュと `--file` で確かめる。`-` で始まり引用符・エスケープ・`#` を含む見出しとクエリが、コマンドの `--` の後ろにそのまま戻ることも確かめる。実キャッシュから `openai` で名指せる 8 ページを切り出した corpus で、`openai` / `azure` が開くページと `Note:` の全文、`Note:` のコマンドの往復、`OpenAI` / `Azure OpenAI` の候補の並びと全候補のコマンドの往復を固定した

### 修正: タイトル・URL の部分一致の曖昧エラーが、候補をページ順の 20 件で黙って切る

- **症状**: 曖昧エラーの候補はページ順の先頭 20 件で、切ったことを出さなかった。`ai-sdk` の `tool` は 42 件のタイトルに当たり、タイトルがちょうど `tool` のページは 42 件目で一覧に出なかった。既定の `page_ref_forms` (int / title / url_substring) では完全な URL も URL の部分一致として読むので、その URL を含む長い URL のページにも当たる。nextjs の `https://nextjs.org/docs/app/guides` は 81 件に当たり、その URL のページは 23 件目で一覧に出なかった。同じ URL の別々のページ (`page_ref_forms` の `url`) の候補も同じだった
- **変更**: タイトル・URL の部分一致の候補を、タイトルが参照と大文字小文字を無視してちょうど同じページ (見出しの id を外す前のタイトルも見る)、URL が `/<参照>` で終わるページ (slug の形と同じ照合。参照が `http(s)://` で始まる完全な URL なら、URL がその参照のページ。`url` の形と同じく `.md`・クエリ・`#…`・末尾の `/`・`page_url_strip_suffix` を無視し、大文字小文字も無視して比べる)、残りの順に並べ (それぞれページ順)、先頭の 20 件を出す。20 件を超えるときは候補の後に `(showing 20 of 42 matches; pass more of the title, a longer URL tail, or the full URL)` の行を出す (コマンドは付かない)。挙げる方法は、その source の `page_ref_forms` で受け付けるもの (タイトルの曖昧で、URL を持つ候補があり `slug` か `url_substring` があれば `a longer URL tail`、`url` か `url_substring` があれば `the full URL`。URL の部分一致では `more of the URL, or the full URL`)。参照が候補のどれかの URL そのものなら、他の候補の URL はそれを含むので URL を足しても絞れず、`(showing 20 of 81 matches; other URLs contain this whole URL, so pass a page number)` を出す。同じ URL の別々のページを 20 件で切ったときも `(showing 20 of 21 matches; the pages share this URL, so pass a page number)` を出す。各候補の行の形と番号のコマンドは変えない。既定の `page_ref_forms` の source にも効き、変わるのは曖昧エラーの候補の順と件数の行だけ
- 手元のキャッシュの nextjs (473 ページ)・cloudflare-workers (457)・vercel (1,613) でも、全ページの URL の末尾 1〜3 段・完全 URL・自分のタイトルを引いて比べ、開くページと終了コードが変わる参照は 0。自分のページがタイトルの曖昧エラーの候補に出ない参照は nextjs 8 → 4、cloudflare-workers 1 → 0、vercel 54 → 30 (残りはどれも自分のタイトルに参照を含まないページで、タイトルの形が先に別のページに当たる)
- 完全な URL: 手元のキャッシュの 21 source (5,342 ページ) で、各ページの URL・その大文字小文字違い・末尾に `/` を足した形・1 文字欠けた形・親の段の URL、URL の末尾 1〜3 段、タイトルとその語の 51,515 の参照を引いた。0.55.0 と比べて開くページと終了コードが変わるのは、`ai-sdk` でタイトルの曖昧エラーが slug で開くようになる 84 件だけ (別のページを開く参照は 0)。完全な URL が URL の部分一致の曖昧エラーになる 1,525 件 (13 source) のうち、URL がその参照のページが候補にある 827 件で、そのページが先頭に来る (0.55.0 のページ順では 45 件で 20 件に入っていなかった。ページ自身の URL では nextjs 2・vercel 13)。件数の行が `other URLs contain this whole URL` を言うのは、その 827 件のうち 21 件以上に当たる 127 件で、1 文字欠けた URL のようにどの候補の URL でもない参照は今までどおり `more of the URL, or the full URL`
- テスト (`tests/test_page_ref_forms.py`): 参照を含むタイトルが 23 件で、タイトルがちょうど参照のページを末尾に置いた corpus で、そのページが 1 行目に出て候補が 20 件、件数の行が 1 行だけ出る。20 件以下なら件数の行は出ない。タイトル一致 → URL の末尾 → ページ順の並び (`.md.txt` の接尾辞と、id を外す前のタイトルも。タイトルに無い URL の部分一致も)。`page_ref_forms` ごとの件数の行の文面と、URL の無い corpus。同じ URL の 21 ページ。候補のコマンドを `sections` / `content <見出し>` / `search-content --page-ref` で出させて全部を書かれたまま実行し、名指しのページを開くこと、件数の行がコマンドとして拾われないこと。完全な URL が他の 22 ページの URL の一部になる corpus で、その URL のページが先頭に出て件数の行が `other URLs contain this whole URL, so pass a page number` になること (参照の大文字小文字違い、ページの URL の末尾の `/`・`.md`・クエリ・`#…`、`page_url_strip_suffix` の有無も)。どの候補の URL でもない参照 (1 文字欠けた URL、ページの URL に無い `/` を足した URL、`http(s)://` で始まらない参照) は今までどおりページ順と `more of the URL, or the full URL`。20 件と 21 件の境目、URL の形の敵対入力、URL を含むタイトル。実キャッシュの vercel から切り出した `https://vercel.com/docs/connect` の 28 ページを同梱の `vercel` preset で読み、`--file` とキャッシュの両方で、そのページ (ページ順で 23 件目) が先頭に出て、全候補のコマンドを書かれたまま実行して名指しのページを開くこと、件数の行のとおり URL の代わりにページ番号を渡すと 20 件の外のページも開くことを固定した

## [0.55.0] - 2026-11-18

### 修正: 索引の点数がキーワードを語の途中にも当て、無関係なページが上位に来る

- **症状**: `search-index` / `search` の索引の点数 (タイトル・description・tags・見出し) は、キーワードを部分文字列で照合していた。キーワードが別の語の途中にあるだけのページが点を取り、本来のページより上に出た。`search-index --source ai-sdk citations` の 1 位は `Model Context Protocol (MCP) Elicitation` (12 点。タイトル・tag・description・H2 のどれも elicitation の中の citation) で、`Citations` の見出しを持つ Generating Text / Amazon Bedrock は 1 点だった。`search` でも、本文のヒットが 0 の MCP の 2 ページが候補 5 枠のうち 2 枠を取った。2 語のクエリでは全キーワード一致の加点 (+10) まで付いた (`MCP citations` で Elicitation が 33 点)。同じ型は全 source にあった (claude-platform の `hooks` の 1 位が Organization webhooks、`text` の上位が Context editing / Context windows、`Delete file` の上位 5 件に Delete User Profile が 2 件、firebase の `struct` は定型の description の infrastructure で 7,320 項目中 3,054 項目に当たる)
- **変更**: キーワードが語、または語の部分の先頭から始まるときだけ一致とする。語の部分は `-` / `_` の後と camelCase の段 (`streamText` の `Text`、`UIMessage` の `Message`、`AI_APICallError` の `APICallError` と `CallError`)。大文字の略語の複数形で、大文字の連続の後に語末の `s` だけが続くときは段にしない (`URLs` / `PDFs` / `IDs` の `s` は複数形なので、`ls` は `URLs` に、`ds` は `IDs` に当たらない。`UIMessages` の `messages`・`getURLs` の `urls`・`OAuth` の `auth` は当たる)。後ろ側は自由で、前方一致は残る (`auth` → Authentication、`config` → Configuration、`snapshot` → Snapshotting)。語の文字は ASCII の英小文字と数字だけで数えるので、日本語の隣の語は今までどおり当たる (`フックの設定` の `設定`、`Claude Codeでhooksを使う` の `hooks`)。`/hooks` のように記号で始まるキーワードは今までどおり部分文字列で照合する。完全一致 (+10)・複合語の fallback・重み・全キーワード一致の加点の規則は変えていない。語の途中の一致は加点にも数えない (`MCP citations` で Elicitation は 11 点)
- **受け入れる損失**: 小文字でつながった複合語の後ろ側と、接頭辞の付いた語には当たらなくなる (`agents` → subagents、`start` → Quickstart、`space` → workspace、`data` → metadata、`install` → Uninstall)。規則では `eli|citation`・`web|hooks` と区別できないため。語全体で打てば当たり、本文の検索 (`search` の本文ヒット・`search-content`・0 件のときの語ごとの件数) は部分文字列のまま。claude-code の `agents` では Create custom subagents が上位 5 件から外れる (`subagents` では当たる)
- tags は語ごとに正規化してから照合する (タイトルと同じ)。複数語の tag の途中の語の複数形も畳むようになる (同梱の ai-sdk の tag 51 種では差 0)
- 実測 (手元のキャッシュの 22 source。実行する前に期待のページを決めて作った 15 型 6,991 の対照クエリ、期待のページを決めずに選んだ 415 クエリ、`search` の端から端まで) は `docs/generic-llms-txt-source.md` の「2026-11-18 実測 (0.55.0)」。旧の上位 3 件にいて新の上位 5 件に無いページは 1,002 件で、すべてキーワードが別の語の途中にあるだけの一致で点を得ていた (うち 851 件は新で 0 点)。点が上がった組は 0。期待のページを持つ対照クエリで結果が 0 件になったものは 0 で、語の途中の一致にしか当たらなかったクエリ (持ち主の無いクエリ) は 0 件になる (415 中 54: `claude-platform` の `UI` / `form`、`claude-code` の `IDs`、`cloudflare-workers-ai` の `lint`、`ai-sdk` の `ls` と、略語の複数形の末尾 2 字の 63 クエリのうち 49)。`search` では、ページを 1 つずつ取得する source を除き全文検索の補いで行が出る (54 中 48)。順位付けは 1 クエリあたり 6〜11% 遅くなる (vercel 41.3 → 45.7 ms、firebase 92.2 → 98.0 ms、ai-sdk 12.3 → 13.1 ms)
- 移行の比較: claude-code の `search-index "workers side"` (`cd-code-search-index-multi`) で、旧 script が description の inside の side で出していた `[6] Quillon Desktop in a sandbox VM (score: 2)` が出なくなる。golden は書き換えず、`GENERIC_INTENDED_DROPPED_ROWS` に理由とともに記録し、差がその行と件数行だけであることをテストで固定した (AGENTS.md の除外に追記)
- 3 つの SKILL.md の「見つからないとき」の近くに、索引の点数は語・語の部分の頭で照合するので語全体で打つ (`agents` ではなく `subagents`)、本文の検索は部分一致のまま、を 1 行足した
- テスト: 語の途中で 0 点になるもの・2 語で加点を失うもの・語の頭と語の部分の頭で残るもの・日本語・受け入れる損失・略語の複数形 (手元のキャッシュの description から切り出した `URLs.` / `PDFs,` / `IDs.` を含む) の値を固定した。2 語目以降の語の部分の位置は、手前の語が複数形の畳み込み・`-`・`İ` で書かれた形より短くなるときと、空白が続くときも固定した (位置を書かれた語の長さで数える変異が、それまでの suite をすべて通っていた)。複数形の `s` の語末は「後ろが ASCII の英数字でない」なので、`.` / `,` に加えて `)` (nextjs の `(SPAs).`)・日本語 (`URLsの設定`)・`-` (`URLs-based`) が続く形も固定した (語末を狭める変異 3 つが、それまでの suite をすべて通っていた)。`iOS` の大文字の扱いのテストは `Configuration` では効かなくなったので、語の頭に `io` を持つ `Ionic` を足した

### 修正: fetch-index の `Next:` 行と案内の中のコマンドが `-` で始まる ref に差し替えると落ちる

- **症状**: `fetch-index` が出す `Next: … sections <page_ref> --source …` と `sections <slug> --source …` は、0.47.3 で決めた「オプションを先に、プレースホルダは `--` の後ろに」の規則から漏れていた。`<page_ref>` を `-beta` のような `-` で始まる ref (URL の末尾が `-` で始まるページの slug など) に差し替えると、argparse がオプションと読んで終了コード 2 で落ちた。案内の文の中のコマンドも同じだった: 0 件のときの `Tip:` の `search-content --page-ref <page_ref> -- "<query>"` (ページを 1 つずつ探す source)、`llms-full.txt` が未取得のときの `search-index` の `Note:` の `sections <slug>`、`--show-sections` の `WARNING:` の `sections <page_ref>`、`--page-ref` の無い `search-content` を止めるエラーの `--page-ref <page_ref>`。どれも `--source` などを持たない断片で、読み手が足すオプションは、`-- "<query>"` で終わる断片 (0.47.3 からの全ページを探す `Tip:` の `search-content -- "<query>"` も) や、エラーが止めた `-- <query>` で終わるコマンドの後ろでは `--` の後ろに入り、位置引数になって終了コード 2 になった
- **変更**: `sections --source x … -- <page_ref>` (ページを `llms.txt` と突き合わせられないときは `-- <slug>`) の形にした。3 つの経路 (`llms.txt` の項目にページが付く / 付かない / ページから一覧する) のすべて。ほかの `Next:` 行は既にこの形か、埋めた値が `-` で始まらない形だった。案内の中のコマンドは、`Next:` 行と同じ組み立ての完全なコマンドにして行の最後に置いた: script 名、サブコマンド、`Next:` 行と同じ `--source` とコーパスのオプション (同じ出力に `Next:` 行があればそれと同じ)、`--` の後ろにプレースホルダ (`parse-llms-txt.py search-content --source zed --page-ref=<page_ref> -- "<query>"`・`parse-llms-txt.py search-content --source firebase -- "<query>"`・`parse-llms-txt.py sections --source claude-code -- <slug>`・`parse-llms-txt.py sections --source zed -- <page_ref>`)。読み手はプレースホルダを置き換えるだけで、足すものは無い。`--page-ref` の無い `search-content` を止めるエラーは、止めたクエリを埋めたコマンドを出す (置き換えるのはページだけ。改行など表示できない文字を含むクエリは、行が割れないように `"<query>"` のまま)。`--page-ref` の値は `=` でつなぐ (`--page-ref -beta` は argparse が値の無いオプションと読む)。コマンドは引用符で囲まない (中のパスやクエリの shell の引用が `'` を含みうる)。組み立ては `Next:` 行と同じ関数 (`_common.hint_command`) で、配線の静的検査 (`test_hint_wiring.py`) はその呼び出しにも `corpus_hint_args` を求める
- 移行の比較の `normalize` は、この行を旧い並びに読み替えて比べる (AGENTS.md の除外に追記)
- 3 つの SKILL.md の `Next:` 行の読み方の隣に、`Tip:` / `Note:` / `WARNING:` / `Error:` の行の末尾に出るコマンドも `Next:` 行と同じ形で、プレースホルダだけを埋めて実行する (オプションを後ろに足さない)、を 1 行足した
- テスト: 各経路の行を出力のまま取り、一覧の各 ref と `-` で始まる語 (`-step` / `--x` / `-1` / `--help` など)・エスケープ・機能語・記号に差し替えて実行する往復 (キャッシュ・`--file` + `--index-file`・ページから順位付けする profile・PixAI の実ファイルからの切り出し・ページごとに取得する source の `-beta`)。手元のキャッシュの 22 source でも、44 行を出力のまま取り、一覧の ref に差し替えて開くこと、`-step` / `--x` に差し替えた 88 行が終了コード 2 にならないこと (旧はすべて 2) を確かめた。案内の中のコマンドも、行から書かれたまま取り出し、プレースホルダだけを一覧の ref・`-` で始まる語・クエリに置き換えて実行する往復を足した (テストの側で script 名やオプションを足さない。ページごとに取得する source の `-beta`、Zed と Firebase の実ファイルからの切り出し、`llms-full.txt` が未取得の claude-code の `-beta`)。オプションが同じ出力の `Next:` 行と同じで、既定でない `--cache-dir`・`--max-age`・`--index-file`・`--sources-file` を運ぶこと、script 名が `Next:` 行と同じく実行したファイルの名前であること、止めたクエリ (`'` と空白を含むもの、`-` で始まるもの) をエラーのコマンドが運ぶこと、改行を含むクエリでは `"<query>"` のまま 1 行に収まることも固定した。手元のキャッシュの Zed / Firebase / claude-code / claude-platform の 9 か所でも、書かれたまま置き換えて実行し、一覧の ref の 103 回のうち 99 回が名前どおりのページを開き (残りの 4 回は別言語の `llms.txt` を指す項目で、0.54.0 でも開けない)、全ページを探す `Tip:` の 2 回が 23 ページすべてを探し、`-` で始まる語の 45 回は 1 回も終了コード 2 にならないことを確かめた。0.54.0 の断片は、後ろにオプションを足すと一覧の ref と語の 105 回のうち 44 回が、サブコマンドの直後に差し込んでも `-` で始まる語の 45 回のうち 28 回が終了コード 2 だった

## [0.54.0] - 2026-11-17

### 修正: 見出しの末尾に書かれた id が節の名前に入り、表示と食い違う

- **症状**: 見出しの id を本文に書くサイト (Zed の `## Overview {#overview}`、Agent Plugins の `## Why Agent Plugins? [#why-agent-plugins]`、Zod の `## Stringbools \[#stringbool]`、Vitest の H1 の `{#vitest-5}`) で、`sections`・`Section:`・`Next:` が `Overview {#overview}/Checkpoints {#checkpoints}` のように id ごと節を名づけていた。ページに表示されない文字で、id を外した `Overview/Checkpoints` は `content` で見つからず、`Overview` は子の節と曖昧になって止まっていた。切り詰めの案内が勧める検索語・索引の見出し (`search-index --show-sections`)・見出しから取ったページのタイトルにも id が入っていた
- **変更**: 見出しの末尾の id (`{#id}` / `{#id .class key=value}` / `{.class}` / `{: #id}` と fumadocs の `[#id]` / `\[#id]`) を、節の名前・heading_path・索引の見出し・見出しから取ったページのタイトルから外す。外すのは、括弧の中が `#id` / `.class` / `key=value` だけで、見出しの最後にあり、前に空白と文字があるときだけ。テンプレートや MDX の括弧 (`{mediaId}` / `{#each items}` / `{props.name}` / `{{#each}}`) と frontmatter の `title:` はそのまま
- **前の書き方でも開ける**: `content` は id 付きの書き方 (`Overview {#overview}/Checkpoints {#checkpoints}` / `Checkpoints {#checkpoints}`) と id そのもの (`checkpoints` / `#checkpoints`) でも同じ節を開き、`# heading_path:` には外した名前を出す。照合は書かれたままの見出しを先にするので、前の版で開いた節がそのまま開く (Zed の設定のページの `Default Width` は、先にある `### Default Width {#agent-panel-default-width}` ではなく前と同じ id の無い `### Default Width` を開く)。部分一致は外した名前で探し、何にも当たらないときだけ書かれたままの見出しで探す (外した名前で 2 つの節に当たる部分文字列は、前の版で開いたものでも候補の一覧を出して止まる。Zed の設定のページの `Panel/Default Width` など)。title の `<page_ref>` も id 付きのタイトルで当たる。外すと同じ名前になる見出し (`## Setup {#a}` / `## Setup {#b}`) は重複の注記が付き、2 つ目も id か id 付きの書き方で開ける
- **書かれたままの名前で出す見出し**: 外した名前で `content` が別の節を開いてしまう見出しは、`sections` の一覧・heading_path・`Section:` 行・`Next:` 行・候補でも書かれたままの名前で出す。照合は書かれたままの見出しを先にするので、`## Default Width {#panel-default-width}` の後に `## Other` の下の id の無い `### Default Width` があるページでは `Default Width` が 2 つ目を開き、1 つ目は `Default Width {#panel-default-width}` と出る (`## Setup {#a}` の後の id の無い `## Setup` も同じで、1 つ目は `Setup {#a}`)。名前から id を外すことの例外で、id を書く同梱 presets の実測では該当 0 件。部分一致はこの見出しも外した名前で探す
- **同じ名前になる節の 2 つ目以降へ届く**: `search` / `search-content` の `Next:` 行と `content` の subsection hints は、その節を開く名前を使う。パス → `#<id>` → 書かれたままのパスの順で、その節を開く最初のもの (`## Setup {#b}` は `content 0 '#b'`、その下の id の無い `### Child` は `Setup {#b}/Child`。`#` を含む名前は引用符で囲む)。1 つ目の節と、どれでも開けない節 (id の無い本物の重複) の行は今までどおりパスと重複の注記。`content` で 2 つ目を開いたとき (`#b` / `Setup {#b}`) の前後の subsection hints と、`--max-chars` で切ったときに子の節があるかの判断も、1 つ目の節ではなく開いた節のものにした
- **anchor**: `anchor_style` のある profile では、id を書いた見出しの節の anchor をその id にした (` [https://zed.dev/docs/ai/agent-panel#token-usage]`。見出しの文字から作ると `#token-usage-and-compaction` になり、ページの id と合わない)。id の無い見出しは今までどおり
- **変えないもの**: 本文 (`content` の出力と、`search` / `search-content` が探す文字) は書かれたまま (`### Checkpoints {#checkpoints}`)。キャッシュのある 23 source のうち id の無い 19 source は、ページ・節・索引の見出しの差が 0
- **PixAI**: `heading_line_pattern` を `^\s*(\S.*? \[#[^\]\s]+\])\s*$` にして `[#id]` ごと H2 にした。節の名前は前と同じで (id は上の規則で外れる)、本文の見出し行が `## 見出し [#id]` になり、節を id でも開ける。英語のページで、明示の id は 66 中 66 がページの id と合うが、id の無い API リファレンスの見出しから作る anchor は 76 中 0 なので、`anchor_style` は付けないまま
- **検索の順位**: 索引と見出しの一致から id の語が消える。id の語だけのクエリが見出しで上がらなくなった例が Zed に 1 件 (`editor ai` と `Edit Predictions {#editor-ai}`。`content` に id を渡せば開く)。PixAI では本文の見出し行に残る `[#id]` で語が揃い、期待のページが先頭に来るクエリが 145 件増えた
- 実測 (データの差、前の版で開けた引数が同じ節を開くこと、部分一致の段の比較、順位、PixAI の anchor) は `docs/generic-llms-txt-source.md` の「2026-11-17 実測 (0.54.0)」。README に「見出しに書かれた id」の節を足し、`anchor_style` の説明 (ページ側で指定した id は再現しない) を直した

## [0.53.0] - 2026-11-17

### 追加: PixAI API のドキュメントを読む (preset `pixai`)

- `pixai` の preset を足した (`platform.pixai.art/llms-full.txt`、`split: h1` + `index_url`)。`researching-library-docs` が読む
- ファイルは英・日・韓の 3 言語の同じ 39 ページを 1 ファイルに並べている (117 ページ)。言語で絞る仕組みは足さず、3 言語のまま読む (日本語・韓国語の語でも引ける)。コードブロックの中の H1 の形のコメント (`# 1. Get an upload URL` など、言語ごとに 3 行) はページにしない
- ページの URL はファイルに無く、`llms.txt` とタイトルで突き合わせる。付くのは英語の 39 ページのうち 37 (題が 3 言語で同じ `Webhook` と、`llms.txt` に無い旧 v1 の `Create a generation task` には付かない)。日・韓のページには付かない
- 文章のページの見出しは `#` の無い 1 行 `見出し [#id]` (Steps の中ではインデントされる) で、`heading_line_pattern` で H2 として読む。実ファイルの 198 行がすべて見出しで、コードブロックの中の行を拾わないことを確かめた。`[#id]` は本文に残らない。`anchor_style` は付けない (見出しの文字から作る anchor が明示の id と一致するのは 198 行中 122)。`rank_from: index` も採らない (本文にだけある語のページが候補に入らず、`Webhook` は本文との対応づけを失う)
- skill の Step 0 の表・description と、SessionStart の案内に PixAI を足した。description の枠に入れるため、Triggers から description と重なる `"AI SDK"` を外した。「source ごとの注意」に、同じページの日・韓の写しが上位に並ぶこと (英語のページが先に並ぶ。別のページは `--top-n` で広げる)、`URL:` 行を持つのは英語のページだけであること、見出しがすべて H2 になることを書いた
- 実測 (分割数・URL の付き方・見出しの 2 つの形・3 言語の並び) は `docs/generic-llms-txt-source.md` の「2026-11-17 実測」

### 変更: README の設計判断が作者の手元の rule を前提にしていた記述を直す

- 「軽い質問でも WebFetch に流れる」への対応策の 2 つ目が、plugin に同梱されない作者の手元の rule (ホームの下の rule ファイル) を指していた。利用者が自分の指示ファイル (`CLAUDE.md` や `.claude/rules/`) に「仕様確認では自身の知識より先に該当の skill を呼ぶ」と書く設定として書き直し、plugin はこの指示を同梱しないと明記した。挙げていた skill の名前も 0.52.0 の 3 skill (`researching-claude-docs` / `researching-cloudflare-docs` / `researching-library-docs`) に合わせた。設計判断 (fork + Sonnet を維持する) は変えていない
- README・SKILL.md・docs が書くホームの下のパスを、どの環境にもあるもの (plugin の展開先・キャッシュ・`sources.json`) に限ることをテストで固定した (`scripts/tests/test_skill_layout.py`)
- 0.52.0 の削除の案内をテストが「最新の節」で探していたので、0.52.0 の節で探すようにした

## [0.52.0] - 2026-11-03

### 変更: skill を 4 本から 3 本に再編

- **構成**: `researching-claude-docs` / `researching-cloudflare-docs` (新規) / `researching-library-docs`。script は 0.46.0 から `parse-llms-txt.py` 1 本で、`--source` の名前は変えていない
- **削除 (移行先あり)**: `researching-ai-sdk` と `researching-firebase` を削除し、`researching-library-docs` に畳んだ。呼び直しは `/llms-docs:researching-library-docs ai-sdk <質問>` / `/llms-docs:researching-library-docs firebase <質問>`。skill の一覧の枠を使うので stub は残さない。旧名を指す rule や CLAUDE.md は新しい名前に書き換える (README の「Renamed / removed skills」)
- **Cloudflare を分離**: 製品別の source (`cloudflare-*`) は `researching-cloudflare-docs` が読む。`researching-library-docs` の description の枠を AI SDK / Firebase と 0.51.0 で足したサイト (Gemini CLI / Kilo Code / OpenAI Agents SDK / Continue / Zed / Amp) に回すため。利用者が `sources.json` に足した profile も、表に無ければ `sources` の一覧で確かめて読む
- **起動の語**: `researching-library-docs` の description + when_to_use を上限に収めるため、Firebase の `A/B Testing` / `Performance Monitoring` / `Test Lab` / `Dynamic Links` / `Vertex AI in Firebase` / `*.indexes.json` / `database.rules.json` / `apphosting.yaml` / `remoteconfig.template.json`、AI SDK の `AI SDK tool()` / `tool calling in AI SDK` / `embed()`、`Agent Client Protocol` などと、`bunfig.toml` / `render.yaml` / `.firebaserc` を外した。`MCP` は Triggers から description の `MCP (Model Context Protocol)` に移した。これらのドキュメントも読めるので、自動で起動しないときは skill を明示して呼ぶ
- **`paths`**: `researching-firebase` の `paths` は引き継がない。`researching-library-docs` は Firebase 以外も読むので、公式の「`paths` にマッチするときだけ自動で読み込む」に当たらないようにした。`firebase.json` / `*.rules` は when_to_use の語にした
- **本文**: Firebase のページごとの取得 (`search-content` の `--page-ref`、DevSite の anchor) と AI SDK の `page_ref` (タイトルの部分一致が先に効く slug の注意) は `researching-library-docs` の「source ごとの注意」に移した。AI SDK のファイル構造のメモは `references/ai-sdk-llms-txt-structure.md` に移した。ページごとに取得する source (Firebase / Zed / Amp) の `search` に全文検索の補い (`[body-only]`) が無いことを書き、`search-content` のコマンド表に `--context` / `--max-snippet-chars` を足した
- SessionStart の案内を 3 本の構成に直した
- 全 preset がどれか 1 つの skill の表と一覧の語に載っていることをテストで固定した (`scripts/tests/test_skill_layout.py`)

## [0.51.1] - 2026-11-03

### 修正: schema 付きの agent から Skill で呼ぶと本文が返らない

- **症状**: schema 付きで起動された agent (Workflow の `agent(prompt, {schema})`) が `researching-claude-docs` を Skill ツールで呼ぶと、結果が `Skill execution completed` だけになる。2026-11-03 に Claude Code 2.1.316 の Workflow 1 体で 1 回再現した。fork 側の transcript では、本文が呼び出し元の schema のフィールド (`raw_result`) として `StructuredOutput` の引数に入っていた。fork が呼び出し元のツールと schema を引き継いでいるためで、原因の本体は harness 側
- **変更**: 4 つの SKILL.md の冒頭に「`StructuredOutput` を呼ばず、本文を最終メッセージとして返す」を書いた。この指示で本文が返るようになるかは未確認
- **回避の手順**: Skill の結果に本文が無いときは呼び直さず、同梱のスクリプトを Bash で直接実行する。4 つの SKILL.md と README の「既知の制約: `StructuredOutput` を持つ呼び出し元」に、再現の手順と結果とあわせて書いた

## [0.51.0] - 2026-11-03

### 追加: Zed / Amp を読む (`llms-full.txt` が無く、ページごとに取得するサイト)

- `zed` / `amp` の preset を足した (`body: fetch`)。`llms.txt` の項目がページで、本文は必要なページだけを 1 ページずつ取得する
- `respect_robots` (`body: fetch` 専用): `robots.txt` が拒否する `llms.txt`・ページ・転送先を要求しない。Amp は未知のパスを拒否対象の `/auth/` へ転送するので、転送の前に止める。読み方は RFC 9309 の最長一致で、`urllib.robotparser` (先勝ち) は `Allow: /` で始まる両サイトで使えない。先頭の BOM は読み飛ばし、`%7E` と `~` のようなエンコードの違いでは拒否が抜けない。`%2F` のような予約文字の escape は `Allow` では復号しない (`Allow: /a%2Fb` が `Disallow: /a/b` を打ち消さない)。自分宛てのグループは空でも `*` より優先する。読めないときも取得しないが、文面は拒否と分ける
- `search_content_needs_page_ref` (`body: fetch` 専用): `--page-ref` の無い `search-content` を、ページを取得せずに終了コード 2 で止める。0 件のときの案内も全ページの走査を勧めない
- `body: fetch` で `drop_lines` と `heading_line_pattern` を使えるようにした (Zed の定型の 1 行、Amp の `<h2 id="…">` の行)
- `robots.txt` が拒否する Kiro と、全件の取得が前提の Cursor は対応しない。`sitemap.xml` はどのサイトにもタイトルが無く、索引に採用しない (実測は `docs/generic-llms-txt-source.md`)

### 追加: Gemini CLI / Kilo Code / OpenAI Agents SDK (TypeScript) / Continue の preset

- `page_url: "h1-link"`: H1 全体が 1 つの `[タイトル](<url>)` のとき、リンクの文字をタイトル、リンク先を URL にする (Gemini CLI、97 ページ)
- `url_prefix`: 相対のページ URL の前にそのままつなぐ (Kilo Code の `/docs`、212 ページ)。`split: line` で、タイトルが Markdoc などの式のままの見出しは、ページ冒頭の frontmatter の `title:` から読む
- A2A は新しい区切り方と URL の規則が要り、この形は 1 サイトだけなので見送った
- `researching-library-docs` の description は上限に近いので変えていない。新しいサイトは Step 0 の表と `sources` で選び、SessionStart の案内に名前を足した (Gemini CLI / Kilo Code / OpenAI Agents SDK (TS) / Continue / Zed / Amp)

### 変更: `ai-sdk` の索引が H3 も読む

- `### maxOutputTokens` のように API 名を H3 にだけ書くページが、その名前の `search` で上位 5 件に入らなかった。手元のキャッシュで、H3 にだけ書かれた API 名 71 語のうち持ち主が上位 5 件に入る語が 44 語から 63 語に増え、その 71 語で持ち主を失った語は 0 語 (この数字は API 名に限る)。`search-index --show-sections` の一覧にも H3 が出る
- `h3_only_keeps_full_search` (profile キー、既定 `false`、同梱 presets では `ai-sdk` だけ): H3 だけで候補に入ったページに本文のヒットがあっても、全文検索の補いを止めない。補いで増えた行はヒットのある候補の下、ヒット 0 の行の上に置くので 1 位は変わらない。`citations` で `Anthropic` / `OpenAI` / `xAI Grok` が通知なく消えていた
- 残る悪化: H3 の +1 で上がったページが候補の上位 5 件の枠を取る。手元のキャッシュの 1,282 クエリのうち 189 で本文のヒットがあるページが一覧から消え (286 ページ、すべてこの押し出し)、11 で H2 までの索引の 1 位を失う。多くは同点の順の入れ替わりで、タイトルや H3 の持ち主が上がるものを含む。内訳は `docs/generic-llms-txt-source.md` の「悪化の型」
- `search` の H3 の規則で、本文のヒットが 0 の候補を基準にしない。全キーワードが description に当たるだけのページの下に、本文のヒットがあるページを下げていた。`index_heading_level` が 3 の他の preset も順位が変わるが、ヒット 0 のページが下に移るだけ (実測は `docs/generic-llms-txt-source.md`)

### 修正: 200 で返った HTML を本文として読まない

- 取得した本文が HTML の文書なら、取得の失敗として扱いキャッシュしない (soft 404)。古いキャッシュがあれば WARNING を出してそれを使う

## [0.50.0] - 2026-11-03

### 追加: タイトルの部分一致が、同じ slug で終わる別ページを隠したとき stderr で知らせる

- **症状**: `ai-sdk` は `page_ref_forms` で `title` を `slug` より先に試すので、`sections acp` は「ACP (Agent Client Protocol)」に
  一意に一致し、URL が `/acp` で終わる別ページ (`providers/ai-sdk-harnesses/acp`) に届かなかった。しかも黙って片方を開く
- **変更**: タイトルの一意な一致でページが決まり、かつ参照 (slug) で URL が終わる別のページがあるとき、stderr に 1 行の
  `Note:` を出す。開いたページと、別のページ、そのページを開くコマンド (`sections` / `content` / `search-content --page-ref` の
  どれでも、今の呼び出しをそのページで打ち直したもの) を載せる。開くページと終了コード (0) は変えていない。`slug` を
  持たない profile、完全 URL の参照、別ページが無いときは何も出さない
- 手元の `ai-sdk` のキャッシュ (541 ページ) の全ページを自分の URL の末尾で引き直し、Note が出たのは `acp` だけだった
  (このキャッシュでは「ACP (Agent Client Protocol)」自身の URL も `/acp` で終わるので、slug だけなら曖昧エラーになる形)

### 修正: nextjs preset が `url:` の無い frontmatter の形のブロックでページを切りうる

- 0.48.1 で `claude-platform` に入れたのと同じ修正を `nextjs` preset にも入れた (`frontmatter_key: "url"`)。`title:` はあるが
  `url:` の無いブロック (コードブロックの外の YAML の例) が新しいページにならず、前のページの本文に残る
- 手元のキャッシュ (473 ページ) で変更前後の全ページの (タイトル・URL・本文の hash) は同一、URL の無いページは 0 件
- テスト: そのようなブロックを挟んだ 2 ページが 2 ページのまま分かれること

### 修正: README の前提条件が script 名を `parse-*.py` と複数形で書いていた

- 0.48.0 で旧 script を削除しており、実在するのは `parse-llms-txt.py` の 1 本だけ。記述を直した (動作の変更なし)

## [0.49.0] - 2026-11-03

### 変更: 長すぎる節では一致する行の前後だけを示し、`Next:` は本文の検索に導く

- **症状**: 環境変数の表 (`Variables`) やコマンドの表 (`All commands`) のように 1 つの節が巨大なページでは、語が見出しに無い
  クエリでもヒット数でその節が先頭に来て、スニペットは節の先頭のヒット (見出しや導入文) を示し、最初の `Next:` は
  `content` で節を読むコマンドだった。`content` は 24000 文字で切れるので、探している行まで届かないことが多かった
- **変更**: 節自身の本文が `content` の既定の上限 (24000 文字) を超える節で、
  - スニペットは語が多く揃う行を優先して、それぞれの前後だけを示す (ヒットの間の行を出さない)
  - 節の見出し (ページタイトルと祖先を含む) が全語を含まないときは、`Next:` を `search-content --page-ref N --context 3
    --max-snippet-chars 2000 -- '<同じ語>'` にする。1 ページに長い節が 2 つあっても 1 行。見出しが全語を含むとき (`all commands`)
    は、その節がクエリの対象なので `content` のまま
  - `search-content --page-ref` では、この節の一致する行を最大 15 行示す (同じ 3 行を繰り返さない)。その出力の `Next:` は
    自分自身を繰り返さず、`content` を出す
- ページと節の順位は変えていない。24000 文字以下の節の出力も変わらない

### 追加: ページの分割が怪しいときに stderr へ警告する

- 分割の規則は変えず、検出だけ足した (コードブロックの中の frontmatter の見本をページにしない設計は保つ)。次のとき stderr に
  WARNING を出す: `split: frontmatter` のファイルがコードブロックの中で終わる / 必須のキーを持つ frontmatter が先読みの上限
  (400 行) までに閉じない / `llms.txt` が手元にあって、ページ数がその異なる URL 数の半分を下回る
- 実例: Next.js の `llms-full.txt` の一過性の不具合 (閉じ記号と次の行が改行なしで連結) で 474 ページ中 9 ページしか分かれず、
  何も警告が出なかった。同じ形のファイルをテストで固定した
- `llms.txt` を普段読まないコマンドが比べるために取得することはない (`--index-file` か、取得し直さず使えるキャッシュだけを読む)

### 修正: skill の `allowed-tools` が `Bash` を単独で付与している理由を書く

- `researching-*` の 4 skill の `SKILL.md` に理由を書いた (打つコマンドの語・見出し・ページ番号が質問ごとに変わり、完全一致では
  列挙できない)。付与そのものは変えていない

### テスト: 曖昧な slug のエラーに出る候補のコマンドが打てることを固定

- `llms.txt` に 1 回だけ出るクエリ無しの項目の URL にページが複数あるとき、未キャッシュの一覧の slug は開けず、エラーが候補を
  打てるコマンドつきで列挙する。挙動は変えず (slug を曖昧に扱うのは旧 parser と同じ)、`sections` / `content` /
  `search-content --page-ref` で各候補の行をそのまま実行してそのページに届くことを固定した

## [0.48.1] - 2026-11-01

### 修正: claude-platform で `url:` の無い frontmatter の形のブロックがページの区切りになる

- **症状**: `claude-platform` preset は、frontmatter の区切りに必須のキー `frontmatter_key` を指定しておらず、
  既定の `title` で区切っていた。そのため本文中に置かれた、`title:` はあるが `url:` の無い frontmatter の形の
  ブロック (コードブロックの外に置かれた YAML の例など) も新しいページとして切り出され、そこから後ろの本文が
  前のページから外れた。旧 script (`parse-claude-docs.py`。0.48.0 で削除) は `url:` を持つブロックだけを区切りに
  していた (0.48.0 の「既知の差」に載せたもの)
- **修正**: `claude-platform` preset に `frontmatter_key: "url"` を足した。`url:` の無いブロックは前のページの
  本文に残る。claude-platform のページはすべて frontmatter に `url:` を持つ
- 手元のキャッシュで同梱 presets の全ページを変更前の版と比べ (タイトル・URL・本文の hash)、差は 0 件だった
  (claude-platform は 826 ページのまま。現在の上流のファイルにはこの形のブロックが無い)。`claude-platform` と
  `claude` で固定の 15 クエリを `search` / `search-index` / `search-content` に流した出力 (90 回) も変更前と同じ
- テスト: `url:` の無い frontmatter の形のブロックを挟んだ 3 ブロックが 2 ページに区切られ、ブロックが前のページの
  本文に残ること

## [0.48.0] - 2026-11-01

### 変更: 旧 script 名 (`parse-claude-docs.py` / `parse-ai-sdk.py` / `parse-firebase.py`) を削除 / Claude Code の changelog の検索 hit に版が付く

- **削除**: 0.46.0 から 1 リリースだけ残していた旧 script 名の shim (`scripts/parse-claude-docs.py` /
  `parse-ai-sdk.py` / `parse-firebase.py` と `scripts/_shim.py`) と、移行の比較の基準にしていた旧実装
  (`scripts/tests/legacy/`) を削除した。旧コマンドは `parse-llms-txt.py` に `--source` を付けて打ち直す
  (`--source code` / `platform` / `both` は `claude-code` / `claude-platform` / `claude`、`--source` の無かった
  コマンドは `claude-code` / `ai-sdk` / `firebase`、`--index-limit` は `--top-n`)。キャッシュのファイル名は
  変わらないので、既存のキャッシュはそのまま読まれる
- 旧 script と汎用 loader の既知の差 (0.46.0 に列挙したもの) に加え、stderr の文面の差 4 件は旧実装の削除で
  比べる相手が無くなったので、直さずに残す (終了コードは同じ): Claude docs の join rate が 50% 未満のときの
  `Error` の後半の案内、`assert_parsed` の名前 (`claude-docs full-text` → `claude-code`、`firebase index` →
  `Firebase index`)、`--file` が無いときの文面の後半、空の `page_ref` の文面
- 既知の差 (直さずに残す。内部バックログで扱う): `claude-platform` preset では、`url:` が無く `title:` だけを
  持つ frontmatter の形のブロックもページの区切りになる。旧実装は区切らなかった (旧テスト
  `test_frontmatter_without_url_is_not_a_boundary` は削除した)。手元のキャッシュの 826 ページに `url:` の無い
  ページは 0 件
- **症状**: `researching-claude-docs` で Claude Code の changelog
  (`https://code.claude.com/docs/en/changelog`) を検索すると、hit がすべて見出しの無い節 `(top)` に属し、
  その記述がどの版で入った・直ったかが分からなかった。`llms-full.txt` 上の changelog は版を `## 2.1.310` の
  ような見出しではなく、太字だけの行 (`**2.1.310**`、次の行に日付) で区切っている (手元のキャッシュで 430 版。
  ほかの同梱 presets にこの形の行は無い)
- **修正**: profile キー `heading_line_pattern` を足した。正規表現 (グループをちょうど 1 つ) に、コードブロックの
  外で行全体が一致する本文の行を、グループを題にした H2 として読む。`claude-code` preset に
  `^\*\*(\d+\.\d+\.\d+)\*\*\s*$` を入れた。changelog の hit は `Section: 2.1.133` のように版を名指し、
  `sections` は版を並べ、`Next: … content 5 2.1.133` でその版だけを読める。`content` の本文では、その行が
  `## 2.1.133` と出る。`Section:` 行には、ほかの見出しと同じ規則で anchor が付く
  (`[…/changelog#2-1-133]`。公開中のページは版ごとに `id="2-1-133"` の形の anchor を持つ)。
  手元のキャッシュで同梱 presets の全ページを変更前の版と比べ、変わったのは changelog の 1 ページ
  (430 行) だけだった
- changelog では、複数語の検索の全語一致が「ページ全体」ではなく「版ごと」になる。語が別々の版に散って
  いる記述は `[partial match]` に回る (手元のキャッシュの `search-content` で `hooks PreToolUse` の changelog の
  hit は 254 → 100)
- テスト: 旧 script の専用テスト (`test_parse_claude_docs.py` 61 件 / `test_parse_ai_sdk.py` 63 件 /
  `test_parse_firebase.py` 20 件) と shim のテスト (`test_legacy_shims.py`) を削除した。汎用 loader 側に
  同じ観点のテストが無かったものは、同梱 preset で走るテストとして移した (`test_claude_docs_preset.py` /
  `test_ai_sdk_preset.py`。fence 内の H1・閉じない fence・`title` の無い frontmatter・本文の水平線と H1 が
  ページの区切りにならないこと、frontmatter の値の読み方、`"` を含むタイトルの page_ref、0 件の `Tip:`、
  `--file` が無いときの文面、argparse の終了コード、`--max-chars 0`、`--max-age` が `Next:` に残ること)。
  旧実装を走らせていた共通のテスト (案内・切り詰め・順位・リンク注釈・全語一致) は、同じ fixture を
  同梱 preset (`--source claude-code` / `ai-sdk` / `firebase`) で走らせるように書き換えた。旧 script の
  `--source both` を単一 source のコマンドに付けたときの案内は移していない (汎用 loader は `claude` の別名を
  拒んで members を名指す。`test_members.py` にある)
- テスト: 移行の比較 (`test_migration_parity.py`) は、記録済みの golden (旧 script の出力) と汎用 loader を
  比べる部分を残した。旧 script が Claude docs の fixture をどう区切ったか (タイトル・URL・本文の hash・節) と
  claude-platform の全ページの `sections` 出力は、削除の前に `fixtures/parity/golden/legacy-claude-pages.json`
  に記録し、区切りの比較はそれと比べる。旧 script と汎用 loader を並べて走らせていた検査 (golden の自己照合・
  キャッシュの相互読み・手元の全キャッシュで回す既定 off のゲート) は削除した。このゲートは
  claude-platform の長い frontmatter を旧 script が区切れず、実キャッシュで常に失敗していた
- テスト: `heading_line_pattern` の行の書き換え (行全体の一致・改行・fence の中・空のグループ)、値の検査、
  `body: fetch` で拒むこと、実データから切り出した changelog で hit が版を名指し、`Next:` 行を出力のまま
  実行するとその版に届く往復 (キャッシュと `--file` + `--index-file`)、作った見出しにも本物の見出しにも
  anchor が付き、`search` (index で順位を付ける経路) と `search-content` で同じ版に同じ anchor が付くこと、
  `strip_trailing_headings` の後に適用されること
- テスト: 移行の比較の fixture を作るスクリプトの docstring が、削除した再生成の手順を案内していたのを直した
  (fixture は golden と組で凍結し、書き換えない)

## [0.47.3] - 2026-11-01

### 修正: claude-platform の 81 ページが区切られない / プレースホルダの `Next:` 行が `-` で始まる語で落ちる / 同じ URL の別ページを黙って開く

- **症状 1**: `claude-platform` で、Structured outputs・Strict tool use・Streaming・Prompt caching など
  81 ページ (826 ページ中) が `sections` / `content` で `No page found for slug` になり、`search` でも
  `skip: no full-text` で飛ばされた。上流の `llms-full.txt` には本文がある。これらのページの frontmatter は
  `featureMetadata` (対応モデルの一覧) を持ち、閉じる `---` まで最大 43 行あったが、frontmatter を探すのは
  開く `---` から 30 行以内だったため、ページの区切りとみなさず、本文が前のページに混ざっていた
- **修正 1**: 閉じる `---` を探す範囲を 400 行にした。間の行がすべて YAML の形であることは引き続き求めるので、
  水平線の後に地の文が続く箇所は従来どおり区切りではない。手元のキャッシュでは claude-platform が
  745 → 826 ページ (llms.txt の全 826 項目が本文に対応づく) になり、ほかの同梱 presets のページは変わらない。
  claude-platform のページ番号は、増えたページの分だけずれる
- **症状 2**: プレースホルダを出す `Next:` 行 (`search "<query>"`、`content <N> "<heading_path>"`、
  `content <N> "<heading_path from above>"`、`content <page_ref> "<heading_path>"`、切り詰めの
  `narrow with …`) は、案内どおり `-x` や `--bg` のような `-` で始まる語に差し替えると、argparse が
  オプションと読んで実行できなかった
- **修正 2**: これらの行は常にオプションを先に、プレースホルダを `--` の後ろに置く
  (`search --source x -- "<query>"`、`content --source x -- 3 "<heading_path>"`)。`search-index` の 0 件の
  Tip が勧める `search-content` も `search-content -- "<query>"` にした
- **症状 3**: 同じ URL (クエリ込み) が中身の違う複数のページに付くサイトで (learn.chatgpt.com の
  `developer-commands.md?surface=cli` は "Command line options" と "Slash commands in Codex CLI" の 2 ページ、
  vercel.com にも 5 組)、URL の `page_ref` と、`anchor_style` が出す anchor の URL は先頭のページを開き、
  後ろのページの anchor から別のページに着いた (手元のキャッシュで codex 2 件・vercel 5 件)
- **修正 3**: URL の `page_ref` は、クエリまで同じページ (またはクエリの無いページ) が複数あるとき、本文が
  同じ写しなら従来どおり先頭を開き、本文が違えば候補を列挙して終了する (候補ごとに開くコマンドを出す)。
  `index_join: url` の対応づけと `link_annotations` も、本文の違うページが同じ URL に並ぶときは
  どのページにも対応づけない。クエリの無い参照が、クエリ付きのページしか無い URL を指すときに先頭を開くのは
  従来どおり
- 旧 3 script の golden 出力は、共有の部品が出す `content` のプレースホルダ行が新しい並びになった分を
  更新した。旧 script が自前で出す `search "<query>"` の行は並びだけが違うので、移行の比較の `normalize` が
  旧い並びに読み替えて比べる (AGENTS.md の除外に追記)
- テスト: 長い frontmatter の実データからの切り出しと、探す範囲の境界。プレースホルダの各行を出力のまま
  取り、`-` で始まる見出し・語 (`-x` / `--limit` / `---` / `-` / `--help`、エスケープ `\_`、機能語だけ、
  記号だけ) に差し替えて実行し、名前どおりの節に着く往復 (キャッシュ・`--file` + `--index-file`・
  ページから順位付けする profile)。同じ URL の別ページは候補の列挙、写しは先頭、対応づけと注釈は無し。
  codex の形で、検索が出す anchor をそのまま渡すと 2 ページが列挙され、それぞれのコマンドが自分のページを
  開く往復

## [0.47.2] - 2026-10-22

### 修正: llms.txt に 2 回載るページが検索結果に 2 行出る / `--file` だけの 0 件時に実行できない `search-index` の行を出す

- **症状 1**: `rank_from: "index"` の source (claude-code など) で、llms.txt が同じページを 2 回載せていると
  (別の見出しの下に再掲、`.md` の有無だけ違う URL など)、`search` と `search-index` が同じページを 2 行出し、
  `--top-n` / `--limit` の枠を 1 つ使い潰した (旧 `parse-claude-docs.py` から引き継いだ挙動)
- **修正 1**: 順位付けの後、上位の行と同じページを指す行を落としてから件数で切る。`search` はページ番号、
  `search-index` は表示する ref (キャッシュ前は URL の slug) で同じページかを見る。空いた枠には次のページが入る。
  タイトルが同じだけの別ページは 2 行のまま。full-text の無い項目は従来どおり 1 項目ずつ skip する
- **症状 2**: `rank_from: "index"` の source で `--file` を渡し `--index-file` を渡さずに `search-content` が
  0 件になると、`Next: ... search-index ...` の行を出したが、その行は llms.txt が無いため exit 1 で失敗した
  (汎用 loader への移行時の退行。旧 script はこの組み合わせで行を出していなかった)
- **修正 2**: `--file` があり `--index-file` が無く `rank_from: "index"` のときは、0 件時の説明に
  `search-index` の行と案内を出さない (旧挙動)。`--index-file` を併せて渡したとき・キャッシュのとき・
  `rank_from: "pages"` の source では従来どおり出す
- README の `rank_from` の項に、`llms.txt` に 2 回載るページは上位の 1 行だけを出すことを書いた
- `--file` だけの 0 件時の `search-content` の Tip も、実行できない `search-index` を勧めず `--index-file` が要ると書く
- テスト: 重複したページの `search` / `search-index` (キャッシュあり・なし・`--file` + `--index-file`)、
  full-text の無い項目、0 件時の `Next:` 行の往復 (source 2 種 × corpus の渡し方 × `search-content` /
  `search` × `-` 始まり・機能語・記号だけを含む query)。クエリと URL の組み合わせ表のテストに
  「1 ページ 1 行」の不変条件を足した。`search-content` の Tip の分岐を固定するテストを 1 件足した。実コーパスの比較ゲートの `search --source both` は、llms.txt に 2 回載るページに当たらない query に変えた。件数 1162 -> 1168

## [0.47.1] - 2026-10-22

### 修正: 複数 source の検索で補充する節の取り違え / 0 件時の `Next:` 行が `-` で始まる語で実行できない

- **症状 1**: 複数 source をまとめて検索する `search --source <members を持つ別名>` (旧 `parse-claude-docs.py search
  --source both`) で、空き枠を最上位ページの次の節で補充するとき、ページ番号が source ごとに重なるため、別
  source の同じ番号のページを最上位ページと取り違えた。別 source のページの節が補充に入る、同じ見出しの節が
  別 source の選択に隠される、のどちらかが起きた (出る `Next:` 行は実行できるので壊れはしない)
- **修正 1**: `hit_candidates` が最上位ページを「ページ番号 + そのページの `--source`」で判定し、重複する見出しの
  抑止も同じ組で見る
- **症状 2**: 0 件時の説明 (`render_zero_hits`) が出す `Next:` 行 (`search-index` / 語を減らした再検索 / 別
  source での再検索) は、query が `-` で始まると `--` を挟まず、argparse がオプションと読んで実行できなかった
- **修正 2**: query が `-` で始まるときは、オプションを先に、query を `--` の後ろに置く。それ以外の query の行は
  変えない。往復テスト (`test_awkward_queries_do_not_crash_or_fetch_beyond_the_candidates`) が除いていた
  この行の除外を外した
- **対象外**: query の差し込みを案内するプレースホルダの行 (`Next: ... search "<query>"` と
  `content ... "<heading_path>"`) は、そのまま書いて出力が変わらない形のまま (旧 script の出力との比較と
  golden の更新が要るため別件)
- テスト: `hit_candidates` の別 source の 3 件、0 件時の `Next:` 行の `--` の位置 (3 種の行、`-` あり / なし)、
  members の 0 件時の往復 (`-` / `--` 始まりの query) を追加。件数 1156 -> 1162

### Added

- README に marketplace からの導入手順 (`/plugin install llms-docs@mao-worktools`) の節を足した。挙動の変更なし
- plugin の icon (`assets/icon.png`) を足した。`claude plugin validate` の plugin directory checks が出す `ICON_MISSING` を解消する

## [0.47.0] - 2026-10-16

### 変更: 汎用ローダーの索引が H3 の見出しも読む (`index_heading_level`)

- **症状**: API を H3 で並べるページが、関数名で `search` / `search-index` に出なかった。Vitest で
  `search "vi.mock hoisted"` を打つと移行ガイドの節 1 件だけが返り、`vi.mock` / `vi.hoisted` の正典である
  `Vi` のページ (`## Mock Modules` / `### vi.mock`) が出なかった (`search-content` では 1 位)。
  `search-index "vi.mock"` は 0 件だった
- **原因**: 索引 (`search-index` / `search` のランキング) が読む見出しを H1 / H2 に限っていた
- **修正**: profile キー `index_heading_level` (`2` か `3`、既定 `3`) を足し、既定で H1〜H3 を読む
  (コードブロックの中は従来どおり読まない)。利用者の `sources.json` の profile も、キーを書かなければ `3` に
  なる。Claude docs (`claude-code` / `claude-platform`。別名 `claude` はこの 2 つを読む) / AI SDK / Firebase の
  preset は `2` にして、専用 script と同じ出力を保つ
  - H3 はキーワード 1 語ごとに +1 するが、全キーワード一致の加点 (+10) には数えない。CLI のページが選択肢の
    グループを H3 で並べる (`### Project Files & Lockfiles` / `### Installation Control`) と、加点まで取って
    タイトルがその語そのものの `Lockfile` のページを上位から押し出したため
  - `search` の並び: H3 だけで候補に入ったページ (タイトル・description・tags・H1 / H2 のどれにも当たらない
    ページ) は、タイトル・description・tags・H1 / H2 で全キーワードが当たった候補より上に置かない (その最後の
    候補の直後に移す。`[body-only]` の行は動かさない)。Vitest の CLI のページは設定の選択肢をすべて H3 で並べ、
    本文のヒットも多いので、そのままでは `search testTimeout` で設定のページ `testTimeout` が 2 位に下がった。
    一部のキーワードだけが当たった候補の上には残る (`vi.mock hoisted` では、H2 が `hoisted` だけを名指す移行
    ガイドより `Vi` が上)。Changelog / Release notes のページは全キーワードが当たってもこの基準にしない
    (`search_rank_key` が末尾に置く並びを保つ。基準にすると、H3 だけの通常のページが changelog の下へ移った)。
    `--include-changelog-priority` を付けたときは通常のページと同じく基準にする
  - 続け書きの照合 (`statusline` が `Status line` に当たる) は、H3 がキーワードを書いたとおりに含んでいても
    タイトル・description・H1 / H2 に対して行う。H3 に当たった時点で照合を飛ばすと、Cloudflare Agents の
    `codemode` で `Code Mode` のページが、`ChatAgent` で `Chat agent` のページが結果から消える
  - `--show-sections` の一覧も H3 まで出る。同梱 presets の汎用ローダーの source で、見出しの行数は全体で約
    1.7 倍 (source ごとに 1.2〜2.5 倍)。1 ページで増えが大きい例は Vercel の
    `Framework environment variables` 3 → 243 行、Vitest の `Command Line Interface` 4 → 170 行
- **全文検索での補完が走らなくなるケース**: H3 で候補になったページが全キーワードを 1 節に揃えると、全文検索の
  補完 (`[body-only]` の行) が走らなくなり、結果の件数が減る (`vi.useFakeTimers` で 5 件 → `Vi` の 1 件)
- **実データでの変化**: 実行前に期待するページを決めた 30 クエリと、各ページのタイトル・H2・H3・本文の語から
  作った 1965 クエリ (Next.js / Vitest / Bun) で、修正前後の `search` を比べた
  - 30 クエリ: 改善 6 件 (`vi.spyOn` 4 → 1 位、`vi.mock hoisted` 圏外 → 1 位、`configResolved` /
    `transformIndexHtml` 2 → 1 位、Bun の `Lockfile` / `SQLite` 2 → 1 位)、退行 1 件、不変 23 件
  - 1965 クエリ: 正典が 1 位 1379 → 1391 件、上位 5 件 1884 → 1914 件 (改善 62 件・悪化 21 件)
  - 退行 (受け入れた代償): Durable Objects の `DO alarms` で `Alarms` が 1 → 2 位。`DO` がタイトルに当たらない
    ので `Alarms` は全キーワード一致の候補ではなく、H3 (`### Use alarms for per-entity scheduled tasks`) で
    候補に入った `Rules of Durable Objects` が本文のヒットで上に来る。Next.js の
    `preferredRegion (deprecated) Vercel` (合成クエリ) で正典が 3 → 6 位 (上位 5 件の外) になる。H3 で候補の
    顔ぶれが変わり、全文検索の補完の行が上に並ぶため
- **テスト**: 実データから切り出した Vitest / Bun の形で、H3 の関数名で `Vi` が見つかり、出力された `Next:`
  の行をそのまま実行すると `vi.mock` の節が開くこと (`--file` とキャッシュの両方)、H3 が全キーワード一致の
  加点を取らないこと、H3 だけの候補が全キーワード一致の候補の下にだけ下がること (並びの決定表)、
  Changelog のページが下げ先の基準にならないこと (`--include-changelog-priority` の有無の両方)、H3 に語が
  含まれても続け書きの照合が残ること、
  `index_heading_level` の拒否する値 (`1` / `4` / 真偽値 / 文字列 / `3.0` / `null`)、Claude docs / AI SDK /
  Firebase の preset が H3 を読まないことを足した

## [0.46.0] - 2026-10-16

### 変更: `researching-claude-docs` / `researching-ai-sdk` / `researching-firebase` が汎用 loader を使う

専用 parser 3 本を汎用 loader (`parse-llms-txt.py`) に統合する段階の 1 つ。3 つの skill と README の
コマンドを `parse-llms-txt.py <command> … --source <name>` に書き換えた (`claude-code` / `claude-platform` /
両方をまとめた `search` の `claude` / `ai-sdk` / `firebase`)。`--source` は省略できない。

- 専用 script の名前 (`parse-claude-docs.py` / `parse-ai-sdk.py` / `parse-firebase.py`) は、既存のコマンドが
  動き続けるよう、引数を読み替えて `parse-llms-txt.py` を起動する shim になった (このリリースだけ残し、
  次のリリースで削除する)。`--source code` / `platform` / `both` は `claude-code` / `claude-platform` /
  `claude` に、`--source` が無ければ `claude-code` (ほかの 2 本は `ai-sdk` / `firebase`) に、`--index-limit` は
  `--top-n` になる。専用 script が受け付けていたオプションの省略形 (`--sour both` など) は正式名に直して渡す
  (汎用 loader ではオプションが多く、同じ省略形が曖昧になるため)。出力と終了コードは `parse-llms-txt.py`
  のもので、`Next:` 行と打ち切り行 (`... narrow with …`) のコマンドも `parse-llms-txt.py` を指す
- 専用 script の実装は `scripts/tests/legacy/` に移した。移行の比較の基準として、shim と一緒に削除する
- `ai-sdk`: ページ参照に完全 URL と URL の末尾 (slug) を足した (`page_ref_forms` を `int` / `title` / `url` /
  `slug` の順に)。`sections https://ai-sdk.dev/docs/…` や `content generating-text` が、そのページを開く。
  タイトルの部分一致が先に効くので、0.45.0 で開けた参照は同じページを開く (手元の全コーパスで、全ページの
  URL・`.md` 付きの URL・末尾 1 段・末尾 2 段を確かめた)。0.45.0 までは、URL や slug を渡すと exit 1 で、
  そのページを読むコマンドを stderr に出していた
- `ai-sdk`: `untitled_warn_ratio` を 0.1 にした。専用 script と同じく、タイトルの無いページが 1 割を超えると
  `fetch-index` / `search-index` / `search` で `WARNING: N/M documents (…%) have no title in …` を出す
  (0.45.0 の preset には無く、shim 経由では出なかった。閾値・比較 (超えたとき)・文面は専用 script と同じ)
- 汎用 loader: `sources.json` の誤り。`--source` が同梱 preset の名前で、利用者の `sources.json` がその名前
  (別名ならその `members`) を定義していないとき、ファイルが無い (明示したのに)・JSON として読めない・形が
  違う・ほかの profile が不正、のどれでも止めず、stderr に `WARNING:` を 1 行 (ファイルのパスと理由) 出して
  続ける (不正な profile だけを外す)。0.45.0 までは、Claude docs / AI SDK / Firebase の 3 skill は
  `sources.json` を読まなかったので、利用者が別のサイトのために書いた profile の誤りで、この 3 つが止まらない
  ようにした。`--source` が利用者だけの名前のとき、利用者が同梱 preset を定義し直していてその定義が誤って
  いるとき、`sources` (一覧) では、従来どおり `Error` で止まる。利用者のファイルが正しいときの stdout は
  変わらない
- 汎用 loader: ページ参照がどの形式にも当たらないとき、profile が `slug` に加えて `title` か
  `url_substring` を受け付けるなら、`No page found for slug: …` ではなく `No document found for: …` を出す
  (タイトルとして渡した参照を slug と呼ばないため)。`slug` だけの profile (Claude docs / Firebase) は変わらない

専用 script との既知の差 (出力の行。終了コードは同じ):

- 0 件のとき、`claude-code` の `search` / `search-content` は、もう一方の source (`--source claude-platform`) を
  案内する `Next:` 行を出さない (両方を探すのは `--source claude` の `search`)。`search` の 0 件で出ていた
  `(no matching pages in Claude Code)` の行も無い
- `--source claude` (旧 `--source both`) を `search` 以外に付けると、終了コード 2 で、選べる source を
  1 行で出す (専用 script は source ごとに実行できるコマンドを列挙していた)
- Firebase の `fetch-index --offset` が件数より大きいとき、件数の行は `(0 of N documents shown, …)` になる
  (専用 script は負の件数を出していた)
- Claude docs で `--file` に、もう一方の source のキャッシュのファイル名を渡しても止めない (専用 script は
  ファイル名から source を推定して止めていた)
- shim も `parse-llms-txt.py` と同じく利用者の `sources.json` を読む。同名の profile は preset を置き換え、
  そのときは stderr に `WARNING: --source <名前> reads sources.<名前> from <パス>, …` を 1 行出す。
  `sources.json` の誤りで止まるのは、その誤りを読むときだけ (下の「汎用 loader: `sources.json` の誤り」)

- テスト: shim の引数の読み替え (省略形・`=` 付き・`--` の後ろ・旧 script に無いサブコマンド)、読み替え表が
  専用 script の parser のオプションと一致し、汎用 loader のオプションでもあること、移行の比較の全ケースで
  shim を通した出力が preset の出力と一致すること、出力が勧めるコマンド (`Next:` 行・打ち切り行・候補の
  コマンド) がすべて `parse-llms-txt.py` を指し、shell の規則で分割してそのまま (プレースホルダは差し替えて)
  実行すると exit 0 になること、shim を実プロセスで起動したときの出力と終了コード。移行の比較では ai-sdk の
  slug の参照を、専用 script が案内したページを開く意図した差 (`GENERIC_INTENDED_DIFF`) に移し、手元の
  全コーパスで流すテストに ai-sdk の全ページの参照を足した
- テスト: ai-sdk の `page_ref_forms` の順序 (`int` / `title` / `url` / `slug`) を CI で走る suite でも固定した
  (あるページのタイトルの一部で、別のページの URL の末尾でもある語は、タイトルのページを開く)。`sources.json`
  の各状態 (無い・正しい・JSON でない・形が違う・ほかの profile が不正・同名で正しい・同名で不正) と
  `--source` (同梱 preset / 利用者だけの名前 / 別名とその `members`) の全組み合わせ。タイトルの無いページが
  多いとき、shim と専用 script が同じ警告を出すこと (閾値ちょうどでは出さないこと)。shim の省略形の
  読み替えに 2 ケース (値を取らない flag の後ろの省略形、3 文字の省略形)
- `AGENTS.md` のレビュー規則「既存 3 script の出力が変わる」を、移行の比較が除く行を除いた比較と、shim の
  読み替えの誤りに改めた

## [0.45.0] - 2026-10-16

### 追加: 同梱 presets に `claude-code` / `claude-platform` / `claude` / `ai-sdk` / `firebase` (専用 3 script と同じ出力・同じキャッシュ)

専用 parser 3 本を汎用 loader (`parse-llms-txt.py`) に統合する段階の 1 つ。0.36.0〜0.44.0 で足したキーを
使い、専用 script と同じ出力になる preset を同梱した。skill (`researching-claude-docs` /
`researching-ai-sdk` / `researching-firebase`) は、まだ専用 script を使う (切り替えは後の段階)。

- `claude-code` / `claude-platform`: `llms.txt` の項目でランキングし、本文は `llms-full.txt` から URL で
  対応づけて読む。`claude` は両方をまとめて `search` する別名 (`members`。旧 `--source both`)
- `ai-sdk`: `search` / `search-content` / `sections` / `content` にはページ URL を出し、`fetch-index` /
  `search-index` の一覧には出さない (旧 script と同じ)。ページ参照は番号とタイトルの部分一致だけ
  (旧 script と同じ。URL の末尾は参照にならない)
- `firebase`: `body: "fetch"` (`llms.txt` の各ページを必要なときに取得する)
- キャッシュは専用 script と同じファイル (`claude-code-llms-full.txt` / `claude-platform-llms.txt` /
  `ai-sdk-llms-full.txt` / `firebase-llms.txt` / `firebase-docs/` など) を、同じ URL から取得して読み書きする。
  どちらかが取得したキャッシュは、もう一方が取得せずに使う
- profile のキー `list_page_urls` (既定 `true`): `false` で、`fetch-index` / `search-index` のページの一覧に
  `URL:` 行を出さない (`search` / `search-content` / `sections` / `content` には出す)。`rank_from: "index"`
  とは一緒に書けない。書かなければ出力は変わらない
- README の「取得先のホスト」に `code.claude.com` / `platform.claude.com` / `ai-sdk.dev` /
  `firebase.google.com` を加えた

### 修正: 取得 URL が変わったキャッシュの書き込みが途中で失敗すると、別の URL の本文を返すことがあった

`.meta.json` に記録した URL と違う URL を取得したとき (`cache_name` を持つ preset の URL が変わったとき)、
本文を書いたあとで `.meta.json` の書き込みに失敗すると、新しい URL の本文が古い URL の `.meta.json` の
まま残り、次に古い URL を求めたときにその本文を返していた。今は古い本文を消し、新しい URL を記録した
`.meta.json` を先に書いてから本文を書く。どちらかに失敗したら取得の失敗として扱う (既存キャッシュは
使わない)。本文が無く `.meta.json` だけが残っているとき (本文の書き込みに失敗したあと) も `.meta.json` の
URL を見る (見ないと、続く取得で最後の `.meta.json` の書き込みに失敗したとき、別の URL の本文が残った)。
例外として、`.meta.json` の無い本文 (URL を記録する前の版が書いたもの、または唯一の `.meta.json` の
書き込みに失敗したもの) は、従来どおりどの URL にも一致するものとして扱う。URL が変わっていないときの挙動は変わらない。旧 3 script も同じ関数を使うので、同じく直る
(通常の出力は変わらない)。README と `researching-library-docs` の SKILL の「取得に失敗したら既存の
キャッシュを使う」に、この例外を書き足した。

- 移行の比較: ai-sdk の一覧 3 件と、URL の末尾を参照にしたときの失敗 1 件を一致に加えた。比較は同梱の
  preset そのもので行い、旧 script のキャッシュのファイル名のまま読む (コピーしない)
- テスト: 旧 script と preset のキャッシュのファイル名と取得 URL が一致すること、全ケースで取得の回数が
  旧 script と同じ (Claude docs と ai-sdk は 0 回) であること、どちらかが取得したキャッシュをもう一方が
  取得せずに読み同じ出力になること、URL が変わったときの書き込みの各段階の失敗のあとで、どちらの URL にも
  他方の本文を返さないこと (開始の状態 (本文の有無 × `.meta.json` 無し / 同じ URL / 別の URL) × 失敗する
  書き込みの直積で確かめ、`.meta.json` の無い本文の例外のセルも期待値として固定する)、書き込みの失敗が
  2 回続いたあとも別の URL の本文を返さないこと、`.meta.json` を本文より先に書くこと、
  `list_page_urls` の既定・`false`・拒否する値、Claude docs の 2 preset の `index_group_variants`、
  fixture のケースでは差が出ない preset のキー (`link_path_aliases` / `show_overflow` / `protect_tables` /
  Firebase の `label` / `min_heading_level` / `index_page_size`) が旧 script の挙動の値であること
- 手元の全コーパスで流すテスト (Firebase のページキャッシュを番号で開く) を、同梱 preset で旧 script の
  キャッシュを読む形に直した (移行の比較の helper の引数が変わって動かなくなっていた)

## [0.44.0] - 2026-10-15

### 追加: 汎用 loader の `body: "fetch"` (`llms-full.txt` の無いサイトをページごとに取得して読む。書かなければ出力は変わらない)

専用 parser 3 本を汎用 loader (`parse-llms-txt.py`) に統合する段階の 1 つ。`parse-firebase.py` の読み方
(`llms.txt` に全ページの `.md.txt` が並び、本文はページごとに取得する) を profile のキーで使えるようにした。
同梱 presets は変えていない (Firebase の preset は後の段階で足す)。

- `body: "fetch"`: `index_url` の `llms.txt` の項目がそのままページになる (ページ番号は `llms.txt` での
  並び順)。`rank_from: "index"` と `index_url`、`page_ref_forms` の `"slug"` と `"url"` (`rank_from: "index"`
  の条件) が要り、`url` と `llms-full.txt` の区切り方・読み方の
  キー (`split` / `page_url` / `index_join` / `link_annotations` / `drop_lines` など) は書けない。
  `--file` も使えない (手元の `llms.txt` は `--index-file` で渡す)
- 本文はコマンドが必要としたときだけ取得する: `fetch-index` / `search-index` はページを取得しない、
  `sections` / `content` は指定したページだけ、`search` は上位 `--top-n` 件の候補だけを
  `page_fetch_workers` (既定 8) 件ずつ並行に、1 件 `page_fetch_timeout` (既定 30) 秒で取得する。
  候補が 0 件なら何も取得せず、本文の全文検索への fallback はしない (全ページの取得になるため)。
  `llms.txt` に同じ URL の項目が 2 つあっても、そのページは 1 回だけ取得する
- 汎用 loader の `search --top-n` は 0 以上の整数だけを受け付ける (負の値は終了コード 2。以前は
  `--top-n -1` で最後の 1 件を除くほぼ全候補を取得していた)
- `search-content` は `--page-ref` のページ、無ければ全ページを `llms.txt` の順に 1 ページずつ取得し、
  ページごとに結果をすぐ出す (並行にすると、全ページの取得が済むまで何も出ない)。ページ数が
  `search_content_warn_pages` (既定 30) を超えると stderr に WARNING を出す。並べ替えないので
  `--include-changelog-priority` は効かず、その旨を stderr に出す。1 ページも取得できなかったとき
  (`--page-ref` のページの取得に失敗し cache も無いときなど) は、語が「この corpus に無い」とする
  0 件の案内を出さず、取得できなかった旨を stderr に出して終了コード 1 にする (`sections` / `content` と同じ)
- 取得できなかったページは stderr に `(skip: fetch failed …)` と出して飛ばし、
  `(N documents skipped — fetch failed, see stderr)` の行で数を出す。ほかのページの本文で代えない。
  次の実行では、まだ無いページだけを取得する
- ページの cache: ファイル名は `parse-firebase.py` と同じ規則 (`_common.page_cache_filename` に移した。
  旧 parser の出力とファイル名は変わらない) で、URL ごとに別のファイルになる。ディレクトリは同梱 presets
  専用のキー `page_cache_dir`、無ければ `<cache_name>-pages`、それも無ければ
  `generic-<source 名>-<index_url のハッシュ>-pages`。2 つの profile が同じディレクトリを使う設定はエラー
- `index_page_size` (すべての profile) と `fetch-index --offset` / `--limit`: 一覧の範囲を選ぶ。範囲が
  全件でないときは `(M of N documents shown, offset=K)` と、次の範囲を出す `  Next page: --offset … --limit …`
  (同じコマンドに足して使う) を出す。全件を出すときの出力は今までどおり
- 移行の比較 (旧 parser との一致) に `parse-firebase.py` の 12 件を加えた。手元のキャッシュでの比較
  (`LLMS_DOCS_PARITY_CORPUS=1`) には、実ページの 6 件と、索引の全項目を番号・URL・末尾で引き直して
  旧 parser と同じ項目に届き、ページの cache のファイル名も同じになることの確認を加えた
- テスト: `test_parse_firebase.py` の 20 件を汎用 loader で流す。取得の回数 (一覧系は 0 回、候補 0 件の
  `search` は 0 回、並行数が `page_fetch_workers` を超えない、`search-content` は前のページの結果を
  出してから次のページを取得する)、取得の失敗、キャッシュの状態 (索引とページがある / ページだけある /
  何も無い / `--index-file`) ごとに、出力された番号と `Next:` の行をそのまま実行すると名前どおりの
  ページが開くことを確かめる。`search-content` を pipe につないで起動し、2 ページ目の取得を止めた
  状態で 1 ページ目の結果が読めること (pipe はブロックバッファなので flush が要る)、`body: "fetch"` の
  profile に書けるキーのそれぞれが出力を変えること (`min_heading_level: 1` で H1 が節になる、
  `show_overflow` / `compact_pack` / `description` / `page_ref_forms` を含む)、README の形状表の
  `body: fetch` の行がそのまま検証を通り、必須とした各キーを抜くと拒否されること、`researching-library-docs`
  の SKILL のコマンド表のオプションが実在し、`fetch-index` の行が自分のオプションをすべて挙げることを確かめる
- 手元のキャッシュでの比較 (`LLMS_DOCS_PARITY_CORPUS=1`) は、キャッシュの場所を loader と同じ規則
  (`LLMS_DOCS_CACHE_DIR` / `XDG_CACHE_HOME` / `~/.cache/llms-docs`) で決める

## [0.43.0] - 2026-10-15

### 追加: 汎用 loader の `members` (複数の source をまとめて `search` する別名。書かなければ出力は変わらない)

専用 parser 3 本を汎用 loader (`parse-llms-txt.py`) に統合する段階の 1 つ。`parse-claude-docs.py` の
`search --source both` を、profile の別名で使えるようにした。`members` を持つ profile が無ければ今までどおり
(同梱 presets の出力は変わらない。`presets.json` は変えていない)。

- `{"members": ["cloudflare-workers", "cloudflare-d1"]}`: その profile はファイルを読まない別名になり、
  `search --source <別名>` が各 source を書いた順に検索する。結果は source ごとに
  `--- <label> (--source <source>) ---` の見出しの下に並び、各行の先頭に `[<source>]` が付く。
  ページ番号は source ごとなので、`Next:` の行はそのページの `--source` を持ち、そのまま実行すると
  その行のページが開く (0 件のときの案内も source ごと)。並び・本文のヒット・`Next:` に残す最上位の
  候補は旧 parser の `--source both` と同じ
- `search` 以外のコマンドは別名を受け付けず、終了コード 2 で選べる source を出す。`--file` /
  `--index-file` (1 つの source のファイル) とも一緒に使えない (同じく終了コード 2)
- どれか 1 つの source を読めない (キャッシュが無く取得にも失敗した、`llms.txt` との対応づけの割合が
  下限を下回った) ときは、残りの source だけを全部の結果のように出さず、何も出さずにその source の
  エラーで止まる。古いキャッシュは 1 つの source のときと同じく警告を出して使う
- `members` には 2 つ以上の別々の source 名を書く。書けるキーは `members` と `description` だけ。
  別名と自分自身は書けない。利用者の `sources.json` にも書ける (同梱 presets の source を `members` に
  書いてよい)
- 存在しない source を書いた別名 (plugin の更新で同梱 preset の名前が変わった・無くなった場合を含む) は、
  読み込みでは止めず、その別名を `--source` に指定したときだけ存在しない名前を出して止まる。利用者が
  何も編集していないのに、ほかの source のコマンドまで全部止まることはない
- `sources` の一覧では `<名前>  [user, members, search only]  a + b` と出す。存在しない source を書いた
  別名は `[user, members, broken: <存在しない名前>]` と出す
- テスト: `members` の検証と拒否、source の種類 (`llms.txt` でランキングする source どうし / ページで
  ランキングする source どうし / 混在) × キャッシュの状態 (すべてある / 無くて取得する / 片方だけある) の
  全組み合わせで、各見出しの下が `search --source <source>` 単独の結果と一致し、各行の番号と各 `Next:` の
  行がその行のページを開くことを確かめる。移行の比較 (旧 parser との一致) に `search --source both` の
  4 件を加えた (比較では、旧 parser と汎用 loader で名前が違う同じ source を同じものとして読む)

## [0.42.0] - 2026-10-15

### 追加: 汎用 loader の `link_annotations` / `link_path_aliases` と `content --no-link-annotations` (既定のままなら出力は変わらない)

専用 parser 3 本を汎用 loader (`parse-llms-txt.py`) に統合する段階の 1 つ。`parse-claude-docs.py` の
`content` が本文のリンクに付けていた ` → [doc_idx N]` を、profile のキーで使えるようにした。書かなければ
今までどおり何も付けない (同梱 presets の出力は変わらない。`presets.json` は変えていない)。

- `link_annotations: true`: `content` の本文で、この source の別のページを指す Markdown リンク
  (`(https://…)` と `(/…)`) の後ろに ` → [doc_idx N]` を付ける。書式は旧 parser と同じ。コードブロックの中、
  表の行、ページ自身へのリンク、どのページでもない URL には付けない。`(/…)` はページ自身のホストで読む
- リンクとページの対応づけは `index_join: "url"` の項目と同じ規則にした。`rank_from: "index"` の一覧に出る
  番号と注釈の番号が一致し、クエリだけ違うページ (`?surface=cli` / `?surface=api`) では、リンクのクエリと
  同じページを指す。どのページともクエリが合わないリンクには付けない。同じ URL のページが 2 つあるときは
  (中身は同じ) 旧 parser と同じく後ろのページを指し、その URL のどちらのページの上でも自ページへのリンクとして扱う
- `link_path_aliases`: `[["/docs/en/", "/en/"]]` のように、同じページを指す別のパスの接頭辞の組。
  `(/…)` のリンクがそのままでは当たらないとき、両方向に置き換えて探す
- `content --no-link-annotations`: 注釈をその回だけ止める
- 既知の制限: URL が `#…` だけ違うページどうしは区別せず、旧 parser と同じく後ろのページを指す
  (手元の全コーパスに該当する URL は無い)
- テスト: 旧 parser の注釈を先にテストで固定し (これまで 0 件)、同じテストを汎用 loader でも通した。
  リンクの書き方 × 置かれ方 (本文 / インラインコード / コードブロック / 表) × `--file` とキャッシュ ×
  ページ / 索引のランキングの全組み合わせで、付いた番号を `content` に渡すとリンク先のページが開くことを確かめる。
  移行の比較 (旧 parser との一致) に `content` の 4 件を加えた

## [0.41.0] - 2026-10-15

### 追加: 汎用 loader の `rank_from` / `index_join` / `index_group_variants` (どれも既定のままなら出力は変わらない)

専用 parser 3 本を汎用 loader (`parse-llms-txt.py`) に統合する段階の 1 つ (`llms.txt` の項目を主にする
検索エンジン。`parse-claude-docs.py` と同じ動き)。書かなければ今までどおり、`llms-full.txt` のページの
タイトル・説明・見出しでランキングする (同梱 presets の出力は変わらない。`presets.json` は変えていない)。

- `rank_from: "index"`: `fetch-index` / `search-index` / `search` が `index_url` の `llms.txt` の項目を一覧・
  ランキングする。表示するタイトル・説明・`URL:` も項目のもの。本文は `llms-full.txt` の、項目に対応づけた
  ページから読む。`search` はページの無い項目を stderr に `(skip: no full-text …)` と出して飛ばし、
  フッタは `(N documents from <label>)` になる
- **`fetch-index` / `search-index` は `llms-full.txt` を取得しない** (軽い一覧のはずのコマンドが数十 MB を
  取りに行かないため)。`--file`、またはキャッシュが `--max-age` 内で取得元が profile の `url` のときだけ
  `[ref]` にページ番号を出す。それ以外は索引全体で一意になる URL の末尾を出し、次に取得したときに番号が
  別のページを指すことがないようにする。`llms.txt` での並び順の番号は出さない。`--file` が 0 ページに
  分かれたときは、ほかのコマンドと同じく形式の変化として終了コード 2 で止める
- `index_join`: 項目とページの対応づけ方。`title` (既定。タイトルが両側で 1 つだけのとき。`page_url` の
  無い profile 用) / `url` (ページ自身の URL と、`.md`・クエリ・`#…`・末尾の `/` を無視して比べる。同じ URL の
  ページが複数あるときは、クエリまで一致するページを優先し、なければクエリの無いページ (`api?id=strings` のような
  1 ページ内の位置を指すクエリ)、それも無ければ項目にクエリが無いときだけ先頭のページ (`page_ref_forms` の `url` と
  同じ。`llms-full.txt` のキャッシュの有無で開くページが変わらないため)。どのページともクエリが
  合わない項目 (`?surface=web` で、ページは `cli` と `api` だけ) は対応づけない。別のクエリのページの本文を
  その項目のタイトルで出さないため)。`url` のときは `search` が
  対応づけの割合を見て、50% 未満なら終了コード 2、80% 未満なら WARNING を出す (`join_rate_guard` は
  一緒に書けない)
- `index_group_variants`: `fetch-index` で `X (Python)` / `X (Go)` のような項目の並びを 1 行にまとめ、
  `Variants:` の行を付ける
- `rank_from: "index"` は `page_ref_forms` に `slug` と `url` が要る (一覧に出る URL の末尾を `sections` /
  `content` に渡せるように。クエリを持つ項目と、`llms.txt` に 2 回出る URL は完全な URL (クエリ込み) で出す。
  URL の末尾はクエリを落とすため、一覧に 1 回しか出ない `x?surface=cli` でも、`llms-full.txt` に
  `x?surface=api` のページしか無ければ黙ってそのページに開いてしまう)。
  `page_url` を書いた profile では `index_join: "url"` が要る (`title` で対応づけると、未キャッシュ時に出す URL の末尾がページ自身の URL と
  合わず開けないため)。`--file` のときは `--index-file` も要る (`--file` は通信しないため)。`--file` のときは
  `llms-full.txt` の取得の案内を出さず、対応づけが 0 件ならその旨だけを出す
- `page_ref_forms` の `url` で同じ URL のページが複数あるときの選び方を `index_join: "url"` とそろえた:
  クエリまで一致するページ、なければクエリの無いページ、それも無ければ参照にクエリが無いときだけ先頭の
  ページ。参照のクエリがどのページとも合わないとき (`?surface=web` で、ページは `cli` と `api` だけ) は、
  別のクエリのページを開かずに `No page found for URL` で止める (一覧に出たその項目の URL を渡しても、
  別のページに黙って届かないため)。クエリの無い参照の解決は変わらない
- URL の末尾を出すときは、`-` で始まらないように 1 段上のパスまで含め (`-` で始まると `<slug>` の位置で
  オプションと読まれるため。専用 parser の一覧は変えていない)、`'` や `&` を含むときは shell 用に引用する
- キャッシュの鮮度の判定 (`--max-age` と、取得元の URL の照合) を `fetch_url` と共通の関数にした
- 移行の照合テスト: Claude Code / Claude Platform の仮 profile に 3 つのキーを入れ、`fetch-index` /
  `search-index` / `search` の fixture のケース 10 件が専用 parser の出力と一致するようになった (手元の
  全キャッシュでも一致)。専用 parser の対応するテスト (一覧の番号と URL の末尾 6 件、`search-index` 3 件、
  対応づけの割合 2 件) を汎用 loader 側に移した。照合では汎用 loader も Claude docs の fixture を専用 parser と
  同じくキャッシュから読む (`--file` では `fetch-index` の案内文が変わるため)

## [0.40.0] - 2026-10-15

### 追加: 汎用 loader の `anchor_style` と `show_overflow` (どちらも既定のままなら出力は変わらない)

専用 parser 3 本を汎用 loader (`parse-llms-txt.py`) に統合する段階の 1 つ (検索結果の付加情報)。
書かなければ `search` / `search-content` の出力は今までどおり (同梱 presets の出力は変わらない。
`presets.json` は変えていない)。

- `anchor_style`: `search` / `search-content` の各 `Section:` 行の末尾に ` [<ページ URL>#<anchor>]` を付ける。
  `github` (単語を `-` でつなぐ。`parse-claude-docs.py` と同じ) と `devsite` (`_` でつなぐ。
  `parse-firebase.py` と同じ) から選ぶ。anchor の作り方は専用 parser と共通の関数をそのまま使う。
  ページ URL は `URL:` 行の URL から `.md`・`page_url_strip_suffix`・`#…`・末尾の `/` を外したもの
  (`llms.txt` から付けた `….md` の URL や Firebase の `….md.txt` の URL に `#…` を付けても節には届かないため)。
  クエリは残す (`?surface=cli` と `?surface=ide` のようにクエリだけ違うページで、anchor の URL を `<page_ref>`
  に渡したときに別のページへ解かれないため)。
  URL が `http(s)://` で始まらないページと、最初の見出しより前の本文には付けない。`page_url` か
  `index_url` が要る
- `show_overflow`: `true` で、`--max-hits` を超えて表示しなかったヒットのある節を各ページの末尾に
  `Other sections with hits (not shown):` として並べる (`parse-claude-docs.py` と同じ)
- `page_url_strip_suffix` を `anchor_style` とも組み合わせられるようにした (これまでは `page_ref_forms` の
  `url` か `slug` が要った)
- `search-content` の並べ替え (changelog のページを後ろへ、全語一致 → 部分一致 → ヒット数 → ページ順) は
  汎用 loader が既に専用 parser と同じ規則で行っていたので、キーは足していない
  (`--include-changelog-priority` も既にある)
- 移行の照合テスト: Claude Code / Claude Platform の仮 profile に 2 つのキーを入れ、`search-content` の
  fixture のケースが専用 parser の出力と一致するようになった。手元の全キャッシュで回すゲートにも、実在する
  ページでの `search-content` のケース (Claude Code 2 件、Claude Platform 1 件) を足した
- 専用 parser の anchor のテスト (Claude Code 4 件、Firebase 4 件) を汎用 loader 側に移した

## [0.39.0] - 2026-10-15

### 追加: 汎用 loader の `page_ref_forms` と `page_url_strip_suffix` (どちらも既定のままなら出力は変わらない)

専用 parser 3 本を汎用 loader (`parse-llms-txt.py`) に統合する段階の 1 つ (URL・slug によるページ参照)。
書かなければ `<page_ref>` は今までどおり、番号 → タイトルの部分一致 → URL の部分一致の順に解く
(同梱 presets の出力は変わらない。`presets.json` は変えていない)。

- `page_ref_forms`: `<page_ref>` を解く形と試す順をリストで書く。`int` / `url` (完全な URL。`.md`・クエリ・
  `#…`・末尾の `/` を無視して完全一致。当たるページが複数あれば、クエリまで同じページ (`?surface=cli` と
  `?surface=api` のようにクエリだけ違うページを区別する)、無ければ先頭 (上流のファイルが同じ URL のページを
  2 回持つ場合) / `slug` (URL の末尾。`hooks`、`agent-sdk/hooks`。複数に当たるときは `/<lang>/<slug>` ちょうどの
  1 ページを選んで他を stderr で知らせ、選べなければ候補ごとに実行できる行を付けて終了する) / `title` /
  `url_substring`。URL の形 (`http(s)://`) の `<page_ref>` は、`url` を書いた profile では `url` で当たらなければ
  `No page found for URL: …` で終了し、後ろの形には進まない (1 文字欠けた URL が `title` / `url_substring` で
  それを含む長いページに届かないように。専用 parser と同じ)。`url` を書かない profile では従来どおり
  `title` / `url_substring` が URL の文字列を見る。どの形でも当たらないときの失敗文は、`slug` を書いた profile
  では `No page found for slug: …`、それ以外は従来の `No document found for: …`。`<page_ref>` が空のときの
  失敗文と、`sections` / `content` の `--help` の `page_ref` の説明は、profile の形を名指すようにした
  (既定の profile の失敗文は従来と同じ)。先頭は `int` に限る (一覧と `Next:` が出す `[N]` はページ番号で、ほかの形が先に
  番号を取ると別のページに届くため)。`url` / `slug` は `page_url` か `index_url` が要る。
  `parse-claude-docs.py` と `parse-firebase.py` のページ参照 (番号 → 完全 URL → slug) と同じ解き方
- `page_url_strip_suffix`: `.md.txt` のような接尾辞を、`url` / `slug` の照合でページの URL と `<page_ref>` の
  両方から外す (`overview.md.txt` のような slug も `overview` として解く)。`parse-firebase.py` が `.md.txt` を
  外して照合するのと同じ。ただし接尾辞の付いた URL のページは、slug の `/<lang>/<slug>` ちょうどの優先には
  数えない (外すと Firebase の `/docs/ml/…` を言語の段と読み、専用 parser が曖昧として止めていた参照が
  `ml/` のページに届くため)
- 手元のキャッシュで全ページを自分の URL・slug で引き直して専用 parser と照合した: Claude Code 230 ページ・
  Claude Platform 634 ページ・Firebase の索引 7,209 項目のうち 301 項目 (URL・末尾 1 段・末尾 2 段の各形) で、
  解決先と失敗の種類が専用 parser と一致した。AI SDK の 526 ページ (frontmatter の `url:`) は、自分の URL で
  自分に届いた
- 移行の照合テスト (手元の全キャッシュで回す、既定 off のゲート): Claude Code / Claude Platform の全ページを、
  自分の URL・`.md` 付きの URL・末尾 1 段・末尾 2 段で専用 parser と汎用 loader の両方に解かせ、解決先と
  失敗文の 1 行目が一致することを確かめるテストを足した (手元のキャッシュで 3,456 件、うち 2,987 件が解決)。
  また、両方が失敗して一致しただけのケースは、失敗を比べるために置いたケース以外ではゲートを落とすようにした。
  参照先が fixture にしか無いケースはゲートから外し、全キャッシュに実在する参照のケースを足した

## [0.38.0] - 2026-10-15

### 追加: 汎用 loader の `split: "auto"` と `join_rate_guard` (どれも既定 off)

専用 parser 3 本を汎用 loader (`parse-llms-txt.py`) に統合する段階の 1 つ (Claude docs の区切り方の
自動判別と、区切り方の誤りの検出)。どちらも書かなければ何もしないので、同梱 presets の出力は変わらない
(`presets.json` は変えていない)。

- `split: "auto"` + `split_candidates`: ファイルを候補ごとに区切り、URL を持つページが最も多い候補を
  使う (同数なら先に書いた候補)。`parse-claude-docs.py` が H1 + `Source:` 行と frontmatter + `url:` の
  両方で区切って多いほうを採るのと同じ規則。候補には区切り方に関わるキーだけを書き、ほかのキーは
  `split: "auto"` の横に書いて全候補に効かせる。どの候補にも `page_url` が要る。各コマンドは選ばれた
  候補のキーで動く。候補の数だけファイルを区切るので、大きなファイルでは遅くなる (同梱 presets は
  区切り方を固定で書く想定)
- `join_rate_guard`: `index_url` の `llms.txt` の項目のうち、ページ自身の URL と一致するものの割合を
  見て、50% 未満なら終了コード 2、80% 未満なら stderr に WARNING を出す (`parse-claude-docs.py` の
  `search` と同じ閾値)。タイトルの突き合わせで `llms.txt` から付けた URL は数えない (数えると必ず
  一致するため)。frontmatter 形式のファイルを `split: h1` で読むと URL を持つページが 0 になり、
  ここで止まる。`index_url` と `page_url` が要る。止まったときの案内は、区切り方 (`split` / `page_url`)
  を見直すよう促す文にした (`_common.check_join_rate` に案内文の引数を足した。専用 parser の文言は
  変わらない)
- `join_rate_guard` が見られないときは黙らずに stderr へ WARNING を出す (終了コードは 0 のまま):
  `llms.txt` の取得に失敗したとき (`the index could not be read; not checked`) と、`llms.txt` に
  絶対 URL のページ項目が 1 件も無いとき (相対リンクだけなど。`the index has no absolute page
  entries; not checked`)。マージ前レビューの指摘で、どちらもガードが効かないまま終了コード 0 で
  通っていた。汎用 loader 側の案内文の定数名を `_GUARD_ADVICE` に変えた (`_common` の同名定数と
  文言が違い、取り違えやすかったため)
- テスト: HTTP エラーを模したオブジェクトをテストの最後に閉じる。Python 3.14 では閉じ忘れが GC 時に
  `ResourceWarning` を出し、そのタイミングで stderr を完全一致で比べる別のテストが落ちることがあった

移植しなかったもの: `parse-claude-docs.py` の `URL:` 行からの URL の読み取りと、同じタイトルの短い
H1 ページを次のページに畳む処理。手元の Claude docs の全キャッシュで、どちらも 1 件も起きていない
(`URL:` 行 0 件、H1 で区切ったページ 230 件が畳まなくても一致)。

確認:

- `split: "auto"` の Claude docs 向けの候補で、`parse-claude-docs.py` と区切ったページのタイトル・URL・
  本文が一致する (parity の fixture と手元の全キャッシュ: claude-code 230 ページ、claude-platform
  634 ページ)。選ばれた候補 (code は H1、platform は frontmatter) もテストで固定した
- 同梱 presets 35 件の実コーパス (`index_url` を持つ presets は `llms.txt` も) と parity の fixture を、
  変更前の版と今回の版に 10 種のサブコマンドで流し、900 回とも stdout・stderr・終了コードが一致した
- `parse-claude-docs.py` と、ランダムに組み立てた Claude docs 形式のファイル (形ごとに 1,000 件) で
  区切りを比べた。差が出たのは、閉じないコードブロックの後の frontmatter、コードブロック内の
  frontmatter の例、`URL:` 行、同じタイトルの H1 の連続、末尾に `#` の付いた H1 のときだけで、
  どれも既知の違い。閉じないコードブロックの後の frontmatter を汎用 loader はページの区切りとして
  読まない (コードブロックの中とみなす)。この挙動はテストで固定し、変えるかは別に決める

## [0.37.0] - 2026-10-15

### 追加: 汎用 loader の profile に frontmatter の値とタグのキー 2 つ (どれも既定 off)

専用 parser 3 本を汎用 loader (`parse-llms-txt.py`) に統合する段階の 1 つ (AI SDK の frontmatter)。
キーはどれも既定では何もしないので、同梱 presets の出力は変わらない (`presets.json` は変えていない)。

- `frontmatter_yaml_values` (`split: frontmatter` のみ): frontmatter の値を YAML どおりに読む。
  引用符を 1 組だけ外し、二重引用符の中の `\"` / `\\` と一重引用符の中の `''` を戻す
  (AI SDK のタイトル `TypeScript error "Cannot find module …"` が、今までは `\"` を含んだまま末尾が
  欠けていた)。インデントされた次の行を値の続きとして読み (`- ` で始まる行も、値のあるキーと
  ブロックスカラーの下では値の続き)、`|` / `>` のブロックスカラー (`>-` などの指示子つきを含む) も
  読む。どれも空白でつないで 1 行にする。中身の無いブロックスカラーは空の値になる。値の無いキーの下の
  インデントされた `key:` 行は入れ子の mapping として読まない。ページの区切りはこのキーで変わらない。
  既定にしなかったのは、同梱 presets の手元のコーパスで値の変わるページがあったため
  (Vite の `description: >-` 2 ページ、Vercel の `\"` を含む description 2 ページ)
- `tags_key` (`split: frontmatter` のみ): タグとして読む frontmatter のキー。`- a` の行のリスト
  (インデントの有無を問わない)、`[a, b]`、`a, b` を読み、空の項目は捨てる。タグはランキングに加わり
  (`search-index` / `search`)、`fetch-index` / `search-index` / `search-content` / `search` の
  各項目に `    tags: a, b` の行 (URL の行の後)、`content` / `sections` のヘッダに `# doc_tags:` の行
  として出る。`search` が本文検索に切り替わったときの注記は `(no title/description/tags match …`
  になる。`parse-ai-sdk.py` の規則に合わせ、インデントの無い `- a` の行と空の `[]` も読む。
  続き行に書いたカンマ区切り (`tags:` の次の行の `a, b`) は `frontmatter_yaml_values` のときだけ読む

確認:

- 同梱 presets の全件を、変更前の版と今回の版に同じ入力 (frontmatter 形式の presets 20 件の実コーパス、
  parity の fixture、タグ・`\"`・ブロックスカラー・継続行を含む合成ファイル。10 種のサブコマンド) で流し、
  960 回とも stdout・stderr・終了コードが一致した。frontmatter 形式の presets 20 件の実コーパス
  (3,236 ページ) で、分割したページのタイトル・description・URL・本文が一致する
- parity harness の ai-sdk の profile に 2 キーを足し、`as-fetch-index-compact` / `as-search-content` /
  `as-content` / `as-search` が `parse-ai-sdk.py` の出力と一致するようになった (fixture と手元の全
  キャッシュの両方)。`as-fetch-index` / `as-search-index` / `as-search-index-tags` は汎用 loader が出す
  `URL:` の行だけが違う (`parse-ai-sdk.py` はこの 2 コマンドで URL を出さない)。この行を除けば一致する
  ことをテストで固定した。preset でこの行を出すかは preset を足すときに決める
- 継続行・ブロックスカラー・入れ子の mapping・引用符とエスケープ・block list / flow list /
  カンマ区切りのタグ・表示とランキングの単体テストを足した

## [0.36.0] - 2026-10-15

### 追加: 汎用 loader の profile に表示と構造のキー 7 つ (どれも既定 off)

専用 parser 3 本を汎用 loader (`parse-llms-txt.py`) に統合する段階の 1 つ。キーはどれも既定では
何もしないので、同梱 presets の出力は変わらない (`presets.json` は変えていない)。

- `strip_trailing_headings`: ページ末尾に本文の無いまま並ぶ見出し行を除く。frontmatter 形式の
  `llms-full.txt` には、ページ間にナビの見出し (`## Messages` など) が置かれ、前のページの末尾に
  空の節として残るものがある。`drop_lines` の後に適用する。規則は `parse-claude-docs.py` と同じで、
  コードブロックの状態は見ない
- `min_heading_level` (`1` / `2`): 節として数える最も浅い見出し。`sections` / `content` / 本文検索
  (`search` の全文検索への切り替えを含む) に効く。既定は今までどおり (`split: h1` は 2、ほかは 1)。
  本文のコードブロック外に `# …` 行があるサイトでは、1 のままだとそれが節になる
- `protect_tables` (既定 `true`): `false` で、`content` の節の切り出しを表の途中で止めることを許す
  (`parse-ai-sdk.py` の挙動)。手元の Claude docs / AI SDK の全キャッシュ (約 2 万 1 千節) では、
  `true` と `false` で切り出しが変わる節は 0 だった
- `compact_pack`: `fetch-index --compact` を 1 行 80 桁以内に数件ずつ詰めて出す (`parse-ai-sdk.py` の形)
- `untitled_warn_ratio` (`split: frontmatter` のみ): frontmatter に `title:` の無いページの割合が
  これを超えたら、`fetch-index` / `search-index` / `search` で stderr に WARNING を出す。
  本文の見出しで補ったタイトルも「無い」に数える
- `label`: 結果のヘッダに出す表示名
- `cache_name`: キャッシュのファイル名を `<cache_name>-llms-full.txt` / `<cache_name>-llms.txt` にする
  (統合後も専用 parser のキャッシュを使い続けるため)。**同梱 presets でだけ受け付け**、利用者の
  `sources.json` に書くとエラーにする。URL のハッシュを含まない名前なので、利用者が同じ名前の
  profile を別の URL で書いたときに、preset のキャッシュを読み書きしないようにするため
  (利用者の profile は今までどおり URL のハッシュ入りの名前を使う)。値は source 名と同じ規則
  (`^[a-z0-9][a-z0-9-]*$`) で検証し、presets の中での重複もエラーにする。ファイル名から URL が
  消える代わりに、キャッシュの `.meta.json` に取得 URL を記録し、記録した URL と取得しようとする URL が
  違えば `--max-age` に関係なく再取得する。このとき前の URL の ETag / Last-Modified は送らず、取得に
  失敗しても前の URL のキャッシュは返さない (別の corpus を返すことになるため、キャッシュが無いときと
  同じくエラーにする)。URL を記録していない `.meta.json` (この版より前に書かれたもの) は一致とみなす。
  `.meta.json` は全 script 共通の取得処理が書くので、専用 parser 3 本のキャッシュにも URL が記録されるが、
  出力は変わらない

確認:

- 同梱 presets の全件を、変更前の版と今回の版に同じ入力 (手元のキャッシュと parity の fixture、
  9 種のサブコマンド) で流し、378 回とも stdout・stderr・終了コードが一致した
- `parse-claude-docs.py` の claude-platform のページ (fixture と手元の全 634 ページ) で、
  `strip_trailing_headings` + `min_heading_level: 2` の profile のタイトル・URL・本文・節の一覧が
  一致する。fixture では全ページの `sections <番号>` の出力も一致する。どちらかのキーを外すと
  一致しなくなることもテストで固定した
- マージ前レビューの指摘で、全文検索への切り替えを実際には通っていなかったテスト、末尾の H1 見出しを
  除くこと、URL のハッシュから付くファイル名の値を固定していなかったテストを直した
- parity harness の `GENERIC_PARITY_EXPECTED` には足していない。slug と URL でページを指す
  `sections` のケースと `content` のケースは fixture では一致するが、手元の全キャッシュでは
  ページ参照の解決 (slug / URL の形) とリンクの注釈が違い、一致しないため (後の段階で扱う)

## [0.35.6] - 2026-10-10

### テスト追加: 専用 parser 3 本の出力を固定する parity harness (挙動の変更なし)

テストだけの変更。script・SKILL.md・README の挙動は変わらない (patch bump)。

- **目的**: `parse-claude-docs.py` / `parse-ai-sdk.py` / `parse-firebase.py` を汎用 loader
  (`parse-llms-txt.py`) に統合していく前に、3 本の出力を golden として記録し、以後の各段階で
  「出力が変わっていない」を機械的に確かめられるようにする
- **fixture** (`scripts/tests/fixtures/parity/`): 生成スクリプト `build_fixtures.py` が書く合成の
  キャッシュディレクトリ。ページの文は lorem 風の埋め草と架空の製品名で作り、upstream の文は入れない
  (URL のホストだけは、旧 script が固定で持っているため実在のものを使う)。再現しているのは upstream の
  形で、claude-code (H1 + `Source:`、最後のページは閉じないフェンス、全文に無い index 項目、ページ間の
  相対・絶対リンク、slug やタイトルが近いページ)、claude-platform (frontmatter、本文の前の前置き、
  ページ間のナビ見出し、本文のフェンス外の `# 見出し`、同じタイトルの 2 ページ、`(Beta)` の variant 群、
  index とページでタイトルが違う項目)、ai-sdk (`tags:` のブロックリスト、`\"` を含むタイトル)、
  firebase (index 32 行と 9 ページのページキャッシュ。キャッシュに無いページの取得はモックで失敗させる)。
  `content` で出すページには行頭が `Note:` / `Tip:` の本文行と `page` / `document` の語を入れた。
  再生成の手順はスクリプトの docstring に書いた
- **golden** (`fixtures/parity/golden/`): 3 本 × 全サブコマンド × 代表クエリ (0 件・ページが見つからない
  経路を含む) の 52 ケースの stdout と、stderr・終了コード・ネットワーク取得の回数。合成 fixture に
  旧 script を流して取った。旧 script を流し直してバイト単位で一致することをテストで確かめる
- **比較器** (`test_migration_parity.py` の `normalize` / `compare`): 統合で変わってよい部分だけを
  除いて比べる。
  - 1 行目が `… results for "q" (…)` の形なら末尾の括弧だけを除き、クエリは比べる。
    `… Document Index (…)` の形の 1 行目は行ごと除く。ヘッダ部の `(index:` / `(file:` / `(source:` /
    `Cache:` 行も除く
  - `Next:` 行は落とさず、script 名を `<script>` に置き換え、`--source platform` /
    `--source claude-platform` を `--source <platform>` にそろえ、既定の corpus を指す `--source`
    (`code` / `claude-code` / `ai-sdk`) とファイルを指すオプション (`--cache-dir` / `--file` /
    `--index-file` / `--sources-file` とその値) を除いてから比べる (別の source を指す `--source`・
    サブコマンド・ページ参照・見出し・ほかのオプションは比べる)
  - 末尾の件数行を除く
  - 行頭 (字下げ無し) の `Tip:` / `Note:` 行は除く (旧 script も汎用 loader もヒントは字下げせずに出す)。
    `content` の出力 (1 行目が `# doc_title:`) ではページ本文なので比べ、hit の文脈に引用された
    字下げ付きの行も比べる
  - 単位の語 (`page` / `document`) は独立した語のときだけ揃える (`--page-ref` のようなフラグ名・識別子・
    パスの中では揃えない)。`URL:` / `url:` の大小を揃える
  - stdout が空のケース (エラーの経路) では、正規化した stderr の 1 行目も比べる
- **比較器の負テスト**: 全 golden の全行を 1 行ずつ 5 種類の方法で変える (末尾に文字を足す・字下げする・
  英字の大小を入れ替える・最初の語間の空白を 1 つ増やす・前に空行を挟む)。比較器が見逃してよい行を、
  テスト側に直書きした形 (1 行目と `(index:` / `(file:` / `(source:` / `Cache:` / 行頭の `Tip:` /
  `Note:` / 件数行) に限ったうえで、見逃した行の数を変異の種類 × 形ごとに、検出した行の数を変異の
  種類ごとに固定した。除外の判定を比較器自身に任せると、除外を広げる誤りを検出できなかったため。
  「行末に足す」1 種類だけでは、比較の前に揃える方向の変更 (小文字化・前後の空白の除去・空行の除去・
  空白の圧縮) を見逃したため種類を増やした。単位の語やラベルを広げる・字下げした `Tip:` を除く形に
  戻す・`--source` を値ごと落とす形に戻すといった変異は、除外の外側を変える直書きのケースで捉える。
  除外を広げる・元に戻す変異がどれも assertion で落ちることを確かめた
- ヒントの文面の差 (ai-sdk が 0 件のときに出す `fetch-index --compact` の案内) は、ヒント行を除く
  ことで許容している。扱いは後続の統合の段階で決める
- 汎用 loader に仮の profile を与えて同じケースを流し、既に一致しているケースを固定する
  (統合の各段階で増やしていく)。比較器を厳しくしたのに伴い、次の 2 件を期待集合から外した
  (理由は `GENERIC_PARITY_EXPECTED` の隣にも書いた):
  - `cd-code-search-content-zero`: 旧 script は `Next:` 行を 2 行 (`search-index` と `search-content`)
    出すが、汎用 loader は 1 行
  - `cd-code-content-missing`: 旧 script のエラーは `No page found for slug: …`、汎用 loader は
    `No page found for: …`
- 手元の全キャッシュでの比較は環境変数 `LLMS_DOCS_PARITY_CORPUS=1` のときだけ走るローカル専用の
  gate にした (CI では skip)。小さな fixture での一致は、ページ数が少ないために偶然そうなる
  ことがある (十数ページでは一意な slug やタイトルの部分一致が、全コーパスでは曖昧になる) ため。
  合成 fixture には名前の近いページ・ページ間のリンク・ナビ見出しを入れ、fixture で一致するケースと
  全キャッシュで一致するケースが同じ 7 件になることを確かめた。期待集合のケースの引数
  (`ip-addresses` と見出し `Inbound IP addresses`、タイトル `useCompletion`、見出し `API Signature`) は
  全キャッシュでも解決するよう、fixture 側に同じ名前を置いた

## [0.35.5] - 2026-10-04

### 修正: URL の最後の段 (`prune-messages` など) を page_ref に渡すと、次の一手が出なかった

- **症状**: ページを読みたいエージェントは、URL の最後の段をそのまま page_ref に渡しがちで、
  `ai-sdk.dev` の `.../prune-messages` なら `content prune-messages` と打つ。タイトルに一致しないので
  `No document found for: prune-messages` の 1 行だけで終わり、次に何をすればよいかが出なかった
  (0.35.0 は URL の形の page_ref だけに次の一手を足していた)
- **修正**: タイトルの部分一致に失敗した page_ref が `a-z0-9-` だけの 1 語 (slug) のときだけ、
  最後の段がそれと等しい URL (`.md`・クエリ・末尾の `/` を除いて比べる) のページを探す。
  1 ページなら、そのページを読むコマンド (整数 index。見出し・`--max-chars` などのオプションは引き継ぐ) を出す。
  2 ページ以上なら全部を並べる。1 つも無ければ slug の語から作った `search` の行を出す
  (URL の形の失敗と同じ書き方)。終了コードは 1 のまま。タイトルの部分一致が先に効く順序は変えていない。
  slug の形でない失敗 (空白を含む語、大文字・`_`・`.` を含む語など) の出力は変えていない
- **実測**: 手元の AI SDK のキャッシュの全 526 ページを、URL の最後の段で 1 件ずつ引き直した。
  タイトルの部分一致で解決 115 (うち 1 件 `acp` は、同じ最後の段を持つ別ページのほうに解決する)、タイトルが曖昧 50 (従来どおり候補が並ぶ)、
  失敗して自分のページに届いた 305、最後の段が複数ページで共有され全件が並んだ 55 (全件に自分を含む)、
  届かなかった 0。slug の形でないもの 1 (`llama-3_1`。`_` を含む)

## [0.35.4] - 2026-10-04

### 修正: `-` で始まる見出しを読むコマンド行が、そのまま実行すると引数エラーになっていた

- **症状**: 見出しが見つからない / 見出しが曖昧なときに出る「この見出しを読むコマンド」
  (`Closest sections:` や `ambiguous heading` の候補行、`search` / `search-content` の `Next:` 行) は、見出しが `-` で始まると
  (`--help`、`-x`、`---`、`-` など) オプションと読まれ、出力された行を実行すると argparse に拒否された
- **修正**: 見出しが `-` で始まるときだけ、オプションを前に置き、位置引数 (ページ参照と見出し) を
  1 つの `--` の後ろにまとめる。それ以外の見出しは従来と 1 文字も変わらない
  (手元のキャッシュの全 `#` 行 (コードブロック内を含む) で旧版と新版の出力を比べ、`-` で始まる行だけが
  変わることを確認)。`search` / `search-content` の `Next:` 行も同じ形にした
- **制限**: Python 3.11 では、見出しがちょうど `--` のときは届かない (argparse が位置引数の `--` を
  捨てる。3.12 以降は届く)
- **対象外**: `content 3 "<heading_path>"` のような、読み手が値を差し替える雛形の行は変えていない。
  差し替える値は読み手が選ぶもので、雛形の形は条件で変えられない

## [0.35.3] - 2026-10-04

### 修正: `index_url` の突き合わせで、節アンカーの項目が同じタイトルのページの URL を消していた

- **症状**: Zod の `Codecs` / `Ecosystem` / `Versioning` に URL が付かなかった。`llms.txt` には
  `https://zod.dev/codecs` などのページ項目があるが、同じタイトルの節項目 (`https://zod.dev/codecs?id=codecs`、
  `https://zod.dev/?id=ecosystem` など) も候補に数えられ、タイトルが曖昧と見なされていた
- **修正**: 同じタイトルの候補のうち、`?` も `#` も含まない URL がちょうど 1 つあれば、それをページの URL にする。
  それ以外は従来どおり (候補が 1 つならその URL、2 つ以上なら付けない)
- **実測**: `index_url` を持つ 7 source の全ページで修正の前後を比べた。変わったのは Zod の上の 3 ページだけで
  (URL 付きは 18 中 13 から 16)、Hono / Render / Codex / OpenAI plugins / OpenAI API docs / Factory は 1 ページも変わらない

## [0.35.2] - 2026-10-04

### 修正: 閉じ損ねたコードブロックの後ろの H1 ページが、前のページに吸収されていた

- **症状**: H1 で分割する source で、ページが 1 つ丸ごと前のページの節になり、その内容に前のページの
  URL が付いていた。Zod では `# Release notes` (Zod 4 の新機能の説明) が `Migration guide` に、Render では
  `# Deploy a Prebuilt Docker Image` が `Docker on Render` に吸収されていた。節の抽出にも同じ状態を
  使うため、Render の `Deploying on Render` では `Managing deploys` 以下の節も本文扱いになっていた
- **原因**: 共有のコードブロックの追跡 (`FenceTracker`) が、(1) MDX コメント `{/* ... */}` の中で開いた
  ブロックを、閉じの記号が書き損じられている (Zod は記号 2 つ) と、コメントが終わっても開いたままにしていた。
  (2) 引用の中のフェンス (`>    ```) を `>` が付いたままフェンスと見なさず、引用の外に書かれた閉じを
  開きと取り違えていた
- **修正**: (1) MDX コメントの中で開いたブロックは、コメントが終わる行 (`*/}` を含み、その前に同じ行の
  `/*` が無い行) で閉じる。`function f() { /* noop */}` のように同じ行で開いて閉じるコメントはコードの
  一部なので閉じない。コメントの外で開いたブロックの中の `*/}` は、これまでどおり本文。
  (2) ブロックの外と、引用の行で開いたブロックの中では、行頭の `>` を外してからフェンスかどうかを判定する。引用なしで開いたブロックの中の
  `>` 行は本文のまま (引用のコードブロックを見せる Markdown の見本を閉じない)。引用の行で開いたブロックは、
  `>` の付かない空行 (引用の終わり) でも閉じる (CommonMark と同じ。閉じの無い引用の中のブロックが、
  後ろのページを隠さない)
- **実データでの変化**: 手元のキャッシュの全 source (presets 19 件、既存 3 script、Firebase の個別ページ)
  で修正前後のページの並びと節を比べ、変わったのは Zod (17 → 18 ページ) と Render (125 → 126 ページ) だけ。
  ページごとの内訳は `docs/generic-llms-txt-source.md` の「2026-10-04 追記 (0.35.2)」。presets 35 件のうち
  16 件は手元にキャッシュが無く、未計測
- **テスト**: 実データから切り出した Zod / Render の形で H1 ページが独立すること、コメントの外で開いた
  ブロックが `*/}` で閉じないこと、引用の中で開いて引用の外 / 中で閉じるブロック (入れ子の引用を含む)、
  引用なしで開いたブロックの中の `>` 行が何も閉じないこと、同じ行で開いて閉じるコメント (`/* ... */}`) が
  ブロックを閉じないこと、閉じの無い引用の中のブロックが引用の終わりで閉じることを足した

## [0.35.1] - 2026-10-04

### 修正: 失敗のあとに出す「別のページで同じ操作をやり直す」コマンドが、`-` で始まる語で実行できなかった

- **症状**: 曖昧な page_ref・見出しが見つからない・AI SDK の URL を page_ref にした失敗などの後に出る、
  別のページで同じ操作をやり直すコマンドは、`search-content` なら query を `--page-ref` の前に、
  `content` / `sections` なら page と heading_path をオプションの前に置いていた。query や heading_path が
  `-x` や `--limit` のように `-` で始まると、そのまま実行しても argparse がオプションとして読み、
  使い方のエラー (終了コード 2) になった
- **修正**: 位置引数をすべて `--` の後ろに置く形にした
  (`search-content --page-ref <番号> <オプション> -- '<query>'`、`content <オプション> -- <番号> '<heading_path>'`、
  `sections <オプション> -- <番号>`)。page と heading_path を 1 つの `--` の後ろにまとめるのは、
  Python 3.11 の argparse が「必須の位置引数をオプションより前に置くと、`--` の後ろの任意の位置引数を
  受け付けない」ため。`--max-chars` / `--limit` などの引き継ぎと `--cache-dir` / `--file` などの corpus オプションは
  `--` の前に残る。出る行の並びが変わるだけで、行が指すページ・引数・終了コードは同じ
- **テスト**: 出た行を加工せずに `shlex.split(comments=True)` で分割して実行する往復テストを、6 つの corpus 形
  (`--cache-dir` と `--file`) × `-x` / `--limit` / `\_` / `the` / `---` / `'` / `-` で足した。
  行の末尾の語を別の `-` 始まりの語に差し替えた行も実行する。文字列の形を固定していた既存の検査は、
  新しい並びに合わせた

## [0.35.0] - 2026-10-04

### 変更: AI SDK で表示された URL を page_ref に貼った失敗に次の一手を出す / 汎用 loader の URL 行を `URL:` にそろえる / 文書を実装に合わせる

- **AI SDK の page_ref に URL を貼ったとき**: 0.33.0 から各結果に URL が出るが、その URL を `content` /
  `sections` / `search-content --page-ref` の page_ref に渡すと `No document found` だけで、次の一手が無かった。
  URL を page_ref として解決しない仕様 (表示は引用元のため) は変えず、URL の形の page_ref が失敗したときに限り、
  その URL を `url:` に持つページを読むコマンド (整数 index で、元の `heading_path` / `--max-chars` / `--file` /
  `--cache-dir` を引き継ぐ) を続けて出す。コマンドは加工せずそのまま実行できる。URL は scheme の違い (`http://`・
  scheme なし)・大文字小文字 (ホストもパスも)・末尾の `/`・`.md`・`#fragment`・`?query` を無視して、完全一致で突き合わせる
  (`/docs/advanced` が `/docs/advanced/caching` に当たることはない)。持つページが無い URL には、URL の最後の段から
  作った `search '<語>'` を出す。URL の形でない page_ref の失敗は従来どおり。実 corpus (526 ページ) で、全ページを
  表示された URL で引き直し、出たコマンドを実行して 526 件とも元のページに届くことを確かめた
- **汎用 loader (`parse-llms-txt.py`) の URL 行**: `fetch-index` / `search-index` / `search` / `search-content` の
  ページ URL の行が小文字の `url:` で、`sections` の `URL:` や、ほかの 3 script・README と表記が違っていた。
  `URL:` にそろえた (行頭の字下げは変えていない)。出力を読む hook やスクリプトは無い
- **文書を実装に合わせた** (挙動の変更なし):
  - `[body-only]` の説明に、index の候補に本文ヒットが 1 件も無いとき `--top-n` 件まで足す経路と、足したページが
    末尾でなく並び順の中に入る (多くは 1 位になる) ことを書いた (claude-docs / ai-sdk / library の SKILL)
  - 0.34.0 の節の順位 (自分の見出しがあって初めて全語が揃う節を、見出しを受け継ぐだけの子孫より先に出す) を、
    README と、ai-sdk / firebase / claude-docs の SKILL の並び順の説明に足した
  - README の soft-AND の説明を、コーパス全体でなくページごとの話に直した
  - library SKILL の「URL の無い preset」を、`index_url` で突き合わせる 7 つと、URL が全く無い `agent-plugins` に直した
  - firebase SKILL の page_ref の「ai-sdk と統一 (3 形式)」を、claude-docs と統一に直した (ai-sdk は 2 形式)
  - claude-docs SKILL の規模を、実測の Claude Code 220 ページ / 8.7MB、Platform 634 ページ / 35.7MB (平均 約 56KB) に直した

## [0.34.0] - 2026-10-04

### 変更: 見出しが全キーワードを含む節を、その見出しを受け継ぐだけの子孫より上に出す / snippet で切った一致行に一致した語を残す

- **節の順位**: 0.32.0 の見出し一致は「ページタイトル + 節の見出し (祖先を含む)」に全キーワードが語として
  現れるかを見るため、節 X の見出しが全語を含むと X の子孫もすべて見出し一致になり、同じ段の中では
  ヒット行の数で順が決まって、ヒットの多い子孫が X 自身より上に来ていた
  (`search "explicit cache breakpoints" --source platform` の 1 本目が孫の節
  `Explicit cache breakpoints/Structuring your prompt/How automatic prefix checking works`、
  `search "Run hooks in the background"` の 1 本目がその節の子 `Run tests after file changes`)。
  見出し一致の中で、自分の見出しがあって初めて全語が揃う節 (タイトルと祖先の見出しだけでは揃わない節) を
  先に置き、その中と残りはこれまでどおりヒット行の数の順にする。タイトルだけで全語が揃うページは、
  どの節も自分の見出しを要しないので従来どおりヒット行の数の順。ページの順位 (見出し一致の有無) は変えていない。
  Claude Code docs / Platform docs / AI SDK / Cloudflare の 76 クエリ (1 語・API 名 1 語・大文字の OR / AND・
  見出しをそのまま打ったクエリを含む) で 0.33.0 と比べると、`Next:` の行が変わったのは 4 クエリ。
  期待する節を最後の見出しで照合すると 1 位は 30 本中 16 本から 19 本で、悪化はない。
  残る 1 件 (`search sandbox`) は、祖先の見出しから語を受け継ぐ節より、自分の見出しに語を持つ節が先に出るようになった変化
- **snippet の一致行**: 一致行だけで予算 (`--max-snippet-chars`) を超えるとき、0.33.0 は各一致行を
  一致行の数で割った幅で先頭から切っていたため、一致した語が行の後ろにある長い表の行
  (コマンド一覧の表の行など) では、`→` の行に語が見えなかった。一致した語がその幅に入らないときは、
  語の少し前から幅の分を切り出し、切った側に `…` を付ける (`→` の印は残す)。語が幅に入る行は従来どおり先頭から切る。
  Claude Code docs / Platform docs の 24 クエリ (全ページの全節、11135 節) で、`→` の行に一致した語が
  1 つも見えない節は 148 件から 0 件
- **切り詰めの案内の注記**: 仮置きの語を `'...'` で囲むだけだったため、アポストロフィを含む見出し
  (`Don't ask mode` など) では、注記の語と `Next:` の行の語が文字列として一致しなかった。
  クォートが要る語は、注記でも `Next:` の行と同じ shell の語 (`'don'"'"'t ask mode'`) で書く。
  ほかの語の注記は変えていない

## [0.33.0] - 2026-10-04

### 修正: 記号を含む見出しの anchor をページ内リンクに合わせる / snippet で一致行を残す / AI SDK の URL を出す / 子見出しの無い節の案内

実 corpus (Claude Code docs と Platform docs の `llms-full.txt`) で、検索結果の出力を使う側から見て行き止まりになる 3 点を直した。

- **見出しの anchor (`Section:` 行の `URL#anchor`)**: 見出しの記号 (`.` `(` `/` `--` など) を削るだけで
  ハイフンにしていなかったため、`loop.md` が `loopmd` になり、実際の id (`loop-md`) と食い違った。
  英数字と `_` 以外の記号の連続を 1 つの `-` にし (`worktree.baseRef` は `worktree-baseref`、
  `/security-review` は `security-review`)、アポストロフィは削り (`Can't` は `cant`)、`\_` のような
  バックスラッシュのエスケープは先に外す。ページ内リンク (`](#...)`) と突き合わせられる見出し 2077 件のうち、
  生成した anchor が一致するのは 1966 件から 2065 件になった。残り 12 件は、`/` はページによってライブの
  id に残る (http/sse-servers など)、`\_` は `-` になる id もある (errors ページ) ため、規則では寄せていない。
  Firebase (DevSite) の規則は、実測の根拠が無いので変えていない
- **snippet の一致行**: 文字数の予算 (`--max-snippet-chars`、既定 500) を、一致行の前の長い表の行が使い切り、
  一致行 (`→` の行) が `... (N chars truncated)` の向こうに消えていた。予算を超えるときは一致行を先に残し、
  一致行に近い文脈の行から足し、入らなかった行は `  ...` で示す。予算に収まる snippet は従来と同じ。
  一致行だけで予算を超えるときは、予算を一致行の数で割り、各一致行をその字数 (80 字未満にはしない) で
  `…` 付きに切って、全部の一致行を見えるようにする (一致行が多いと合計は予算を超えうる)。
  Claude Code docs / Platform docs の 22 クエリ (全ページ、5763 セクション) で、一致行が 1 行も見えないセクションは 331 件から 0 件。
  変わったのは、従来も切り詰められていたセクションだけ。「more hits」の行と `  ...` の行は予算に数えない
- **子見出しの無い節を `content` で切り詰めたときの案内**: 従来は `narrow with content N "<heading_path>"` と
  出したが、子見出しが無い節では絞る先が無い (環境変数の表 1 節 148k 字など)。その場合は、本文内を検索する
  `Next: <script> search-content --page-ref N --context 0 ... -- <節の見出し>` (語は常に `--` の後ろ。`--resume` のような語に差し替えても打てる) を 1 行で出す。その行は加工せずに
  実行でき、キーワードを差し替えて使う。`--source` / `--file` / `--cache-dir` は従来どおり引き継ぐ。
  子見出しのある節の案内は変えない。見出しが 1 つも無いページ全体の切り詰めも、同じ理由でこの案内になる
- **AI SDK**: 各ページの frontmatter の `url:` を、`sections` (`  URL:` 行)、`content` (`# source:` 行)、
  `search` / `search-content` (`    URL:` 行) に出す。`url:` の無いページは従来どおり行を足さない。
  page_ref としては解決しない (整数 index とタイトルの部分一致のまま)。SKILL.md の「URL を持たない」の
  記述を直した。AI SDK の `Section:` 行の `URL#anchor` は、見出し id の規則を確かめていないので付けない

マージ前レビューの指摘を受けて、同じ 0.33.0 の中で次を直した:

- **子見出しの判定**: 直下の子を「1 段深い見出し」ではなく「自分より深い見出しのうち最も浅い段」にした。
  AI SDK のページは本文に H1 が無く H2 から始まるため、ページ全体を `content` で読むと「子見出しが無い」と
  誤判定され、見出しで絞れるのに本文内の検索の案内が出ていた (実 corpus の 526 ページ中 524 ページ)。
  ページ全体を子見出しの無い扱いにするのは、見出しが 1 つも無いページ (29 ページ) だけになった。同じ規則で、
  AI SDK のページ全体を読んだときのサブセクション一覧 (`Top-level sections`) が出るようになり、
  段を飛ばした節 (H2 の下に H4 だけ) も H4 を子として一覧に出す
- **注記が仮置きの語を名指しする**: `To find a line inside it, run the command below with '<語>'
  (the section heading, a stand-in) replaced by the term you are looking for:` の 1 行を `Next:` の前に出す
  (ページ全体のときは `the page title`)。何を差し替えればよいかが行から分かる
- **`-` で始まる語** (`--bg` などの見出し、差し替えた `--resume` など): 語がオプションとして読まれ usage エラーに
  なっていた。0.30.1 と同じく、オプションを先に置き、語は常に `--` の後ろに置く
- **エスケープを含む見出し** (`max\_tokens`): 語を作るときにエスケープを外していたため、本文の生の行
  (`max\_tokens` のまま) と一致せず、案内どおりに打つと何も見つからなかった。エスケープは外さない
- 往復テストは、案内の行を加工せずに shell の規則で分割して実行する。`-` で始まる見出し・`\_` のエスケープ・
  機能語だけ (`How to`)・記号だけ (`()`) の見出しを、`--cache-dir` と `--file` の両方で回す

## [0.32.0] - 2026-10-04

### 変更: 節とページの順位に「タイトルと見出しが全キーワードを語として含むか」を入れ、機能語を照合から外す

節の順位がヒット行の数だけで決まっていたため、どのクエリでも全キーワードを含む巨大な 1 節
(Claude Code docs の環境変数の表「Variables」約 148k 字、コマンド一覧「All commands」など) が 1 位になった。
見出しをそのまま打った `search "When edits take effect"` でも、その見出しの節
(settings#when-edits-take-effect) は出ず、`search "Run hooks in the background"` は `in` / `the` が
タイトルに部分一致した cloud 系のページを返した。

- 節の順位を「全キーワードが揃うか → 見出しが全キーワードを含むか → ヒット行の数 → 位置」にする。
  「見出しが含む」は、ページタイトルとその節の見出しパス (祖先の見出しを含む) の中に、全キーワードが
  **語として** 現れること (前後が英数字でない。末尾の s / es の複数形は許す)。`hook` は `Hooks` に一致し、
  `Webhooks` には一致しない。`env` は `Environment` に、`add` は `Additional` に一致しない。見出しは
  リンクの URL などを除いた表示上の文字で比べる
- ページの順位 (`search` / `search-content`) も、そのページで最も当たりの良い節が見出し一致かを
  ヒット数より先に見る。ただしキーワードが 1 語のときはページの順に使わない (節の順にだけ使う)。
  1 語の見出し一致は、移行ガイドの「`useCompletion` hook」のような節にもあり、ページの決め手にならない。
  API 名 1 語の `search` (`streamText` / `generateText` / `useChat` / `convertToModelMessages` /
  `createUIMessageStream` / `useCompletion`) は、1 本目の `Next:` が 0.31.0 と同じページを指す
- `the` / `in` / `when` / `how` などの機能語 (小さく固定した一覧) を、index の点数と本文の照合の両方から外す。
  クエリが機能語だけのときと、`DO` のように大文字で書いた 2 文字以上の語 (略語) は外さない (`AND` / `OR` は大文字でも外す)。外した語は、
  0 件のときの「Why nothing matched」に加えて、ヒットがあるときも `Next:` の前に
  `(not searched, too common: ...)` と 1 行出す。同じ語の重複も 1 つにまとめる
- `search` の全文の追加探索は、全キーワードが揃う候補があっても、どの候補もタイトルと見出しに全キーワードを
  含まなければ走り、含むページだけを最大 2 件 `[body-only]` で足す。キーワードが 1 語のときは足さない
  (0.31.0 と同じ)
- 並べ替えのキーは `_common.py` の `section_rank_key` / `search_content_rank_key` / `search_rank_key` に
  まとめたまま変えており、4 本の script で共通。各 script はページタイトルを本文の照合に渡す。Firebase は
  本文の全文探索を持たないため、追加探索の変更は対象外
- 実 corpus のコピーでの比較 (期待する節を事前に決めた 22 本): 1 本目の `Next:` が期待する節に届いたのは
  0.31.0 で 4 本、この版で 14 本。再現クエリのうち `When edits take effect` は目的の節が 1 本目、
  `Run hooks in the background` は目的の節の子 (Run tests after file changes) が 1 本目になる。
  `hook process inherits environment` と `settings hooks reload session` は 0.31.0 と同じで直らない
  (目的の節の見出しがクエリの語を含まない)
- 上位が入れ替わって悪くなったクエリもある。機能語を外すため、コードの語を含むクエリ (`for await textStream`)
  では `for` が効かなくなり、`for await (... of textStream)` の例がある節が 1 本目から外れる。
  `useChat transport` では、移行ガイドの「Chat Transport Architecture」節が追記されて Transport のページの
  `Next:` が 2 本目から 3 本目に下がる

## [0.31.0] - 2026-10-04

### 修正: `search` が、上位 N 件がすべて部分一致のときも全キーワードの揃うページを出す

`search` は index の上位 N 件 (既定 `--top-n 5`) の本文を掘る。上位 N 件がすべて `[partial match]`
(キーワードの一部しか本文に無い) のとき、全キーワードが同じセクションに揃うページが corpus にあっても出なかった。
全文検索への切り替えが「どの候補にも本文ヒットが 0 件」のときしか走らなかったため。AI SDK の
`search "stopWhen stepCountIs"` は Loop Control / Tool Calling の部分一致だけを返し、答えの
「Migrate AI SDK 6.x to 7.0」(`stepCountIs` -> `isStepCount` の改名) が一度も出なかった。
`generateObject schema` も同じで、廃止を説明する移行ガイドが出なかった。

- 候補のどれにも全キーワードが揃うセクションが無いときも全文検索を回し、全キーワードの揃うページを
  `[body-only]` で追記する。既存の行は残り、並びは従来の共通キー (全キーワードが揃う → 部分一致 → …) のまま
- 候補が部分一致だけのときに足すのは、全キーワードが揃うページだけで、最大 2 件 (`--top-n` が 1 なら 1 件)。
  他の部分一致のページは、候補が既に見せている種類の行の繰り返しなので足さない (候補に本文ヒットが 1 件も
  無いときの従来の動き、`--top-n` 件まで足すことは変えない)。追記したページは部分一致の候補より上に並ぶため、
  `--top-n` 件まで足すと `Next:` 3 行をすべて取り、index が上位に選んだページ (`generateObject schema` の
  Generate Object / zodSchema) に `Next:` が 1 本も出なかった
- `Next:` には、index の最上位の候補 (追記したページを除いて最上位の行) を最低 1 本残す
- 全キーワードが揃う候補が Changelog / Release notes 系 (末尾に回すページ) だけのときは、答えが出ている
  とは見なさずに全文検索を回す。そのページは末尾に回るため、部分一致の行が 1 位になり答えのページが出なかった。
  `--include-changelog-priority` を付けたときは従来どおり、そのページを答えと見なす。候補に挙がっている
  ページは、追記の枠を数える前に除く
- `parse-claude-docs.py` / `parse-ai-sdk.py` / `parse-llms-txt.py` の 3 本で `_common.py` の
  `full_corpus_extra_hits` を共有する。Firebase は本文を取得しない設計なので対象外
- 追記したページにも、そのまま打てる `Next:` が出る (往復テストで 1 行ずつ実行して確かめている)

### 修正: AI SDK と汎用 loader の `search-content` を、全キーワードの揃い方で並べてから `--limit` で切る

AI SDK と `parse-llms-txt.py` の `search-content` は doc 番号順に出して `--limit` で切っていたため、
番号の若い部分一致のページが、全キーワードの揃うページを押し出した (`generateObject schema` は 10 件すべて
部分一致で、`Next:` も的外れ)。Claude Code docs の `search-content` と同じ並び (全キーワードが揃う →
部分一致 → 本文ヒット数 → doc 番号) に揃えてから切る。件数の表示 (`N hits across M documents`) は
従来どおり全体の数を数える。

- 並べ替えのキーは `_common.py` の `search_content_rank_key` 1 つにまとめ、Claude Code docs と同じく
  Changelog / Release notes 系を末尾に回す。AI SDK と汎用 loader の `search-content` にも
  `--include-changelog-priority` を足した
- `--limit` に負の数を渡すと、末尾から数えて切っていた (`--limit -1` で `showing top 187`)。
  3 本とも 0 件として扱う

### 修正: AI SDK の frontmatter で、ブロック形式の `tags` とエスケープした引用符の `title` を読む

実 corpus の `tags:` (87 件) はすべて `tags:` の次の行から `  - タグ` を並べるブロック形式で、
`tags: - api servers - streaming` という 1 本の文字列になっていた。`title: "…\"…\""` も
エスケープを解かず、`sections 'React error "Maximum update depth exceeded"'` が見つからなかった。

- ブロック形式のリストと、二重引用符の中の `\"` / `\\`、単一引用符の中の `''` を解く (corpus に出る形だけ。
  YAML 全体は実装しない)。1 行形式 `[a, b]` は従来どおり
- 読まないキー (例: `sidebar:`) が字下げした子を持つと、その子が直前の `description` などの続きとして
  吸い込まれていた (旧版から)。読まないキーの行で、直前の値を区切る
- `references/llms-txt-structure.md` の frontmatter の記述を実態 (ブロック形式、エスケープ) に合わせた
- 実 corpus のコピーで、`tags` が文字列化された doc は 0 件、エスケープした title の doc (4 件) は実際の title で引ける

## [0.30.1] - 2026-10-04

### 修正: `search` 以外の `parse-claude-docs.py` が `--source both` を受けたとき、次に打てるコマンドを出す

`--source both` を受けるのは `search` だけだが、`search-content` / `search-index` にも同じ感覚で付けると
`invalid choice: 'both'` の usage エラーだけが出て、次の手が分からなかった (利用記録で、モデルが
`search-content ... --source both` を打って止まった例がある)。`search-content` / `search-index` /
`content` / `sections` / `fetch-index` は `--source both` を受け取った上で exit 2 で止め、次を出す:

- 同じコマンド (他のオプションはそのまま) を `--source code` / `--source platform` に差し替えた 2 本
- クエリを持つコマンド (`search-content` / `search-index`) には、`search "<query>" --source both` も (`--file` 指定時は
  `search` が単一 source 限定なので出さない)
- `content` / `sections` には、page index が source ごとに違う旨の注記

`search --source both` で 1 回で済ませる案 (`search-content` / `search-index` が両 source を検索する) は取らなかった:
`search-content` / `search-index` の出力は `doc_idx` が source 内でしか一意でなく、見出しを source ごとに
分けて Next: も作り直す必要があり、`search` と役割が重なる。案内で足りる誤りなので、挙動は増やさない。
出した行は、テストで 1 行ずつそのまま実行して exit 0 になることを確かめている。

マージ前レビューの指摘を受けて、同じ 0.30.1 の中で次を直した:

- `--file` を付けたときは、その snapshot の source の行だけを出す (ファイル名から source を判定できないときは、
  「snapshot がとれた source の行だけ残す」旨の注記を出す)。以前は同じ `--file` を両 source の行に付けていたため、
  1 本は exit 1 になるか、別 source の中身を黙って読んでいた
- 省略形 (`--sour both`) で打たれたときは、行の末尾に `--source <key>` を足す (後に書いたほうが勝つ)。`--` がある
  ときはその手前に入れる
- クエリが `-` で始まるときは、案内する `search` の行にオプションを先に置き、`--` を挟んでクエリを最後に置く
- `--source` の help を「`both` は search だけ」と読める文言にした
- SKILL.md の「1 source ずつ」の列挙に `fetch-index` を足した

往復テストは、出た行を加工せずに shell の規則で分割して実行する。`--file` あり / なし、`--source=both` の形、
省略形、`-` で始まるクエリの各軸を 1 件以上回す。
SKILL.md (researching-claude-docs) は、`both` を受けるのが `search` だけであることと、失敗時の対処の表に行を足した。

## [0.30.0] - 2026-10-04

### 追加: presets に 7 サイト (Agent Plugins / OpenAI Plugins / OpenAI API docs / ACP / Cline / Factory / Devin)

利用記録 (2026-08-27〜10-03) で、`researching-library-docs` を使ったあとに WebFetch へ戻った先を見ると、
Cursor / Codex の plugin docs が足りていなかった。その系統から足した。

| source 名 | サイト | 形状 | ページ / URL あり |
|---|---|---|---|
| `agent-plugins` | `agent-plugins.org/llms.txt` (`llms-full.txt` は無く、`llms.txt` が全文) | frontmatter | 13 / 0 |
| `openai-plugins` | `developers.openai.com/plugins/llms-full.txt` | H1 + `skip_empty` + `index_url` | 31 / 30 |
| `openai-api-docs` | `developers.openai.com/api/docs/llms-full.txt` | 同上 | 232 / 220 |
| `acp` | Agent Client Protocol | H1 + `Source:` 行 | 126 / 126 |
| `cline` | Cline | 同上 | 113 / 113 |
| `factory` | Factory (Droid) | H1 + `index_url` | 104 / 104 |
| `devin` | Devin | H1 + `Source:` 行 | 592 / 592 |

ページ数は、取得した `llms-full.txt` を `--file` で流し、独立に数えた値 (`Source:` 行の数、`title:` 行の数、
`llms.txt` のタイトル一致) と一致することを確かめた。7 つとも `scripts/check-preset-urls.py` で 200。
AWS Bedrock は見送った (`llms-full.txt` が無く、ページごとに別ファイルで公開しているため、この loader の
形状では読めない。`docs.aws.amazon.com/llms-full.txt` は案内ページへのリンク一覧で本文が無い)。
skill の description と Step 0 の表、README の表と取得先ホストの一覧 (14 → 20 ホスト) を合わせた。
description + when_to_use の長さを保つため、description の Cloudflare 製品の列挙を「製品別」にまとめ、
重複していた trigger 語 `Model Context Protocol` を除いた (製品名は trigger に残る)。

### テスト: README の取得先ホスト一覧と presets.json の一致 (挙動の変更なし)

README の取得先ホストの一覧は手で書いており、preset の追加・移転のたびにずれる恐れがあった。一覧を
コードブロックにして (1 行 1 ホスト)、`presets.json` の `url` / `index_url` のホストの集合と一致することを
suite で確かめる (ネットワーク不要。一覧からの欠落も、一覧だけにあるホストも検出する)。

## [0.29.1] - 2026-10-04

### 変更: README に同梱 presets の取得先ホストの一覧を置く (挙動の変更なし)

ルートの README の「Privacy & data flow」表が llms-docs の送信先を 4 ホストに限っていたが、同梱 presets は
他に 14 ホストへ取得に行く。ホストを表に列挙すると preset が増えるたびにずれるため、ルートの表は取得先の
出どころ (専用 skill の取得先 / presets.json / 利用者の `sources.json`) で書き、ホストの一覧はこの README の
「同梱 presets」節に置いた (`presets.json` の `url` / `index_url` から出した 14 ホスト)。コードの変更は無い。

## [0.29.0] - 2026-10-04

### 変更: エラーと 0 件のあとに、そのまま打てる次のコマンドを出す (4 script 共通)

過去 5 週間の利用記録 (fork 内の実行 60 本、`parse-*.py` の呼び出し 833 回) を集計すると、1 回の調査は
呼び出しが中央値 9・最大 64 で、36 本が 6 回を超えていた。エラーや 0 件のあとの立て直しが手数を増やしていた:
曖昧な slug (6 回)、見出しの推測ミス (4 回)、`search` の `Next:` が `<page_ref> "<heading_path>"` の
プレースホルダのまま (モデルが見出しを手で写して外す)、0 件 (26 回。語が docs に無いのか、絞り込みで
外したのかが区別できず、言い換えの再検索が増える)。エラーと 0 件の exit code は変えていない。ただし
claude-docs で `<lang>/<slug>` に完全一致する 1 件があった slug (`hooks` / `permissions` など) は、従来の
曖昧エラー (exit 1) ではなく本文を返す (exit 0)。

- **曖昧な page_ref** — 候補ごとに、そのまま実行できる完全なコマンド (`--source` / `--file` /
  `--cache-dir` などを引き継ぐ) を付ける。`sections` / `content` / `search-content --page-ref` で、元の
  サブコマンド・見出し・クエリを保つ。claude-docs は、slug が `<lang>/<slug>` に完全一致するページが
  ちょうど 1 件ならそれに解決し、他の候補を stderr の `Note:` に 1 行で出す (`hooks` は `en/hooks`、
  `en/agent-sdk/hooks` は別の候補)。`Note:` の末尾には、他の候補の 1 つで同じことをするコマンドを付ける。
  候補のコマンドは、そのサブコマンドの既定以外の値 (`content` の `--max-chars`、`search-content` の
  `--limit` / `--context` / `--max-hits` / `--max-snippet-chars` など) も引き継ぐ (既定値は出さない)。言語が複数ある (`en` と `ja`) など 1 件に決まらないときは従来どおり
  曖昧エラー。Firebase は URL に言語が無く、AI SDK と汎用 loader は URL の slug を使わないため、
  この解決は入れていない (コマンド付きの候補一覧だけ)
- **heading not found** — 全見出しの前に `Closest sections:` として近い見出しを最大 5 件、実行できる
  コマンド付きで出す。末尾の要素を、大文字小文字・空白・記号を無視して比べる (タイトルが一致 →
  タイトルが含む → パスが含む → 推測のほうが長くタイトルを含む → `difflib` の近さ 0.7 以上)。0.7 は
  Claude Code の見出し 4374 種で測った: 1 文字の打ち間違いは 3 文字の 2 件を除いて残り、無関係な見出しの
  組が通るのは 0.6 の 29 / 20000 から 7 / 20000 に減る (0.6 では `nonexistent thing` に
  `Change a setting` が出た)。全見出しの一覧 (`Available sections:`) は残す。曖昧な見出し
  (`ambiguous heading`) の候補にもコマンドを付けた。`Closest sections:` の候補のコマンドも `--max-chars` を
  引き継ぐ
- **`search` / `search-content` の `Next:`** — 上位ヒットの `doc_idx` と heading_path を埋めたコマンドを
  最大 3 行出す (各ページの最良のセクションを先に、足りなければ最上位ページの次のセクション)。
  `--source` などは引き継ぎ、`--source both` では各ヒットの source を付ける。本文ヒットのあるページが
  あれば、タイトル・説明だけで順位が付いたページは出さない。ヒットが無いときはプレースホルダでなく
  次の項目の診断を出す
- **1 ページに同じ heading_path が 2 回以上ある見出し** — どのコマンドも 1 つ目を読み、2 つ目以降には
  届かない (見出しの指定は heading_path なので、区別する手段が無い)。`Next:` / `Closest sections:` /
  曖昧な見出しの候補で、そうした見出しのコマンドの後ろに `# heading appears N times; this reads the first` (shell のコメント。行ごと打てる)
  を付け、同じコマンドは 1 回だけ出す。手元のキャッシュの 30997 見出しのうち 44 (Firebase の 15 ページで
  42) がこれに当たる
- **見出しの解決順** — 見出しの指定は、ページ全体で heading_path の完全一致を先に探し、無ければタイトルの
  完全一致を探す (大文字小文字を無視する段も同じ順)。従来は 1 回の走査で両方を見ていたため、前にある
  入れ子の見出しのタイトル (`Tools/view/Error handling` の `Error handling`) が、後ろのトップレベルの
  `## Error handling` より先に当たり、`Next:` などが出した heading_path のコマンドが別のセクションを
  読んでいた。手元のキャッシュの全見出しを自分の heading_path で引き直すと、別のセクションに解決した
  ものが 30997 中 4 (Claude Platform 1、AI SDK 3) から 0 になった
- **0 件** — `Why nothing matched:` に、語ごとにそれを含むページ数を出す。全語が 0 件なら「言い換えより別の
  語・`search-index`・別 source」、一部だけ 0 件ならその語を落としたクエリ、全語が有るのに揃わないなら
  最も稀な語 1 つのクエリを `Next:` に出す。`--page-ref` で絞っていたときはそれを注記する。Firebase の
  `search` は本文を取得しない設計なので、数えるのはタイトル・説明の index、`search-content --page-ref`
  は取得したそのページだけで、その旨を出す。claude-docs は、もう一方の source で試すコマンドも出す。
  claude-docs の `search-index` は `--file` を受けないため、`--file` 付きのときは `search-index` の
  `Next:` を出さない (出すと argparse のエラーになる)
- 共通部分は `_common.py` (`near_headings` / `prefer_lang_exact` / `die_ambiguous_page` /
  `retry_for_page_ref`) と `_commands.py` (`render_next_content` / `render_zero_hits` /
  `hit_candidates`) に置いた。`test_hint_wiring.py` の検査が新しい `render_*` にも当たる。
  `search-index` の行と別 source を指す行の引数 (`index_hint_args` / `alt_hint_args`) は呼び出し側で
  組み立て、`None` でない分岐が `corpus_hint_args` を含むことを同じ検査が見る (別 source の行から
  `corpus_hint_args` を落とす変異は、以前は suite 全体を生き延びていた)
- テスト: 4 script それぞれで、曖昧な参照 (`content` / `sections` / `search-content`)、見出しの推測ミス、
  `Next:` の埋まり方 (`search` / `search-content`)、0 件 4 通り (語が無い / 一部が無い / 揃わない /
  `--page-ref`) と `search` の 0 件を固定し、claude-docs の slug 解決 (完全一致 1 件・長い slug・言語が
  2 つ)、`near_headings` と `hit_candidates` の単体を足した。修正前の版に流すと 79 件が
  assertion の失敗で落ちる (ほかに、新しい関数が無いための ERROR が単体のテスト 12 件)。実装の各条件を
  壊す 47 通りの変異がいずれも assertion の失敗で落ちる
- テスト (マージ前レビューの指摘への対応): 出力が勧めるコマンド (`Next:` / `Closest sections:` /
  曖昧なページ・見出しの候補 / `Note:` の末尾) を shell と同じ規則で分割して実際に実行し、exit 0 と、
  `content` なら名前どおりの heading_path を読むことを確かめる往復のテストを、4 script と `--cache-dir` /
  `--file` (claude-docs・AI SDK) の両方で足した。見出しの解決順、重複する heading_path の注記、
  候補が既定以外の値を引き継ぐこと、`--file` の `search-index` 行、`difflib` の閾値を固定した。
  対応する実装を壊す 17 通りの変異がいずれも assertion の失敗で落ちる

### 変更: SKILL.md 4 本に調査の手数の目安と、Skill を呼べない文脈の手順を書く

1 回の Skill 呼び出しに 3〜5 個の論点を詰めた依頼が大半で、`search` を 8 回以上打った実行が 14 / 60、
`--max-chars 0` が `content` の約 24% (既定の上限で足りる例が多い)、出力を `| head` / `| grep` で自分で
切った呼び出しが 210 回、fork の中から同じ Skill を呼び直して `already executing in this forked context` に
なったのが 2 回、Skill を使うよう指示された subagent が公式ドキュメントを WebFetch したのが 5 件あった。

- **「調査の進め方 (手数の目安)」** — 論点が複数なら最初に列挙して論点ごとに結論を返す。1 論点は
  `search` 1 回 → `content` 1〜2 回で、`Next:` をそのまま実行する。同じ論点で `search` を 3 回外したら
  言い換えず `search-index` / `sections` で構造から当たるか「記載なし」として返す。`--max-chars 0` は
  既定の上限で切れたと確かめてからだけ使い、`| head` / `| grep` で切らない。fork の中から同じ Skill を
  呼ばない
- **「Skill を呼べない文脈 (subagent など)」** — WebFetch の前に、`${CLAUDE_PLUGIN_ROOT}/scripts/` の
  スクリプトを直接実行する (パスの解決と 2 ステップ)。README にも同じ手順と、4 script の対応表を置いた
- **「失敗時の対処」** — 上の新しい出力 (`Why nothing matched:` / `Ambiguous` / `Closest sections:`) に
  合わせた。古い `No results found` の記述を直した
- 4 本の記述をそろえ、差は source ごとの事情 (`--source` が必須、URL の slug の有無) だけにした。
  SKILL.md の `metadata.version` は claude-docs 3.5.0 / ai-sdk 3.4.0 / firebase 2.2.0 / library-docs 1.1.0
- テスト: 4 本が同じ規則を持つこと、表が引く出力文言を script がまだ出すことを固定した

### 変更: preset `cloudflare-browser-rendering` の取得先を `/browser-run/` にし、presets の点検スクリプトを追加

Cloudflare の製品名が Browser Run に変わり、`/browser-rendering/llms.txt` は HTTP 301 で
`/browser-run/llms.txt` へ移っていた。`/browser-rendering/llms-full.txt` は 200 のまま残っているが、
**内容が移転先と同じではない**: 旧は 422 KB・47 ページで、ページ内に URL を持たない改名前の版。新は
667 KB・52 ページで、他の Cloudflare 製品と同じテンプレート (51 ページが自分の URL を持つ)。
`llms.txt` は旧 URL と新 URL でバイト単位で同じ。

- **preset** — `url` を `/browser-run/` にし、description を「Cloudflare Browser Run
  (formerly Browser Rendering)」にした。source 名は利用者が使っているので変えない。`index_url` は外した:
  新しい `llms-full.txt` はページの URL を自分で持ち、`llms.txt` で URL が付くページは 0 だった。効かない
  `index_url` は、取得と点検の対象を 1 つ増やすだけになる (他の Cloudflare 製品も持たない)。README の
  presets 表と、`researching-library-docs` の「URL の無い source」の一覧、`docs/generic-llms-txt-source.md`
  (2026-10-04 の実測) を合わせた
- **点検スクリプト `scripts/check-preset-urls.py`** — 同梱 presets の全 `url` / `index_url` (32 件) を
  HEAD で点検し、3xx は転送先まで辿って、200 以外を一覧する (200 以外があれば exit 1)。ネットワークに
  出るので suite には入れず、サーベイのときに手で流す (README の保守メモ)。
  実行結果は、直す前が 33 件中 1 件 (この index_url が 301)、`/browser-run/` に移した後は 0 件。他の
  Cloudflare 製品 14 件と、`index_url` を持つ他の presets は、いずれも 200 のままだった。その後この
  `index_url` を外したので、点検する URL は 32 件
- テスト: preset の `url` が `/browser-run/` を指し、`index_url` を持たないこと。
  点検スクリプトは、転送を辿る・転送先が 404 のときは「移動」と報告しない・両方の URL を見る・終了コードを、
  ネットワークなしで固定した (7 通りの変異がいずれも assertion の失敗で落ちる)

## [0.28.1] - 2026-10-03

### 修正: preset `codex` の取得先を移転先 (`learn.chatgpt.com/docs`) にし、範囲の説明を直す

`developers.openai.com/codex/llms-full.txt` と `/codex/llms.txt` が HTTP 308 で
`learn.chatgpt.com/docs/llms-full.txt` / `/docs/llms.txt` (別ホスト) へ移った。転送には追従するため読めては
いたが、取得先を直接指すようにした。ファイルは Codex のページに加えて ChatGPT の製品ページ (desktop app /
Work / 管理者向けの設定など) も含むようになっており、preset の description が実態と合っていなかった。

- **preset** — `url` / `index_url` を移転先にし、`description` を「OpenAI Codex + ChatGPT docs」に更新した。
  README の presets 表と、`researching-library-docs` の対応表 (Step 0) の説明も合わせた。skill の
  description と Triggers は変えていない (自動で起動する対象は従来どおり)
- **実測** — 移転元から転送で取った内容と、移転先から直接取った内容はバイト単位で同じ。ページ数は 178、
  URL が付くページは 175 で、移転前 (0.28.0) と同じ。`llms.txt` の死にリンク 2 件と、別のタイトルの項目が
  同じ URL を指す組 2 つはサイト側の問題で、手を入れていない (`docs/generic-llms-txt-source.md`)
- **キャッシュ** — 取得先が変わるため、初回はキャッシュのファイル名が変わって再取得する。古い
  `generic-codex-…` のキャッシュのファイルは残る (消してよい)
- テスト: preset の `index_url` が `url` の `llms-full.txt` と同じディレクトリの `llms.txt` であることを固定
  した。移転元が転送している間は片方だけ古くても動くため見落としやすい。`index_url` を移転元・サイトの
  ルート・`llms-full.txt` にする変異、`url` だけ移転元に残す変異、別の preset (zod) の範囲をずらす変異の
  5 通りが、いずれも assertion の失敗で落ちる

### 修正: `index_url` の突き合わせで、別の `llms.txt` を指す項目をページとして扱わない (汎用 loader)

他の `llms.txt` へのリンク集になっている 2 段の索引 (OpenAI や Cloudflare のルートの `llms.txt`) を
`index_url` に書くと、別の `llms.txt` を指す項目がページとタイトルで突き合わされ、そのファイルの URL が
ページに付いた (Sign in with ChatGPT のページに `siwc/llms.txt`)。README は `index_url` を「サイトの
`llms.txt`」と案内しており、ルートが 2 段になっているサイトでは利用者がそのまま書きうる形だった。

- **除く項目** — URL の最後の区間が `llms.txt` または `llms-<名前>.txt` (`llms-full.txt` / `llms-small.txt` /
  `llms-ctx-full.txt` など。大文字小文字・query・fragment・末尾のスラッシュは問わない) の項目を、タイトルを
  比べる前に捨てる。`llms.txt.md` や `not-llms.txt`、`/llms.txt/intro` は除かない。除いた項目は、同じ
  タイトルの別の項目との重複にも数えない (ページの項目が 1 つ残れば、そのページに付く)
- **実測** — 実在の索引 7 件の項目を数えた: OpenAI のルートは 40 件中 12、Cloudflare のルートは 113 件すべて、
  Hono は 1 件 (`llms-small.txt`)、Codex は 2 件 (`llms-full.txt` と `use-cases/llms.txt`)。`index_url` を
  持つ presets 5 件 (zod / hono / render / codex / cloudflare-browser-rendering) では、0.28.0 と 0.28.1 で
  ページごとの URL が変わらない (差の行 0)。専用 3 script の索引 (Claude Code / Claude Platform /
  Firebase) には該当の項目が無く、この修正は汎用 loader だけに入れた (`docs/generic-llms-txt-source.md`)
- **防げないもの** — `url` の `llms-full.txt` に含まれない別の docs のページ (OpenAI のルートにある学習
  トラックなど) の項目が、ページとタイトルを共有すると、その項目の URL が付く。タイトルだけでは本物の一致と
  区別できないため、README の `index_url` の説明と「対象外」に、2 段の索引を `index_url` に書かないことを
  追記した (`index_url` の検証エラーの文言も合わせた)
- `AGENTS.md` のレビュー規則に、別の `llms.txt` を指す項目の URL を付けることを指摘対象に、上の衝突を
  対象外に加えた
- テスト: 索引ファイルの項目の形 8 種と、似ているがページの形 5 種 (表駆動)、2 段の索引の見本、索引ファイルの
  項目がタイトルの重複に数えられないこと。実装の各条件を壊す 10 通りの変異がいずれも assertion の失敗で落ちる

## [0.28.0] - 2026-10-03

### profile キー `index_url`: URL の無いページに `llms.txt` から URL を付ける (汎用 loader)

ページ URL を本文に持たないサイト (Zod / Hono / Render / Codex、Browser Rendering の旧テンプレート) は、
`content` / `search` の結果に URL が出なかった。`index_url` にサイトの `llms.txt` を書くと、タイトルが
完全に一致する項目の URL を付ける。

- **完全一致・一意だけ** — 大文字小文字・空白・`*_` の記号は無視して比べる。近いだけのタイトル
  (`Basic Auth` と `Basic Auth Middleware`)、`llms.txt` で重複するタイトル、2 つ以上のページが持つ
  タイトル (Zod はサイト冒頭と `packages/zod` のページがどちらも `Zod`) には付けない。語の前方一致を
  試すと Hono で 40 中 4 件が別のページの URL だったため、誤った URL より URL なしを選んだ
- **presets** — zod 12 / 17、hono 21 / 87、render 121 / 125、codex 175 / 178、
  cloudflare-browser-rendering 40 / 47 ページに URL が付く (`docs/generic-llms-txt-source.md`)
- **取得** — `llms.txt` の取得に失敗しても警告だけで本文は読める。`--file` で手元の `llms-full.txt`
  を読むときは取得せず、`--index-file` で手元の `llms.txt` を渡せる (`Next:` ヒントも引き継ぐ)。
  `llms.txt` は絶対 URL の項目だけを読む

### 修正: インデントされた対応のない閉じ fence の後ろの見出しを隠さない (4 script 共通)

Firebase はリスト項目の中のコードをインデントした行で書き、最後にインデント付きの ```` ``` ```` だけを
残すことがある。0.26.1 でインデント 4 以上の開きを認めたため、この行が新しいコードブロックを開き、
後ろの見出しを隠していた (Render と Firebase の個別ページ 4 件で見出しなど 33 行)。インデント 4 以上の
言語名の無い記号は、次の空でない行が同じ深さ以上で続いたときだけコードブロックを開く。手元の
869 ファイルで隠れるようになった行は 0、presets のページ数は変わらない。

### 修正: `--max-chars` の切り詰めで、確定前の開き fence の直後で切らない

上の変更で、開きの確定を待つ間の行は fence の外と報告される。切り詰めがその直後で切ると、出力が
対応のない fence 記号の行で終わっていた。確定を待つ間の行は切れ目に使わない。

## [0.27.1] - 2026-10-03

### Cloudflare presets の定型行の除去と、1 ページの取りこぼしを修正

0.26.0 で分割数を確かめていたのは Workers / D1 だけだった。15 製品すべてを測り直して見つかった
問題を直す (`docs/generic-llms-txt-source.md` の「0.27.1: Cloudflare 製品別 15 件」)。

- **定型行** — 全製品の全ページに残っていた `Was this helpful?` / `YesNo`、API リファレンスの
  `[Skip to content](#_top)`、Browser Rendering の旧テンプレートの `[ Edit page ]` / `Copy page` /
  `Explain Code` / `Terminal window` を `drop_lines` に足した。15 製品とも本文に残る定型行は 0
- **インデントの無い値の続き** — `description:` の値をインデントせず次の行に続ける frontmatter
  (YAML としては不正) を読めず、Browser Rendering の `Quick Actions timeouts` が前のページに
  埋もれていた。値の直後の行が Markdown らしくなければ値の続きとして読む (47 / 47 ページ)
- Browser Rendering は旧テンプレートでページ URL のリンクが無く、URL なしになることを README に明記
- テスト: SKILL.md の description + when_to_use が一覧の上限 1,536 字に近づいたら落とす
  (残り 50 字を切ったら)。presets を足して Triggers が黙って切れるのを防ぐ

## [0.27.0] - 2026-10-03

### skill `researching-library-docs` を追加 (汎用 loader の skill)

`parse-llms-txt.py` を使い、同梱 presets のサイトを他の 3 skill と同じ `search` → `content` の
流れで調べる skill。`context: fork` + `model: sonnet` は既存 3 skill と同じ。

- **auto-invoke の対象** — description と Triggers に presets のサイト名 (Next.js / Vite /
  Vitest / Drizzle / Zod / Hono / Agent Skills / Cloudflare の 15 製品) を並べる。利用者が
  `sources.json` に足したサイトは description に出ないので、
  `/llms-docs:researching-library-docs <source> <質問>` で明示的に起動する
- **source の選び方** — SKILL.md の Step 0 に対象と `--source` の対応表を置き、表に無ければ
  `sources` で一覧を確かめる。一覧にも無いサイトは、調べられなかったことと profile の案を返し、
  `sources.json` は作らない
- **表と presets のずれを検査** — presets を足したのに表に載せ忘れる (skill から選ばれない) と、
  表に presets に無い名前がある、の両方をテストで落とす
- SessionStart のリマインダーに、この skill の対象を足した

### presets に Bun / Vercel / Render / MCP / OpenAI Codex / Ollama を追加

`researching-library-docs` の対応表・description にも載せた。分割のために profile キーを足した:

- **`h1_needs_url`** (`split: h1`) — `page_url` の URL が無い H1 をページの区切りにせず、前の
  ページの H1 見出しとして残す。Mintlify 形式の Bun / MCP はページ本文にも H1 がある
- **`frontmatter_delimiter`** (`split: frontmatter`) — frontmatter を囲む行。Vercel は `-` 80 個
- **frontmatter の複数行の値** — 二重引用符の値が行をまたぐ場合を読む (Vercel の 3 ページ)。
  引用符を閉じ忘れた値でも、区切り行で block を閉じてページを失わない
- **`skip_empty`** — 空行と水平線だけの本文も空とみなす (Codex のカテゴリ見出し)
- 実測: Bun 319 / MCP 152 / Ollama 69 / Vercel 1529 / Render 125 / Codex 178 ページが独立に数えた
  値と一致 (`docs/generic-llms-txt-source.md`)。既存の presets の分割数は変わらない

### 検索: 続け書きの語 (`statusline`) で分かち書きの見出し (`status line`) に当てる (4 script 共通)

`search-index` / `search` の index スコア (`score_entry`) は語の部分一致だけを見ていたため、
`statusline` / `devcontainer` / `durableobjects` / `generateObject` のような続け書きの語は、
タイトルが「Customize your status line」「Development containers」「Durable Objects」
「Generating Structured Data」のページに当たらなかった (Claude Code docs の
`search-index "statusline"` は 0 件)。

- そのままでは何にも当たらない語に限り、タイトル・説明・見出しの**連続する 2〜3 語を
  つなげたもの**と完全に一致すれば当たりとする (点数は通常の一致と同じ)
- 語の途中をまたぐ一致は数えない (`handle redirects` は `handler` に当たらない)。初版は
  空白を詰めた文字列への部分一致だったが、Next.js の `route handlers` でこの種の偶然一致が
  候補に混ざったため、語の境界に揃えた
- 5 corpus 58 クエリで直前の版と比べ、上位 5 件が変わったのは 6 件。うち 5 件は 0 件から
  目的のページが出るようになったもの、1 件 (Firebase の `remoteconfig`) は API リファレンスの
  一部に代わって Remote Config のガイドが入ったもの
## [0.26.1] - 2026-10-03

### `FenceTracker` が言語名付きの行 (```` ```ts ````) をコードブロックの閉じとみなす問題を修正

共有の `_common.FenceTracker` は、同じ記号が 3 つ以上続く行を、言語名 (info string) の有無に
かかわらず閉じとして扱っていた。CommonMark では閉じ記号に言語名は付かない。閉じ忘れの
ブロックが 1 つあると、次のブロックの開き (```` ```ts ````) を閉じと取り違えて開閉が反転し、
そのページの残りで見出しの抽出・本文検索のセクション分け・`--max-chars` の切り位置・
H1 / frontmatter によるページ分割が誤り続けていた。

- **言語名付きの行では閉じない** — 開いているブロックの中の ```` ```ts ```` は本文として扱う。
  閉じ忘れがあっても、次の言語名なしの閉じ記号で状態が戻る。記号の後が空白だけの行は従来どおり閉じる
- **MDX コメントの中のコードブロックの終わり (`` ``` */} ``) は、閉じとして扱い、開きとしては
  扱わない** (閉じとして扱うのは、コメントがブロックの外で始まっている場合だけ。コメントの書き方の
  見本をブロックの中に載せたページでは、見本の `` ``` */} `` を本文として扱う) — CommonMark からの
  意図的な逸脱。CommonMark どおりにすると、汎用 loader の Zod で `# Zod Mini` がページの区切りで
  なくなり (修正前は区切れていた)、Drizzle で `{/* ```sql` で始まるコメントの終わりが新しい
  ブロックを開いて、続く見出しを隠すことを実測した
- **インデントは従来どおり問わない** — CommonMark の 0〜3 桁に揃える案も実測した。JSX の中で
  4 桁以上インデントされたコードブロック (`<Steps>` / `<Tabs>` の中など) が本文扱いになり、
  `--max-chars` がブロックの途中で切る (code 10 / platform 47 / Drizzle 19 / Zod 5 /
  firebase 1 ケース)、Drizzle の 6 ページで見出しを見失う、という退行が出たため見送った。
  firebase の 2 ページでは、インデント付きの対応のない `` ``` `` が以降の見出しを隠しており、
  0〜3 桁の方が良くなる。この挙動は修正前と同じ (今回の修正の対象外)
- **検証** — 2026-10-03 に取得した live corpus を作業用ディレクトリに置き、0.26.0 と本版に
  同じファイルをオフラインで流して、全サブコマンドの出力を比べた (0.26.0 で 74,464 ケース)。
  既存 3 script (code 220 / platform 742 / ai-sdk 526 / firebase 687 ページ、38,046 ケース) と、
  汎用 loader の同梱 presets 22 件のうち 19 件は完全に一致した。差が出たのは次の 3 件
  - Drizzle (59 ケース) と Zod (55 ケース) は改善。修正前に反転して隠れていた見出しが戻り、
    Zod の `# Versioning` が前のページから独立したページになった (16 → 17 ページ)
  - Cloudflare Browser Rendering の 1 ページ (10 ケース) は退行で、見出し 5 つが本文扱いになる。
    外側の `` ``` `` のブロックの中に同じ長さの ```` ```js ```` のブロックを入れ子にしており、
    CommonMark では内側の閉じで外側が閉じる。修正前は ```` ```js ```` を閉じと取り違えた結果、
    外側の閉じの位置でたまたま元に戻っていた。行の形だけでは「閉じ忘れたブロックの後の、
    次のブロック」と区別できないため、CommonMark に従う側に倒した。同じ形は、中に記号の行を
    含むコードの見本ならどこでも起きる (Cloudflare の製品別ファイルは 4 連の記号を使わない)。
    Browser Rendering でページ分割が変わらないのは、各ページ末尾の ```` ```json ```` のブロックで
    状態が戻るためで、見本がページ最後のコードブロックになると、frontmatter / H1 分割では次の
    ページの区切りを見失う
- 汎用 loader の `split: line` 用の追跡 (`_Fence`) の docstring を、共有の追跡との現在の違いに
  合わせた。`docs/generic-llms-txt-source.md` に追記した
- テスト: 12 件追加 (309 → 321 tests)。修正前の `_common.py` では 5 件が assertion で落ちる。
  残りの 7 件 (空白だけが続く閉じ記号 / MDX コメントの終わりで閉じる / MDX コメントの中でも
  閉じには開きと同じ記号・同じ長さ以上が要る / ブロックの中に載せた MDX コメントの見本は本文 /
  コメントが終わった後の見本は本文 / 4 桁インデントのブロックを切らない / 汎用 loader の
  H1 分割) は修正前も通る退行防止で、
  対応する行を壊す変異で落ちることを確認した

## [0.26.0] - 2026-10-03

### `parse-llms-txt.py` に presets を同梱し、Hono / Agent Skills / Cloudflare 製品別ファイルに対応

- **同梱 presets** — `scripts/presets.json` に実測済みサイトの profile を入れ、`sources.json` を
  書かなくても `--source <name>` で読めるようにした。対象は `nextjs` / `vite` / `vitest` /
  `drizzle` / `zod` / `hono` / `agentskills` と、Cloudflare の製品別 `llms-full.txt` 15 件
  (`cloudflare-workers` / `cloudflare-d1` / `cloudflare-r2` ほか)。利用者の `sources.json` は
  presets に重ねて読み、同名の preset を置き換える。`sources` は各 profile が preset か利用者の
  ものかを表示する
- **`sources.json` が無いときの扱い** — 既定の場所に無ければ presets だけで動く。
  `--sources-file` / `$LLMS_DOCS_SOURCES_FILE` で明示したファイルが無いときは従来どおりエラー
  (既定と同じパスを明示した場合も含む)
- **`Next:` ヒント** — `$LLMS_DOCS_SOURCES_FILE` で指定したファイルも `--sources-file` として
  引き継ぐ。環境変数の無いシェルでヒントを実行すると、同名の preset (別の corpus) を黙って
  読んでしまうため
- **`page_url: "link:<リンク文字列>"`** — 本文の先頭 20 行にある Markdown リンク
  `[<リンク文字列>](<url>)` の URL をページ URL にする (Cloudflare の `[View as Markdown](…)`)
- **`drop_lines`** — 本文から除く行の正規表現。全ページに付く定型行 (Cloudflare の
  「Skip to content」・documentation index の案内・「Last updated」行) が検索に当たらない
  ようにする。コードブロック内の行は除かず、ページ URL は除く前に読む
- **`skip_empty`** — 本文が空のページを捨てる (Hono 先頭の見出しだけの行)
- **実測** — Hono 87 / Agent Skills 9 / Cloudflare D1 51 / Workers 455 ページが独立に数えた値と
  一致し、既存 5 サイトの分割数は変わらない (`docs/generic-llms-txt-source.md` の「2026-10-03 実測」)
- 既存の 3 script は変更していない (検索順位の修正は下の別項)

### `search` の順位: 全キーワードが揃うページを部分一致のページより上にする (4 script 共通)

`search` の候補の並べ替え (`search_rank_key`) と、候補が無いときの全文検索
(`full_corpus_body_search`) は本文ヒット数だけで並べていた。そのため、キーワードの一部を
何度も含む `[partial match]` のページが、全キーワードが同じセクションに揃うページより上に
来ていた。全文検索では件数の上限で後者が切り捨てられ、たとえば Claude Code docs の
`search "argument-hint frontmatter"` は `argument-hint` を定義する Skills のページを上位 5 件に
出せなかった。

- 並び順を「changelog 類は最後 → 全キーワードが揃うページ → 部分一致のページ → 本文ヒットの
  無い (index だけに当たった) ページ」とし、各組の中は従来どおり本文ヒット数 → index score →
  doc_idx で並べる
- Claude Code docs の `search-content` (ページを本文ヒット数で並べて `--limit` で切る唯一の script) も
  同じ順に揃えた
- 実 corpus での比較: Claude Code docs 8 / AI SDK 6 の計 14 クエリのうち 7 件で上位 5 件の順位が
  変わった。`argument-hint frontmatter` で Skills のページが 1 位に上がるなど、いずれも全キーワードが
  揃うページが上がる変化だった (当時は `stopWhen stepCountIs` で Loop Control が 2 位に上がる例も挙げて
  いたが、現在の corpus では成り立たない。0.31.0 で `search` が全キーワードのページを追記するようになった)

## [0.25.0] - 2026-09-26

### 任意サイトの `llms-full.txt` を profile で読む `scripts/parse-llms-txt.py` を追加

`sources.json` (既定 `~/.config/llms-docs/sources.json`) に書いた profile に従い、任意の
サイトの `llms-full.txt` を 3 つの専用 script と同じサブコマンドで段階的に読む。skill は
追加しておらず CLI 専用 (使い方は README の「任意の llms-full.txt を読む」)。

- **profile が持つもの** — 取得する `url`、ページの区切り方 `split` (`h1` / `frontmatter` /
  `line`)、ページ URL の取り方 `page_url` (`none` / `frontmatter:<key>` / `line:<接頭辞>`)、
  相対 URL の基点 `url_base`、frontmatter に必須のキー `frontmatter_key`、区切り行の
  接頭辞 `line_prefix`。未知のキー・不正な値・source 名の形 (キャッシュのファイル名に
  なるため `^[a-z0-9][a-z0-9-]*$`) はエラーにする
- **実測した 5 サイトで分割を確認** — Next.js (458) / Vite (42) / Vitest (215) / Drizzle (496) /
  Zod (16) のページ数が、独立に数えた値と一致する
  (`docs/generic-llms-txt-source.md` の「2026-09-26 実測」)
- `Next:` ヒントは `--source` を必ず、既定以外の `--sources-file` / `--file` / `--cache-dir` /
  `--max-age` も引き継ぐ (`tests/test_hint_wiring.py` で構造的に検査)
- キャッシュのファイル名に profile の URL のハッシュを含める。同じ source 名で URL を変えた
  ときに、前のサイトのキャッシュを読み続けない
- `split: line` の区切り行はコードブロックの外だけで数える (コードブロック内の区切り行の例を
  ページと誤認しない)。コードブロックの追跡は CommonMark どおり言語名付きの行では閉じず、
  閉じ記号のインデントは問わず、区切り行で状態をリセットする (Drizzle で 496 / 496)。
  コードブロック内の区切り行は、次の区切り行までにそのブロックが閉じるときだけ例として
  読み飛ばす (閉じ忘れたブロックが以降のページを飲み込まない)。ページタイトルの取得も同じ
  追跡を使う
- `description` が文字列でない profile はエラーにする
- `split: line` でも公開するページ URL は `page_url` に従う (区切り行は分割にだけ使う)。
  `page_url: "frontmatter:<key>"` は `split: frontmatter` 以外ではエラーにする
- 既存の 3 script は変更していない
- 対象外: 2 段 index (Cloudflare)、ページ単位で公開するサイト、`llms.txt` の index との join

## [0.24.3] - 2026-09-23

### 3 script のサブコマンド出力層を `scripts/_commands.py` に共通化 (挙動不変)

3 つの `parse-*.py` は page の**読み込み方**だけが違い (H1 分割 / frontmatter 分割 /
`llms.txt` index + page 単位 fetch)、出力テンプレートはほぼ同じコードを 3 重に
持っていた。これを `scripts/_commands.py` に寄せた。**出力はバイト単位で不変**。

- **`PageView` + `render_sections` / `render_content`** — 各 script は page を
  `PageView` (idx / title / body / header 行 / heading 下限 / table 保護 / metadata)
  に詰める小さな adapter (`_page_view(args)`) だけを持ち、描画は共通関数が行う
- **検索結果・index 行のレンダラ** — `print_page_hits` (`search-content`) /
  `print_search_result` (`search`) / `print_entry` (`fetch-index` / `search-index` の
  行、description の 120 字切り詰め込み) / `print_hit_sections` を共通化。
  script ごとの差 (単位の呼称 page / document、Claude docs だけが出す
  overflow セクション一覧、Firebase の devsite アンカー) は引数で表す
- **`Next:` ヒントの配線規律は維持** — `_commands` は corpus 引数を組み立てず、
  呼び出し側が `hint_args=` で渡したものを `next_hint` へそのまま転送する。
  `tests/test_hint_wiring.py` を拡張し、共通レンダラ呼び出しも hint site として
  `corpus_hint_args(args)` の配線を検査する
- **`scripts/tests/test_commands.py` を追加** (9 tests) — heading 下限による
  インデント、description 切り詰め境界、partial match 表記などを直接検査。
  変異テスト (下限 2→1、切り詰め 117→118) で検出されることを確認済み
- **検証**: 3 script × 全サブコマンド (help / 正常系 / 不在 page / 不在 heading /
  空クエリ / オプション組合せ) の 108 ケースを固定キャッシュ + オフラインで実行し、
  stdout / stderr / exit code がリファクタ前と完全一致することを各段階で確認
- 未使用になった `_common` の import を整理

source 設定の外部化 (profile 化) は本リリースの対象外。

## [0.24.2] - 2026-09-19

### `Next:` ヒントが選択中の corpus を引き継がない箇所 9 件を修正 + 静的ガード

`next_hint()` が出す `Next: ...` の follow-up コマンドに、実行中の
`--file` / `--cache-dir` / `--max-age` を引き継いでいない呼び出しが残っていた。
同じファイル内の兄弟呼び出しは配線済みで、**ファイル内不整合**になっていた。

- **`corpus_hint_args(args)` を未配線の 9 箇所に追加** — `parse-firebase.py` の
  `fetch-index` / `sections` / `search-index` / `search-content` / `search` (5 箇所)、
  `parse-claude-docs.py` の `fetch-index` の 2 分岐 / `search-index` / `search` の
  `--source both` 分岐 (4 箇所)。claude-docs 側は既存慣例どおり
  `*(_source_hint_args(args) + corpus_hint_args(args))` で合成する。
  `--source both` 分岐は `--source <code|platform>` がプレースホルダなので
  corpus 引数だけを追加し、意図をコメントに残した。
  `--file` は firebase に無く claude-docs の該当サブコマンドでも argparse
  未配線なので、実際に落ちていたのは `--cache-dir` / `--max-age` (影響は表示のみ)
- **`scripts/tests/test_hint_wiring.py` を追加** — 全 `next_hint()` 呼び出しに
  `corpus_hint_args(args)` が渡っているかを AST で静的に検査する汎用ガード
  (4 tests)。サブコマンド毎の出力アサーションでは配線漏れのクラスを
  カバーできていなかったため、呼び出し側の構造を直接検査する。ローカル変数への
  hoist (`hint_args = corpus_hint_args(args)` → `*hint_args`) も許容し、
  呼び出し件数の下限と「関数外呼び出しゼロ」も同時に検査して、ヘルパー改名で
  検査対象が 0 件になる空振り (vacuous pass) を防ぐ
- **出力そのものを見る回帰テストを 3 件追加** — 静的ガードでは見えない
  「レンダリング後の引数順 (`--source` が先、corpus 引数が最後)」を
  firebase `fetch-index` / claude-docs `fetch-index` + `search-index` で固定
  (`test_parse_firebase.py` / `test_parse_claude_docs.py`、オフライン fixture のみ)
- コード・テストの docstring / コメントに残っていた内部バックログ ID 9 件を
  汎用表現 (「internal backlog」) に置換
- テスト: 263 → 270 件 green。配線を元に戻す mutation 5 件とヘルパー改名
  mutation 1 件が静的ガードで、配線を戻す mutation 3 件が出力テストで
  それぞれ検出されることを使い捨てコピーで確認 (HTTP 取得なし)

## [0.24.1] - 2026-09-19

### `paths` × `context: fork` の実機計測と、汎用 source 対応のコスト見積りを docs 化

コード挙動の変更なし (docs のみ)。

- **`docs/paths-and-fork-context.md` を追加** — `paths` にマッチするファイルを読んでも
  `context: fork` の SKILL.md 本文は親 context に注入されないことを headless の nested
  セッション 2 本で実測 (Claude Code 2.1.276)。観測できた変化は skill 一覧
  (name + description、3 skill 合計 1,089 文字) の差し替えのみで、fork の自動起動も無い。
  よって「`paths` を絞る / 軽量な非 fork skill に分離する」最適化は**不要**と判定した。
  plugin skill はマッチするファイルが無い環境でも起動時から一覧に載る点、起動時 listing の
  トークン量は stream-json から測れない点を「裏が取れていないこと」として明記
- **`docs/generic-llms-txt-source.md` を追加** — 任意の `llms.txt` サイトを source 登録
  できるようにする案の判断材料。3 parser の共通化率を実測 (各 parser の 81〜83% が
  ローカル定義、6 サブコマンド層は 3 重化して 1,014 行) し、候補サイト 9 件の
  `llms.txt` / `llms-full.txt` の形状を HTTP で実測した。URL を持たない corpus が実在し
  index↔full の join が成立しないため、profile 追加だけでは足りないことを示している
- **README に `researching-claude-docs` の命名メモを追加** — skill 名に `claude` を含めるのは
  意図的で rename しない (公式仕様に skill 名の予約語制約は無く、予約名はフォルダ名
  `synced` のみ。`claude plugin validate` は warning ゼロ)。plugin skill の `name` は起動
  コマンドの末尾セグメントになるため rename は破壊的変更になる
- 過去エントリに残っていた内部バックログ ID の参照を汎用表現に置き換えた

## [0.24.0] - 2026-09-06

### `search` のランキング順を 3 script で統一

**ユーザー可視の並び順変更。** これまで claude-docs は (changelog 除外, index_score, body hits)、
ai-sdk / firebase は (body hits, index_score) で、changelog 除外は claude-docs にしか無かった。
`_common.search_rank_key()` に一本化し、3 script とも
**(changelog / release-notes バケット → 本文 hits 数 → index score → doc_idx)** で並べる。

- claude-docs: index_score と body hits の優先順位を入れ替えた。title に語を含むだけの
  ページより、本文でその話題を扱うページが上に来る (例: "prompt caching" で
  「Tool use with prompt caching」(index 20) が hits の多い本命ページの下へ)。候補集合
  (`--top-n`) は不変で、順序だけが変わる
- ai-sdk / firebase: `--include-changelog-priority` フラグを新設し、changelog /
  release-notes 系タイトルを既定で末尾に回す (`is_low_priority` を `_common` に移設)
- `search-content` は変更なし (claude-docs は従来から同じバケット + hits 順、ai-sdk /
  firebase は fetch 順にストリーム表示する設計のため対象外)
- 検証: 同一 live snapshot で main と比較。claude-docs 7 クエリ中 6 件で順序のみ変化
  (候補集合は同一)、ai-sdk 5 クエリ・firebase 5 クエリは順序不変 (firebase 1 件で候補が
  入れ替わったのは page fetch の成否差で、ランキング変更由来ではない)
- テスト: `search_rank_key` の単体 5 件 + ai-sdk CLI 2 件を追加 (263 tests)。
  SKILL.md 3 本に並び順とフラグを明記

## [0.23.1] - 2026-09-06

### 解析層の P3 バグ 3 件をまとめて修正

いずれも characterization test で「既知の制限」として pin されていたもの。修正前に
同一 live snapshot (code / platform / ai-sdk、2026-09-05〜06 取得) で旧新の全 doc の
sections dump を比較し、3 corpus とも**完全一致** (fence / 境界判定の変更は実データの
区切り・見出し収集に影響しない) を確認したうえで pin を仕様テストに置き換えた。

- **FenceTracker が tilde fence (`~~~`) を認識する**。CommonMark どおり
  「同じ文字で開始長以上の run」だけが閉じる (backtick fence 内の `~~~`、その逆は本文扱い)。
  3 corpus + firebase サンプルページに `~~~` は 0 行
- **`_norm()` の sibilant 複数形規則を語尾ごとに読み替え**。`-ses` / `-zes` は
  silent-e 語根 + `s` (response / case / database / release / size)、`-sses` / `-zzes` /
  `-ches` / `-xes` / `-shes` は硬子音 + `es` (class / match / box / hash) を既定にし、
  頻出の反例 (`aliases` / `statuses` → 硬子音、`caches` → silent-e) を小さな例外表で扱う。
  例外表の単数形 (alias / status) は末尾 `s` を落とさない。3 corpus + index の語彙
  18,155 トークンに対する旧新 diff は 15 語で、13 語が非語→正しい単数形 (responses×64 /
  cases×42 / databases×21 ...)、2 語は旧新とも非語 (hypotheses / docses)。検索出力の
  比較では `caches` クエリのみ変化: 旧版は非語 `cach` が `caching` に偶然部分一致して
  無関係ページ 2 件を拾っていたが、新版は `cache` で本命ページだけを返す
- **ai-sdk の frontmatter 開始判定を厳格化**。`---` 〜 `---` 間の全行が
  YAML 形状 (`key: value` / `- item` / インデント継続 / 空行) かつ `title:` を含む場合
  だけ境界にする。本文の水平線 + `Note:` 散文で doc が割れる偽境界を排除。live ai-sdk
  corpus は修正前後とも 576 docs / untitled 0 で sections dump 一致
- テスト: characterization 3 件を仕様テストに置換し、fence 文字種・長さ・入れ子、
  複数形 fold の双方向、frontmatter の list / 継続行を含む fixture を追加 (256 tests)

## [0.23.0] - 2026-09-05

### 検索結果の `Section:` 行に `URL#anchor` を付与 (claude-docs / firebase)

2026-08 精査で指摘された設計原則 (検索結果は「ソース URL + anchor」を含めるべき) の
未充足を解消。`search` / `search-content` の `Section:` 行は heading_path のみで
anchor が無く、ページ URL もエントリ単位にしか出ないため、引用元を「URL + セクション」
で答える側が anchor を自作して誤る余地があった。

- `_common.py` に `heading_anchor_slug()` (見出しタイトルから GitHub/Mintlify 互換の
  best-effort slug を生成: 小文字化・空白→ハイフン・記号除去) と `section_url_anchor()`
  (URL + 葉見出しタイトルから `  [<url>#<slug>]` を組み立て。当初は heading_path の
  末尾セグメントを rsplit で復元していたが、見出し自体に `/` を含む場合に誤るため
  下記「追い修正」で葉タイトルを直接受け取る形に変更済み) を追加。
  claude-docs / firebase の `search` / `search-content` 計 4 箇所の `Section:` 行に適用。
  `→` ではなく角括弧にしたのは、同じ結果行の直下でスニペットの1行ヒットマーカーとして
  既に `→` を使っており、1 文字に 2 つの意味を持たせないため (`[partial match]` /
  `[before first heading]` の既存アノテーション規約に合わせた)
- anchor は実際にページに描画される見出しそのもの (内部の breadcrumb 表示である
  heading_path 全体ではなく、その葉ノードの見出しタイトル) から生成する。
  同名見出しがページ内に複数ある場合の GitHub/Mintlify 側の `-1`/`-2` 連番までは
  再現しない best-effort であることを 3 SKILL.md に明記
- **firebase は index の生 URL (`.../query-limit.md.txt`、`URL:` 行に表示される raw
  markdown fetch URL) ではなく、`_entry_url_for_match()` (既存の page_ref 一致判定
  ヘルパーを流用) で正規化した人間向けページ URL (`.../query-limit`) を anchor の
  base にする**。プレーンテキスト応答に `#fragment` を付けても解決しないため、
  誤った URL を組み立てて配布しないよう修正前に実機確認した (自己レビューで発見)
- **ai-sdk は対象外**: llms-full.txt に URL 自体が無く anchor を組み立てられないため
  (`researching-ai-sdk` SKILL.md に明記)。解析層 (`split_documents` / URL 抽出) には
  一切手を入れていない — 既存の `doc["source_url"]` / `entry["url"]` を出力整形で
  使っているだけ

回帰テスト 16 件追加 (`test_common.py`: `heading_anchor_slug`/`section_url_anchor` の
fixture テスト 12 件、`test_parse_claude_docs.py`/`test_parse_firebase.py`: `search`/
`search-content` の CLI 統合テスト計 4 件)。

#### 追い修正: 見出しタイトル自体に `/` を含む場合に anchor が誤る問題 (マージ前レビューの指摘)

上記の初回実装は `section_url_anchor(url, heading_path)` が `heading_path.rsplit("/", 1)[-1]`
で葉見出しを復元していたため、見出しタイトル自体が `/` を含む場合 (`## CI/CD` →
`#cd`、`## Read / write data` → `#write-data`) に breadcrumb の区切りと誤認し、
先頭部分を欠落させた anchor を生成していた。

`extract_sections()` が元々保持していた葉タイトル (`title` フィールド、`heading_path`
とは別に見出しテキストそのものを保持) を検索結果 (`_build_section_results()` の
戻り値) にも追加し、`section_url_anchor()` は `heading_path` ではなく `title` を
受け取る形に変更 (rsplit を撤去)。呼び出し側 4 箇所 (claude-docs の `search-content`/
`search`、firebase の `search-content`/`search`) を `r["heading_path"]` → `r["title"]`
に修正。表示用の `Section:` 行の heading_path 表示は変更していない。

回帰テスト 6 件追加 (`test_common.py`: `search_content_in_body` の結果が `title`
フィールドを持つことを固定する fixture テスト 2 件、`test_parse_claude_docs.py`/
`test_parse_firebase.py`: `/` を含む見出しでの `search`/`search-content` CLI 統合
テスト計 4 件)。あわせて既存の `SectionUrlAnchorTest` (`test_common.py`) を新しい
引数契約 (`heading_path` ではなく葉タイトルを渡す) に合わせて更新し、breadcrumb
分割を検証していたケースを本件の回帰ケースに差し替えた。224 → 230 tests。

#### 追い修正: firebase の anchor が DevSite の実際の見出し ID と一致しない問題 (マージ前レビューの指摘)

`heading_anchor_slug()` は GitHub/Mintlify 流 (小文字化・記号除去・空白→ハイフン) の
1 規則しか実装しておらず、claude-docs (Mintlify) には合うが、firebase.google.com は
Google DevSite であり見出し ID の単語結合が `-` ではなく `_` (アンダースコア) である
ため、firebase の anchor は生成できても実際のページ上で解決しなかった。実機確認:
`https://firebase.google.com/docs/firestore/manage-data/add-data` の見出し
「Set a document」は `id="set_a_document"`、「Add a document」は `id="add_a_document"` —
修正前の実装が生成する `#set-a-document` はページ上で解決しない。

`heading_anchor_slug()` / `section_url_anchor()` に `style` 引数を追加し
(`"github"` が既定、既存の出力は不変)、`style="devsite"` は 小文字化 → 記号除去 →
空白連続を `_` 1 つに → 前後の `_` を strip、という規則にした。`parse-firebase.py`
の呼び出し 2 箇所 (`search-content`/`search`) を `style="devsite"` に変更、
`parse-claude-docs.py` の呼び出しは既定 (`"github"`) のまま変更していない。
DevSite が付ける重複回避サフィックス (`-1`/`-2` 相当) や見出しへの独自 ID 指定
(`{#custom-id}` 相当) までは再現しない best-effort である点は変わらず、
`researching-firebase/SKILL.md` の anchor 説明もこの規則に合わせて更新した。

`test_common.py` に `style="devsite"` の fixture テスト 5 件を追加 (`heading_anchor_slug`
4 件 + `section_url_anchor` の style 伝播 1 件)。`test_parse_firebase.py` の既存 CLI
統合テスト 2 件 (`SectionUrlAnchorSlashInTitleIntegrationTest`) は件数を増やさず、
期待値をハイフン結合からアンダースコア結合に更新 (修正前コードでは失敗することを確認
済み)。230 → 235 tests。

### テストを 1 件だけ指定して実行できない問題を修正 (共有ヘルパーが解決されない)

`scripts/tests/` 配下の共有ヘルパー `_loader` をトップレベル import (副作用専用) で
読み込んでいたため、`python3 -m unittest discover scripts/tests` (ディレクトリ探索)
は通るが、`python3 -m unittest scripts.tests.test_x.Class.method` や
`pytest scripts/tests/test_x.py::Class::method` (モジュールパス指定) は
`ModuleNotFoundError: No module named '_loader'` になっていた (内部バックログで
6 plugin 横断の共通症状として追跡)。

`scripts/tests/__init__.py` (既存は空) に `scripts/tests/` を sys.path へ追加する
初期化コードを追加。呼び出し側 (CI / README の実行手順) は一切変更していない。
README にクラス単位・メソッド単位で 1 件だけ指定する実行例を追記。

回帰テスト 3 件追加 (`test_single_test_invocation.py`: unittest 単体クラス/メソッド指定
+ pytest node id 指定をサブプロセスで実際に実行し確認)。

### plugin manifest の description を日本語に統一

6 plugin 中 llms-docs だけ英語のままだった `plugin.json` の `description` を、
`marketplace.json` 側の既存エントリと同じ日本語表記に統一した。

### 検証

`claude plugin validate plugins/llms-docs` warning 0。230 tests, all green
(前回 205 + 上記 19 + 追い修正分 6)。
- `search` サブコマンドの Section 行 anchor は、index の raw URL (`.md` 付き fetch 形) ではなく
  `Source:` 行と同じ正規形 (`normalize_doc_url`) に付ける。raw 形に `#fragment` を付けても
  ページ上で解決しないため (マージ前レビューの指摘)。表示用の `URL:` 行は従来どおり
- anchor の slug は見出しの **レンダリング後テキスト** から作る: `[text](url)` は text、
  `![alt](src)` は alt に置き換え、HTML タグ除去・実体参照のデコード・強調/コード記号の
  除去を先に行う。生の Markdown をそのまま slug 化すると link 先 URL が混入していた
  (マージ前レビューの指摘)
- 参照形式リンク (`[text][ref]` / `[text][]`) と脚注マーカー (`[^1]`) も slug 前に正規化する。
  正規化する記法の一覧と「それ以外は best-effort」を各 SKILL.md に明記 (マージ前レビューの指摘)

## [0.22.2] - 2026-09-05

### platform source の検索停止を修正 — 上流 llms-full.txt の YAML frontmatter 区切りに追従

2026-08 以降 platform.claude.com の llms-full.txt は各ページが `# Title` + `URL:` ではなく
YAML frontmatter (`---` / `title:` / `url:` / `description:` / `---`) で始まり、本文に H1 を
持たない。H1 区切りの `split_documents` はこれを ~300 個の URL 無し断片に裂いていたため
index↔full-text の join rate が 0% (0/699) になり、`search --source platform` と
`--source both` が exit 2 で常に失敗していた (`search-content` / `sections` は動くが
`sections` は URL 無し・見出し 0 件の断片を返す状態)。

- `split_documents` に frontmatter 区切りの splitter を追加し、H1 splitter と両方走らせて
  **source URL を持つページが多い方を採用** する自動判定にした (同数なら従来の H1)。
  source 名でのハードコードではなく joinable 件数で選ぶため、H1 コーパス内の frontmatter
  例示や、frontmatter コーパス内の未フェンス `# comment` (H1 に見える) に引きずられない
- frontmatter 区切りでは、上流がページ間に挟むナビ用の見出し (`## Messages` /
  `### First steps` 等、本文を持たない末尾見出し) を前ページの body から取り除く
  (56 ページで `sections` に偽の見出しが出ていた)
- DoD (旧新コーパス diff): 同一 live snapshot (2026-09-05 取得) を旧版と修正版に流し、
  code source は doc 一覧・`fetch-index` / `search` / `search-content` / `sections` /
  `content` の出力が完全一致、platform source は 699/699 join (0% → 100%) で全コマンド
  exit 0 を確認
- 回帰テスト 8 件追加 (splitter 単体 6 + platform fixture の CLI 2)。213 tests, all green
- SKILL.md の platform 規模表記を実測値 (~699p / 40MB) に更新

## [0.22.1] - 2026-08-28

### 新規追加した --file が follow-up hint から脱落し別ドキュメントを指す事故を修正 (0.22.0 の追いコミット)

Codex R1指摘2件 (P1)。0.22.0 で claude-docs の `search` と ai-sdk の `fetch-index` に
`--file` を新規追加したが、実行後に表示される `Next: ...` の follow-up ヒントが `--file` を
含めておらず、そのヒントをそのまま実行すると **デフォルトのキャッシュ済みcorpusを再ロードし、
同じ番号 (page_ref/doc_idx) が別ドキュメントを指してしまう** (`corpus_hint_args` はまさに
この事故を防ぐために既に存在するヘルパーだが、新設した2箇所で呼び忘れていた)。

- claude-docs `search` (Codex指摘) / ai-sdk `fetch-index` (Codex指摘) を修正
- 修正のついでに同一パターンを全 `next_hint()` 呼び出しに対して監査した結果、
  **既存の (今回新規追加ではない) `--file` 対応コマンドにも同じ配線漏れが計6箇所** 見つかった:
  claude-docs の `search-content` / `sections`、ai-sdk の `sections` / `search-index` /
  `search-content` / `search`。これらは今回のPRの新規機能ではなく以前からのバグだが、
  同一ファイル内で同一パターンの指摘2件を直すのに隣の同型バグを放置するのは不自然なため
  合わせて修正した

回帰テスト4件追加 (`--file` 指定時に follow-up hint が `--file` を含むことを確認)。
既存の golden output テスト1件 (`test_sections_full_output_is_pinned`) は非デフォルト
`--cache-dir` を使っており、修正後は正しく `--cache-dir` がヒントに含まれるため期待値を更新。
205 tests, all green。

## [0.22.0] - 2026-08-28

### 3 script間のフラグ名・placeholder不統一を解消 (ランキング順の統一は別途)

2026-08 精査で指摘された「3 scriptで引数・placeholderが統一されていない」不整合を、
挙動を変えない範囲 (追加的な変更のみ) で解消。ランキング順の統一 (index_score優先 vs
body-hits優先 + changelog除外の扱い) はユーザー可視の出力順が変わる別種の変更のため、
今回は対象外とし別PRで扱う。

- **`--top-n` に統一**: claude-docs の `search` だけ `--index-limit` という別名だった。
  `--top-n` を正式名にし、`--index-limit` は非表示 (`--help` に出ない) だが引き続き動作する
  hidden alias として残した (既存の呼び出しを壊さないため)。`skills/researching-claude-docs/SKILL.md`
  の記載も追従
- **`--max-snippet-chars` を `_common.add_max_snippet_chars_arg` に集約**: ai-sdk・firebase の
  `search-content` にこのフラグが存在せず、スニペットが無制限に出力されていた
  (`search` にはあった)。共通ヘルパーを新設し、claude-docs/ai-sdk/firebase の `search` /
  `search-content` 計6箇所全てで使うよう統一。ai-sdk・firebase の `cmd_search_content` は
  `search_content_in_body` 呼び出しに `max_snippet_chars` を渡していなかった配線漏れも解消
- **`--file` を欠けていた箇所に追加**: ai-sdk の `fetch-index` (`_load_docs` は元々 `file_arg`
  を汎用サポートしていたが、`fetch-index` だけ `None` 固定で呼んでいた) と claude-docs の
  `search` (Phase 2 の llms-full.txt 読み込みを `_load_full_txt` 経由に変更し `--file` を反映)。
  claude-docs の `search` は `--source both` と `--file` の組み合わせ (どのファイルが「両方」に
  対応するか一意に決まらない) を明示的にエラーにする
- **placeholder を `<page_ref>` に統一 — チケット原案の `<doc_idx>` から変更**: 実装を確認した
  結果、`page_ref` は3 script共通で「整数 index / URL slug / 完全URL」を受け付ける実際の
  argparse引数名であり、`<doc_idx>` (search結果の `[N]` に表示される値を指す語) をヒント文言に
  使うと非整数の入力形態を誤って排除して見える。ai-sdk・firebaseの `next_hint()` は元々
  `<page_ref>` で統一済みだったため、claude-docs側の4箇所 (`<doc_index>` という3つ目の綴り) を
  それに合わせた。`<doc_idx>` は「search結果の `[N]` の値」を指す語として文書内では引き続き使う
- 不要になっていた未使用ヘルパー `_common.add_doc_index_arg` (呼び出し箇所0件) を削除

回帰テスト11件追加 (claude-docs: `--top-n`/`--index-limit` alias 4件 + `--file` 2件、
ai-sdk: `fetch-index --file` 1件 + `--max-snippet-chars` 2件、firebase:
`--max-snippet-chars` 2件)。203 tests, all green。`claude plugin validate` warning 0。

## [0.21.7] - 2026-08-28

### リダイレクト経由の304誤信頼を構造的に根絶: conditionalヘッダーをredirect時に剥がす (0.21.6 の追いコミット)

Codex R6指摘1件 (P2)。0.21.6の修正 (`resp.url != url` チェック) は200成功パスのみをカバーしており、
既存のsidecarが**リダイレクトが始まる前の正当なvalidator**を持っているケースでは、そのvalidatorが
リダイレクト先に転送されて偶然304を引き当てる可能性を防げていなかった。304のレスポンスは
`e.url` (最終到達URL) を持つことを実機確認したが、advisor相談のうえ「304分岐にもチェックを
追加する」対症療法ではなく、**根本原因 (conditionalヘッダーがredirectで転送されること自体)** を
断つ方向に修正した。

- `urllib.request.HTTPRedirectHandler` を継承した `_NoValidatorRedirectHandler` を追加し、
  `redirect_request()` でリダイレクト後のリクエストから `If-None-Match`/`If-Modified-Since` を
  剥がすようにした。`urllib.request.install_opener()` でプロセス全体のデフォルトopenerとして
  組み込むため、`fetch_url`側は従来どおり `urllib.request.urlopen()` を呼ぶだけで自動的に適用される
  (各`parse-*.py`は単機能プロセスとして実行されるため、プロセス全体への副作用も安全)
- これによりconditionalヘッダーがリダイレクト先に到達すること自体が無くなり、304分岐での
  誤信頼は構造的に発生し得なくなった。0.21.6で追加した `resp.url != url` チェック (200パス側) は
  多重防御として維持: 仮に将来このredirect handlerが外れても、リダイレクト越しに得たvalidatorを
  保存しない側で二重に守る

回帰テスト2件追加。実際の(モックしていない) `HTTPRedirectHandler.redirect_request()` 呼び出しで
ヘッダーが剥がれることと、`_NoValidatorRedirectHandler` がプロセスのデフォルトopenerに実際に
組み込まれていることを検証 (`test_fetch_and_cache.py`、192 tests, all green)。

## [0.21.6] - 2026-08-28

### リダイレクトを跨いだ場合にetag/last_modifiedを保存しないよう修正 (0.21.5 の追いコミット)

Codex R5指摘1件 (P2)。これまでの4ラウンドとは異なるカテゴリの指摘 (sidecarの検証ではなく
リダイレクト時のHTTPセマンティクスの正しさ)。

- **設定URLがリダイレクトする場合、`urllib.request.HTTPRedirectHandler` がconditionalヘッダー
  (`If-None-Match`/`If-Modified-Since`) を含む元リクエストのヘッダーをリダイレクト先にそのまま
  転送することを実機確認**: リダイレクト先が後で変わった場合、旧リダイレクト先向けのvalidatorが
  新しいリダイレクト先に送られてしまい、新リダイレクト先の`Last-Modified`がたまたま条件を満たすと
  304が返り、実際には別サーバーの別コンテンツであるにもかかわらず旧bodyを`--max-age`ごとに
  保持し続けてしまう。`resp.url` (urllibがリダイレクト追跡後の最終URLをセットする) と要求元の
  `url` を比較し、一致しない (=リダイレクトが発生した) fetchでは`etag`/`last_modified`を
  sidecarに保存しないよう修正。`content_hash`はサーバーに送信されないため引き続き保存する

回帰テスト1件追加。`If-None-Match`が実際に別ホストへのリダイレクトを跨いで転送されることを
`httpbin.org`への実リクエストで確認したうえで実装 (`test_fetch_and_cache.py`、190 tests,
all green)。

## [0.21.5] - 2026-08-28

### sidecarのstring validatorがHTTPヘッダーとして不正な場合の生tracebackを構造的に修正 (0.21.4 の追いコミット)

Codex R4指摘1件 (P2)。0.21.2〜0.21.4は「sidecarの値が期待した型/構造か」を`_load_fetch_meta`側で
個別にguardする対応を3ラウンド続けたが、今回の指摘は「型はstringだが中身がHTTPヘッダーとして不正
(改行を含む＝ヘッダーインジェクション、Latin-1範囲外の文字を含む)」というケースで、`_load_fetch_meta`
の型チェックでは列挙しきれない。advisorとの相談を経て、個別guardを積み増す方針ではなく、実際に
送信を試みる`urllib.request.urlopen`呼び出し自体を`ValueError`込みで捕捉する構造的な修正に切り替えた
(`UnicodeEncodeError`は`ValueError`のサブクラスであることを実機確認済み)。

- **既存の例外捕捉タプルに `ValueError` を追加**。try節内で唯一 `ValueError` を送出しうる箇所
  (`int(content_length)` の変換) は既に内側の try/except で個別に捕捉・無害化されており、
  この追加が意図しない挙動を隠す経路にならないことを確認済み
- `_load_fetch_meta` の型guard (0.21.2〜0.21.4) は**早期リジェクトの最適化**として維持: 不正な
  sidecarをネットワーク往復の前に弾く。今回追加した `ValueError` 捕捉は**その guard が列挙し
  きれない残り全部に対するbackstop** — 将来また新しいHTTPヘッダー制約が見つかっても、個別対応
  なしでこの1箇所が拾う

回帰テスト2件追加 (`test_fetch_and_cache.py`)。実際の (接続はしない) `http.client.putheader()`
を経由させて本物の `ValueError`/`UnicodeEncodeError` を発生させる方式で検証しており、将来の
Python側の仕様変更にも追従する。189 tests, all green。

## [0.21.4] - 2026-08-28

### `_load_fetch_meta` の型チェックに `content_hash` を追加し3フィールドを一貫させる (0.21.3 の追いコミット)

R3修正後の自主監査 (advisor起点、Codexの新規指摘ではない)。`etag`/`last_modified` のみ
非string値を弾いていたが `content_hash` は対象外だった。非string content_hashは
現在のファイルhash (常にstring) と一致し得ないため実害はないが、「このsidecarの値は
全てstring」という契約を`_load_fetch_meta`が一貫して保証するよう `content_hash` も
チェック対象に追加。あわせて以下2点を実機確認し、追加修正が不要と判断:

- `gzip.BadGzipFile` (非gzipボディにgzipヘッダーが付いていた場合の例外) は `OSError`
  を継承しており、既存の例外捕捉タプルで既にカバー済み
- `email.message.Message.get()` は重複ヘッダーがあっても常に先頭の値を単一のstringで
  返す (`get_all()` と異なりリストにはならない) ため、`resp.headers.get("ETag")` /
  `get("Last-Modified")` が非string値を返すケースは無い

回帰テスト1件追加 (`test_fetch_and_cache.py`、187 tests, all green)。

## [0.21.3] - 2026-08-28

### sidecarのetag/last_modifiedが非string値だとTypeErrorで生tracebackになるバグを修正 (0.21.2 の追いコミット)

Codex R3指摘1件 (P2)。

- **手編集・破損・将来のフォーマット変更などで sidecar の `etag`/`last_modified` が truthyな非string値
  (list/dict等) になっていた場合、content_hashが一致してさえいれば、その値がそのままリクエスト
  ヘッダーに渡っていた**: `int` は `http.client.putheader` が黙って `str()` 変換するため実害はないが、
  list/dict等は `putheader` 内部の `bytes.join()` が `TypeError` を投げ、documented なstale-cache
  フォールバックを迂回して生tracebackになることを実機確認。`_load_fetch_meta` に型チェックを追加し、
  `etag`/`last_modified` が存在するのにstringでない場合はsidecar全体を `{}` (無効) 扱いにするよう修正

回帰テスト1件追加 (`test_fetch_and_cache.py`、186 tests, all green)。

## [0.21.2] - 2026-08-28

### 304応答後のmtime更新失敗が生tracebackになるバグを修正 (0.21.1 の追いコミット)

Codex R2指摘1件 (P2)。

- **304ハンドラ内の `os.utime()` が投げる `OSError` が未捕捉だった**: 読み取り専用ファイルシステム・
  キャッシュファイルの並行削除・所有者変更などで `os.utime()` が失敗すると、この呼び出しは
  `except HTTPError` ブロックの内側で実行されるため、兄弟の `except (..., OSError, ...)` では
  捕捉できない (兄弟except節はtryブロックのみを対象とし、他のexcept節内の例外は対象外)。
  条件付きGET自体は成功しているにもかかわらず、生tracebackで終了していた。
  `os.utime()` を個別のtry/exceptで囲み、失敗時は他の失敗経路と同じ `_handle_fetch_failure`
  に流してstale cacheへフォールバックするよう修正

回帰テスト1件追加 (`test_fetch_and_cache.py`、185 tests, all green)。

## [0.21.1] - 2026-08-28

### 破損gzipストリームの未捕捉例外 + body/sidecarの非atomicなペア書き込みによる整合性崩れを修正 (0.21.0 の追いコミット)

Codex R1指摘2件 (P2)。

- **`gzip.decompress` が投げる `EOFError`/`zlib.error` が既存の例外捕捉範囲外だった**:
  破損・切り詰められたgzipストリームは `Content-Length` 不一致では検知できないケースがあり、
  これらの例外は既存の `(URLError, OSError, HTTPException)` に含まれず生tracebackとして
  露出していた。例外捕捉タプルに `EOFError, zlib.error` を追加
- **body書き込みとsidecar書き込みが別々のatomic writeで、ペアとしては非atomicだった**:
  同一の期限切れキャッシュを2プロセスが並行して再取得し、かつ2つのレスポンスの間で上流の内容が
  変わっていた場合、それぞれ独立にatomicな書き込みが競合して「片方のbody + もう片方のETag」の
  ような組み合わせで保存され得る。次回の条件付きGETがこの不整合なETagで304を受け取ると、実際の
  bodyとは対応しない304を「有効」と誤認し、誤ったbodyをさらに1 `--max-age` 分保持し続けてしまう。
  `<cache>.meta.json` に書き込み時点のbodyの `content_hash` (sha256) を追加保存し、条件付き
  ヘッダーを送る前にキャッシュファイルの現在のbytesのhashと突き合わせるよう修正。不一致なら
  条件ヘッダーを送らず無条件GETにフォールバックし、body・sidecarを揃って再書き込みして不整合を解消する。
  この突き合わせは `--max-age` 超過ごとにキャッシュファイル全体を読んでhash化するコストを追加するが、
  実測では24MB (platformページ相当の上限規模) のsha256計算が約7ms (`hashlib.sha256`、Python 3標準)
  であり、ネットワークI/Oが支配的な処理全体において無視できる

回帰テスト5件追加・既存3件をcontent_hash込みのfixtureに更新、既存1件にsidecar自己修復の検証を追加
(`test_fetch_and_cache.py`、184 tests, all green)。

## [0.21.0] - 2026-08-28

### HTTP取得にgzip圧縮転送 + 条件付きGET (ETag/Last-Modified) を追加し、無条件の全量再取得を削減

`fetch_url` は `Accept-Encoding` を送らず (非圧縮転送)、ETag/Last-Modifiedも保存しないため、
`--max-age` 超過時は内容が同じでも常に全量GETしていた。platformページ (text, ~23.8MB) はgzipで
1/4〜1/5に縮小できる見込みで、再取得の遅さはfork subagentの応答遅延=離脱要因になっていた。

- `Accept-Encoding: gzip` を常時送信。`Content-Encoding: gzip` の応答は `gzip.decompress` (stdlib)
  で展開してからキャッシュに書き込む (`urllib`は自動展開しないため)。`Content-Length` 検証は
  展開前の圧縮バイト数に対して行う (このヘッダーは転送サイズ=圧縮後サイズを表すため)
- `<cache>.meta.json` サイドカーに `ETag`/`Last-Modified` を保存。`--max-age` 超過時の再取得は
  `If-None-Match`/`If-Modified-Since` 付きの条件付きGETを送り、`304 Not Modified` (urllibは
  `HTTPError(code=304)` として送出、通常のレスポンスとしては返らない) ならボディ再取得・
  キャッシュ書き込みをせず `os.utime` でmtimeだけ更新 (`--max-age` の時計をリセット)。
  サイドカーが無い既存キャッシュ (この機能追加以前に書かれたもの) は条件ヘッダー無しの
  無条件GETにフォールバックする。304以外のHTTPエラー (404/500等) は既存のstale-serve/exit/raise
  と同じ扱い
- サイドカーは応答が両ヘッダーとも送らなかった場合も (空で) 上書きする。前回分のETag等が
  古いまま残り、サーバーが対応をやめた後も送り続けてしまう事故を防ぐため

回帰テスト12件追加 (`test_fetch_and_cache.py`、181 tests, all green)。

## [0.20.1] - 2026-08-28

### `search-content` の全ページスキャンが全fetch完了を待ってから結果を出す barrier になっていた問題を修正 (0.20.0 の追いコミット)

Codex R1 指摘 (P2)。0.20.0 で `search-content`/`search` 共通で `_fetch_pages_concurrently`
(ThreadPoolExecutor) を使うようにしたが、`--page-ref` 省略時 (index 全体、最大 ~7000件) は
全ページの fetch が完了するまで `cmd_search_content` が何も出力しないbarrierになっていた。
8並列・per-page timeout 30sの構成では、dead linkが33件混ざるだけで最低5波 (約150秒) かかり、
本来の修正目的だった「Bash toolの既定120秒timeoutでkillされる」を形を変えて再現してしまう。

`search-content` は逐次fetch (`raise_on_error=True` + 1件ずつskip) に戻し、元の実装同様
結果をfetchの進行に合わせてstreamingで出力するよう修正。並列化は境界が明確な `search`
(`--top-n`, 既定5) 側のみ維持する。

169 tests, all green (テスト内容の変更なし、既存のskipテストが引き続き通ることを確認)。

## [0.20.0] - 2026-08-28

### firebase の `search`/`search-content`: 候補ページ1件のHTTP失敗で全体がexit 1する問題を修正

`parse-firebase.py` の `search`/`search-content` は候補ページを `_fetch_page` で逐次取得しており、
`fetch_url` は取得失敗時 (キャッシュ無し) に即 `sys.exit(1)` していた。~7000件のindexにdead linkが
1件混ざるだけで、cache済みの他ページのhitsも出さずにコマンド全体が失敗していた。逐次取得のため
`timeout 120s × 候補数` が最悪ケースとなり、Bash toolの既定120sタイムアウトを超えてkillされる
こともあった。

- `_common.fetch_url()` に `raise_on_error: bool = False` を追加。`True` のとき、キャッシュが無く
  取得も失敗した場合は `sys.exit(1)` の代わりに新設の `FetchError` (url / cause を保持) を送出する。
  デフォルト (`False`) は既存の挙動を維持 (claude-docs/ai-sdkの単一index/full-text取得はこれまで通り
  fail-fastが適切なため変更しない)
- `parse-firebase.py` に `_fetch_pages_concurrently()` を追加。`concurrent.futures.ThreadPoolExecutor`
  (stdlib, 最大8並列) で候補ページを並列取得し、失敗したページは `(skip: fetch failed <url>: <error>)`
  をstderrに出して読み飛ばし、残りの候補で検索を継続する。per-page timeoutは120s→30sに短縮
  (逐次実行が前提だった120sは並列化後は長すぎる)。出力順は取得完了順に依存させず、元のindex順を
  維持したまま結果を表示する (golden出力テストとの互換性のため)
- `search`/`search-content` の末尾に `(N pages skipped — fetch failed, see stderr)` を追加
  (N > 0のときのみ表示)
- 3 SKILL.md のうち researching-firebase の失敗時対処表に、単一ページ取得 (`content`/`sections`) と
  複数ページ横断 (`search`/`search-content`) の失敗時挙動が異なる点を分けて追記。metadata version を
  patch bump: researching-firebase 2.1.5 → 2.1.6

回帰テスト4件追加 (`test_fetch_and_cache.py` 2件: `raise_on_error=True` でのFetchError送出 /
stale-serveがraise_on_errorの影響を受けないことの確認、`test_parse_firebase.py` 2件:
`search`/`search-content` それぞれでdead pageをskipしつつ生存ページのhitsを報告することの確認。
169 tests, all green)。

## [0.19.0] - 2026-08-27

### SessionStart hook: `resume` での再発火・スキル参照の分かりにくさを修正

`hooks/hooks.json` の `SessionStart` に `matcher` が無く、`resume`
(セッション再開) や `fork` でも毎回メッセージが出ていた。実際に
促したいのは「新しい会話状況になった」タイミング (`startup`/`clear`/`compact`)
のみで、`resume` は直前セッションの続きなので不要、`fork` も親から
状況が引き継がれるため同様。`matcher: "startup|clear|compact"` を追加して
両方を除外した。

あわせて printf メッセージが「researching-claude-docs」等のスキル名だけを
挙げており `Skill` ツールで起動する対象だと分かりにくかったため、
`Skill: llms-docs:researching-claude-docs` の形式に統一し、文末を
「Skill ツールで起動」に変更した。

### README: `search-content` の soft-AND フォールバックが未記載だった問題を修正

`search-content` の説明が「AND 検索、OR ではない」とだけ書かれており、
完全 AND が 0 件のとき自動でキーワード過半数一致にフォールバックする
既存の soft-AND 挙動 (`[partial match]` 表示) が記載から漏れていた。
フォールバック条件と `[partial match]` 表示を追記。

### SKILL.md: 禁止事項の明文化 + trigger word の誤爆防止 + 陳腐化した記述の修正

3 SKILL とも `allowed-tools` に Read/Bash があるため、段階的絞り込み
(`search`/`search-content`/`content` 等) を迂回してキャッシュファイルに
直接 `grep`/`cat`/行番号 Read することが技術的には可能だった。迂回は
全文読み込み相当になり進捗開示の設計意図に反するため、「禁止事項」表を
3 SKILL 共通で新設し、迂回パターンと正しい代替コマンドを明記した。

- **researching-claude-docs**: trigger word の `"effort"` / `"arguments"` /
  `"paths"` は汎用語すぎて無関係な会話でも誤発火しうるため、
  `"skill frontmatter effort"` / `"slash command arguments"` /
  `"skill frontmatter paths"` に具体化。あわせて `--source both` の説明
  「並列検索」が実装 (逐次実行) と食い違っていたため「順に検索」に修正
- **researching-ai-sdk**: trigger word の `"tool"` / `"tools"` /
  `"embed"` / `"embedMany"` / `"provider"` も同様に汎用語すぎるため
  `"AI SDK tool()"` / `"tool calling in AI SDK"` / `"embed()/embedMany()"` /
  `"@ai-sdk provider"` に具体化。`page_ref` の説明が「3 形式」と書かれて
  いたが ai-sdk の llms-full.txt は URL を持たないため実際は整数
  index とタイトル部分一致の「2 形式」のみだった (URL/slug を受け付けるのは
  claude-docs/firebase側) — 記載を修正。`--file` の説明が「すべての
  サブコマンドで」となっていたが `fetch-index` に `--file` 引数は無い
  (常に `--cache-dir` 側を使う) ため、対象範囲を明記
- **researching-ai-sdk/references/llms-txt-structure.md**: doc_index の
  数値範囲表 (`0-5` 等) が 0.14.0 以前の llms-full.txt 構造に基づくもので
  既に実態と乖離していた。今後も上流更新のたびに陳腐化するため、
  数値範囲を削除しカテゴリ名のみの一覧に置き換え、最新の割り当ては
  `fetch-index --compact` / `search` で確認する旨を追記した

metadata version を patch bump:
researching-claude-docs 3.4.4 → 3.4.5 / researching-ai-sdk 3.3.5 → 3.3.6 /
researching-firebase 2.1.4 → 2.1.5

## [0.18.4] - 2026-08-28

### silent-e複数形 (Responses/Releases/Databases/Caches) の誤stem化を既知の限界として明文化 (未修正)

Codex R4 で `_norm()` の sibilant-suffix 規則 (`ses`/`xes`/`zes`/`ches`/`shes`
終わりの語から2文字strip) が silent-e語根の複数形も誤って2文字stripしてしまう
指摘を受けた (`Responses`→`respons`, `Caches`→`cach` 等、単数キーワードは
末尾`e`を保持するため一致しなくなる)。別branch (`_common.py` の並行コピー)
と同一の指摘のため、同じ判断をこちらにも適用する。

調査の結果、これは文字パターンだけでは解決不可能な曖昧性と判断した:
`caches`(cache+s, silent-e語根) と `matches`(match+es, 硬子音語根) は
末尾が完全に同形で、辞書 (語根リスト) か本物のstemmerなしに文字列だけからは
判別できない。既存テストはこの硬子音側の挙動を一切pinしていなかったため
安全側 (どちらの挙動も壊さない) を優先し、現状挙動をcharacterization test
として明文化するに留めた。修正は内部バックログで追跡する。

回帰テスト1件追加 (`test_common.py`、163 tests, all green)。

## [0.18.3] - 2026-08-28

### レビュー指摘4件を修正 + 別branchで先に直した2件をこの `_common.py` にも適用 (0.18.2 の追いコミット)

- **絞り込みヒントに含める `--file`/`--cache-dir` がshell quoteされていなかった**:
  値をコピー&ペースト実行可能なシェルコマンド行にそのまま埋め込んでいたため、
  空白やシェル特殊文字を含むパスだとコマンドが分裂・意図しないシェル展開を
  起こしていた。`shlex.quote()`で両方の値をquoteするよう修正
- **絞り込みヒントが非既定の `--max-age` を引き継いでいなかった**: 意図的に
  7日デフォルトより古いキャッシュを許容していても、ヒントどおりに追いコマンドを
  打つと既定のmax-ageに戻り再取得が起きてしまう。`corpus_hint_args()`に
  `--max-age`の伝播を追加 (`--file`指定時は`--cache-dir`と同様に無関係になるため
  含めない)
- **`truncate_content`の安全な境界が見つからない場合、生スライスにfallbackしていた**:
  1行目単体で既にmax_charsを超える等の縮退ケースで、本来防ぐべき「境界を跨いだ
  切り詰め」を結局再現していた。安全な境界が無い場合は本文を一切出さず切り詰め
  通知のみを返すよう修正 (常に整形済み)
- **別branchで先に修正済みだった2件をこの`_common.py`のコピーにも反映**:
  `score_entry`の正規化空文字列キーワード除外・`_norm`の頭字語(mixed case)
  判定。分岐が異なるbranchで並行開発していたため、このコピーには未反映のまま
  残っていた

回帰テスト15件追加 (`test_common.py`、162 tests, all green)。

## [0.18.2] - 2026-08-27

### `fetch-index`/`search-index`のslug衝突・`content`切り詰めのMarkdown境界破壊・絞り込みヒントの corpus 選択欠落 (0.18.1 の追いコミット)

- **URL末尾が同じ複数ページで slug が衝突していた**: `.../hooks` と
  `.../agent-sdk/hooks` のように最後のパス要素だけが一致する2ページは、
  従来どちらも `[hooks]` と表示されており、その値を `sections`/`content` に
  そのまま渡すと `_resolve_page_ref` 自身の曖昧slugエラーで弾かれ、
  フォールバック参照として機能しなかった。`_build_unique_slugs()` を追加し、
  全ページの中で一意になるまでパス要素を後ろから伸ばして (`hooks` →
  `agent-sdk/hooks` 等) 表示するよう修正 (claude-docsの`fetch-index`/
  `search-index`のみ該当。他2 scriptはこの参照形式を使わない)
- **`--max-chars` の切り詰めが生の文字数スライスで、コードフェンス/表の
  途中で切れることがあった**: `truncate_content()` を行単位の走査に変更し、
  `FenceTracker` が閉じておりかつ表の行でもない、直近の安全な行境界まで
  戻ってから切り詰めるよう修正 (安全な境界が `max_chars` 未満になっても、
  フェンス/表を最後まで含めて `max_chars` を超えるよりは安全側に倒す設計)
- **`--max-chars` の絞り込みヒント / `sections`のサブセクション追いヒントが
  `--file`/`--cache-dir` を引き継いでいなかった**: 非既定の corpus 選択で
  実行した際、ヒント通りにフォローアップコマンドを打つと既定の corpus に
  フォールバックし、同じ番号が別のドキュメントを指す事故があった。
  `corpus_hint_args()` を追加し3 script共通で伝播するよう修正
  (`--file`と`--cache-dir`は排他 — `_load_docs`/`_load_full_txt`は`--file`
  指定時`cache_dir`を一切参照しないため、両方を出すと誤解を招く。
  `--file`があれば`--cache-dir`は出さない)

回帰テスト12件追加 (`test_common.py` 9件、`test_parse_claude_docs.py` 2件、
`test_parse_ai_sdk.py` 1件、既存golden出力テスト2件を新挙動に更新。
147 tests, all green)。

## [0.18.1] - 2026-08-27

### doc_idx 表示のレビュー指摘 1 件 + `sections` のドキュメント不整合 1 件を修正 (0.18.0 の追いコミット)

- **`fetch-index`/`search-index` が期限切れの llms-full.txt キャッシュからも doc_idx を join していた**:
  `--max-age` を過ぎたキャッシュは、後続の `sections`/`content` 呼び出しが実際に
  再取得する対象。再取得後は上流の並び替え/追加で doc_idx が変わり得るため、
  期限切れキャッシュとの join は「これから置き換わる番号」を表示する形になり、
  この機能が防ぐはずだった番号ズレを再現してしまっていた。`_load_url_to_idx_if_cached`
  に `max_age` を渡し、`fetch_url` 自身の再取得判定 (`age >= max_age`) と同じ基準で
  「未キャッシュ」と同様 slug 表示にフォールバックするよう修正
- **`sections` が (3 script 共通で) 生の見出しタイトルを表示しており、ネストした
  同名見出しが区別できなかった**: SKILL.md は `sections`/`search`/`content` の
  出力を「そのまま `content` の heading_path にコピーしてよい」と案内しているが、
  `sections` は完全パスではなく末尾のタイトルのみ (例: 2 つの `## Client`/
  `## Server` 配下にそれぞれ `### Examples` があると両方とも `Examples` とだけ
  表示) を出力していたため、コピーした値が `content` の完全一致ではなく部分一致
  (曖昧チェック対象) に落ちてしまうことがあった。`format_heading_path_for_display`
  (search 系が既に使っている表示関数) を再利用し、3 script 全ての `sections` で
  完全な heading_path を表示するよう修正 (トップレベル見出しは従来どおり
  タイトル単体と同じ表示になるため、既存の golden output テストへの影響は無い)

回帰テスト 5 件追加 (`test_parse_claude_docs.py` 3 件、`test_parse_ai_sdk.py` 1 件、
`test_parse_firebase.py` 1 件、135 tests, all green)。

## [0.18.0] - 2026-08-27

### `fetch-index` / `search-index`: llms.txt の一覧位置を doc_idx として表示していた問題を修正

`fetch-index` の `[N]` と `search-index` の `[idx]` は llms.txt の**一覧内の位置**
をそのまま表示していたが、`sections`/`content` は llms-full.txt の doc_idx を
期待する — 2 つのファイルの並び順が一致しない限り (上流が並び替え/追加した
時点で崩れる)、表示された番号をそのまま渡すと**別のページが開く**。

- llms-full.txt が既にキャッシュ済みなら URL join で正しい doc_idx を表示、
  未キャッシュなら (このためだけに数十 MB の llms-full.txt を fetch すると
  fetch-index が「軽量なフォールバック」でなくなるため) 代わりに URL slug を
  `[slug]` として表示し、`Next: sections <slug>` に変更する
  (slug も `sections`/`content` の有効な入力形式)
- `search-index` にあった「番号がずれるかもしれない」という無条件の注意書きは
  削除し、未キャッシュ時のみ表示する条件付きの Note に置き換えた
  (キャッシュ済みなら実際に正しいので注意書き自体が不要)
- `fetch-index` の variant グループ表示 (`Batches (Python)`/`Batches (Go)` 等)
  も同じ理由で `[0-1]` のような一覧内レンジ表示をやめ、variant ごとに
  `Python [ref]` の形式にした

### `content`: 出力サイズ上限が無く長いページで末尾のヒントが不可視化する問題を修正

`content` の出力に上限が無く、Platform ページ (平均 ~38KB) 等では Bash tool の
~30KB inline 表示上限を超えて別ファイルに退避され、先頭 2KB しか見えなくなる。
本文末尾にしか出していなかったサブセクション一覧 / `Next:` ヒントがこの状態で
不可視になり、`heading_path` を省略した 2 手目の深掘りができなくなっていた。

- `--max-chars` (既定 24000、`0` で無制限) を 3 script の `content` に追加。
  超過時は `... (N chars truncated; narrow with <script> content <ref>
  "<heading_path>")` を出す
- サブセクション一覧 + `Next:` ヒントを **metadata header 直後 (本文の前)
  にも** 出力するよう変更 (末尾には従来どおり出力、前後の二重掲載)。
  `--max-chars 0` 等で本文が長くても、前側のヒントは常に生き残る

### ai-sdk / firebase の `content` にもサブセクション一覧を追加 (claude-docs と同機能に統一)

claude-docs の `content` だけが持っていたサブセクション一覧 + `Next:` ヒントを
ai-sdk / firebase にも追加した。claude-docs 専用実装だった
`_print_subsection_hints` を `_common.print_subsection_hints()` として汎用化し
(min_level を引数化)、3 script が共有する。ai-sdk / firebase の `content` に
`--no-subsection-hints` フラグも新設 (claude-docs は既存)。

- **利用者向け挙動変更**: ai-sdk / firebase の `content` は既定で
  サブセクション一覧を出力するようになる (抑制したい場合は
  `--no-subsection-hints`)
- 本バッチでは firebase 本文中のリンクへの `→ [doc_idx N]` 注釈付与
  (claude-docs にある機能) は対象外とした — サブセクション一覧という
  中核機能のパリティを優先し、範囲を絞った

### SKILL.md

3 SKILL とも `content` のコマンドリファレンスと Quick Start 相当の説明に
`--max-chars` / (ai-sdk・firebase は新規) `--no-subsection-hints` / 前後二重
掲載の挙動を追記。metadata version を patch bump:
researching-claude-docs 3.4.3 → 3.4.4 / researching-ai-sdk 3.3.4 → 3.3.5 /
researching-firebase 2.1.3 → 2.1.4

### テスト

`scripts/tests/` に回帰テストを 13 件追加 (129 tests, 従来比 +13)。
`fetch-index`/`search-index` の doc_idx join (キャッシュ有無の両方)、
`--max-chars` の切り詰めと `--max-chars 0` での無効化、前後ヒントの二重
掲載と `--no-subsection-hints` によるその抑制を claude-docs/ai-sdk/firebase
それぞれで検証。ai-sdk/firebase の既存 golden 出力テストは今回の意図した
挙動変更 (サブセクション一覧の追加) に合わせて期待値を更新した
(golden テストが壊れた = 退行ではなく意図した機能追加の確認)。

## [0.17.4] - 2026-08-28

### silent-e複数形 (Responses/Releases/Databases/Caches) の誤stem化を既知の限界として明文化 (未修正)

Codex R4 で `_norm()` の sibilant-suffix 規則 (`ses`/`xes`/`zes`/`ches`/`shes`
終わりの語から2文字strip) が silent-e語根の複数形も誤って2文字stripしてしまう
指摘を受けた (`Responses`→`respons`, `Caches`→`cach` 等、単数キーワードは
末尾`e`を保持するため一致しなくなる)。

調査の結果、これは文字パターンだけでは解決不可能な曖昧性と判断した:
`caches`(cache+s, silent-e語根) と `matches`(match+es, 硬子音語根) は
末尾が完全に同形で、辞書 (語根リスト) か本物のstemmerなしに文字列だけからは
判別できない。既存テストはこの硬子音側の挙動を一切pinしていなかったため
安全側 (どちらの挙動も壊さない) を優先し、現状挙動をcharacterization test
として明文化するに留めた。修正は内部バックログで追跡する。

回帰テスト1件追加 (`test_common.py`、126 tests, all green)。

## [0.17.3] - 2026-08-27

### ALL-CAPSの通常複数形 (`HOOKS`等) が単複変換されず一致しなくなる回帰を修正 (0.17.2 の追いコミット)

0.17.2 の頭字語判定 (`_norm()` の大文字2文字以上をacronymとみなすguard) は
`HOOKS`/`SKILLS`のような**全て大文字の通常の複数形**も誤ってacronym扱い
していた。クエリ側は変換されず`"hooks"`のままなのに、コーパス側の
`"Hooks"`は通常どおり`"hook"`に変換されるため、本来完全一致するはずの
組み合わせが不一致になっていた (`score_entry("Hooks", "", ["HOOKS"])` が
0点)。

判定条件を「大文字2文字以上」から「先頭以外に大文字があり、かつ小文字も
含む (mixed case)」に絞り込み。`"iOS"`/`"macOS"`はこの条件を満たすため
引き続きacronym扱いされる一方、`"HOOKS"`(小文字を含まない全大文字)は
条件を満たさず通常どおり単複変換されるよう修正。

回帰テスト1件追加 (`test_common.py`、125 tests, all green)。

## [0.17.2] - 2026-08-27

### `score_entry` が頭字語 "iOS" 等を複数形と誤認し無関係な語に誤ヒットする問題を修正 (0.17.1 の追いコミット)

`_norm()` の単複変換 (末尾 `s` 除去) は "iOS" のような 2 文字以上の大文字を含む
頭字語にも無条件で適用されており、"iOS" → "io" に変換されていた。"io" は
"Configuration" や "Migrations" など無関係な多くの語にも部分文字列として
含まれるため、これらが偽陽性でヒットしていた。候補が上位 5 件までしか本文に
潜らない Firebase の `search` では、この偽陽性が本来ヒットすべきページを
候補から押し出しかねない実害があった。

元のスペルに大文字が 2 文字以上含まれるトークンは単複変換をスキップする
(通常の英語複数形が "DogS" のように大文字を複数含む形で書かれることは
まず無いため、これを頭字語/固有名詞の signal として扱う) よう修正。
小文字化・区切り文字除去自体はそれ以外のトークンと同様に行う。

回帰テスト3件追加 (`test_common.py`、124 tests, all green)。

## [0.17.1] - 2026-08-27

### `extract_content` / `score_entry` のレビュー指摘 2 件を修正 (0.17.0 の追いコミット)

- **大文字小文字違いの完全一致が、部分一致の曖昧判定より後に評価されていた**:
  見出しマッチングは大文字小文字を区別しないと文書化されているにも関わらず、
  完全一致の判定は大文字小文字を区別する形のみで、大文字小文字違いの完全一致
  (例: `## Configuration` に対する `"configuration"`) は完全一致扱いされず
  部分一致の曖昧チェックまで落ちていた。ネストした子見出し (`### Options`)
  があると、子の heading_path (`Configuration/Options`) も同じ部分文字列
  `"configuration"` を含むため、実際には曖昧でない入力が
  `Error: ambiguous heading` で失敗していた。完全一致の判定に大文字小文字を
  区別しない第2パスを追加し、部分一致の曖昧チェックより先に評価するよう修正
- **`score_entry` の正規化して空文字列になるキーワードが全件にマッチしていた**:
  `_norm()` が区切り文字のみを除去する性質上、`"_"` / `"--"` / `"_-"` のような
  キーワードは正規化後に空文字列になる。空文字列はどの文字列に対しても
  `in` 判定が真になるため、こうした縮退キーワードが実質「全件マッチ」として
  スコアされていた (`search-index "_"` 等が全件をヒットさせる)。正規化後に
  空文字列になるキーワードはスコア計算・all-keywords-matched ボーナス判定の
  両方から除外するよう修正

回帰テスト 5 件追加 (`test_common.py`、121 tests, all green)。

## [0.17.0] - 2026-08-26

### `content` の heading_path 解決: 曖昧な部分一致の無言解決 / `(top)` 未対応を修正

`_common.extract_content()` の見出し解決ロジックに 2 件の不具合があった。

- **曖昧な部分一致を無言で先頭候補に解決していた**: 完全一致が無い場合の
  部分一致検索は最初にマッチした 1 件を無条件で採用しており、`"config"` の
  ような曖昧な入力が複数セクション ("Client Configuration" / "Server
  Configuration" 等) に一致しても警告なく先頭を返していた。呼び出し側が
  どのセクションが実際に選ばれたか判別できず、誤引用の温床になっていた。
  部分一致の候補が 2 件以上ある場合は `Error: ambiguous heading '...'.
  Matches: ...` で候補一覧を出して exit 1 するよう変更 (`_resolve_page_ref`
  の slug 解決が既に持っていたのと同じ設計)。**完全一致は従来どおり最優先
  — 曖昧チェックより先に判定するため、`sections`/`content`/`search` の出力
  からそのままコピーした heading_path が新たに失敗することはない**
- **`search` が返す `Section: (top)` を `content` に渡すとエラーになっていた**:
  見出し前の本文ヒットは `heading_path` が `"(top)"` として返るが、
  `extract_content` にはこの値を認識する分岐が無く `Error: heading '(top)'
  not found` になっていた。`heading_path == "(top)"` を先頭〜最初の見出し
  直前までを返す専用分岐として処理するよう修正。`search`/`search-content`
  の `Section: (top)` 表示は `(top)  [before first heading]` という
  区切りのある注釈付きに変更 (値部分の `(top)` 自体はそのまま `content`
  にコピーできる — 表示だけを分かりやすくし、コピー&ペースト前提の
  値は壊さない設計)
- 上記に伴い `extract_content()` は `content` 単体の文字列ではなく
  `(content, resolved_heading_path)` のタプルを返すよう変更。3 script の
  `cmd_content` は解決済みの `resolved_heading_path` をヘッダー表示と
  サブセクションヒントに使うようになり、部分一致で入力とは異なる
  正式なパスに解決された場合もヘッダーに正しい値が表示される
  (従来は呼び出し側が渡した生の入力をそのままヘッダーにエコーしていた)
- `parse-claude-docs.py` の `_print_subsection_hints` が持っていた
  独自の部分一致検索 (`extract_content` と同じ「無言で先頭候補」ロジックの
  重複実装) を削除し、呼び出し側から渡される解決済みパスへの完全一致
  検索のみに簡略化 (二重実装が片方だけ直って表示とヒントが食い違う事故を防ぐ)

### 検索スコアリング: 単複同形の揺れ (skills ↔ Skill 等) が 0 点になる問題を修正

`_common.score_entry()` は単純な部分一致のみで、`score_entry('Skill', '',
['skills'])` や `score_entry('Hook events', '', ['hooks'])` が 0 点になって
いた (逆方向の `skill` → `Skills` は部分一致で 5 点)。上位 5 件しか本文に
潜らない `search` では、複数形で検索しただけで該当ページが候補から
落ちていた。

- `_norm()` を追加: 小文字化 + `-`/`_` 除去 + 末尾の軽量な単複変換
  (`ies→y`、`ses/xes/zes/ches/shes→` 語幹、それ以外の末尾 `s` 除去。
  `ss` で終わる語は対象外)。クエリキーワードと `tags` (元々 1 語単位の
  ラベル) はこれをそのまま適用
- `_norm_phrase()` を追加: title/description/headings (複数語の自由文) は
  `_norm()` を**単語単位**で適用してから再結合する。`_norm()` の長さ判定
  (`len(t) > 4` 等) は 1 語想定のため、複数語の文字列全体にそのまま
  適用すると閾値が「文字列全体の長さ」で評価され、同じ単語 (例:
  `"uses"`) が短いクエリでは 1 語として正しく変換されるのに、長い
  フレーズ (例: `"Common uses"`) に埋め込まれると末尾 2 文字を
  機械的に削るだけの変換になり、正規化前なら一致していたはずの
  部分一致 (`"uses" in "Common uses"`) を失う回帰を実装レビューで発見・
  修正した (`"Common uses"` → 誤: `"common us"` / 正: `"common use"`)。
  完全一致判定も正規化後の文字列で行う (同じ変換を同じ文字列に適用する
  だけなので、既存の完全一致判定が緩んで partial 側に落ちることはない
  — 新しい一致が増える方向にのみ働く)
- 変更前後の `score_entry` を実データ相当のタイトル/説明/クエリ
  (~2800 通りの組み合わせ) で突き合わせる差分スクリプトを実行し、
  「変更前は 0 点超だったのに変更後 0 点になった」組み合わせが 0 件、
  「変更前は完全一致 (10 点) だったのに変更後 10 点未満になった」
  組み合わせが 0 件であることを確認 (差分は新規一致 74 件・スコア
  上昇 28 件のみで説明不能な後退は無し)。うち代表的な組み合わせは
  `ScoreEntryRegressionFloorTest` として恒久的な回帰テストに固定した

### テスト

`scripts/tests/` に回帰テストを 30 件追加 (116 tests, 従来比 +30)。

- `test_common.py`: `extract_content` の `(top)` 処理 2 件、部分一致の
  正式パス解決 1 件、曖昧な部分一致の die 化 1 件、完全一致が曖昧チェックに
  先立つことを確認する回帰 1 件、`_norm`/`_norm_phrase` の単複/ハイフン
  変換 5 件、上記差分スクリプトで確認した後退ゼロを固定する
  `ScoreEntryRegressionFloorTest` 2 件、`format_heading_path_for_display`
  2 件を追加。既存の
  `test_plural_mismatch_scores_zero_known_limitation` (characterization
  test) は今回の修正で実際に挙動が変わったため
  `test_plural_query_now_matches_multiword_title` として「修正後の正しい
  挙動」に書き換えた (characterization test のまま放置すると退行検知に
  ならないため)
- `test_parse_claude_docs.py` / `test_parse_ai_sdk.py` /
  `test_parse_firebase.py` に CLI 統合テストを追加: `search` →
  `content "(top)"` の実際のコピー&ペースト経路を通しで検証する
  round-trip テスト (claude-docs / firebase)、`--max-age` の再取得境界を
  `urlopen` モック + `os.utime` で決定論的に検証するテスト、`--file`
  読み取り専用モード (fetch なし・存在しないパス・source 不一致) のテスト、
  argparse 自身の usage error (exit 2) を plugin 側の exit 2 (「上流
  フォーマット変化」) と混同しないことを確認するテスト、3 script
  それぞれの代表コマンドの標準出力を verbatim で固定する golden 風テスト
  (出力フォーマットは 3 script が独立実装のため、将来のドリフトを検知する)

### SKILL.md

3 SKILL とも `heading_path` の指定方法を見直した: 推奨を「`sections`/
`search`/`content` 出力の完全なパスをそのままコピー」に変更し (短い
部分一致は曖昧だと die するようになったため)、「曖昧な部分一致は die
する」「`(top)` は `content` にそのまま渡せる」を明記。metadata version
を patch bump: researching-claude-docs 3.4.2 → 3.4.3 / researching-ai-sdk
3.3.3 → 3.3.4 / researching-firebase 2.1.2 → 2.1.3

## [0.16.1] - 2026-08-25

### `default_cache_dir` / `fetch_url` のレビュー指摘 2 件を修正 (0.16.0 の追いコミット)

- **相対パスの `$XDG_CACHE_HOME` を無効値として扱っていなかった**: XDG Base
  Directory 仕様では `$XDG_CACHE_HOME` は絶対パスでなければならず、相対値は
  無効として無視するのが正しい。従来は `os.path.expanduser` を通すだけで
  絶対/相対を判定していなかったため、相対値を設定すると起動 cwd 相対で
  キャッシュ先が決まってしまい (再現性が無く、想定外のプロジェクト
  ディレクトリを汚染/書込失敗させ得る)、`~/.cache` へのフォールバックが
  効いていなかった。`os.path.isabs()` で判定し、絶対パスの場合のみ採用、
  相対 (空文字含む) は `~/.cache/llms-docs` にフォールバックするよう修正。
  `$LLMS_DOCS_CACHE_DIR` (プラグイン独自の完全上書き用エスケープハッチ、
  XDG 仕様の対象外) は意図的に対象外のまま維持 (相対値もそのまま受理)
- **`Content-Length` が非整数のとき `ValueError` が未捕捉だった**: レスポンス
  ヘッダーの `Content-Length` が数値として不正な値 (壊れた/非準拠な
  サーバー・中間プロキシ由来) だった場合、`int(content_length)` が
  `ValueError` を送出するが、`fetch_url` の except 節は
  `(URLError, OSError, http.client.HTTPException)` のみを捕捉しており
  対象外だった。その結果、期限切れキャッシュが存在していても stale-serve
  フォールバックへ進まず、生の Python traceback が利用者に露出していた。
  `int()` 変換を `try/except ValueError` で包み、変換失敗時は
  `Content-Length` が無いのと同じ扱い (検証をスキップ) にする方式で修正
  (読み取り自体は成功しているため、ヘッダーが壊れているという理由だけで
  正常に受信済みのボディを破棄する理由が無い)

### テスト

`test_fetch_and_cache.py` に回帰テストを 6 件追加 (86 tests, 従来比 +6)。
`DefaultCacheDirTest` に相対パス / 空文字 / `~` プレフィックス付き
`$XDG_CACHE_HOME` の 3 パターンと `$LLMS_DOCS_CACHE_DIR` の相対値受理を
確認する 1 件、`FetchUrlTest` に非整数 `Content-Length` で例外が飛ばない
ことを確認する 1 件と、`Content-Length` 不一致時の警告メッセージが
(`IncompleteRead` の `args` に載る) 受信済みボディ全体を stderr に
ダンプしていないことを確認する 1 件を追加 (`IncompleteRead.__str__` が
ペイロードでなく要約文字列を返すことは Python 3.11/3.12/3.14 で実機確認済み
だが、標準ライブラリの実装詳細であり将来変わり得るため回帰テストとして固定)。

## [0.16.0] - 2026-08-25

### キャッシュディレクトリの既定値を `/tmp` から XDG 準拠に変更

`/tmp` は再起動やOSの定期クリーンアップで消えるため `--max-age` によるキャッシュが
実質無効化されていたほか、マルチユーザー環境では world-writable な `/tmp` を
共有することによる `PermissionError` のリスクもあった。

- `_common.default_cache_dir()` を追加。解決順は `$LLMS_DOCS_CACHE_DIR` (完全上書き)
  > `$XDG_CACHE_HOME/llms-docs` > `~/.cache/llms-docs`
- `add_cache_dir_arg()` の既定値をこの関数の戻り値に変更。`--cache-dir` での
  個別指定は従来通り可能
- 3 script (`parse-claude-docs.py` / `parse-ai-sdk.py` / `parse-firebase.py`)
  の `--cache-dir` 既定値・ヘルプ文言を統一。firebase の `DEFAULT_CACHE_DIR =
  "/tmp"` 定数と ai-sdk のヘルプ文言に残っていたハードコードされた `/tmp` を除去
- README.md のキャッシュ表・前提条件、3 SKILL.md のキャッシュ表・失敗時対処表の
  `/tmp` 参照をすべて `~/.cache/llms-docs` ベースの記述に更新
- **利用者向け挙動変更**: 既存の `/tmp` 配下のキャッシュファイルは新しい既定
  ディレクトリからは見えなくなる (再取得が発生する)。旧 cache の自動移行は
  行わない (import 元が `/tmp` で消えている可能性が高く、移行の実利が薄いため)

### `fetch_url` の堅牢性向上: stale-serve / 例外拡張 / atomic write

- **stale-serve**: fetch に失敗しても既存キャッシュ (期限切れ含む) があれば
  `WARNING: fetch failed (...); using cached copy (<age> old)` を stderr に出し
  そのキャッシュを返して継続する (exit 0)。キャッシュが無い場合のみ
  `Error: ...` で exit 1。従来は期限切れキャッシュがあっても fetch 失敗で
  即 exit 1 しており、「ネットワーク不調時だけ検索が完全に使えなくなる」
  という壊れ方をしていた
- **例外の捕捉範囲拡張**: `except urllib.error.URLError` を `except
  (urllib.error.URLError, OSError, http.client.HTTPException)` に拡張。
  read timeout (`TimeoutError`、`OSError` のサブクラス) や途中切断
  (`http.client.IncompleteRead`) が生の Python traceback として利用者に
  露出していたのを解消
- **Content-Length 検証**: レスポンスに `Content-Length` があり受信バイト数と
  不一致なら `IncompleteRead` として扱い、不完全なデータをキャッシュに
  書き込まない
- **atomic write**: `_common._atomic_write()` を追加。同一ディレクトリ内の
  一時ファイルへ書いてから `os.replace` で原子的に差し替える (別ファイル
  システム間の rename は atomic でなくなるため、必ず対象と同じディレクトリに
  作成する)。並列 Skill fork や連続実行が同じキャッシュパスに競合しても、
  読み手が truncate 直後の空/途中のファイルを掴むことがなくなる
- **`load_lines` の decode を `errors="replace"` に変更**: 途中で打ち切られた
  多バイト文字が原因の `UnicodeDecodeError` で全コマンドが traceback して
  いたのを、置換文字で継続するよう緩和した
- 3 SKILL.md の失敗時対処表の「ネットワーク失敗」「キャッシュ破損」行を
  上記の新しい挙動 (stale-serve / `--max-age 0` 推奨) に合わせて書き換え。
  SKILL.md metadata version をそれぞれ patch bump:
  researching-claude-docs 3.4.1 → 3.4.2 / researching-ai-sdk 3.3.2 → 3.3.3 /
  researching-firebase 2.1.1 → 2.1.2

### テスト

`scripts/tests/test_fetch_and_cache.py` を新設 (19 tests)。`default_cache_dir`
の環境変数解決順、`_format_age`、`fetch_url` の atomic write / stale-serve /
widened exception handling / Content-Length 検証、`load_lines` の
`errors="replace"` をカバーする。ネットワーク失敗系のテストは
`unittest.mock.patch("urllib.request.urlopen")` を使用 (cache fixture 方式は
`fetch_url` の早期 return を突破できないため、この経路だけはモックが必要)。

## [0.15.0] - 2026-08-25

### 検索フォールバック: 本文にしか無い語で `search` が 0 件になる問題を修正

`search` (claude-docs / ai-sdk) は llms.txt の title/description で候補ページを
先に絞り込み (index ランキング)、その上位候補の本文だけを検索していたため、
オプション名やフィールド名のように**本文にしか出現しない語**で検索すると、
候補ページ自体が 0 件になり `search-content` なら hit するはずの語が
「No matching pages found」になっていた (例: `compact_summary` / `onFinish`)。

- `_common.py` に `full_corpus_body_search()` を追加。index 候補が 0 件、または
  絞り込んだ候補の本文ヒットが全て 0 件のときに、ロード済み全ドキュメントへ
  本文検索を実行し、上位 N 件を `[body-only]` 付きで**追加**表示する
- **index 候補を上書きしない**: title/description で正しくランクされたページは
  本文ヒットが 0 件でも従来通り「(no body hits — index match only)」として
  残る。フォールバックは index ランキングが拾えなかったページを**追加**するだけ
  (最初の実装では結果を丸ごと置き換えてしまい、正しく index マッチしたページが
  本文 0 件というだけで結果から消える回帰があったため、追加方式に修正)
- firebase は対象外 (本文検索の全文フォールバックは全ページ HTTP fetch が
  必要でコストが高すぎるため)。代わりに `search` / `search-index` の 0 件 Tip に
  `search-content "<query>"` (`--page-ref` 省略で全ページ横断) を明記
- `search-index` (3 script) の 0 件 Tip にも `search-content` を明記

### 上流フォーマット変化の検知: index/doc が 0 件でも無警告 exit 0 だった問題を修正

`_common.py` に `assert_parsed(label, count, path)` を追加。パース結果が
0 件のとき `Error: <source> format may have changed` を stderr に出し
**exit 2** で終了する。「クエリに対する正当な 0 件検索結果」(exit 0) と
「パーサ自体が壊れている 0 件」を区別する。claude-docs / ai-sdk の index
パース・llms-full.txt パースの全呼び出し箇所に適用した。

- firebase は元々 `die()` (exit 1) で 0 件を検知していたが、`assert_parsed`
  (exit 2) に統一した。**利用者向け挙動変更: exit code が 1 → 2 になる**
  (メッセージ文言も他 2 script と揃えた)
- `_common.py` に `check_join_rate(label, joinable, total)` を追加。
  claude-docs の index↔full-text URL join rate が 50% 未満のとき exit 2
  (50〜80% は従来通り WARNING のみで継続)
- `parse_llms_index` の箇条書き記法を `-` 限定から `-`/`*`/`+` に拡張
  (インデントは従来通り strip 済みなので無条件で許容)。上流が bullet
  記号を変えただけで index が silent に 0 件になる故障モードを縮小
- ai-sdk: パースした doc の 10% 超が frontmatter title 無しのとき
  `fetch-index` / `search-index` / `search` で WARNING を出す
  (body の `---` 水平線を新規 frontmatter と誤認する等の兆候)

### テスト基盤: scripts/tests/ を新設 (stdlib unittest, 61 tests)

`scripts/` 配下にテストが 0 件だったため fixture ベースの回帰テストを新設した。
`parse-*.py` はファイル名にハイフンを含み通常の `import` ができないため、
`tests/_loader.py` が `importlib.util.spec_from_file_location` でロードする
helper を提供する (CLI レベルのテストは `--cache-dir` に事前生成した cache
ファイルを置くことで、`fetch_url` のキャッシュ短絡経路を使いネットワーク
アクセス無しで実行できる)。CI (`.github/workflows/validate.yml`) は
`find plugins -type d -name tests` で自動検出するため追加設定は不要。

- `test_common.py`: `parse_llms_index` (3 記法 + `*`/`+`/インデント + 非
  ASCII)、`extract_sections` (レベル飛び)、`extract_content` (fence 延長 /
  table 保護)、`score_entry`、`search_content_in_body` (AND→partial /
  overflow)、`assert_parsed` / `check_join_rate` / `full_corpus_body_search`
- `test_parse_claude_docs.py`: `split_documents` (fence 内 H1 / platform
  重複 H1 merge / Source・URL 抽出)、検索フォールバックと format-change
  検知の CLI 統合テスト
- `test_parse_ai_sdk.py`: `split_documents` (先頭ゴミ / fence 内 `---`)、
  `parse_frontmatter`、検索フォールバック・format-change 検知・
  untitled-ratio 警告の CLI 統合テスト
- `test_parse_firebase.py`: cache fixture (`_url_to_cache_filename` を
  再利用してページキャッシュを命名) 経由の CLI 統合テスト
- **characterization test を 2 件追加** (既知の未修正の限界を「バグとして
  固定」ではなく「現状の挙動として明示的に pin」する目的、修正は別スコープ):
  - `_common.FenceTracker` が backtick fence (` ``` `) のみを認識し
    tilde fence (`~~~`) を認識しない (今回のテスト作成中に新規発見。
    3 script 共通の `split_documents`/`extract_sections`/`extract_content`
    全てに影響するため、実データでの before/after diff 無しに直すのは
    リスクが高いと判断し本 PR では見送り。内部バックログでの追跡を推奨)
  - ai-sdk `split_documents` が本文の `---` + `Note:` 等の散文で偽の
    doc 境界を作る (既知の限界。内部バックログで追跡中、P3)

### Python バージョン要件を明文化 (3.11+)

`parse-*.py` は PEP 604 記法 (`list[X]` / `X | None`) を素の型注釈として
使っており、Python 3.11 未満 (例: macOS 標準の `/usr/bin/python3` = 3.9 系)
では起動直後に `TypeError: unsupported operand type(s) for ...` で
クラッシュする。marketplace 横断方針により **3.11+ を宣言する** 対応を採用した
(3.9 互換化のための `from __future__ import annotations` 追加は不採用 —
`scripts/_common.py` の既存 shim はそのまま維持するが、3 script 側の型注釈を
3.9 互換にする目的の変更は行わない)。

- README.md の前提条件を「3.10+」→「3.11+ 必須」に書き換え、
  `TypeError` が起きる理由と対処 (`mise use python@3.11` 等) を明記
- 3 SKILL.md の「失敗時の対処」表に Python バージョン不足の行を追加
  (`TypeError` から即座に原因が分かるようにし、WebFetch フォールバックへの
  不要な迂回を減らす)。SKILL.md metadata version をそれぞれ patch bump:
  researching-claude-docs 3.4.0 → 3.4.1 / researching-ai-sdk 3.3.1 → 3.3.2 /
  researching-firebase 2.1.0 → 2.1.1
- CI (`.github/workflows/validate.yml`) は既に Python 3.12 (3.11+) を
  使用済みのため変更不要

## [0.14.0] - 2026-06-08

### researching-ai-sdk: ai-sdk.dev 上流構造変更に追従

ai-sdk.dev/llms.txt が ~2KB / 46 行のインデックス + 検索 API 案内 + llms-full.txt
リンクに分離され、本体は `llms-full.txt` (~5MB / 530 doc) に移動した。
旧構造 (1 ファイルに全 doc 連結) を前提にしていた `parse-ai-sdk.py` では
`search "streamText"` 等の基本 API 検索がゼロ件になっていたのを修正。

#### 変更内容

- `LLMS_TXT_URL` を `https://ai-sdk.dev/llms.txt` → `https://ai-sdk.dev/llms-full.txt`
  に切替
- `DEFAULT_CACHE_FILENAME` を `ai-sdk-llms.txt` → `ai-sdk-llms-full.txt` に変更
  (旧 cache との混在を避ける)
- fetch timeout を 60s → 120s (5MB ファイルのため余裕を確保)
- docstring / argparse description / 各種コメントを `llms-full.txt` 起点の
  説明に更新
- `llms-full.txt` 先頭は frontmatter ではなく contributing guide
  (TypeScript コード) で始まるが、`split_documents` は最初の `---` まで
  無視するため挙動影響なし
- SKILL.md / references/llms-txt-structure.md / README.md の cache filename
  と doc 数記述を更新

#### CLI I/O 仕様

既存サブコマンド (search / search-index / search-content / sections /
content / fetch-index) の I/O 仕様は維持。利用側のコマンド書き換えは不要。

#### 検証

- `search "streamText"` で複数 doc が hit (28 body hits in top doc)
- `search "useChat"` / `search "generateText"` も正常 hit
- `search "stream object"` (space 区切り) で structured data ガイドが top
- `fetch-index --compact` で 530 documents
- `sections 22` / `content 22 "<heading_path>"` で本文取得確認

#### SKILL.md metadata version

`3.3.0` → `3.3.1` (script 仕様変更に伴うキャッシュ filename 変更を反映。
skill 起動条件・トリガー語は不変なので patch bump)

## [0.13.0] - 2026-06-08

### researching-ai-sdk / researching-firebase: 使用感ベース改善の横展開

0.12.0 で `researching-claude-docs` に入れた改善パターンを ai-sdk /
firebase にも適用。3 SKILL の構造を揃え、初見ユーザーが同じ感覚で扱える
ようにした。

#### researching-ai-sdk: 3.2.0 → 3.3.0

- **Quick Start を冒頭に追加**: 2 コマンドのみの最小ブロック
- **`when_to_use` を独立フィールド化** + verb 拡張:
  `implementing, debugging, configuring, reviewing, or designing`
  + `especially before editing code that imports from ai / @ai-sdk/*`
- **Triggers に最新 API 名を追加**:
  `streamObject` / `generateObject` / `useObject` / `tool` / `tools` /
  `embed` / `embedMany` / `convertToModelMessages` / `provider`
- **出力フォーマット強制度を緩和** (claude-docs と同じ書き換え)
- `paths:` は追加しない (AI SDK は特徴的ファイル名がなく誤発火リスクが
  高いため、description ベースの auto-invoke に任せる)

#### researching-firebase: 2.0.0 → 2.1.0

- **Quick Start を冒頭に追加**: 2 コマンドのみの最小ブロック
- **`when_to_use` を独立フィールド化** + verb 拡張:
  `implementing, debugging, configuring, reviewing, or designing`
  + `especially before editing firebase.json / .firebaserc / *.rules /
  *.indexes.json`
- **Triggers に最新プロダクト名を追加**:
  `AI Logic` / `Genkit` / `App Hosting` / `Data Connect` /
  `security rules` / `firestore.rules` / `storage.rules`
- **`paths:` を新規追加** (Firebase 固有ファイル名で auto-trigger):
  `**/firebase.json` / `**/.firebaserc` / `**/firestore.rules` /
  `**/firestore.indexes.json` / `**/storage.rules` /
  `**/database.rules.json` / `**/remoteconfig.template.json` /
  `**/apphosting.yaml`
- **出力フォーマット強制度を緩和** (claude-docs と同じ書き換え)

#### 統一の効果

3 SKILL とも以下の構造で揃った:

```
---
description: |
  ... (各 source 固有の説明)
when_to_use: |
  Use when implementing, debugging, configuring, reviewing, or designing ...
  Use proactively before answering spec questions ...
  Triggers: ...
context: fork
model: sonnet
allowed-tools: [Read, Bash, WebFetch]
paths: [...]  # claude-docs / firebase のみ
metadata: { author, version }
---

# Title

## Quick Start
(2 コマンドの最小ブロック)

(以降は source 固有の詳細)

## 出力フォーマット (参考)
(緩和された最低限要素のみ)
```

## [0.12.0] - 2026-06-08

### researching-claude-docs: 使用感ベース改善 (AgentSkill 仕様調査の実体験から)

skill 自身を使って AgentSkill の最新仕様 (frontmatter フィールド一覧 /
ロード段階 / `context: fork` 挙動 / `paths:` 条件 / `hooks:` / Skill vs
Subagent) を verbatim 取得した実体験から、以下 3 点を改善。

#### 1. SKILL.md 冒頭に Quick Start を追加

9 セクション・183 行に対して「最初に何をすればいいか」が掴みづらかった。
冒頭に 2 コマンドのみの最小ブロックを置き、迷ったらここから始められるよう
にした。`--source both` / `--source platform` の指針も 1 行で示す。

```bash
# 1. キーワードで候補ページと本文ヒットを 1 コマンドで取得
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/parse-claude-docs.py" search "<キーワード>"
# 2. 返ってきた [doc_idx] と heading_path を使って本文取得
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/parse-claude-docs.py" content <doc_idx> "<heading_path>"
```

#### 2. 最新 frontmatter フィールド名を Triggers に追加

`disable-model-invocation` / `user-invocable` / `argument-hint` / `effort` /
`arguments` / `context: fork` / `paths` / `SubagentStop` / `$ARGUMENTS` /
`$CLAUDE_SKILL_DIR` / `output style` を `Triggers:` に追加。新しいフィールド
名で質問されても description マッチで auto-invoke されるようにした。

合算 char 数: 689 → 約 980 chars (1,536 cap headroom 556)

#### 3. `paths:` glob に `**/.claude/skills/**` を追加

skill の `references/` や `scripts/` を編集する際にも自動 trigger されるよう
拡張。既存の `**/SKILL.md` は SKILL.md ファイル本体しかカバーしていなかった
ため、skill ディレクトリ全体作業時のロード抜けを補う。

#### 4. when_to_use の action verb 拡張

旧 `implementing, debugging, configuring, or reviewing`
新 `implementing, debugging, configuring, reviewing, or **designing**`
+ `especially before editing SKILL.md / agent / hook files` の Use-before
ガイダンスを追記。「Skill 自身を設計・編集している最中こそ skill が必要」
という観点を明示。

#### 5. 出力フォーマット強制度を緩和

「### 調査結果 / ### コード例 / ### 情報源 / ### 注意事項」の固定 4 セクション
を必須から「参考スケルトン」に変更。複数フィールドの仕様調査では表組み、
複数引用の比較では blockquote の方が読みやすい体験から、最低限満たすべき
要素 (発見事項 / 引用元 / コード例 / 注意事項) のみ示して、構成は柔軟に
できるようにした。

SKILL.md metadata version: `3.3.0` → `3.4.0` (Skill 自発 invoke 判定材料が
変わるため minor bump)

## [0.11.1] - 2026-06-06

### researching-claude-docs: paths あり skill 向け description ガイドラインに準拠

`paths` 指定がある skill では where (path 条件) が paths field に外出しできる
ため、`description` のトークンを「**何をする** (action) + **task 文脈での
トリガー語** (when)」に再配分するのが推奨。これに合わせて frontmatter を
ブラッシュアップ。

- `description` を**動詞先頭**に変更:
  `Fetch verbatim sections from Claude Code (code.claude.com) and Claude
   Developer Platform (platform.claude.com) 公式 docs — ...`
  (旧: 名詞列「Claude Code … 公式ドキュメントから … 取得する」)
- `when_to_use` の action verb を強化:
  旧 `implementing or debugging` → 新 `implementing, debugging,
  configuring, or reviewing`。`Skills/AgentSkill` を 1 トークンに統合
- Triggers から description で既出 / ユーザー prompt に出にくい host 系を削除:
  `"Claude Code ドキュメント"`, `"code.claude.com"`, `"platform.claude.com"`
- 合算 char 数: 774 → 673 chars (1,536 cap headroom 863)

SKILL.md metadata version: `3.2.0` → `3.3.0` (Skill 自発 invoke 判定材料が
変わるため minor bump)

## [0.11.0] - 2026-06-05

### researching-claude-docs: 3 つの機能追加

#### `paths:` auto-activation (SKILL.md frontmatter)

`SKILL.md` / plugin manifest / agent / command / hook / settings / MCP 設定
ファイル等を編集する直前に skill が自動でロードされる。Claude が WebFetch で
取りに行く事故を最小コストで減らす。

```yaml
paths:
  - "**/SKILL.md"
  - "**/.claude-plugin/**"
  - "**/.claude/agents/**.md"
  - "**/.claude/commands/**.md"
  - "**/.claude/hooks/**"
  - "**/.claude/settings*.json"
  - "**/.mcp.json"
  - "**/hooks.json"
```

#### `search --source both` 並列検索

`code` (Claude Code) と `platform` (Claude Developer Platform) を 1 コマンドで
横断検索する。Skill / hook / MCP のように両ソースに解説が散らばる topic で
切替コストが消える。

- 結果に `[code]` / `[platform]` プレフィックスを付けて区別
- `doc_idx` は **source 内ユニーク**なため follow-up 呼び出しに
  `--source <code|platform>` を明示するよう Note と Next hint で誘導
- `_search_one_source(args, source_key)` と `_print_search_results(results,
  label_source)` に分割してテスト・拡張容易性を確保

#### `content` 本文中の docs リンクに `→ [doc_idx N]` を付与

本文内の Markdown link (`[Text](/en/...)` / `[Text](/docs/en/...)` /
`[Text](https://code.claude.com/...)`) のうち**同 source 内の既知ページ**を
指すものに、自動でアノテーションが付く。follow-up の page 切替が 1 ステップ
減る。

- 絶対 URL と相対 path (`/en/...` ↔ `/docs/en/...` の alias 解決) の両方に対応
- self-link (現在ページへの link) は除外
- コードフェンス内 / Markdown テーブル行はスキップ (formatting 保護)
- `--no-link-annotations` で抑制可

#### SKILL.md metadata version

`3.1.0` → `3.2.0`

## [0.10.0] - 2026-06-05

### researching-claude-docs: 使用感ベースの改善

実際に AgentSkill 仕様を調査する過程で観察した摩擦点を 4 つ改善した。

#### `content` 出力にサブセクション hint を追加 (parse-claude-docs.py)

`content <doc_idx> "<heading_path>"` の本文末尾に、そのセクション直下の子
`heading_path` を一覧表示する。これまでは深掘り時に `sections` を再呼び出し
する必要があり 1 ステップ多かった。

- `heading_path` 指定時 → 直接の子 (level + 1) を表示
- `heading_path` 省略時 → トップレベル (L2) セクションを表示
- 出力例:

  ```
  --- Subsections of 'Configure skills/Frontmatter reference' (2) ---
    - Configure skills/Frontmatter reference/How a skill gets its command name
    - Configure skills/Frontmatter reference/Available string substitutions [code]

  Next: parse-claude-docs.py content 83 "<heading_path from above>"
  ```

- `--no-subsection-hints` で抑制可
- target.line_end は次の見出し開始でしかないため、target と同レベル以下の
  次セクションまでをブロック終端として再計算する

#### `search` / `search-content` の overflow セクション表示

`(60 body hits, showing 3)` 表示時、`--max-hits` (既定 3) で切り捨てた残り
セクションを `Other sections with hits (not shown):` として heading_path と
ヒット数を一覧表示する。`_common.py` の `search_content_in_body` 戻り値に
`overflow_sections` フィールドを追加 (既存呼び出し元は無視するだけなので
非破壊)。

#### SKILL.md frontmatter の再構成

公式 Skills ベストプラクティス (key use case first / 1,536 char cap) に
合わせて `description` と `when_to_use` を分離。

- `description`: 「公式ドキュメントから verbatim 取得 / WebFetch 回避」を
  冒頭に置き、Triggers/Use when を分離して説明性を上げた
- `when_to_use`: Triggers キーワード列 + Use when を集約。`"AgentSkill"`,
  `"Skill"` を Triggers に追加 (今回の調査で頻出キーワードだった)
- skill metadata version: `3.0.0` → `3.1.0`

#### SKILL.md 本文の重複削減

- `v3 互換性` セクションを削除 (時間依存表記の回避: `~/.claude/rules/claude/skills/principles.md`)
- 「推奨フロー」と「コマンドリファレンス」で重複していた `page_ref` /
  `heading_path` の説明を「リファレンス」セクションに集約
- 「サブフロー」をテーブル化して縦方向に圧縮
- サブセクション hint 仕様を `Step 2` 内に文書化

## [0.9.0] - 2026-06-05

### plugin rename: `doc-researcher` → `llms-docs` (BREAKING)

`context: fork` の skill が `<plugin>:<skill>` 完全修飾名 + description の
「独立コンテキストで実行され」表現により、**Skill ツールではなく Agent ツールの
`subagent_type` として誤呼び出し**される問題を解消した
(`Agent type 'doc-researcher:researching-claude-docs' not found`)。

- plugin 名 `doc-researcher` → `llms-docs` に変更。"doc-research**er**" の `-er`
  語尾が agent (researcher) を連想させていたのを除去
- ディレクトリ `plugins/doc-researcher/` → `plugins/llms-docs/` (`git mv`)
- skill 名 (`researching-claude-docs` / `researching-ai-sdk` /
  `researching-firebase`) は**動名詞命名のため維持** (Anthropic skill 命名推奨に従う。
  外部 rule の table 追従も不要)
- 3 SKILL.md の description「独立コンテキストで実行されメインセッションを消費しない」
  → 「Skill ツールで起動し、メインの会話コンテキストを消費しない」に変更
  (subagent 連想を排し、Skill ツール起動を明示)
- `marketplace.json` の entry name / source、SessionStart hook メッセージを追従
- `scripts/` は `${CLAUDE_PLUGIN_ROOT}` 経由参照のため動作影響なし
- `context: fork` + `model: sonnet` の設計 (subagent fork + Sonnet) は維持

#### 移行 (利用者向け)

旧名でインストール済みの場合は再インストールが必要:

```
/plugin uninstall doc-researcher@mao-worktools
/plugin install llms-docs@mao-worktools
```

## [0.8.0] - 2026-05-26

### SessionStart hook 追加

- doc-researcher plugin 有効時に SessionStart で「WebFetch より doc-researcher スキルを優先」リマインドを注入
- 生 stdout 形式で 1 行のみ (SessionStart では plain stdout が Claude に届く — 公式推奨。トークン最小化)
- plugin hook のため doc-researcher 未インストール環境では発火しない

### キャッシュ TTL 既定値統一

- 3 スクリプト全てに `--max-age` を統一実装 (既定: 604800 秒 = 7 日)
- `_common.py` に `DEFAULT_MAX_AGE_SECONDS` 定数 + `add_max_age_arg()` ヘルパー追加
- `parse-ai-sdk.py` / `parse-firebase.py` に `--max-age` CLI 引数を新規追加
- `parse-claude-docs.py` のローカル `_add_max_age_arg` を共通版に統一
- 強制 re-fetch: `--max-age 0`
- 3 SKILL.md に「キャッシュ期限切れ」行を追加

## [0.7.0] - 2026-05-23

### 3 script API 統一 (BREAKING)

claude-docs v3 (0.5.0) で実装した `search` 統合 + `--page-ref` + `--file` flag 化を
ai-sdk / firebase にも展開し、3 script で以下の 6 サブコマンドを共通化:

- `fetch-index` — 軽量 index 一覧
- `search-index` — title/description でランキング (候補だけ取得)
- `search-content` — 本文横断キーワード検索 (`--page-ref` で 1 ページに絞れる)
- `search` — 統合検索 (`search-index` + 本文 hits を 1 コマンドで返す、推奨入口)
- `sections` — 指定ページの見出し一覧
- `content` — ページ全体 / セクション本文

`<page_ref>` は 3 形式を受け付ける (ai-sdk は URL を持たないため int / title 部分一致のみ):

- 整数 index
- URL slug (last path component)
- 完全 URL

### `researching-ai-sdk` skill 3.2.0 (BREAKING)

- `<file>` positional 引数を全廃止 → `--file` flag 化 (省略時は cache を auto-fetch)
- `search-content` の `--doc-index` → `--page-ref` (int / title 部分一致)
- `sections <file> <doc_index>` → `sections <page_ref>`
- `content <file> <doc_index> "<heading_path>"` → `content <page_ref> "<heading_path>"`
- 旧 `search` (= `search-index` alias) を廃止し、**統合 search** に置き換え。
  top N (`--top-n`, default 5) 候補をスコアリングし、各 body を keyword 検索して
  heading_path + スニペットを返す
- SKILL.md を 2 段階フロー (`search` → `content`) に書き直し、v3.1.0 → v3.2.0 migration 例を追記

旧 → 新 置換例:

| v3.1.0 (旧) | v3.2.0 (新) |
|------------|------------|
| `search-index /tmp/ai-sdk-llms.txt "X"` | `search-index "X"` |
| `search-content /tmp/ai-sdk-llms.txt "X" --doc-index 42` | `search-content "X" --page-ref 42` |
| `sections /tmp/ai-sdk-llms.txt 42` | `sections 42` |
| `content /tmp/ai-sdk-llms.txt 42 "X"` | `content 42 "X"` |
| `search /tmp/ai-sdk-llms.txt "X"` (旧 alias) | `search "X"` (統合検索) |

### `researching-firebase` skill 2.0.0 (BREAKING)

- `sections <doc_index>` → `sections <page_ref>` (int / URL slug / 完全 URL)
- `content <doc_index>` → `content <page_ref>`
- `search-content --pages <idx,idx,...>` (REQUIRED 複数) → `--page-ref <ref>` (optional 単数)
- 新規 `search` 統合 (top N on-demand fetch + 本文 hits)。Firebase は llms-full.txt が
  ないため top N ページを順次 HTTP fetch するヒューリスティクス (初回のみ重い、cache hit 後は高速)
- 旧 `--pages` 廃止 → 複数ページ横断したいときは `search` 経由を使う
- SKILL.md を 2 段階フロー (`search` → `content`) に書き直し、v1.1.0 → v2.0.0 migration 例を追記

旧 → 新 置換例:

| v1.1.0 (旧) | v2.0.0 (新) |
|------------|------------|
| `search-content "X" --pages 42` | `search-content "X" --page-ref 42` |
| `search-content "X" --pages 42,43,44` | `search "X" --top-n 3` (search 経由が推奨) |
| (新規可能) | `sections vector-search` (URL slug で直接アクセス) |

### `researching-claude-docs` skill (変更なし)

claude-docs は 0.5.0 で既に新 API を実装済み。本 release で他 2 script が claude-docs と
揃ったため、3 script 共通の使い方が一貫した。

### scripts/_common.py

- 変更なし (既存の `score_entry` / `search_index_entries` / `search_content_in_body` /
  `normalize_doc_url` / `build_url_to_full_index` 等を ai-sdk / firebase の新規 `cmd_search`
  / `_resolve_page_ref` から再利用)

### 検証

- 3 script の `--help` および各サブコマンド の `--help` が argparse error なし
- `parse-ai-sdk.py search "streamText onFinish" --top-n 2` で top 2 候補 + 本文 hits が
  正常に取得できる (cache hit 時 ~1 秒)
- `parse-claude-docs.py search "hook" --index-limit 2` の既存挙動は維持 (regression なし)

### Fix

- `parse-firebase.py` の `_resolve_page_ref` で `page_ref` に完全 URL (e.g.
  `search-index` 出力の `URL:` 行をそのままコピペした `.md.txt` 付き URL)
  を渡したときに `No page found for URL` で fail するバグを修正。ユーザー
  入力側にも `_entry_url_for_match()` を適用して両側で `.md.txt` を剥がして
  から比較するようにした。SKILL.md / README で「完全 URL 受付」と謳って
  いるのと挙動を一致させる (Codex Review P2 feedback on PR #17)
- `parse-ai-sdk.py` の `_default_cache_path` / `parse-firebase.py` の
  `_index_cache_path` / `_pages_cache_dir` で `cache_dir.rstrip("/")` が
  `cache_dir="/"` を空文字列にしてしまい、`os.path.join("", filename)` が
  相対パスを返すバグを修正。`os.path.join` は trailing slash を自動処理する
  ため rstrip は元々不要 (Codex Review P3 feedback on PR #17)

### 設計判断記録 (subagent fork 維持)

3 SKILL の `context: fork + model: sonnet` 構成は **維持** する設計判断を明文化
(README.md の「設計判断」セクション参照)。spawn オーバーヘッドより context rot
回避と正確性を優先するため、軽量化方向 (fork 外し / 親 model 継承 / 軽量モード追加)
は採用しない。「軽い質問でも WebFetch に流れる」課題への対応は description 充実
(0.6.0) + doc-first rules (`~/.claude/rules/`) + `search` 統合 (本 release) の
3 系統で行う。

## [0.6.0] - 2026-05-23

### 3 SKILL description の統一: Triggers / Use proactively / WebFetch 優位文

- `researching-claude-docs` の frontmatter `description` に
  `Use proactively when ...` / `Use when implementing or debugging ... such as ...` /
  `Triggers: ...` 行を追加 (ai-sdk / firebase と同じパターンに揃える)。Triggers は
  "Claude Code", "hook schema", "subagent", "plugin manifest", "slash command",
  "settings.json", "permission", "MCP", "Anthropic API", "code.claude.com",
  "platform.claude.com", "Claude Code ドキュメント", "researching-claude-docs"
  の 13 個。これまで Triggers 列挙がなく ai-sdk / firebase と非対称だった状態を
  解消し、LLM 側の skill 候補マッチ率を底上げする
- 3 SKILL すべての `description` に「WebFetch ではなくこのスキルを使う（要約
  モデル経由ではないため field の抜け落とし・幻覚が起きない）」の優位文を
  統一文型で揃える。claude-docs に既存だったこの文型を ai-sdk / firebase の
  description にも追加し、3 スキル共通のパターンで LLM が「verbatim 取得が
  欲しい」「field 抜け落ちを避けたい」場面を引っかけられるようにする
- SKILL 本体 (markdown) / parse スクリプト I/F / キャッシュ動作の変更なし。
  description のみの非破壊変更

## [0.5.0] - 2026-05-14

### `researching-claude-docs` skill 3.0.0 (UX 改善 + 一部破壊的)

- **NEW** `search` subcommand: `llms.txt` のタイトル/説明ランキングと
  `llms-full.txt` の本文検索を **URL で join** して 1 コマンドで返す統合検索。
  返ってくる `doc_idx` は `content` / `sections` にそのまま渡せる
  (`search-index` / `search-content` 間の doc_idx 乖離問題を根本解決)
- **NEW** `--max-age` flag for `search` / `search-content` / `search-index` /
  `sections` / `content` / `fetch-index`: 既定では `/tmp/` キャッシュは無期限
  再利用、`--max-age N` (秒) を指定すれば期限切れで自動再 fetch
- **NEW** `--max-snippet-chars` flag for `search` / `search-content`:
  スニペット文字数上限 (既定 500 文字、`0` で無制限)
- **NEW** Changelog / Release notes ページの自動 deprioritize (`search` /
  `search-content`)。`--include-changelog-priority` で旧挙動に戻せる
- **BREAKING** `sections` / `content` / `search-content` の引数を再設計:
  - `file` positional 引数を廃止 → `--file` flag 化
  - `sections` / `content` の `doc_index` positional を `page_ref` に拡張、
    整数 / URL slug / 完全 URL を runtime で自動判別
  - `search-content` の `--doc-index` を `--page-ref` に改名 (slug/URL も受付)
  - 旧 `sections /tmp/claude-code-llms-full.txt 5` 形式は argparse error
  - 移行例: `sections 5` / `content hooks "Hook events/PreToolUse"` /
    `content https://code.claude.com/docs/en/hooks "..."`
- SKILL.md を全面書き直し: 推奨フローを 2 段階 (`search` → `content`) に簡略化、
  `page_ref` の 3 形式・slug 曖昧時の対処・v2 → v3 移行例を追記
- `next_hint` が `--source` を伝搬: `--source platform` で実行した時の follow-up
  ヒントが silently `code` (デフォルト) に落ちる事故を防止。デフォルトソース時
  はヒントを短く保つため省略
- `fetch-index` の `Next:` ヒントを v3 形式 (`sections <doc_index>`) に統一
  (旧 file positional 表記が残っていた点を修正)
- `--file` と `--source` の不整合検出: ユーザーが `--file /tmp/claude-platform-llms-full.txt`
  を渡したのに `--source` がデフォルト `code` だった場合などに、silent
  cross-population (platform 名のファイルに code docs を書き込む等) を防ぐため
  fetch 前に fail-fast。未知の `--file` (推測不能なパス) は従来通り通す
- `--include-changelog-priority` の挙動を `cmd_search` と `cmd_search_content`
  で揃える: フラグが ON のときペナルティ項だけを 0 にし、relevance ソート
  (`total_matches` 降順) は維持。以前は `search-content` 側でソート全体を
  skip していたため `--limit` が元の文書順で切られ、高 hit ページが落ちる
  リグレッションがあった
- `--file` 指定時のセマンティクスを **read-only** に変更: 既存 user ファイル
  を `--max-age` で silently 上書きする regression を排除。`--file` ありの時
  は (1) 既知 cache 名と `--source` の不整合を fetch 前に die (前出修正)、
  (2) ファイル不在も fetch せず die (`--file` を外して auto-fetch せよと案内)、
  (3) `--max-age` は無視。fetch-and-cache サイクルは `--file` を渡さない時
  にだけ走る。`--file` で渡したローカルスナップショットは絶対に上書きされない

### `_common.py` 共有ヘルパー強化

- `fetch_url` に `max_age` kwarg を追加 (既存呼び出しは backward compatible)
- `search_content_in_body` に `max_snippet_chars` kwarg を追加 (既存呼び出しは
  backward compatible)
- `normalize_doc_url` / `build_url_to_full_index` を追加 (`.md` suffix /
  trailing slash / query / fragment を剥がした正規化 URL で
  llms.txt ↔ llms-full.txt の 1:1 join を担保)

### 検証

- Claude Code llms.txt と llms-full.txt の **131 entries が 100% URL join**
  することを実機確認 (`.md` suffix strip で一致)
- `search "test"` は join 警告無しで動作

## [0.4.0] - 2026-04-15

- Add `search-index` subcommand to all three parse scripts. Replaces the
  Agent's previous habit of running `grep` over `llms.txt` to locate pages by
  keyword. Ranks pages against title / description (and tags / H1-H2 headings
  for AI SDK) with case-insensitive AND scoring. On `parse-ai-sdk.py`, the
  existing `search` subcommand is renamed and kept as an alias for backwards
  compatibility
- Add `search-content` subcommand to all three parse scripts. Performs
  section-level AND keyword search across `llms-full.txt` bodies (AI SDK /
  Claude) or lazily-fetched pages listed in `--pages` (Firebase, which has no
  `llms-full.txt`). Returns `heading_path`, a snippet with `→` markers on hit
  lines, matched keywords, per-section hit count, source URL, and a grand
  total so the Agent can jump straight to `content` without a follow-up grep
- Promote `search_index_entries` / `search_content_in_body` / `score_entry`
  to `_common.py` so all three sources share one search implementation.
  `parse-ai-sdk.py` drops its private `score_document` helper; the
  equivalent scoring weights (title 10/5, tags 4, description 2, headings 1,
  all-keyword bonus 10) now live in `score_entry`
- Section-level AND semantics: `search-content` requires every query keyword
  to appear somewhere within the same section before it's reported. Sections
  with 20+ hit lines are truncated to the first three with a trailing
  "… (N more hits in this section)" marker to keep output scannable
- Rewrite three SKILL.md files around the new entry points (search-index →
  sections/search-content → content), explicitly forbid the common
  grep/Read-lines fallbacks, and document the `llms.txt` / `llms-full.txt`
  `doc_index` divergence in Claude docs (search-content is the safe chain
  because its `doc_index` is the one sections/content use). Bump skill
  versions: ai-sdk 3.1.0 / claude-docs 2.1.0 / firebase 1.1.0
- Update README subcommand table, dev-test commands, and maintenance notes
  to reflect the new entry points and the AND semantics of `search-content`

## [0.3.0] - 2026-04-15

- Extract shared parser / fetch / output helpers into `scripts/_common.py`
  (`FenceTracker`, `extract_sections`, `extract_content`, `parse_llms_index`,
  `fetch_url`, `load_lines`, `die*` error helpers, `print_metadata_header`,
  `next_hint`, and argparse skeleton helpers). The three `parse-*.py` scripts
  are now thinner and consistent in behavior
- Fix `Next:` hint in `parse-ai-sdk.py` (3 call sites) and `parse-claude-docs.py`
  (2 call sites) which referenced the pre-rename script name
  (`parse-llms-txt.py`). Firebase was already correct; all three now derive the
  hint from `sys.argv[0]`
- No user-visible behavior change beyond the `Next:` hint fix; all other
  subcommand stdout/stderr is byte-identical to 0.2.0
- Unify 3 SKILL.md structure: add `context: fork` / `model: sonnet` frontmatter
  and "出力フォーマット" / "ルール" sections to `researching-claude-docs`;
  patch-bump SKILL versions (ai-sdk 3.0.1 / claude-docs 2.0.1 / firebase 1.0.1)
- Update README: Python requirement corrected to 3.10+ (parse-\*.py uses PEP 604
  syntax; only `_common.py` is 3.8+-compatible via `from __future__ import annotations`);
  add `scripts/_common.py` row to Components table and a paragraph on the shared
  helper layer to the maintenance notes
- Use `os.path.realpath(__file__)` (not `abspath`) when prepending the script
  directory to `sys.path` in the three `parse-*.py` scripts, so symlinked
  invocations cannot be shadowed by an unrelated `_common.py` sitting next
  to the symlink. Verified with an adversarial test (Codex Review P2 feedback
  on PR #3)
- Thread `min_level` through `_common.extract_content` (default 2) and have
  `parse-ai-sdk.py` pass `min_level=1` explicitly. The previous hardcoded
  `min_level=1` meant `cmd_sections` (H2+) and `cmd_content`'s internal
  heading lookup (H1+) disagreed in `parse-firebase.py`, which hands the raw
  page (H1 included) to `extract_content` — a Firebase page with an H1 and
  an H2 sharing the same title could have `content` match the H1 and return
  nearly the whole document instead of the intended H2 section. Claude docs
  and Firebase `content` output is now byte-identical to 0.2.0 again (Codex
  Review P2 feedback on PR #3 commit `e449a21`)

## [0.2.0] - 2026-04-15

- Add `researching-firebase` skill (Firebase docs progressive loader)
- Add `parse-firebase.py` script (per-page on-demand fetch; no llms-full.txt available)
- Use collision-resistant cache filenames (readable path + sha1 hash suffix) so
  Firebase URLs differing only by `/` vs `_` no longer share a cache file
- Update plugin description and keywords to include Firebase
- Update marketplace.json entry and root README

## [0.1.0] - 2026-04-14

- Initial release
- `researching-claude-docs` skill (Claude Code + Platform docs)
- `researching-ai-sdk` skill (Vercel AI SDK docs)
- Script paths updated to use `${CLAUDE_PLUGIN_ROOT}`
