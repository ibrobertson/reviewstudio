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
    const refreshed = page.waitForResponse(r=>r.url().includes('/api/reviews?'))
    await button('Check out').click()
    await refreshed
    await page.waitForTimeout(650)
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
    const logo = page.getByRole('link', {name:'ReviewStudio home'})
    assert.equal(await logo.getAttribute('href'), '/?project=river')
    await logo.locator('.brand-name').click()
    await page.waitForURL(url+'/?project=river')
    await page.locator('.crumb strong').getByText('Needs You').waitFor()
    await Promise.all([page.waitForEvent('domcontentloaded'), logo.locator('.brand-mark').click()])
    await page.locator('.sidebar .nav-item').filter({hasText:'All Reviews'}).first().click()
    await page.setViewportSize({width:390,height:840})
    await button('Open menu').click()
    await logo.locator('.brand-mark').click()
    await page.waitForURL(url+'/?project=river')
    await page.locator('.sidebar.open').waitFor({state:'detached'})
    console.log('Logo returned to the dashboard on desktop and mobile')
    console.log('Review choices and text persisted after submit and re-open')
  } finally { await browser.close() }
})().catch(e=>{console.error(e);process.exitCode=1})
