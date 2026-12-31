// Error reporting for the hosted demo pages only. Reports from the HTML files that
// branchweft writes locally never load this file.
(() => {
  'use strict';
  const script = document.currentScript;
  const SDK = new URL('./vendor/sentry-browser-11.30.0.min.js', script.src).href;
  const RELEASE = 'branchweft@' + (script.dataset.release || 'unknown');
  const EXTENSION = /^(?:chrome|moz|safari|safari-web|ms-browser)-extension:\/\//i;
  const early = [];
  let sdk = null, loading = false;
  const onError = event => { if (early.length < 20) early.push({error: event.error || new Error(event.message || 'Script error'), at: Date.now()}); };
  const onRejection = event => { if (early.length < 20) early.push({error: event.reason, at: Date.now()}); };
  addEventListener('error', onError);
  addEventListener('unhandledrejection', onRejection);

  const strip = value => {
    if (typeof value !== 'string') return value;
    try { const url = new URL(value, location.href); url.search = ''; url.hash = ''; return url.href; }
    catch { return value.split(/[?#]/)[0]; }
  };
  const extensionOnly = event => {
    const frames = (event.exception?.values || []).flatMap(value => value.stacktrace?.frames || []);
    return frames.length > 0 && frames.every(frame => EXTENSION.test(frame.filename || frame.abs_path || ''));
  };
  function beforeSend(event) {
    if (extensionOnly(event)) return null;
    if (event.request?.url) event.request.url = strip(event.request.url);
    if (event.request) { delete event.request.query_string; delete event.request.headers; }
    for (const value of event.exception?.values || [])
      for (const frame of value.stacktrace?.frames || []) {
        if (frame.filename) frame.filename = strip(frame.filename);
        if (frame.abs_path) frame.abs_path = strip(frame.abs_path);
      }
    for (const crumb of event.breadcrumbs || [])
      if (crumb.data) for (const key of ['url', 'from', 'to']) if (crumb.data[key]) crumb.data[key] = strip(crumb.data[key]);
    return event;
  }
  function ready() {
    sdk = window.Sentry;
    sdk.init({
      dsn: 'https://6c0f1951a9ce2b1029d5384ca9ea2607@o4512694046031872.ingest.us.sentry.io/4512694632382464',
      environment: 'production', release: RELEASE, sendDefaultPii: false,
      integrations: defaults => defaults.filter(i => i.name !== 'BrowserSession'),
      beforeSend, beforeBreadcrumb(crumb) {
        if (crumb.data?.url) crumb.data.url = strip(crumb.data.url);
        return crumb;
      },
    });
    removeEventListener('error', onError);
    removeEventListener('unhandledrejection', onRejection);
    for (const item of early.splice(0)) sdk.withScope(scope => { scope.setExtra('captured_at', new Date(item.at).toISOString()); sdk.captureException(item.error); });
    if (new URLSearchParams(location.search).get('sentry-selftest') === '1')
      setTimeout(() => { throw new Error('Branchweft Sentry self-test'); }, 0);
  }
  function load() {
    if (loading) return;
    loading = true;
    const tag = document.createElement('script');
    tag.src = SDK; tag.crossOrigin = 'anonymous';
    tag.onload = () => { try { ready(); } catch {} };
    document.head.append(tag);
  }
  // Fetch the SDK a few seconds after the page has loaded, when the main thread is idle,
  // so reporting never competes with the first paint. A 2 second idle timeout bounds the wait.
  const idle = () => 'requestIdleCallback' in window ? requestIdleCallback(load, {timeout: 2000}) : setTimeout(load, 0);
  const later = () => setTimeout(idle, 3000);
  if (document.readyState === 'complete') later(); else addEventListener('load', later, {once: true});
})();
