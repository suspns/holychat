import { chromium } from "playwright-core";
import { readFileSync, readdirSync } from "node:fs";
const base = "http://127.0.0.1:5056";
const browser = await chromium.launch({
  executablePath: process.env.CHROME || "/usr/bin/chromium",
  args: ["--no-sandbox"],
});
const button = (p, s) =>
  p.getByRole("button", { name: s, exact: true }).click();
const pages = [];
async function user(name, phone) {
  const p = await browser.newPage({ viewport: { width: 390, height: 820 } });
  pages.push(p);
  p.setDefaultTimeout(8000);
  p.on("pageerror", (e) => console.error("UI error", e.message));
  p.on("console", (m) => {
    if (m.type() === "error") console.error(m.text().slice(0, 200));
  });
  await p.goto(base);
  await p.getByLabel("Local passphrase").fill("Local demo only! 206");
  if (process.env.PREVIEW)
    await p.screenshot({ path: process.env.PREVIEW + "/start.png" });
  await button(p, "Create local vault");
  await p.getByLabel("Fictional phone").fill(phone);
  await button(p, "Request test code");
  await p.getByText("Check your test mailbox").waitFor();
  await p.evaluate(async () => {
    await navigator.serviceWorker.ready;
    if (!(await caches.match("/icon512.png")))
      throw Error("App shell incomplete");
  });
  const dir = process.env.HC_HOME + "/outbox/";
  const code = await p.locator(".intro").textContent();
  const key = readdirSync(dir).find((n) => code.includes(n.slice(0, 6)));
  await p
    .getByLabel("Code", { exact: true })
    .fill(readFileSync(dir + key, "utf8"));
  await button(p, "Sign in");
  await p.getByLabel("Your display name").fill(name);
  await p.getByRole("checkbox").check();
  await button(p, "Open inbox");
  await p.getByText("Conversations", { exact: true }).waitFor();
  if (process.env.PREVIEW)
    await p.screenshot({ path: process.env.PREVIEW + "/inbox.png" });
  return p;
}
try {
  const a = await user("Riya", "+12025550141"),
    b = await user("Zayn", "+12025550142");
  await a.getByRole("button", { name: "Find a contact" }).first().click();
  await a.getByLabel("Fictional number").fill("+12025550142");
  await button(a, "Find and open chat");
  const text = "See you after class?";
  await a.getByLabel("Message", { exact: true }).fill(text);
  await button(a, "Send");
  await button(b, "Riya");
  await b.getByText(text, { exact: false }).first().waitFor();
  await b.getByLabel("Message", { exact: true }).fill("Yes, at the library!");
  await button(b, "Send");
  await a.getByText("Yes, at the library!", { exact: false }).first().waitFor();
  if (process.env.PREVIEW)
    await a.screenshot({ path: process.env.PREVIEW + "/chat.png" });
  await button(a, "Safety number");
  await a.locator("dialog canvas").waitFor();
  await button(a, "I compared all digits and they match");
  await button(a, "Back");
  await button(a, "Privacy");
  await button(a, "Lock this device");
  await a.getByLabel("Local passphrase").fill("Local demo only! 206");
  await button(a, "Unlock");
  await a.getByText("Conversations", { exact: true }).waitFor();
  await button(a, "Zayn");
  await a.getByText("Yes, at the library!", { exact: false }).first().waitFor();
  console.log(
    "PASS mobile UI onboarding, mutual chat, QR, lock, restore encrypted state",
  );
} catch (e) {
  for (const p of pages)
    console.error((await p.locator("body").innerText()).slice(-280));
  throw e;
} finally {
  await browser.close();
}
