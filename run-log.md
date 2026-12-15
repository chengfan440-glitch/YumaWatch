# YumaWatch Phase 2 build run-log

Shell-append only after first creation.

## 2026-12-09 ~12:40 — builder dispatched; docs read
- Read phase2-design.md, plan.md, research-competitors.md, research-data-sources.md,
  sampler/README.md, PRE-START-READING.md.
- Created work dir yuma-watch/ with layout detectors/, frontend/, docs/.

## 2026-12-09 ~13:00 — data exploration (read-only on snapshots.sqlite3)
- DB at exploration: 674 snapshots, 224 probes, 36 netuids; core Top-20 subnets
  25-32 tempos each; topn table has 1 distinct timestamp.
- trust/rank are 0.0 for ALL 8,675 neurons in latest snapshots (SDK 11.x view) ->
  D3 re-based on consensus/incentive/last_update.
- Cosine similarity non-discriminative (max-sim p50 1.000 even for rich vectors,
  tail cosine p50 0.999; 16% of rich pairs exact duplicates) -> D4 exact-duplicate
  design, "suspected" wording.
- D5: median-of-neurons tao/alpha ratio is 0.0 for most subnets; aggregate ratio
  stable (CV 0.3-1.4%) -> option (a) aggregate proxy.
- D1: subnet-total per-block emission perfectly flat (max rel change 0.0000) ->
  re-based on per-neuron moves + owner share.
- D2: miner_share is 0 for 622/674 snapshots WITH active filter (emission>0 neurons
  routinely active=False) -> no active filter; burn_share ~1.0 structurally ->
  absolute >50% trigger dropped; min_burn is the clean signal (SN57 0.99).
- D6: raw relative coldkey deltas dominated by dust (top rel 2.3e9 from ~1 RAO base)
  -> floors prev>10 TAO, |d|>1 TAO.
- Wrote detectors/baselines.py, features.py, detectors.py, engine.py, backtest.py.

## 2026-12-09 ~13:30 — first engine run (674 snapshots, 6.5s)
- 954 incidents: D1 42, D2 32, D3 67, D4 132, D5 0, D6 681. Problems found:
  (a) D6 681 — z-rule fires constantly (z p50 6.8, max 6885).
  (b) D4 132 all lagged_exact_duplicate, 0 exact_duplicate_weights, 0 bonds_mutual.
  (c) D5 0 — as predicted from measurements.
  (d) D3 stale_validators 51 — persistent states spamming per-tempo rows.
- Fixed engine.py --db default (was ../data, now ../../data/snapshots.sqlite3).

## 2026-12-09 ~13:50 — D4 diagnosis
- Diagnostic on SN8/SN50: exact-duplicate pairs ARE present at nearly every tempo
  (e.g. SN8 (27,114), (145,168) persist across 32 tempos) but runs keyed by
  (pair, vector) broke at length 1-2 whenever the shared vector changed -> BUG.
  Fix: runs keyed by pair only.
- Lagged pairs fire on staggered updates of honest validators sharing a formula ->
  added "both sides moved" requirement (copier changed to source's old vector,
  source moved on).

## 2026-12-09 ~14:00 — recalibration round
- D4: pair-based runs + both-moved lagged filter; mutual-bond gate for incidents,
  rest to watchlist (design fallback).
- D6: z-rule materiality floors |rel|>0.25 AND |delta|>100 TAO.
- Engine: dedup_episodes post-pass for level signals (D2 miner_share_collapse,
  D3 mean_consensus_drop, D3 stale_validators); fixed LEVEL_SIGNALS 2-tuple bug
  (first version compared a 3-tuple against 2-tuples, merged nothing).
- Second run: 118 incidents (D1 42, D2 22, D3 15, D4 20, D5 0, D6 19),
  167 watchlist entries, 11 episodes merged. 5 of 6 detectors produce alerts.

## 2026-12-09 ~14:10 — frontend + docs
- Wrote frontend/style.css, index.html, incidents.html, subnet.html, backtest.html;
  ran detectors/backtest.py -> frontend/data/backtest.json (5 cases, scaffold status).
- Wrote docs/ARCHITECTURE.md, docs/DETECTORS.md, README.md.
- Acceptance test: see below.

## 2026-12-09 ~14:15 — acceptance test (all passed)
- Engine one-command run: `python3 detectors/engine.py` from yuma-watch/,
  ~6.5s, 674 snapshots -> 118 incidents + 167 watchlist entries.
