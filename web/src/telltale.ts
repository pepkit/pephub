// Telltale (usage and feedback capture) for the web app. The package is copied
// into ./vendor/telltale by telltale's scripts/vendor.sh; never edit it there.
//
// It reports what the page itself gets wrong (a script error, a request that
// got no answer, a page that crashed) and sends the notes people write in the
// feedback dialog. It never sends a URL, a form value or a token: paths become
// route patterns and text is scrubbed before it leaves the page. Non-2xx API
// answers are not reported from here, because the server records them already,
// with the real route.
//
// Only a signed-in user may send a note or an error report. The server answers
// as for a path it does not have otherwise, so nothing here fails loudly.
import * as tt from './vendor/telltale/telltale-core.js';

/** sendFeedback rejects with an Error whose `status` is the HTTP status (0: no answer). */
export { errDetail, flush, report, sendFeedback, setRoute } from './vendor/telltale/telltale-core.js';

const API_HOST = import.meta.env.VITE_API_HOST || '';
const RELEASE = import.meta.env.VITE_RELEASE || 'dev';

// The signed-in user's token, kept current by ApiProvider. Feedback and error
// reports go out with it, so the server knows who sent them.
let token: string | null = null;

const authedFetch = (url: string, init: RequestInit = {}) => {
  const headers = new Headers(init.headers);
  if (token) {
    headers.set('Authorization', `Bearer ${token}`);
  }
  return fetch(url, { ...init, headers });
};

export const setTelltaleToken = (jwt: string | null) => {
  token = jwt;
};

/** Headers that tell the server a request came from the web app, for the axios
 *  instance in ApiProvider. Telltale's own wrapFetch adds them to fetch calls. */
export const telltaleHeaders = (): Record<string, string> => ({
  'X-Telltale-Client': `web/${RELEASE}`,
  'X-Telltale-Session': tt.getSession(),
});

/** Start telltale and the page's own error listeners. Call once, before React
 *  renders, so an error thrown while mounting is reported too. */
export const initTelltale = () => {
  tt.init({ endpoint: `${API_HOST}/api/v1`, release: RELEASE, authFetch: authedFetch });
  // Covers the plain fetch calls in the app (the session check, for one).
  window.fetch = tt.wrapFetch(window.fetch);
  window.addEventListener('error', (e) =>
    tt.report('js_error', { message: e.error?.message || e.message, detail: tt.errDetail(e.error) }),
  );
  window.addEventListener('unhandledrejection', (e) =>
    tt.report('unhandled_rejection', {
      message: e.reason?.message || String(e.reason),
      detail: tt.errDetail(e.reason),
    }),
  );
  // Send what is queued when the tab is hidden or closed.
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'hidden') {
      tt.flush();
    }
  });
};

/** Report a call that got no answer at all. A call that answered 4xx or 5xx is
 *  the server's to record, not the page's. */
export const reportRequestFailed = (method: string, url: string) => {
  tt.report('fetch_failed', { message: `${method.toUpperCase()} request failed`, route: tt.routeOf(url) });
};
