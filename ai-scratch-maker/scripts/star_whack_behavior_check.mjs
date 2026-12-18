// star_whack 行为校验：标题态 / 开始复位 / 9 只克隆（不许多出本体）/ 点击计分 /
// 倒计时跑到 0 → 结算页出现 → 星灵清零 / 再来一局复位 / 回标题。
// 用法: node star_whack_behavior_check.mjs <star_whack.sb3>
//
// 为什么有这一条：
//   2026-12-18 只看静态检查时，star_whack 是 5.00 S + 门禁全过，但真跑才发现
//   ① 倒计时卡在 01（`时间 > 1` 才减）→ 结算页永远不出现
//   ② 本体也收 t_world 广播 → 9 克隆 + 1 本体 = 10 只星灵（第 9 洞叠两只）
//   这两类「要跑到尾 / 要数克隆」的 bug 只有真跑才抓得住，固化成这条 check。
import fs from "node:fs";
import { findScratchVM, loadScratchVM, skipMessage } from "./scratch_vm_path.mjs";

const vmPath = findScratchVM();
if (!vmPath) { console.error(skipMessage("SKIP_STAR_WHACK")); process.exit(0); }
const VirtualMachine = loadScratchVM(vmPath);

const sb3Path = process.argv[2];
if (!sb3Path) { console.error("用法: node star_whack_behavior_check.mjs <star_whack.sb3>"); process.exit(2); }

let vm = null;
const num = (x) => (typeof x === "string" ? parseFloat(x) : x);
const getVar = (name) => {
  for (const t of vm.runtime.targets)
    for (const id of Object.keys(t.variables || {}))
      if (t.variables[id] && t.variables[id].name === name) return t.variables[id].value;
  return undefined;
};
const varOf = (target, name) => {
  for (const id of Object.keys(target.variables || {}))
    if (target.variables[id] && target.variables[id].name === name) return target.variables[id].value;
  return undefined;
};
const stars = () => vm.runtime.targets.filter((t) => t.sprite && t.sprite.name === "星灵" && !t.isOriginal);
const spriteExists = (name) => vm.runtime.targets.some((t) => t.sprite && t.sprite.name === name);

