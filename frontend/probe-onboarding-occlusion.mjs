/**
 * Occlusion probe: is the onboarding step indicator actually visible, or is it
 * painted behind the full-screen `.sh-onboarding` step surface?
 *
 * For each label it reports the element returned by document.elementFromPoint()
 * at the label's own centre — if that is not the label (or a descendant), the
 * indicator is occluded and its text is dead UI.
 */
import { chromium } from 'playwright';

const BASE = process.env.BASE_URL || 'http://127.0.0.1:51999';
if (!/^http:\/\/(127\.0\.0\.1|localhost):\d+$/.test(BASE)) {
  console.error('REFUSED: loopback only'); process.exit(2);
}
const RUN = Date.now().toString(36).slice(-6);
const EMAIL = `g121occ-${RUN}@cert.local`;
const PASSWORD = process.env.PROBE_PASSWORD || Array.from({length:16},()=>Math.random().toString(36)[2]).join('')+'A1!';

const browser = await chromium.launch();
try {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 } });
  const page = await ctx.newPage();
  await page.request.post(`${BASE}/api/v1/auth/signup`,
    { data: { name: 'Occ', email: EMAIL, password: PASSWORD } });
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

  await page.goto(`${BASE}/`, { waitUntil: 'domcontentloaded' });
  await page.waitForTimeout(1200);

  const info = await page.evaluate(() => {
    const out = { labels: [], stepRoots: [], bodyBg: getComputedStyle(document.body).backgroundColor };
    for (const el of document.querySelectorAll('.sh-onboarding-step-label')) {
      const r = el.getBoundingClientRect();
      const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
      const top = document.elementFromPoint(cx, cy);
      out.labels.push({
        text: (el.textContent || '').trim(),
        rect: { x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height) },
        topElement: top ? `${top.tagName}.${String(top.className).slice(0, 40)}` : null,
        selfHit: top ? el.contains(top) || top === el : false,
        visible: getComputedStyle(el).visibility,
        display: getComputedStyle(el).display,
      });
    }
    for (const el of document.querySelectorAll('.sh-onboarding')) {
      const cs = getComputedStyle(el);
      out.stepRoots.push({
        position: cs.position, inset: `${cs.top},${cs.left}`, background: cs.backgroundColor,
        zIndex: cs.zIndex, rect: el.getBoundingClientRect().height,
      });
    }
    return out;
  });
  console.log(JSON.stringify(info, null, 1));
} finally {
  await browser.close();
}
