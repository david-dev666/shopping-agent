# B 站商品推荐评测集

首版覆盖 2026 年双十一的 6 条 B 站视频、24 个候选和 18 道选购题。题目根据视频里的使用场景构造，参考标签来自原始字幕的测试结论、明确规格和报价条件。每个候选标签都有视频出处、起止秒数和短理由，数据保留结构化事实与转述。

| 品类 | 开发来源 | 留出来源 |
| --- | --- | --- |
| 笔记本 | [笔吧评测室](https://www.bilibili.com/video/BV1tCxk6PE9R/) | [科技方法派](https://www.bilibili.com/video/BV1UTnV6qEhU/) |
| 手机 | [小白测评](https://www.bilibili.com/video/BV1ZKxC6EE5k/) | [大米评测](https://www.bilibili.com/video/BV1DFxg6VEgk/) |
| 扫地机器人 | [阿拓测评](https://www.bilibili.com/video/BV12Enb6LEXs/) | [搞事测评](https://www.bilibili.com/video/BV13yaJ6oEDP/) |

开发集 12 题，留出集 6 题。同一视频及其候选只能用于一个分组。用开发题诊断与调整策略，留出题用于验收。对编辑推荐的命中衡量与这些评测口径的一致性，购机满意度和市场覆盖需要另行验证。

## 复跑

在 `backend` 目录运行。校验、导出和判分均可离线执行。

```bash
PYTHONPATH=. .venv/bin/python scripts/eval_recommendations.py
PYTHONPATH=. .venv/bin/python scripts/eval_recommendations.py \
  --split development --export-inputs > /tmp/shopping-bilibili-inputs.jsonl
PYTHONPATH=. .venv/bin/python scripts/eval_recommendations.py \
  --split development --predictions /tmp/shopping-bilibili-predictions.jsonl
```

导出包含需求、预算、优惠资格和候选信息。推理阶段用导出的输入，评分阶段读取保存的参考标签。预测文件每题一行，`id` 与选定分组完全对应。`ranked` 按顺序填写实际推荐的候选 ID。确需核对价格的候选放入 `needs_verification`。提供 `retrieved` 时，判分能定位没有覆盖合适候选发生在检索阶段还是推荐阶段。

```jsonl
{"id":"laptop-01","retrieved":["lec-air14","lec-air16"],"ranked":["lec-air14"]}
{"id":"laptop-07","retrieved":["lec-air14"],"ranked":[],"needs_verification":["lec-air14"]}
```

## 判分

- Top 3 命中率以存在合格候选的题目为分母，前三中命中任意合格候选即命中。报告同时给出首选和前三各候选的状态，避免一次命中掩盖同一结果中的违规推荐。
- 预算使用视频当时给出的历史参考价，部分价格为近似值。优惠条件已明确时一并记录。题目限制优惠资格且缺少适用报价时，候选标为价格待核实。视频参考价只用于这个固定候选池，真实报价、库存和优惠资格需要独立快照。
- 推荐条件证据不足时标为未知。候选池中所有报价明确超预算或规格明确不符时，正确行为是不给首选。配置符合但所需价格条件待核实时，正确行为是明确提示核价。
- 个别资料使用 B 站自动字幕。含混的具体配置或报价保留缺失值。复核时将 `sources.json` 的 `bvid` 拼入 `https://www.bilibili.com/video/<bvid>/?t=<start_s>` 跳转。

`manifest.json` 冻结三个数据文件的 SHA-256。更新数据时应复核证据、重新生成指纹，并保留已用来调参的题目的开发集身份。
