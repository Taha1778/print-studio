(() => {
 const panel = document.getElementById('website-alerts');
 if (!panel) return;
 const list = document.getElementById('website-alert-list');
 const summary = document.getElementById('website-alert-count');
 const test = document.getElementById('website-push-test');
 const bell = document.getElementById('website-push');
 const badge = document.getElementById('settings-badge');
 const settings = document.getElementById('settings-link');
 const status = document.getElementById('website-alert-status');
 let data = null, busy = false;
 const supported = window.isSecureContext && 'serviceWorker' in navigator &&
  'PushManager' in window && 'Notification' in window;
 async function request(body, path = '/action') {
  const response = await fetch('/api/website-notifications' + (body ? path : ''), body ? {
   method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify(body)
  } : {cache:'no-store'});
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || 'Could not update alerts. Try again.');
  return result;
 }
 function render(result) {
  list.replaceChildren();
  summary.textContent = result.unread ? `${result.unread} unread` : '';
  badge.hidden = !result.unread;
  badge.textContent = result.unread > 99 ? '99+' : result.unread;
  settings.title = result.unread ? `Settings · ${result.unread} unread order updates` : 'Settings';
  settings.setAttribute('aria-label',settings.title);
  const labels = {order_confirmed:'New website order', cancellation_requested:'Cancellation requested'};
  for (const alert of result.alerts) {
   const row = document.createElement('li');
   const link = document.createElement('a');
   link.href = '/tracker.html';
   link.textContent = `${labels[alert.kind] || 'Order update'} · ${alert.public_id}`;
   row.append(link);
   if (!alert.seen) {
    link.className = 'unread';
    const read = document.getElementById('alert-read-template').content.firstElementChild.cloneNode(true);
    read.setAttribute('aria-label','Mark '+alert.public_id+' as read');
    read.addEventListener('click', async () => {
     read.disabled = true;
     try { render(await request({action:'seen', ids:[alert.id]})); }
     catch (error) { status.textContent = error.message; read.disabled = false; }
    });
    row.append(read);
   }
   list.append(row);
  }
  if (!result.alerts.length) {
   const empty = document.createElement('li'); empty.textContent = 'No order updates yet.'; list.append(empty);
  }
 }
 function displayBell(active, message) {
  bell.setAttribute('aria-pressed',String(active));
  bell.title = !data?.pushEnabled || !supported ? 'Push notifications unavailable' :
   active ? 'Turn off notifications' : 'Turn on notifications';
  test.hidden = !active;
  status.textContent = message;
  bell.disabled = busy || !data?.pushEnabled || !supported;
 }
 function device(action, subscription) {
  return request({action,subscription:subscription.toJSON()},'/device');
 }
 let pendingTimer;
 function showDevice(state) {
  clearTimeout(pendingTimer);
  if (!state?.registered) {
   displayBell(false, data.orderPush ? 'Tap the bell to enable order alerts and get a test.' : 'Tap the bell to allow notifications and get a test.');
   return;
  }
  const pending = ['pending','sending'].includes(state.test);
  const messages = {
   pending:'Sending a test to this device…', sending:'Sending a test to this device…',
   sent:'Test sent. Check your notifications.', failed:'Test failed. Try sending it again.',
   expired:'Subscription expired. Turn notifications off and pair again.'
  };
  displayBell(true, messages[state.test] || 'On for this device');
  test.disabled = pending;
  if (pending) pendingTimer = setTimeout(refresh,4000);
 }
 async function refresh() {
  if (busy) return;
  try {
   data = await request();
   if (data.orderPush === false && data.pushEnabled) {
    document.getElementById('push-heading').textContent = 'Test notifications';
    bell.setAttribute('aria-label','Test notifications');
    document.getElementById('order-inbox').hidden = true;
    list.hidden = true;
    document.getElementById('test-only-note').hidden = false;
   } else render(data);
   if (busy) return;
   if (!data.pushEnabled) return displayBell(false,'Push notifications aren’t set up. Order updates appear below.');
   if (!supported) return displayBell(false,'Open in Chrome or Edge. On iPhone or iPad, add this page to your Home Screen and open it there.');
   const registration = await navigator.serviceWorker.ready;
   const subscription = await registration.pushManager.getSubscription();
   const state = subscription ? await device('status',subscription) : null;
   if (!busy) showDevice(state);
  } catch {
   if (!busy) status.textContent = 'Could not check notifications. Reopen Settings to try again.';
  }
 }
 function bytes(key) {
  const binary = atob(key.replace(/-/g,'+').replace(/_/g,'/') + '='.repeat((4-key.length%4)%4));
  return Uint8Array.from(binary, character => character.charCodeAt(0));
 }
 bell.addEventListener('click', async () => {
  if (busy || bell.disabled) return;
  const active = bell.getAttribute('aria-pressed') === 'true';
  busy = true;
  clearTimeout(pendingTimer);
  bell.disabled = test.disabled = true;
  let created = false, subscription;
  try {
   if (!active && await Notification.requestPermission() !== 'granted')
    throw new Error('Allow notifications in your browser settings to turn them on.');
   const registration = await navigator.serviceWorker.ready;
   subscription = await registration.pushManager.getSubscription();
   if (active) {
    if (subscription) {
     await device('unsubscribe',subscription);
     await subscription.unsubscribe();
    }
    showDevice(null);
   } else {
    if (!subscription) {
     subscription = await registration.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:bytes(data.publicKey)});
     created = true;
    }
    const result = await device('subscribe',subscription);
    showDevice(result);
   }

  } catch (error) {
   if (created && subscription) await subscription.unsubscribe().catch(() => {});
   status.textContent = error.message || 'Could not update notifications. Try again.';
  } finally {
   busy = false;
   bell.disabled = false;
  }
 });
 test.addEventListener('click',async () => {
  if (busy || test.disabled) return;
  busy = true;
  test.disabled = bell.disabled = true;
  try {
   const registration = await navigator.serviceWorker.ready;
   const subscription = await registration.pushManager.getSubscription();
   if (!subscription) return showDevice(null);
   showDevice(await device('test',subscription));
  } catch (error) {
   test.disabled = false;
   status.textContent = error.message || 'Could not send a test.';
  } finally {busy = false; bell.disabled = false;}
 });
 window.addEventListener('settings:open', refresh);
 window.addEventListener('app:resume', refresh);
 refresh();
 setInterval(() => { if (document.visibilityState==='visible') refresh(); },60000);
})();
