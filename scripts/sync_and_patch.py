#!/usr/bin/env python3
"""Sync shadowrocket_basic.conf skeleton, build self-hosted Shadowrocket rules from MetaCubeX/meta-rules-dat, and generate shadowrocket_custom.conf."""

from __future__ import annotations

import argparse
import concurrent.futures
import ipaddress
import re
import shutil
import subprocess
import tempfile
import urllib.request
from pathlib import Path

UPSTREAM_REPO = "https://github.com/deezertidal/shadowrocket-rules.git"
OWN_RAW_BASE = "https://raw.githubusercontent.com/zacharykka/shadowrocket-rules/main"
GEOSITE_BASE = "https://raw.githubusercontent.com/MetaCubeX/meta-rules-dat/meta/geo/geosite"
GEOIP_BASE = "https://raw.githubusercontent.com/MetaCubeX/meta-rules-dat/meta/geo/geoip"

ROOT = Path(__file__).resolve().parent.parent
BASE_CONF = ROOT / "shadowrocket_basic.conf"
CUSTOM_CONF = ROOT / "shadowrocket_custom.conf"
RULE_DIR = ROOT / "rule"

# --- Customization settings ---
WG_NODE_KEYWORD = "HomeWG"
REMOVE_FROM_SKIP_PROXY = {"192.168.0.0/16", "10.0.0.0/8"}
REMOVE_FROM_TUN_EXCLUDED = {"192.168.0.0/16", "10.0.0.0/8", "100.64.0.0/10"}

EXTRA_PROXY_GROUPS = [
    f"HomeWG-Node = select,policy-regex-filter={WG_NODE_KEYWORD}",
    "🏠 Home = select,HomeWG-Node,TAILSCALE,🌐 全球直连,select=0",
]

# Rule definitions: (output_filename, format["ruleset"|"domainset"], target_policy, sources[(kind, name)])
# Evaluated top-to-bottom in [Rule]
RULE_SPECS: list[tuple[str, str, str, list[tuple[str, str]]]] = [
    ("AI.list", "ruleset", "🤖️ 人工智能", [("site", "category-ai-!cn.list"), ("site", "apple-intelligence.list")]),
    ("LAN.list", "ruleset", "🌐 全球直连", [("site", "private.list"), ("ip", "private.list")]),
    ("Advertising.list", "ruleset", "REJECT", [("site", "category-ads-all.list")]),
    ("Microsoft.list", "ruleset", "Ⓜ️ 微软服务", [("site", "microsoft.list")]),
    ("Apple.list", "ruleset", "🍎 苹果服务", [("site", "apple.list")]),
    ("Telegram.list", "ruleset", "📲 Telegram", [("site", "telegram.list"), ("ip", "telegram.list")]),
    ("Weibo.list", "ruleset", "🍟 新浪微博", [("site", "sina.list")]),
    ("Twitter.list", "ruleset", "📄 Twitter", [("site", "twitter.list"), ("ip", "twitter.list")]),
    ("GameDownload.list", "ruleset", "🌐 全球直连", [("site", "category-game-platforms-download.list")]),
    (
        "Games.list",
        "ruleset",
        "🎮 游戏平台",
        [
            ("site", "category-games-!cn.list"),
            ("site", "steam.list"),
            ("site", "playstation.list"),
            ("site", "epicgames.list"),
            ("site", "nintendo.list"),
            ("site", "blizzard.list"),
            ("site", "ubisoft.list"),
        ],
    ),
    ("Spotify.list", "ruleset", "🎻 Spotify", [("site", "spotify.list")]),
    ("PayPal.list", "ruleset", "🪙 Paypal", [("site", "paypal.list")]),
    ("Facebook.list", "ruleset", "👤 Facebook", [("site", "facebook.list"), ("ip", "facebook.list")]),
    ("Reddit.list", "ruleset", "📖 Reddit", [("site", "reddit.list")]),
    ("Discord.list", "ruleset", "🐦 Discord", [("site", "discord.list")]),
    ("YouTube.list", "ruleset", "📹 YouTube", [("site", "youtube.list")]),
    ("Netflix.list", "ruleset", "🎥 Netflix", [("site", "netflix.list"), ("ip", "netflix.list")]),
    ("Disney.list", "ruleset", "🎬 Disney+", [("site", "disney.list")]),
    ("BiliBili.list", "ruleset", "📽 哔哩哔哩", [("site", "bilibili.list")]),
    ("ChinaMedia.list", "ruleset", "🍔 国内媒体", [("site", "iqiyi.list"), ("site", "youku.list"), ("site", "douyu.list")]),
    (
        "ForeignMedia.list",
        "ruleset",
        "🍿 国外媒体",
        [
            ("site", "twitch.list"),
            ("site", "tiktok.list"),
            ("site", "hbo.list"),
            ("site", "primevideo.list"),
            ("site", "bahamut.list"),
        ],
    ),
    ("Google.list", "ruleset", "🚀 策略选择", [("site", "google.list")]),
    # Large pure-domain lists use compact DOMAIN-SET format to minimize iOS NetworkExtension RAM usage
    ("Proxy_Domain.list", "domainset", "🚀 策略选择", [("site", "geolocation-!cn.list")]),
    ("China_Domain.list", "domainset", "🌐 全球直连", [("site", "cn.list")]),
    ("ChinaIP.list", "ruleset", "🌐 全球直连", [("ip", "cn.list")]),
]


