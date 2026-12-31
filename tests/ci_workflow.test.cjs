// Exercise the actual pre-checkout authorization step with no network or token.
const { readFileSync } = require('node:fs')
const { resolve } = require('node:path')
const assert = require('node:assert/strict')
const test = require('node:test')
const { Script } = require('node:vm')

const workflow = readFileSync(resolve(__dirname, '../.github/workflows/build.yml'), 'utf8').replaceAll('\r\n', '\n')
const script = workflow.split(/\n          script: (?:&\w+ )?\|\n/)[1].split('\n\n  create:')[0]
const authorize = new Script('(async () => {\n' + script + '\n})()')
const sha = '9'.repeat(40)
const branch = 'codex/cross-platform-mvp'
const all = ['macos', 'linux', 'windows']
const names = ['authorize', 'MVP gate', ...all.flatMap(h => ['create', 'edit', 'check'].map(s => s + ' (' + h + ')'))]

async function dispatch({env, permission, ref, head, workflowSHA, prior, current, missing, mutateJobs} = {}) {
  const outputs = {}
  const config = {
    MODE: 'candidate', TARGET: 'all', VERIFIED: '123', EXPECT: sha, TRIGGER: 'trigger',
    GITHUB_RUN_ID: '456', GITHUB_RUN_ATTEMPT: '1', GITHUB_REPOSITORY: 'watlablog/watcad', ...env
  }
  const permissionLevel = ({username}) => ({data: {permission: permission?.[username] || 'admin'}})
  const repos = {
    getCollaboratorPermissionLevel: permissionLevel,
    getContent: ({ref}) => ({data: {sha: ref === 'main' ? 'reviewed' : workflowSHA || 'reviewed'}})
  }
  const common = {workflow_id: 55, run_attempt: 1, event: 'workflow_dispatch', head_branch: branch, head_sha: sha}
  const live = {
    ...common, id: 456, created_at: '2026-12-31T12:57:12Z',
    actor: {login: 'actor'}, triggering_actor: {login: 'trigger'},
    display_title: `WATCAD ${config.MODE} ${config.TARGET} ${sha}`, ...current
  }
  const verified = {
    ...common, id: 123, updated_at: '2026-12-31T07:40:00Z',
    actor: {login: 'initiator'}, triggering_actor: {login: 'reviewer'},
    status: 'completed', conclusion: 'success', display_title: 'WATCAD verify all ' + sha, ...prior
  }
  const actions = {
    getWorkflow: () => ({data: {id: 55, path: '.github/workflows/build.yml', state: 'active'}}),
    getWorkflowRun: ({run_id}) => ({data: run_id === '456' ? live : verified})
  }
  const request = (path, args) => {
    assert.equal(path, 'GET /repos/{owner}/{repo}/actions/runs/{run_id}/attempts/{attempt_number}/jobs')
    assert.equal(args.run_id, '123')
    assert.equal(args.attempt_number, verified.run_attempt)
    const jobs = names.map(name => ({
      name, status: 'completed', run_id: 123, head_sha: sha, run_attempt: verified.run_attempt,
      conclusion: name === missing ? 'skipped' : 'success'
    }))
    const data = {jobs, total_count: jobs.length}
    mutateJobs?.(data)
    return {data}
  }
  await authorize.runInNewContext({
    process: {env: config},
    context: {sha, ref: ref || 'refs/heads/' + branch, actor: 'actor', repo: {}},
    core: {setOutput: (name, value) => { outputs[name] = value }},
    github: {request, rest: {repos, actions, git: {getRef: () => ({data: {object: {sha: head || sha}}})}}}
  })
  return outputs
}

test('verification selects the requested matrix without enabling retention', async () => {
  for (const [MODE, TARGET, hosts, multi] of [
    ['diagnostics', 'all', all, 'no'], ['verify', 'macos-linux', all.slice(0, 2), 'yes'],
    ['verify', 'windows', ['windows'], 'no'], ['verify', 'all', all, 'yes']
  ]) {
    const out = await dispatch({env: {MODE, TARGET, VERIFIED: ''}})
    assert.deepEqual(JSON.parse(out.matrix).include.map(row => row.host), hosts)
    assert.equal(out.platforms, hosts.join(','))
    assert.equal(out.multi, multi)
  }
})

