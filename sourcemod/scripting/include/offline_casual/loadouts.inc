// SPDX-License-Identifier: GPL-3.0-only
bool ValidWeaponList(const char[] text)
{
    int length = strlen(text);
    if (length == 0) return false;
    for (int i=0; i<length; i++) if ((text[i]<'0' || text[i]>'9') && text[i]!=',') return false;
    return true;
}

int WeaponDefinition(int weapon)
{
    return weapon > MaxClients && IsValidEntity(weapon) && HasEntProp(weapon, Prop_Send, "m_iItemDefinitionIndex")
        ? GetEntProp(weapon, Prop_Send, "m_iItemDefinitionIndex") : -1;
}


int WeaponReserveAmmo(int client, int weapon)
{
    int ammo = GetEntProp(weapon, Prop_Send, "m_iPrimaryAmmoType");
    return ammo >= 0 && ammo < GetEntPropArraySize(client, Prop_Send, "m_iAmmo") ?
        GetEntProp(client, Prop_Send, "m_iAmmo", _, ammo) : 0;
}

bool EquipForTactic(NavBot bot, int weapon)
{
    int client = bot.Index;
    NavBotCombatInterface.Disable(bot.GetCombatInterface(), 0.25);
    if (GetEntPropEnt(client, Prop_Send, "m_hActiveWeapon") != weapon) {
        NavBotInventoryInterface.EquipWeapon(bot.GetInventoryInterface(), weapon);
        return false;
    }
    return true;
}

bool NativeBotLoadouts()
{
    return FindConVar("oc_native_bot_loadouts") != null;
}

bool WeaponsAvailable()
{
    return NativeBotLoadouts() || (CommandExists("sm_rndsetweapon") && CommandExists("sm_rndsetslotweapon") &&
        GetFeatureStatus(FeatureType_Native, "TF2Econ_IsValidItemDefinition") == FeatureStatus_Available);
}

void ConfigureRandomizer()
{
    if (NativeBotLoadouts()) {
        ConVar randomizer = FindConVar("randomizer_enabled");
        if (randomizer != null) randomizer.BoolValue = false;
        LogMessage("OC native bot loadouts enabled; Randomizer is not required");
        return;
    }
    if (!WeaponsAvailable()) { LogError("OC weapon bridge disabled: Randomizer/TF Econ Data unavailable"); g_UseWeapons = false; return; }
    // Disable upstream's random class/weapon/cosmetic triggers on this isolated server.
    char names[][] = {"randomizer_class", "randomizer_weapons", "randomizer_cosmetics", "randomizer_rune", "randomizer_spells"};
    for (int i=0; i<sizeof(names); i++) {
        ConVar convar = FindConVar(names[i]);
        if (convar != null) convar.SetString("");
    }
    FindConVar("randomizer_enabled").BoolValue = true;
}

public Action EquipAfterSpawn(Handle timer, any userid)
{
    int client = GetClientOfUserId(userid);
    if (!g_Enabled || client == 0 || !IsClientInGame(client) || !IsPlayerAlive(client)) return Plugin_Stop;
    int profile = g_Profile[client];
    if (IsRareSpy(client) && TF2_GetPlayerClass(client) != TFClass_Spy) {
        TF2_SetPlayerClass(client, TFClass_Spy);
        TF2_RespawnPlayer(client);
        return Plugin_Stop;
    }
    if (profile >= 0 && g_InitialClassPending[client] && GetClientTeam(client) >= 2) {
        g_InitialClassPending[client] = false;
        if (TF2_GetPlayerClass(client) != TF2_GetClass(g_Classes[profile])) {
            NavBot bot = NavBotManager.GetNavBotByIndex(client);
            if (!bot.IsNull) {
                char command[64];
                Format(command, sizeof(command), "joinclass %s", g_Classes[profile]);
                bot.DelayedFakeClientCommand(command);
            }
        }
    }
    if (!g_UseWeapons || !WeaponsAvailable()) return Plugin_Stop;
    if (NativeBotLoadouts()) {
        // SDK equips before spawn; refresh NavBot's cached weapon wrappers too.
        NavBot bot = NavBotManager.GetNavBotByIndex(client);
        if (!bot.IsNull) NavBotInventoryInterface.RequestUpdate(bot.GetInventoryInterface());
        return Plugin_Stop;
    }
    int p = g_Profile[client];
    if (p < 0 || TF2_GetPlayerClass(client) != TF2_GetClass(g_Classes[p])) return Plugin_Stop;
    char indices[8][12];
    int count = ExplodeString(g_Weapons[p], ",", indices, sizeof(indices), sizeof(indices[]));
    for (int i=0; i<count; i++) {
        int index = StringToInt(indices[i]);
        if (!TF2Econ_IsValidItemDefinition(index) || TF2Econ_GetItemLoadoutSlot(index, TF2_GetPlayerClass(client)) < 0) {
            LogError("OC invalid weapon def=%d profile=%d; stock retained", index, p);
            return Plugin_Stop;
        }
    }
    ServerCommand("sm_rndsetweapon #%d %s", userid, g_Weapons[p]);
    return Plugin_Stop;
}

void ShowWeapons(int client)
{
    if (NativeBotLoadouts()) { PrintToChat(client, "[Offline Casual] Choose your equipment in the normal TF2 loadout menu. Bot kits are assigned by profile."); return; }
    if (!WeaponsAvailable()) return;
    KeyValues kv = new KeyValues("OfflineCasualWeapons");
    char path[PLATFORM_MAX_PATH];
    BuildPath(Path_SM, path, sizeof(path), "configs/offline_casual/weapons.cfg");
    Menu menu = new Menu(WeaponHandler);
    menu.SetTitle("Local weapons / current class");
    if (kv.ImportFromFile(path) && kv.GotoFirstSubKey()) {
        do {
            char key[16], label[96];
            kv.GetSectionName(key, sizeof(key));
            int index = StringToInt(key);
            if (!TF2Econ_IsValidItemDefinition(index) || TF2Econ_GetItemLoadoutSlot(index, TF2_GetPlayerClass(client)) < 0) continue;
            kv.GetString("name", label, sizeof(label));
            menu.AddItem(key, label);
        } while (kv.GotoNextKey());
    }
    delete kv;
    menu.Display(client, 60);
}

public int WeaponHandler(Menu menu, MenuAction action, int client, int item)
{
    if (action == MenuAction_End) delete menu;
    else if (action == MenuAction_Select && !NativeBotLoadouts() && LocalHuman(client) && g_Enabled && g_UseWeapons && WeaponsAvailable() && IsPlayerAlive(client)) {
        char key[16]; menu.GetItem(item, key, sizeof(key));
        int index = StringToInt(key);
        if (TF2Econ_IsValidItemDefinition(index) && TF2Econ_GetItemLoadoutSlot(index, TF2_GetPlayerClass(client)) >= 0)
            ServerCommand("sm_rndsetslotweapon #%d %d", GetClientUserId(client), index);
    }
    return 0;
}
