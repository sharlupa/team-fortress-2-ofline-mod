// TF2 Offline Casual SDK adapter. Distributed under SOURCE 1 SDK LICENSE.
#ifndef OFFLINE_BOT_LOADOUTS_H
#define OFFLINE_BOT_LOADOUTS_H
#include "filesystem.h"
#include "tier1/KeyValues.h"

static ConVar oc_native_bot_loadouts("oc_native_bot_loadouts", "1", FCVAR_NONE,
    "Apply compatible Offline Casual profile equipment to bots on this LAN server.");
static ConVar oc_bot_loadouts_diagnostics("oc_bot_loadouts_diagnostics", "0", FCVAR_NONE,
    "Export actual bot equipment for local runtime verification.");

struct COfflineBotKit
{
    COfflineBotKit() : userID(-1), playerClass(-1), valid(false) {}
    int userID, playerClass;
    bool valid;
    CUtlString name, archetype;
    CUtlString outfit;
    int cosmeticCount = 0;
    KeyValues *loadout = NULL;
    int baseDefinitions[CLASS_LOADOUT_POSITION_COUNT] = {};
    CEconItemView items[CLASS_LOADOUT_POSITION_COUNT];
    bool slots[CLASS_LOADOUT_POSITION_COUNT] = {};
};

#include "offline_bot_cosmetics.h"
#include "offline_bot_weapon_finishes.h"

// The diagnostic command and spawn path use exactly the same schema checks.
static bool OfflineParseBotKit(COfflineBotKit &kit, const char *text, int playerClass, int userID)
{
    kit.valid = false;
    for (int i = 0; i < CLASS_LOADOUT_POSITION_COUNT; ++i) kit.slots[i] = false;
    char weapons[192]; V_strncpy(weapons, text, sizeof(weapons));
    if (!weapons[0]) return false;
    int count = 0;
    for (char *cursor = weapons; cursor && *cursor; )
    {
        char *comma = V_strstr(cursor, ",");
        if (comma) *comma = 0;
        for (char *digit = cursor; *digit; ++digit) if (*digit < '0' || *digit > '9') return false;
        int index = V_atoi(cursor);
        auto definition = static_cast<CTFItemDefinition *>(GetItemSchema()->GetItemDefinition(index));
        if (!definition || !definition->CanBeUsedByClass(playerClass)) return false;
        int slot = definition->GetLoadoutSlot(playerClass);
        const char *entity = definition->GetItemClass();
        const bool goldenPan = index == 1071 && entity && !V_strcmp(entity, "saxxy");
        if (slot < 0 || slot >= CLASS_LOADOUT_POSITION_COUNT || kit.slots[slot] || !entity ||
            (!goldenPan && V_strncmp(entity, "tf_weapon_", 10) && V_strncmp(entity, "tf_wearable", 11))) return false;
        kit.items[slot].Init(index, definition->IsBaseItem() ? AE_NORMAL : AE_UNIQUE, 1, 0);
        kit.baseDefinitions[slot] = index;
        // Distinct temporary IDs prevent old weapons surviving a class/kit change.
        // They are local bot equipment, never Steam inventory objects.
        kit.items[slot].SetItemID(0x5000000000000000ULL | (static_cast<uint64>(userID & 0xffff) << 32) |
            (static_cast<uint64>(playerClass) << 24) | (static_cast<uint64>(slot) << 16) | index);
        kit.slots[slot] = true;
        if (++count > 8) return false;
        cursor = comma ? comma + 1 : NULL;
    }
    kit.valid = count > 0;
    return kit.valid;
}

