#!/usr/bin/env python3
"""手元の `claude plugin validate` が manifest のキーをどう扱うかを、試験用の marketplace で確かめ直す。

    python3 probe_cli_spec.py [--json] [--keep] [--timeout <秒>]

仕様リファレンス (checking-plugin-manifest-spec skill の references/) の記述は、確認した CLI の版の
時点のもの。CLI が上がって記述が古くなっていないかを、利用者が自分の環境で確かめるために使う。

一時ディレクトリに次の場面の marketplace / plugin を 1 つずつ作り、marketplace root を validate する
(marketplace の validate は、entry が指す plugin.json も検査する):

- known-keys: docs にある任意のキー (top-level と entry) を並べる → キーごとに「何も出ない / 指摘あり」
- unknown-keys: 未知のキーを top-level・entry・plugin.json に 1 つずつ置く → warning か error か
- version-mismatch: entry と plugin.json の version が違う
- version-equal: entry と plugin.json の version が同じ
- version-entry-only: version を entry にだけ書き、plugin.json に書かない
- relevance-bad-type: entry の relevance に object でない値を入れる
- reserved-<name>: 予約名の一部で marketplace を作る (validate が予約名をどこまで見るか)
- plugin-name-<name>: Anthropic 自身の plugin と見間違えうる plugin 名 (接頭辞 / `official` と隣り合う・離れている /
  語として含む / 語の一部に含むだけ / ハイフンを除くと予約名や接頭辞になる)

ファイルを書くのは一時ディレクトリの中だけ (終わったら消す。`--keep` で残す)。
validate は manifest を読むだけで、install はしない。

注意: validate が何も言わないことは、その設定が実行時に効く根拠にならない (未知のキーも load 時は
無視されるだけで、効くかどうかは実際に起動して確かめる)。

exit 0 = 全場面を validate した、2 = `claude` が無い。
"""
from __future__ import annotations

import argparse
import copy
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import kit_common

DEFAULT_TIMEOUT = 60

_BASE_PLUGIN = {
    "name": "probe-plugin",
    "version": "0.1.0",
    "description": "probe 用の plugin",
    "author": {"name": "probe"},
    "license": "MIT",
}

_BASE_ENTRY = {"name": "probe-plugin", "source": "./plugins/probe-plugin", "description": "probe 用の plugin"}

_BASE_MARKETPLACE = {
    "name": "cli-spec-probe",
    "owner": {"name": "probe"},
    "metadata": {"description": "probe 用の marketplace"},
    "plugins": [],
}

# known-keys で並べるキー。値は docs の型に合わせた最小のもの。
KNOWN_TOP = {
    "$schema": "https://example.invalid/marketplace.schema.json",
    "description": "top-level の description",
    "version": "1.0.0",
    "allowCrossMarketplaceDependenciesOn": [],
    "forceRemoveDeletedPlugins": False,
    "renames": {"old-probe-plugin": "probe-plugin"},
}
KNOWN_OWNER = {"email": "probe@example.invalid", "url": "https://example.invalid"}
KNOWN_ENTRY = {
    "displayName": "Probe Plugin",
    "author": {"name": "probe"},
    "homepage": "https://example.invalid",
    "repository": "https://example.invalid/repo",
    "license": "MIT",
    "keywords": ["probe"],
    "category": "development",
    "tags": ["probe"],
    "strict": True,
    "defaultEnabled": True,
    "engines": {"claude-code": ">=2.0.0"},
    "metadata": {"note": "free form"},
}

RESERVED_SAMPLES = ("inline", "claude-plugins-official", "first-party-plugins", "healthcare", "claudeai-foo", "constructor")
# plugin 名の予約: 接頭辞 / official と隣り合う / official と離れている / 語として含む / 語の一部に含むだけ
PLUGIN_NAME_SAMPLES = ("claude-helper", "my-claude-official", "official-x-claude", "my-claude-notes", "claudenotes",
                       # ハイフンを除いた形でも照合される (2.1.337 で確認)
                       "claudecode", "clau-de", "claudeofficial", "ccplugin-kit")


