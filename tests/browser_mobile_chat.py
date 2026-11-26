"""Regression: composer and messages clear the dock and simulated iOS keyboard."""
import threading
from functools import partial
from pathlib import Path
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from playwright.sync_api import sync_playwright, expect

class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

preview = ThreadingHTTPServer(('127.0.0.1', 0), partial(
    QuietHandler, directory=str(Path(__file__).resolve().parents[1] / 'studio/public')))
threading.Thread(target=preview.serve_forever, daemon=True).start()
state = {'assistantConfigured': True, 'metrics': {}, 'trend': [], 'sheets': []}
with sync_playwright() as p:
    browser = p.chromium.launch(args=['--disable-gpu'])
    for width, height in [(390, 844), (320, 568), (844, 390), (768, 1024), (1440, 900)]:
        page = browser.new_page(viewport={'width': width, 'height': height})
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.route('**/api/**', lambda r: r.fulfill(json=state if r.request.url.endswith('/api/state') else {}))
        page.goto(f'http://127.0.0.1:{preview.server_port}/#assistant')
        expect(page.locator('#chat-reply')).to_be_visible()
        page.wait_for_timeout(400)
        def check_composer(keyboard=False):
            box = page.locator('#chat-composer').bounding_box()
            assert box and box['y'] >= 0, box
            assert box['y'] + box['height'] <= height + 1, box
            if not keyboard:
                nav = page.locator('.rail').bounding_box()
                horizontal = nav['width'] > nav['height']
                if horizontal:
                    assert box['y'] + box['height'] <= nav['y'] - 4, (box, nav)
            return box
        check_composer()
        page.evaluate("""() => {
            document.querySelector('#chat-welcome').hidden=true;
            document.querySelector('#review-dialog').hidden=false;
            document.querySelector('#chat-log').innerHTML='<p>Test message</p>'.repeat(100);
        }""")
        box = check_composer()
        log = page.locator('#review-dialog').bounding_box()
        assert log['y'] + log['height'] <= box['y'], (log, box)
        if width <= 650:
            # Include a simulated 34px home indicator inset.
            page.evaluate("document.body.style.setProperty('--mobile-dock-height','96px')")
            check_composer()
            page.locator('#chat-reply').focus()
            visual_height = height - 290
            page.evaluate("""h => {
                Object.defineProperty(window.visualViewport,'height',{configurable:true,value:h});
                Object.defineProperty(window.visualViewport,'offsetTop',{configurable:true,value:24});
                window.visualViewport.dispatchEvent(new Event('resize'));
            }""", visual_height)
            expect(page.locator('.rail')).not_to_be_visible()
            box = check_composer(True)
            assert box['y'] + box['height'] <= visual_height + 24, box
            page.locator('#chat-reply').fill('I can see what I am typing')
            page.evaluate("""() => {
                document.activeElement.blur();
                delete window.visualViewport.height;
                delete window.visualViewport.offsetTop;
                window.visualViewport.dispatchEvent(new Event('resize'));
            }""")
            expect(page.locator('.rail')).to_be_visible()
            check_composer()
            if width == 390:
                page.screenshot(path='/tmp/print-studio-chat-dock-fixed.png')
        assert not errors, errors
        print(f'PASS chat layout {width}x{height}', flush=True)
        page.close()
    browser.close()
preview.shutdown()
