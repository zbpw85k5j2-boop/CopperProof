# 铜证 · CopperProof

**制造几何反向提取与生产包全等价核验引擎**
嘉立创 EDA 生态赛道 · 赛题 7 · 参赛作品

> 直接解析发给板厂和贴片厂的底层 Gerber、钻孔、钢网槽孔、贴片坐标与 BOM
> 文件，从图形层反向重建真实物理连接网表，交叉核验与原工程原理图是否
> 100% 等价、贴片旋转角是否偏置、高压隔离区挖槽后的安规爬电距离，
> 在投板前拦截废板事故。

## 为什么值得做（评审视角）

| 痛点 | 现状 | 铜证的做法 |
|---|---|---|
| 原理图改对了，Gerber 没重出 / 出错了 | 靠肉眼比对图层 | 从 Gerber+钻孔**反向重建物理网表**，与原理图做**图等价比对**，布尔结论 PASS/FAIL |
| 贴片机来料角度错（0402 电容转 90°） | 炉后 AOI 才发现，整批报废 | 坐标文件 × 封装库 × 反向网表**三方互证**，定位偏置角度与位号 |
| 高压隔离区开了槽，安规距离够不够 | 拿尺子量直线距离 | **波前扩展算法**测绕槽爬电路径长度，对照 IEC 类间距表自动判定 |

判据全是确定性几何/图论计算——**不依赖大模型猜测**，结果可复现、可进 CI。

## 功能总览

1. **核心：Gerber+钻孔 → 连通性网表重建 → 图等价比对 → 差异报告**
   - 自研 RS-274X 解析器（C/R/O 光阑、G36/G37 区域、G02/G03 圆弧折线化、LPD/LPC 极性）
   - Excellon 钻孔解析（公/英制、多刀径），金属化孔跨层并岛
   - KLayout 几何引擎做铜皮合并与连通岛枚举，贴片焊盘锚点挂接
   - 划分等价判定：开路（同一原理图网络被打散）/ 短路（多个原理图网络被桥接），
     **开路给出间隙中点坐标与间隙宽度，短路给出桥接点坐标**
2. **亮点一：贴片旋转角核验**
   - 坐标文件 × 封装库 0° 基准 × 反向网表三方互证
   - 候选角度 {0°,90°,180°,270°} 逐角打分：脱铜焊盘数 + 网络不符数
   - 检测 90° 偏置（焊盘脱铜）与 180° 极性反转（网络反接），对称器件明确报告"不可判定"而不瞎猜
3. **亮点二：挖槽爬电距离测量**
   - 电气间隙：sized 膨胀二分求最小直线距离
   - 爬电距离：形态学**波前扩展**，挖槽为障碍，首触目标网络时的累计膨胀量即路径长度
   - 分别对照间隙/爬电两个阈值判定，挖槽完全隔离时记为 ∞
4. **收尾工程化**
   - CLI：`copperproof check <生产包目录>`，退出码 0/1/2 可直接进 CI 门禁
   - 单文件 HTML 报告：内嵌 SVG 可视化（顶层不透明/底层半透明，问题点红标橙框）
   - JSON 报告供机器消费；`copperproof demo` 一键生成黄金样例 + 注入错误案例
   - `ci/run_ci.sh` / `ci/run_ci.ps1`：6 项端到端断言 + 全案例退出码回归

## 快速开始

```bash
pip install -r requirements.txt   # 仅 klayout 一个依赖

# 生成演示案例（黄金样例 + 4 个注入错误案例）
python -m copperproof demo --out cases

# 核验黄金样例 → PASS
python -m copperproof check cases/golden

# 核验注入案例 → 各自 FAIL 并定位
python -m copperproof check cases/case1_open       # VCC 开路 0.149mm @(17.775,22.525)
python -m copperproof check cases/case2_short      # DISCH/TRIG 连锡 @(21.750,15.000)
python -m copperproof check cases/case3_rotation   # C2 电容转错 -90°
python -m copperproof check cases/case4_creepage   # 忘开槽：爬电 2.0<3.0mm

# 完整 CI（测试 + 回归断言）
bash ci/run_ci.sh        # 或 PowerShell: ci/run_ci.ps1
```

浏览器打开 `cases/<案例>/report/copperproof-report.html` 查看可视化报告。

## 生产包目录结构（输入）

```
<生产包>/
├── copperproof.json        # 清单：各文件相对路径
├── gerber/
│   ├── *-F_Cu.gtl        # 顶层铜（RS-274X）
│   ├── *-B_Cu.gbl        # 底层铜
│   └── *-Slot.gm1        # 可选：挖槽/铣槽层
├── drill/*-PTH.drl       # Excellon 金属化孔
├── asm/
│   ├── *-PNP.csv         # 贴片坐标（列名兼容嘉立创导出）
│   └── *-BOM.csv
└── design/
    ├── netlist.json      # 原理图网表（或 .eprj3 工程容器）
    └── footprints.json   # 封装库（0° 基准焊盘定义）
```

`.eprj3` 适配器：按 zip 容器扫描内部 JSON、启发式定位 nets 映射；
识别失败时明确报错并建议导出 JSON 互通网表，**绝不静默猜错格式**。

## 输出

- `report/copperproof-report.json`：判定 verdict（等价/旋转/爬电）、统计、
  问题列表（类型/网络/引脚/坐标/间隙）、爬电测量值、告警
- `report/copperproof-report.html`：人读报告 + SVG 板图叠加
- 退出码：`0` 全等价 PASS；`1` 检出致命差异 FAIL；`2` 输入错误

## 架构

```
copperproof/
├── parsers/    gerber.py(RS-274X) drill.py(Excellon) pnp.py(坐标/BOM)
│               schematic.py(.eprj3/JSON 网表) footprint.py(封装库)
├── core/       geometry.py(凸包扫掠/膨胀二分/波前) netlist.py(连通性重建)
│               compare.py(图等价+定位) rotation.py(旋转互证) creepage.py(爬电)
├── fixtures/   golden.py(自研 Gerber 写出器 + BLINKY-555 演示板 + 错误注入)
├── report.py   JSON + 内嵌 SVG 的单文件 HTML
└── cli.py      copperproof check / copperproof demo
```

**自验证闭环**：夹具生成器与核验引擎共用同一套几何原语，黄金样例本身
也由本引擎验证——工具验证夹具，夹具验证工具。

## 已知边界（诚实声明）

- RS-274X 支持主流子集；`%AM` 宏光阑退化为外接圆并告警，SR/AB 按单次曝光告警
- 圆弧按 3° 弦差折线化（误差 <0.4nm 量级，远小于 0.1µm 网格）
- 爬电为表面测地近似：形态学波前步长默认 0.05mm，多层分别测量取各层判定
- 钻孔默认全部金属化；NPTH 可单独给文件并在清单中排除
- 底层器件镜像约定：坐标文件旋转角按贴片机惯例逆时针处理

## 演示视频

`python demo/run_demo.py` 顺序播放五幕故事线（黄金 PASS → 开路 → 短路 →
旋转 → 爬电），分镜与解说词见 `docs/demo_script.md`。
