// The disposable server and owner account come from test_review_buttons.py.
const assert = require('node:assert/strict')
const { join } = require('node:path')
const { chromium } = require('playwright')
const url = process.env.REVIEW_STUDIO_URL
assert.match(url, /^http:\/\/127\.0\.0\.1:\d+$/)
const project = 'outpost'
const password = 'amber-otter-lantern-42'
const button = (p, name) => p.getByRole('button', { name, exact: true })
const errors = []
const shots = process.env.REVIEW_ACTIVITY_SHOTS
async function pageFor(browser, username, width) {
  const page = await browser.newPage({viewport: {width, height: 850}, isMobile: width < 500, hasTouch: width < 500})
  page.setDefaultTimeout(8000)
  page.on('pageerror', e => errors.push(e.message))
  assert((await page.request.post(url + '/api/auth/login', {data: {username, password}})).ok())
  return page
}
async function snap(page, name) {
  if (shots) await page.screenshot({path: join(shots, name + '.png')})
  assert(await page.evaluate(() => {
    const e = document.querySelector('.dr-body')
    return !!e && e.scrollWidth <= e.clientWidth + 1 && document.documentElement.scrollWidth <= innerWidth + 1
  }), name)
}
;(async () => {
  const browser = await chromium.launch({executablePath: process.env.CHROME_BIN})
  try {
    const owner = await pageFor(browser, 'studio', 1280)
    async function post(path, data) {
      const res = await owner.request.post(url + '/api/' + path, {data})
      assert(res.ok(), path + ' ' + res.status())
      return res.json()
    }
    await post('projects', {slug: project, name: 'Outpost'})
    const {user} = await post('admin/users', {username: 'painter', display_name: 'River artist', password})
    await post('admin/users/' + user.id + '/grants', {
      scope_type: 'dept', project_slug: project, scope_value: 'art', permission: 'contributor',
    })
    const {key} = await post('admin/api-keys', {name: 'Test producer', project_slug: project})
    async function tool(name, args) {
      const response = await owner.request.post(url + '/mcp', {
        headers: {'X-API-Key': key}, data: {jsonrpc:'2.0', id:1, method:'tools/call', params:{name,arguments:{project,...args}}},
      })
      const result = (await response.json()).result
      assert(result && !result.isError, name)
      return result.structuredContent
    }
    const item = {expected_version:0, outcome_md:'Find a path', criteria:['See the water'], state:'confirmed'}
    await tool('update_roadmap', {changes:[
      {...item, kind:'milestone', item_id:'M1', title:'First steps', idempotency_key:'milestone-first'},
      {...item, kind:'feature', item_id:'F-001', title:'A clear route', milestone_id:'M1', idempotency_key:'trail-first'},
    ]})
    const {wo} = await tool('create_work_order', {title:'Walk to the riverbank', dept:'engineering',
      milestone_id:'M1', feature_id:'F-001', brief_md:'Check the approach.', idempotency_key:'test-walk'})
    await owner.goto(url + '/?project=' + project + '&view=production&wo=' + wo)
    await button(owner, 'Ask a department').first().click()
    const desk = owner.locator('.dr-dialog')
    await button(desk, 'New request').click()
    await desk.getByLabel('Request type').selectOption('review')
    await desk.getByLabel('To department').selectOption('art')
    await desk.getByLabel('Specialist').selectOption('art-director')
    await desk.getByLabel('Require a response', {exact:false}).check()
    await desk.locator('textarea').fill('Can you check the riverbank silhouette before we publish?')
    await snap(owner, 'department-request')
    await button(desk, 'Send request').click()
    await desk.getByText('Open · Required').waitFor()
    await button(desk, 'Close requests').click()
    const phone = await pageFor(browser, 'painter', 390)
    await phone.goto(url + '/?project=' + project)
    await button(phone, 'Later').tap()
    await phone.locator('.notif-bell:visible').first().click()
    await phone.locator('.notif-item').filter({hasText: wo}).first().click()
    const thread = phone.locator('.dr-dialog')
    await thread.getByLabel('Action').selectOption('resolve')
    await thread.getByLabel('Reviewed Git commit').fill('a'.repeat(40))
    await thread.locator('textarea').fill('Both riverbank views are clear.')
    await snap(phone, 'department-signoff')
    await button(thread, 'Sign off commit').click()
    await thread.getByText('Resolved', {exact:true}).waitFor()
    await snap(phone, 'department-resolved')
    await owner.goto(url + '/?project=' + project + '&view=production')
    await button(owner, 'Department requests').first().click()
    await desk.getByLabel('Include closed').check()
    await desk.locator('.dr-list button').first().click()
    await desk.getByText('Both riverbank views are clear.').waitFor()
    assert.deepEqual(errors, [])
    console.log('PASS department requests, notification, mobile sign-off and history')
  } catch (err) {
    for (const ctx of browser.contexts()) for (const p of ctx.pages()) {
      console.error((await p.locator('body').innerText()).slice(-590))
      if (shots) await p.screenshot({path: join(shots, 'department-error-' + p.viewportSize().width + '.png')})
    }
    throw err
  } finally { await browser.close() }
})().catch(e => {console.error(e); process.exitCode = 1})
