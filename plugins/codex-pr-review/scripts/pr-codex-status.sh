#!/usr/bin/env bash
# PR の Codex レビュー状態を 1 コマンドで集計表示する。
#
# Usage:
#   pr-codex-status.sh <PR_NUMBER> [SINCE_ISO8601]
#
# 出力:
#   - reviews 一覧 (state, commit_id, submitted_at)
#   - inline comments (オプションで SINCE 以降のみ)
#   - リアクション要約 (issue body / 最新 @codex review コメント)
#   - PR mergeability + check status
#
# 依存: gh, jq (gh の --jq で代替)
#
# 罠: gh api は既定で 1 ページ (30 件) しか返さず、切られるのは常に最新 =
#     今判定すべき応答。往復の多い PR で「指摘ゼロ」を誤検出する。--paginate 必須。
#     集約 jq (last/length) は 100 件までしか正しくない (--paginate は per_page を
#     100 に自動指定するため)。101 件目から静かに壊れるので、集約は shell 側で行う。
set -euo pipefail

PR="${1:?Usage: pr-codex-status.sh <PR_NUMBER> [SINCE_ISO8601]}"
SINCE="${2:-}"

REPO=$(gh repo view --json owner,name --jq '"\(.owner.login)/\(.name)"')

# trigger = 本文が `@codex review` だけの issue comment。前後の空白 (半角スペース・タブ・改行) は落として
# 比べる (手で投稿した `@codex review` の末尾に改行が入ることがある)。ほかの語を含むコメント
# (`@codex review please` など) は trigger と数えない。本文が文字列でないときも jq を止めない (tostring)
TRIGGER_DEF='def is_trigger: (.body | tostring | test("\\A[ \\t\\r\\n]*@codex review[ \\t\\r\\n]*\\z"));'

echo "=== reviews (PR #$PR) ==="
gh api --paginate "repos/$REPO/pulls/$PR/reviews?per_page=100" \
  --jq '.[] | "\(.submitted_at) state=\(.state) commit=\(.commit_id[:10])"'

echo
echo "=== inline comments ${SINCE:+(since $SINCE)}==="
JQ='.[]'
if [[ -n "$SINCE" ]]; then
  JQ="$JQ | select(.created_at >= \"$SINCE\")"
fi
JQ="$JQ | \"\\n--- \\(.created_at) commit=\\(.commit_id[:10]) path=\\(.path):\\(.line) ---\\n\\(.body)\""
gh api --paginate "repos/$REPO/pulls/$PR/comments?per_page=100" --jq "$JQ"

echo
echo "=== reactions ==="
echo "[PR body]"
gh api --paginate "repos/$REPO/issues/$PR/reactions?per_page=100" \
  --jq '.[] | "  \(.user.login): \(.content) @ \(.created_at)"' || true

echo "[issue comments]"
gh api --paginate "repos/$REPO/issues/$PR/comments?per_page=100" \
  --jq "$TRIGGER_DEF"' .[] | select(is_trigger | not) | .id' 2>/dev/null | while read -r CID; do
  REACTIONS=$(gh api "repos/$REPO/issues/comments/$CID/reactions" --jq 'length' 2>/dev/null || echo 0)
  if [[ "$REACTIONS" -gt 0 ]]; then
    echo "  comment $CID:"
    gh api "repos/$REPO/issues/comments/$CID/reactions" \
      --jq '.[] | "    \(.user.login): \(.content) @ \(.created_at)"' || true
  fi
done

echo "[review comments]"
gh api --paginate "repos/$REPO/pulls/$PR/comments?per_page=100" \
  --jq '.[] | .id' 2>/dev/null | while read -r CID; do
  REACTIONS=$(gh api "repos/$REPO/pulls/comments/$CID/reactions" --jq 'length' 2>/dev/null || echo 0)
  if [[ "$REACTIONS" -gt 0 ]]; then
    echo "  review comment $CID:"
    gh api "repos/$REPO/pulls/comments/$CID/reactions" \
      --jq '.[] | "    \(.user.login): \(.content) @ \(.created_at)"' || true
  fi
done