- Determinism: two runs on a frozen DB copy differ ONLY in generated_at
  (incidents/watchlist/rates/seed identical). First "False" was the live DB
  still being sampled between runs, not engine non-determinism.
- Field completeness: all 118 incidents carry every required field
  (id, detector, sub_signal, subnet, subnet_name, tempo_index, block,
  sampled_at, severity, title, deviation, reason, fp_rate, fp_basis,
  evidence); all 167 watchlist entries carry evidence.
- Detectors with alerts: D1, D2, D3, D4, D6 = 5 of 6 (acceptance bar met).
  D5 = 0, honest quiet window (see docs/DETECTORS.md).
- Frontend: all 4 pages + style.css + data files return 200 on a local
  static server (python3 -m http.server); inline JS passes node --check;
  no external URLs. Runtime harness (node, stub DOM + real data files):
  index renders 15 latest rows + 36 subnet rows; incidents renders
  118 rows + 167 watchlist rows; subnet.html (SN8) renders 4 charts +
  260 heatmap cells + 4 incident rows; backtest renders 5 cases +
  5 state checks + 6 FP rows. Zero JS errors.
- Sampler daemon untouched (PID 2593 alive); DB read-only throughout.
- Cleaned __pycache__; added .gitignore. Test HTTP server stopped.
- BUILD COMPLETE. Phase 3 (backtest scoring/docs/pitch) and demo video
  NOT started, per brief.

## 2026-12-15 00:05–00:45 CST — Phase 2 刷新（冻结全量 3,065 快照）
- 开工前必读：lessons/INDEX.md（104 条）+ 12-14 每日复盘 §7“为什么没拿奖”；设计依据 phase2-design.md、plan.md、两份调研、sampler/README.md 均已重读。
- 冻结库验收（只读）：integrity ok，快照 3,065 / 探针 982，40 个子网，区块 9,671,085–9,721,450，末次采样 2026-12-14T15:21:53Z；采样器无残留进程，看门狗 hook 保持禁用，未重启采样器。
- 引擎一键重跑（python3 detectors/engine.py，冻结原库）：3,065 快照、40 子网（35 有基线，5 个 warming up：60/63/70/71/85）、窗口 1.00 周，耗时 ~22–107 秒（首次冷缓存慢），0 报错。624 告警 + 513 watchlist：D1 190 / D2 82 / D3 87 / D4 76 / D5 4 / D6 185。backtest.py 重跑：5 案例、5 状态检查、6 检测器 FP 表，状态仍为 scaffold（detected 全 null，Phase 3 才评分）。
- 确定性检查（冻结库副本 /tmp/yuma-frozen-copy.sqlite3，integrity ok）：跑两次，除 generated_at 外 incidents.json 与 seed/ 与原库跑的结果完全一致。/tmp 副本与旧版备份在随后一次服务重启中被清空（教训 10 再现），交付物在 workspace 下无损。
- D5 首次触发（4 条，全部 price_ema_fall，终 tempo 评估）：SN57 Roa -46.7%（EMA 排名 35/35，水平最高）、SN26 Pocket -24.3%、SN16 bitads -27.4%、SN47 Optia -20.2%；无 bottom_rank（无一子网处 EMA 水平后 3 名）、无 immunity_countdown（全部免疫早过期）；窗口内确有新子网注册（5 个 warming up）。
- D6 率上升 3.59 -> 5.29 / 子网周：计数 19 -> 185（9.7x），分母（子网 x 周）增长 6.6x；机制是 z 分支需 >=10 条 trailing deltas，2 天窗口时大多未激活、7 天窗口激活。阈值未重调，记为 Phase 3 校准问题。5% 绝对规则首发 2 条 critical：SN4 2026-12-13 09:20 UTC 同 tempo 两冷 key 间 ~293k TAO 转移（-293,270 / +293,440）。D6 中位 |delta| 201 TAO、中位 |rel| 100%，7 天分布均匀（18–31/天）。
- D4 基准率重算：全窗口 rich 对精确重复率 23.0%（7,582/32,975），12-09 为 16%；引擎 watchlist_note 与 incidents.html 的 ~16% 已更正为 23.0%（附窗口标注），引擎重跑后计数不变。
- D2 实测：SN47 min_burn 0.10 -> 0.25（2026-12-14），min_burn_change 首发；persistent_high_burn 5 个子网（SN57/52/26/16/40）。
- D1：halt 0 条；miner_emission_moves 164 条（SN44 占 67）；D3 最长 stale episode 140 tempo（已合并为 1 条）。
- 前端 bug 修了 2 个：(a) backtest.html 状态检查列读不存在的 s.passed，5 条检查一直显示 FAIL，改为显示 result 文本（"confirmed in-window"）；(b) index.html 的 D5 说明是写死文字“D5 0 告警”，已改为按 incidents.json 动态生成。修法：只改前端文字/渲染逻辑，未动检测器阈值。
- 验收（全部通过）：引擎一键跑通；6/6 类检测器产出告警（验收线 5/6）；624 条告警与 513 条 watchlist 全部含必填字段；前端 4 页本地静态服务器全 200、无外部 URL、inline JS 全部 node --check 通过、stub-DOM harness 零报错（index 15 最新行 + 40 子网行 + 6 检测器行；incidents 624 行 + 513 watchlist 行；subnet SN50 4 图 + 热力图 + 141 行；backtest 5 案例 + 5 状态检查 + 6 FP 行）；确定性检查通过（见上）。
- 文档更新：README.md（计数、状态、D4 基准率）、docs/DETECTORS.md（各节计数、分信号表、D5/D6 分析、诚实局限）、lessons-used.md（追加刷新取用清单 + 12-14 复盘取用）；state.json 未动（刷新不涉及提交状态）。
- 采样器与数据库：全程只读，未写库、未重启采样器、未重启用 hook；SQLite 原库未 commit 到任何地方。

