// Run via scripts/test_review_buttons.py with the production build and Playwright.
const {chromium} = require('playwright')
const assert = require('node:assert/strict')
;(async () => {
  const browser = await chromium.launch({executablePath: process.env.CHROME_BIN})
  try {
    const url = process.env.REVIEW_STUDIO_URL || process.env.REVIEW_HUB_URL
    const page = await browser.newPage()
    page.setDefaultTimeout(4500)
    await page.request.post(url+'/api/auth/login',{data:{username:'studio',password:'amber-otter-lantern-42'}})
    await page.addInitScript(() => {
      window.EventSource = class extends EventSource {
        constructor(...args) {
          super(...args)
          if (args[0] === '/api/events') window.workspaceEvents = this
        }
      }
    })
    const refresh = () => page.evaluate(() => window.workspaceEvents.dispatchEvent(
      new MessageEvent('message', { data: JSON.stringify({type:'review_updated',project_slug:'river'}) })
    ))
    await page.goto(url+'/?project=river&view=reviews')
    const button = name => page.getByRole('button',{name,exact:true})
    // Ensure the workspace has processed at least one event before opening the review.
    await page.getByRole('button',{name:/^Expand .*Review buttons/}).click()
    const refreshed = page.waitForResponse(r=>r.url().includes('/api/reviews?'))
    await button('Check out').click()
    await refreshed
    await page.waitForTimeout(650)
    const team = '**/api/projects/river/team'
    const dashboard = page.waitForResponse(team)
    await page.locator('.sidebar .nav-item').filter({hasText:'Checkouts'}).click()
    const snapshot = await (await dashboard).json()
    const card = page.locator('.checkout-card')
    await card.getByText('Review buttons', {exact:true}).waitFor()
    assert.equal(await card.count(), 1)
    assert.equal(snapshot.claims[0].target_type, 'review')
    assert.equal(await page.getByRole('heading',{name:/Available work/i}).count(), 0)
    await page.locator('.sidebar .nav-item').filter({hasText:'All Reviews'}).first().click()
    console.log('All Reviews checkout appeared in Checkouts')

    // Force a second refresh in the middle of both initial load and post-submit reload.
    const detail = /\/api\/reviews\/[^/?]+$/
    let interrupt = true
    await page.route(detail, async route => {
      if (interrupt) {
        interrupt = false
        await refresh()
        await page.waitForTimeout(550)
      }
      await route.continue()
    })
    await page.getByTitle('Gallery grid').click()
    await page.locator('.gallery-card').getByText('Review buttons').first().click()
    const maple = page.locator('label.option').filter({hasText:'Maple'})
    await maple.click()
    assert(await maple.locator('input').isChecked(), 'Maple click was lost after workspace refresh')
    const answer = page.getByPlaceholder('Your answer...', {exact:true})
    await answer.fill('Autumn colour')
    assert.equal(await answer.inputValue(),'Autumn colour')
    const updated = page.waitForResponse(detail)
    await refresh()
    await updated
    assert(await maple.locator('input').isChecked())
    assert.equal(await answer.inputValue(),'Autumn colour')
    await page.route('**/feedback', route => route.fulfill({
      status: 409, json: {detail:'Please retry this submission'}
    }), {times:1})
    await button('Submit').click()
    await page.getByRole('alert').filter({hasText:'Please retry'}).waitFor()
    assert.equal(await answer.inputValue(),'Autumn colour')
    interrupt = true
    await button('Submit').click()
    await button('Edit Answers').click()
    assert(await maple.locator('input').isChecked())
    assert.equal(await answer.inputValue(),'Autumn colour')
    await page.unrouteAll({behavior:'wait'})
    const drawer = page.locator('.prev-round-drawer')
    for (const width of [1280, 390]) {
      await page.setViewportSize({width,height:840})
      await button('Prev Round Notes').click()
      await drawer.locator('.pill').waitFor()
      assert.equal(await drawer.locator('.pill').innerText(), 'Pow Wow')
      assert.match(await drawer.innerText(), /Discuss the canopy/)
      assert.doesNotMatch(await drawer.innerText(), /Try a maple/)
      await button('Hide Notes').click()
    }
    console.log('Previous round kept the official decision on desktop and mobile')
    await page.setViewportSize({width:1280,height:840})
    const logo = page.getByRole('link', {name:'ReviewStudio home'})
    assert.equal(await logo.getAttribute('href'), '/?project=river')
    await logo.locator('.brand-name').click()
    await page.waitForURL(url+'/?project=river')
    await page.locator('.crumb strong').getByText('Overview').waitFor()
    await Promise.all([page.waitForEvent('domcontentloaded'), logo.locator('.brand-mark').click()])
    await page.locator('.sidebar .nav-item').filter({hasText:'All Reviews'}).first().click()
    await page.setViewportSize({width:390,height:840})
    await button('Open menu').click()
    await logo.locator('.brand-mark').click()
    await page.waitForURL(url+'/?project=river')
    await page.locator('.sidebar.open').waitFor({state:'detached'})
    console.log('Logo returned to the dashboard on desktop and mobile')
    console.log('Review choices and text persisted after submit and re-open')

    await checkMentions(browser, page, url)

    // A transient gateway failure must clear on the next automatic team refresh.
    await page.clock.install()
    let revision = 0
    await page.route(team, route => route.fulfill({json:{
      ...snapshot,
      claims:[{...snapshot.claims[0], title:'Task '+(++revision)}],
      available:[{target_id:'WO-001',target_type:'wo',dept:'art',title:'Unassigned work order'}]
    }}))
    await page.goto(url+'/?project=river&view=team')
    const alert = page.locator('.team-view [role=alert]')
    await page.getByText('Task 1',{exact:true}).waitFor()
    assert.equal(await page.getByText('Unassigned work order').count(), 0)
    assert.equal(await button('Check out').count(), 0)
    assert.equal(await page.locator('.nav-item.active span').first().textContent(), 'Checkouts')
    assert.equal(await page.locator('.crumb strong').textContent(), 'Checkouts')
    assert.equal(await page.locator('.team-view h1').textContent(), 'Checkouts')
    await page.route(team, route => route.fulfill({status:502,body:''}),{times:1})
    await page.clock.fastForward(30000)
    await alert.waitFor()
    assert.match(await alert.innerText(), /502.*Retrying/)
    assert(await page.getByText('Task 1',{exact:true}).isVisible())
    await page.clock.fastForward(30000)
    await page.getByText('Task 2',{exact:true}).waitFor()
    assert.equal(await alert.count(),0,'Successful polling left a stale Checkouts warning')

    // A successful list refresh after a failed release must preserve the action error.
    await page.route('**/api/claims/*/release', route => route.fulfill({
      status:409, json:{detail:'Checkout already closed'}
    }),{times:1})
    await card.getByRole('button',{name:'Release'}).click()
    await page.getByRole('dialog').getByRole('button',{name:'Release'}).click()
    await page.getByText('Task 3',{exact:true}).waitFor()
    assert.equal(await alert.innerText(),'Checkout already closed')
    console.log('Checkouts recovers from a 502 and preserves checkout errors')
  } finally { await browser.close() }
})().catch(e=>{console.error(e);process.exitCode=1})

