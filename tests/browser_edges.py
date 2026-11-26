"""Mobile layout, delayed responses, failure messages and double-submit checks."""
import asyncio
from playwright.async_api import async_playwright, expect
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from functools import partial
from pathlib import Path
import threading
preview=ThreadingHTTPServer(('127.0.0.1',0),partial(SimpleHTTPRequestHandler,directory=str(Path(__file__).resolve().parents[1]/'studio/public')))
threading.Thread(target=preview.serve_forever,daemon=True).start()
PREVIEW_URL=f'http://127.0.0.1:{preview.server_port}/'
STATE={'assistantConfigured':True,'metrics':{},'trend':[],'sheets':[{'name':'Sales','headers':['Invoice ID','Amount (EGP)'],'fields':['Invoice ID','Amount (EGP)'],'editable':True,'rows':[['T',0]]}]}
async def main():
 async with async_playwright() as p:
  browser=await p.chromium.launch(args=['--disable-gpu']);page=await browser.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
  calls=[];mode={'error':False};gate=asyncio.Event()
  async def api(route):
   if route.request.url.endswith('/api/state'):await route.fulfill(json=STATE);return
   calls.append(route.request.url)
   await gate.wait()
   if route.request.url.endswith('/api/assistant'):
    await route.fulfill(status=400 if mode['error'] else 200,json={'error':'Assistant unavailable'} if mode['error'] else {'clarification':'Which date?'})
   else:await route.fulfill(json={'sheet':'Sales','row':7})
  await page.route('**/api/**',api);await page.goto(PREVIEW_URL)
  await page.locator('#prompt').fill('Record a sale');await page.locator('#ask').click();await page.locator('#page-nav a[href="#overview"]').click()
  await expect(page.locator('#ask')).to_be_disabled();gate.set();await expect(page.locator('#ask')).to_be_enabled()
  await page.locator('#resume-chat').click();await expect(page.locator('#chat-log')).to_contain_text('Which date?')
  mode['error']=True;await page.locator('#chat-reply').fill('2026-11-16');await page.locator('#chat-send').click();await expect(page.locator('#chat-log')).to_contain_text('Assistant unavailable');await expect(page.locator('#ai-feedback')).to_contain_text('Assistant unavailable')
  await page.locator('#page-nav a[href="#overview"]').click();print('PASS close during pending AI request, resume and AI failure feedback',flush=True)
  await page.evaluate("location.hash='ledger'");await page.locator('#add-row').click();await page.get_by_label('Invoice ID',exact=True).fill('T2')
  gate.clear();await page.locator('#save-entry').click();await expect(page.locator('#save-entry')).to_be_disabled();gate.set();await expect(page.locator('#entry-dialog')).not_to_be_visible();assert len([x for x in calls if x.endswith('/api/entry')])==1
  print('PASS manual save blocks duplicate clicks',flush=True)
  for width,height in [(320,568),(390,844),(844,390),(768,1024),(1024,768),(1440,900)]:
   await page.set_viewport_size({'width':width,'height':height});await page.wait_for_timeout(200)
   strip=await page.locator('#sheets').bounding_box();button=await page.locator('#sheets button').first.bounding_box()
   assert button['y']+button['height']<=strip['y']+strip['height']+1,(width,strip,button)
   await page.locator('#add-row').click();rect=await page.locator('#entry-dialog').bounding_box()
   assert rect['x']>=-1 and rect['x']+rect['width']<=width+1,(width,rect)
   await page.get_by_role('button',name='Cancel',exact=True).click()
   print(f'PASS unclipped tabs and form at {width}x{height}',flush=True)
  await page.set_viewport_size({'width':390,'height':844});await page.screenshot(path='/tmp/print-studio-mobile.png')
  await page.set_viewport_size({'width':1440,'height':900});await page.screenshot(path='/tmp/print-studio-desktop.png')
  assert not errors,errors
  await browser.close()
asyncio.run(main())
