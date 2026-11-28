// TF2 Offline Casual SDK adapter. Distributed under SOURCE 1 SDK LICENSE.
#ifndef OFFLINE_BOT_WEAPON_FINISHES_H
#define OFFLINE_BOT_WEAPON_FINISHES_H

// These replacements are cosmetic variants of stock weapons. Keep the
// mechanical item IDs used by the class-specific tactics intact.
struct COfflineWeaponFamily
{
    int stock;
    int upgradable;
    int reskins[4];
    int decorated[8];
};

static const COfflineWeaponFamily kOfflineWeaponFamilies[] =
{
    {0, 190, {452, 660}, {}},
    {1, 191, {}, {}},
    {2, 192, {}, {}},
    {3, 193, {}, {}},
    {4, 194, {665, 727}, {}},
    {5, 195, {587}, {}},
    {6, 196, {}, {}},
    {7, 197, {662}, {}},
    {8, 198, {}, {}},
    {9, 199, {}, {15003, 15016, 15044, 15047}},
    {10, 199, {}, {15003, 15016, 15044, 15047}},
    {11, 199, {}, {15003, 15016, 15044, 15047}},
    {12, 199, {}, {15003, 15016, 15044, 15047}},
    {13, 200, {669}, {15002, 15015, 15021, 15029, 15036, 15053, 15065, 15069}},
    {14, 201, {664}, {15000, 15007, 15019, 15023, 15033, 15059, 15070, 15071}},
    {15, 202, {654}, {15004, 15020, 15026, 15031, 15040, 15055}},
    {16, 203, {}, {15001, 15022, 15032, 15037, 15058}},
    {17, 204, {}, {}},
    {18, 205, {658}, {15006, 15014, 15028, 15043, 15052, 15057}},
    {19, 206, {1007}, {}},
    {20, 207, {661}, {15009, 15012, 15024, 15038, 15045, 15048}},
    {21, 208, {659}, {15005, 15017, 15030, 15034, 15049, 15054, 15066, 15067}},
    {22, 209, {}, {15013, 15018, 15035, 15041, 15046, 15056, 15060, 15061}},
    {23, 209, {}, {15013, 15018, 15035, 15041, 15046, 15056, 15060, 15061}},
    {24, 210, {}, {15011, 15027, 15042, 15051, 15062, 15063, 15064}},
    {29, 211, {663}, {15008, 15010, 15025, 15039, 15050}},
};

static CTFItemDefinition *OfflineWeaponVariant(int index, int playerClass, int slot)
{
    if (index <= 0) return NULL;
    auto def = static_cast<CTFItemDefinition *>(GetItemSchema()->GetItemDefinition(index));
    if (!def || def->IsHidden() || !def->CanBeUsedByClass(playerClass) ||
        def->GetLoadoutSlot(playerClass) != slot || !def->GetItemClass() ||
        V_strncmp(def->GetItemClass(), "tf_weapon_", 10)) return NULL;
    return def;
}

template <size_t Count>
static CTFItemDefinition *OfflinePickWeaponVariant(const int (&indices)[Count],
    int playerClass, int slot, uint32 seed, bool decorated)
{
    CTFItemDefinition *eligible[Count];
    size_t count = 0;
    for (int index : indices)
    {
        auto def = OfflineWeaponVariant(index, playerClass, slot);
        if (def && (!decorated || GetPaintKitDefIndex(def))) eligible[count++] = def;
    }
    return count ? eligible[seed % count] : NULL;
}

static void OfflineSetBotStrangeCount(CEconItemView &item, const CEconItemAttributeDefinition *attribute,
    uint32 kills)
{
    // The attribute stores the integer's bits in the networked float field.
    float value;
    V_memcpy(&value, &kills, sizeof(value));
    item.GetAttributeList()->SetRuntimeAttributeValue(attribute, value);
}

