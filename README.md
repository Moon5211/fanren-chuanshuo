# 凡人传说数据资料库

## 直接使用 · 2026-12-13

**联合预算**　将同一情景中的项目按优先级放入 `plan_actions` 的 `joint_budget.projects`。每项需唯一名称、费用和工期（秒）。以下合成例中两个项目可各自负担，但只能先执行一个。

```python
from tools.planner import plan_actions
result = plan_actions({"inventory":{"玄铁":100}, "joint_budget":{
    "projects":[{"name":"建造甲","cost":{"玄铁":80},"seconds":60},
                {"name":"建造乙","cost":{"玄铁":50},"seconds":30}],
    "capacities":{"玄铁":100}, "rates":{"玄铁":1}, "tick":10,
    "checkpoints":[0,60,300,330]}})
```

默认每条队列 `lane` 同时只执行一项。前置填 `after`，完成收益填 `gain`，可消费产物填 `output`。已付款项目明确标 `paid=true`。未给工期不能视为已竣工。外部来源 `sources` 按名称分账，仅传入该情景确认可用的数量。允许超限必须显式指定 `overflow=true`。满仓缺口 `gap_at_full_with_external` 属于允许超限的反事实。未来收入或兑换用 `events` 的 id、at、cost 和 income，支付失败不发收益。未预留的低优先级动作可在高优先级未满足时插队，严格顺序请填前置。读书规划见 [study_budget](tools/study_budget.py)，在读只计剩余时间。并行炼制只接收已核实材料可支持的次数。

**新增攻略**　[公开攻略补充](公开攻略补充.md) 按主题列出证据、版本和限制。查询 `python 查询.py 造化玉碟 --decision-only` 可看单件及连兑条件。用 `天16龙鳞果` 查实测，用 `天16折价` 查原作者估算，不能混用。外搜记录在 [public_search](research/public_search.json)，核对新增来源后追加到 [public_facts](research/public_facts.json)，依次跑 `python tools/public_facts.py`、`python tools/export_data.py` 和 `python tools/export_data.py --check`。原记录发生变化时导入会中止。

**功法**　`skill_time_evidence` 给出旧包两个星级档的升重时间与运转栏公式。用 `plan_actions({"skill_running":{"initial":34,"increment":34,"rank":9,"root_percent":150}})` 分开看常驻、运转及角色总增的两种假设。旧版先计灵根再截断，心法、攻诀的运转显示为常驻栏乘五。角色总属性是否额外叠加须用切换前后的同条件面板验证。单次挑战先比较截止前能兑现的提升，别用唯一次数试打。

**普通聊天**　优先读[金仙前速查](金仙前速查.md)。如已授权 GitHub 连接，可指定 `Moon5211/fanren-chuanshuo` 的 `main` 分支，先读速查，再按 [data/latest.json](data/latest.json) 的 `indexes` 选取主题分片。未连接时可直接上传速查文件。该文件由 `python tools/export_data.py` 同步生成，`--check` 会核对与公开分片的一致性。上传副本须手动更新，账号和战报均不在此文件中。

**金仙前**　[14 个境界速查](data/decision/pre_jinxian/001.json) 从练气 1 阶至天仙 10 阶，目标可到金仙 1 阶。按 `first_id` 与 `last_id` 找境界，`xp_by_step` 按当前阶排列。图 01 的 `guide_topics` 是攻略分组，具体阶数另查 `inner`、`shops`、`sect_positions` 和 `merit_level_refs`。例如真元要求洞真 3 阶，珍宝阁二层旧包要求元婴 1 阶。未列明确境界的功德任务仍保存在 `merit_routes`。

运行 `python tools/planner.py --actions research/金仙前备料示例.json`。示例从洞真 1 阶出发，按一至五品仙丹各备 1 颗演示，未推定用户存量或渡劫用量。字段 `quantity` 填目标持有量，`inventory` 填现有丹药与材料，`keep` 填预留。未报库存按零试算。修为余额用 `balance`。估算时间时按每 `tick_seconds` 秒提供不含临时加成的 `base_per_tick`，另填 `bonus_per_tick` 与 `bonus_ticks`。使用相同基础修速且忽略失败与停顿，未填修速就不报用时。

运行 `python tools/planner.py --actions research/金仙前联算示例.json`。以下为[合成输入](research/金仙前联算示例.json)，行动之间独立比较，修改时可只保留其中一项。

