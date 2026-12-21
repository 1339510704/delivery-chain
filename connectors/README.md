# 连接器扩展约定

所有连接器必须实现统一能力接口，并返回统一信封：`{ok, data, source, fetched_at, freshness, mode, warnings}`。`mode`必须标明`mock/file/real/degraded`。同一业务能力可由多个连接器提供，路由层按工厂、业务场景、健康状态、数据新鲜度和优先级选择。连接器失败必须有超时、重试、降级和过期数据阻断策略。

本次可运行版本已实现Mock状态测试与CSV文件样例；真实REST/OData、SAP RFC、SQL只读连接需企业接口配置。不要将只读SQL扩展为直接写业务表。
