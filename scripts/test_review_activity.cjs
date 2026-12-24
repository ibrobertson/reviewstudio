// Disposable accounts and server supplied by test_review_buttons.py.
const { chromium } = require('playwright')
const assert = require('node:assert/strict')
const { join } = require('node:path')
const url = process.env.REVIEW_STUDIO_URL
const review = url + '/?project=river&review=' + process.env.FIRST_REVIEW
const button = (p, name) => p.getByRole('button', {name, exact:true})

async function capture(page, name) {
  const dir = process.env.REVIEW_ACTIVITY_SHOTS
  if (dir) {
    await page.waitForTimeout(260)
    await page.screenshot({path: join(dir, name+'.png'), fullPage:true})
  }
}

async function login(browser, username, mobile=false) {
  const page = await browser.newPage(mobile ? {hasTouch:true, isMobile:true, viewport:{width:390,height:844}} : {})
  page.setDefaultTimeout(6500)
  const res = await page.request.post(url+'/api/auth/login',{data:{username,password:'amber-otter-lantern-42'}})
  assert(res.ok())
  return page
}

async function changeSharing(page, enabled) {
  await page.locator('.notif-bell').tap()
  await button(page,'Notification settings').tap()
  const check = page.getByRole('checkbox',{name:/Show when I open reviews/})
  assert.equal(await check.isChecked(), !enabled)
  const done = page.waitForResponse(r=>r.url().endsWith('/notifications/prefs') && r.request().method()==='PUT')
  await check.tap()
  assert.equal((await (await done).json()).show_review_views, enabled)
  await page.locator('.notif-settings input:enabled').first().waitFor()
  assert.equal(await check.isChecked(), enabled)
  if (enabled) await capture(page,'sharing')
  await page.locator('.notif-bell').tap()
}

;(async()=>{
  const browser = await chromium.launch({executablePath:process.env.CHROME_BIN})
  try {
    const owner = await login(browser,'studio')
    const artist = await login(browser,'viewer',true)
    const outside = await browser.newPage()
    await artist.goto(url+'/?project=river&view=reviews')
    await button(artist,'Later').tap()
    await changeSharing(artist,true)
    await artist.goto(review)
    await button(artist,'Later').tap()
    const react = artist.locator('.review-social')
    await button(react,'React').tap()
    await button(react,'Celebrate').tap()
    await react.locator('.hub-chip[aria-pressed=true]').waitFor()
    assert.equal(await react.locator('.seen-list').count(),0)
    await owner.goto(review)
    await owner.getByText('Seen by 1',{exact:true}).click()
    await owner.locator('.seen-list').getByText(/River Artist/).waitFor()
    await owner.locator('.review-social .hub-chip').getByText('1').waitFor()
    await capture(owner,'review')
    await changeSharing(artist,false)
    await button(owner,'Refresh review activity').click()
    await owner.getByText('Seen by 0',{exact:true}).waitFor()
    assert.equal(await owner.locator('.seen-list strong').count(),0)
    console.log('Review reactions, mobile consent, owner-only first view and opt-out removal passed')

    await button(artist,'Open menu').tap()
    await button(artist,'My activity').tap()
    const activity = artist.locator('.activity-list')
    await activity.getByText('Try a maple').waitFor()
    await capture(artist,'activity')
    await artist.getByLabel('Activity type').selectOption('feedback')
    await activity.getByText('Try a maple').tap()
    await artist.locator('.detail-title h1').waitFor()
    assert.equal(new URL(artist.url()).searchParams.get('review'), process.env.FIRST_REVIEW)
    console.log('Mobile personal activity, filter and return to original review passed')

    const publish = await owner.request.post(url+'/api/reviews',{multipart:{
      metadata:JSON.stringify({project_slug:'river',dept:'art',title:'A new path along the riverbank',note:'Private direction'})
    }})
    const id=(await publish.json()).review.id
    assert((await owner.request.post(url+'/api/reviews/'+id+'/feedback',{data:{decision:'approved',general_comment:'Private response'}})).ok())
    await button(owner,'Release notes').click()
    await owner.reload()
    const title = 'A new path along the riverbank'
    const entry = owner.locator('.release-entry').filter({hasText:title})
    await entry.waitFor()
    await button(owner,'Clear selection').click()
    assert(await button(owner,'Create viewer link').isDisabled())
    await entry.click()
    await owner.context().grantPermissions(['clipboard-read','clipboard-write'],{origin:url})
    await button(owner,'Copy as text').click()
    await owner.getByText('Notes copied').waitFor()
    const text=await owner.evaluate(()=>navigator.clipboard.readText())
    assert(text.includes(title) && !text.includes('Private') && !text.includes('First tree'))
    await button(owner,'Create viewer link').click()
    const link=owner.locator('.notes-link a').first()
    await link.waitFor()
    await capture(owner,'notes')
    await owner.setViewportSize({width:360,height:790})
    assert(await owner.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
    await capture(owner,'notes-phone')
    const publicUrl = url + await link.getAttribute('href')
    assert((await outside.goto(publicUrl)).ok())
    assert.equal(await outside.locator('article h2').innerText(),title)
    assert(!/Private|First tree/.test(await outside.locator('body').innerText()))
    await capture(outside,'published')
    await button(owner,'Revoke').click()
    await owner.getByText('Link revoked').waitFor()
    assert.equal((await outside.request.get(publicUrl)).status(),404)
    console.log('Owner release preview, clipboard, anonymous read-only page and link revocation passed')

    await owner.setViewportSize({width:1280,height:850})
    const report = async () => {
      const res = await artist.request.post(url+'/api/diagnostics/browser',{data:{
        code:'UI_RENDER',project:'river',error_type:'RangeError',line:28,column:30}})
      assert(res.ok())
    }
    await report()
    await report()
    await owner.goto(url+'/?project=river&view=admin')
    await button(owner,'Logs').click()
    await button(owner,'Browser errors').click()
    const issue = owner.locator('.log-row').filter({hasText:'RangeError 28:30'})
    await issue.getByText('2 open').waitFor()
    await capture(owner,'errors')
    await button(issue,'Mark resolved').click()
    await issue.getByText('Resolved').waitFor()
    await report()
    await button(owner,'Latest').click()
    await issue.getByText('1 open').waitFor()
    const latest = owner.waitForResponse(r => r.url().includes('/api/admin/logs?') && new URL(r.url()).searchParams.get('q'))
    await button(issue,'View latest report').click()
    const results = await (await latest).json()
    assert.equal(results.items.length,1)
    assert.equal(results.items[0].source,'browser')
    await owner.locator('.log-row').getByText('RangeError 28:30').waitFor()
    console.log('Admin browser grouping, resolution, recurrence and underlying report passed')
  } finally { await browser.close() }
})().catch(error=>{console.error(error); process.exitCode=1})
