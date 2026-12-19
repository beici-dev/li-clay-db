# li-clay-db

> 碳酸盐黏土型锂矿的文献数据库：每一行都有来源。

## 用文献数据，可行吗？

可行，但有条件。开放获取的锂黏土资料确实存在（NSF PAR、ESSOAr、学位论文、开放期刊），问题不是“有没有”，而是**分散、异质、很多只有摘要级数字**。

让这件事可行的做法：

1. **分层记录证据等级**：`abstract` / `table` / `figure` / `report`。摘要级数字可以用，但必须标明。
2. **每一行都有 `source`**（DOI 或 URL），没有来源的行不允许存在。
3. **派生值有标记**：`li_ppm_derived` 从 Li2O 换算时会显而易见。
4. **单位显式换算**：Li2O wt% ↔ Li ppm，公式在代码里。
5. **不猜**：摘要没给的字段（地区、矿床名）留空。

## 数据格式

`data/seed.jsonl`，每行一条记录：

```json
{"deposit": "Thacker Pass", "region": "McDermitt caldera, Nevada", "country": "US",
 "li_ppm": 2900, "evidence": "report", "source": "https://...", "notes": "242 Mt @ 0.29% Li"}
```

字段：`deposit`、`region`、`country`、`material`、`li_ppm`、`li_ppm_max`（区间上界）、`li2o_wt`、`method`、`evidence`、`source`、`notes`。

## 用法

```bash
PYTHONPATH=src python3 -m li_clay_db validate data/seed.jsonl --out data/processed/seed.csv
```

输出：每条记录的问题、重复项、以及展平成 CSV（含 `li_ppm_derived`）。

## 证据等级

| 等级 | 含义 |
| --- | --- |
| `table` | 论文表格里的数字 |
| `figure` | 从图件读出的数字 |
| `abstract` | 摘要里的数字 |
| `report` | 报告/学位论文里的数字 |
| `unverified` | 只在检索片段里见过，还没在原文页核实 |

## 现状与下一步

- 当前种子：4 条（Xiaoshiqiao、Thacker Pass ×2、一处 Li 富集黏土岩区间），其中 1 条为 `unverified`。
- 2026-12-20 尝试全文提取：CGS 期刊页只给出全国总量摘要，NSF PAR 的 PDF 无法获取。全文是当前的瓶颈。
- 下一步：读开放获取全文，把 `table` 级数据逐篇加进来；付费墙内的论文由你手动录入。
- 下一步：读开放获取全文，把 `table` 级数据逐篇加进来；付费墙内的论文由你手动录入。
- 与 `sedchem` 相同的原则：保留源 DOI、显式单位校验、质控标志。

## 局限

- 只有公开可得的部分；组内数据默认私有，不进这个库。
- 摘要级数字可能与实际表格不一致。
- 不同论文的分析方法（全岩 vs 黏土组分、不同消解）不完全可比。

## 测试

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## 许可

代码 MIT。数据 CC-BY-4.0（每条记录保留源 DOI）。
