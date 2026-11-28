// TF2 Offline Casual SDK adapter. Distributed under SOURCE 1 SDK LICENSE.
#ifndef OFFLINE_CASE_CATALOG_H
#define OFFLINE_CASE_CATALOG_H
#include "econ_item_tools.h"

static bool OfflineKeyDefinition(const CEconItemDefinition *definition)
{
    auto tool = definition ? definition->GetEconTool() : NULL;
    return tool && !V_stricmp(tool->GetTypeName(), "decoder_ring");
}

static const char *OfflineDeclaredAttribute(const CEconItemDefinition *definition, const char *name)
{
    auto raw = definition->GetRawDefinition();
    auto fixed = raw->FindKey("static_attrs");
    if (fixed && fixed->FindKey(name)) return fixed->GetString(name);
    auto attributes = raw->FindKey("attributes");
    auto attribute = attributes ? attributes->FindKey(name) : NULL;
    return attribute ? attribute->GetString("value", attribute->GetString()) : "";
}

class COfflineDropWriter : public IEconLootList::IEconLootListIterator
{
public:
    explicit COfflineDropWriter(KeyValues *drops) : m_drops(drops) {}
    virtual void OnIterate(item_definition_index_t index) OVERRIDE
    {
        auto definition = GetItemSchema()->GetItemDefinition(index);
        if (!definition) return;
        char key[16]; V_snprintf(key, sizeof(key), "%u", index);
        auto entry = m_drops->FindKey(key, true);
        int quality = definition->GetForcedQuality();
        entry->SetInt("quality", quality < 15 ? quality : 6);
    }
private:
    KeyValues *m_drops;
};

static void OfflineEnumerateCase(const IEconLootList *list, COfflineDropWriter *writer, int depth = 0)
{
    if (!list || depth > 16) return;
    // Modern cases wrap a public collection in a hidden delivery list. Read
    // that collection, without expanding hidden generic unusual-drop pools.
    const char *collection = list->GetLootListCollectionReference();
    if (collection && collection[0])
    {
        auto &collections = GetItemSchema()->GetItemCollections();
        auto index = collections.Find(collection);
        if (index != collections.InvalidIndex())
        {
            auto &items = collections[index]->m_iItemDefs;
            FOR_EACH_VEC(items, i) writer->OnIterate(items[i]);
            return;
        }
    }
    if (list->BPublicListContents())
    {
        list->EnumerateUserFacingPotentialDrops(writer);
        return;
    }
    auto definition = dynamic_cast<const CEconLootListDefinition *>(list);
    if (!definition || definition->GetLootListContents().Count() != 1) return;
    int child = definition->GetLootListContents()[0].m_iItemOrLootlistDef;
    if (child < 0) OfflineEnumerateCase(GetItemSchema()->GetLootListByIndex(-child - 1), writer, depth + 1);
}

