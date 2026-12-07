# shadowrocket-rules

个人全自托管、自动构建的 Shadowrocket 规则仓库：基于 `shadowrocket_basic.conf` 分组结构，所有分流规则均由 [`MetaCubeX/meta-rules-dat`](https://github.com/MetaCubeX/meta-rules-dat)（`v2fly/domain-list-community` + GeoIP 日更源）自动转换为小火箭标准格式并托管在本仓库 `rule/` 目录下，不依赖已归档的 `blackmatrix7/ios_rule_script`。

## 小火箭订阅链接

```text
https://raw.githubusercontent.com/zacharykka/shadowrocket-rules/main/shadowrocket_custom.conf
```

## 自动注入的定制内容

由 [`scripts/sync_and_patch.py`](scripts/sync_and_patch.py) 自动完成：
1. 从 `[General]` 的 `skip-proxy` 移除 `192.168.0.0/16`、`10.0.0.0/8`，从 `tun-excluded-routes` 移除 `192.168.0.0/16`、`10.0.0.0/8`、`100.64.0.0/10`；
2. `♻️ ALL` 自动测速分组排除 `HomeWG` 节点；
3. `[Proxy Group]` 新增 `HomeWG-Node` 与 `🏠 Home`；
4. `[Rule]` 顶部注入 `192.168.3.0/24`、`10.66.66.0/24` 走 `🏠 Home`，其后全部 `RULE-SET` / `DOMAIN-SET` 统一指向本仓库 `rule/*.list`（含 AI、广告、游戏下载直连、主流海外应用、流媒体及国内外域名/IP，超大纯域名表采用 `DOMAIN-SET` 节省 iOS 内存）。

## 同步方式

- **自动同步**：GitHub Actions 每天凌晨 04:15（北京时间）自动拉取最新规则并重建 `rule/*.list` 与 `shadowrocket_custom.conf`，也可在 Actions 页面手动触发。
- **本地重新生成**：
  ```bash
  python3 scripts/sync_and_patch.py          # 拉取 MetaCubeX 规则并重打补丁
  python3 scripts/sync_and_patch.py --sync   # 同时拉取上游 shadowrocket_basic.conf 骨架
  ```
