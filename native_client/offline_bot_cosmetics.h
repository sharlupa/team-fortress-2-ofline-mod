// TF2 Offline Casual SDK adapter. Distributed under SOURCE 1 SDK LICENSE.
#ifndef OFFLINE_BOT_COSMETICS_H
#define OFFLINE_BOT_COSMETICS_H
static ConVar oc_native_bot_cosmetics("oc_native_bot_cosmetics", "1", FCVAR_NONE,
    "Give local bots stable, compatible cosmetics from installed TF2 item sets.");

struct COfflineOutfit
{
    CUtlString name;
    int count = 0;
    int definitions[3] = {};
};

static uint32 OfflineAppearanceHash(uint32 value)
{
    value ^= value >> 16; value *= 0x7feb352dU;
    value ^= value >> 15; value *= 0x846ca68bU;
    return value ^ (value >> 16);
}

static uint32 OfflineBotAppearanceSeed(KeyValues *profile, int playerClass)
{
    uint32 seed = 2166136261U;
    for (const char *p = profile->GetName(); *p; ++p)
        seed = (seed ^ static_cast<unsigned char>(*p)) * 16777619U;
    return OfflineAppearanceHash(seed ^ (playerClass * 7919U));
}

static bool OfflineBotIsNewPlayer(KeyValues *profile)
{
    return profile->GetInt("skill") <= 4 || profile->GetInt("level", 1) < 15 ||
        !V_strcmp(profile->GetString("cosmetic_theme"), "starter");
}

static CTFItemDefinition *OfflineCosmeticDefinition(int index, int playerClass)
{
    auto def = static_cast<CTFItemDefinition *>(GetItemSchema()->GetItemDefinition(index));
    if (!def || !def->CanBeUsedByClass(playerClass) || def->IsHidden() ||
        !IsMiscSlot(def->GetLoadoutSlot(playerClass)) || !def->GetItemClass() ||
        V_strcmp(def->GetItemClass(), "tf_wearable") ||
        (def->GetHolidayRestriction() && def->GetHolidayRestriction()[0])) return NULL;
    auto set = def->GetItemSetDefinition();
    if (set && set->m_iAttributes.Count()) return NULL;
    const char *model = def->GetPlayerDisplayModel(playerClass);
    if (!model || !model[0]) model = def->GetBasePlayerDisplayModel();
    return model && model[0] && filesystem->FileExists(model, "GAME") ? def : NULL;
}

static bool OfflineOutfitMasks(const COfflineOutfit &outfit, int playerClass,
    equip_region_mask_t occupied = 0, equip_region_mask_t conflicts = 0)
{
    for (int i = 0; i < outfit.count; ++i)
    {
        auto def = OfflineCosmeticDefinition(outfit.definitions[i], playerClass);
        if (!def || (occupied & def->GetEquipRegionConflictMask()) ||
            (conflicts & def->GetEquipRegionMask())) return false;
        occupied |= def->GetEquipRegionMask(); conflicts |= def->GetEquipRegionConflictMask();
    }
    return outfit.count > 0;
}

