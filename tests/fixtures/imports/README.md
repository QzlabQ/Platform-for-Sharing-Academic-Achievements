# DATA-05 导入目录文件

[导入准备脚本](../../../scripts/data/import_preparation.py)把获准书目与模拟目录分开生成，并为每份文件记录输入版本、字节数和 SHA-256。输出遵守[文件导入要求](../../../docs/构件设计/接口设计/接口设计说明.md#异步采集与进度查询)：UTF-8 CSV 或 JSON Lines，单份不超过 50 MiB。

## 获准 DBLP 交集

`dblp/` 中的小型 XML、DTD 和论文样例只用于测试筛选逻辑，不能作为正式导入文件。完整 DBLP 2024-11-04 快照不随仓库保存。取得[获准快照](../../../docs/需求/资料来源与接入.md)及配套 DTD 后，在仓库根目录运行：

```powershell
python scripts/data/import_preparation.py dblp `
  --snapshot "$env:TEMP\dblp-2024-11-04.xml.gz" `
  --dtd "$env:TEMP\dblp-2023-06-28.dtd" `
  --papers tests/fixtures/sources/public.json `
  --output-dir tests/fixtures/imports/approved
```

脚本只接受 DOI 为 `10.4230/dblp.xml.2024-11-04` 的快照和 DOI 为 `10.4230/dblp.xml.dtd.2023-06-28` 的配套 DTD，并分别核对发布方给出的 MD5 `4704eba906c1eb8f745e655d9380ac05`、`96e4283e71886dec2173718957293648`。它流式读取压缩 XML，按论文样例规范化后的 DOI 筛选 `article` 和 `inproceedings`，保留书目键、题名、有序作者、出处、年份、DOI 和文件版本。

`approved/` 保存当前论文公开样例在完整 2024-11-04 快照中的实际筛选结果。扫描 7,243,151 条 DBLP 会议和期刊记录后得到 1 条重叠书目 `conf/fat/BenderGMS21`；`manifest.json` 记录完整快照的字节数、MD5、SHA-256，以及筛选输出的字节数、记录数和 SHA-256。完整 911 MB 原始快照不提交到 Git。

增加真实论文样例时，`--papers` 文件可以是登记的 D01 摘录、OpenAlex `results` 响应或记录数组。清单记录样例摘要、匹配数量、被拒绝的命中书目键及输出摘要。

## 模拟目录

D05 至 D07 尚未取得导入许可，因此 `simulated/` 只保存模拟项目、专利和奖励：

- `D05-projects.jsonl`：一个项目，仅知结题年度。
- `D06-patents.jsonl`：一件申请对应申请公开和授权公告两份文献。
- `D07-awards.jsonl`：同一条奖励记录保留有序完成人和单位。

这些文件与获准 DBLP 输出位于不同目录。脚本要求人物、单位和编号均使用“模拟”或 `SIM-` 标识，链接只使用 `.invalid` 域名，并用 `manifest.json` 记录 `simulated=true`、`sim-v1`、记录数与摘要。重新生成：

```powershell
python scripts/data/import_preparation.py simulated
python -m unittest discover -s scripts/data -p "test_import_preparation.py" -v
```
