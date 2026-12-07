#!/usr/bin/env python3
"""Sync rule/ and shadowrocket_basic.conf from upstream, build rule/AI.list, and generate shadowrocket_custom.conf."""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import tempfile
import urllib.request
from pathlib import Path

UPSTREAM_REPO = "https://github.com/deezertidal/shadowrocket-rules.git"
OWN_RAW_BASE = "https://raw.githubusercontent.com/zacharykka/shadowrocket-rules/main"
UPSTREAM_AI_URL = "https://raw.githubusercontent.com/deezertidal/shadowrocket-rules/main/js/ai.list"
OWN_AI_URL = f"{OWN_RAW_BASE}/rule/AI.list"

AI_RULE_SOURCES = [
    "https://raw.githubusercontent.com/MetaCubeX/meta-rules-dat/meta/geo/geosite/category-ai-!cn.list",
    "https://raw.githubusercontent.com/MetaCubeX/meta-rules-dat/meta/geo/geosite/apple-intelligence.list",
]

ROOT = Path(__file__).resolve().parent.parent
BASE_CONF = ROOT / "shadowrocket_basic.conf"
CUSTOM_CONF = ROOT / "shadowrocket_custom.conf"
RULE_DIR = ROOT / "rule"
AI_RULE_FILE = RULE_DIR / "AI.list"

# --- Customization settings (edit here as needed) ---
WG_NODE_KEYWORD = "HomeWG"
REMOVE_FROM_SKIP_PROXY = {"192.168.0.0/16", "10.0.0.0/8"}
REMOVE_FROM_TUN_EXCLUDED = {"192.168.0.0/16", "10.0.0.0/8", "100.64.0.0/10"}

EXTRA_PROXY_GROUPS = [
    f"HomeWG-Node = select,policy-regex-filter={WG_NODE_KEYWORD}",
    "🏠 Home = select,HomeWG-Node,TAILSCALE,🌐 全球直连,select=0",
]

EXTRA_TOP_RULES = [
    "# --- Custom Home / WireGuard / LAN rules ---",
    "IP-CIDR,192.168.3.0/24,🏠 Home,no-resolve",
    "IP-CIDR,10.66.66.0/24,🏠 Home,no-resolve",
]


def sync_from_upstream() -> None:
    """Sparse-checkout ONLY rule/ and shadowrocket_basic.conf from upstream."""
    with tempfile.TemporaryDirectory(prefix="sr-upstream-") as tmp:
        tmp_dir = Path(tmp) / "upstream"
        subprocess.run(
            ["git", "clone", "--depth=1", "--filter=blob:none", "--no-checkout", UPSTREAM_REPO, str(tmp_dir)],
            check=True,
        )
        subprocess.run(["git", "sparse-checkout", "init", "--no-cone"], cwd=tmp_dir, check=True)
        subprocess.run(
            ["git", "sparse-checkout", "set", "/rule/", "/shadowrocket_basic.conf"],
            cwd=tmp_dir,
            check=True,
        )
        subprocess.run(["git", "checkout"], cwd=tmp_dir, check=True)

        upstream_conf = tmp_dir / "shadowrocket_basic.conf"
        upstream_rule = tmp_dir / "rule"
        if not upstream_conf.is_file() or not upstream_rule.is_dir():
            raise RuntimeError("Upstream checkout missing shadowrocket_basic.conf or rule/")

        shutil.copy2(upstream_conf, BASE_CONF)
        if RULE_DIR.exists():
            shutil.rmtree(RULE_DIR)
        shutil.copytree(upstream_rule, RULE_DIR)


def fetch_and_build_ai_list() -> None:
    """Fetch v2fly/MetaCubeX AI geosite lists and convert them to Shadowrocket RULE-SET format."""
    rules: list[str] = []
    seen: set[str] = set()

    for url in AI_RULE_SOURCES:
        req = urllib.request.Request(url, headers={"User-Agent": "shadowrocket-rules-sync/1.0"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            text = resp.read().decode("utf-8")

        for raw_line in text.splitlines():
            entry = raw_line.strip()
            if not entry or entry.startswith("#"):
                continue
            if entry.startswith("+."):
                rule = f"DOMAIN-SUFFIX,{entry[2:]}"
            elif entry.startswith("."):
                rule = f"DOMAIN-SUFFIX,{entry[1:]}"
            elif "*" in entry or "/" in entry:
                # Skip unsupported wildcard/regex entries if upstream ever introduces them
                continue
            else:
                rule = f"DOMAIN,{entry}"

            if rule not in seen:
                seen.add(rule)
                rules.append(rule)

    if len(rules) < 50:
        raise RuntimeError(f"Unexpectedly small AI ruleset ({len(rules)} rules); aborting update")

    RULE_DIR.mkdir(parents=True, exist_ok=True)
    header = [
        "# Auto-generated Shadowrocket AI RULE-SET",
        "# Sources: MetaCubeX/meta-rules-dat (geosite:category-ai-!cn + geosite:apple-intelligence)",
        f"# Total rules: {len(rules)}",
        "",
    ]
    AI_RULE_FILE.write_text("\n".join(header + rules) + "\n", encoding="utf-8")
    print(f"Generated {AI_RULE_FILE} ({len(rules)} rules)")


def filter_csv_line(line: str, key: str, remove_items: set[str], sep: str) -> str:
    prefix, raw_val = line.split("=", 1)
    assert prefix.strip() == key
    items = [item.strip() for item in raw_val.split(",") if item.strip()]
    kept = [item for item in items if item not in remove_items]
    return f"{key} = {sep.join(kept)}"


def patch_config(content: str) -> str:
    lines = content.splitlines()
    out: list[str] = []

    found_skip_proxy = False
    found_tun_excluded = False
    found_all_group = False
    found_direct_group = False
    found_rule_section = False
    found_ai_ruleset = False

    for line in lines:
        stripped = line.strip()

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

        if stripped == "[Rule]":
            found_rule_section = True
            out.append(line)
            out.extend(EXTRA_TOP_RULES)
            out.append("")
            continue

        if UPSTREAM_AI_URL in line:
            found_ai_ruleset = True
            out.append(line.replace(UPSTREAM_AI_URL, OWN_AI_URL))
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
            ("AI RULE-SET", found_ai_ruleset),
        ]
        if not ok
    ]
    if missing:
        raise RuntimeError(f"Upstream format changed; missing expected anchors: {', '.join(missing)}")

    header = "# Auto-generated from shadowrocket_basic.conf by scripts/sync_and_patch.py\n"
    return header + "\n".join(out) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sync", action="store_true", help="Pull latest rule/ and shadowrocket_basic.conf from upstream first")
    parser.add_argument("--skip-ai-fetch", action="store_true", help="Skip fetching remote AI geosite lists")
    args = parser.parse_args()

    if args.sync:
        sync_from_upstream()

    if not args.skip_ai_fetch or not AI_RULE_FILE.is_file():
        fetch_and_build_ai_list()

    if not BASE_CONF.is_file():
        raise FileNotFoundError(f"Base config not found: {BASE_CONF}")

    patched = patch_config(BASE_CONF.read_text(encoding="utf-8"))
    CUSTOM_CONF.write_text(patched, encoding="utf-8")
    print(f"Generated {CUSTOM_CONF} ({len(patched)} bytes)")


if __name__ == "__main__":
    main()
