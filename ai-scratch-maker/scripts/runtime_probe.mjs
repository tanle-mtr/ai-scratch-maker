// 运行时真相探针：真跑一遍 sb3，实测「发生了什么」，而不是数代码里写了什么。
//
// 为什么要这个：scorecard 数「造型个数 / 有没有 animations 声明 / 变量名含不含得分」，
// 全部可以通过塞重复造型、加无用变量、挂静音音效来刷分。本探针用 scratch-vm 真跑，
// 记录真实发生的事件：变量变化次数、造型切换次数、音效触发、广播触发、角色移动。
//
// 输出 JSON（供 quality_truth.py 消费）：
// {
//   "frames": 200,
//   "runtime_errors": 0,
//   "variable_changes": {"得分": 12, ...},   // 绿旗后值真的变过的变量
//   "costume_switches": {"Cat": 8, ...},      // 造型真的切过的角色
//   "sound_plays": {"Pop": 3, ...},           // 音效真的被触发过
//   "broadcasts": {"开始": 1, ...},           // 广播真的发出过
//   "sprite_moves": {"Cat": 120, ...},        // 坐标真的变过的角色（帧数）
//   "active_threads_peak": 5,
//   "silent": bool                            // 是否全程无任何变化（死作品）
// }
//
// 用法: node runtime_probe.mjs <sb3> [--frames 200] [--json out.json]
import fs from "node:fs";
import { createRequire } from "node:module";
import { findScratchVM, loadScratchVM, skipMessage, hasCustomExtensions } from "./scratch_vm_path.mjs";

const require = createRequire(import.meta.url);
const vmPath = findScratchVM();
if (!vmPath) {
  console.error(skipMessage("SKIP_PROBE"));
  process.exit(0);
}

const argv = process.argv.slice(2);
const arg = (n, d) => { const i = argv.indexOf(n); return i >= 0 && argv[i + 1] ? argv[i + 1] : d; };
const sb3Path = argv.find((a) => !a.startsWith("--") && argv[argv.indexOf(a) - 1] !== "--frames"
  && argv[argv.indexOf(a) - 1] !== "--json");
if (!sb3Path) { console.error("用法: node runtime_probe.mjs <sb3> [--frames 200] [--json out.json]"); process.exit(2); }
const frames = parseInt(arg("--frames", "200"), 10);

const buf = fs.readFileSync(sb3Path);
// 自定义扩展需浏览器 Worker，无头环境无法真跑 → SKIP（由结构断言兜底）
if (hasCustomExtensions(buf)) {
  console.error("SKIP_PROBE 自定义扩展需 TurboWarp 浏览器加载");
  process.exit(0);
}

let VirtualMachine;
try { VirtualMachine = loadScratchVM(vmPath); }
catch (e) { console.error("SKIP_PROBE 加载 VM 失败: " + (e && e.message)); process.exit(0); }

// ---- 无头音频桩（沿用 boot_smoke_check 的做法，让含音乐的作品能加载）----
function makeAudioStub() {
  const gainNode = () => ({
    gain: { value: 1, setValueAtTime() {}, linearRampToValueAtTime() {}, setTargetAtTime() {} },
    connect() {},
  });
  const audioContext = {
    currentTime: 0, sampleRate: 44100, destination: {}, createGain: gainNode,
    createBufferSource: () => ({ playbackRate: { value: 1 }, connect() {}, start() {}, stop() {} }),
    createBiquadFilter: () => ({ frequency: { value: 1 }, Q: { value: 1 }, type: "", connect() {} }),
    createBuffer: () => ({ getChannelData: () => new Float32Array(1) }),
    decodeAudioData: () => Promise.resolve({ getChannelData: () => new Float32Array(1) }),
  };
  const makePlayer = () => ({
    isPlaying: false, isStarting: false,
    outputNode: { playbackRate: { value: 1 }, stop() {} },
    once() {}, play() {}, stop() {}, connect() {}, setVolume() {}, gain: gainNode(),
    take() { return makePlayer(); },
  });
  return {
    audioContext, currentTime: 0, getInputNode() { return { connect() {} }; },
    decodeSoundPlayer: () => Promise.resolve(makePlayer()),
    makeBuffer: () => ({ getChannelData: () => new Float32Array(1) }),
    createBank() {
      return {
        name: "headless", sampleRate: 44100, channelCount: 2, length: 1,
        getAudioBuffer: () => Promise.resolve({ getChannelData: () => new Float32Array(1) }),
        decodeSoundPlayer: () => Promise.resolve(makePlayer()),
        addSoundPlayer() {}, setEffects() {}, setVolume() {}, stopAllSounds() {},
        stop() {}, playSound() {}, playSoundId() {},
      };
    },
  };
}

function usesMusic(b) {
  // 简单文本探测：sb3 是 deflate 流，project.json 通常 STORED，可直接搜字节
  return b.includes(Buffer.from("music_playNoteForBeats")) ||
    b.includes(Buffer.from("music_setInstrument"));
}