static void OfflineSelectBotWeaponFinishes(COfflineBotKit &kit, KeyValues *profile,
    int playerClass, int userID)
{
    if (!V_strcmp(profile->GetName(), "rare_spy"))
    {
        auto &pan = kit.items[LOADOUT_POSITION_MELEE];
        if (!kit.slots[LOADOUT_POSITION_MELEE] || pan.GetItemDefIndex() != 1071) return;
        auto strange = GetItemSchema()->GetAttributeDefinitionByName("kill eater");
        if (strange)
        {
            pan.SetItemQuality(AE_STRANGE);
            OfflineSetBotStrangeCount(pan, strange, kit.loadout->GetInt("kills_1071"));
        }
        auto streak = GetItemSchema()->GetAttributeDefinitionByName("killstreak tier");
        if (streak) pan.GetAttributeList()->SetRuntimeAttributeValue(streak, 1.0f);
        return;
    }
    if (OfflineBotIsNewPlayer(profile)) return;
    const int skill = clamp(profile->GetInt("skill"), 0, 15);
    const int level = clamp(profile->GetInt("level", 1), 1, 150);
    const uint32 collection = skill * 2 + level / 10;
    const uint32 seed = OfflineBotAppearanceSeed(profile, playerClass);
    auto strangeAttr = GetItemSchema()->GetAttributeDefinitionByName("kill eater");
    auto streakAttr = GetItemSchema()->GetAttributeDefinitionByName("killstreak tier");
    auto sheenAttr = GetItemSchema()->GetAttributeDefinitionByName("killstreak idleeffect");
    auto effectAttr = GetItemSchema()->GetAttributeDefinitionByName("killstreak effect");
    auto wearAttr = GetItemSchema()->GetAttributeDefinitionByName("set_item_texture_wear");

    for (int slot = LOADOUT_POSITION_PRIMARY; slot <= LOADOUT_POSITION_MELEE; ++slot)
    {
        if (!kit.slots[slot]) continue;
        auto &item = kit.items[slot];
        auto def = static_cast<CTFItemDefinition *>(item.GetStaticData());
        if (!def->GetItemClass() || V_strncmp(def->GetItemClass(), "tf_weapon_", 10)) continue;

        const int original = item.GetItemDefIndex();
        const uint32 roll = OfflineAppearanceHash(seed ^ (0xcda3U + 971U * slot));
        const bool strange = strangeAttr && level >= 30 && skill >= 6 &&
            OfflineAppearanceHash(roll ^ 0xaf39U) % 100 < collection;
        const bool streak = streakAttr && level >= 35 && skill >= 7 &&
            OfflineAppearanceHash(roll ^ 0xbad5U) % 100 < collection / 2;
        bool decorated = false;
        for (const auto &family : kOfflineWeaponFamilies)
        {
            if (family.stock != original) continue;
            auto variant = roll % 100 < collection ?
                OfflinePickWeaponVariant(family.decorated, playerClass, slot, roll >> 8, true) : NULL;
            decorated = variant != NULL;
            if (!variant && (roll >> 16) % 100 < 8 + collection / 2)
                variant = OfflinePickWeaponVariant(family.reskins, playerClass, slot, roll >> 8, false);
            if (!variant && (strange || streak))
                variant = OfflineWeaponVariant(family.upgradable, playerClass, slot);
            if (variant) def = variant;
            break;
        }

        if (def == item.GetStaticData() && !strange && !streak) continue;
        if (def->IsBaseItem()) continue;
        const bool canTrack = strange && (def->GetCapabilities() & ITEM_CAP_CAN_USE_STRANGE_PARTS);
        const bool canStreak = streak && (def->GetCapabilities() & ITEM_CAP_CAN_KILLSTREAKIFY);
        const int definition = def->GetDefinitionIndex();
        const bool paint = decorated || GetPaintKitDefIndex(def);
        item.Init(definition, canTrack ? AE_STRANGE : paint ? AE_PAINTKITWEAPON : AE_UNIQUE, 1, 0);
        if (paint && wearAttr)
        {
            const float wear[] = {0.04f, 0.11f, 0.25f, 0.42f, 0.70f};
            item.GetAttributeList()->SetRuntimeAttributeValue(wearAttr, wear[(roll >> 22) % ARRAYSIZE(wear)]);
        }
        if (canTrack)
        {
            char key[24]; V_snprintf(key, sizeof(key), "kills_%d", definition);
            OfflineSetBotStrangeCount(item, strangeAttr, kit.loadout->GetInt(key));
        }
        if (canStreak)
        {
            const uint32 effect = OfflineAppearanceHash(roll ^ 0x47a3U);
            int tier = 1;
            if (sheenAttr && skill >= 9 && effect % 100 < collection) tier = 2;
            if (tier == 2 && effectAttr && level >= 95 && skill >= 12 && (effect >> 8) % 4 == 0)
                tier = 3;
            item.GetAttributeList()->SetRuntimeAttributeValue(streakAttr, static_cast<float>(tier));
            if (tier >= 2) item.GetAttributeList()->SetRuntimeAttributeValue(sheenAttr, 1.0f + (effect >> 12) % 7);
            if (tier == 3) item.GetAttributeList()->SetRuntimeAttributeValue(effectAttr, 2002.0f + (effect >> 16) % 7);
        }
        item.SetItemID(0x5000000000000000ULL | (static_cast<uint64>(userID & 0xffff) << 32) |
            (static_cast<uint64>(playerClass) << 24) | (static_cast<uint64>(slot) << 16) | definition);
    }
}
#endif
