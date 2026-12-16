"""Browser regression checks against local assets with isolated API fixtures."""
import json
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from functools import partial
from pathlib import Path
import threading
preview=ThreadingHTTPServer(('127.0.0.1',0),partial(SimpleHTTPRequestHandler,directory=str(Path(__file__).resolve().parents[1]/'studio/public')))
threading.Thread(target=preview.serve_forever,daemon=True).start()
PREVIEW_URL=f'http://127.0.0.1:{preview.server_port}/'
NAMES=['Sales','Receipts','Costs & Bills','Supplier Payments','Filament Inventory','Filament stock','Fixed Assets','Capital & Loans','Accruals','Failure Log','Job Costing','Income Statement','AR Aging','AP Aging','Equity Statement']
STATE={'assistantConfigured':True,'assistantProvider':'Test assistant','metrics':{'Revenue':1000,'Gross profit':700,'Net profit':-50,'Cash':500,'Receivables':300,'Payables':200,'Inventory':800},'trend':[['2026-10-01',1000,200],['2026-11-01',800,-50]],'sheets':[]}
for name in NAMES:
    editable=name not in ['Filament stock','Income Statement','AR Aging','AP Aging','Equity Statement']
    headers=['Reference','Date','Amount (EGP)','Description']
    rows=[[f'ID-{i:03d}','2026-11-16',i*10,'Test record'] for i in range(61)]
    if name=='Income Statement':headers=['Line item','Current period (EGP)','Basis'];rows=[['Revenue',1000,'Earned sales']]
    STATE['sheets'].append({'name':name,'headers':headers,'fields':headers if editable else [],'rows':rows,'editable':editable})