static bool OfflineCaseDetails(const CEconItemView *item, KeyValues *entry)
{
    CCrateLootListWrapper wrapper(item);
    auto list = wrapper.GetEconLootList();
    static CSchemaAttributeDefHandle seriesAttribute("set supply crate series");
    float series = 0;
    FindAttribute_UnsafeBitwiseCast<attrib_value_t>(item, seriesAttribute, &series);
    if (series == 0) series = V_atof(OfflineDeclaredAttribute(item->GetStaticData(), "set supply crate series"));
    // Generic historic crate definitions store the series on each instance.
    // Give store prototypes a concrete series; imported instances retain theirs.
    if (series == 0 && item->GetItemID() == INVALID_ITEM_ID)
    {
        const char *name = item->GetStaticData()->GetDefinitionName();
        if (!V_strcmp(name, "Supply Crate")) series = 1;
        else if (!V_strncmp(name, "Supply Crate ", 13))
        {
            const char *number = name + 13;
            bool numeric = number[0] != 0;
            for (const char *c = number; *c; ++c) numeric = numeric && (*c >= '0' && *c <= '9');
            if (numeric) series = V_atoi(number);
        }
    }
    if (!list && series > 0)
    {
        auto &revolving = GetItemSchema()->GetRevolvingLootLists();
        auto index = revolving.Find(static_cast<int>(series));
        if (index != revolving.InvalidIndex()) list = GetItemSchema()->GetLootListByName(revolving[index].Get());
    }
    if (!list)
        list = GetItemSchema()->GetLootListByName(OfflineDeclaredAttribute(item->GetStaticData(), "loot list name"));
    if (!list) return false;
    KeyValues *drops = entry->FindKey("drops", true);
    COfflineDropWriter writer(drops);
    OfflineEnumerateCase(list, &writer);
    if (!drops->GetFirstTrueSubKey()) return false;
    entry->SetString("kind", "case");
    entry->SetInt("definition", item->GetItemDefIndex());
    entry->SetString("name", item->GetStaticData()->GetDefinitionName());
    entry->SetInt("series", static_cast<int>(series));
    bool needsKey = (item->GetStaticData()->GetCapabilities() & ITEM_CAP_DECODABLE) != 0;
    entry->SetInt("requires_key", needsKey);
    KeyValues *keys = entry->FindKey("keys", true);
    if (needsKey)
    {
        int explicitDecoder = V_atoi(OfflineDeclaredAttribute(item->GetStaticData(), "decoded by itemdefindex"));
        if (explicitDecoder > 0 && OfflineKeyDefinition(GetItemSchema()->GetItemDefinition(explicitDecoder)))
        {
            char index[16]; V_snprintf(index, sizeof(index), "%d", explicitDecoder);
            keys->SetInt(index, 1);
            return true;
        }
        auto &definitions = GetItemSchema()->GetItemDefinitionMap();
        FOR_EACH_MAP_FAST(definitions, i)
        {
            auto definition = static_cast<CTFItemDefinition *>(definitions[i]);
            if (!OfflineKeyDefinition(definition)) continue;
            auto subjectTool = item->GetStaticData()->GetEconTool();
            auto restriction = definition->GetEconTool()->GetUsageRestriction();
            auto subjectRestriction = subjectTool ? subjectTool->GetUsageRestriction() : NULL;
            auto toolKV = item->GetStaticData()->GetRawDefinition()->FindKey("tool");
            if (!subjectRestriction && toolKV) subjectRestriction = toolKV->GetString("restriction", NULL);
            if (V_strcmp(restriction ? restriction : "", "any") &&
                V_strcmp(restriction ? restriction : "", subjectRestriction ? subjectRestriction : "")) continue;
            int decoder = V_atoi(OfflineDeclaredAttribute(item->GetStaticData(), "decoded by itemdefindex"));
            if (decoder > 0 && decoder != definition->GetDefinitionIndex()) continue;
            CEconItemView key;
            key.Init(definition->GetDefinitionIndex(), 6, 1, 0);
            if (CEconSharedToolSupport::ToolCanApplyToDefinition(definition, item->GetStaticData()) &&
                definition->GetEconTool()->CanApplyTo(&key, item))
            {
                char index[16]; V_snprintf(index, sizeof(index), "%u", definition->GetDefinitionIndex());
                keys->SetInt(index, 1);
            }
        }
        if (!keys->GetFirstValue())
        {
            // Some historic generic crates omit a usage restriction; their
            // explicit decoder attribute still identifies the matching key.
            static CSchemaAttributeDefHandle decodedBy("decoded by itemdefindex");
            float decoder = 0;
            FindAttribute_UnsafeBitwiseCast<attrib_value_t>(item, decodedBy, &decoder);
            if (decoder > 0 && GetItemSchema()->GetItemDefinition(static_cast<int>(decoder)))
            {
                char index[16]; V_snprintf(index, sizeof(index), "%d", static_cast<int>(decoder));
                keys->SetInt(index, 1);
            }
        }
    }
    return true;
}

static void OfflineExportImportedContainers(GCSDK::CGCClientSharedObjectCache *cache, const char *bridge)
{
    auto type = cache->FindTypeCache(CEconItem::k_nTypeID);
    auto inventory = TFInventoryManager()->GetLocalInventory();
    if (!inventory) return;
    if (!type) type = cache->CreateTypeCache(CEconItem::k_nTypeID);
    KeyValuesAD snapshot("OfflineImportedContainers");
    snapshot->SetString("bridge", bridge);
    // Source omits empty KeyValues blocks when saving a brand-new inventory.
    snapshot->SetInt("inventory_ready", 1);
    auto items = snapshot->FindKey("items", true);
    auto ownedWeapons = snapshot->FindKey("owned_weapons", true);
    for (uint32 i = 0; i < type->GetCount(); ++i)
    {
        auto object = static_cast<CEconItem *>(type->GetObject(i));
        if (OfflineLocalItemID(object->GetID())) continue;
        auto item = inventory->GetInventoryItemByItemID(object->GetID());
        if (!item) continue;
        char definition[16]; V_snprintf(definition, sizeof(definition), "%u", item->GetItemDefIndex());
        ownedWeapons->SetInt(definition, 1);
        char id[32]; V_snprintf(id, sizeof(id), "%llu", object->GetID());
        KeyValuesAD entry(id);
        if (OfflineKeyDefinition(item->GetStaticData()))
        {
            entry->SetString("kind", "key");
            entry->SetInt("definition", item->GetItemDefIndex());
        }
        else if (!OfflineCaseDetails(item, entry)) continue;
        entry->SetInt("position", ExtractBackpackPositionFromBackend(object->GetInventoryToken()));
        items->AddSubKey(entry->MakeCopy());
    }
    snapshot->SaveToFile(filesystem, "offline_casual/store_imports.tmp", "MOD");
    filesystem->RenameFile("offline_casual/store_imports.tmp", "offline_casual/store_imports.cfg", "MOD");
}
#endif
