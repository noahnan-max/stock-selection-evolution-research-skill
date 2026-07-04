# 华泰自进化 Skill clean-room 复刻

目标不是复制华泰原文或代码，而是把截图中披露的结构、口径、图表和结果主张转成可运行、可审计、可迭代的本地研究包。

## 复刻边界

已纳入：

- 三段样本隔离：训练集、验证集、测试集。
- Skill 组件结构：`SKILL.md`、`skill_config.yaml`、`skill_strategy_gen.py`、`skill_strategy_backtest.py`、版本结果目录。
- 截图可读的测试集指标表与版本清单。
- 本地冻结快照验证：中证500代理股票池的日行情、财务指标、估值指标和股票元数据。

不直接纳入：

- 华泰报告原文长段落。
- 华泰内部代码。
- 无法从截图唯一确定的股票池、因子定义、交易约束、费用细节和版本变更全文。

## 当前验证状态

当前已回填中证500长样本快照，覆盖训练、验证和测试窗口。它仍不是华泰全A原始股票池，但可以先验证完整三段样本隔离和自进化机制。因此当前输出会分成：

- `replication_status`: 是否完整复现华泰披露结果。
- `local_smoke_status`: 本地数据是否跑通、是否有正向效果。
- `data_gap`: 缺哪些数据或口径才能做完整真实性验证。

## 运行

```bash
python3 scripts/skill_strategy_backtest.py --config configs/skill_config.yaml
```

输出目录：

```text
result/skills/huatai_cleanroom_quality_lowvol/v0.0.0/
```

关键文件：

- `validation_report.json`：本地验证结论和差距。
- `metrics.json`：分段指标。
- `equity_curve_*.csv`：净值曲线。
- `positions_*.jsonl`：调仓日持仓记录。
- `figures/`：可选图表，依赖 matplotlib。

多版本演化：

```bash
python3 scripts/skill_evolve_versions.py --config configs/skill_config_all_a_pilot.yaml
```

当前 clean-room 演化器内置 36 个候选，并从验证集冠军继续打补丁；测试集只做复核，不参与保留决策。

构建调仓日特征缓存：

```bash
python3 scripts/build_feature_cache.py --config configs/skill_config_all_a_pilot.yaml
```

缓存签名不匹配时会自动回退现场计算，避免因 lookback 或数据源变化复用旧特征。
