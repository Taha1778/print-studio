"""Exercise phone form geometry with simulated Safari panning and keyboard resizing."""
from functools import partial
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
import threading
from playwright.sync_api import sync_playwright,expect

server = ThreadingHTTPServer(('127.0.0.1',0),partial(SimpleHTTPRequestHandler,directory=str(Path(__file__).resolve().parents[1]/'studio/public')))
threading.Thread(target=server.serve_forever,daemon=True).start()
url = f'http://127.0.0.1:{server.server_port}'
fields=['Reference','Date','Customer','Amount (EGP)','Description','Notes']
state={'metrics':{'Revenue':12500,'Cash':8570,'Net profit':3620,'Gross profit':4150,'Receivables':1290,'Payables':430,'Inventory':3215},'assistantConfigured':True,
       'trend':[[f'2026-{i:02d}-01',v,v*.41-50] for i,v in enumerate([150,210,125,205,270,390,280,360,420,420,490,570],1)],
       'sheets':[dict(name=n,headers=fields,fields=fields,editable=True,rows=[['T-001','2026-06-09','Sample',120,'Print','Paid']]) for n in ['Sales','Costs & Bills','Filament Inventory']]}
customers={'orders':[dict(id=1,order_code='ORD-001',customer_id=1,description='Custom print',confirmation='pending',status='new',events=[],references=[])],
           'customers':[dict(id=1,name='Example customer',customer_code='C-01',accounts=[dict(platform='instagram',account_id='100')])],
           'conversations':[dict(id=1,platform='instagram',customer_id='100')]}
responses={'state':state,'customers':customers,'messages':dict(conversations=[],faqs=[],mode='draft'),'website-notifications':dict(alerts=[])}
with sync_playwright() as pw:
    browser=pw.chromium.launch(args=['--disable-gpu'])
    page=browser.new_page(viewport={'width':390,'height':844},is_mobile=True,has_touch=True,service_workers='block')
    page.emulate_media(reduced_motion='reduce')
    page.set_default_timeout(15000)
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.route('**/api/**',lambda r:r.fulfill(json=responses.get(r.request.url.split('/')[-1],{})))
    def check(selector,visible=430):
        field=page.locator(selector)
        field.focus()
        page.evaluate("""h=>{
          Object.defineProperty(visualViewport,'height',{configurable:true,value:h});
          Object.defineProperty(visualViewport,'offsetTop',{configurable:true,value:23});
          visualViewport.dispatchEvent(new Event('resize'));
        }""",visible)
        page.wait_for_function("""() => document.body.classList.contains('keyboard-open')""")
        page.wait_for_timeout(120)
        box=field.bounding_box()
        assert box['y']>=22 and box['y']+box['height']<=visible+24,(selector,box)
        assert box['x']>=0 and box['x']+box['width']<=page.viewport_size['width']+1,(selector,box)
        assert field.evaluate('e=>parseFloat(getComputedStyle(e).fontSize)')>=16
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        page.evaluate("""() => {
            document.activeElement.blur();
            delete visualViewport.height;
            delete visualViewport.offsetTop;
            visualViewport.dispatchEvent(new Event('resize'));
        }""")
        page.wait_for_function("() => !document.body.classList.contains('keyboard-open')")
    page.goto(url)
    expect(page.locator('[data-entry="Sales"]')).to_be_enabled()
    page.screenshot(path='/tmp/dot-home.png')
    check('#prompt')
    page.locator('[data-entry="Sales"]').click()
    check('#entry-field-5')
    check('#entry-field-0')
    expect(page.locator('#entry-field-3')).to_have_attribute('inputmode','decimal')
    page.keyboard.press('Escape')
    page.locator('#mobile-more').click()
    page.locator('#mobile-more-menu [href="#filament"]').click()
    page.locator('.skip').focus()
    page.keyboard.press('Enter')
    expect(page.locator('#content')).to_be_focused()
    assert page.url.endswith('#filament')
    check('#record-search')
    page.locator('#add-filament').click()
    check('#filament-notes')
    page.keyboard.press('Escape')
    page.goto(url+'/tracker.html')
    expect(page.locator('[data-stage]')).to_be_visible()
    page.screenshot(path='/tmp/dot-orders.png')
    check('#search')
    check('#description')
    check('#customer-name')
    page.locator('[data-contact]').first.click()
    check('#message-text')
    page.keyboard.press('Escape')
    page.goto(url+'/messages.html')
    check('#test-message')
    page.locator('#add-faq').click()
    check('[data-answer]')
    page.set_viewport_size({'width':320,'height':568})
    check('#test-customer',275)
    assert not errors,errors
    print('PASS keyboard and controls across home, entry dialogs, search, tracker, contact, and inbox')
    browser.close()
server.shutdown()