(async () => {
  vm = new VirtualMachine();
  const buf = fs.readFileSync(sb3Path);
  const ab = buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength);
  await vm.loadProject(ab);
  vm.runtime.currentStepTime = 1000 / 30;

  const stepN = async (n) => {
    for (let i = 0; i < n; i++) { vm.runtime.currentMSecs += 33; vm.runtime._step(); await Promise.resolve(); }
  };
  const broadcast = (msg) => vm.runtime.startHats("event_whenbroadcastreceived", { BROADCAST_OPTION: msg });

  const bad = [];
  const snap = {};
  const notes = [];

  // A. 绿旗 -> 标题态，且没有星灵克隆
  vm.greenFlag(); await stepN(5);
  snap.绿旗后游戏状态 = num(getVar("游戏状态"));
  snap.绿旗后星灵克隆 = stars().length;
  if (snap.绿旗后游戏状态 !== 0) bad.push("绿旗后未回标题态(游戏状态!=0): " + snap.绿旗后游戏状态);
  if (snap.绿旗后星灵克隆 !== 0) bad.push("绿旗后仍有星灵克隆: " + snap.绿旗后星灵克隆);

  // B. 开始游戏 -> 游戏态 + 干净复位 + 恰好 9 只克隆（9 个洞，各一只）
  broadcast("开始游戏"); await stepN(6);
  snap.开始后游戏状态 = num(getVar("游戏状态"));
  snap.开始后分数 = num(getVar("分数"));
  snap.开始后时间 = num(getVar("时间"));
  snap.开始后关卡 = num(getVar("关卡"));
  snap.开始后星灵克隆 = stars().length;
  if (snap.开始后游戏状态 !== 1) bad.push("开始后未进入游戏态: " + snap.开始后游戏状态);
  if (snap.开始后分数 !== 0) bad.push("开始后分数未复位: " + snap.开始后分数);
  if (snap.开始后时间 !== 60) bad.push("开始后时间未复位(应为60): " + snap.开始后时间);
  if (snap.开始后关卡 !== 1) bad.push("开始后关卡未复位(应为1): " + snap.开始后关卡);
  if (snap.开始后星灵克隆 !== 9) bad.push("开始后星灵克隆数不是 9: " + snap.开始后星灵克隆);

  // C. 冒头 + 可见克隆 ≤ 9（防「本体也冒头」回归：曾经 9 克隆 + 1 本体 = 10 只）
  let upTarget = null;
  let maxVisible = 0;
  for (let i = 0; i < 400 && !upTarget; i++) {
    await stepN(1);
    const cur = stars();
    maxVisible = Math.max(maxVisible, cur.filter((c) => c.visible).length);
    upTarget = cur.find((c) => c.visible && num(varOf(c, "状态")) === 1) || null;
  }
  snap.冒头等待帧 = "≤400";
  snap.最大可见星灵 = maxVisible;
  if (!upTarget) bad.push("跑了 400 帧没有星灵冒头");
  if (maxVisible > 9) bad.push("可见星灵超过 9（本体也冒头？）: " + maxVisible);

  // D. 点击计分：点一只非暗星（种类 1 普通 / 2 彩星 ×3）；暗星（3）跳过
  if (upTarget) {
    const score0 = num(getVar("分数"));
    const combo0 = num(getVar("连击"));
    const kind = num(varOf(upTarget, "种类"));
    vm.runtime.startHats("event_whenthisspriteclicked", null, upTarget);
    await stepN(4);
    const score1 = num(getVar("分数"));
    const combo1 = num(getVar("连击"));
    snap.点击种类 = kind;
    snap.点击得分 = score1 - score0;
    snap.点击后连击 = combo1;
    if (kind === 3) {
      // 暗星：扣 2 分 + 连击归零
      if (combo1 !== 0) bad.push("点暗星后连击未归零: " + combo1);
    } else {
      // 分数公式已含连击数（(连击+1) × 分值），分数对就证明连击加了。
      // 不单独断言 combo1：别的星灵超时缩回会把全局连击清零（漏击即断连击的设计），
      // 点完再读连击会踩到这种时序竞态。
      const expect = (combo0 + 1) * (kind === 2 ? 3 : 1);
      if (score1 - score0 !== expect) bad.push("点星得分不对: 得" + (score1 - score0) + " 期望" + expect + " (种类" + kind + ")");
      if (score1 - score0 <= 0) bad.push("点中星灵未加分: " + (score1 - score0));
    }
  }

  // E. 长跑：倒计时必须能走到 0 并进入结算态（修前卡在 01 不动 → 这条会超时失败）
  let framesToEnd = 0;
  let stuckAt1 = 0;
  let sawTime1 = false;
  for (let i = 0; i < 5000; i++) {
    await stepN(1);
    framesToEnd = i + 1;
    const t = num(getVar("时间"));
    const st = num(getVar("游戏状态"));
    if (st === 2) break;
    if (t <= 1) {
      sawTime1 = true;
      stuckAt1++;
      if (stuckAt1 >= 240) break; // 4 秒还不结算 = 卡死
    }
  }
  snap.到结算帧数 = framesToEnd;
  snap.到结算时游戏状态 = num(getVar("游戏状态"));
  snap.到结算时时间 = num(getVar("时间"));
  if (num(getVar("游戏状态")) !== 2) {
    bad.push("倒计时走完没进结算态（卡在时间=" + getVar("时间") + " 帧=" + framesToEnd +
      (sawTime1 ? "，在 1 卡了 " + stuckAt1 + " 帧" : "") + "）");
  }
  await stepN(12); // 等 公布成绩 → 结算页 show
  const settle = vm.runtime.targets.find((t) => t.sprite && t.sprite.name === "结算页");
  snap.结算页可见 = settle ? settle.visible : "缺角色";
  if (settle && !settle.visible) bad.push("结算态下结算页未显示");
  const visStarsInEnd = stars().filter((c) => c.visible).length;
  snap.结算态可见星灵 = visStarsInEnd;
  if (visStarsInEnd !== 0) bad.push("结算态仍有可见星灵: " + visStarsInEnd);

  // F. 再来一局 -> 完全复位
  broadcast("开始游戏"); await stepN(6);
  snap.重开游戏状态 = num(getVar("游戏状态"));
  snap.重开分数 = num(getVar("分数"));
  snap.重开时间 = num(getVar("时间"));
  if (snap.重开游戏状态 !== 1) bad.push("再来一局后未回游戏态: " + snap.重开游戏状态);
  if (snap.重开分数 !== 0) bad.push("再来一局后分数未复位: " + snap.重开分数);
  if (snap.重开时间 !== 60) bad.push("再来一局后时间未复位: " + snap.重开时间);

  // G. 回标题 -> 游戏状态=0
  broadcast("回标题"); await stepN(4);
  snap.回标题游戏状态 = num(getVar("游戏状态"));
  if (snap.回标题游戏状态 !== 0) bad.push("回标题后未回标题态: " + snap.回标题游戏状态);

  // H. 关键角色存在
  for (const n of ["星灵", "星杖", "结算页", "再来一局", "返回首页", "首页开始", "分数显示", "时间显示", "最佳显示"])
    if (!spriteExists(n)) bad.push("缺少关键角色: " + n);

  if (bad.length === 0) {
    console.log("STAR_WHACK_LOGIC_OK 标题=" + snap.绿旗后游戏状态 +
      " 开局=" + snap.开始后游戏状态 + "/分" + snap.开始后分数 + "/时" + snap.开始后时间 + "/关" + snap.开始后关卡 +
      " 克隆=" + snap.开始后星灵克隆 + " 最大可见=" + snap.最大可见星灵 +
      " 点击=" + snap.点击种类 + "类/+" + snap.点击得分 +
      " 到结算=" + snap.到结算帧数 + "帧(时间" + snap.到结算时时间 + ")" +
      " 重开=" + snap.重开游戏状态 + "/分" + snap.重开分数 + " 回标题=" + snap.回标题游戏状态);
    for (const n of notes) console.log("  · note: " + n);
    process.exit(0);
  } else {
    console.log("STAR_WHACK_LOGIC_FAIL");
    for (const b of bad) console.log("  ✗ " + b);
    for (const n of notes) console.log("  · note: " + n);
    process.exit(1);
  }
})().catch((e) => { console.error("STAR_WHACK_CHECK_ERROR", e && e.message); process.exit(1); });
