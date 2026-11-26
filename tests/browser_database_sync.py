"""Browser coverage for the SQLite/Excel dashboard, conflict review and AGY retry UI."""
import threading
from datetime import datetime,timezone
from functools import partial
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
PUBLIC=Path(__file__).resolve().parents[1]/'studio/public'
server=ThreadingHTTPServer(('127.0.0.1',0),partial(SimpleHTTPRequestHandler,directory=str(PUBLIC)))
threading.Thread(target=server.serve_forever,daemon=True).start()
state={'metrics':{},'trend':[],'workbook':'Print Studio','storage':'sqlite','assistantConfigured':True,'assistantProvider':'Antigravity','sheets':[{'name':n,'headers':['SKU / color','Stock value'],'fields':['SKU / color','Stock value'],'rows':[['PLA Black',1200],['PLA White',600]],'editable':True} for n in ['Filament stock','Filament Inventory']]}
status={'enabled':True,'intervalSeconds':60,'lastSync':datetime.now(timezone.utc).isoformat(),'error':None,'conflicts':[{'token':'test-conflict','sheet':'Filament Inventory','row':25,'database':{'SKU / color':'PLA Black','Quantity (g)':2000},'excel':{'SKU / color':'PLA Black','Quantity (g)':1000}}]}
resolutions=[]
with sync_playwright() as p:
 browser=p.chromium.launch()
 for width,height in [(1440,960),(768,1024),(390,844)]:
  status['conflicts']=[{'token':'test-conflict','sheet':'Filament Inventory','row':25,'database':{'SKU / color':'PLA Black','Quantity (g)':2000},'excel':{'SKU / color':'PLA Black','Quantity (g)':1000}}]
  page=browser.new_page(viewport={'width':width,'height':height});page.emulate_media(reduced_motion='reduce');errors=[];page.on('pageerror',lambda exc:errors.append(str(exc)))
  page.route('**/api/state',lambda route:route.fulfill(json=state))
  page.route('**/api/sync',lambda route:route.fulfill(json=status))
  def resolve(route):
   payload=route.request.post_data_json;resolutions.append(payload);status['conflicts']=[];route.fulfill(json={**status,'conflicts':[]})
  page.route('**/api/sync/resolve',resolve)
  page.route('**/api/assistant',lambda route:route.fulfill(json={'clarification':'What date was the purchase made?'}))
  page.goto(f'http://127.0.0.1:{server.server_port}/#filament');expect(page.locator('#connection')).to_contain_text('Records connected');expect(page.get_by_role('button',name='Excel sync')).to_have_count(0)
  expect(page.locator('#thead button')).to_have_count(2);expect(page.locator('#thead svg')).to_have_count(0)
  sort=page.locator('#thead button').nth(1);sort.focus();sort.press('Enter');expect(page.locator('#thead th').nth(1)).to_have_attribute('aria-sort','ascending');expect(page.locator('#thead svg')).to_have_count(1)
  page.get_by_role('button',name='Review conflicts').click();expect(page.locator('#sync-dialog')).to_be_visible();expect(page.locator('#sync-conflicts')).to_contain_text('PLA Black')
  page.get_by_role('button',name='Keep Dashboard version').click();expect(page.locator('#sync-conflicts')).to_be_empty();assert resolutions[-1]=={'token':'test-conflict','choice':'database'}
  page.locator('#sync-dialog form button').click()
  if width>768:page.locator('#page-nav a[aria-label="Overview"]').click()
  else:page.evaluate("location.hash='#overview'")
  expect(page.locator('#page-title')).to_have_text('Business overview')
  page.locator('#prompt').fill('I paid 1200 on two PLA spools');page.locator('#ask').click();expect(page.locator('#chat-log')).to_contain_text('What date was the purchase made?')
  assert not errors,errors
  overflow=page.evaluate('document.documentElement.scrollWidth > innerWidth');assert not overflow,(width,'horizontal overflow')
  page.screenshot(path=f'/tmp/print-studio-db-{width}.png',full_page=True)
  print(f'PASS browser storage label, sorting, Excel conflict resolution, Antigravity chat, responsive layout at {width}px')
 browser.close()
server.shutdown()
