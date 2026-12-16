// Use the part of the screen above the keyboard, including Safari's viewport pan.
(() => {
  const root = document.documentElement;
  const viewport = window.visualViewport;
  const editable = 'textarea,select,input:not([type="checkbox"]):not([type="radio"])';
  let frame, settle, baseline = window.innerHeight;

  function update() {
    const field = document.activeElement;
    const focused = field?.matches(editable);
    const top = viewport?.offsetTop || 0;
    const height = viewport?.height || window.innerHeight;
    const zoomed = (viewport?.scale || 1) > 1.05;
    if (!focused) baseline = window.innerHeight;
    const keyboard = focused && !zoomed && Math.max(baseline, window.innerHeight) - height > 105;
    root.style.setProperty('--keyboard-vv-top', top + 'px');
    root.style.setProperty('--keyboard-vv-height', height + 'px');
    document.body.classList.toggle('keyboard-open', !!keyboard);
    document.body.classList.toggle('chat-keyboard-open', !!keyboard && field.id === 'chat-reply');
    if (!focused || zoomed || field.id === 'chat-reply') return;

    const dialog = field.closest('dialog[open]');
    const bounds = dialog?.getBoundingClientRect();
    const dock = document.querySelector('.rail');
    const limit = dock && dock.offsetWidth > dock.offsetHeight ? dock.getBoundingClientRect().top : Infinity;
    const start = Math.max(top, bounds?.top ?? top) + 10;
    const end = Math.min(top + height, bounds?.bottom ?? Infinity, dialog ? Infinity : limit) - 10;
    const rect = field.getBoundingClientRect();
    const dy = rect.bottom > end ? rect.bottom - end : rect.top < start ? rect.top - start : 0;
    if (Math.abs(dy) > 1) (dialog || window).scrollBy({top:dy,behavior:'instant'});
  }
  function schedule() {
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(update);
  }
  function focusChanged() {
    schedule();
    clearTimeout(settle);
    settle = setTimeout(schedule, 360);
  }
  document.addEventListener('focusin', focusChanged);
  document.addEventListener('focusout', focusChanged);
  viewport?.addEventListener('resize', schedule);
  viewport?.addEventListener('scroll', schedule, {passive:true});
  window.addEventListener('resize', schedule);
  window.addEventListener('orientationchange', () => {baseline = 0; focusChanged()});
  update();
})();