static COfflineBotKit *OfflineBotKitFor(CTFPlayer *player, int playerClass)
{
    if (!player || !player->IsFakeClient() || !oc_native_bot_loadouts.GetBool() ||
        playerClass < TF_FIRST_NORMAL_CLASS || playerClass >= TF_LAST_NORMAL_CLASS) return NULL;
    static ConVarRef lan("sv_lan");
    if (!lan.GetBool()) return NULL;
    static KeyValues *profiles = NULL;
    static CUtlString map;
    static bool enabled = false;
    static COfflineBotKit kits[MAX_PLAYERS + 1];
    const char *level = STRING(gpGlobals->mapname);
    if (!profiles || map != level)
    {
        if (profiles) profiles->deleteThis();
        profiles = new KeyValues("OfflineCasualProfiles"); map = level;
        KeyValuesAD session("OfflineCasualSession");
        enabled = session->LoadFromFile(filesystem, "addons/sourcemod/configs/offline_casual/session.cfg", "MOD") && session->GetInt("weapons");
        if (filesystem->Size("addons/sourcemod/configs/offline_casual/profiles.cfg", "MOD") > 2 * 1024 * 1024 ||
            !profiles->LoadFromFile(filesystem, "addons/sourcemod/configs/offline_casual/profiles.cfg", "MOD")) enabled = false;
        for (int i = 0; i <= MAX_PLAYERS; ++i) kits[i].userID = -1;
    }
    if (!enabled || player->entindex() < 1 || player->entindex() > MAX_PLAYERS) return NULL;
    auto &kit = kits[player->entindex()];
    int userID = player->GetUserID();
    const char *name = player->GetPlayerName();
    if (kit.userID == userID && kit.playerClass == playerClass && kit.name == name) return kit.valid ? &kit : NULL;
    kit.userID = userID; kit.playerClass = playerClass; kit.name = name; kit.valid = false;
    for (int i = 0; i < CLASS_LOADOUT_POSITION_COUNT; ++i) kit.slots[i] = false;
    KeyValues *profile = NULL;
    FOR_EACH_TRUE_SUBKEY(profiles, entry)
        if (!V_strcmp(entry->GetString("name"), name)) { profile = entry; break; }
    if (!profile) return NULL; // Includes the temporary navigation-generation observer.
    char classKey[16]; V_snprintf(classKey, sizeof(classKey), "%d", playerClass);
    auto loadouts = profile->FindKey("loadouts");
    auto loadout = loadouts ? loadouts->FindKey(classKey) : NULL;
    if (!loadout) return NULL;
    kit.loadout = loadout;
    kit.archetype = loadout->GetString("archetype", "stock");
    OfflineParseBotKit(kit, loadout->GetString("weapons"), playerClass, userID);
    if (kit.valid)
    {
        OfflineSelectBotWeaponFinishes(kit, profile, playerClass, userID);
        OfflineSelectBotCosmetics(kit, profile, playerClass, userID);
        Msg("[Offline Casual] Bot kit applied: name=%s class=%d archetype=%s\n", name, playerClass, kit.archetype.Get());
    }
    return kit.valid ? &kit : NULL;
}

static CEconItemView *OfflineBotLoadoutItem(CTFPlayer *player, int playerClass, int slot)
{
    if (slot < 0 || slot >= CLASS_LOADOUT_POSITION_COUNT) return NULL;
    auto kit = OfflineBotKitFor(player, playerClass);
    return kit && kit->slots[slot] ? &kit->items[slot] : NULL;
}

static void OfflineHandleRareSpyAttack(CTFPlayer *player, CUserCmd *command)
{
    if (!(command->buttons & IN_ATTACK) || !player->IsFakeClient() || !player->IsAlive() ||
        player->GetPlayerClass()->GetClassIndex() != TF_CLASS_SPY ||
        player->m_Shared.InCond(TF_COND_STEALTHED)) return;
    auto kit = OfflineBotKitFor(player, TF_CLASS_SPY);
    if (!kit || kit->archetype != "rare_spy") return;

    // Lower the armed Dead Ringer through the stock Spy action. The engine
    // handles both the watch cooldown and the delay before the next attack.
    command->buttons &= ~IN_ATTACK2;
    if (player->m_Shared.IsFeignDeathReady())
    {
        player->DoClassSpecialSkill();
        command->buttons &= ~IN_ATTACK;
    }
}

void OfflineRecordBotStrangeKill(CTFPlayer *scorer, CTFPlayer *victim, CTFWeaponBase *weapon)
{
    if (!scorer || !scorer->IsFakeClient() || !victim || scorer == victim ||
        scorer->GetTeamNumber() == victim->GetTeamNumber() || !weapon || weapon->GetOwnerEntity() != scorer)
        return;
    const int playerClass = scorer->GetPlayerClass()->GetClassIndex();
    auto kit = OfflineBotKitFor(scorer, playerClass);
    if (!kit) return;
    auto item = weapon->GetAttributeContainer()->GetItem();
    auto def = static_cast<CTFItemDefinition *>(item->GetStaticData());
    if (!def || item->GetItemQuality() != AE_STRANGE) return;
    const int slot = def->GetLoadoutSlot(playerClass);
    if (slot < LOADOUT_POSITION_PRIMARY || slot > LOADOUT_POSITION_MELEE || !kit->slots[slot] ||
        kit->items[slot].GetItemID() != item->GetItemID()) return;

    auto attribute = GetItemSchema()->GetAttributeDefinitionByName("kill eater");
    uint32 kills = 0;
    if (!attribute || !FindAttribute_UnsafeBitwiseCast<attrib_value_t>(item, attribute, &kills)) return;
    ++kills;
    char key[24]; V_snprintf(key, sizeof(key), "kills_%d", def->GetDefinitionIndex());
    kit->loadout->SetInt(key, kills);
    OfflineSetBotStrangeCount(kit->items[slot], attribute, kills);
    OfflineSetBotStrangeCount(*item, attribute, kills);
    weapon->NetworkStateChanged();
}

