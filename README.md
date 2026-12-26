# 北京市考公开公告索引

从[首都之窗](https://www.beijing.gov.cn/gongkai/rsxx/gwyzk/)和[北京人事考试通知](https://rsj.beijing.gov.cn/ywsite/bjpta/xwzx/zytz/index.html)获取公开公告的标题、发布时间和原文链接，按日期排序并保留最近 30 条。非官方索引，请以招录机关原文为准。

[读取 JSON](https://raw.githubusercontent.com/blackhole6/jingkao-public-feed/main/feed.json) · [查看更新记录](https://github.com/blackhole6/jingkao-public-feed/actions/workflows/refresh.yml)

GitHub Actions 每天按北京时间 09:00 和 18:00 计划执行，实际运行时间可能有延迟。只采集公开列表，跳过登录页、定向选调、公开遴选和拟录用公示。

- checkedAt 为最近成功采集时间。items 中的 date 为公告发布日期。
- partial 表示只有一个来源可用。两个来源都失败时保留上次成功的文件，工作流报告失败。
- 只发布公开索引，不收集用户资料，也不接受客户端写入。

## 事业单位招聘

同一份 JSON 的 `institutions` 来自[北京人社事业单位公开招聘专栏](https://rsj.beijing.gov.cn/xxgk/gkzp/)。采集最近两页的招聘公告，最多 24 条，排除公示、成绩和录用名单。附官方原文和可识别的岗位表链接。仅有公开招聘字样的单位不能直接推定入编，未写明的记为“编制待核”。时间为北京时间，无法确定的起止日期或时分留空，报名请核对原文及更正公告。

事业单位与公务员分开统计。若事业单位栏目未能刷新，保留上次有效日期，并标记 `institutionsPartial`。只发布通用公告元数据，不含个人求职条件和推荐排序。
