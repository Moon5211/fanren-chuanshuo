# 凡人传说数据资料库

## 直接使用 · 2026-12-12

- 在本地打开 [发育助手](发育助手.html)，可比较三界承伤、炼丹备料和内修回本。输入只在当前页面使用。GitHub 文件页只展示源码，离线计算只需这一份 HTML，查看本地原图需保留 `images/`。
- 用 GitHub 连接器先读 [名称查表](data/lookup/index.json)。按 `name_ranges` 找名称所在分片，再用 `refs` 的编号查 `files`。所有分片路径相对 `data/`。[总入口](data/latest.json) 还提供关联表、来源、冲突和核对进度。
- 查 [第五轮复核](research/第五轮复核.md) 了解 52 张核心图、额外附图和 APK 的核对范围。[本地规划示例](research/规划示例.json) 使用虚构输入。修改前先复制至 Git 忽略的个人目录。

```powershell
python 查询.py "始皇天南域" --decision-only --limit 2
python 查询.py "天一血精草" --decision-only
python 查询.py "氪金档位表" --decision-only --limit 3
python tools/round5_maps.py 灵地 9 --element 金
python tools/round5_maps.py 遗址 清玄宗 讲道堂 炼器室
python tools/round5_tables.py 5600 洞真 核心弟子 --reserve 600 --owned 天师秘诀
python tools/planner.py research/规划示例.json
```

以上查表与规划命令中，`--decision-only` 和 `planner.py` 不需要 SQLite。复算建议使用 Python 3.11 以上版本。每次运行 `python tools/export_data.py` 会同时生成 JSON 与离线页，`--check` 不写文件。

## 历史开发记录

第四轮增加 [局部战报校准与发育决策](research/第四轮复核.md)。从 `data/latest.json` 的 `indexes` 读取核心图、内修、APK关联、出窍、攻防丹和秘藏数据。战斗模型通过 `rules.profile` 选择 `baseline`、`historical`、`candidate` 或 `calibrated`。所有配置都是条件模型，局部校准的伤害规则不能代替整场验证。早期证据见 [第三轮复核](research/第三轮复核.md)。

## GitHub JSON 与战斗模型

从 [data/latest.json](data/latest.json) 读取总入口，通过主题索引定位分片，再按来源索引确认原图和版本。每份生成 JSON 不超过 60,000 字节。`python tools/export_data.py` 同步 SQLite，`python tools/export_data.py --check` 核实产物与当前源一致。

从 [战斗验证](research/战斗验证.md) 可查模型字段、外部资料核查、私有验收与数据缺口。运行 `python -m unittest discover -s tests` 验证场景计算。

## 原始资料入口 · 2026-11-28

先看 [资料导航](导航.md)，按主题打开原图和离线攻略。当前实际覆盖以 [质量报告](质量报告.json) 为准：63篇攻略、658张攻略配图，其中645张有可检索OCR；48项已目视核对的过图参考、27项聚灵节点；455张APK表、122,797条静态配置。早期记录中的覆盖数字属于历史快照。

查询支持常用错别字和别名，例如“昆仑虚”“灵地位置”“冥界守卫”。结果包含主题原图、已核对数值及来源、版本提醒、机制规则与B站来源索引；视频索引存在不代表视频内容已逐项核实。`--limit` 默认每类5条、最多50条；查询以只读方式打开数据库。

```powershell
python 查询.py "灵地位置" --limit 3
python 查询.py "昆仑虚" --limit 3
python 查询.py "太罗天" --limit 4
python 查询.py "95" --limit 3
python 检查资料库.py --hash --write
```

最后一条会检查数据库、APK行数、JSON、图片路径与哈希，并重新生成导航和质量报告。检查不会联网，不会证明攻略仍适用于当前版本。维护状态见 [检查点](维护检查点.md)。

## APK 数值更新 · 2026-11-12

已将 Android 安装包 1.1.6 的 455 张静态配置、122,797 条记录并入原 SQLite 数据库。原表名加 `apk_` 前缀。`apk_catalog` 列出表名与行数，`apk_verified` 记录已核实数值与适用范围。查询命令会同时返回 APK 数值和原攻略来源，例如 `python 查询.py 龙鳞果`、`python 查询.py 玄天试炼`。常用数值可直接下载 [18 张 CSV](APK常用数值.zip)。

药材炼化、丹方、聚灵符、聚灵阵各级产出、玄天试炼条件、法术和法宝数值可查 APK。三界 Boss 精确攻防血、出窍掉率和各阶淬体消耗继续按原战报或攻略来源查阅。安装包与 iOS 当前线上配置的对应关系待核实。


**2026-10-25机制整理更新：**先读 [游戏逻辑](logic/游戏逻辑.html)；新增63篇主题摘要、22系统、30规则、13项建议修正，冲突记录扩展为13项。不能把参考线差值当必补防御，不能仅按资质星数换掉妖力主宠。

请打开 `资料库.html` 离线搜索，并阅读 `收录清单.md` 了解覆盖范围。`冲突与判断.html` 保留13项A/B原文来源和分析意见。

当前保存63篇帖子正文、658张按图片URL去重的攻略原图；最初数据汇总52张图另有主题编号副本。当前可检索OCR覆盖645/658张攻略图，具体见质量报告。未识别图片仍可在对应攻略页面完整查看。未宣称全部图片已人工核对，未宣称所有外部表格和网盘附件都已导出。

`凡人传说.sqlite3` 为可检索数据库。`查询.py` 无额外依赖，例如：`python 查询.py 聚灵阵`。它返回命中文段、原链接、图片及冲突记录，不自动把作者意见当成游戏机制。

- guides/：逐帖正文、作者、原URL、修改时间、章节、图片引用。
- assets/：全部攻略配图原件；images/：最初52张按主题编号的副本。
- asset_ocr/ 与 ocr/：自动识别片段、置信度、原图坐标；不保证行列归属。
- verified_map_thresholds.json：已目视核对的48项过图数值。
- verified_spirit_array.json：已目视核对的27项聚灵节点，保留原表单位语义。
- all_referenced_links.json 与 url_aliases.json：正文链接来源关系与旧链接映射。
- conflicts.json：原作者观点与分析判断分开记录。
- 验收记录.json：图片、哈希、链接和数据库完整性检查结果。

收录于2026-10-25。原帖版本及适用条件仍须核对。本地文件不会自动加入模型永久记忆，后续需能够访问此目录或上传相应资料。

## Git 仓库与后续调用

仓库名：`fanren-chuanshuo`（凡人传说资料库）。仓库包含离线网页、攻略来源、原图、OCR、SQLite 和查询脚本。个人账号目录 `account/` 不提交。

克隆后无需安装第三方 Python 包：

```powershell
python 查询.py "聚灵阵" --limit 5
python 查询.py "灵地" --limit 5
python 查询.py "活气果" --limit 5
```

直接打开 `资料库.html` 可离线检索。让助手调用时提供仓库地址，并要求先读 `AGENTS.md`；查询 SQLite 和查看完整原图建议先克隆到工作环境。公开仓库不会自动进入模型记忆。

攻略文字和图片版权归原作者；本库保留原始出处供个人研究与核对，未取得将第三方资料重新授权的权利。
