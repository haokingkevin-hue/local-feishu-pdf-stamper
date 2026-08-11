# 飞书企业自建机器人接入说明

本服务采用“企业自建应用机器人 + 本地长连接”。PDF 会从飞书下载到本机，使用本地固定模板规则盖章，再把结果上传并回复到原消息。无需公网 IP、域名、内网穿透或 AI API。

## 一、飞书开放平台设置

1. 登录 [飞书开放平台](https://open.feishu.cn/app)，创建“企业自建应用”。
2. 在“添加应用能力”中启用“机器人”。
3. 在“权限管理”中申请并由管理员批准：
   - `im:message.p2p_msg`：获取用户发给机器人的单聊消息；
   - 如需在群里使用，追加 `im:message.group_at_msg`（仅接收 @ 机器人）或按企业政策申请群消息权限；
   - `im:message`：获取与发送单聊、群组消息；
   - `im:resource`：获取与上传图片或文件资源。
4. 在“事件与回调”中选择“使用长连接接收事件”。
5. 添加事件 `im.message.receive_v1`（接收消息 v2.0）。
6. 创建并发布一个应用版本，设置可用范围，将机器人加入需要使用的群聊。
7. 在“凭证与基础信息”复制 App ID 与 App Secret。

官方说明：

- [接收消息事件](https://open.feishu.cn/document/server-docs/im-v1/message/events/receive?lang=zh-CN)
- [长连接配置](https://open.feishu.cn/document/server-docs/event-subscription-guide/event-subscription-configure-/request-url-configuration-case?lang=zh-CN)
- [获取消息中的资源文件](https://open.feishu.cn/document/server-docs/im-v1/message/get-2?lang=zh-CN)
- [回复消息](https://open.feishu.cn/document/server-docs/im-v1/message/reply?lang=zh-CN)

## 二、本地配置

编辑 `config/feishu.json`：

```json
{
  "app_id": "cli_xxxxxxxxxxxxxxxx",
  "app_secret": "你的 App Secret",
  "allowed_open_ids": [],
  "allowed_chat_ids": [],
  "allow_all_senders": false,
  "auto_process_on_file": true,
  "require_confirmation": false
}
```

建议不要在聊天中发送 App Secret。也可不写入文件，在 Windows 环境变量中设置 `FEISHU_APP_ID` 与 `FEISHU_APP_SECRET`，环境变量优先于配置文件。

首次不知道自己的 open_id 时：

1. 保持 `allowed_open_ids` 为空、`allow_all_senders` 为 `false`；
2. 启动服务后给机器人发送“盖章帮助”；
3. 机器人会拒绝操作，但会回复发送者自己的 open_id；
4. 把该值加入 `allowed_open_ids`，保存并重启服务。

空白名单不会执行任何盖章。`allow_all_senders` 仅用于隔离的测试环境，生产环境请保持 `false`。

## 三、启动与使用

1. 双击“检查飞书配置.bat”，看到“配置检查通过”。
2. 双击“启动飞书盖章服务.bat”，保持窗口运行。
3. 在飞书中直接发送一个或多个未盖章 PDF。
4. 机器人逐个识别、盖章并直接回复盖好章的 PDF。

辅助命令：`盖章状态`、`盖章帮助`。

## 四、安全与运维

- 每批默认最多 20 个 PDF；单个输入默认不超过 30 MB，回传文件受飞书 30 MB 上传限制。
- 盖章前后都会核对原始 PDF SHA256；公章 PNG 仍按 `config/companies.json` 的 SHA256 校验。
- 直出模式收到合格 PDF 后会立即生成并回传，请严格控制发送人白名单。
- `data/feishu/jobs.db` 保存批次和消息去重信息；`data/feishu/service.log` 保存服务日志；`data/audit.jsonl` 保存盖章审计记录。
- 同一程序目录只允许启动一个飞书服务实例。
- App Secret、公章 PNG、配置文件和整个程序目录都应只授权给管理员访问。
- 此程序叠加的是公章 PNG 图像，不等同于 CA 数字签名；仅用于已经获得授权的盖章业务。

## 五、常见问题

- 收不到消息：确认应用版本已发布、机器人在可用范围内、事件订阅选择长连接，并已添加 `im.message.receive_v1`。
- 机器人提示无权限：检查 `im:message`、消息接收权限、`im:resource` 是否均已审批生效。
- 文件无法下载：机器人必须与该消息处于同一会话；保密消息或开启防泄密的群可能禁止下载。
- 配置修改后无效：关闭服务窗口，再重新双击启动脚本。
- 查看详细错误：打开 `data/feishu/service.log`。
