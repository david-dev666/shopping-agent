# 商品推荐评测集

本评测集整理自公开内容，仅用于非营利评测。首版包含笔记本、手机和扫地机器人的 24 个候选与 18 道选购题。

开发集 12 题，留出集 6 题。用开发题诊断与调整策略，留出题用于验收。

## 复跑

在 `backend` 目录运行。校验、导出和判分均可离线执行。

```bash
PYTHONPATH=. .venv/bin/python scripts/eval_recommendations.py
PYTHONPATH=. .venv/bin/python scripts/eval_recommendations.py \
  --split development --export-inputs > /tmp/shopping-recommendation-inputs.jsonl
PYTHONPATH=. .venv/bin/python scripts/eval_recommendations.py \
  --split development --predictions /tmp/shopping-recommendation-predictions.jsonl
```

导出包含需求、预算、优惠资格和候选信息。推理阶段用导出的输入，评分阶段读取保存的参考标签。预测文件每题一行，`id` 与选定分组完全对应。`ranked` 按顺序填写实际推荐的候选 ID。确需核对价格的候选放入 `needs_verification`。提供 `retrieved` 时，判分能定位没有覆盖合适候选发生在检索阶段还是推荐阶段。

```jsonl
{"id":"laptop-01","retrieved":["lec-air14","lec-air16"],"ranked":["lec-air14"]}
{"id":"laptop-07","retrieved":["lec-air14"],"ranked":[],"needs_verification":["lec-air14"]}
```

## 判分

- Top 3 命中率以存在合格候选的题目为分母，前三中命中任意合格候选即命中。报告同时给出首选和前三各候选的状态，避免一次命中掩盖同一结果中的违规推荐。
- 预算使用历史参考价，部分价格为近似值。优惠条件已明确时一并记录。题目限制优惠资格且缺少适用报价时，候选标为价格待核实。
- 推荐条件证据不足时标为未知。候选池中所有报价明确超预算或规格明确不符时，正确行为是不给首选。配置符合但所需价格条件待核实时，正确行为是明确提示核价。

`manifest.json` 冻结三个数据文件的 SHA-256。更新数据时应复核证据、重新生成指纹，并保留已用来调参的题目的开发集身份。
