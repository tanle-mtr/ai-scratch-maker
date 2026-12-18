#!/usr/bin/env node
// 交付前「看图」自检：真跑 N 帧 → 导出 VM 状态 → 用 sb3 素材做 DOM 渲染 → 截图。
// 从 gandi3 的 `gandi run --frames 120 && gandi view --output shot.png` 迁移来的闭环。
//
// 不用 WebGL renderer（headless 环境 WebGL 不稳定），从 VM 读每个角色
// x/y/currentCostume/visible/size/direction，再用 sb3 内的原始素材铺到 DOM。
// 能看到布局 / 位置 / 可见性 / 造型切换 / 大小 —— 足以抓「开局白屏、角色不见、全叠一起」。
//
// 用法:
//   单文件: node scripts/render_shot.mjs <x.sb3> [--out shot.png] [--frames 120] [--json report.json] [--inputs '{"broadcast":"开始游戏"}']
//   批处理: node scripts/render_shot.mjs --batch [--dir examples/output] [--outdir shots] [--frames 120]
//           （一个浏览器会话跑完整目录，省掉每件 1 分钟的启动开销；含自定义扩展的工程 SKIP）
// 依赖: npm install --no-save playwright && npx playwright install chromium（缺则 SKIP_SHOT）
//       scratch-vm bundle（~/.workbuddy/sb3_poc_runtime/node_modules，或 SCRATCH_BUNDLE_DIR）

import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

const require = createRequire(import.meta.url);
const HERE = path.dirname(fileURLToPath(import.meta.url));

const argv = process.argv.slice(2);
function arg(name, def) {
  const i = argv.indexOf(name);
  return i >= 0 ? argv[i + 1] : def;
}
const batchMode = argv.includes('--batch');
const frames = Math.max(0, parseInt(arg('--frames', '120'), 10) || 120);

const dirs = [process.env.SCRATCH_BUNDLE_DIR,
  path.join(os.homedir(), '.workbuddy', 'sb3_poc_runtime', 'node_modules')].filter(Boolean);

let chromium, JSZip;
try { ({ chromium } = require('playwright')); }
catch { console.log('SKIP_SHOT reason=no-playwright'); process.exit(0); }
try {
  for (const d of dirs) {
    if (fs.existsSync(path.join(d, 'jszip'))) { JSZip = require(path.join(d, 'jszip')); break; }
  }
  if (!JSZip) JSZip = require('jszip');
} catch { console.log('SKIP_SHOT reason=no-jszip'); process.exit(0); }

let vmBundle = null;
for (const d of dirs) {
  const p = path.join(d, 'scratch-vm', 'dist', 'web', 'scratch-vm.js');
  if (fs.existsSync(p)) { vmBundle = p; break; }
}
if (!vmBundle) { console.log('SKIP_SHOT reason=no-scratch-vm-bundle'); process.exit(0); }

// ---------- 单文件模式参数 ----------
const single = batchMode ? null : argv[0];
if (!batchMode && (!single || !fs.existsSync(single))) {
  console.error('用法: node scripts/render_shot.mjs <x.sb3> [--out shot.png] [--frames 120]');
  console.error('      node scripts/render_shot.mjs --batch [--dir examples/output] [--outdir shots]');
  process.exit(2);
}
const out = batchMode ? null : path.resolve(arg('--out', 'shot.png'));
const jsonPath = batchMode ? null : arg('--json', null);
let inputs = {};
try { inputs = JSON.parse(arg('--inputs', '{}')); } catch { inputs = {}; }

// ---------- 共用：同一个浏览器 / page 上截一个 sb3 ----------
const browser = await chromium.launch({ headless: false, args: ['--allow-file-access-from-files'] });
let page = null;

async function ensurePage() {
  if (page) return page;
  page = await browser.newPage({ viewport: { width: 480, height: 360 }, deviceScaleFactor: 1 });
  await page.setContent('<html><body style="margin:0;background:#222"><div id="root" style="position:relative;width:480px;height:360px;overflow:hidden"></div></body></html>');
  await page.addScriptTag({ path: vmBundle });
  return page;
}

