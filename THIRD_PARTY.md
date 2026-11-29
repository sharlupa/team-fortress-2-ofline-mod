# Third-party provenance

The Python manager and SourcePawn plugin are licensed GPL-3.0-only; full text: `LICENSE`. The separate `native_client/` SDK adapter is distributed under the SOURCE 1 SDK LICENSE, with its license and third-party notices in that directory. TF2, Mann Co., Steam and game assets belong to their respective owners. The repository and default source archive contain no Valve game binaries or assets.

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

The default source archive omits the NavBot, Randomizer and TF Econ Data runtime components. GPL obligations apply to redistribution of derived plugins and modifications. Included `build/offline_casual.smx` is accompanied by its complete SourcePawn source and used third-party headers. SourceMod SDK headers/compiler are fetched separately from the official SourceMod distribution using the lock file.

Linux automatic setup from the source checkout downloads unmodified official runtime distributions directly from their publishers. URLs, versions and SHA256 are pinned in `offline_casual/data/runtime-linux.json`. The pinned runtime NavBot release differs from the newer vendored API headers, so newer diagnostic natives are optional. Matching upstream sources/licenses:

- [NavBot 0.1.2-pr2](https://github.com/caxanga334/NavBot/tree/0.1.2-pr2), [GPLv3](https://github.com/caxanga334/NavBot/blob/0.1.2-pr2/LICENSE).
- [SourceMod source](https://github.com/alliedmodders/sourcemod), [license and exceptions](https://www.sourcemod.net/license.php); runtime/compiler 1.13.0-git7492 from official AlliedModders downloads.
- [Metamod:Source](https://github.com/alliedmodders/metamod-source), [license](https://github.com/alliedmodders/metamod-source/blob/master/LICENSE.txt); runtime 1.12.0-git1229 from official AlliedModders downloads.
- [Valve SteamCMD](https://developer.valvesoftware.com/wiki/SteamCMD) bootstrap is downloaded from Valve CDN; it self-updates under Valve's terms. TF2 dedicated app 232250 is obtained using SteamCMD anonymous access, not redistributed by this repository.

The native client/server is built separately from Valve Source SDK revision `e1f1fd42271805072f052051c26c21caa2c87b04`, downloaded from https://github.com/ValveSoftware/source-sdk-2013. Its adapter sources and copied Valve notices live in `native_client/`. `scripts/patch_native_sdk.py` applies them to the separately downloaded SDK checkout. Valve's license applies to that native mod independently of the GPL manager/plugin. The SDK engines (apps 243750/244310) and Steam Runtime SDK are obtained under their upstream terms. See `native_client/toolchain.json` for the pinned build inputs.

The optional native NavBot replacement is built from [NavBot 0.1.2-pr2](https://github.com/caxanga334/NavBot/tree/84c6257f79e74d69ac703cc8bfe2752a75cc94b1) with [the Offline Casual patch](third_party/navbot/offline-casual.patch). The [build script](scripts/build_navbot.py) records the exact source revisions and builds the TF2 extension with the Steam Runtime SDK on Linux and MSVC on Windows. Windows uses a [build-path patch](third_party/navbot/windows-build.patch) in addition to the shared NavBot patch. NavBot is GPL-3.0.

The optional local Linux archive (`scripts/package.py --with-native-server`) also includes the compiled SDK mod, files from the installed x64 client and dedicated SDK depots with their Valve notices, and the three pinned publisher tarballs listed above. The archive uses the player's installed TF2 for its maps and game assets. See [Valve's Source mod distribution guidance](https://partner.steamgames.com/doc/sdk/uploading/distributing_source_engine).

The Windows archive (`scripts/package.py --windows`) includes the compiled mod, SourcePawn plugin, patched NavBot extension and the pinned AlliedModders Windows packages. The publisher URLs and SHA256 values are listed in `offline_casual/data/runtime-windows.json`. The engine and game content are supplied by the player’s Steam installations.

RCBot2, EBOTS and TF2 Bot Overhaul were researched but their implementations were not incorporated.

## Bot names and scoreboard avatars

- `offline_casual/data/match-handles.json` contains selected public display names from the [SteamBans dataset](https://huggingface.co/datasets/nyuuzyou/steambans), marked CC0 by its publisher. It contains no account IDs, avatar URLs, or ban records.
- `offline_casual/data/scoreboard-avatars.vtf` contains resized thumbnails from [LambdaPlayers Random Profile Pictures](https://steamcommunity.com/sharedfiles/filedetails/?id=3405431627) by st1nk. The workshop archive checksum and original paths are recorded in `scoreboard-avatars-sources.json`.