- `aptitude` 对照[九档资质](data/decision/pet_aptitude/001.json)。`stars` 填资质，`current/target` 填妖宠等级。按同星同档、整数累加列出四种端点情景。`[]` 表示两端都可取，`[)` 只含左端。可选 `caps` 填当前上限，用第二列外推。可选 `cap_increases` 填两次面板的上限增量来反查档号。只有 `observed` 检验升级实际净增量，三项都只填能排除天赋、变异、血脉、兽诀和心血干扰的属性，键为 attack、defense、crit、hp。不同增益的来源须单独记录。面板满值无法证明一次升级能抽到最大值。
- `aptitude.potential` 可填当前潜力星数，返回目标等级需要的最低潜力及新增妖髓丹数。未提供时不判断可达性。上限差与资质不符时 `cap_conflict` 会暂停上限外推。`joint_compatible` 同时检查上限差和实际净增量，两者都符合才为真，缺一且没有矛盾时留空。
- `reforge` 按物品 ID 报[普通重铸](data/decision/gear_rune_ui/001.json)费用。示例 7516 锁一条，每次三种矿各 1000 或火髓 100。若可逐次切换，库存各 1200 和火髓 150 可各付一次。锁定须有元天炉且该条实际可选。`rune_compare` 可按[实物词条](data/decision/gear_rune_panels/001.json)填候选，分别比较固定值在百分比之前或之后加算。取整、触发模型和预览分布须实测。
- `skill_budget` 按已学功法和单项预算找连续升重组合。原始费用用 raw，实耗用 seconds 并给出 `seconds_per_cost`。若涉及[心法来源](data/decision/heart_routes/001.json)中 7 项旧包与攻略初值异文，另算 `guide_scenario`，`choice_changed` 提醒是否会选另一本。两种取整只是候选，未计运转和获取成本。
- `challenge` 同时比较无符、单张攻符、单张防符。例中荣华 7 功德按 40 次命中和 40 次受击独立估算，无符承伤 319800～320200，单防符 40～200。抗后元素期望在 `queue_models` 单列。仅算各方案可承受及输出的量，不假定能活到最后、符可叠加或敌人一定有图 05 的属性。

- `supply` 在同一份库存内先扣保留量和现有成品，再合计渡劫兑换、固定天数日常、制符和[一至九品普通攻防丹](data/alchemy/decisions/001.json)。`reserve_days` 是要提前存下的日常天数。持续每日生产另用普通规划模式。示例给养魂和金琼留料后，制一张五品乾天符可再炼七品洗髓丹 3 颗，暂缓制符可炼 7 颗。假设一次成功一件，差 280 点常驻攻击。`best_by_group` 只在材料种类和属性都相同的一组中找最高收益，各组独享余料，不能相加。`stock_covers_materials` 不代表有资格兑完，另查 `over_raw_exchange_limits`。样本未报药材不当作零掉落。
- `encounter` 用普通分域 `map_id`、功德任务 `task_id` 或初始界主 `npc_lord` 三选一。`actions` 是有效命中数，`enemy_hits` 为该阶段承受普通攻击的次数。`hp` 填前置消耗后的入场生命。`player_damage` 可填实测物理部分，`pet_damage` 和 `skill_bonus` 只填按有效出手摊平的额外净伤。示例枉死东 1173 的两张图分别给 216020 和 217000 攻。比较两种假设下的 `guard_comparison`，不借用其他目标的生命。试算荣华天 7 功德换用 `"task_id": 2164` 并删去 `map_id`。图 05 候选 830 万血在 50 次有效出手下需平均实扣 16.6 万。
- 确认为系统界主时，`encounter` 或 `challenge.encounter` 可填 `"npc_lord": "赤明天"`。图 15、16 的 225671 和 225605 攻分别保留，图示 624 万血按末段试算。只剩 45 次有效出手时需每次合计实扣至少 138667。前置消耗和玩家占领另核，不能把 10 个仙官模板当成已证实的作战顺序。
- `gear_gate` 按起件物品编号查[逐件佩用门槛](data/decision/gear_gates/001.json)。`now` 和 `by_target` 分别汇总当前和目标时点的单步预算，必须同时满足起件和成品境界。尚需核对图纸、炉具、炼器师和成功率。
- `inner_route` 按 `at_level` 逐次买到指定重数。现有等级填 `current`，不买的已学项可用 `trained` 按 ID 填写。每重可填实际每跳增量 `measured_per_tick`，未填以图 28 线性分摊。示例从洞真 1 到散仙 1，基础 15 万/5 秒，洞真 3 立刻点真元 0→5。需 912232950 修为，修速情景提高 3245/5 秒，到散仙比不点晚 3 小时 50 分。未计渡劫失败与冷却。逐阶 `inner_candidates` 仅为旧包对照。
- `treasure` 用 `inventory` 中的玄天灵液。首购和[各档升级](data/decision/treasure_steps/001.json)分别核算，0 为未购，1–9 为黄星，10 为红 1。填 `trial_cleared` 作为已过层数。示例持有 65 滴预留罗盘 40 滴，紫晶瓶黄 9 升红 1 用 25 滴，每次多 1 亿修为。也可选莲台黄 8 升黄 9 用 20 滴，每次多缩短 2 游戏年。可选组合见 `now.frontier`。按试炼顺序，第 88 层要散仙 1，第 91 层要过剧毒魔界北域。罗盘探索消耗另算。
- `merit_switch` 从 `current_task_id` 切换至候选 `task_ids`。按[功曹殿截图](data/merit/policy.json)只能同时执行一项。示例按相同时间结算 10 次荣华 7 与 8 次枉死 8，各得 70 和 64。没有同窗口实测次数或完整周期时不比较时间收益。仅在同时填写功德余额与目标时推所需次数。
- 普通规划模式下，`skills` 可指定已持有且核对过的 `book_id` 来使用反查候选。存在题名冲突的四本仍禁用。每重 `gain_scenarios` 比较十进制与单精度的累计差，`rounding` 默认用 `decimal`。只有一张 420% 灵根图更符合 `float32`，不据此认定端内公式。

