export const meta = {
  name: 'dev-fast',
  description: 'Implement tickets lane by lane with no review stage (review only tickets marked careful)',
  whenToUse: 'Projects in the fast development mode: implementation lanes run back to back and review happens later with the review-sweep workflow of this plugin',
  phases: [
    { title: 'Implement', detail: 'one implementer per ticket, tickets of a lane in order' },
    { title: 'Review', detail: 'only tickets marked careful: review, one fix round, re-check' },
  ],
}

// Agent types of this plugin. A plugin's agents are listed as <plugin name>:<agent name>; the bare names
// would pick up unrelated definitions of the same name in the user's or the project's own agents directory.
const REVIEWER = 'autonomous-dev:reviewer'
const IMPLEMENTER = 'autonomous-dev:implementer'

// The shape of this workflow is fixed on purpose: every ticket is implemented, and only tickets
// marked careful get review -> one fix round -> re-check. Do not add a review stage for the others.
const REVIEW_ALL = false

const USAGE = [
  'dev-fast needs args:',
  '{ lanes: [{ dir: "<absolute path of a linked git worktree>", tickets: [{ id: "<ticket id>", brief: "<goal, scope, done condition>", careful: false }] }],',
  '  common: "<text added to every brief: test command, constraints>" (optional),',
  '  implementer: { model: "sonnet"|"opus", effort: "high"|"xhigh" } (optional, default sonnet/xhigh),',
  '  reviewer: { model, effort } (optional, default opus/high) }',
  'One lane = one worktree. Tickets of a lane run in order; lanes run in parallel.',
].join('\n')

const IMPL_SCHEMA = {
  type: 'object',
  properties: {
    status: { type: 'string', enum: ['done', 'partial', 'blocked'] },
    committed: { type: 'boolean' },
    commits: { type: 'array', items: { type: 'string' }, description: 'hashes of the commits you made, oldest first' },
    report: { type: 'string', description: 'your full report in the usual fixed format' },
  },
  required: ['status', 'committed', 'commits', 'report'],
}
const FINDINGS_SCHEMA = {
  type: 'object',
  properties: {
    findings: {
      type: 'array',
      items: {
        type: 'object',
        properties: {
          severity: { type: 'string', enum: ['important', 'nit'] },
          file: { type: 'string' },
          line: { type: 'integer' },
          summary: { type: 'string' },
          failure_scenario: { type: 'string', description: 'concrete input or state that gives a wrong result' },
        },
        required: ['severity', 'file', 'summary', 'failure_scenario'],
      },
    },
    not_checked: { type: 'string', description: 'what you could not check, or empty' },
  },
  required: ['findings', 'not_checked'],
}
const RECHECK_SCHEMA = {
  type: 'object',
  properties: {
    unresolved: { type: 'array', items: { type: 'string' }, description: 'summaries of the listed findings that are still present' },
    new_problems: { type: 'array', items: { type: 'string' }, description: 'defects the fix itself introduced' },
  },
  required: ['unresolved', 'new_problems'],
}

function problem(a) {
  if (!a || typeof a !== 'object' || !Array.isArray(a.lanes) || !a.lanes.length) return 'args.lanes is missing or empty'
  const dirs = new Set()
  for (const [i, l] of a.lanes.entries()) {
    if (!l || typeof l.dir !== 'string' || !l.dir.startsWith('/')) return `lanes[${i}].dir must be an absolute path`
    // Compare without trailing slashes: /w/a and /w/a/ are the same worktree.
    const dir = l.dir.replace(/\/+$/, '') || '/'
    if (dirs.has(dir)) return `lanes[${i}].dir is used by two lanes (one lane = one worktree)`
    dirs.add(dir)
    if (!Array.isArray(l.tickets) || !l.tickets.length) return `lanes[${i}].tickets is missing or empty`
    for (const [j, t] of l.tickets.entries()) if (!t || !t.id || !t.brief) return `lanes[${i}].tickets[${j}] needs id and brief`
  }
  return ''
}

const bad = problem(args)
if (bad) return { error: bad, usage: USAGE }

const impl = { model: 'sonnet', effort: 'xhigh', ...(args.implementer || {}) }
const rev = { model: 'opus', effort: 'high', ...(args.reviewer || {}) }
const common = args.common ? `\n\n## Common to every ticket\n${args.common}` : ''

function implBrief(lane, t) {
  return `Implement ticket ${t.id} in the git worktree ${lane.dir} (you are its only user; commit there, never push, never merge into another branch).\n\n## Ticket ${t.id}\n${t.brief}${common}\n\nDo not close or edit the ticket in the tracker. Return the commit hashes you made and your full report.`
}

// The reviewer agent type is used when the session knows it. A plugin enabled after the session started is not
// visible until a restart; then the same review runs on a plain agent with the read-only rules inline (and says so).
const READ_ONLY = '\n\nYou are a reviewer. Read only: do not create, edit or delete files, do not run git commands that change anything (commit, checkout, reset, stash, merge, push), read older versions with git show <rev>:<path>, call no external service. Report only defects you confirmed yourself; put what you could not confirm under not checked. No style remarks.'
let plainReviewer = false
async function reviewer(prompt, opts) {
  if (!plainReviewer) {
    try { return await agent(prompt, { ...opts, agentType: REVIEWER }) } catch (e) {
      if (!/not found/i.test(String(e && e.message))) throw e
      plainReviewer = true
      log(`${REVIEWER} is not available in this session: reviewing with a plain agent (restart the session to pick up the definition)`)
    }
  }
  return agent(prompt + READ_ONLY, opts)
}

