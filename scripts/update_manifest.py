#!/usr/bin/env python3
"""Add newly published plugin releases to the Jellyfin repository manifest."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from urllib.request import Request, urlopen

PLUGIN_REPOSITORIES = {
    "8c6f0a52-3b5e-4d8a-9a3e-6a1f2b7c4d10": "HomeFusion",
    "8ab79914-1be0-4f4a-92aa-25ecf5ecad16": "StudioHubs",
    "60f798d5-340e-47bc-b618-50a1a040d454": "DailySpotlight",
    "8e50e629-69b9-4cd0-9917-6716e0d78ca5": "JellyfinEnhancedSearch",
}
ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = ROOT / "manifest.json"


def request_bytes(url: str, token: str | None = None) -> bytes:
    headers = {"User-Agent": "JellyfinPluginManifestUpdater"}
    if token:
        headers.update(
            {
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {token}",
                "X-GitHub-Api-Version": "2022-11-28",
            }
        )
    request = Request(url, headers=headers)
    with urlopen(request, timeout=60) as response:
        return response.read()


def get_releases(repository: str, token: str | None) -> list[dict]:
    releases = []
    page = 1
    while True:
        url = (
            f"https://api.github.com/repos/MFerretti27/{repository}/releases"
            f"?per_page=100&page={page}"
        )
        batch = json.loads(request_bytes(url, token))
        if not isinstance(batch, list):
            raise ValueError(f"GitHub returned an invalid release list for {repository}")
        releases.extend(batch)
        if len(batch) < 100:
            return releases
        page += 1


def version_from_tag(tag: str) -> str:
    version = tag.removeprefix("v")
    if not re.fullmatch(r"\d+\.\d+\.\d+(?:\.\d+)?", version):
        raise ValueError(f"Release tag {tag!r} is not a numeric plugin version")
    if version.count(".") == 2:
        version += ".0"
    return version


def get_release_manifest(
    release: dict, plugin_guid: str, version: str
) -> dict | None:
    assets = release.get("assets", [])
    manifest_assets = [asset for asset in assets if asset.get("name") == "manifest.json"]
    if not manifest_assets:
        return None
    if len(manifest_assets) != 1:
        raise ValueError(f"Release {release['tag_name']} has multiple manifest.json assets")

    release_manifest = json.loads(request_bytes(manifest_assets[0]["browser_download_url"]))
    if not isinstance(release_manifest, list):
        raise ValueError(f"Release manifest for {release['tag_name']} is not a list")
    plugins = [plugin for plugin in release_manifest if plugin.get("guid") == plugin_guid]
    if len(plugins) != 1:
        raise ValueError(f"Release manifest for {release['tag_name']} has no unique plugin entry")
    versions = [
        item for item in plugins[0].get("versions", []) if item.get("version") == version
    ]
    if len(versions) != 1:
        raise ValueError(f"Release manifest for {release['tag_name']} has no unique {version} entry")
    return {"plugin": plugins[0], "version": versions[0]}


def checksum_asset(url: str) -> str:
    request = Request(
        url,
        headers={"User-Agent": "JellyfinPluginManifestUpdater"},
    )
    checksum = hashlib.md5(usedforsecurity=False)
    with urlopen(request, timeout=120) as response:
        while chunk := response.read(1024 * 1024):
            checksum.update(chunk)
    return checksum.hexdigest()


def build_version_entry(plugin: dict, release: dict, version: str) -> dict:
    release_url = release["html_url"]
    release_assets = release.get("assets", [])
    zip_assets = [
        asset for asset in release_assets if asset.get("name", "").lower().endswith(".zip")
    ]
    if len(zip_assets) != 1:
        raise ValueError(
            f"Release {release['tag_name']} must have exactly one .zip package asset; "
            f"found {len(zip_assets)}"
        )
    zip_url = zip_assets[0]["browser_download_url"]

    published_at = release.get("published_at")
    if not published_at:
        raise ValueError(f"Release {release['tag_name']} has no published_at timestamp")
    datetime.fromisoformat(published_at.replace("Z", "+00:00"))

    metadata = get_release_manifest(release, plugin["guid"], version)
    if metadata:
        release_plugin = metadata["plugin"]
        entry = metadata["version"].copy()
        if entry.get("sourceUrl") != zip_url:
            raise ValueError(
                f"Release manifest package URL does not match the ZIP asset "
                f"for {release['tag_name']}"
            )
        if not re.fullmatch(r"[a-fA-F0-9]{32}", entry.get("checksum", "")):
            raise ValueError(f"Release manifest has an invalid checksum for {version}")
        if "imageUrl" in release_plugin:
            plugin["imageUrl"] = release_plugin["imageUrl"]
        return entry

    changelog = release.get("body") or release.get("name") or f"Release {release['tag_name']}"
    return {
        "version": version,
        "changelog": f"{changelog.rstrip()}\n\n[View release on GitHub]({release_url})",
        "targetAbi": plugin["versions"][0]["targetAbi"],
        "sourceUrl": zip_url,
        "checksum": checksum_asset(zip_url),
        "timestamp": published_at,
    }


def update_manifest(token: str | None, dry_run: bool) -> int:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    if not isinstance(manifest, list):
        raise ValueError("manifest.json must contain a list of plugin entries")

    plugins = {plugin.get("guid"): plugin for plugin in manifest}
    additions: dict[str, list[tuple[str, str, dict]]] = {}
    for guid, repository in PLUGIN_REPOSITORIES.items():
        plugin = plugins.get(guid)
        if plugin is None:
            raise ValueError(f"Plugin {guid} is missing from manifest.json")
        known_versions = {entry["version"] for entry in plugin.get("versions", [])}
        new_entries = []
        releases = get_releases(repository, token)
        for release in releases:
            if release.get("draft") or release.get("prerelease"):
                continue
            version = version_from_tag(release["tag_name"])
            if version in known_versions:
                continue
            entry = build_version_entry(plugin, release, version)
            new_entries.append((release["published_at"], version, entry))
            known_versions.add(version)
        additions[guid] = sorted(new_entries, reverse=True, key=lambda item: item[0])

    added_count = 0
    for guid, new_entries in additions.items():
        plugin = plugins[guid]
        for _, version, _ in new_entries:
            print(f"Adding {plugin['name']} {version}")
        plugin["versions"] = [entry for _, _, entry in new_entries] + plugin["versions"]
        added_count += len(new_entries)

    if added_count and not dry_run:
        MANIFEST_PATH.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    elif added_count == 0:
        print("All plugin releases are already in the manifest.")
    elif dry_run:
        print(f"Dry run: found {added_count} release(s); manifest.json was not changed.")
    return added_count


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Report new releases without changing manifest.json.",
    )
    args = parser.parse_args()
    token = os.environ.get("GITHUB_TOKEN")
    try:
        update_manifest(token, args.dry_run)
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as error:
        print(f"Manifest update failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