static const CUtlVector<COfflineOutfit> &OfflineOutfitCatalog(int playerClass)
{
    static CUtlVector<COfflineOutfit> catalog[TF_LAST_NORMAL_CLASS];
    static uint32 schemaVersion = 0;
    if (schemaVersion != GetItemSchema()->GetVersion())
    {
        for (int i = 0; i < TF_LAST_NORMAL_CLASS; ++i) catalog[i].RemoveAll();
        schemaVersion = GetItemSchema()->GetVersion();
    }
    if (catalog[playerClass].Count()) return catalog[playerClass];
    auto &sets = GetItemSchema()->GetItemSets();
    for (int s = 0; s < sets.Count(); ++s)
    {
        auto set = sets[s];
        // Avoid importing gameplay set bonuses or holiday-only ensembles.
        if (!set || set->m_iAttributes.Count()) continue;
        COfflineOutfit outfit; outfit.name = set->m_strName;
        FOR_EACH_VEC(set->m_iItemDefs, i)
        {
            int index = set->m_iItemDefs[i];
            if (!OfflineCosmeticDefinition(index, playerClass)) continue;
            if (outfit.count == 3) { outfit.count = 0; break; }
            outfit.definitions[outfit.count++] = index;
        }
        if (OfflineOutfitMasks(outfit, playerClass)) catalog[playerClass].AddToTail(outfit);
    }
    // Current cosmetic ensembles also live as store bundles rather than item_sets.
    // Only complete 2–3 item cosmetic bundles qualify, never weapon/class mega-packs.
    auto &definitions = GetItemSchema()->GetItemDefinitionMap();
    FOR_EACH_MAP_FAST(definitions, d)
    {
        auto bundle = definitions[d];
        int count = bundle->GetBundleItemCount();
        if (count < 2 || count > 3 || bundle->IsHidden()) continue;
        COfflineOutfit outfit; outfit.name = bundle->GetDefinitionName();
        for (int i = 0; i < count; ++i)
        {
            int index = bundle->GetBundleItem(i);
            if (!OfflineCosmeticDefinition(index, playerClass)) { outfit.count = 0; break; }
            outfit.definitions[outfit.count++] = index;
        }
        if (!OfflineOutfitMasks(outfit, playerClass)) continue;
        bool duplicate = false;
        FOR_EACH_VEC(catalog[playerClass], c)
        {
            auto &other = catalog[playerClass][c];
            if (other.count != outfit.count) continue;
            int matches = 0;
            for (int i = 0; i < count; ++i) for (int j = 0; j < count; ++j)
                if (outfit.definitions[i] == other.definitions[j]) ++matches;
            if (matches == count) { duplicate = true; break; }
        }
        if (!duplicate) catalog[playerClass].AddToTail(outfit);
    }
    return catalog[playerClass];
}

static const CUtlVector<int> &OfflineLooseCosmetics(int playerClass)
{
    static CUtlVector<int> candidates[TF_LAST_NORMAL_CLASS];
    static bool cached[TF_LAST_NORMAL_CLASS] = {};
    static uint32 version = 0;
    if (version != GetItemSchema()->GetVersion())
    {
        for (int i = 0; i < TF_LAST_NORMAL_CLASS; ++i)
        {
            candidates[i].RemoveAll();
            cached[i] = false;
        }
        version = GetItemSchema()->GetVersion();
    }
    if (!cached[playerClass])
    {
        auto &definitions = GetItemSchema()->GetItemDefinitionMap();
        FOR_EACH_MAP_FAST(definitions, i)
        {
            int index = definitions.Key(i);
            auto def = OfflineCosmeticDefinition(index, playerClass);
            if (!def) continue;
            bool appearanceOnly = true;
            for (const auto &attribute : def->GetStaticAttributes())
            {
                auto attrDef = attribute.GetAttributeDefinition();
                const char *kind = attrDef ? attrDef->GetAttributeClass() : nullptr;
                if (kind && (!V_strcmp(kind, "cosmetic_allow_inspect") ||
                    !V_strcmp(kind, "kill_eater_score_type") || !V_strcmp(kind, "kill_eater_kill_type"))) continue;
                appearanceOnly = false;
                break;
            }
            if (!appearanceOnly) continue;
            candidates[playerClass].AddToTail(index);
        }
        cached[playerClass] = true;
    }
    return candidates[playerClass];
}

static void OfflineAssembleBotOutfit(COfflineOutfit &outfit, int playerClass, int wanted,
    uint32 seed, equip_region_mask_t occupied, equip_region_mask_t conflicts)
{
    const auto &items = OfflineLooseCosmetics(playerClass);
    outfit.name = "mixed";
    for (int slot = 0; slot < wanted && items.Count(); ++slot)
    {
        const uint32 start = OfflineAppearanceHash(seed + 104729U * (slot + 1)) % items.Count();
        bool found = false;
        for (int offset = 0; offset < items.Count(); ++offset)
        {
            int definition = items[(start + offset) % items.Count()];
            bool repeat = false;
            for (int existing = 0; existing < outfit.count; ++existing)
                repeat |= outfit.definitions[existing] == definition;
            if (repeat) continue;
            outfit.definitions[outfit.count++] = definition;
            if (OfflineOutfitMasks(outfit, playerClass, occupied, conflicts))
            {
                found = true;
                break;
            }
            --outfit.count;
        }
        if (!found) break;
    }
}

