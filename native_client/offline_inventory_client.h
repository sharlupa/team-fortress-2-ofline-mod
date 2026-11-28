// TF2 Offline Casual SDK adapter. Distributed under SOURCE 1 SDK LICENSE.
// Included inside WebapiInventoryThink's BuildServerMessage state.
// Only our local server uses this bridge. Other servers retain Valve's protocol.
{
    INetChannelInfo *channel = engine->GetNetChannelInfo();
    char inventoryPath[MAX_PATH];
    const char *address = channel ? channel->GetAddress() : "";
    if (!V_strncmp(address, "127.0.0.1:", 10) &&
        filesystem->GetSearchPath("OC_INVENTORY", false, inventoryPath, sizeof(inventoryPath)) > 0)
    {
        if (!engine->IsInGame()) return;
        KeyValuesAD owner("OfflineInventoryOwner");
        if (owner->LoadFromFile(filesystem, "owner.cfg", "OC_INVENTORY") &&
            owner->GetUint64("steamid") == OfflineProfileOwner().ConvertToUint64())
        {
            static unsigned int sequence = 0;
            char revision[64];
            V_snprintf(revision, sizeof(revision), "%llu-%u", (uint64)(Plat_FloatTime() * 1000000), ++sequence);
            KeyValuesAD equipment("OfflineEquipment");
            equipment->SetUint64("steamid", OfflineProfileOwner().ConvertToUint64());
            equipment->SetString("revision", revision);
            SDK_AddServerInventoryInfo(equipment, pSOCache);
            if (equipment->SaveToFile(filesystem, "equipment.tmp", "OC_INVENTORY") &&
                filesystem->RenameFile("equipment.tmp", "equipment.cfg", "OC_INVENTORY"))
            {
                KeyValues *request = new KeyValues("oc_local_inventory");
                request->SetString("revision", revision);
                engine->ServerCmdKeyValues(request);
                state.m_bLocalChangesApplied = false;
                state.m_eState = kWebapiInventoryState_SentToServer;
                Msg("[Offline Casual] Sent local equipment to the match.\n");
                return;
            }
        }
    }
}
