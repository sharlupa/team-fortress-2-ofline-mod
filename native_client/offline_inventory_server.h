// TF2 Offline Casual SDK adapter. Distributed under SOURCE 1 SDK LICENSE.
// The shared files come from this machine's SDK client, never from network KV.
bool CTFGCServerSystem::ProcessOfflineInventory(CTFPlayer *player, KeyValues *request)
{
    SetupGC();
    ConVarRef lan("sv_lan");
    INetChannelInfo *channel = engine->GetPlayerNetInfo(player->entindex());
    const char *address = channel ? channel->GetAddress() : "";
    char inventoryPath[MAX_PATH];
    if (!lan.GetBool() || player->IsFakeClient() || V_strncmp(address, "127.0.0.1:", 10) ||
        filesystem->GetSearchPath("OC_INVENTORY", false, inventoryPath, sizeof(inventoryPath)) <= 0)
        return false;
    if (!player->ShouldRunRateLimitedCommand("oc_local_inventory")) return false;
    KeyValuesAD equipment("OfflineEquipment");
    KeyValuesAD owner("OfflineInventoryOwner");
    if (filesystem->Size("equipment.cfg", "OC_INVENTORY") > 128 * 1024 ||
        !equipment->LoadFromFile(filesystem, "equipment.cfg", "OC_INVENTORY") ||
        !owner->LoadFromFile(filesystem, "owner.cfg", "OC_INVENTORY") ||
        !request->GetString("revision")[0] ||
        V_strcmp(request->GetString("revision"), equipment->GetString("revision"))) return false;
    // A local profile does not need an authenticated engine Steam identity.
    // This path is restricted above to a real loopback human on our LAN server.
    CSteamID steamID(owner->GetUint64("steamid"));
    if (!steamID.BIndividualAccount() || equipment->GetUint64("steamid") != steamID.ConvertToUint64())
    {
        Warning("[Offline Casual] Local inventory owner does not match the player.\n");
        return false;
    }
    unsigned int size = filesystem->Size("inventory.bin", "OC_INVENTORY");
    if (!size || size > 8 * 1024 * 1024) return false;
    CUtlBuffer buffer;
    if (!filesystem->ReadFile("inventory.bin", "OC_INVENTORY", buffer) || buffer.TellPut() != size) return false;
    TFInventoryManager()->SteamRequestInventory(player->Inventory(), steamID, player);
    CGCClientSharedObjectCache *cache = GetGCClient()->AddLocalSOCache(steamID, buffer.Base(), buffer.TellPut());
    if (!cache) return false;
    OfflineApplyLocalItems(cache, steamID);
    // Validate indices before calling SDK's array-based equip implementation.
    KeyValues *loadout = equipment->FindKey("local_loadout");
    if (!loadout) return false;
    FOR_EACH_TRUE_SUBKEY(loadout, classKey)
    {
        int playerClass = V_atoi(classKey->GetName());
        if (playerClass < TF_FIRST_NORMAL_CLASS || playerClass >= TF_LAST_NORMAL_CLASS) return false;
        FOR_EACH_SUBKEY(classKey, slotKey)
        {
            int slot = V_atoi(slotKey->GetName());
            if (slot < 0 || slot >= CLASS_LOADOUT_POSITION_COUNT) return false;
        }
    }
    SDK_ApplyLocalLoadout(cache, equipment);
    player->InventoryUpdated(NULL);
    // The next spawn always applies the loadout; in the respawn room it applies now.
    if (player->IsAlive() && PointInRespawnRoom(player, player->WorldSpaceCenter(), true) &&
        !player->m_Shared.InCond(TF_COND_TAUNTING)) player->Regenerate(false);
    Msg("[Offline Casual] Applied local loadout, cosmetics and taunt slots.\n");
    return true;
}

// Read-only integration diagnostics: definition indices, never account IDs/tickets.
CON_COMMAND(oc_inventory_status, "Inspect the local player's actual match equipment.")
{
    for (int index = 1; index <= gpGlobals->maxClients; ++index)
    {
        CTFPlayer *player = ToTFPlayer(UTIL_PlayerByIndex(index));
        if (!player || player->IsFakeClient()) continue;
        int playerClass = player->GetPlayerClass()->GetClassIndex();
        Msg("[Offline Casual] class=%d alive=%d taunting=%d\n", playerClass,
            player->IsAlive(), player->m_Shared.InCond(TF_COND_TAUNTING));
        for (int slot = 0; slot < CLASS_LOADOUT_POSITION_COUNT; ++slot)
        {
            CEconItemView *item = player->GetLoadoutItem(playerClass, slot);
            if (item && item->IsValid()) Msg("  loadout slot=%d definition=%d\n", slot, item->GetItemDefIndex());
        }
        for (int slot = 0; slot < MAX_WEAPONS; ++slot)
        {
            CTFWeaponBase *weapon = dynamic_cast<CTFWeaponBase *>(player->GetWeapon(slot));
            if (weapon) Msg("  equipped weapon=%s definition=%d\n", weapon->GetClassname(),
                weapon->GetAttributeContainer()->GetItem()->GetItemDefIndex());
        }
    }
}