CON_COMMAND(oc_bot_loadouts_validate, "Validate every bot kit against the installed TF2 item schema.")
{
    KeyValuesAD catalog("OfflineBotKitCatalog");
    KeyValuesAD report("OfflineBotKitValidation");
    int checked = 0, invalid = 0;
    if (!catalog->LoadFromFile(filesystem, "addons/sourcemod/configs/offline_casual/bot_kits.cfg", "MOD"))
    {
        Warning("[Offline Casual] Bot kit catalogue missing.\n");
        return;
    }
    FOR_EACH_TRUE_SUBKEY(catalog, playerClass)
    {
        int classID = V_atoi(playerClass->GetName());
        FOR_EACH_TRUE_SUBKEY(playerClass, loadout)
        {
            COfflineBotKit kit;
            bool valid = classID >= TF_FIRST_NORMAL_CLASS && classID < TF_LAST_NORMAL_CLASS &&
                OfflineParseBotKit(kit, loadout->GetString("weapons"), classID, 0);
            auto entry = report->FindKey(playerClass->GetName(), true)->FindKey(loadout->GetName(), true);
            entry->SetInt("valid", valid);
            entry->SetString("weapons", loadout->GetString("weapons"));
            ++checked;
            if (!valid) { ++invalid; Warning("[Offline Casual] Invalid bot kit class=%d name=%s\n", classID, loadout->GetName()); }
        }
    }
    report->SetInt("checked", checked); report->SetInt("invalid", invalid);
    report->SaveToFile(filesystem, "addons/sourcemod/data/offline_casual/bot_kit_validation.cfg", "MOD");
    Msg("[Offline Casual] Bot kit schema validation: checked=%d invalid=%d\n", checked, invalid);
}

