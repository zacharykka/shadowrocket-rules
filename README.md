# shadowrocket-rules

个人精简与自动补丁维护的 Shadowrocket 规则仓库，仅同步上游 [`deezertidal/shadowrocket-rules`](https://github.com/deezertidal/shadowrocket-rules) 的 `rule/` 目录和 `shadowrocket_basic.conf`，并自动打补丁生成专属配置 `shadowrocket_custom.conf`。

## 小火箭订阅链接

```text
https://raw.githubusercontent.com/zacharykka/shadowrocket-rules/main/shadowrocket_custom.conf
```

## 自动注入的定制内容

由 [`scripts/sync_and_patch.py`](scripts/sync_and_patch.py) 自动完成：
1. 从 `[General]` 的 `skip-proxy` 移除 `192.168.0.0/16`、`10.0.0.0/8`，从 `tun-excluded-routes` 移除 `192.168.0.0/16`、`10.0.0.0/8`、`100.64.0.0/10`；
2. `♻️ ALL` 自动测速分组排除 `HomeWG` 节点；
3. `[Proxy Group]` 新增 `HomeWG-Node` 与 `🏠 Home`（可在 `HomeWG-Node` 与 `🌐 全球直连` 间一键切换）；
4. `[Rule]` 顶部注入 `192.168.3.0/24`、`10.66.66.0/24` 走 `🏠 Home`；
5. 自动拉取 `MetaCubeX/meta-rules-dat`（`geosite:category-ai-!cn` + `geosite:apple-intelligence`）生成 `rule/AI.list`，替换原仓库仅 8 行的 `js/ai.list`。

## 同步方式

- **自动同步**：GitHub Actions 每天凌晨 04:15（北京时间）自动拉取上游并重新生成 `shadowrocket_custom.conf`，也可在 Actions 页面手动触发。
- **本地重新生成**：
  ```bash
  python3 scripts/sync_and_patch.py          # 仅重打补丁
  python3 scripts/sync_and_patch.py --sync   # 拉取上游并重打补丁
  ```
