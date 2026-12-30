// Exercise the actual pre-checkout authorization step with no network or token.
const { readFileSync } = require('node:fs')
const { resolve } = require('node:path')
const assert = require('node:assert/strict')
const test = require('node:test')
const { Script } = require('node:vm')

const workflow = readFileSync(resolve(__dirname, '../.github/workflows/build.yml'), 'utf8').replaceAll('\r\n', '\n')
const script = workflow.split('          script: |\n')[1].split('\n\n  create:')[0]
const authorize = new Script('(async () => {\n' + script + '\n})()')
const sha = '9'.repeat(40)
const branch = 'codex/cross-platform-mvp'
const all = ['macos', 'linux', 'windows']
const names = ['MVP gate', ...all.flatMap(h => ['create', 'edit', 'check'].map(s => s + ' (' + h + ')'))]

async function dispatch({env, permission, ref, head, workflowSHA, prior, missing} = {}) {
  const outputs = {}
  const permissionLevel = ({username}) => ({data: {permission: permission?.[username] || 'admin'}})
  const repos = {
    getCollaboratorPermissionLevel: permissionLevel,
    getContent: ({ref}) => ({data: {sha: ref === 'main' ? 'reviewed' : workflowSHA || 'reviewed'}})
  }
  const actions = {
    getWorkflow: () => ({data: {id: 55}}),
    getWorkflowRun: () => ({data: {
      workflow_id: 55, run_attempt: 1, event: 'workflow_dispatch', head_branch: branch,
      head_sha: sha, conclusion: 'success', display_title: 'WATCAD verify all ' + sha, ...prior
    }}),
    listJobsForWorkflowRun: () => ({data: {
      jobs: names.map(name => ({name, conclusion: name === missing ? 'skipped' : 'success'}))
    }})
  }
  await authorize.runInNewContext({
    process: {env: {
      MODE: 'candidate', TARGET: 'all', VERIFIED: '123', EXPECT: sha, TRIGGER: 'trigger',
      GITHUB_RUN_ATTEMPT: '1', GITHUB_REPOSITORY: 'watlablog/watcad', ...env
    }},
    context: {sha, ref: ref || 'refs/heads/' + branch, actor: 'actor', repo: {}},
    core: {setOutput: (name, value) => { outputs[name] = value }},
    github: {rest: {repos, actions, git: {getRef: () => ({data: {object: {sha: head || sha}}})}}}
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
    {env: {MODE: 'verify'}}, {env: {GITHUB_REPOSITORY: 'other/watcad'}}
  ]) await assert.rejects(dispatch(invalid))
})

test('all nine peer jobs and gate must have passed on the same verification', async () => {
  for (const missing of names) await assert.rejects(dispatch({missing}), /Missing verification/)
  for (const prior of [
    {head_sha: 'other'}, {head_branch: 'main'}, {run_attempt: 2}, {workflow_id: 77},
    {event: 'pull_request'}, {conclusion: 'cancelled'}, {display_title: 'WATCAD diagnostics all ' + sha}
  ]) await assert.rejects(dispatch({prior}), /approved verification/)
})
