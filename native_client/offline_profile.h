// TF2 Offline Casual SDK adapter. Distributed under SOURCE 1 SDK LICENSE.
#ifndef OFFLINE_PROFILE_H
#define OFFLINE_PROFILE_H
#include "filesystem.h"
#include "tier1/KeyValues.h"
#include "steam/steam_api.h"

// Local inventory ownership only. This does not replace a Steam API interface
// or an engine authentication identity and is never used to contact Steam.
inline const CSteamID &OfflineProfileOwner()
{
    static CSteamID identity;
    if (!identity.IsValid() && g_pFullFileSystem)
    {
        KeyValuesAD owner("OfflineInventoryOwner");
        if (owner->LoadFromFile(g_pFullFileSystem, "owner.cfg", "OC_INVENTORY"))
            identity = CSteamID(owner->GetUint64("steamid"));
    }
    return identity;
}
#endif
