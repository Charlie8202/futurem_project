#!/usr/bin/env node
/*
 * YAML 시나리오 한 장으로 웹 화면 시연 영상을 만드는 범용 러너.
 * 시나리오가 바뀌어도 이 파일은 그대로 두고 YAML만 바꾸면 된다.
 *
 * 사용법:
 *   node player.mjs <scenario.yaml> [--out <name>] [--headed]
 *
 * 결과: ../out/<name>.mp4  (실패 시 ../out/<name>-fail.png 도 같이 남음)
 */
import { chromium } from "playwright";
import yaml from "js-yaml";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { spawnSync } from "node:child_process";
import ffmpegPath from "ffmpeg-static";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const SKILL_ROOT = path.resolve(__dirname, "..");
const OVERLAY_JS = fs.readFileSync(path.join(__dirname, "overlay.js"), "utf-8");

function parseArgs(argv) {
  const args = { headed: false };
  const rest = [];
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === "--out") args.out = argv[++i];
    else if (a === "--headed") args.headed = true;
    else if (a === "--debug") args.debug = true;
    else rest.push(a);
  }
  args.scenarioPath = rest[0];
  return args;
}

function rand(min, max) {
  return min + Math.random() * (max - min);
}

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms));
}

// 두 점 사이를 2차 베지어 곡선으로 부드럽게 잇는 중간 좌표들을 생성한다.
function bezierPoints(x0, y0, x1, y1, steps) {
  const dx = x1 - x0, dy = y1 - y0;
  const dist = Math.hypot(dx, dy) || 1;
  // 이동 방향에 수직으로 살짝 휘어지게(사람 손 궤적처럼) 제어점을 둔다.
  const bow = Math.min(120, dist * 0.25) * (Math.random() < 0.5 ? -1 : 1);
  const mx = (x0 + x1) / 2 - (dy / dist) * bow;
  const my = (y0 + y1) / 2 + (dx / dist) * bow;
  const pts = [];
  for (let i = 1; i <= steps; i++) {
    const t = i / steps;
    const it = 1 - t;
    const x = it * it * x0 + 2 * it * t * mx + t * t * x1;
    const y = it * it * y0 + 2 * it * t * my + t * t * y1;
    pts.push([x, y]);
  }
  return pts;
}

class Runner {
  constructor(page, opts) {
    this.page = page;
    this.cur = { x: opts.viewport.width / 2, y: opts.viewport.height / 2 };
  }

  async setCursor(x, y) {
    await this.page.evaluate(([x, y]) => window.__demo && window.__demo.setCursor(x, y), [x, y]);
  }

  // 가상 커서 + 실제 OS 마우스를 함께 곡선으로 이동시킨다(호버 상태도 같이 발생).
  async moveTo(x, y, { steps } = {}) {
    const dist = Math.hypot(x - this.cur.x, y - this.cur.y);
    const n = steps || Math.max(8, Math.min(40, Math.round(dist / 18)));
    const pts = bezierPoints(this.cur.x, this.cur.y, x, y, n);
    for (const [px, py] of pts) {
      await this.page.mouse.move(px, py);
      await this.setCursor(px, py);
      await sleep(rand(8, 16));
    }
    this.cur = { x, y };
  }

  async clickRipple() {
    await this.page.evaluate(([x, y]) => window.__demo && window.__demo.click(x, y), [this.cur.x, this.cur.y]);
  }

  async caption(text) {
    await this.page.evaluate((t) => window.__demo && window.__demo.caption(t), text || "");
  }

  async chapter(title, subtitle) {
    await this.page.evaluate(([t, s]) => window.__demo && window.__demo.chapter(t, s), [title, subtitle || ""]);
  }

  async hideChapter() {
    await this.page.evaluate(() => window.__demo && window.__demo.hideChapter());
  }

  async highlightBox(box, pad = 10) {
    await this.page.evaluate(
      ([x, y, w, h]) => window.__demo && window.__demo.highlight(x, y, w, h),
      [box.x - pad, box.y - pad, box.width + pad * 2, box.height + pad * 2]
    );
  }