// 返回 { ok, error, skip, reason, state, visible }
async function shootOne(sb3Path, outPath, fr, inp) {
  let zip;
  try { zip = await JSZip.loadAsync(fs.readFileSync(sb3Path)); }
  catch (e) { return { ok: false, error: 'bad-zip:' + e.message }; }
  const pj = JSON.parse(await zip.file('project.json').async('string'));
  // 自定义扩展（TurboWarp 扩展，需 Worker/浏览器环境）→ 跳过，不阻断。
  // 只认 extensionURLs：pj.extensions 里还会有 pen / music 这类内置扩展（可正常跑）。
  if (Object.keys(pj.extensionURLs || {}).length) {
    return { ok: false, skip: true, reason: 'custom-extension' };
  }
  const assets = {};
  const files = Object.keys(zip.files).filter((n) => /\.(svg|png|jpg|jpeg|gif)$/i.test(n));
  await Promise.all(files.map(async (n) => {
    const ext = path.extname(n).toLowerCase().slice(1);
    const data = await zip.files[n].async('nodebuffer');
    const mime = ext === 'svg' ? 'image/svg+xml' : ext === 'jpg' || ext === 'jpeg' ? 'image/jpeg' : ext === 'gif' ? 'image/gif' : 'image/png';
    assets[n] = 'data:' + mime + ';base64,' + data.toString('base64');
  }));

  const pg = await ensurePage();
  const state = await pg.evaluate(async ({ b64, frames, inputs }) => {
    try {
      const bin = atob(b64);
      const bytes = new Uint8Array(bin.length);
      for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
      const vm = new VirtualMachine();
      await vm.loadProject(bytes);
      vm.runtime.currentStepTime = 33;
      vm.greenFlag();
      const clickTargets = (inputs.clicks || []).map((c) => {
        // 找坐标处最上层可见角色（近似：只需能点到按钮即可）
        const hits = vm.runtime.targets.filter((t) => t.sprite && t.visible && !t.isStage &&
          Math.abs(t.x - c.x) < (c.radius || 110) && Math.abs(t.y - c.y) < (c.radius || 60));
        return hits[hits.length - 1] || null;
      }).filter(Boolean);
      for (let i = 0; i < frames; i++) {
        if (inputs.broadcast && i === 1) {
          vm.runtime.startHats('event_whenbroadcastreceived', { BROADCAST_OPTION: inputs.broadcast });
        }
        if (clickTargets.length && i === 1) {
          for (const t of clickTargets) {
            vm.runtime.startHats('event_whenthisspriteclicked', null, t);
          }
        }
        vm.runtime._step();
        await new Promise((r) => setTimeout(r, 0));
      }
      const st = vm.runtime.targets.filter((t) => !!t.sprite).map((t) => ({
        name: t.getName?.() || t.sprite.name,
        x: t.x, y: t.y, visible: t.visible, size: t.size, direction: t.direction,
        costume: t.currentCostume,
        rotationStyle: t.rotationStyle,
        ghost: t.effects?.GHOST || 0,
        isStage: !!t.isStage,
      }));
      try { vm.stopAll(); } catch { /* ignore */ }
      return st;
    } catch (e) { return { __error: e.message || String(e) }; }
  }, { b64: fs.readFileSync(sb3Path).toString('base64'), frames: fr, inputs: inp });

  if (state.__error) return { ok: false, error: state.__error };

  // project.json 里每个 target 的 costumes 顺序与 VM 的 currentCostume 下标一致
  const byName = {};
  for (const t of pj.targets || []) byName[t.name] = t;
  const md5of = (name, idx) => {
    const t = byName[name];
    const c = t && t.costumes && t.costumes[idx || 0];
    return c ? (c.md5ext || (c.assetId && c.assetId + '.' + (c.dataFormat || 'svg'))) : null;
  };
  const stageState = state.find((t) => t.isStage);
  const bgSrc = stageState ? assets[md5of(stageState.name, stageState.costume)] : null;
  const imgHtml = (src, style) => (src ? '<img src="' + src + '" style="' + style + '">' : '');
  let layers = bgSrc ? imgHtml(bgSrc, 'position:absolute;left:0;top:0;width:480px;height:360px') : '';
  for (const t of state) {
    if (t.isStage || !t.visible) continue;
    const src = assets[md5of(t.name, t.costume)];
    if (!src) continue;
    const scale = (t.size || 100) / 100;
    const rot = t.rotationStyle === 'don\'t rotate' ? 0 : (t.direction || 90) - 90;
    const opacity = 1 - Math.min(100, Math.max(0, t.ghost)) / 100;
    layers += imgHtml(src, 'position:absolute;left:' + (240 + t.x) + 'px;top:' + (180 - t.y) +
      'px;transform:translate(-50%,-50%) scale(' + scale + ') rotate(' + rot + 'deg);opacity:' + opacity);
  }
  await pg.evaluate((html) => { document.getElementById('root').innerHTML = html; }, layers);
  await pg.locator('#root').screenshot({ path: outPath });
  return { ok: true, state, visible: state.filter((t) => t.visible).length };
}

// ---------- 批处理模式 ----------
if (batchMode) {
  const dir = path.resolve(arg('--dir', 'examples/output'));
  const outdir = path.resolve(arg('--outdir', 'shots'));
  fs.mkdirSync(outdir, { recursive: true });
  const list = fs.readdirSync(dir).filter((f) => f.endsWith('.sb3')).sort();
  let ok = 0, err = 0, skip = 0;
  for (const f of list) {
    const stem = f.replace(/\.sb3$/, '');
    try {
      const r = await shootOne(path.join(dir, f), path.join(outdir, stem + '.png'), frames, {});
      if (r.ok) { ok++; console.log('SHOT_OK ' + stem + ' vis=' + r.visible + ' sprites=' + r.state.length); }
      else if (r.skip) { skip++; console.log('SHOT_SKIP ' + stem + ' reason=' + r.reason); }
      else { err++; console.log('SHOT_ERR ' + stem + ' reason=' + r.error); }
    } catch (e) {
      err++; console.log('SHOT_ERR ' + stem + ' reason=' + (e.message || String(e)));
    }
  }
  console.log('SHOT_BATCH_DONE total=' + list.length + ' ok=' + ok + ' err=' + err + ' skip=' + skip);
  await browser.close();
  process.exit(err > 0 ? 1 : 0);
}

// ---------- 单文件模式 ----------
const result = { sb3: single, frames, inputs, out, ok: false, state: null, error: null };
try {
  const r = await shootOne(single, out, frames, inputs);
  if (r.skip) {
    result.error = 'custom-extension';
    console.log('SHOT_SKIP reason=' + r.reason);
  } else if (!r.ok) {
    result.error = r.error;
    console.log('SHOT_ERR reason=' + r.error);
  } else {
    result.state = r.state;
    result.visible = r.visible;
    result.ok = true;
    console.log('SHOT_OK path=' + out + ' frames=' + frames + ' sprites=' + r.state.length + ' vis=' + r.visible);
  }
} catch (e) {
  result.error = e.message || String(e);
  console.log('SHOT_ERR reason=' + result.error);
} finally {
  await browser.close();
}
if (jsonPath) fs.writeFileSync(jsonPath, JSON.stringify(result, null, 2));
process.exit(result.ok ? 0 : 1);