async function checkMentions(browser, owner, url) {
  await owner.setViewportSize({width:1280,height:840})
  await owner.goto(url+'/?project=river&review='+process.env.FIRST_REVIEW)
  await owner.locator('.reply-toggle').first().click()
  const reply = owner.locator('.reply-compose textarea')
  await reply.fill('Thanks @')
  await owner.getByRole('option', {name:/River Artist/}).waitFor()
  assert.equal(await owner.locator('.mention-options [role=option]').count(), 1)
  await reply.press('Escape')
  await owner.getByRole('listbox',{name:'Mention someone'}).waitFor({state:'hidden'})
  await reply.pressSequentially('riv')
  await owner.getByRole('option', {name:/River Artist/}).waitFor()
  await reply.press('Enter')
  assert.equal(await reply.inputValue(),'Thanks @viewer ')
  await reply.press('Control+Enter')
  await owner.locator('.reply .mention').getByText('@viewer').waitFor()

  await owner.goto(url+'/?view=community')
  await owner.getByRole('button',{name:'Share something'}).click()
  const form = owner.getByRole('dialog',{name:'Share to Community Hub'})
  await form.getByPlaceholder('e.g. Trout jumping at dusk').fill('Riverside')
  await form.getByPlaceholder(/itch.io/).fill('https://example.org/')
  const body = form.locator('textarea')
  await body.fill('Sketch for @')
  const list = form.getByRole('listbox')
  await list.waitFor()
  assert.equal(await list.getByRole('option').count(),2)
  await body.press('ArrowDown')
  await body.press('Enter')
  assert.equal(await body.inputValue(), 'Sketch for @viewer ')
  await form.getByRole('button', {name:'Share',exact:true}).click()
  await owner.getByText('Riverside',{exact:true}).first().waitFor()

  const phone = await browser.newPage({viewport:{width:390,height:840},hasTouch:true,isMobile:true})
  phone.setDefaultTimeout(5000)
  await phone.request.post(url+'/api/auth/login',{data:{username:'viewer',password:'amber-otter-lantern-42'}})
  await phone.goto(url+'/?project=river&view=reviews')
  await phone.getByRole('button',{name:'Later',exact:true}).tap()
  await phone.locator('.notif-bell').tap()
  await phone.locator('.notif-item').filter({hasText:'Riverside'}).tap()
  await phone.locator('.community-body .mention').getByText('@viewer').waitFor()
  const comment = phone.getByPlaceholder(/Add a comment/)
  await comment.fill('Thanks @st')
  const studio = phone.getByRole('option',{name:/@studio/})
  await studio.waitFor()
  assert.equal(await studio.getAttribute('aria-selected'), 'true')
  const box = await studio.boundingBox()
  assert(box && box.x >= 0 && box.x + box.width <= 390)
  await studio.tap()
  assert.equal(await comment.inputValue(),'Thanks @studio ')
  await comment.press('Enter')
  await phone.locator('.community-comment .mention').getByText('@studio').waitFor()
  await phone.close()
  await owner.locator('.notif-bell').click()
  await owner.locator('.notif-item').filter({hasText:'Riverside'}).click()
  await owner.locator('.community-comment .mention').getByText('@studio').waitFor()
  console.log('Reply and Hub mentions work with keyboard, touch, and notification links')
}
