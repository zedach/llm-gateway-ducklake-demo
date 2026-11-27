// Screenshots for the README. Needs Node and Playwright (npm install playwright@1) and the stack up
// on localhost. docs/screenshots/take_all.py runs the whole sequence, agent scenario included.
//
//   node docs/screenshots/capture.js <dashboard title> <output.png> [user] [password]
//       a Superset dashboard, signed in as that Superset user (default admin)
//   node docs/screenshots/capture.js --qod-branches <expanded.png> <diff.png>
//       the QoD console's Branches tab as ops, with the agent's branch expanded (change set and
//       proposal), then the row diff of analytics.key_team_map; needs a proposed branch
//   node docs/screenshots/capture.js --qod-maintenance <output.png>
//       the QoD console's Maintenance page as ops (tenant acme), with its run history; start a
//       manual run first (Advanced: run maintenance now) to have one row in the history
//   node docs/screenshots/capture.js --seaweedfs <output.png> <path>
//       a folder of the SeaweedFS file browser (port 8888), e.g. one partition of telemetry.llm_requests
//   node docs/screenshots/capture.js --marimo <output.png> <url>
//       a marimo notebook served in app mode (`marimo run`), once its charts have rendered
//   node docs/screenshots/capture.js --starflow <output.png>
//       Starflow's web UI (service starflow-ui, profile ui) on the analytics transforms, budget_burn open
const { chromium } = require('playwright');

async function supersetDashboard(page, title, out, user, password) {
  const base = process.env.SUPERSET_URL || 'http://localhost:8088';
  await page.goto(`${base}/login/`);
  await page.fill('#username', user);
  await page.fill('#password', password);
  await Promise.all([page.waitForNavigation({ timeout: 60000 }).catch(() => {}), page.keyboard.press('Enter')]);
  const res = await page.request.get(`${base}/api/v1/dashboard/?q=(page_size:100)`);
  const dash = (await res.json()).result.find((d) => d.dashboard_title === title);
  if (!dash) throw new Error(`no dashboard titled ${title} for ${user}`);
  await page.goto(`${base}/superset/dashboard/${dash.id}/?standalone=1`, { timeout: 120000 });
  await page.waitForLoadState('networkidle', { timeout: 120000 }).catch(() => {});
  await page.waitForTimeout(8000);
  await page.screenshot({ path: out, fullPage: true });
}

