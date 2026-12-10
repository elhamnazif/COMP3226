// Shops through the proxy so it records bot mouse data. See README.

import { randomBytes } from "node:crypto";
import { mkdirSync, writeFileSync } from "node:fs";
import { parseArgs } from "node:util";

import { chromium, createHuman } from "@humanjs/playwright";

const PERSONALITIES = ["careful", "fast", "distracted", "precise"];
const PANE = ".mat-sidenav-content";

const { values: args } = parseArgs({
  options: {
    mode: { type: "string", default: "humanjs" },
    runs: { type: "string", default: "1" },
    products: { type: "string", default: "4" },
    personality: { type: "string" },
    "base-url": { type: "string", default: "http://127.0.0.1:8080" },
    headed: { type: "boolean", default: false },
  },
});
const BASE = args["base-url"];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function api(path, body) {
  const resp = await fetch(BASE + path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!resp.ok) throw new Error(`${path} returned ${resp.status}`);
  return resp.json();
}

async function newAccount() {
  const email = `mouse-${randomBytes(6).toString("hex")}@example.com`;
  const password = `Test-${randomBytes(12).toString("hex")}!`;
  await api("/api/Users", {
    email, password, passwordRepeat: password,
    securityQuestion: { id: 1 }, securityAnswer: randomBytes(4).toString("hex"),
  });
  const { authentication } = await api("/rest/user/login", { email, password });
  const id = JSON.parse(Buffer.from(authentication.token.split(".")[1], "base64url")).data.id;
  return { token: authentication.token, bid: authentication.bid, session: `user-${id}` };
}

async function makeMouse(page, mode, personality) {
  if (mode === "humanjs") {
    const human = await createHuman(page, { personality, cursor: false });
    return {
      async click(target) {
        // HumanJS's own scroll-to-element often misses inside Juice Shop's pane
        await target.scrollIntoViewIfNeeded();
        await human.click(target);
      },
      scroll: () => human.scroll("natural", { within: PANE }),
      pause: () => sleep(300),
    };
  }
  if (mode === "straight") {
    let at = { x: 0, y: 0 };
    return {
      async click(target) {
        await target.scrollIntoViewIfNeeded();
        const box = await target.boundingBox();
        const to = { x: box.x + box.width / 2, y: box.y + box.height / 2 };
        const steps = Math.max(5, Math.round(Math.hypot(to.x - at.x, to.y - at.y) / 20));
        await page.mouse.move(to.x, to.y, { steps });
        await page.mouse.click(to.x, to.y);
        at = to;
      },
      scroll: () => page.mouse.wheel(0, 400),
      pause: () => sleep(500),
    };
  }
  if (mode === "teleport") {
    return {
      click: (target) => target.click(),
      scroll: () => page.mouse.wheel(0, 400),
      pause: () => sleep(500),
    };
  }
  throw new Error(`unknown mode ${mode}`);
}

async function shop(browser, mode, personality) {
  const account = await newAccount();
  const context = await browser.newContext({ viewport: { width: 1280, height: 720 } });
  await context.addCookies([{ name: "token", value: account.token, url: BASE }]);
  await context.addInitScript(([token, bid]) => {
    localStorage.setItem("token", token);
    sessionStorage.setItem("bid", bid);
  }, [account.token, String(account.bid)]);

  const page = await context.newPage();
  const mouse = await makeMouse(page, mode, personality);
  const start = new Date().toISOString();

  await page.goto(BASE + "/#/search");
  await page.locator("app-product").first().waitFor();
  for (const label of ["Close Welcome Banner", "dismiss cookie message"]) {
    const button = page.getByLabel(label);
    if (await button.isVisible()) await mouse.click(button);
    await mouse.pause();
  }

  const products = await page.locator("app-product").count();
  for (let i = 0; i < Number(args.products); i++) {
    await mouse.scroll();
    await mouse.pause();
    const n = Math.floor(Math.random() * products);
    await mouse.click(page.locator("app-product").nth(n).getByLabel("Add to Basket"));
    await mouse.pause();
  }

  await mouse.click(page.getByLabel("Show the shopping cart"));
  await page.locator("#checkoutButton").waitFor();
  await mouse.pause();
  await mouse.click(page.locator("#checkoutButton"));
  await mouse.pause();
  // last mouse batch
  await sleep(2500);

  await context.close();
  return { session: account.session, start, end: new Date().toISOString(), mode, personality };
}

const browser = await chromium.launch({ headless: !args.headed });
const sessions = [];
for (let run = 0; run < Number(args.runs); run++) {
  const personality = args.mode === "humanjs"
    ? args.personality ?? PERSONALITIES[run % PERSONALITIES.length]
    : null;
  const result = await shop(browser, args.mode, personality);
  console.log(result);
  sessions.push(result);
}
await browser.close();

const dir = new URL("../../../results/raw/mouse_bot/", import.meta.url);
mkdirSync(dir, { recursive: true });
const stamp = new Date().toISOString().replace(/[-:]/g, "").slice(0, 15) + "Z";
writeFileSync(new URL(`${stamp}.json`, dir), JSON.stringify({ base_url: BASE, sessions }, null, 2));