async function review(lane, t, done) {
  const found = await reviewer(
    `Review the change for ticket ${t.id} in the git worktree ${lane.dir}. Commits (oldest first): ${done.commits.join(' ') || '(none reported: read the latest commits on HEAD that belong to this ticket)'}.\n\n## What the change was asked to do\n${t.brief}${common}\n\nFind defects the change adds or leaves: wrong results, lost or corrupted data, broken callers, behaviour the ticket asked for that is missing, changed behaviour with no test. Confirm each one against the code before you report it. Do not edit anything.`,
    { label: `review:${t.id}`, phase: 'Review', model: rev.model, effort: rev.effort, schema: FINDINGS_SCHEMA })
  if (!found) return { reviewed: false, findings: [], note: 'the reviewer returned nothing' }
  const important = found.findings.filter((f) => f.severity === 'important')
  if (!important.length) return { reviewed: true, findings: found.findings, not_checked: found.not_checked, fixed: false }
  const list = important.map((f, i) => `${i + 1}. ${f.file}${f.line ? ':' + f.line : ''} — ${f.summary}\n   fails when: ${f.failure_scenario}`).join('\n')
  // A fix or re-check agent() that throws (an exhausted budget, for example) must not take the review's findings and
  // the fix commits down with it: keep them in the result and say what failed.
  let fix
  try {
    fix = await agent(
      `A review of your change for ticket ${t.id} in the git worktree ${lane.dir} found the defects below. Fix each one (or say in the report why it is not a defect), add or fix the tests, and commit there. Do not widen the scope.\n\n## Defects\n${list}\n\n## Ticket ${t.id}\n${t.brief}${common}`,
      { label: `fix:${t.id}`, phase: 'Review', agentType: IMPLEMENTER, model: impl.model, effort: impl.effort, schema: IMPL_SCHEMA })
  } catch (e) {
    return { reviewed: true, findings: found.findings, not_checked: found.not_checked, fixed: false, note: `the fix agent failed (${String(e && e.message)}): the defects are still open` }
  }
  if (!fix) return { reviewed: true, findings: found.findings, not_checked: found.not_checked, fixed: false, note: 'the fix agent returned nothing: the defects are still open' }
  let again = null
  try {
    again = await reviewer(
      `Re-check a fix in the git worktree ${lane.dir} (ticket ${t.id}). Fix commits: ${fix.commits.join(' ') || '(none reported)'}.\n\nFor each defect below, say whether it is still present. Also report defects that the fix itself introduced. Check only these; this is not a new full review. Do not edit anything.\n\n${list}`,
      { label: `recheck:${t.id}`, phase: 'Review', model: rev.model, effort: rev.effort, schema: RECHECK_SCHEMA })
  } catch (e) {
    log(`${lane.dir}: re-check of ${t.id} failed: ${String(e && e.message)}`)
  }
  return { reviewed: true, findings: found.findings, not_checked: found.not_checked, fixed: true, fix_commits: fix.commits, fix_report: fix.report,
    unresolved: again ? again.unresolved : null, new_problems: again ? again.new_problems : null,
    ...(again ? {} : { note: 'the re-check returned nothing: the fix is not confirmed' }) }
}

async function runLane(lane) {
  const out = []
  for (const [k, t] of lane.tickets.entries()) {
    // An agent() that cannot start (the implementer type is not visible in this session, for example) must not
    // take the lane down without a trace: record why, and stop the lane like any other ticket that did not finish.
    let done
    try {
      done = await agent(implBrief(lane, t), { label: `implement:${t.id}`, phase: 'Implement', agentType: IMPLEMENTER, model: impl.model, effort: impl.effort, schema: IMPL_SCHEMA })
    } catch (e) {
      done = { status: `could not run: ${String(e && e.message)}`, committed: false, commits: [], report: '' }
    }
    if (!done || done.status === 'blocked' || !done.committed) {
      const rest = lane.tickets.slice(k + 1).map((x) => x.id)
      out.push({ id: t.id, status: done ? done.status : 'no result', committed: !!(done && done.committed), report: done ? done.report : '', review: null })
      if (rest.length) log(`${lane.dir}: stopped after ${t.id} (${done ? done.status : 'no result'}); not started: ${rest.join(', ')}`)
      out.push(...rest.map((id) => ({ id, status: 'not started', committed: false, report: '', review: null })))
      break
    }
    let r = null
    if (REVIEW_ALL || t.careful) {
      try { r = await review(lane, t, done) } catch (e) { r = { reviewed: false, findings: [], note: `the review failed: ${String(e && e.message)}` } }
    }
    out.push({ id: t.id, status: done.status, committed: true, commits: done.commits, report: done.report, review: r })
  }
  return { dir: lane.dir, tickets: out }
}

const lanes = await parallel(args.lanes.map((lane) => () => runLane(lane)))
const all = lanes.filter(Boolean).flatMap((l) => l.tickets)
return {
  mode: REVIEW_ALL ? 'careful' : 'fast',
  lanes: lanes.map((l, i) => l || { dir: args.lanes[i].dir, tickets: [], error: 'the lane failed' }),
  summary: {
    implemented: all.filter((t) => t.committed).length,
    not_done: all.filter((t) => !t.committed).map((t) => `${t.id} (${t.status})`),
    reviewed: all.filter((t) => t.review && t.review.reviewed).length,
    not_reviewed: all.filter((t) => t.committed && !(t.review && t.review.reviewed)).map((t) => t.id),
    reviewer: plainReviewer ? 'plain agent (the reviewer definition was not available)' : REVIEWER,
    open_after_review: all.filter((t) => t.review && ((t.review.unresolved || []).length || (t.review.new_problems || []).length || t.review.note)).map((t) => t.id),
  },
}
