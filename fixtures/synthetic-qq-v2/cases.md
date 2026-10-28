# DS-009 手算说明

全部数据为编造的固定行，不读取真实来源。库与私有 JSONL 仅在测试临时目录生成，不入库。

相对 T0：carol/1 在0秒，bob/2 在10秒，alice/3 在20秒（NULL），alice/4和5在30/40秒；bob/6在45秒（仅表情），bob/7在50秒（仅引用），owner/8和9在60/70秒（9为文字+表情），carol/10在80秒。既有context含bob/2、alice/4+5；参考轮含owner/8+9。位置目标末条40秒，参考首条60秒，间隔20秒，两轮各2条、跨度各10秒，其他非owner非target发言者为bob共1人。

原导出仅含1、2、4、5、8、9、10；NULL/3、表情/6、仅引用/7不可见。C12区间[10,40]有1个NULL过滤行；(40,60)有2个过滤行，原因各为media_only和non_text_other。未把“被导出过滤”写成数据库物理删除。

各变体只改owner/8引用，不改位置目标：target→4；c12_other→2；earlier_export→1；excluded→3；wrong_id把47416写成本地主键4（应为40006=9004）→unresolved；ambiguous在窗口前加同partition相同seq但不同本地主键行→unresolved；cross_partition宿主partition为字符串'2'、目标为整数2→unresolved；missing_seq把宿主40850设0→unresolved。每例owner/9没有引用，no_quote均为1。全库唯一性会检查窗口前行，不能只在窗口内找唯一seq。

额外逐字段反例的手算期望均为unresolved=1、no_quote=1，其余分类0：47402 seq、宿主40850、47404时间、40020 UID、40021 peer、47403 author分别单独冲突，47416重复、未知49999字段、两个quote元素。另一个群有相同seq不影响原群已证明的唯一绑定，position_target=1、no_quote=1。完整原export前插入另一会话后，m_*和c_*编号应整体平移，原群结论不变。

评审反例：在65秒插入一条导出消息并由参考第二条70秒引用，虽然早于宿主，仍晚于参考首条60秒，故该条unresolved；与参考首条原有position_target合计position_target=1、unresolved=1。原export的1号候选时间/UID/scope各自漂移，宿主引用同步匹配新源元数据，仍须unresolved=1、no_quote=1。原选择器integer:2时，同群partition=3的35秒NULL行不能计入，C12仍仅NULL/3共1行。

读取边界反例：原列声明TEXT把int参数2亲和成text值'2'；旧的查询后校验实际已返回10行异type正文，首红日志保留。修后在原正文SELECT执行前追加typeof+value谓词；row_factory观测返回0行、map_record调用0行，窗口不再有原case，固定SOURCE_CASE_CHANGED退出。原_select_rows的身份点查同样返回0行，不能绕过分区限制；换群参数及未知SQL形状在执行前固定SOURCE_QUERY_REFUSED。

原窗口反例：同群同integer:2分区新增NULL行11，时间T0-10，宿主8严格引用其40006/seq/time/UID；start仍为T0。首红实测身份点查返回窗口前11号行。修后所有正文SELECT另附原start/end，row_factory观测窗口前正文行0、map_record窗口前调用0；元数据seq唯一性仍可跨窗口查询，引用分类unresolved=1、no_quote=1，不把该NULL行计入excluded_row。

这里的context只有2轮，用于隔离计数语义；脚本接受原回放给定的1–12轮，不重新挑选或生成回放，不用新增语义规则替代原C12选择。