# 最新の @codex review コメントの reaction (Codex が処理開始したか確認)
# 集約 (last) は shell 側で行う (--paginate はページごとに jq を適用するため)。
# trigger は id の順に並べる (仮定: issue comment の id は投稿順に増える)。最新と 1 つ前の trigger の
# id で、最新のサイクルの範囲を決める
TRIGGERS=$(
  gh api --paginate "repos/$REPO/issues/$PR/comments?per_page=100" \
    --jq "$TRIGGER_DEF"' .[] | select(is_trigger) | "\(.id)\t\(.created_at)"' | sort -n
)
LAST_TRIGGER_ID=$(awk -F'\t' 'NF { id = $1 } END { print id }' <<<"$TRIGGERS")
LAST_TRIGGER_AT=$(awk -F'\t' 'NF { at = $2 } END { print at }' <<<"$TRIGGERS")
PREV_TRIGGER_ID=$(awk -F'\t' 'NF { prev = id; id = $1 } END { print prev }' <<<"$TRIGGERS")
if [[ -n "$LAST_TRIGGER_ID" ]]; then
  echo "[last @codex review comment $LAST_TRIGGER_ID]"
  gh api "repos/$REPO/issues/comments/$LAST_TRIGGER_ID/reactions" \
    --jq '.[] | "  \(.user.login): \(.content) @ \(.created_at)"' || true
fi

# --- verdict ---------------------------------------------------------------
# 判定は「最新の @codex review 以降」の Codex の応答だけで行う。PR body の 👍 は前の
# サイクルのものが残り続ける (同じ人の同じ reaction は 1 つしか付かない) ため、再レビュー中に
# 古い 👍 を見て PASSED と誤判定しないようにする。trigger が無い (初回の自動レビュー) ときは
# PR 作成以降が対象。
# 応答を待たずに次の修正を push して再 trigger すると、前の依頼への 👍 や review が最新の trigger
# より後に届く。これを最新の依頼の結果と読まないよう、前の trigger コメントへの reaction は数えず、
# review は依頼時の head (書き添え) と照らす。迷う形は PASSED を出さない側 (PROCESSING / STALE /
# REVIEWED) に倒す。
# trigger の後に commit を push した場合、それまでの応答は古い head へのものなので STALE と出す
# (最新の head に対する Codex の review があれば別)。依頼時の head は pr-codex-trigger.sh が
# サマリに書き添える `codex-review-head` で知る。書き添えは最新のサイクル (1 つ前の trigger より後、
# 最新の trigger より前) の中だけを見る。GitHub の API からは push の時刻が取れないため、
# 書き添えが無いときだけ commit の日時で代用する (前に作った commit を後から push すると見逃す。
# 代用したことは latest cycle の行に出す)。head の commit 日時も取れないときは STALE と出す。
# 他の bot (CI・Dependabot など) の応答を拾わないよう、Codex の connector に絞る。
CODEX_BOT="${CODEX_BOT_LOGIN:-chatgpt-codex-connector[bot]}"
PR_INFO=$(gh api "repos/$REPO/pulls/$PR" --jq '"\(.created_at)\t\(.head.sha)"')
PR_CREATED_AT="${PR_INFO%%$'\t'*}"
HEAD_SHA="${PR_INFO#*$'\t'}"
HEAD_AT=$(gh api "repos/$REPO/commits/$HEAD_SHA" --jq '.commit.committer.date' 2>/dev/null || true)
T="${LAST_TRIGGER_AT:-$PR_CREATED_AT}"
BY_BOT="select(.user.login == \"$CODEX_BOT\")"

# 利用上限・内部エラー・環境未設定は review ではなく issue comment で届き、reaction も付かない。
# trigger と同じ秒に届くことがあるので、trigger より後かは comment の id (単調増加) で見る。
# エラーのコメントはどの依頼への応答かを持たない (仮定) ので、最新の trigger より前の依頼へのエラーが
# 後から届いても ERROR と出る。PASSED 側には倒さず、verdict の下に「前の依頼へのエラーかもしれない」と出す
if [[ -n "$LAST_TRIGGER_ID" ]]; then
  AFTER_TRIGGER="select(.id > $LAST_TRIGGER_ID)"
else
  AFTER_TRIGGER="select(.created_at > \"$T\")"
fi
LAST_BOT_COMMENT=$(
  gh api --paginate "repos/$REPO/issues/$PR/comments?per_page=100" \
    --jq ".[] | $BY_BOT | $AFTER_TRIGGER | \"\\(.created_at)\\t\\(.body | gsub(\"[\\r\\n]+\"; \" \") | .[0:200])\"" \
    | tail -1
)
BOT_ERROR=""
if [[ -n "$LAST_BOT_COMMENT" ]]; then
  echo "[last Codex issue comment] $LAST_BOT_COMMENT"
  if grep -qiE 'something went wrong|unknown error|usage limit|rate limit|reached your|try again later|create an environment' <<<"$LAST_BOT_COMMENT"; then
    BOT_ERROR="${LAST_BOT_COMMENT#*$'\t'}"
  fi