test('candidate requires an administrator, the reviewed workflow and the designated SHA', async () => {
  assert.equal((await dispatch()).multi, 'yes')
  for (const invalid of [
    {ref: 'refs/heads/main'}, {head: 'moved'}, {workflowSHA: 'changed'},
    {permission: {actor: 'write'}}, {permission: {trigger: 'write'}}, {env: {GITHUB_RUN_ATTEMPT: '2'}},
    {env: {EXPECT: 'other'}}, {env: {TARGET: 'windows'}}, {env: {VERIFIED: ''}},
    {env: {MODE: 'verify'}}, {env: {GITHUB_REPOSITORY: 'other/watcad'}}, {env: {VERIFIED: '456'}},
    {env: {VERIFIED: '123.0'}}, {env: {TRIGGER: 'other'}}
  ]) await assert.rejects(dispatch(invalid))
})

test('candidate reruns recheck both initiators independently of the original authorization', async () => {
  const rerun = {env: {GITHUB_RUN_ATTEMPT: '3'}, current: {run_attempt: 3}, prior: {run_attempt: 2}}
  const approved = await dispatch(rerun)
  assert.equal(approved.multi, 'yes')
  assert.equal(approved.verified_attempt, '2')
  for (const actor of ['actor', 'trigger', 'initiator', 'reviewer']) {
    await assert.rejects(dispatch({...rerun, permission: {[actor]: 'write'}}), /Administrator required/)
  }
  for (const field of [
    {id: 123}, {created_at: null}, {actor: {login: 'other'}}, {triggering_actor: {login: 'other'}},
    {triggering_actor: null}, {run_attempt: 2}, {head_sha: 'old'}, {workflow_id: 77},
    {display_title: 'WATCAD verify all ' + sha}, {head_branch: 'main'}, {event: 'push'}
  ]) await assert.rejects(dispatch({...rerun, current: {...rerun.current, ...field}}))
})

test('all nine peer jobs, authorization and gate must have passed on the same verification', async () => {
  for (const missing of names) await assert.rejects(dispatch({missing}), /Missing verification/)
  for (const prior of [
    {head_sha: 'other'}, {head_branch: 'main'}, {run_attempt: 0}, {workflow_id: 77}, {id: 456},
    {updated_at: '2026-12-31T12:57:13Z'}, {updated_at: null}, {updated_at: 'unavailable'},
    {status: 'in_progress'}, {triggering_actor: null}, {event: 'pull_request'},
    {conclusion: 'cancelled'}, {display_title: 'WATCAD diagnostics all ' + sha}
  ]) await assert.rejects(dispatch({prior}))
})

test('prior verify must have a complete unambiguous effective attempt', async () => {
  for (const mutateJobs of [
    d => { d.total_count++ },
    d => { d.total_count++; d.jobs.push(d.jobs[1]) },
    d => { d.jobs[1].run_attempt = 1 },
    d => { d.jobs[2].run_id = 456 },
    d => { d.jobs[1].head_sha = 'old' },
    d => { d.jobs[2].status = 'queued' }
  ]) await assert.rejects(dispatch({prior: {run_attempt: 2}, mutateJobs}), /Missing verification/)
})

test('each partial job authorizes before checkout and again before saving trial wheels', () => {
  const job = name => workflow.split('\n  ' + name + ':\n')[1].split(/\n  \w+:\n/)[0]
  const auth = job('authorize')
  assert.match(auth, /- &auth\n/)
  assert.match(auth, /env: &authEnv/)
  assert.match(auth, /TRIGGER: \$\{\{ github.triggering_actor \}\}/)
  assert.match(auth, /with: &authScript/)
  const create = job('create')
  assert.match(create, /steps: &native\n      - \*auth\n      - &checkout/)
  for (const stage of ['edit', 'check', 'candidate']) assert.match(job(stage), /steps: \*native/)
  assert.match(job('gate'), /steps:\n      - \*auth\n/)
  const recheck = create.indexOf('Recheck administrator before candidate upload')
  const upload = create.lastIndexOf('uses: actions/upload-artifact@')
  assert.ok(recheck > create.indexOf('Verify native installation') && recheck < upload)
  const steps = create.slice(recheck, upload)
  assert.match(steps, /uses: actions\/github-script@/)
  assert.match(steps, /env: \*authEnv\n        with: \*authScript/)
  assert.equal(steps.match(/if: github.job == 'candidate' && inputs.mode == 'candidate'/g)?.length, 2)
  assert.doesNotMatch(steps, /continue-on-error|always\(/)
})