  async hideHighlight() {
    await this.page.evaluate(() => window.__demo && window.__demo.hideHighlight());
  }

  async boxOf(selector) {
    const loc = this.page.locator(selector).first();
    await loc.waitFor({ state: "visible", timeout: 15000 });
    await loc.scrollIntoViewIfNeeded();
    const box = await loc.boundingBox();
    if (!box) throw new Error(`요소를 찾을 수 없음(bounding box 없음): ${selector}`);
    return { loc, box };
  }

  async typeHuman(selector, text, { minDelay = 55, maxDelay = 140 } = {}) {
    const { loc } = await this.boxOf(selector);
    await loc.click();
    for (const ch of String(text)) {
      await this.page.keyboard.type(ch);
      await sleep(rand(minDelay, maxDelay));
    }
  }
}

async function runStep(runner, page, step, ctx) {
  const holdAfter = step.caption_ms ?? 1200;

  switch (step.action) {
    case "navigate": {
      const url = /^https?:\/\//.test(step.url) ? step.url : new URL(step.url, ctx.baseUrl).toString();
      await page.goto(url, { waitUntil: "load" });
      await page.waitForTimeout(step.settle_ms ?? 500);
      break;
    }
    case "chapter": {
      await runner.chapter(step.title, step.subtitle);
      await sleep(step.duration ?? 2200);
      await runner.hideChapter();
      await sleep(300);
      break;
    }
    case "caption": {
      await runner.caption(step.text);
      await sleep(step.duration ?? 1800);
      if (step.clear !== false) await runner.caption("");
      break;
    }
    case "wait": {
      if (step.selector) {
        await page.locator(step.selector).first().waitFor({
          state: step.state || "visible",
          timeout: step.timeout ?? 15000,
        });
      } else {
        await sleep(step.ms ?? 1000);
      }
      break;
    }
    case "hover":
    case "move": {
      const { box } = await runner.boxOf(step.selector);
      const tx = box.x + box.width / 2;
      const ty = box.y + box.height / 2;
      if (step.caption) await runner.caption(step.caption);
      await runner.moveTo(tx, ty);
      await sleep(step.hold_ms ?? 300);
      break;
    }
    case "click": {
      const { loc, box } = await runner.boxOf(step.selector);
      const tx = box.x + box.width / 2;
      const ty = box.y + box.height / 2;
      if (step.caption) await runner.caption(step.caption);
      await runner.moveTo(tx, ty);
      await sleep(rand(120, 240));
      await runner.clickRipple();
      await loc.click({ delay: rand(40, 90), force: !!step.force });
      await sleep(step.settle_ms ?? 500);
      if (step.caption && step.caption_hold !== false) {
        await sleep(holdAfter);
        await runner.caption("");
      }
      break;
    }
    case "type": {
      if (step.caption) await runner.caption(step.caption);
      const { box } = await runner.boxOf(step.selector);
      await runner.moveTo(box.x + box.width / 2, box.y + box.height / 2);
      await runner.typeHuman(step.selector, step.text, step);
      if (step.press) await page.keyboard.press(step.press);
      await sleep(step.settle_ms ?? 400);
      if (step.caption && step.caption_hold !== false) {
        await sleep(holdAfter);
        await runner.caption("");
      }
      break;
    }
    case "highlight": {
      const { box } = await runner.boxOf(step.selector);
      if (step.caption) await runner.caption(step.caption);
      await runner.highlightBox(box, step.padding ?? 10);
      await sleep(step.duration ?? 2000);
      await runner.hideHighlight();
      if (step.caption) await runner.caption("");
      break;
    }
    case "scroll": {
      if (step.selector) {
        await page.locator(step.selector).first().scrollIntoViewIfNeeded();
      } else {
        await page.mouse.wheel(0, step.dy ?? 600);
      }
      await sleep(step.settle_ms ?? 400);
      break;
    }
    case "debug_probe": {
      const info = await page.evaluate(() => {
        const el = document.getElementById("__demo_cursor");
        const root = document.getElementById("__demo_root");
        return {
          hasDemo: !!window.__demo,
          hasRoot: !!root,
          hasCursor: !!el,
          rootParent: root ? root.parentElement?.tagName : null,
          cursorStyle: el ? { left: el.style.left, top: el.style.top } : null,
          cursorRect: el ? (({ x, y, width, height }) => ({ x, y, width, height }))(el.getBoundingClientRect()) : null,
          bodyChildCount: document.body ? document.body.children.length : -1,
        };
      });
      console.log("DEBUG_PROBE", JSON.stringify(info));
      break;
    }
    case "screenshot": {
      const p = path.join(ctx.outDir, `${ctx.outName}-${step.name || "shot"}.png`);
      await page.screenshot({ path: p });
      break;
    }
    default:
      throw new Error(`알 수 없는 action: ${step.action}`);
  }
}

