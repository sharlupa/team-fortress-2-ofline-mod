// TF2 Offline Casual SDK adapter. Distributed under SOURCE 1 SDK LICENSE.
#include "offline_profile.h"
static void OfflineSendEquipment(GCSDK::CGCClientSharedObjectCache *cache)
{
    static CUtlString sent;
    if (!engine->IsInGame()) { sent = ""; return; }
    auto channel = engine->GetNetChannelInfo();
    const char *address = channel ? channel->GetAddress() : "";
    if (V_strncmp(address, "127.0.0.1:", 10) || !cache || !cache->BIsInitialized()) return;
    KeyValuesAD equipment("OfflineEquipment");
    equipment->SetUint64("steamid", OfflineProfileOwner().ConvertToUint64());
    auto loadout = equipment->FindKey("local_loadout", true);
    for (int playerClass = TF_FIRST_NORMAL_CLASS; playerClass < TF_LAST_NORMAL_CLASS; ++playerClass)
    {
        char classKey[16]; V_snprintf(classKey, sizeof(classKey), "%d", playerClass);
        auto slots = loadout->FindKey(classKey, true);
        for (int slot = 0; slot < CLASS_LOADOUT_POSITION_COUNT; ++slot)
        {
            auto item = TFInventoryManager()->GetItemInLoadoutForClass(playerClass, slot);
            if (!item || !item->GetItemID() || item->GetItemID() == INVALID_ITEM_ID) continue;
            char slotKey[16]; V_snprintf(slotKey, sizeof(slotKey), "%d", slot);
            slots->SetUint64(slotKey, item->GetItemID());
        }
    }
    CUtlBuffer content;
    equipment->RecursiveSaveToFile(content, 0);
    CUtlString signature(static_cast<const char *>(content.Base()), content.TellPut());
    if (sent == signature) return;
    char revision[64]; V_snprintf(revision, sizeof(revision), "%llu", static_cast<uint64>(Plat_FloatTime() * 1000000));
    equipment->SetString("revision", revision);
    if (!equipment->SaveToFile(filesystem, "equipment.tmp", "OC_INVENTORY") ||
        !filesystem->RenameFile("equipment.tmp", "equipment.cfg", "OC_INVENTORY")) return;
    auto request = new KeyValues("oc_local_inventory");
    request->SetString("revision", revision);
    engine->ServerCmdKeyValues(request);
    sent = signature;
    Msg("[Offline Casual] Sent saved profile equipment to local match.\n");
}
