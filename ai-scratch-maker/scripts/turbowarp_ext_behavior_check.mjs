// TurboWarp 扩展工程结构校验：不依赖 scratch-vm（自定义扩展需浏览器 Worker），
// 直接断言 sb3 内部的 _twconfig_ / extensionURLs / 扩展积木 / 云变量 / 内嵌 JS。
// 用法: node turbowarp_ext_behavior_check.mjs <turbowarp_ext.sb3>
import fs from "node:fs";
import zlib from "node:zlib";

const sb3Path = process.argv[2];
if (!sb3Path) {
  console.error("用法: node turbowarp_ext_behavior_check.mjs <turbowarp_ext.sb3>");
  process.exit(2);
}

// 最小 ZIP 读取：sb3 由 build_sb3.py 写成，条目均为 STORED / DEFLATED。
function readZip(buf) {
  const out = {};
  let i = 0;
  while (i + 4 <= buf.length && buf.readUInt32LE(i) === 0x04034b50) {
    const method = buf.readUInt16LE(i + 8);
    const csize = buf.readUInt32LE(i + 18);
    const usize = buf.readUInt32LE(i + 22);
    const nameLen = buf.readUInt16LE(i + 26);
    const extraLen = buf.readUInt16LE(i + 28);
    const name = buf.slice(i + 30, i + 30 + nameLen).toString("utf8");
    const dataStart = i + 30 + nameLen + extraLen;
    const raw = buf.slice(dataStart, dataStart + csize);
    out[name] = method === 8 ? zlib.inflateRawSync(raw) : raw;
    i = dataStart + csize;
    if (usize && out[name].length !== usize) {
      console.error("  ✗ 解压长度不符:", name);
      process.exit(1);
    }
  }
  return out;
}

const buf = fs.readFileSync(sb3Path);
const files = readZip(buf);
const project = JSON.parse(files["project.json"].toString("utf8"));
const stage = project.targets.find((t) => t.isStage);
let pass = 0, fail = 0;
const check = (cond, label, detail) => {
  if (cond) { console.log("  ✓ " + label); pass++; }
  else { console.log("  ✗ " + label + (detail ? "  " + detail : "")); fail++; }
};

console.log("== TurboWarp 扩展工程结构校验 ==");
check(!!project.extensionURLs && !!project.extensionURLs.demoext,
  "extensionURLs 注册 demoext");

const url = project.extensionURLs?.demoext || "";
check(url.startsWith("data:text/javascript;charset=utf-8,"),
  "扩展脚本以 data URL 内嵌（自包含）", url.slice(0, 50));
check(decodeURIComponent(url.split(",").slice(1).join(",")).includes("Scratch.extensions.register"),
  "data URL 含真实扩展注册代码");
check(project.extensions?.includes("demoext"), "extensions 数组声明 demoext");

const twComment = Object.values(stage.comments || {})
  .map((c) => c.text || "").find((t) => t.endsWith("// _twconfig_")) || "";
check(!!twComment, "舞台备注含 _twconfig_ 配置注释");
if (twComment) {
  const jsonLine = twComment.split("\n").pop().replace(/\s*\/\/ _twconfig_$/, "");
  const cfg = JSON.parse(jsonLine);
  check(cfg.fps === 60, "fps=60", String(cfg.fps));
  check(cfg.turbo === true, "加速模式开启");
  check(cfg.hq === true, "高画质开启");
  check(cfg.max_clones === 9999999999, "无限克隆", String(cfg.max_clones));
  check(cfg.width === 640 && cfg.height === 360, "舞台 640x360",
    cfg.width + "x" + cfg.height);
}

const opcodes = Object.values(stage.blocks || {}).map((b) => b.opcode);
check(opcodes.includes("demoext_shout"), "自定义命令积木 demoext_shout 产出");
check(opcodes.includes("demoext_lucky"), "自定义报表积木 demoext_lucky 产出");
check(!!files["extensions/demoext.js"], "zip 内保留可读扩展源码");
check(Object.values(stage.variables || {}).some((v) => v.length > 2 && v[2] === true),
  "云变量序列化为 [name, value, true]");

console.log("--------------------------------");
console.log("断言 通过 %d / 失败 %d", pass, fail);
if (fail) process.exit(1);
console.log("TURBOWARP_EXT_LOGIC_OK");
