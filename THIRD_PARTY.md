# Third-party provenance

Original project code is licensed GPL-3.0-only; full text: `LICENSE`. TF2, Mann Co., Steam and game assets belong to their respective owners. No Valve game binaries/assets are redistributed here.

| Included material | Author/project | Source revision | License |
|---|---|---|---|
| `third_party/navbot/include/**` | caxanga334 and NavBot contributors | `1b9a264b60d63932d0409d226402d8ee3a2f4054` | [GPLv3](third_party/navbot/LICENSE) |
| `third_party/randomizer/weapons.cfg`, `reskins.cfg` | FortyTwoFortyTwo and Randomizer contributors | `93a6c565464f8100edd502d2b53c01450192970f` | [GPLv3](third_party/randomizer/LICENSE) |
| `third_party/tf_econ_data/include/tf_econ_data.inc` | nosoop and TF Econ Data contributors | `ebda82c403b27e2fc52616dbc3c068976dca86ff` | [GPLv3](third_party/tf_econ_data/LICENSE) |

Files are copied unmodified. `offline_casual/catalog.py` transforms the upstream weapon list into launcher data at installation time; identical duplicate definitions are deduplicated. This transformation does not certify completeness or functional uniqueness. Copyright/license notices inside headers are preserved.

Upstream repositories and source for the matching native dependencies:

- https://github.com/caxanga334/NavBot/tree/1b9a264b60d63932d0409d226402d8ee3a2f4054
- https://github.com/FortyTwoFortyTwo/Randomizer/tree/93a6c565464f8100edd502d2b53c01450192970f
- https://github.com/nosoop/SM-TFEconData/tree/ebda82c403b27e2fc52616dbc3c068976dca86ff

NavBot, Randomizer and TF Econ Data native/runtime components are installed separately, not redistributed in the package. GPL obligations apply to redistribution of derived plugins and modifications; distribute source and applicable notices with the binary. Included `build/offline_casual.smx` is accompanied by its complete SourcePawn source and used third-party headers. SourceMod SDK headers/compiler are fetched separately from the official SourceMod distribution using the lock file.

Valve Source SDK, RCBot2, EBOTS and TF2 Bot Overhaul were researched but their implementations were not incorporated. In particular, no Valve SDK code has been relicensed as GPL and no project with unknown terms has been copied. This project does not assert that Valve's Source SDK non-commercial license and GPL/AGPL can simply be merged into one codebase.
