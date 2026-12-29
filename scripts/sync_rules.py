#!/usr/bin/env python3
"""Sync self-hosted Shadowrocket rule lists from MetaCubeX/meta-rules-dat and validate shadowrocket_custom.conf."""

from __future__ import annotations

import argparse
import concurrent.futures
import ipaddress
import re
import urllib.request
from pathlib import Path

OWN_RAW_BASE = "https://raw.githubusercontent.com/zacharykka/shadowrocket-rules/main"
GEOSITE_BASE = "https://raw.githubusercontent.com/MetaCubeX/meta-rules-dat/meta/geo/geosite"
GEOIP_BASE = "https://raw.githubusercontent.com/MetaCubeX/meta-rules-dat/meta/geo/geoip"

ROOT = Path(__file__).resolve().parent.parent
CUSTOM_CONF = ROOT / "shadowrocket_custom.conf"
RULE_DIR = ROOT / "rule"

# Rule definitions: (output_filename, format["ruleset"|"domainset"], sources[(kind, name)])
RULE_SPECS: list[tuple[str, str, list[tuple[str, str]]]] = [
    ("AI.list", "ruleset", [("site", "category-ai-!cn.list"), ("site", "apple-intelligence.list")]),
    ("LAN.list", "ruleset", [("site", "private.list"), ("ip", "private.list")]),
    ("Advertising.list", "ruleset", [("site", "category-ads-all.list")]),
    ("Microsoft.list", "ruleset", [("site", "microsoft.list")]),
    ("Apple.list", "ruleset", [("site", "apple.list")]),
    ("Telegram.list", "ruleset", [("site", "telegram.list"), ("ip", "telegram.list")]),
    ("Weibo.list", "ruleset", [("site", "sina.list")]),
    ("Twitter.list", "ruleset", [("site", "twitter.list"), ("ip", "twitter.list")]),
    ("GameDownload.list", "ruleset", [("site", "category-game-platforms-download.list")]),
    (
        "Games.list",
        "ruleset",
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
    ("Spotify.list", "ruleset", [("site", "spotify.list")]),
    ("PayPal.list", "ruleset", [("site", "paypal.list")]),
    ("Facebook.list", "ruleset", [("site", "facebook.list"), ("ip", "facebook.list")]),
    ("Reddit.list", "ruleset", [("site", "reddit.list")]),
    ("Discord.list", "ruleset", [("site", "discord.list")]),
    ("YouTube.list", "ruleset", [("site", "youtube.list")]),
    ("Netflix.list", "ruleset", [("site", "netflix.list"), ("ip", "netflix.list")]),
    ("Disney.list", "ruleset", [("site", "disney.list")]),
    ("BiliBili.list", "ruleset", [("site", "bilibili.list")]),
    ("ChinaMedia.list", "ruleset", [("site", "iqiyi.list"), ("site", "youku.list"), ("site", "douyu.list")]),
    (
        "ForeignMedia.list",
        "ruleset",
        [
            ("site", "twitch.list"),
            ("site", "tiktok.list"),
            ("site", "hbo.list"),
            ("site", "primevideo.list"),
            ("site", "bahamut.list"),
        ],
    ),
    ("Google.list", "ruleset", [("site", "google.list")]),
    # Large pure-domain lists use compact DOMAIN-SET format to minimize iOS NetworkExtension RAM usage
    ("Proxy_Domain.list", "domainset", [("site", "geolocation-!cn.list")]),
    ("China_Domain.list", "domainset", [("site", "cn.list")]),
    ("ChinaIP.list", "ruleset", [("ip", "cn.list")]),
]

RE_RULESET_LINE = re.compile(
    r"^(?:(DOMAIN|DOMAIN-SUFFIX|DOMAIN-KEYWORD),[^,\s]+|(IP-CIDR|IP-CIDR6),[^,\s]+,no-resolve)$"
)
RE_DOMAINSET_LINE = re.compile(r"^\.?[a-zA-Z0-9._-]+$")
BUILTIN_POLICIES = {"DIRECT", "REJECT", "PROXY", "TAILSCALE"}
# Exclude RFC 2544 Fake-IP pool from LAN direct rules so stale/unmapped Fake-IPs never blackhole to DIRECT
EXCLUDED_ENTRIES: dict[str, set[str]] = {
    "LAN.list": {"IP-CIDR,198.18.0.0/15,no-resolve"},
}


def fetch_url(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "shadowrocket-rules-sync/3.0"})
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
    """Fetch all MetaCubeX geosite/geoip sources in parallel and write rule/*.list atomically per file."""
    unique_sources: list[tuple[str, str]] = []
    seen_src: set[tuple[str, str]] = set()
    for _, _, sources in RULE_SPECS:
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

    rendered: dict[str, str] = {}
    for filename, fmt, sources in RULE_SPECS:
        entries: list[str] = []
        seen_entries: set[str] = set()
        excluded = EXCLUDED_ENTRIES.get(filename, set())
        for kind, name in sources:
            for raw in downloaded[(kind, name)].splitlines():
                line = raw.strip()
                if not line or line.startswith("#"):
                    continue
                converted = convert_entry(kind, line, fmt)
                if converted and converted not in excluded and converted not in seen_entries:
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
        rendered[filename] = "\n".join(header + entries) + "\n"

    RULE_DIR.mkdir(parents=True, exist_ok=True)
    expected = set(rendered.keys())
    for existing in RULE_DIR.glob("*.list"):
        if existing.name not in expected:
            existing.unlink()
    for filename, content in rendered.items():
        (RULE_DIR / filename).write_text(content, encoding="utf-8")

    print(f"Built {len(rendered)} rule files in {RULE_DIR}")


