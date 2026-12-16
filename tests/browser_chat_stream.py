"""Exercise real SSE delivery to the chat with a gated, synthetic provider."""
import json
import threading
from functools import partial
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright
from test_deployment import server


first_word, finish = threading.Event(), threading.Event()
question = 'Which "blue" filament? 🔵'
requests = []


def draft(payload, *, allow_save, on_preview):
    requests.append(payload)
    if len(requests) == 2:
        on_preview('{"clarification":"Stale preview')
        raise server.agent_runner.AgentDraftError('Please try again', 'agent_timeout')
    if len(requests) == 3:
        return {'saved': True, 'sheet': 'Sales', 'row': 7, 'values': {'Reference': 'TEST'}}
    on_preview('{"sheet":"Sales","values":{"clarification":"Private field"}}')
    first_word.wait(30)
    on_preview('{"clarification":"Which \\')
    finish.wait(30)
    on_preview(json.dumps({'clarification': question, 'action': 'open_filament_form'}))
    return {'clarification': question, 'confirmationToken': 'example'}


http = server.ThreadingHTTPServer(('127.0.0.1', 0), partial(
    server.Handler, directory=str(server.ROOT / 'public')))
host = f'127.0.0.1:{http.server_port}'
origin = f'http://{host}'
threading.Thread(target=http.serve_forever, daemon=True).start()
env = {'STUDIO_ALLOWED_HOSTS': host, 'STUDIO_ALLOWED_ORIGINS': origin,
       'STUDIO_PASSWORD': '', 'STUDIO_REQUIRE_AUTH': 'false'}
state = {'assistantConfigured': True, 'metrics': {}, 'trend': [], 'sheets': []}
with patch.dict(server.os.environ, env), patch.object(server, 'draft', draft), \
        patch.object(server, 'state', return_value=state), sync_playwright() as p:
    browser = p.chromium.launch(args=['--disable-gpu'])
    page = browser.new_page(viewport={'width': 390, 'height': 844}, service_workers='block')
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.goto(f'{origin}/#assistant', timeout=60000)
    expect(page.locator('#ask')).to_be_enabled(timeout=15000)
    page.locator('#chat-reply').fill('Test')
    page.locator('#chat-send').click()
    expect(page.locator('.chat-typing i')).to_have_count(3)
    expect(page.locator('#chat-send-label')).to_be_hidden()
    expect(page.locator('#chat-send .ask-spinner')).to_be_visible()
    offset = page.locator('#chat-send .ask-spinner').evaluate('''spinner => {
        const a = spinner.getBoundingClientRect(), b = spinner.closest('button').getBoundingClientRect();
        return Math.hypot(a.x+a.width/2-b.x-b.width/2, a.y+a.height/2-b.y-b.height/2);
    }''')
    assert offset < 0.5, offset
    first_word.set()
    reply = page.locator('#chat-log .assistant .chat-text')
    expect(reply).to_have_text('Which', timeout=10000)
    expect(page.locator('#chat-send')).to_be_disabled()
    expect(page.locator('.chat-typing')).to_have_count(0)
    finish.set()
    expect(reply).to_have_text(question)
    expect(page.locator('#chat-send')).to_be_enabled()
    page.locator('#chat-reply').fill('Yes')
    page.locator('#chat-reply').press('Enter')
    expect(page.locator('.chat-message.status')).to_contain_text('Please try again')
    expect(reply).to_have_count(1)
    assert requests[-1]['confirmationToken'] == 'example'
    assert requests[-1]['conversation'][-2]['content'] == question
    page.get_by_text('Retry this request').click()
    expect(page.locator('.save-summary')).to_contain_text('Transaction saved')
    expect(page.locator('.chat-typing')).to_have_count(0)
    assert len(requests) == 3 and not errors, errors
    browser.close()
http.shutdown()
http.server_close()