static void OfflineSelectBotCosmetics(COfflineBotKit &kit, KeyValues *profile, int playerClass, int userID)
{
    kit.cosmeticCount = 0; kit.outfit = "bare";
    if (!oc_native_bot_cosmetics.GetBool()) return;
    const uint32 seed = OfflineBotAppearanceSeed(profile, playerClass);
    int level = profile->GetInt("level", 1), skill = profile->GetInt("skill");
    const bool rareSpy = !V_strcmp(profile->GetName(), "rare_spy");
    bool starter = OfflineBotIsNewPlayer(profile);
    if (!rareSpy && seed % 100 < (starter ? 38U : 15U)) return;
    equip_region_mask_t occupied = 0, conflicts = 0;
    for (int slot = 0; slot < CLASS_LOADOUT_POSITION_COUNT; ++slot) if (kit.slots[slot])
    {
        auto def = kit.items[slot].GetStaticData();
        occupied |= def->GetEquipRegionMask(); conflicts |= def->GetEquipRegionConflictMask();
    }
    COfflineOutfit outfit;
    if (rareSpy)
    {
        outfit.name = "Hat of Cards / Burning Flames";
        const int pieces[] = {825, 30631, 763};
        for (int item : pieces)
        {
            outfit.definitions[outfit.count++] = item;
            if (!OfflineOutfitMasks(outfit, playerClass, occupied, conflicts)) --outfit.count;
        }
    }
    else if (starter)
    {
        outfit.name = "starter";
        // Achievement rewards available without rare qualities or paint.
        const int rewards[] = {940, 744, 473, 668}; // Gibus, Goggles, Sallet, Head of Steam
        const uint32 choice = OfflineAppearanceHash(seed ^ 0x94e2U);
        for (int offset = 0; offset < ARRAYSIZE(rewards); ++offset)
        {
            outfit.definitions[0] = rewards[(choice + offset) % ARRAYSIZE(rewards)];
            outfit.count = 1;
            if (OfflineOutfitMasks(outfit, playerClass, occupied, conflicts)) break;
            outfit.count = 0;
        }
        if (!outfit.count) return;
        if (outfit.definitions[0] != 744 && (choice >> 16) % 5 == 0)
        {
            outfit.count = 2;
            outfit.definitions[1] = 744;
            if (!OfflineOutfitMasks(outfit, playerClass, occupied, conflicts)) outfit.count = 1;
        }
    }
    else
    {
        const bool themed = !V_strcmp(profile->GetString("cosmetic_theme"), "themed");
        const uint32 countRoll = OfflineAppearanceHash(seed ^ 0x6225U) % 100;
        const int wanted = countRoll < (themed ? 68U : 39U) ? 3 :
            countRoll < (themed ? 96U : 86U) ? 2 : 1;
        if (themed && OfflineAppearanceHash(seed ^ 0x12feU) % 5 == 0)
        {
            auto &catalog = OfflineOutfitCatalog(playerClass);
            for (int offset = 0; offset < catalog.Count(); ++offset)
            {
                auto &candidate = catalog[(seed + offset) % catalog.Count()];
                if (candidate.count < 2 || !OfflineOutfitMasks(candidate, playerClass, occupied, conflicts)) continue;
                outfit = candidate;
                outfit.count = MIN(outfit.count, wanted);
                break;
            }
        }
        if (!outfit.count) OfflineAssembleBotOutfit(outfit, playerClass, wanted, seed, occupied, conflicts);
        if (!outfit.count) return;
    }
    kit.outfit = outfit.name;
    const int slots[] = {LOADOUT_POSITION_HEAD, LOADOUT_POSITION_MISC, LOADOUT_POSITION_MISC2};
    const int unusualChance = clamp(20 + (skill - 10) * 6 + (level - 80) / 4, 20, 65);
    bool unusual = rareSpy || (!starter && level >= 80 && skill >= 10 &&
        OfflineAppearanceHash(seed ^ 0xa7139U) % 1000 < static_cast<uint32>(unusualChance));
    const uint32 paintRoll = OfflineAppearanceHash(seed ^ 0xb4c1U);
    const int paintColors[] = {0x2D2D24, 0xE6E6E6, 0x7D4071, 0x729E42, 0x7E7E7E,
        0xD8BED8, 0xA57545, 0x5885A2, 0x51384A, 0x828F3A};
    auto tint = GetItemSchema()->GetAttributeDefinitionByName("set item tint RGB");
    for (int i = 0; i < outfit.count; ++i)
    {
        int slot = slots[i], index = outfit.definitions[i];
        auto def = OfflineCosmeticDefinition(index, playerClass);
        if (!def || kit.slots[slot]) continue;
        kit.items[slot].Init(index, AE_UNIQUE, 1, 0);
        kit.items[slot].SetItemID(0x5000000000000000ULL | (static_cast<uint64>(userID & 0xffff) << 32) |
            (static_cast<uint64>(playerClass) << 24) | (static_cast<uint64>(slot) << 16) | index);
        if (!rareSpy && !starter && tint && (def->GetCapabilities() & ITEM_CAP_PAINTABLE) &&
            OfflineAppearanceHash(paintRoll + i) % 100 < static_cast<uint32>(10 + 2 * skill))
            kit.items[slot].GetAttributeList()->SetRuntimeAttributeValue(tint,
                static_cast<float>(paintColors[(paintRoll >> 8) % ARRAYSIZE(paintColors)]));
        auto hat = GetItemSchema()->GetEquipRegionBitMaskByName("hat");
        if (unusual && (def->GetLoadoutSlot(playerClass) == LOADOUT_POSITION_HEAD || (def->GetEquipRegionMask() & hat)))
        {
            int particle = (rareSpy || (seed & 1)) ? 13 : 14;
            auto attribute = GetItemSchema()->GetAttributeDefinitionByName("attach particle effect");
            if (attribute && GetItemSchema()->GetAttributeControlledParticleSystem(particle))
            {
                kit.items[slot].SetItemQuality(AE_UNUSUAL);
                kit.items[slot].GetAttributeList()->SetRuntimeAttributeValue(attribute, static_cast<float>(particle));
                unusual = false;
            }
        }
        kit.slots[slot] = true; ++kit.cosmeticCount;
    }
}

