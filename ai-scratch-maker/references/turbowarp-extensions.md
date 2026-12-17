# 第四十二册 · TurboWarp 扩展与项目配置（§530–§540）

> 本册讲的能力来自对社区工具 **scforge**（beta 0.1.0，作者署名「幻方者」）的**技术分析**。
> 本 skill 的所有实现均为**自有代码**，未复制其源码；scforge 原包未随本 skill 分发。
> 参考的是 TurboWarp 公开的工程格式规范（`_twconfig_`、`extensionURLs`、云变量标记）。

---

## §530 什么时候需要 TurboWarp 专属能力

Scratch 3 官网编辑器**不支持**以下三件事，但 TurboWarp 支持：

| 需求 | 官网 Scratch | TurboWarp |
|---|---|---|
| 60 帧 / 加速模式 / 高画质渲染 | ❌ 固定 30 帧 | ✅ 工程内配置 |
| 无限克隆 / 关闭角色边界限制 | ❌ 300 上限 | ✅ 工程内配置 |
| 自定义舞台尺寸（如 640×360） | ❌ 固定 480×360 | ✅ 工程内配置 |
| 自定义积木扩展（JS 编写） | ❌ | ✅ 支持 URL / data URL 内嵌 |
| 云变量 | ✅（需登录） | ✅（服务器地址另配） |

**判定**：用户提到"60帧""加速""无限克隆""自定义扩展""宽屏"等关键词时，走本册。

---

## §531 IR 顶层字段总览

在 `project:` 下新增两个可选字段（不写则完全兼容旧作品）：

```yaml
project:
  name: 作品名
  turbowarp: {...}          # §532–§535
  custom_extensions: {...}  # §536–§539
  stage: {...}
  sprites: [...]
```

两者都由 `scripts/ir_schema.py` **先校验再构建**：非法配置直接报错，不会生成坏 sb3。

---

## §532 TurboWarp 项目配置（`project.turbowarp`）

```yaml
project:
  turbowarp:
    fps: 60              # 0..250；0=跟随屏幕刷新率；别名 framerate
    turbo: true          # 加速模式
    interpolation: true  # 帧插值
    hq: true             # 高画质渲染
    width: 640           # 自定义舞台宽（>=1）
    height: 360          # 自定义舞台高（>=1）
    max_clones: 9999999999  # 克隆上限，>=0
    fencing: false       # 关闭角色边界限制
    misc_limits: false   # 关闭杂项限制
```

**校验规则（违反即报错，带中文说明）**：
- `fps` 必须是 0..250 数字（bool 不算数字）
- `turbo/interpolation/hq/fencing/misc_limits` 必须是 `true/false`
- `width/height` 必须 >= 1 的整数；`max_clones` 必须 >= 0 整数
- 未知键直接拒绝（拼写错误不留静默失效）

快捷写法：`fps` 的别名是 `framerate`，两者取其一即可。

---

## §533 实现原理：`_twconfig_` 注释

TurboWarp 把项目设置存在**舞台备注**里的一条特殊注释中，格式是：

```
Configuration for https://turbowarp.org/
You can move, resize, and minimize this comment, but don't edit it by hand. ...
{"fps":60,"turbo":true,...} // _twconfig_
```

构建器在 `Builder.build()` 里把 `project.turbowarp` 规范化后写进舞台 `comments`
（`blockId: null` 的悬空注释，不影响脚本）。**只有配置了才写**，旧作品产物零变化。

⚠️ 注释文本末尾必须是 ` // _twconfig_`，TurboWarp 靠这个后缀识别；手写 JSON 时别漏。

---

## §534 改舞台尺寸必须同时换背景

480×360 的背景放到 640×360 舞台会露出空白边。配套做法：

```yaml
project:
  turbowarp: {width: 640, height: 360}
  stage:
    backdrops:
    - name: 宽屏背景
      asset: assets/wide_bg.svg     # 用生图工具出 640×360 的图
```

素材生成见 `references/asset-guide.md`，并用 `scripts/image_to_asset.py` 落成文件（§540）。

---

## §535 平台边界

- 带 `turbowarp` 配置的工程**仍能被 Scratch 3 打开**（设置被忽略而已），但只有在 TurboWarp 里才生效。
- 四层校验的 L4 运行时校验对**含自定义扩展**的工程自动 SKIP（无头 VM 无 `Worker`，详见 §539）。
- 质量门禁/评分卡与本配置无关，照常跑。

---

## §536 自定义扩展（`project.custom_extensions`）

两种来源，二选一：

```yaml
# A. 内嵌 JS（推荐：工程自包含，不需要 HTTP 服务）
project:
  custom_extensions:
    myext:
      js: |
        class MyExt {
          getInfo() { return {id:'myext', name:'My Ext', blocks:[
            {opcode:'shout', blockType:Scratch.BlockType.COMMAND, text:'喊出 [MESSAGE]'}
          ]}; }
          shout(args) { console.log(args.MESSAGE); }
        }
        Scratch.extensions.register(new MyExt());

# B. 远程 URL（工程依赖外部脚本，离线打不开）
project:
  custom_extensions:
    myext:
      url: https://example.com/myext.js
```

**校验规则**：
- 扩展 ID 只能是**字母和数字**（TurboWarp 限制；`my-ext` / `my_ext` 都报错）
- `url` 与 `js` **必须且只能提供一个**（两个都写 / 都不写都报错）
- `url` 必须 `http://` 或 `https://` 开头
- `js` 源码不能为空

---

## §537 扩展积木的写法（`extension_block` 伪积木）

自定义扩展的积木不在官方 `blocks-spec.json` 里。本 skill 用**统一伪积木名**
`extension_block` 承载，真实 opcode 由构建器拼成 `<扩展ID>_<opcode>`：