## 2026-12-15 00:20 CST — 本间独立核验 Phase 2 刷新（builder 报回 00:18）
- 引擎独立重跑（冻结原库只读，--out 临时目录，事后已删）：624 告警（D1 190 / D2 82 / D3 87 / D4 76 / D5 4 / D6 185）+ 513 watchlist，与交付的 incidents.json 除 generated_at 外完全一致；种子 41 文件亦一致。
- 数据核对：624 告警 0 缺字段；D4 标题全含 Suspected；watchlist 513 全是 D4、0 缺字段；backtest 5 案例；种子 index 40 子网。
- 两处 bug 修复核实：backtest.html 已改 result 优先显示（残留的 s.passed 只是无 result 时的回退表达式）；index.html 无写死 D5-0 文本；23.0% 基准率已进 engine.py / incidents.html / DETECTORS.md / README.md。
- 前端实测：本地静态服务器 8 个 URL 全 200（4 页 + style.css + incidents.json + backtest.json + seed/index.json）。
- 约束核实：冻结库 3065/982、integrity ok；无 sampler 进程；无 SubnetScope / Subnet Sentinel 引用；未碰 rogue-ai/。
- 三联已做：judge-score.json 重评 69 → 75/100（目标 84；prize_line/gap 仍 null，verdict 按合同仍为 no-go，系评估口径问题，非失败信号）；lessons-used.md 已由 builder 追加；state.json 已记 phase2_refresh_dec15。

## 2026-12-15 13:48 CST — IN-410 sim-judge 重评（主会话令）
- 主会话 IN-410：12-09 版 69/100 已不能反映现状（告警 118→624），在刷新数据上重跑 sim-judge；12-09 版留作历史，不覆盖历史。
- 历史修复：00:20 的 interim 更新曾原地覆盖了 12-09 版；已从 2026-12-14 每日备份（backup/daily/2026-12-14/hackquest/yuma-watch/judge-score.json）按字节恢复到 judge-score-2026-12-09.json（md5 一致：fb5271c84981c0cd1af7547c6b25b51b）。
- 本次重跑（评估器 b，确定性离线指标；run_deterministic.py 无 YumaWatch 路径，故按 12-09 同款人工评估）：引擎在冻结库上新鲜重跑，624 告警逐检测器一致、除 generated_at 外与交付件完全相同，watchlist 相同，种子 41 文件；前端 6 个 URL 全 200；冻结库 3065/982、integrity ok；无 sampler 进程；临时目录已清。
- 结果：75/100（目标 84），verdict no-go（合同规则：prize_line/gap 为 null——首届人工评审、无数字拿奖线，系评估口径问题，非失败信号）。judge-score.json 已更新（version phase-2-refreshed-in410，assessed 13:48）。