async function main() {
  const args = parseArgs(process.argv.slice(2));
  if (!args.scenarioPath) {
    console.error("사용법: node player.mjs <scenario.yaml> [--out <name>] [--headed]");
    process.exit(1);
  }

  const scenarioAbs = path.resolve(process.cwd(), args.scenarioPath);
  const scenario = yaml.load(fs.readFileSync(scenarioAbs, "utf-8"));

  const outName = args.out || scenario.output || path.basename(scenarioAbs, path.extname(scenarioAbs));
  const outDir = path.resolve(scenario.out_dir ? path.resolve(SKILL_ROOT, scenario.out_dir) : path.join(SKILL_ROOT, "out"));
  fs.mkdirSync(outDir, { recursive: true });

  const viewport = {
    width: scenario.viewport?.width ?? 1920,
    height: scenario.viewport?.height ?? 1080,
  };
  const baseUrl = scenario.base_url || "http://localhost";

  const browser = await chromium.launch({ headless: !args.headed });
  const context = await browser.newContext({
    viewport,
    recordVideo: { dir: outDir, size: viewport },
  });
  await context.addInitScript({ content: OVERLAY_JS });
  const page = await context.newPage();
  if (args.debug) {
    page.on("console", (msg) => console.log("[page console]", msg.type(), msg.text()));
    page.on("pageerror", (err) => console.log("[pageerror]", err.message));
  }
  const runner = new Runner(page, { viewport });
  const ctx = { baseUrl, outDir, outName };

  let failed = null;
  try {
    for (const [i, step] of (scenario.steps || []).entries()) {
      console.log(`[${i + 1}/${scenario.steps.length}] ${step.action}${step.selector ? " " + step.selector : ""}`);
      await runStep(runner, page, step, ctx);
    }
  } catch (err) {
    failed = err;
    const failPath = path.join(outDir, `${outName}-fail.png`);
    try {
      await page.screenshot({ path: failPath, fullPage: false });
      console.error(`실패 지점 스크린샷 저장: ${failPath}`);
    } catch (shotErr) {
      console.error("실패 스크린샷 저장도 실패:", shotErr.message);
    }
  }

  const video = page.video();
  await context.close(); // 비디오 파일 flush 는 close 시점에 완료됨
  await browser.close();

  if (failed) {
    console.error("시나리오 실행 실패:", failed.message);
    process.exitCode = 1;
    return;
  }

  const webmPath = video ? await video.path() : null;
  if (!webmPath || !fs.existsSync(webmPath)) {
    console.error("녹화 파일(webm)을 찾을 수 없습니다.");
    process.exitCode = 1;
    return;
  }

  const mp4Path = path.join(outDir, `${outName}.mp4`);
  console.log(`mp4 변환 중... (${ffmpegPath})`);
  const res = spawnSync(
    ffmpegPath,
    ["-y", "-i", webmPath, "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart", mp4Path],
    { stdio: "inherit" }
  );
  if (res.status !== 0) {
    console.error("ffmpeg 변환 실패 (webm 원본은 보존됨):", webmPath);
    process.exitCode = 1;
    return;
  }
  fs.rmSync(webmPath, { force: true });
  console.log(`완료: ${mp4Path}`);
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
