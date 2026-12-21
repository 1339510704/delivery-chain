# 泛微 E9 OA 只读连接器

把 OA 的流程数据包成 Agent 能直接调的工具。查流程、查人员、生成审批草稿，**不提交审批**。

## 它解决什么问题

交期答复要签字才作数。签字发生在 OA 里，而 OA 的流程数据（谁审到哪一步、表单填了什么）
对人来说要一页页点，对 Agent 来说是黑盒。

这个连接器让 Agent 能：查到流程卡在谁那里、把答复单内容生成成审批草稿、账号直接换 userid 去查。

## 能力

| 能力 | 方法 | 返回什么 |
|---|---|---|
| 连通自检 | `test()` | 能否连上、当前登录账号的 userid、耗时 |
| 账号转 userid | `get_user_id(loginid)` | 整数 userid。实测 `testuser` → `2433` |
| 查流程详情 | `get_workflow(requestid, userid=None)` | 表单字段 + 流转日志（谁审的、什么时间、什么意见） |
| 生成审批草稿 | `build_approval_draft(requestid, remark, action)` | 草稿内容，**不提交** |

## 怎么配

复制 `config/oa.example.json` 为 `config/oa.json` 填真实值。
也可以用环境变量覆盖（优先级最高）：`OA_BASE_URL` / `OA_LOGINID` / `OA_PASSWORD`。

凭证只存本机。`config/oa.json` 已在 `.gitignore` 里。

## 自己验一下

```bash
python -c "import connectors.oa_e9 as o; print(o.OaE9Connector().test())"
```

返回里能看到当前账号的 userid 就说明通了。

## 踩过的坑

- **E9 会返回 `ns1:`、`soap:` 之类命名空间前缀**。写死 `<out>` 的正则会漏，必须按标签名匹配、忽略前缀。
  这个坑是真踩过的，`_pick` / `_pick_all` 就是为它写的。
- `getWorkflowRequest` 需要**有效的 requestid**，随便传一个数字不会报错，只会返回空——别以为接口坏了。
- 接口地址固定是 WorkflowService SOAP，命名空间 `webservices.services.weaver.com.cn`。

## 边界

- **只读 + 生成草稿，不提交审批。** 真提交要显式授权，跟 SAP 写回单同一套边界。
- 连不上时上层会降级，界面上显示"OA 未配置"，不会假装查到了。

## 实现在哪

- `connectors/oa_e9.py`