```yaml
scripts:
- - when_green_flag_clicked:
  # 命令积木
  - extension_block:
      extension: myext
      opcode: shout
      inputs: {MESSAGE: 你好世界}
  # 报表积木（作为另一个积木的输入）
  - set_variable:
      var: 幸运数字
      value:
        extension_block: {extension: myext, opcode: lucky, kind: reporter}
```

参数说明：
- `extension`：必须与 `custom_extensions` 里的 ID 完全一致，否则构建器报错
- `opcode`：对应扩展 JS 里 `getInfo().blocks[].opcode`
- `inputs`：输入名 → 值，名字必须与扩展 JS 的参数名一致（大写约定）
- `fields`：下拉菜单字段名 → 值（可选）
- `kind`：`statement`（默认）/ `reporter` / `boolean`

**为什么不直接放行任意未知积木名**：那会给拼写错误开后门（写错积木名不报错、
产物静默失效）。只认一个固定伪积木名，才能既支持扩展又保住校验网。

---

## §538 产物内部长什么样

构建成功后，sb3 里会多出：

| 位置 | 内容 |
|---|---|
| `project.json` → `extensions` | 含 `myext` |
| `project.json` → `extensionURLs` | `myext` → `data:text/javascript;charset=utf-8,<URL编码JS>` |
| `project.json` → targets[0].blocks | opcode 为 `myext_shout` / `myext_lucky` |
| zip 条目 `extensions/myext.js` | 可读的 JS 源码副本（方便查看/修改） |

内嵌 JS 用 `urllib.parse.quote` 编码成 data URL，TurboWarp 官方打包器也是这个做法。

---

## §539 运行时校验为什么 SKIP

`scripts/validate_runtime.mjs` 与 `scripts/boot_smoke_check.mjs` 通过共享的
`hasCustomExtensions()`（`scripts/scratch_vm_path.mjs`）判定，检测到 `extensionURLs`
非空时会输出：

```
SKIP_RUNTIME 自定义扩展需 TurboWarp 浏览器加载（无头 VM 无 Worker）：myext
```

`verify_project.sh` 阶段 1 的 L4 统计把 `SKIP_RUNTIME` **计入通过**（与"无 VM 时跳过"
同语义）；阶段 4 启动冒烟显示 `SKIP=1`。**两处共用同一个判定函数**，避免清单漂移。

**这是环境限制不是产物错误**：scratch-vm 用 `Worker` 加载 data URL 扩展脚本，
Node 无头环境没有 `Worker`。此时由三层兜底：
1. L1 结构校验（含 `extension_block` 参数校验）
2. L2 官方 JSON Schema
3. L3 scratch-parser
4. `scripts/turbowarp_ext_behavior_check.mjs` 的 14 条结构断言

**不要为了"全绿"去掉这个 SKIP**——那会让真正加载失败的工程混过去。

---

## §540 多来源图片工具（`scripts/image_to_asset.py`）

AI 手里常只有 SVG 字符串 / base64 / 网络图，而 IR 的 `asset:` 只认本地文件。
这个工具把各种来源统一落成合规素材：

```bash
# SVG 字符串
python scripts/image_to_asset.py --name hero \
  --source '<svg xmlns="http://www.w3.org/2000/svg" width="48" height="48"><circle cx="24" cy="24" r="20" fill="#4C97FF"/></svg>' \
  --out examples/assets/hero.svg

# data URL / 裸 base64 / 网络 URL / 本地路径同理
python scripts/image_to_asset.py --name cover --source https://example.com/cover.png --out examples/assets/cover.png
```

输出会提示 IR 里该怎么引用：

```yaml
- name: 英雄
  asset: examples/assets/hero.svg
```

**铁律17 硬闸**：SVG 里出现 `<text>` / `<filter>` / `<mask>` / `<clipPath>` /
`<pattern>` / `<image>` 会被拒绝（Scratch 3 不支持，渲染成方块）。确需绕过用
`--allow-raw`，但不推荐。这与 `scripts/check_ui_assets.py` / `enhance_svg.py --strip-text` 同口径。

---

## §541 验收清单（本册新增能力）

| 检查项 | 命令 | 通过标志 |
|---|---|---|
| IR 校验（非法配置拦截） | `build_sb3.py --ir examples/turbowarp_ext.yaml ...` | `OK 生成 ... extensions=['demoext']` |
| 四层校验（L4 正确 SKIP） | `validate_sb3.py --sb3 examples/output/turbowarp_ext.sb3` | `全部校验通过 ✅` |
| 结构断言 | `node scripts/turbowarp_ext_behavior_check.mjs ...` | `TURBOWARP_EXT_LOGIC_OK`（14/14） |
| 全量回归 | `bash scripts/regress_behavior.sh` | `ALL_BEHAVIOR_OK` |

配套文件：
- `examples/turbowarp_ext.yaml` —— 示例 IR
- `scripts/turbowarp_ext_behavior_check.mjs` —— 结构断言
- `scripts/image_to_asset.py` —— 多来源图片工具

---

## §542 来源与许可边界（重要）

- 技术分析对象：**scforge beta 0.1.0**，包内署名"by幻方者"，`给AI的开发文档.md` 里
  出现过作者本机路径 `D:\幻方者\编程\Scratch\sc代码\`。
- 本 skill **只参考其公开格式规范与能力设计**，所有代码为 ai-scratch-maker 自有实现，
  **未复制其源码**，原 zip 未随本 skill 分发、未进入任何 Release 包。
- 若日后要正式引用其代码片段，必须先取得作者授权并在 `THIRD-PARTY-NOTICES.md` 登记。
- 参考式学习的边界：**学思路可以，搬代码要授权**。这是本项目开源合规的红线。