def sync_base_conf_from_upstream() -> None:
    """Sparse-checkout ONLY shadowrocket_basic.conf from upstream."""
    with tempfile.TemporaryDirectory(prefix="sr-upstream-") as tmp:
        tmp_dir = Path(tmp) / "upstream"
        subprocess.run(
            ["git", "clone", "--depth=1", "--filter=blob:none", "--no-checkout", UPSTREAM_REPO, str(tmp_dir)],
            check=True,
        )
        subprocess.run(["git", "sparse-checkout", "init", "--no-cone"], cwd=tmp_dir, check=True)
        subprocess.run(["git", "sparse-checkout", "set", "/shadowrocket_basic.conf"], cwd=tmp_dir, check=True)
        subprocess.run(["git", "checkout"], cwd=tmp_dir, check=True)

        upstream_conf = tmp_dir / "shadowrocket_basic.conf"
        if not upstream_conf.is_file():
            raise RuntimeError("Upstream checkout missing shadowrocket_basic.conf")
        shutil.copy2(upstream_conf, BASE_CONF)


def fetch_url(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "shadowrocket-rules-sync/2.0"})
    with urllib.request.urlopen(req, timeout=25) as resp:
        return resp.read().decode("utf-8")


def convert_entry(kind: str, entry: str, fmt: str) -> str | None:
    if kind == "site":
        if "*" in entry or "/" in entry:
            return None
        if fmt == "domainset":
            if entry.startswith("+."):
                return f".{entry[2:]}"
            return entry
        # ruleset format
        if entry.startswith("+."):
            return f"DOMAIN-SUFFIX,{entry[2:]}"
        if entry.startswith("."):
            return f"DOMAIN-SUFFIX,{entry[1:]}"
        return f"DOMAIN,{entry}"

    if kind == "ip":
        if fmt != "ruleset":
            raise ValueError("IP sources require ruleset format")
        net = ipaddress.ip_network(entry, strict=False)
        rule_type = "IP-CIDR6" if net.version == 6 else "IP-CIDR"
        return f"{rule_type},{net.with_prefixlen},no-resolve"

    raise ValueError(f"Unknown source kind: {kind}")


def build_all_rules() -> None:
    """Fetch all MetaCubeX geosite/geoip sources in parallel and write clean rule/*.list files."""
    unique_sources: list[tuple[str, str]] = []
    seen_src: set[tuple[str, str]] = set()
    for _, _, _, sources in RULE_SPECS:
        for src in sources:
            if src not in seen_src:
                seen_src.add(src)
                unique_sources.append(src)

    def _download(src: tuple[str, str]) -> tuple[tuple[str, str], str]:
        kind, name = src
        url = f"{GEOSITE_BASE if kind == 'site' else GEOIP_BASE}/{name}"
        return src, fetch_url(url)

    downloaded: dict[tuple[str, str], str] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as ex:
        for src, text in ex.map(_download, unique_sources):
            downloaded[src] = text

    if RULE_DIR.exists():
        shutil.rmtree(RULE_DIR)
    RULE_DIR.mkdir(parents=True, exist_ok=True)

    total_files = 0
    for filename, fmt, _, sources in RULE_SPECS:
        entries: list[str] = []
        seen_entries: set[str] = set()
        for kind, name in sources:
            for raw in downloaded[(kind, name)].splitlines():
                line = raw.strip()
                if not line or line.startswith("#"):
                    continue
                converted = convert_entry(kind, line, fmt)
                if converted and converted not in seen_entries:
                    seen_entries.add(converted)
                    entries.append(converted)

        if not entries:
            raise RuntimeError(f"Generated empty ruleset for {filename}")

        src_desc = ", ".join(f"{'geosite' if k == 'site' else 'geoip'}:{n}" for k, n in sources)
        header = [
            f"# Auto-generated Shadowrocket {fmt.upper()}: {filename}",
            f"# Sources: MetaCubeX/meta-rules-dat ({src_desc})",
            f"# Total entries: {len(entries)}",
            "",
        ]
        (RULE_DIR / filename).write_text("\n".join(header + entries) + "\n", encoding="utf-8")
        total_files += 1

    print(f"Built {total_files} rule files in {RULE_DIR}")