async function qodBranches(page, expandedOut, diffOut) {
  const base = process.env.QOD_MANAGER_URL || 'http://localhost:20900';
  await page.goto(`${base}/ui`, { timeout: 60000 });
  await page.waitForSelector('input[type=password]', { timeout: 60000 });
  const inputs = await page.$$('input'); // username, password, tenant
  await inputs[0].fill('ops');
  await inputs[1].fill(process.env.QOD_OPS_PASSWORD || 'demo-ops-password');
  await inputs[2].fill('acme');
  await page.click('button[type=submit]');
  await page.waitForURL(/\/ui\/t\/acme\//, { timeout: 60000 });
  await page.goto(`${base}/ui/t/acme/branches`, { timeout: 60000 });
  await page.click('button:has-text("agent-attribution-fix")');
  await page.waitForSelector('button:has-text("rows")', { timeout: 60000 });
  await page.waitForTimeout(2000);
  await page.screenshot({ path: expandedOut });
  await page.click('button:has-text("rows")');
  await page.waitForSelector('text=Diff', { timeout: 60000 });
  await page.waitForTimeout(2000);
  await page.screenshot({ path: diffOut });
}

async function qodMaintenance(page, out) {
  const base = process.env.QOD_MANAGER_URL || 'http://localhost:20900';
  await page.goto(`${base}/ui`, { timeout: 60000 });
  await page.waitForSelector('input[type=password]', { timeout: 60000 });
  const inputs = await page.$$('input'); // username, password, tenant
  await inputs[0].fill('ops');
  await inputs[1].fill(process.env.QOD_OPS_PASSWORD || 'demo-ops-password');
  await inputs[2].fill('acme');
  await page.click('button[type=submit]');
  await page.waitForURL(/\/ui\/t\/acme\//, { timeout: 60000 });
  await page.goto(`${base}/ui/t/acme/maintenance`, { timeout: 60000 });
  await page.waitForSelector('text=Run history', { timeout: 60000 });
  await page.waitForTimeout(2000);
  await page.screenshot({ path: out });
}

async function seaweedfsFolder(page, out, path) {
  const base = process.env.SEAWEEDFS_FILER_URL || 'http://localhost:8888';
  const response = await page.goto(`${base}${path}`, { timeout: 60000 });
  if (!response || !response.ok()) throw new Error(`${base}${path}: HTTP ${response && response.status()}`);
  await page.waitForLoadState('networkidle', { timeout: 60000 }).catch(() => {});
  await page.screenshot({ path: out, fullPage: true });
}

async function marimoApp(page, out, url) {
  await page.goto(url, { timeout: 120000 });
  // the notebook runs its cells on load: wait for both charts (Vega renders an SVG or a canvas)
  await page.waitForFunction(() => document.querySelectorAll('.vega-embed').length >= 2, null, { timeout: 180000 });
  await page.waitForLoadState('networkidle', { timeout: 60000 }).catch(() => {});
  // marimo scrolls inside its own container: grow the viewport to the content, then capture
  const height = await page.evaluate(() => Math.max(...Array.from(document.querySelectorAll('*')).map((e) => e.scrollHeight)));
  await page.setViewportSize({ width: 1440, height: Math.min(height + 40, 6000) });
  await page.waitForTimeout(4000);
  await page.screenshot({ path: out, fullPage: true });
}

async function starflowTransforms(page, out) {
  const base = process.env.STARFLOW_UI_URL || 'http://localhost:9900';
  await page.goto(`${base}/`, { timeout: 120000 });
  await page.fill('input[type=email]', process.env.STARFLOW_UI_USER || 'admin@localhost.local');
  await page.fill('input[type=password]', process.env.STARFLOW_UI_PASSWORD || 'admin');
  await page.click('button:has-text("Sign in")');
  await page.waitForSelector('text=gateway', { timeout: 60000 });
  await page.goto(`${base}/projects/100/transform`, { timeout: 60000 });
  await page.getByText('analytics', { exact: true }).last().click();
  await page.getByText('budget_burn', { exact: true }).first().click();
  await page.waitForSelector('text=Lineage', { timeout: 60000 });
  await page.waitForTimeout(5000);
  // dismiss the first-visit hints
  for (const hint of ['GOT IT !', 'Got it !']) {
    for (const el of await page.getByText(hint, { exact: true }).all()) await el.click().catch(() => {});
  }
  await page.waitForTimeout(1000);
  await page.screenshot({ path: out });
}

(async () => {
  const args = process.argv.slice(2);
  const browser = await chromium.launch();
  const heights = { '--qod-branches': 820, '--qod-maintenance': 900, '--seaweedfs': 520, '--marimo': 900, '--starflow': 900 };
  const page = await browser.newPage({ viewport: { width: 1440, height: heights[args[0]] || 1200 }, deviceScaleFactor: 2 });
  try {
    if (args[0] === '--qod-branches') {
      await qodBranches(page, args[1], args[2]);
    } else if (args[0] === '--qod-maintenance') {
      await qodMaintenance(page, args[1]);
    } else if (args[0] === '--seaweedfs') {
      await seaweedfsFolder(page, args[1], args[2]);
    } else if (args[0] === '--starflow') {
      await starflowTransforms(page, args[1]);
    } else if (args[0] === '--marimo') {
      await marimoApp(page, args[1], args[2]);
    } else {
      const [title, out, user = 'admin', password = process.env.SUPERSET_ADMIN_PASSWORD || 'admin'] = args;
      await supersetDashboard(page, title, out, user, password);
    }
  } finally {
    await browser.close();
  }
})();
