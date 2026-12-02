export const meta = {
  name: 'review-sweep',
  description: 'Review commits that were merged without review and return the findings that survive a check',
  whenToUse: 'After fast-mode development: sweep the merged range base..head, then file the confirmed findings as tickets',
  phases: [
    { title: 'Scope', detail: 'group the changed files of the range into review areas' },
    { title: 'Review', detail: 'one reviewer per area' },
    { title: 'Verify', detail: 'one skeptic per finding' },
  ],
}

// Agent types of this plugin. A plugin's agents are listed as <plugin name>:<agent name>; the bare names
// would pick up unrelated definitions of the same name in the user's or the project's own agents directory.
const REVIEWER = 'autonomous-dev:reviewer'

// Read-only. Nothing is edited and no ticket is filed here: the caller files the confirmed findings
// in the project's tracker and then moves its "reviewed up to" mark to head.
const USAGE = [
  'review-sweep needs args:',
  '{ dir: "<absolute path of the checkout to read>", base: "<last reviewed commit>", head: "<commit to review up to>" (default HEAD),',
  '  focus: "<what matters most in this project, known risks>" (optional),',
  '  groups: [{ name, paths: ["<path or directory>"] }] (optional: skip the grouping step),',
  '  max_groups: 8 (optional), reviewer: { model, effort } (optional, default opus/high) }',
].join('\n')

const GROUPS_SCHEMA = {
  type: 'object',
  properties: {
    commits: { type: 'integer' },
    groups: {
      type: 'array',
      items: {
        type: 'object',
        properties: {
          name: { type: 'string' },
          paths: { type: 'array', items: { type: 'string' } },
          risk: { type: 'string', enum: ['high', 'normal'], description: 'high: deletes or rewrites stored data, money, auth, concurrency' },
        },
        required: ['name', 'paths', 'risk'],
      },
    },
    left_out: { type: 'array', items: { type: 'string' }, description: 'changed paths you put in no group, with the reason' },
  },
  required: ['commits', 'groups', 'left_out'],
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
          commit: { type: 'string', description: 'the commit of the range that introduced it, if known' },
        },
        required: ['severity', 'file', 'summary', 'failure_scenario'],
      },
    },
    not_checked: { type: 'string' },
  },
  required: ['findings', 'not_checked'],
}
const VERDICT_SCHEMA = {
  type: 'object',
  properties: {
    real: { type: 'boolean' },
    in_range: { type: 'boolean', description: 'false when the defect was already there before base' },
    reason: { type: 'string', description: 'what you read or ran that decides it' },
  },
  required: ['real', 'in_range', 'reason'],
}

const a = args
if (!a || typeof a !== 'object' || typeof a.dir !== 'string' || !a.dir.startsWith('/') || !a.base) return { error: 'args.dir (absolute path) and args.base are required', usage: USAGE }
if (Array.isArray(a.groups) && a.groups.some((g) => !g || typeof g.name !== 'string' || !Array.isArray(g.paths) || !g.paths.length)) return { error: 'args.groups[].name and paths (non-empty array) are required', usage: USAGE }
const head = a.head || 'HEAD'
const range = `${a.base}..${head}`
const cap = a.max_groups || 8
const rev = { model: 'opus', effort: 'high', ...(a.reviewer || {}) }
const focus = a.focus ? `\n\n## What matters in this project\n${a.focus}` : ''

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

