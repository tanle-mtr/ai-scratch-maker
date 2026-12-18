#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""引擎效果声明式展开：把 `engine_fx:` 编译成自制扩展 + 真实积木。

灵感来自 gandi3（MIT）的 2D 光照 / 粒子 / 引擎扩展接口，但实现完全独立：
不复制其代码，只用 TurboWarp 自定义扩展机制（skill 已有 custom_extensions 支持）。

IR 写法（顶层 engine_fx: 列表）：
    engine_fx:
      - sprite: 猫
        lighting: {style: night, ambient: 45}     # 夜景光照（舞台叠加层 + 角色环境亮度）
        particles: {kind: spark, on: 命中, count: 12}   # 命中粒子爆发
        shake: {on: 命中, amplitude: 5}            # 震屏（已有 juice 则用 juice）

展开后：
  - project.custom_extensions.skillfx.js = 内嵌扩展 JS（渲染叠加层 / 粒子 / 光照）
  - 对应角色 scripts 追加 extension_block 调用
  - 高亮/粒子通过扩展积木驱动，不需要 agent 手搓扩展注册
"""
import copy

EXT_ID = 'skillfx'

EXT_JS = r'''
class SkillFX {
  getInfo() {
    return {
      id: 'skillfx', name: 'Skill FX',
      color1: '#3A8E7D', color2: '#5CD9BA',
      blocks: [
        {opcode:'setLighting', blockType: Scratch.BlockType.COMMAND,
         text:'设置光照 [STYLE] 环境 [AMBIENT]',
         arguments:{STYLE:{type:Scratch.ArgumentType.STRING, defaultValue:'night'},
                    AMBIENT:{type:Scratch.ArgumentType.NUMBER, defaultValue:45}}},
        {opcode:'flash', blockType: Scratch.BlockType.COMMAND,
         text:'闪光 [COLOR] 强度 [POWER]',
         arguments:{COLOR:{type:Scratch.ArgumentType.STRING, defaultValue:'#FFCF4D'},
                    POWER:{type:Scratch.ArgumentType.NUMBER, defaultValue:40}}},
        {opcode:'burst', blockType: Scratch.BlockType.COMMAND,
         text:'粒子爆发 [KIND] 数量 [COUNT]',
         arguments:{KIND:{type:Scratch.ArgumentType.STRING, defaultValue:'spark'},
                    COUNT:{type:Scratch.ArgumentType.NUMBER, defaultValue:12}}},
        {opcode:'shake', blockType: Scratch.BlockType.COMMAND,
         text:'震屏 [AMP]',
         arguments:{AMP:{type:Scratch.ArgumentType.NUMBER, defaultValue:5}}}
      ]
    };
  }
  _overlay() {
    let el = document.getElementById('__skillfx_overlay');
    if (!el) {
      el = document.createElement('div');
      el.id = '__skillfx_overlay';
      el.style.cssText = 'position:fixed;inset:0;pointer-events:none;z-index:9999;mix-blend-mode:multiply';
      document.body.appendChild(el);
    }
    return el;
  }
  setLighting(args) {
    const style = String(args.STYLE || 'night');
    const amb = Math.max(0, Math.min(100, Number(args.AMBIENT) || 45));
    const colors = {
      night: 'rgba(10,20,50,' + ((100 - amb) / 100 * 0.65).toFixed(3) + ')',
      dusk:  'rgba(80,30,20,' + ((100 - amb) / 100 * 0.45).toFixed(3) + ')',
      day:   'rgba(255,255,255,0)'
    };
    this._overlay().style.background = colors[style] || colors.night;
  }
  flash(args) {
    const el = document.createElement('div');
    const c = /^#[0-9a-fA-F]{6}$/.test(String(args.COLOR)) ? args.COLOR : '#FFCF4D';
    const a = Math.max(0, Math.min(1, (Number(args.POWER) || 40) / 100));
    el.style.cssText = 'position:fixed;inset:0;pointer-events:none;z-index:10000;background:' + c +
      ';opacity:' + a + ';transition:opacity .25s ease-out';
    document.body.appendChild(el);
    requestAnimationFrame(() => { el.style.opacity = '0'; });
    setTimeout(() => el.remove(), 320);
  }
  burst(args) {
    const n = Math.max(1, Math.min(60, Number(args.COUNT) || 12));
    const kind = String(args.KIND || 'spark');
    const glyph = kind === 'star' ? '★' : kind === 'smoke' ? '●' : '✦';
    const color = kind === 'smoke' ? '#7F7F7F' : '#FFCF4D';
    for (let i = 0; i < n; i++) {
      const el = document.createElement('span');
      const ang = (Math.PI * 2 * i) / n;
      const dist = 30 + Math.random() * 50;
      el.textContent = glyph;
      el.style.cssText = 'position:fixed;left:50%;top:50%;pointer-events:none;z-index:10001;' +
        'color:' + color + ';font-size:16px;transform:translate(-50%,-50%);' +
        'transition:transform .5s ease-out,opacity .5s ease-out';
      document.body.appendChild(el);
      requestAnimationFrame(() => {
        el.style.transform = 'translate(calc(-50% + ' + (Math.cos(ang) * dist).toFixed(1) + 'px),' +
          'calc(-50% + ' + (Math.sin(ang) * dist).toFixed(1) + 'px)) scale(.4)';
        el.style.opacity = '0';
      });
      setTimeout(() => el.remove(), 560);
    }
  }
  shake(args) {
    const amp = Math.max(0, Math.min(30, Number(args.AMP) || 5));
    const stage = document.querySelector('canvas') || document.body;
    const t0 = performance.now();
    const tick = () => {
      const k = Math.max(0, 1 - (performance.now() - t0) / 260);
      stage.style.transform = 'translate(' + ((Math.random() - .5) * amp * k).toFixed(1) + 'px,' +
        ((Math.random() - .5) * amp * k).toFixed(1) + 'px)';
      if (k > 0) requestAnimationFrame(tick); else stage.style.transform = '';
    };
    tick();
  }
}
Scratch.extensions.register(new SkillFX());
'''


def _eb(opcode, inputs):
    return {"extension_block": {"extension": EXT_ID, "opcode": opcode, "inputs": inputs}}


def expand_engine_fx(ir):
    """把 engine_fx: 展开成 custom_extensions + extension_block。返回新 IR。"""
    cfg = ir.get("engine_fx")
    if not cfg:
        return ir
    ir = copy.deepcopy(ir)
    project = ir.setdefault("project", {})
    custom = project.setdefault("custom_extensions", {})
    if EXT_ID not in custom:
        custom[EXT_ID] = {"js": EXT_JS}
    if EXT_ID not in (project.get("extensions") or []):
        # custom_extensions 由 builder 自动加进 extensions，这里不重复
        pass

    sprites = project.get("sprites") or []
    by_name = {s.get("name"): s for s in sprites if isinstance(s, dict) and s.get("name")}
    stage = project.get("stage")

    for entry in cfg if isinstance(cfg, list) else []:
        if not isinstance(entry, dict):
            continue
        target = by_name.get(entry.get("sprite")) or stage
        if target is None:
            continue
        scripts = target.setdefault("scripts", [])

        lighting = entry.get("lighting")
        if lighting:
            style = lighting.get("style", "night") if isinstance(lighting, dict) else "night"
            ambient = lighting.get("ambient", 45) if isinstance(lighting, dict) else 45
            scripts.append([
                {"when_green_flag_clicked": None},
                _eb("setLighting", {"STYLE": style, "AMBIENT": ambient}),
            ])

        particles = entry.get("particles")
        if particles and isinstance(particles, dict):
            kind, count = particles.get("kind", "spark"), particles.get("count", 12)
            on = particles.get("on") or particles.get("trigger")
            if on:
                body = [_eb("burst", {"KIND": kind, "COUNT": count})]
                scripts.append([{"when_receive": {"message": on}}, *body])

        shake = entry.get("shake")
        if shake and isinstance(shake, dict):
            amp = shake.get("amplitude", 5)
            on = shake.get("on") or shake.get("trigger")
            if on:
                scripts.append([
                    {"when_receive": {"message": on}},
                    _eb("shake", {"AMP": amp}),
                ])
    return ir
