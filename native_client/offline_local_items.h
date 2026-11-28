// TF2 Offline Casual SDK adapter. Distributed under SOURCE 1 SDK LICENSE.
#ifndef OFFLINE_LOCAL_ITEMS_H
#define OFFLINE_LOCAL_ITEMS_H
#include "filesystem.h"
#include "econ_item.h"
#include "econ_gcmessages.pb.h"

inline bool OfflineLocalItemID(itemid_t id)
{
    return (id & 0xffff000000000000ULL) == 0x6000000000000000ULL;
}

inline void OfflineSetFloatAttribute(CEconItem &item, const CEconItemAttributeDefinition *attribute, float value)
{
    // The default schema type stores float bits in attrib_value_t, not float.
    attrib_value_t bits;
    V_memcpy(&bits, &value, sizeof(bits));
    if (attribute) item.SetDynamicAttributeValue(attribute, bits);
}

inline bool OfflineApplyLocalItems(GCSDK::CGCClientSharedObjectCache *cache, const CSteamID &owner)
{
    if (!cache || filesystem->Size("local_items.cfg", "OC_INVENTORY") > 4 * 1024 * 1024) return false;
    KeyValuesAD state("OfflineLocalItems");
    if (!state->LoadFromFile(filesystem, "local_items.cfg", "OC_INVENTORY")) return false;
    KeyValues *items = state->FindKey("items");
    if (!items) return false;
    KeyValues *hiddenImports = state->FindKey("hidden_imports");
    auto type = cache->FindTypeCache(CEconItem::k_nTypeID);
    CUtlVector<itemid_t> removed;
    bool occupied[MAX_NUM_BACKPACK_SLOTS + 1] = {};
    bool reserved[MAX_NUM_BACKPACK_SLOTS + 1] = {};
    FOR_EACH_TRUE_SUBKEY(items, entry)
    {
        int position = entry->GetInt("position");
        if (position > 0 && position <= MAX_NUM_BACKPACK_SLOTS) reserved[position] = true;
    }
    if (type)
    {
        for (uint32 i = 0; i < type->GetCount(); ++i)
        {
            auto item = static_cast<CEconItem *>(type->GetObject(i));
            char key[32]; V_snprintf(key, sizeof(key), "%llu", item->GetID());
            bool discarded = (OfflineLocalItemID(item->GetID()) && !items->FindKey(key)) ||
                (hiddenImports && hiddenImports->FindKey(key));
            int position = ExtractBackpackPositionFromBackend(item->GetInventoryToken());
            if (!discarded && position > 0 && position <= MAX_NUM_BACKPACK_SLOTS) occupied[position] = true;
            if (discarded) removed.AddToTail(item->GetID());
        }
    }
    FOR_EACH_VEC(removed, i)
    {
        CEconItem key; key.SetItemID(removed[i]);
        auto existing = type ? static_cast<CEconItem *>(type->FindSharedObject(key)) : NULL;
        if (!existing) continue;
        CSOEconItem message; existing->SerializeToProtoBufItem(message);
        std::string bytes; message.SerializeToString(&bytes);
        if (!cache->BDestroyFromMsg(CEconItem::k_nTypeID, bytes.data(), bytes.size()))
            Warning("[Offline Casual] Could not remove the consumed local inventory object.\n");
    }
    FOR_EACH_TRUE_SUBKEY(items, entry)
    {
        itemid_t id = V_atoui64(entry->GetName());
        if (!OfflineLocalItemID(id)) continue;
        CEconItem key; key.SetItemID(id);
        auto existing = type ? static_cast<CEconItem *>(type->FindSharedObject(key)) : NULL;
        if (existing)
        {
            int series = entry->GetInt("series");
            auto attribute = GetItemSchema()->GetAttributeDefinitionByName("set supply crate series");
            float current = 0;
            if (series > 0 && attribute &&
                (!FindAttribute_UnsafeBitwiseCast<attrib_value_t>(existing, attribute, &current) || static_cast<int>(current) != series))
            {
                CEconItem updated; updated.Copy(*existing);
                OfflineSetFloatAttribute(updated, attribute, static_cast<float>(series));
                CSOEconItem message; updated.SerializeToProtoBufItem(message);
                std::string bytes; message.SerializeToString(&bytes);
                cache->BUpdateFromMsg(CEconItem::k_nTypeID, bytes.data(), bytes.size());
            }
            continue;
        }
        int definition = entry->GetInt("definition");
        if (!GetItemSchema()->GetItemDefinition(definition)) continue;
        int position = entry->GetInt("position");
        if (position < 1 || position > MAX_NUM_BACKPACK_SLOTS || occupied[position])
        {
            position = 1;
            while (position < MAX_NUM_BACKPACK_SLOTS && (occupied[position] || reserved[position])) ++position;
        }
        if (occupied[position]) continue;
        occupied[position] = true;
        CEconItem item;
        item.SetItemID(id); item.SetOriginalID(id); item.SetAccountID(owner.GetAccountID());
        item.SetDefinitionIndex(definition); item.SetItemLevel(1); item.SetQuantity(1);
        item.SetQuality(entry->GetInt("quality", 6)); item.SetInventoryToken(position);
        item.SetOrigin(kEconItemOrigin_Purchased);
        item.SetFlags(kEconItemFlag_NonEconomy | kEconItemFlag_CannotTrade | kEconItemFlag_CannotBeUsedInCrafting);
        item.SetCustomDesc("Локальный предмет TF2 Offline Casual.");
        int series = entry->GetInt("series");
        if (series > 0)
        {
            auto attribute = GetItemSchema()->GetAttributeDefinitionByName("set supply crate series");
            OfflineSetFloatAttribute(item, attribute, static_cast<float>(series));
        }
        int particle = entry->GetInt("particle");
        if (particle > 0)
        {
            auto attribute = GetItemSchema()->GetAttributeDefinitionByName("attach particle effect");
            OfflineSetFloatAttribute(item, attribute, static_cast<float>(particle));
        }
        CSOEconItem message; item.SerializeToProtoBufItem(message);
        std::string bytes; message.SerializeToString(&bytes);
        cache->BCreateFromMsg(CEconItem::k_nTypeID, bytes.data(), bytes.size());
        type = cache->FindTypeCache(CEconItem::k_nTypeID);
    }
    return true;
}
#endif