phase('Scope')
let groups = Array.isArray(a.groups) && a.groups.length ? a.groups.map((g) => ({ risk: 'normal', ...g })) : null
let commits = null, leftOut = []
if (!groups) {
  const scope = await agent(
    `In the git checkout ${a.dir}, look at the range ${range} with read-only git commands (git -C ${a.dir} log --oneline ${range}; git -C ${a.dir} diff --stat ${range}). Do not edit anything and do not check out another commit.\n\nGroup the changed source and test files into at most ${cap} review areas, so that files that work together are reviewed together (a module with its tests and its callers). Leave out generated files, lock files and pure documentation, and list them in left_out. Mark an area high risk when the change deletes or rewrites stored data, or touches money, auth or concurrency. Return the number of commits in the range.`,
    { label: 'scope', phase: 'Scope', model: 'sonnet', effort: 'medium', schema: GROUPS_SCHEMA })
  if (!scope) return { error: 'the scope step returned nothing', range }
  commits = scope.commits
  leftOut = scope.left_out
  groups = scope.groups
}
if (!groups.length) return { range, commits, confirmed: [], rejected: [], note: 'nothing to review in this range', left_out: leftOut }
if (groups.length > cap) {
  log(`review-sweep: ${groups.length} areas, reviewing the first ${cap}; not reviewed: ${groups.slice(cap).map((g) => g.name).join(', ')}`)
}
const dropped = groups.slice(cap).map((g) => g.name)
groups = groups.slice(0, cap)

const results = await pipeline(
  groups,
  (g) => reviewer(
    `Review what the range ${range} changed in one area of the git checkout ${a.dir}.\n\n## Area: ${g.name}\nPaths: ${g.paths.join(', ')}\n\nRead the diff of these paths (git -C ${a.dir} diff ${range} -- <paths>) and the current code around it, including callers outside the area. These commits were merged without review. Find defects they added: wrong results, lost or corrupted data, broken callers, races, behaviour changed with no test. Confirm each one against the code (run read-only checks or the tests if that settles it) before you report it. Report only defects, not style. Do not edit anything and do not check out another commit.${focus}`,
    { label: `review:${g.name}`, phase: 'Review', model: rev.model, effort: g.risk === 'high' ? 'xhigh' : rev.effort, schema: FINDINGS_SCHEMA }),
  (found, g) => !found ? { area: g.name, reviewed: false, verdicts: [] } : parallel(found.findings.map((f) => () =>
    agent(
      `Someone claims this defect exists in the git checkout ${a.dir}, introduced in the range ${range}. Try to refute it by reading the code and, if it helps, running read-only checks or the tests. Do not edit anything.\n\nFile: ${f.file}${f.line ? ':' + f.line : ''}\nClaim: ${f.summary}\nSaid to fail when: ${f.failure_scenario}\n\nreal = true only if you could confirm the failure yourself. in_range = false if the same defect was already there before ${a.base} (check with git -C ${a.dir} show ${a.base}:<path>).`,
      { label: `verify:${f.file}`, phase: 'Verify', model: 'sonnet', effort: 'high', schema: VERDICT_SCHEMA })
      // A verify agent() that throws would make parallel() drop the finding from every list. Treat it like one
      // that returned nothing, so the finding lands in unverified.
      .catch((e) => { log(`review-sweep: could not verify ${f.file}: ${String(e && e.message)}`); return null })
      .then((v) => ({ ...f, area: g.name, verdict: v }))
  )).then((vs) => ({ area: g.name, reviewed: true, not_checked: found.not_checked, verdicts: vs.filter(Boolean) })),
)

const done = results.filter(Boolean)
const all = done.flatMap((r) => r.verdicts)
const strip = (f) => ({ area: f.area, severity: f.severity, file: f.file, line: f.line, summary: f.summary, failure_scenario: f.failure_scenario, commit: f.commit, checked: f.verdict ? f.verdict.reason : '' })
return {
  range, commits,
  confirmed: all.filter((f) => f.verdict && f.verdict.real && f.verdict.in_range).map(strip),
  older: all.filter((f) => f.verdict && f.verdict.real && !f.verdict.in_range).map(strip),   // real, but already there before base
  rejected: all.filter((f) => f.verdict && !f.verdict.real).map(strip),
  unverified: all.filter((f) => !f.verdict).map(strip),
  areas: done.map((r) => ({ area: r.area, reviewed: r.reviewed, not_checked: r.not_checked || '' })),
  not_reviewed: [...dropped, ...groups.filter((g, i) => !results[i] || !results[i].reviewed).map((g) => g.name)],
  left_out: leftOut,
  reviewer: plainReviewer ? 'plain agent (the reviewer definition was not available)' : REVIEWER,
}
