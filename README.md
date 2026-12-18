# MFerretti27 Jellyfin Plugin Repository

This repository provides one catalog for Jellyfin plugins published by
[MFerretti27](https://github.com/MFerretti27).

Add this repository in Jellyfin under **Dashboard → Plugins → Repositories**:

```text
https://raw.githubusercontent.com/MFerretti27/JellyfinPluginManifest/main/manifest.json
```

The catalog currently includes:

- [HomeFusion](https://github.com/MFerretti27/HomeFusion)
- [Studio Hubs](https://github.com/MFerretti27/StudioHubs)
- [DailySpotlight](https://github.com/MFerretti27/DailySpotlight)
- [Jellyfin Enhanced Search](https://github.com/MFerretti27/JellyfinEnhancedSearch)

`manifest.json` combines the plugins' published release metadata. The
**Update plugin manifest** workflow checks the plugin repositories daily and
adds published releases automatically. It can also be started manually from the
repository's **Actions** tab.
