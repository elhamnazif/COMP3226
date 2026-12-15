import { spawn } from "node:child_process";
import { randomBytes } from "node:crypto";
import { mkdirSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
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
    // place the order and leave the window open, for the live demo
    checkout: { type: "boolean", default: false },
    hold: { type: "string", default: "20" },
  },
});
const BASE = args["base-url"];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function api(path, body, token) {
  const resp = await fetch(BASE + path, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...(token && { Authorization: `Bearer ${token}` }) },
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

// skip the address and payment forms, the order summary page reads these from sessionStorage
async function placeOrder(page, mouse, token) {
  const address = await api("/api/Addresss", {
    fullName: "Mouse Bot", mobileNum: 91234567, zipCode: "81300",
    streetAddress: "1 Jalan Demo", city: "Johor Bahru", state: "Johor", country: "Malaysia",
  }, token);
  const card = await api("/api/Cards", {
    fullName: "Mouse Bot", cardNum: 4111111111111111, expMonth: 12, expYear: 2090,
  }, token);
  await page.evaluate(([a, c]) => {
    sessionStorage.setItem("addressId", a);
    sessionStorage.setItem("deliveryMethodId", "1");
    sessionStorage.setItem("paymentId", c);
  }, [String(address.data.id), String(card.data.id)]);
  await page.goto(BASE + "/#/order-summary");
  await page.locator("#checkoutButton").waitFor();
  await mouse.pause();
  const response = page.waitForResponse((r) => r.url().includes("/checkout"));
  await mouse.click(page.locator("#checkoutButton"));
  console.log(`checkout returned ${(await response).status()}`);
  await sleep(Number(args.hold) * 1000);
}

async function shop(browser, mode, personality) {
  const account = await newAccount();
  // a fixed viewport renders at 1x and looks blurry on scaled screens
  const context = await browser.newContext({ viewport: args.headed ? null : { width: 1280, height: 720 } });
  await context.addCookies([{ name: "token", value: account.token, url: BASE }]);
  await context.addInitScript(([token, bid]) => {
    localStorage.setItem("token", token);
    sessionStorage.setItem("bid", bid);
  }, [account.token, String(account.bid)]);

  // Playwright doesn't draw its cursor, so show a dot where it is
  if (args.headed) await context.addInitScript(() => {
    addEventListener("mousemove", (e) => {
      let dot = document.getElementById("bot-cursor");
      if (!dot) {
        dot = document.createElement("div");
        dot.id = "bot-cursor";
        dot.style.cssText = "position:fixed;width:14px;height:14px;margin:-7px 0 0 -7px;border-radius:50%;"
          + "background:red;pointer-events:none;z-index:2147483647";
        document.body.appendChild(dot);
      }
      dot.style.left = e.clientX + "px";
      dot.style.top = e.clientY + "px";
    }, true);
  });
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
  if (args.checkout) {
    await placeOrder(page, mouse, account.token);
  } else {
    await mouse.click(page.locator("#checkoutButton"));
    await mouse.pause();
    await sleep(2500);
  }

  await context.close();
  return { session: account.session, start, end: new Date().toISOString(), mode, personality };
}

// stops the presenter's real mouse getting recorded as the bot's
const clickthrough = args.headed && process.platform === "win32"
  ? spawn("powershell", ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
      fileURLToPath(new URL("../clickthrough.ps1", import.meta.url))], { stdio: "ignore" })
  : null;
const browser = await chromium.launch({ headless: !args.headed, args: args.headed ? ["--start-maximized"] : [] });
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
clickthrough?.kill();
// demo runs aren't training data
if (args.checkout) process.exit(0);

const dir = new URL("../../../results/raw/mouse_bot/", import.meta.url);
mkdirSync(dir, { recursive: true });
const stamp = new Date().toISOString().replace(/[-:]/g, "").slice(0, 15) + "Z";
writeFileSync(new URL(`${stamp}.json`, dir), JSON.stringify({ base_url: BASE, sessions }, null, 2));
