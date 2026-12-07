/**
 * Style probe: what is the browser ACTUALLY computing for the onboarding step
 * labels, and what is behind them? Prints computed color/size/weight/opacity and
 * the first opaque background found walking up the ancestor chain.
 *
 * BASE_URL=http://127.0.0.1:51999 node probe-onboarding-contrast.mjs
 */
import { chromium } from 'playwright';

const BASE = process.env.BASE_URL || 'http://127.0.0.1:51999';
if (!/^http:\/\/(127\.0\.0\.1|localhost):\d+$/.test(BASE)) {
  console.error('REFUSED: loopback only'); process.exit(2);
}
const RUN = Date.now().toString(36).slice(-6);
const EMAIL = `g121probe-${RUN}@cert.local`;
const PASSWORD = process.env.PROBE_PASSWORD || Array.from({length:16},()=>Math.random().toString(36)[2]).join('')+'A1!';

function lum(rgb) {
  const f = (c) => { const s = c / 255; return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4; };
  return 0.2126 * f(rgb[0]) + 0.7152 * f(rgb[1]) + 0.0722 * f(rgb[2]);
}
function ratio(a, b) {
  const [x, y] = [lum(a), lum(b)].sort((m, n) => n - m);
  return (x + 0.05) / (y + 0.05);
}
const parse = (s) => (s.match(/[\d.]+/g) || []).slice(0, 3).map(Number);

const browser = await chromium.launch();
try {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 } });
  const page = await ctx.newPage();

  await page.request.post(`${BASE}/api/v1/auth/signup`,
    { data: { name: 'Probe', email: EMAIL, password: PASSWORD } });
  const t = await page.request.get(`${BASE}/__test__/get-verify-token/${encodeURIComponent(EMAIL)}`);
  const { verify_token } = await t.json();
  await page.request.post(`${BASE}/api/v1/auth/verify-email`, { data: { token: verify_token || '' } });

  await page.goto(`${BASE}/auth/login`, { waitUntil: 'domcontentloaded' });
  const login = await page.evaluate(async ({ email, password }) => {
    const r = await fetch('/login/password', {
      method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email, password }),
    });
    return r.status;
  }, { email: EMAIL, password: PASSWORD });
  console.log('LOGIN', login);

  const org = await page.evaluate(async (name) => {
    const r = await fetch('/orgs', {
      method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ company_name: name }),
    });
    return r.status;
  }, `Probe Org ${RUN}`);
  console.log('ORG', org);

  for (const path of ['/', '/relationships']) {
    await page.goto(BASE + path, { waitUntil: 'domcontentloaded' });
    await page.waitForTimeout(1200);
    const info = await page.evaluate(() => {
      const out = [];
      const labels = Array.from(document.querySelectorAll('.sh-onboarding-step-label'));
      for (const el of labels) {
        const cs = getComputedStyle(el);
        let bg = null, bgEl = null;
        let node = el;
        while (node && !bg) {
          const c = getComputedStyle(node).backgroundColor;
          const m = (c.match(/[\d.]+/g) || []).map(Number);
          if (m.length >= 3 && (m.length < 4 || m[3] > 0)) { bg = c; bgEl = node.className || node.tagName; }
          node = node.parentElement;
        }
        out.push({
          text: (el.textContent || '').trim(),
          color: cs.color,
          fontSize: cs.fontSize,
          fontWeight: cs.fontWeight,
          opacity: cs.opacity,
          parentOpacity: getComputedStyle(el.parentElement).opacity,
          background: bg,
          backgroundFrom: String(bgEl).slice(0, 60),
          inlineStyle: el.getAttribute('style'),
        });
      }
      return { count: labels.length, items: out };
    });
    console.log(`\n=== ${path} labels=${info.count}`);
    for (const it of info.items) {
      const fg = parse(it.color), bg = it.background ? parse(it.background) : null;
      const r = bg ? ratio(fg, bg).toFixed(2) : 'n/a';
      console.log(`  "${it.text}" color=${it.color} bg=${it.background} from=${it.backgroundFrom} ` +
        `size=${it.fontSize} weight=${it.fontWeight} opacity=${it.opacity}/${it.parentOpacity} ` +
        `ratio=${r} inline=${it.inlineStyle}`);
    }
  }
} finally {
  await browser.close();
}