CON_COMMAND(oc_bot_cosmetics_validate, "Validate installed cosmetic sets for all classes.")
{
    KeyValuesAD report("OfflineBotCosmeticsCatalog");
    for (int playerClass = TF_FIRST_NORMAL_CLASS; playerClass < TF_LAST_NORMAL_CLASS; ++playerClass)
    {
        char key[16]; V_snprintf(key, sizeof(key), "%d", playerClass);
        auto entry = report->FindKey(key, true);
        auto &catalog = OfflineOutfitCatalog(playerClass);
        int multiple = 0;
        FOR_EACH_VEC(catalog, i)
        {
            if (catalog[i].count > 1) ++multiple;
            auto set = entry->FindKey("sets", true)->FindKey(catalog[i].name, true);
            for (int j = 0; j < catalog[i].count; ++j)
            {
                char index[16]; V_snprintf(index, sizeof(index), "%d", j);
                set->SetInt(index, catalog[i].definitions[j]);
            }
        }
        entry->SetInt("count", catalog.Count()); entry->SetInt("multiple", multiple);
        entry->SetInt("loose", OfflineLooseCosmetics(playerClass).Count());
        Msg("[Offline Casual] Cosmetic class=%d sets=%d multi-item=%d\n", playerClass, catalog.Count(), multiple);
    }
    report->SaveToFile(filesystem, "addons/sourcemod/data/offline_casual/cosmetic_catalog.cfg", "MOD");
}
#endif
