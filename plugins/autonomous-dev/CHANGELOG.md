# Changelog

## 0.1.0

初版。手元のグローバル Skill として使っていた 2 つを plugin に移した。

- Skill `designing-autonomous-loops` (reference 4 件、ひな形のスクリプト 2 本) と `improving-relentlessly` (観点 6 件、手順書と状態ファイルのひな形) を同梱
- 移植にあわせて直した点:
  - `designing-autonomous-loops`: loop.md の必須要素を `references/unattended-run-checklist.md` に切り出し、項目に ID (`U1`〜`U14`) を振った。SKILL.md には見出しの表だけを残す
  - `improving-relentlessly`: 手順書のひな形が必須要素のどれをどこで満たすかと、欠けている点を `references/charter-conformance.md` に書いた。ひな形そのものは変えていない
  - `improving-relentlessly`: 振り返りが Skill のディレクトリを書き換えるのをやめた。数字の記録は plugin のデータ置き場に書き、Skill の改訂は案として起票する。起票先は固定せず、別リポジトリへ起票する仕組み・ソースのリポジトリのトラッカー・対象リポジトリのトラッカーの順に探して、利用者に確かめる。どれも無いときだけ記録ファイルに残す
  - 特定の環境のパスと、この plugin の外にある Skill・rule への参照を除いた
