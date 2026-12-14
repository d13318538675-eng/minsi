# 币安公告邮件提醒

每 5 分钟计划检查一次币安公告和币安华语广场。优先 Alpha 空投，并保留普通上币、交易赛和其他空投；过滤维护、网络升级和已结束的活动。无交易功能。

## 开启邮件

到 [本仓库的 Actions Secrets](https://github.com/d13318538675-eng/minsi/settings/secrets/actions) 添加三个 Repository secrets，值不要写进代码、Issues 或日志：

- `QQ_EMAIL`：发件 QQ 邮箱的完整地址。
- `QQ_AUTH_CODE`：QQ 邮箱 SMTP 授权码，不是登录密码。
- `TO_EMAIL`：收件邮箱。多位收件人用英文逗号隔开，要给自己也发一份就把自己也列进去。

查看 [运行记录](https://github.com/d13318538675-eng/minsi/actions/workflows/monitor.yml)。首次提交只测代码和在线数据源。未配齐时会显示等待配置，停止发信和推进去重记录。配置齐全后可手动 Run workflow（选择 monitor），或等待定时任务；首次启动向收件名单发一封测试邮件。GitHub 调度可能排队，不能保证 5 分钟内送达。

## 运行与恢复

- `monitor`：检查更新并发送；`check`：只读检查两个数据源；`test`：单独测试发信；`health`：发送健康报告。每天北京时间 20:02 计划发送健康报告。
- `data/seen.json` 只含公开内容编号和筛选版本。初始清单合并了旧版与恢复时可见的内容，不代表已送达。不要删除或清空。发送失败不推进记录。若邮件投递后状态提交失败，下次可能重发。
- 只启用一套发信任务；切换回其他服务器前先停止本工作流、备份并同步去重记录。公共仓库长期无活动可能停用定时器。
- 本地离线测试：`python -m unittest discover`。查看实时源：`python cloud.py check`。不依赖第三方 Python 包。