(async () => {
  const vm = new VirtualMachine();
  vm.runtime.currentStepTime = 1000 / 30;
  vm.setTurboMode(true);
  // 只在含 music 扩展时替换音频引擎，否则保持 VM 默认（无条件替换会破坏普通作品）
  if (usesMusic(buf)) vm.runtime.audioEngine = makeAudioStub();

  const stats = {
    frames: frames, runtime_errors: 0,
    variable_changes: {}, costume_switches: {}, sound_plays: {},
    broadcasts: {}, sprite_moves: {}, active_threads_peak: 0,
  };
  const bump = (obj, key) => { obj[key] = (obj[key] || 0) + 1; };

  const ab = buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength);
  try { await vm.loadProject(ab); }
  catch (e) { console.error("PROBE_FAIL loadProject: " + (e && e.message)); process.exit(1); }
  try { vm.runtime.on("RUNTIME_ERROR", () => stats.runtime_errors++); } catch { /* ignore */ }

  // ---- Hook 1: 音效播放（sound_play / sound_playuntildone opcode）----
  // scratch-vm 的 Sound 实例有 play()；在 targets 的 sounds 上打补丁最可靠。
  for (const t of vm.runtime.targets) {
    for (const snd of Object.values(t.sounds || {})) {
      if (snd && typeof snd.play === "function") {
        const orig = snd.play.bind(snd);
        snd.play = function (...a) { bump(stats.sound_plays, snd.name || "(音效)"); return orig(...a); };
      }
    }
  }

  // ---- Hook 2: 广播（runtime.broadcast / startHats）----
  if (typeof vm.runtime.broadcast === "function") {
    const origBc = vm.runtime.broadcast.bind(vm.runtime);
    vm.runtime.broadcast = function (msg, ...rest) {
      bump(stats.broadcasts, String(msg && (msg.BROADCAST_INPUT !== undefined ? msg.BROADCAST_INPUT : msg) || msg));
      return origBc(msg, ...rest);
    };
  }

  // ---- 快照：变量值 / 造型序号 / 坐标 ----
  const snap = () => {
    const s = { vars: {}, costumes: {}, pos: {} };
    for (const t of vm.runtime.targets) {
      const nm = (t.sprite && t.sprite.name) || t.name || "?";
      for (const [vid, v] of Object.entries(t.variables || {})) {
        if (v && v.name) s.vars[vid] = v.value;
      }
      s.costumes[nm] = t.currentCostume;
      s.pos[nm] = [t.x, t.y];
    }
    return s;
  };

  let prev = snap();
  vm.greenFlag();
  // 默认在 20 帧后触发「开始游戏」广播——多数作品首页停在这，不触发就永远测不到主循环。
  // 用 --no-kick 可关掉（如只想测首页）。
  const kick = !argv.includes("--no-kick");
  const kickAt = 20;
  for (let i = 0; i < frames; i++) {
    if (kick && i === kickAt) {
      try {
        vm.runtime.broadcast({ BROADCAST_OPTION: "开始游戏" });
        vm.runtime.broadcast({ BROADCAST_OPTION: "开始" });
        // 模拟点击：真实玩家会点「开始按钮 / 再来一局」。scratch-vm 的
        // whenthisspriteclicked 帽子靠 startHats 触发，这里按名字与 opcode 双通道触发。
        vm.runtime.startHats("event_whenthisspriteclicked");
        vm.runtime.startHats("event_whenkeypressed", { KEY_OPTION: "space" });
      } catch { /* ignore */ }
    }
    vm.runtime.currentMSecs += 33;
    vm.runtime._step();
    const now = snap();
    // 变量真变化
    for (const [vid, val] of Object.entries(now.vars)) {
      if (JSON.stringify(val) !== JSON.stringify(prev.vars[vid])) {
        // 找变量名
        let name = vid;
        for (const t of vm.runtime.targets) {
          if (t.variables && t.variables[vid] && t.variables[vid].name) { name = t.variables[vid].name; break; }
        }
        bump(stats.variable_changes, name);
      }
    }
    // 造型真切换
    for (const nm of Object.keys(now.costumes)) {
      if (now.costumes[nm] !== prev.costumes[nm]) bump(stats.costume_switches, nm);
    }
    // 坐标真移动
    for (const nm of Object.keys(now.pos)) {
      const a = now.pos[nm], b = prev.pos[nm];
      if (a && b && (Math.abs(a[0] - b[0]) > 0.01 || Math.abs(a[1] - b[1]) > 0.01)) {
        bump(stats.sprite_moves, nm);
      }
    }
    stats.active_threads_peak = Math.max(stats.active_threads_peak, (vm.runtime.threads || []).length);
    prev = now;
  }
  vm.stopAll();

  const anyChange = Object.keys(stats.variable_changes).length ||
    Object.keys(stats.costume_switches).length ||
    Object.keys(stats.sound_plays).length ||
    Object.keys(stats.sprite_moves).length;
  stats.silent = !anyChange;

  const out = JSON.stringify(stats, null, 2);
  const jsonPath = arg("--json", "");
  if (jsonPath) fs.writeFileSync(jsonPath, out, "utf8");
  console.log("RUNTIME_PROBE_OK " + JSON.stringify({
    frames: stats.frames,
    changed_vars: Object.keys(stats.variable_changes).length,
    switched_costumes: Object.keys(stats.costume_switches).length,
    played_sounds: Object.keys(stats.sound_plays).length,
    moved_sprites: Object.keys(stats.sprite_moves).length,
    broadcasts: Object.keys(stats.broadcasts).length,
    errors: stats.runtime_errors,
    silent: stats.silent,
  }));
  if (jsonPath) console.log("PROBE_JSON " + jsonPath);
})();