fi
REVIEWS_ON_HEAD=$(
  gh api --paginate "repos/$REPO/pulls/$PR/reviews?per_page=100" \
    --jq ".[] | $BY_BOT | select(.commit_id == \"$HEAD_SHA\") | .id" | grep -c . || true
)
# 依頼時の head: 最新のサイクルの書き添えだけを見る。前のサイクルの書き添え (古い head) と比べると、
# 書き添えの無い trigger (手で投稿した・trigger スクリプトが head を取れなかった) の後で STALE が
# 消えなくなる。範囲に無ければ commit の日時で判定する
REQUESTED_HEAD=""
if [[ -n "$LAST_TRIGGER_ID" ]]; then
  IN_CYCLE=".id < $LAST_TRIGGER_ID"
  if [[ -n "$PREV_TRIGGER_ID" ]]; then
    IN_CYCLE="$IN_CYCLE and .id > $PREV_TRIGGER_ID"
  fi
  REQUESTED_HEAD=$(
    gh api --paginate "repos/$REPO/issues/$PR/comments?per_page=100" \
      --jq ".[] | select($IN_CYCLE) | . as \$c | .body | capture(\"codex-review-head: (?<sha>[0-9a-f]{7,40})\") | \"\\(\$c.id)\\t\\(.sha)\"" \
      | sort -n | awk -F'\t' 'NF { sha = $2 } END { print sha }'
  )
fi
# 依頼時の head が分からないときは、commit の日時を依頼の時刻 (trigger が無ければ PR を作った時刻) と
# 比べる。commit の日時も取れなければ、依頼の後の push を見分けられないので STALE と出す
STALE=""
DATE_NOTE=""
if [[ "${REVIEWS_ON_HEAD:-0}" -eq 0 ]]; then
  if [[ -n "$REQUESTED_HEAD" ]]; then
    [[ "$REQUESTED_HEAD" != "$HEAD_SHA" ]] && STALE="依頼時 ${REQUESTED_HEAD:0:12} → 現在 ${HEAD_SHA:0:12}"
  elif [[ -z "$HEAD_AT" ]]; then
    STALE="依頼時の head も head の commit 日時も取れない"
  else
    DATE_NOTE=" / 依頼時の head 不明: commit 日時で判定"
    if [[ "$HEAD_AT" > "$T" ]]; then
      STALE="commit 日時 $HEAD_AT"
    fi
  fi
fi
# 最新サイクルの review。依頼時の head が分かるときは、その head か現在の head への review だけを
# 最新の依頼の結果と数える。それ以外 (前の依頼の head への review が後から届いたもの) は別に数え、
# 最新の依頼が 👍 でも PASSED にはしない (読まれていない指摘が残る)
REVIEW_COMMITS=$(
  gh api --paginate "repos/$REPO/pulls/$PR/reviews?per_page=100" \
    --jq ".[] | $BY_BOT | select(.submitted_at > \"$T\") | .commit_id"
)
REVIEWS_AFTER=0
OLD_REVIEWS_AFTER=0
while IFS= read -r C; do
  [[ -n "$C" ]] || continue
  if [[ -z "$REQUESTED_HEAD" || "$C" == "$REQUESTED_HEAD" || "$C" == "$HEAD_SHA" ]]; then
    REVIEWS_AFTER=$((REVIEWS_AFTER + 1))
  else
    OLD_REVIEWS_AFTER=$((OLD_REVIEWS_AFTER + 1))
  fi
done <<<"$REVIEW_COMMITS"
# 👍 / 👀 は、最新の trigger コメントに Codex の reaction があれば、それだけで判定する (仮定: Codex は
# 処理した trigger コメントに 👀 / 👍 を付ける)。trigger コメント自体への reaction は必ず trigger より
# 後なので、同じ秒 (created_at は秒単位) でも数える。前の trigger コメントへの reaction は、最新の
# trigger より後に付いても前の依頼の結果なので数えない。
# 最新の trigger にまだ reaction が無いときは、最新の trigger より後の issue comment と、review comment
# に T 以降に付いたものを数える (最新の trigger より前の依頼への応答を、最新の依頼の結果と読まない)。
# PR body の reaction は trigger が無い (初回の自動レビュー) ときだけ数える。
# 最新の trigger の reaction が取れないときは、ほかの surface の 👍 で PASSED と出さないよう verdict を
# 出さずに止める (set -e)
REACT_JQ=".[] | $BY_BOT | select(.created_at > \"$T\") | .content"
REACT_JQ_TRIGGER=".[] | $BY_BOT | .content"
TRIGGER_REACTS=""
if [[ -n "$LAST_TRIGGER_ID" ]]; then
  TRIGGER_REACTS=$(
    gh api --paginate "repos/$REPO/issues/comments/$LAST_TRIGGER_ID/reactions?per_page=100" --jq "$REACT_JQ_TRIGGER"
  )