def filter_csv_line(line: str, key: str, remove_items: set[str], sep: str) -> str:
    prefix, raw_val = line.split("=", 1)
    assert prefix.strip() == key
    items = [item.strip() for item in raw_val.split(",") if item.strip()]
    kept = [item for item in items if item not in remove_items]
    return f"{key} = {sep.join(kept)}"


def build_rule_section() -> list[str]:
    lines = [
        "[Rule]",
        "# --- Custom Home / WireGuard / LAN rules ---",
        "IP-CIDR,192.168.3.0/24,🏠 Home,no-resolve",
        "IP-CIDR,10.66.66.0/24,🏠 Home,no-resolve",
        "",
        "# --- Self-hosted MetaCubeX/v2fly rulesets ---",
    ]
    for filename, fmt, policy, _ in RULE_SPECS:
        directive = "DOMAIN-SET" if fmt == "domainset" else "RULE-SET"
        lines.append(f"{directive},{OWN_RAW_BASE}/rule/{filename},{policy}")
    lines.extend(
        [
            "GEOIP,CN,🌐 全球直连",
            "FINAL,🚀 策略选择",
        ]
    )
    return lines


def patch_config(content: str) -> str:
    lines = content.splitlines()
    out: list[str] = []

    found_skip_proxy = False
    found_tun_excluded = False
    found_all_group = False
    found_direct_group = False
    found_rule_section = False
    in_rule_section = False

    for line in lines:
        stripped = line.strip()

        if stripped == "[Rule]":
            found_rule_section = True
            in_rule_section = True
            out.extend(build_rule_section())
            out.append("")
            continue

        if in_rule_section:
            if stripped.startswith("[") and stripped.endswith("]"):
                in_rule_section = False
                out.append(line)
            continue

        if stripped.startswith("skip-proxy =") or stripped.startswith("skip-proxy="):
            found_skip_proxy = True
            out.append(filter_csv_line(line, "skip-proxy", REMOVE_FROM_SKIP_PROXY, ","))
            continue

        if stripped.startswith("tun-excluded-routes =") or stripped.startswith("tun-excluded-routes="):
            found_tun_excluded = True
            out.append(filter_csv_line(line, "tun-excluded-routes", REMOVE_FROM_TUN_EXCLUDED, ", "))
            continue

        if stripped.startswith("♻️ ALL =") and "policy-regex-filter=.*" in line:
            found_all_group = True
            out.append(
                line.replace(
                    "policy-regex-filter=.*",
                    f"policy-regex-filter=^(?!.*{re.escape(WG_NODE_KEYWORD)}).*$",
                )
            )
            continue

        if stripped == "🌐 全球直连 = select, DIRECT":
            found_direct_group = True
            out.append(line)
            out.extend(EXTRA_PROXY_GROUPS)
            continue

        out.append(line)

    missing = [
        name
        for name, ok in [
            ("skip-proxy", found_skip_proxy),
            ("tun-excluded-routes", found_tun_excluded),
            ("♻️ ALL", found_all_group),
            ("🌐 全球直连", found_direct_group),
            ("[Rule]", found_rule_section),
        ]
        if not ok
    ]
    if missing:
        raise RuntimeError(f"Upstream format changed; missing expected anchors: {', '.join(missing)}")

    header = "# Auto-generated from shadowrocket_basic.conf + MetaCubeX/meta-rules-dat by scripts/sync_and_patch.py\n"
    return header + "\n".join(out) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sync", action="store_true", help="Pull latest shadowrocket_basic.conf skeleton from upstream first")
    parser.add_argument("--skip-rules-fetch", action="store_true", help="Skip fetching remote MetaCubeX rule lists")
    args = parser.parse_args()

    if args.sync:
        sync_base_conf_from_upstream()

    if not args.skip_rules_fetch:
        build_all_rules()

    if not BASE_CONF.is_file():
        raise FileNotFoundError(f"Base config not found: {BASE_CONF}")

    patched = patch_config(BASE_CONF.read_text(encoding="utf-8"))
    CUSTOM_CONF.write_text(patched, encoding="utf-8")
    print(f"Generated {CUSTOM_CONF} ({len(patched)} bytes)")


if __name__ == "__main__":
    main()