def _scenarios() -> list[dict]:
    """場面ごとに (名前, 説明, marketplace.json, plugin.json, 見る key) を作る。"""
    out: list[dict] = []

    mp = copy.deepcopy(_BASE_MARKETPLACE)
    mp.update(copy.deepcopy(KNOWN_TOP))
    mp["owner"].update(KNOWN_OWNER)
    entry = {**_BASE_ENTRY, **copy.deepcopy(KNOWN_ENTRY)}
    mp["plugins"] = [entry]
    keys = [*KNOWN_TOP, *(f"owner.{k}" for k in KNOWN_OWNER), *(f"plugins[0].{k}" for k in KNOWN_ENTRY)]
    out.append({"name": "known-keys", "about": "docs にある任意のキー", "marketplace": mp, "plugin": _BASE_PLUGIN, "keys": keys})

    mp = copy.deepcopy(_BASE_MARKETPLACE)
    mp["bogusTop"] = 1
    mp["plugins"] = [{**_BASE_ENTRY, "bogusEntry": 1}]
    out.append(
        {
            "name": "unknown-keys",
            "about": "未知のキー (top-level / entry / plugin.json)",
            "marketplace": mp,
            "plugin": {**_BASE_PLUGIN, "bogusPlugin": 1},
            "keys": ["bogusTop", "plugins[0].bogusEntry", "plugins[0] plugin.json → bogusPlugin"],
        }
    )

    for name, about, entry_version, plugin_version in (
        ("version-mismatch", "entry と plugin.json の version が違う", "0.2.0", "0.1.0"),
        ("version-equal", "entry と plugin.json の version が同じ", "0.1.0", "0.1.0"),
        ("version-entry-only", "version を entry にだけ書く", "0.1.0", None),
    ):
        mp = copy.deepcopy(_BASE_MARKETPLACE)
        mp["plugins"] = [{**_BASE_ENTRY, "version": entry_version}]
        plugin = {k: v for k, v in _BASE_PLUGIN.items() if k != "version"}
        if plugin_version is not None:
            plugin["version"] = plugin_version
        out.append({"name": name, "about": about, "marketplace": mp, "plugin": plugin, "keys": []})

    mp = copy.deepcopy(_BASE_MARKETPLACE)
    mp["plugins"] = [{**_BASE_ENTRY, "relevance": 1}]
    out.append({"name": "relevance-bad-type", "about": "entry の relevance が object でない", "marketplace": mp, "plugin": _BASE_PLUGIN, "keys": ["plugins[0].relevance"]})

    for reserved in RESERVED_SAMPLES:
        mp = copy.deepcopy(_BASE_MARKETPLACE)
        mp["name"] = reserved
        mp["plugins"] = [dict(_BASE_ENTRY)]
        out.append({"name": f"reserved-{reserved}", "about": f"予約名 {reserved!r} の marketplace", "marketplace": mp, "plugin": _BASE_PLUGIN, "keys": []})

    for plugin_name in PLUGIN_NAME_SAMPLES:
        mp = copy.deepcopy(_BASE_MARKETPLACE)
        mp["plugins"] = [{**_BASE_ENTRY, "name": plugin_name}]
        out.append(
            {
                "name": f"plugin-name-{plugin_name}",
                "about": f"plugin 名 {plugin_name!r}",
                "marketplace": mp,
                "plugin": {**_BASE_PLUGIN, "name": plugin_name},
                "keys": [],
            }
        )
    return out


def _write_fixture(base: Path, scenario: dict) -> Path:
    root = base / scenario["name"]
    plugin_dir = root / "plugins" / "probe-plugin"
    writer = kit_common.Writer(base)
    writer.write_json(root / ".claude-plugin" / "marketplace.json", scenario["marketplace"])
    writer.write_json(plugin_dir / ".claude-plugin" / "plugin.json", scenario["plugin"])
    readme = "# probe-plugin\n\nprobe_cli_spec.py が作った試験用の plugin。\n\n```\n/plugin install probe-plugin@cli-spec-probe\n```\n"
    writer.write_text(plugin_dir / "README.md", readme)
    return root