- 剑座用 [行动示例](research/行动示例.json) 的 `sword_fitness`，输入攻击或防御、当前和目标契合度百分数及对应剑意余额。按[剑域攻略图 13](https://www.taptap.cn/moment/730529854058924822) 的单列累计差计算，41% 到 41.5% 需 4540 剑意。限 0–50% 的半点档。未提供余额则不推算可升档位，两个剑座不能共用余额。

- 选炉用 [行动示例](research/行动示例.json) 的 `furnace`，填现用炉、同类候选炉、炼器师称号、宗门和贡献预算。旧包仙宗九品炼器师可学三品炼器仙炉图纸（1200 贡献），四品图纸需一品仙器师（1300 贡献）。已学图纸、首炉材料和贡献分别判断，不从速度推算成功率。

- 选酒用行动输入 `wine`。用 `level_id` 指定境界编号，在 `wines` 列出可酿酒方，在 `keep` 预留炼丹药材。可填葫内灵力 `energy`、份数 `count` 及每份实际结算次数 `ticks_per_drink`，逐一比较材料缺口、修速及结束后机缘收益。轮回酒是兑换成品，单独查孟婆亭。

- 出战比较在 [行动示例](research/行动示例.json) 的 `queue`。按实际格序填写法术或法宝的 `category`、`id`，法术的 `rank` 为重数，`study` 为精研等级。也可直接填最终面板 `chance_pct` 和 `max_triggers`，不再叠加精研。历史配置冲突的法宝须指定 `flat_source` 为 `table` 或 `description`。
- `turns` 指轮到这组挑选技能的有效机会。`alternative` 按原位置编号从 1 起填完整新顺序。若要自动挑选一对，删除该项，填写 `attack` 和允许交换的 `swap_positions`，如 `[1,3,4,8]`。比较两种前缀算法下的期望次数和元素量，选取最差情景增量最高的方案。没有正提升就保留原排法。
- 不填 `resist` 只看抗性前数值。填写时对每个出战元素指定抗性点数或区间。同系各格与两套排法共用同一个抗性，未知法术重数也前后配对。每格可填 `penetration` 点数。战斗法宝可填 `runes` 的 `extra_element_flat`、`element_bonus_pct`、`extra_triggers`，避免叠加已计入面板的次数。抗后扣减仍属情景，未计控制、暴击、命中及提前结束。
- 用 `地图名＋功德` 查询各类任务，用 `地图名＋点数＋功德` 查指定入口。旧包 207 个任务的分类和对手见 `merit_routes`。只有图 05 明确写出地区和点数的十项提供攻血候选。有效出手次数指能给该目标造成伤害的机会，不把模板重复引用当作波次。
- `seed` 按 [行动示例](research/行动示例.json) 比较同宗种子、已存药材和单次换药。填目标总量、当前贡献、可种份数和灵植称号 ID。另查 `without_planting` 对照直接买成品的成本。对六种基础药材，`immediate_chain` 另算不种植、最多两级兑换的达标费用。`chain_purchase_lots` 可限制购买批数，`chain_exchange_lots` 限制中间药材的兑换批数，`limits` 限制末级兑换、买种及直接购买成品。上游药材另有用途时用 `upstream_need`，外层 `keep` 已扣的库存不再填写。
- 运行 `python tools/planner.py research/金仙前补丹示例.json`。按每日梵度天 336 轮，`same_batch` 限同时报告血精草与朱雀果的批次。四到六品洗髓丹各补 50，日炼养魂丹 10 次、金琼酒 1 次、外供忘忧草 10 株，`daily_liquid` 每天用清灵草 175 株转普通灵液 700。按该 131 轮样本均值，不换药约 43 天、仙宗换药约 40 天，另花 870 贡献买 29 批活气果再换药约 39 天。仅算备料，未核队列实耗。填 `inventory` 里的成品先扣预留再服用，一炉超出目标的余药完工才计入期末。
- [备料报价示例](research/备料报价示例.json) 比较四至六品洗髓丹。未采样的材料保留空值。`pill_thresholds` 按指定天数反算每百轮必要产量，默认尝试比最快已知备料路线早一个日历日。填 `contribution_budget` 后另看 `market_pill_resources`，仙宗可直接买朱雀果，神宗需先买星璇草再换朱雀果。用 `purchase_lots` 限制贡献购入批数，用 `remaining_lots` 限制换药批数，键均为获得的药材。两级兑换报价独立于常规排程，限额不自动刷新。
- 单图无外部日入或日耗时，`by_round` 会区分早一天结束和省下全天轮数。实际样本用 `additional_batches` 补充。同来源、同图、轮数相同且有重合药材的独立样本需要各自的 `batch_id`。转载、局部抄录和争议值不能当作新样本。
- 出窍输入每步毫秒后按单队列每日 24 小时封顶。未知步时按所填轮数估算。单份库存不要同时录入人参和千年人参。名称索引的附图见 `additional` 及 `additional_parts`，重复图的复核见 `image_cross_checks`。灵地坐标分歧另列于 `spirit_field_variants`，与核心图 43 的记录并存。

- 在本地打开 [发育助手](发育助手.html)，可比较三界承伤、炼丹备料和内修回本。输入只在当前页面使用。GitHub 文件页只展示源码，离线计算只需这一份 HTML，查看本地原图需保留 `images/`。
- 参考 [客户端字段复核](data/sources/client_numeric.json)。分域可查配置前置、守关王及同域模板。出窍费用按步数和步费计算，灵石毛收入只取同口径玩家样本。规划器可用 `cost_per_round` 覆盖各图费用，`step_interval_ms` 填实际每步毫秒。自录样本的 `stone_basis` 用 `gross` 表示毛收入、`net` 表示净收入。不同口径混合时不计灵石收益。
- 用 GitHub 连接器先读 [名称查表](data/lookup/index.json)。按 `name_ranges` 找名称所在分片，再用 `refs` 的编号查 `files`。所有分片路径相对 `data/`。[总入口](data/latest.json) 还提供关联表、来源、冲突和核对进度。
- [扩展专题](data/lookup/domains.json) 列出精炼、玄天试炼、门派、妖宠、冥界、养魂及其他关联数据，路径也相对 `data/`。查表名可从 `client_tables` 追到原始分片、字段、直接读取位置、交叉核查和待核原因。Android 1.1.6 的静态值不能保证与线上版本一致。
- [行动示例](research/行动示例.json) 是虚构输入。按需保留 `gear` 精炼、`ring` 天玄灵戒、`trials` 玄天试炼、`ascend` 渡劫、`mentors` 传道、`soul` 养魂、`tea` 悟道茶或 `pet` 妖宠。各项独立估算，不能重复支用同一库存。精炼用物品 ID 和可佩用境界编号，按每件各发动一次比较固定部分，炉具与炼器师另核。天玄灵戒按 0 无、1 凡、2 黄、3 玄、4 地、5 天填报，已学图纸填物品 ID。试炼的 `cleared` 填已通过且领过奖励的最后一层，`passed` 仅填已确认通关的分域全名。
- 查 [第五轮复核](research/第五轮复核.md) 了解 52 张核心图、额外附图和 APK 的核对范围。[本地规划示例](research/规划示例.json) 使用虚构输入。修改前先复制至 Git 忽略的个人目录。

```powershell
python tools/planner.py --actions research/行动示例.json
python tools/planner.py research/备料报价示例.json
python 查询.py "荣华天功德" --decision-only --limit 4
python 查询.py "玄天试炼第83层" --decision-only
python 查询.py "大能传道防御500" --decision-only
python 查询.py "始皇天南域" --decision-only --limit 2
python 查询.py "荣华天域外天魔" --decision-only
python 查询.py "三眼猴血脉" --decision-only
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
