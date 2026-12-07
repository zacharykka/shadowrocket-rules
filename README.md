# shadowrocket-rules

个人全自托管、自动更新的 Shadowrocket 规则仓库：[`shadowrocket_custom.conf`](shadowrocket_custom.conf) 独立维护，所有分流规则集均由 [`MetaCubeX/meta-rules-dat`](https://github.com/MetaCubeX/meta-rules-dat)（`v2fly/domain-list-community` + GeoIP 日更源）自动转换为小火箭标准格式并托管在本仓库 `rule/` 目录下。

## 小火箭订阅链接

```text
https://raw.githubusercontent.com/zacharykka/shadowrocket-rules/main/shadowrocket_custom.conf
```

## 结构说明

- **`shadowrocket_custom.conf`**：独立维护的主配置文件，直接修改 `[General]`、`[Proxy Group]`、`[Rule]`、`[URL Rewrite]`、`[MITM]` 即可，不会被自动任务覆盖。
- **`rule/*.list`**：由 [`scripts/sync_rules.py`](scripts/sync_rules.py) 自动生成，涵盖 AI、广告、游戏下载直连、主流海外应用、流媒体及国内外域名/IP；超大纯域名表（`Proxy_Domain.list`、`China_Domain.list`）采用 `DOMAIN-SET` 格式以节省 iOS 内存。

## 同步与校验

- **自动更新**：GitHub Actions 每天凌晨 04:15（北京时间）自动拉取最新 `MetaCubeX/meta-rules-dat` 重建 `rule/*.list`，并在每次修改 `shadowrocket_custom.conf` 或 `scripts/sync_rules.py` 时自动校验策略组和规则引用；也可在 Actions 页面手动触发。
- **本地运行**：
  ```bash
  python3 scripts/sync_rules.py                  # 拉取最新规则并校验配置
  python3 scripts/sync_rules.py --validate-only  # 仅校验本地配置与规则格式
  ```