def _key_status(key: str, findings: list[dict[str, str]]) -> list[dict[str, str]]:
    """その key を指す指摘 (path が key と一致するか、key の下を指すもの)。"""
    return [f for f in findings if f["path"] == key or f["path"].startswith(key + ".") or f["path"].startswith(key + "[")]


def run_scenario(claude: str, base: Path, scenario: dict, timeout: float) -> dict:
    root = _write_fixture(base, scenario)
    try:
        proc = subprocess.run(
            [claude, "plugin", "validate", str(root)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            stdin=subprocess.DEVNULL,
            timeout=timeout,
        )
        code, output = proc.returncode, (proc.stdout or "") + (proc.stderr or "")
    except subprocess.TimeoutExpired:
        code, output = 124, f"(validate が {timeout:g} 秒で終わらなかった)"
    stripped = kit_common.strip_directory_checks(output)
    # 一時ディレクトリの絶対パスは環境ごとに違うので、結果からは落とす
    stripped = stripped.replace(str(root), "<fixture>")
    findings = kit_common.parse_findings(stripped)
    result = {
        "name": scenario["name"],
        "about": scenario["about"],
        "exit_code": code,
        "level": kit_common.classify_validate(code, stripped),
        "findings": findings,
        "keys": {key: _key_status(key, findings) for key in scenario["keys"]},
    }
    if not findings and result["level"] != "ok":
        # 見出しの形が変わって項目を読めなかった。生の出力を残して人が読めるようにする
        result["raw"] = stripped
    return result


def _cli_version(claude: str, timeout: float) -> str:
    try:
        proc = subprocess.run([claude, "--version"], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return "(取得できなかった)"
    return (proc.stdout or proc.stderr).strip() or "(空)"


def _print_text(version: str, results: list[dict]) -> None:
    print(f"claude --version: {version}")
    for r in results:
        print(f"\n[{r['name']}] {r['about']} — 判定: {r['level']} (exit {r['exit_code']})")
        if r["keys"]:
            quiet = [k for k, v in r["keys"].items() if not v]
            noisy = {k: v for k, v in r["keys"].items() if v}
            if quiet:
                print(f"  何も出ない: {', '.join(quiet)}")
            for key, items in noisy.items():
                for f in items:
                    print(f"  {f['level']}: {key}: {f['message']}")
            others = [f for f in r["findings"] if not any(f in v for v in r["keys"].values())]
        else:
            others = r["findings"]
        for f in others:
            print(f"  {f['level']}: {f['path']}: {f['message']}")
        if not r["findings"] and not r["keys"]:
            print("  指摘なし")
        if "raw" in r:
            print("  (項目を読み取れなかった。validate の出力:)")
            for line in r["raw"].splitlines():
                print(f"    {line}")
    print(
        "\n読み方: validate が何も言わないことは、その設定が実行時に効く根拠にならない。"
        "予約名は validate が網羅しない。仕様リファレンスの記述と食い違ったら、この結果を信じる。"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="claude plugin validate の manifest の扱いを確かめ直す")
    parser.add_argument("--json", action="store_true", help="JSON で出す")
    parser.add_argument("--keep", action="store_true", help="試験用のディレクトリを消さずに残す")
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT, help=f"1 回の validate の制限秒数 (既定: {DEFAULT_TIMEOUT})")
    args = parser.parse_args(argv)

    claude = shutil.which("claude")
    if claude is None:
        print("ERROR: claude コマンドが PATH に無い", file=sys.stderr)
        return 2
    base = Path(tempfile.mkdtemp(prefix="cc-devtool-probe-"))
    try:
        results = [run_scenario(claude, base, s, args.timeout) for s in _scenarios()]
        version = _cli_version(claude, args.timeout)
    finally:
        if args.keep:
            print(f"試験用のディレクトリを残した: {base}", file=sys.stderr)
        else:
            shutil.rmtree(base, ignore_errors=True)
    if args.json:
        print(json.dumps({"claude_version": version, "results": results}, ensure_ascii=False, indent=2))
    else:
        _print_text(version, results)
    return 0


if __name__ == "__main__":
    sys.exit(main())