fi
if [[ -n "$TRIGGER_REACTS" ]]; then
  REACTS_AFTER=$(sort -u <<<"$TRIGGER_REACTS" | tr '\n' ' ')
else
  REACTS_AFTER=$(
    {
      if [[ -z "$LAST_TRIGGER_ID" ]]; then
        gh api --paginate "repos/$REPO/issues/$PR/reactions?per_page=100" --jq "$REACT_JQ" || true
      fi
      gh api --paginate "repos/$REPO/issues/$PR/comments?per_page=100" --jq "$TRIGGER_DEF .[] | select(is_trigger | not) | select(.id > ${LAST_TRIGGER_ID:-0}) | .id" 2>/dev/null \
        | while read -r CID; do
            gh api --paginate "repos/$REPO/issues/comments/$CID/reactions?per_page=100" --jq "$REACT_JQ" || true
          done
      gh api --paginate "repos/$REPO/pulls/$PR/comments?per_page=100" --jq '.[] | .id' 2>/dev/null \
        | while read -r CID; do
            gh api --paginate "repos/$REPO/pulls/comments/$CID/reactions?per_page=100" --jq "$REACT_JQ" || true
          done
    } | sort -u | tr '\n' ' '
  )
fi

echo
echo "=== reactions summary ==="
ALL_REACTIONS=$(gh api "repos/$REPO/issues/$PR/reactions" --jq '[.[] | .content] | group_by(.) | map("\(.[0]) x\(length)") | join(", ")' 2>/dev/null || true)
echo "PR body: ${ALL_REACTIONS:-none}"
OLD_NOTE=""
if [[ "$OLD_REVIEWS_AFTER" -gt 0 ]]; then
  OLD_NOTE=" (+ 依頼時より前の head への review ${OLD_REVIEWS_AFTER} 件)"
fi
echo "latest cycle: since ${LAST_TRIGGER_AT:-(PR 作成)} / Codex reviews=${REVIEWS_AFTER}${OLD_NOTE} / reactions=${REACTS_AFTER:-none}${DATE_NOTE}"
if [[ -n "$BOT_ERROR" ]]; then
  echo "Codex verdict: ERROR (最新の @codex review 以降に Codex がエラーを返した。内容を確認して再 trigger する)"
  echo "  $BOT_ERROR"
  if [[ -n "$LAST_TRIGGER_ID" ]]; then
    if [[ -n "$PREV_TRIGGER_ID" ]]; then
      EARLIER="1 つ前の @codex review (comment $PREV_TRIGGER_ID) など"
    else
      EARLIER="PR 作成時の自動レビューなど"
    fi
    LAST_REACTS=$(sort -u <<<"$TRIGGER_REACTS" | awk '{ printf "%s%s", sep, $0; sep = " " }')
    echo "  前の依頼 (${EARLIER}) へのエラーかもしれない (コメントからはどの依頼への応答か決められない)。最新の @codex review (comment $LAST_TRIGGER_ID) への Codex の reaction: ${LAST_REACTS:-なし}"
  fi
elif [[ -n "$STALE" ]]; then
  echo "Codex verdict: STALE (最新の review 依頼より後に head が更新された: ${STALE}。pr-codex-trigger.sh で再 trigger する)"
elif [[ "$REVIEWS_AFTER" -gt 0 ]]; then
  echo "Codex verdict: REVIEWED (最新サイクルの review あり。inline 指摘を確認する)"
elif [[ " $REACTS_AFTER " == *" +1 "* && "$OLD_REVIEWS_AFTER" -gt 0 ]]; then
  echo "Codex verdict: REVIEWED (最新の依頼は 👍 だが、依頼時より前の head への review が最新の依頼の後に届いた。inline 指摘を確認する)"
elif [[ " $REACTS_AFTER " == *" +1 "* ]]; then
  echo "Codex verdict: PASSED (👍 = レビュー完了・問題なし)"
elif [[ " $REACTS_AFTER " == *" eyes "* ]]; then
  echo "Codex verdict: PROCESSING (👀 = レビュー受理・処理中、結果待ち)"
else
  echo "Codex verdict: NO REACTION (最新サイクルで未着手 or 未設定)"
fi

echo
echo "=== PR meta ==="
gh pr view "$PR" --json state,mergeable,mergeStateStatus,reviewDecision \
  --jq '"state=\(.state) mergeable=\(.mergeable) mergeStateStatus=\(.mergeStateStatus) reviewDecision=\(.reviewDecision // "(none)")"'

echo
echo "=== checks ==="
gh pr checks "$PR" 2>&1 || true