CON_COMMAND(oc_bot_loadouts_status, "Inspect profile kits and actual bot weapons/wearables.")
{
    KeyValuesAD equipment("OfflineBotEquipment");
    KeyValuesAD session("OfflineCasualSession");
    if (session->LoadFromFile(filesystem, "addons/sourcemod/configs/offline_casual/session.cfg", "MOD"))
        equipment->SetString("session", session->GetString("session"));
    for (int i = 1; i <= gpGlobals->maxClients; ++i)
    {
        auto player = ToTFPlayer(UTIL_PlayerByIndex(i));
        if (!player || !player->IsFakeClient()) continue;
        int playerClass = player->GetPlayerClass()->GetClassIndex();
        auto kit = OfflineBotKitFor(player, playerClass);
        char key[16]; V_snprintf(key, sizeof(key), "%d", i);
        auto entry = equipment->FindKey(key, true);
        entry->SetString("name", player->GetPlayerName()); entry->SetInt("class", playerClass);
        entry->SetInt("alive", player->IsAlive()); entry->SetString("archetype", kit ? kit->archetype.Get() : "stock/unmanaged");
        entry->SetString("outfit", kit ? kit->outfit.Get() : "");
        if (kit) for (int slot = LOADOUT_POSITION_HEAD; slot <= LOADOUT_POSITION_MISC2; ++slot)
        {
            if (!IsMiscSlot(slot) || !kit->slots[slot]) continue;
            char slotKey[16]; V_snprintf(slotKey, sizeof(slotKey), "%d", slot);
            entry->FindKey("cosmetics_expected", true)->SetInt(slotKey, kit->items[slot].GetItemDefIndex());
        }
        Msg("[Offline Casual] bot=%s class=%d alive=%d archetype=%s\n", player->GetPlayerName(), playerClass,
            player->IsAlive(), kit ? kit->archetype.Get() : "stock/unmanaged");
        for (int slot = 0; slot < MAX_WEAPONS; ++slot)
        {
            auto weapon = dynamic_cast<CTFWeaponBase *>(player->GetWeapon(slot));
            if (weapon)
            {
                auto item = weapon->GetAttributeContainer()->GetItem();
                const int definition = item->GetItemDefIndex();
                Msg("  actual weapon=%s definition=%d\n", weapon->GetClassname(), definition);
                char slotKey[16]; V_snprintf(slotKey, sizeof(slotKey), "%d", slot);
                entry->FindKey("weapons", true)->SetInt(slotKey, definition);
                auto finish = entry->FindKey("weapon_finishes", true)->FindKey(slotKey, true);
                finish->SetInt("definition", definition);
                finish->SetInt("quality", item->GetItemQuality());
                auto def = static_cast<CTFItemDefinition *>(item->GetStaticData());
                const int loadoutSlot = def ? def->GetLoadoutSlot(playerClass) : -1;
                if (kit && loadoutSlot >= 0 && loadoutSlot < CLASS_LOADOUT_POSITION_COUNT &&
                    kit->slots[loadoutSlot] &&
                    kit->items[loadoutSlot].GetItemID() == item->GetItemID())
                    finish->SetInt("base_definition", kit->baseDefinitions[loadoutSlot]);
                uint32 paint = 0, kills = 0;
                float streak = 0, wear = 0;
                auto strangeAttr = GetItemSchema()->GetAttributeDefinitionByName("kill eater");
                auto streakAttr = GetItemSchema()->GetAttributeDefinitionByName("killstreak tier");
                if (GetPaintKitDefIndex(item, &paint))
                {
                    finish->SetInt("skin", paint);
                    if (GetPaintKitWear(item, wear)) finish->SetFloat("wear", wear);
                }
                if (strangeAttr && FindAttribute_UnsafeBitwiseCast<attrib_value_t>(item, strangeAttr, &kills))
                    finish->SetInt("strange_kills", kills);
                if (streakAttr && FindAttribute_UnsafeBitwiseCast<attrib_value_t>(item, streakAttr, &streak))
                {
                    finish->SetInt("killstreak_tier", static_cast<int>(streak));
                    finish->SetInt("killstreak_kills", weapon->GetKillStreak());
                }
            }
        }
        for (int slot = 0; slot < player->GetNumWearables(); ++slot)
        {
            auto wearable = player->GetWearable(slot);
            if (wearable && wearable->GetAttributeContainer()->GetItem()->IsValid())
            {
                int definition = wearable->GetAttributeContainer()->GetItem()->GetItemDefIndex();
                Msg("  actual wearable=%s definition=%d\n", wearable->GetClassname(), definition);
                char slotKey[16]; V_snprintf(slotKey, sizeof(slotKey), "%d", slot);
                entry->FindKey("wearables", true)->SetInt(slotKey, definition);
                auto view = wearable->GetAttributeContainer()->GetItem();
                auto itemDef = static_cast<CTFItemDefinition *>(view->GetStaticData());
                if (itemDef && IsMiscSlot(itemDef->GetLoadoutSlot(playerClass)))
                {
                    auto cosmetic = entry->FindKey("cosmetics_actual", true)->FindKey(slotKey, true);
                    cosmetic->SetInt("definition", definition); cosmetic->SetInt("quality", view->GetItemQuality());
                    float particle = 0;
                    auto attribute = GetItemSchema()->GetAttributeDefinitionByName("attach particle effect");
                    FindAttribute_UnsafeBitwiseCast<attrib_value_t>(view, attribute, &particle);
                    cosmetic->SetInt("particle", static_cast<int>(particle));
                    float tint = 0;
                    auto tintAttr = GetItemSchema()->GetAttributeDefinitionByName("set item tint RGB");
                    if (tintAttr && FindAttribute_UnsafeBitwiseCast<attrib_value_t>(view, tintAttr, &tint))
                        cosmetic->SetInt("tint", static_cast<int>(tint));
                    cosmetic->SetString("model", STRING(wearable->GetModelName()));
                    cosmetic->SetInt("model_index", wearable->GetModelIndex());
                }
            }
        }
    }
    equipment->SaveToFile(filesystem, "addons/sourcemod/data/offline_casual/bot_equipment.cfg", "MOD");
}
#endif
