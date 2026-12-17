# 演示视频分镜脚本（建议时长 90–120 秒）

录屏命令：`python demo/run_demo.py`（自动顺序播放五幕）。
Windows 终端先执行 `chcp 65001` 切到 UTF-8 代码页，避免中文乱码。
终端建议：字号 16+、深色背景；浏览器展示
`cases/<案例>/report/copperproof-report.html` 的 SVG 可视化。

## 分镜

### 片头（5s）
字幕：「铜证 CopperProof —— 生产包全等价核验引擎｜Gerber 反向网表 × 原理图等价 × 旋转核验 × 爬电测量」

### 第一幕：黄金样例 PASS（15s）
- 操作：`python -m copperproof check cases/golden`
- 解说：「这是一块 NE555 演示板的全套生产文件——Gerber、钻孔、坐标、BOM。
  铜证直接从图形层反向重建物理网表：10 个网络、20 多个引脚、4 个跨层过孔，
  与原理图做图等价比对——全等价，PASS。高压隔离区挖槽后，爬电 7.1mm，达标。」
- 画面：终端输出 + 打开 HTML 报告，展示 SVG 板图。

### 第二幕：0.15mm 开路（15s）
- 操作：`python -m copperproof check cases/case1_open`
- 解说：「现在给 VCC 走线注入一处 0.15mm 发丝级断线——肉眼在 Gerber 里
  几乎看不见。铜证报告：OPEN，网络 VCC，引脚 R1.1，坐标 (17.775, 22.525)，
  间隙 0.149mm，直接定位到断点。」
- 画面：HTML 报告中红色 X 标记。

### 第三幕：SOIC 连锡短路（15s）
- 操作：`python -m copperproof check cases/case2_short`
- 解说：「再给 U1 第 6、7 脚之间注入一座 0.4mm 锡桥。报告：SHORT，
  DISCH 与 TRIG 被同一铜皮桥接，定位 (21.750, 15.000)——正是两脚中点。」

### 第四幕：一个电容转错 90°（25s，主推画面）
- 操作：`python -m copperproof check cases/case3_rotation`
- 解说：「贴片机来料角度错是批量事故的头号杀手。这枚电解电容 C2 在坐标
  文件里被写成 90°——铜证用封装 0° 基准和反向网表三方互证：按 90° 放置，
  两个焊盘完全脱铜；按 0° 全部吻合。结论：偏置 −90°，位号 C2，当场锁定。
  如果没有这一步，就是整批板炉后报废。」
- 画面：HTML 报告中橙色虚线旋转框 + ROT C2 −90° 标签。

### 第五幕：忘开槽的高压隔离区（15s）
- 操作：`python -m copperproof check cases/case4_creepage`
- 解说：「安规最容易被忽视的一环：高压隔离区忘开槽。直线间隙 2.0mm 达标，
  但爬电要求 3.0mm——无槽时爬电就是直线 2.0mm，FAIL；开槽后爬电被迫绕行
  槽端，实测 7.1mm，PASS。铜证用波前扩展算出真实爬电路径长度。」
- 画面：两次报告对比（有槽 PASS / 无槽 FAIL）。

### 收尾（10s）
- 操作：`bash ci/run_ci.sh`
- 解说：「全部能力封装为 CI 脚本：6 项端到端断言 + 5 个案例退出码回归，
  直接挂进流水线当投板门禁。退出码 0 放行，1 拦截。」
- 字幕：「铜证 CopperProof · 让每一包生产数据在投板前先过一遍真值核验」
