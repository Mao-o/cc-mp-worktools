"""両 hook 共有のロジック。

- matcher: last-match-wins 判定 (basename 形 = fnmatch / path 形 = project root
  相対 path に対する gitignore 準拠 translator、0.24.0)
- patterns: patterns.txt / patterns.local.txt のロード
- nonblocking: hook が読み書きする自分のファイル (patterns・git の pointer・ログ・
  stop-ack) を待たずに開き、通常のファイルだけを使う (0.36.7)

ログや envelope 依存は含めない (両 hook で方針が違うため呼出側に委譲する)。
"""