with sync_playwright() as p:
    browser=p.chromium.launch(args=["--disable-gpu"])
    context=browser.new_context(viewport={'width':1440,'height':900}, service_workers='block')
    page=context.new_page();page.emulate_media(reduced_motion='reduce');errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
    posts=[];mode={'ai':0,'offline':False,'entry_error':False}
    def api(route):
        path=route.request.url.split('/api/')[-1]
        if path=='state':route.fulfill(status=409 if mode['offline'] else 200,json={'error':'Drive unavailable'} if mode['offline'] else STATE)
        elif path=='assistant':
            posts.append(route.request.post_data_json);mode['ai']+=1
            route.fulfill(json={'clarification':'What was the amount?'} if mode['ai']==1 else {'saved':True,'sheet':'Sales','row':7,'values':{'Reference':'TEST','Amount (EGP)':120}})
        elif path=='entry':
            posts.append(route.request.post_data_json)
            route.fulfill(status=400 if mode['entry_error'] else 200,json={'error':'Enter a valid date.'} if mode['entry_error'] else {'sheet':'Sales','row':7})
        elif path=='filament':posts.append(route.request.post_data_json);route.fulfill(json={'sku':'PETG','row':25})
        elif path=='sync':route.fulfill(json={'enabled':False,'conflicts':[],'error':None})
        else:route.abort()
    page.route('**/api/**',api)
    page.goto(PREVIEW_URL);expect(page.locator('#records-state')).to_contain_text('Records connected')
    expect(page.locator('.metric')).to_have_count(7);expect(page.locator('#chart svg')).to_have_count(1);expect(page.locator('.insight-card')).to_have_count(3)
    print('PASS overview metrics and all charts')
    for route in ['charts','filament','suppliers','income','orders','ledger','equity','overview']:
        page.locator(f'#page-nav a[href="#{route}"]').click();expect(page.locator(f'#page-nav a[href="#{route}"]')).to_have_attribute('aria-current','page')
    print('PASS every sidebar route')
    page.locator('#page-nav a[href="#ledger"]').click()
    for name in NAMES:
        page.locator('#sheets button').filter(has_text=name).filter(has=page.locator(':scope')).first # exact locator below
        page.get_by_role('button',name=name,exact=True).click();expect(page.locator('#table-caption')).to_have_text(name)
    page.get_by_role('button',name='Sales',exact=True).click();expect(page.locator('#tbody tr')).to_have_count(25)
    page.locator('#next-page').click();expect(page.locator('#page-summary')).to_contain_text('26–50')
    page.locator('#previous-page').click();page.locator('#page-size').select_option('100');expect(page.locator('#tbody tr')).to_have_count(61)
    page.locator('#record-search').fill('ID-060');expect(page.locator('#tbody tr')).to_have_count(1)
    page.locator('#record-search').fill('unmatched');expect(page.locator('#tbody')).to_contain_text('No matching records')
    page.locator('#record-search').fill('');page.locator('#thead button').nth(2).click();page.locator('#thead button').nth(2).click();expect(page.locator('#tbody tr').first).to_contain_text('600')
    page.get_by_role('button',name='Income Statement',exact=True).click();expect(page.locator('#thead')).not_to_contain_text('Basis');expect(page.locator('#add-row')).to_be_disabled()
    print('PASS every table, pagination, filtering, sorting, report protection')
    page.get_by_role('button',name='Sales',exact=True).click();page.locator('#add-row').click()
    page.get_by_label('Reference',exact=True).fill('TEST');page.get_by_label('Date',exact=True).fill('2026-11-16');page.get_by_label('Amount (EGP)',exact=True).fill('0')
    mode['entry_error']=True;page.locator('#save-entry').click();expect(page.locator('#entry-error')).to_have_text('Enter a valid date.')
    expect(page.get_by_label('Reference',exact=True)).to_have_value('TEST');mode['entry_error']=False;page.locator('#save-entry').click();expect(page.locator('#entry-dialog')).not_to_be_visible()
    print('PASS manual save, persistent error and preserved input')
    page.locator('#page-nav a[href="#filament"]').click();page.locator('#add-filament').click()
    page.locator('#filament-sku').fill('PETG');page.locator('#filament-quantity').fill('1000');page.locator('#filament-cost').fill('0.5');page.locator('#save-filament').click();expect(page.locator('#filament-dialog')).not_to_be_visible()
    print('PASS filament registration form')
    page.locator('#page-nav a[href="#overview"]').click();page.locator('#ask').click();expect(page.locator('#ai-feedback')).to_contain_text('Describe the transaction')
    page.locator('#prompt').fill('Record sale TEST');page.locator('#ask').click();expect(page.locator('#chat-log')).to_contain_text('What was the amount?')
    expect(page.locator('#chat-reply')).to_be_focused();page.locator('#page-nav a[href="#overview"]').click();page.locator('#resume-chat').click();expect(page.locator('#chat-log')).to_contain_text('What was the amount?')
    page.locator('#chat-reply').fill('120 EGP');page.locator('#chat-send').click();expect(page.locator('.save-summary')).to_contain_text('Transaction saved');expect(page.locator('.saved-table')).to_contain_text('Sales')
    expect(page.locator('#ai-feedback')).to_contain_text('Saved to Sales');assert len(posts[-1]['conversation'])==3
    page.get_by_role('button',name='View saved table').click();expect(page.locator('#table-caption')).to_have_text('Sales')
    print('PASS blank AI input, clarification, resume, conversation history, auto-save and saved table link')
    page.locator('#settings-link').click();expect(page.locator('#settings-page')).to_be_visible()
    mode['offline']=True;page.locator('#connection').click();expect(page.locator('#records-state')).to_contain_text('Offline');expect(page.locator('#records-state')).to_contain_text('cached records')
    mode['offline']=False;page.locator('#connection').click();expect(page.locator('#records-state')).to_contain_text('Records connected')
    print('PASS Drive error and refresh recovery')
    for width,height in [(320,568),(390,844),(844,390),(768,1024),(1024,768),(1440,900)]:
        page.set_viewport_size({'width':width,'height':height})
        for route in ['overview','assistant','ledger','filament','charts','equity','settings']:
            page.evaluate('(route)=>{location.hash=route}',route);page.wait_for_timeout(100)
            overflow=page.evaluate('document.documentElement.scrollWidth>innerWidth+2')
            assert not overflow,f'Page overflow at {width}x{height} {route}'
        print(f'PASS responsive {width}x{height}')
    page.emulate_media(reduced_motion='reduce');page.locator('#page-nav a[href="#ledger"]').click()
    assert page.locator('.sheet-glass').evaluate('(e)=>getComputedStyle(e).transitionDuration')=='0s'
    page.screenshot(path='/tmp/print-studio-desktop.png')
    assert not errors,errors
    print('PASS reduced motion and no browser runtime errors')
    browser.close()
