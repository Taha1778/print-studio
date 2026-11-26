(() => {
 let registration = null, resumeTimer = null, wasBlurred = false;
 let wasHidden = document.visibilityState === 'hidden';
 function refreshOnOpen() {
  if (document.visibilityState === 'hidden') return;
  clearTimeout(resumeTimer);
  // pageshow and visibilitychange can describe the same Home Screen launch.
  resumeTimer = setTimeout(() => {
   if (document.visibilityState === 'hidden') return;
   window.dispatchEvent(new Event('app:resume'));
   registration?.update().catch(() => {});
  }, 100);
 }
 document.addEventListener('visibilitychange', () => {
  if (document.visibilityState === 'hidden') {
   wasHidden = true;
   clearTimeout(resumeTimer);
  } else if (wasHidden) {
   wasHidden = false;
   refreshOnOpen();
  }
 });
 // Restore fresh records when Safari/Chrome restores a page from memory.
 window.addEventListener('pageshow', event => {
  if (event.persisted) refreshOnOpen();
 });
 window.addEventListener('blur', () => { wasBlurred = true; });
 window.addEventListener('focus', () => {
  if (wasBlurred) { wasBlurred = false; refreshOnOpen(); }
 });
 window.addEventListener('online', refreshOnOpen);
 if ('serviceWorker' in navigator) {
  window.addEventListener('load', () => {
   navigator.serviceWorker.register('/sw.js', { scope: '/', updateViaCache: 'none' })
    .then(result => { registration = result; }).catch(() => {});
  });
 }
})();
