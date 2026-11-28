// TF2 Offline Casual SDK adapter. Distributed under SOURCE 1 SDK LICENSE.
#ifndef OFFLINE_ARMORY_H
#define OFFLINE_ARMORY_H
static void OfflineExportStartingArmory(KeyValues *catalog)
{
    KeyValuesAD candidates("OfflineArmoryCandidates");
    if (!candidates->LoadFromFile(filesystem, "offline_casual/armory_candidates.cfg", "MOD")) return;
    auto items = candidates->FindKey("items");
    if (!items) return;
    auto armory = catalog->FindKey("armory", true);
    FOR_EACH_VALUE(items, entry)
    {
        int index = V_atoi(entry->GetName());
        auto definition = GetItemSchema()->GetItemDefinition(index);
        if (!definition || definition->IsHidden() || definition->IsBaseItem() || definition->IsTool() ||
            !V_strnicmp(definition->GetDefinitionName(), "Upgradeable ", 12)) continue;
        auto tfDefinition = static_cast<CTFItemDefinition *>(definition);
        bool usable = false;
        for (int playerClass = TF_FIRST_NORMAL_CLASS; playerClass < TF_LAST_NORMAL_CLASS; ++playerClass)
        {
            int slot = tfDefinition->GetLoadoutSlot(playerClass);
            usable = usable || (tfDefinition->CanBeUsedByClass(playerClass) && slot >= 0 && slot < CLASS_LOADOUT_POSITION_COUNT);
        }
        const char *entity = definition->GetItemClass();
        if (!usable || !entity || (V_strncmp(entity, "tf_weapon_", 10) && V_strncmp(entity, "tf_wearable", 11))) continue;
        auto weapon = armory->FindKey(entry->GetName(), true);
        weapon->SetString("name", definition->GetDefinitionName());
        weapon->SetString("kind", "weapon");
    }
}
#endif