def validate_config() -> None:
    """Validate every rule/*.list format and all references/policies in shadowrocket_custom.conf."""
    if not CUSTOM_CONF.is_file():
        raise FileNotFoundError(f"Config not found: {CUSTOM_CONF}")

    spec_formats = {filename: fmt for filename, fmt, _ in RULE_SPECS}
    errors: list[str] = []

    for filename, fmt in spec_formats.items():
        path = RULE_DIR / filename
        if not path.is_file():
            errors.append(f"Missing rule file: {filename}")
            continue
        lines = [l for l in path.read_text(encoding="utf-8").splitlines() if l and not l.startswith("#")]
        if not lines:
            errors.append(f"Empty rule file: {filename}")
            continue
        pat = RE_DOMAINSET_LINE if fmt == "domainset" else RE_RULESET_LINE
        bad = [l for l in lines if not pat.match(l)]
        if bad:
            errors.append(f"Malformed lines in {filename} ({len(bad)}): {bad[:3]}")
        excluded = EXCLUDED_ENTRIES.get(filename, set())
        forbidden = [l for l in lines if l in excluded]
        if forbidden:
            errors.append(f"Forbidden entries in {filename}: {forbidden}")

    groups: set[str] = set()
    section: str | None = None
    rule_prefix = f"{OWN_RAW_BASE}/rule/"
    for lineno, raw in enumerate(CUSTOM_CONF.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line
            continue
        if section == "[Proxy Group]" and "=" in line:
            groups.add(line.split("=", 1)[0].strip())
        elif section == "[Rule]":
            parts = [p.strip() for p in line.split(",")]
            directive = parts[0]
            if directive in ("RULE-SET", "DOMAIN-SET"):
                if len(parts) < 3:
                    errors.append(f"{CUSTOM_CONF.name}:{lineno}: incomplete {directive} rule")
                    continue
                url, policy = parts[1], parts[2]
                if policy not in groups and policy not in BUILTIN_POLICIES:
                    errors.append(f"{CUSTOM_CONF.name}:{lineno}: unknown policy '{policy}'")
                if url.startswith(rule_prefix):
                    fname = url[len(rule_prefix):]
                    if not (RULE_DIR / fname).is_file():
                        errors.append(f"{CUSTOM_CONF.name}:{lineno}: referenced rule file missing '{fname}'")
                    elif fname in spec_formats:
                        expected_dir = "DOMAIN-SET" if spec_formats[fname] == "domainset" else "RULE-SET"
                        if directive != expected_dir:
                            errors.append(
                                f"{CUSTOM_CONF.name}:{lineno}: '{fname}' should use {expected_dir}, not {directive}"
                            )
            elif directive == "FINAL":
                if len(parts) < 2 or (parts[1] not in groups and parts[1] not in BUILTIN_POLICIES):
                    errors.append(f"{CUSTOM_CONF.name}:{lineno}: invalid FINAL policy")
            elif len(parts) >= 3:
                policy = parts[2]
                if policy not in groups and policy not in BUILTIN_POLICIES:
                    errors.append(f"{CUSTOM_CONF.name}:{lineno}: unknown policy '{policy}'")

    if errors:
        raise RuntimeError("Validation failed:\n  - " + "\n  - ".join(errors))

    print(f"Validated {len(spec_formats)} rule files and {CUSTOM_CONF.name} (OK)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validate-only", action="store_true", help="Skip downloading rules and only validate local files")
    args = parser.parse_args()

    if not args.validate_only:
        build_all_rules()
    validate_config()


if __name__ == "__main__":
    main()
