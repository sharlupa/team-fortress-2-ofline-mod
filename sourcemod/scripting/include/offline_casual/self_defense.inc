// SPDX-License-Identifier: GPL-3.0-only
int g_RecentAttacker[MAXPLAYERS+1];
float g_DefenseReady[MAXPLAYERS+1], g_DefenseUntil[MAXPLAYERS+1], g_DefenseNextCheck[MAXPLAYERS+1];
float g_EngineerDefenseUntil[MAXPLAYERS+1];
bool g_EngineerWasWorking[MAXPLAYERS+1];
int g_ThreatReacquisitions, g_EngineerDefenseInterrupts;

void ResetSelfDefense(int client)
{
    g_RecentAttacker[client] = INVALID_ENT_REFERENCE;
    g_DefenseReady[client] = g_DefenseUntil[client] = g_DefenseNextCheck[client] = 0.0;
    g_EngineerDefenseUntil[client] = 0.0;
    g_EngineerWasWorking[client] = false;
}

bool EngineerHoldingTools(int client)
{
    int held = GetEntPropEnt(client, Prop_Send, "m_hActiveWeapon");
    return held > MaxClients && (held == GetPlayerWeaponSlot(client, TFWeaponSlot_Melee) ||
        held == GetPlayerWeaponSlot(client, TFWeaponSlot_PDA) ||
        held == GetPlayerWeaponSlot(client, TFWeaponSlot_Item1) ||
        held == GetPlayerWeaponSlot(client, TFWeaponSlot_Item2) ||
        held == GetPlayerWeaponSlot(client, TFWeaponSlot_Building));
}

bool IsDirectThreat(int client, int enemy, Address sensor, float maxRange, bool checkFov)
{
    if (enemy < 1 || enemy > MaxClients || enemy == client || !IsClientInGame(enemy) ||
        !IsPlayerAlive(enemy) || GetClientTeam(enemy) < 2 || GetClientTeam(enemy) == GetClientTeam(client) ||
        TF2_IsPlayerInCondition(enemy, TFCond_Cloaked) ||
        TF2_IsPlayerInCondition(enemy, TFCond_Disguised)) return false;
    float here[3], there[3];
    GetClientAbsOrigin(client, here);
    GetClientAbsOrigin(enemy, there);
    return GetVectorDistance(here, there, true) <= maxRange * maxRange &&
        NavBotSensorInterface.IsAbleToSeeEntity(sensor, enemy, checkFov);
}

public void RecordDamageThreat(Event event, const char[] name, bool dontBroadcast)
{
    if (!g_Enabled || event.GetInt("damageamount") <= 0) return;
    int client = GetClientOfUserId(event.GetInt("userid"));
    int enemy = GetClientOfUserId(event.GetInt("attacker"));
    if (!client || g_Profile[client] < 0 || !enemy || client == enemy ||
        GetClientTeam(client) == GetClientTeam(enemy)) return;
    float now = GetGameTime();
    if (now < g_DefenseUntil[client]) return;
    g_RecentAttacker[client] = EntIndexToEntRef(enemy);
    g_EngineerWasWorking[client] = TF2_GetPlayerClass(client) == TFClass_Engineer && EngineerHoldingTools(client);
    // Serious threats get a reaction even on the lowest skill, with time
    // for the bot to turn and acquire a target through its normal sensor.
    g_DefenseReady[client] = now + 0.66 - 0.027 * float(g_Skills[g_Profile[client]]);
    g_DefenseUntil[client] = now + 2.6;
}

int EngineerDefenseWeapon(int client)
{
    for (int slot=TFWeaponSlot_Primary; slot <= TFWeaponSlot_Secondary; slot++) {
        int weapon = GetPlayerWeaponSlot(client, slot);
        if (WeaponDefinition(weapon) < 0) continue;
        char classname[64];
        GetEntityClassname(weapon, classname, sizeof(classname));
        // Wrangler and Short Circuit have other priorities; a shotgun,
        // Rescue Ranger, Pomson or pistol can cover a direct engagement.
        if (StrContains(classname, "tf_weapon_shotgun") != 0 &&
            !StrEqual(classname, "tf_weapon_sentry_revenge") &&
            !StrEqual(classname, "tf_weapon_drg_pomson") &&
            !StrEqual(classname, "tf_weapon_pistol")) continue;
        if (GetEntProp(weapon, Prop_Send, "m_iClip1") > 0 || WeaponReserveAmmo(client, weapon) > 0)
            return weapon;
    }
    return -1;
}

bool CanRespondToThreat(int client)
{
    return IsPlayerAlive(client) && !TF2_IsPlayerInCondition(client, TFCond_Taunting) &&
        !TF2_IsPlayerInCondition(client, TFCond_Dazed) && !TF2_IsPlayerInCondition(client, TFCond_Bonked);
}

public Action EngineerDefends(NavBot bot, float goal[3], NavBotRouteType &route)
{
    int client = bot.Index;
    int enemy = EntRefToEntIndex(g_RecentAttacker[client]);
    if (!g_Enabled || !CanRespondToThreat(client) || GetGameTime() >= g_EngineerDefenseUntil[client] ||
        !IsDirectThreat(client, enemy, bot.GetSensorInterface(), 570.0, false))
        return Plugin_Stop;
    int weapon = EngineerDefenseWeapon(client);
    if (weapon <= MaxClients) return Plugin_Stop;
    if (GetEntPropEnt(client, Prop_Send, "m_hActiveWeapon") != weapon)
        NavBotInventoryInterface.EquipWeapon(bot.GetInventoryInterface(), weapon);
    else {
        NavBotPlayerControllerInterface.AimAtEntity(bot.GetPlayerControllerInterface(), enemy, LOOK_COMBAT,
            0.25, "Offline Casual: defend during engineer work");
        NavBotCombatInterface.FireWeaponAt(bot.GetCombatInterface(), enemy);
    }
    return Plugin_Continue;
}

void UpdateSelfDefense(NavBot bot)
{
    int client = bot.Index;
    float now = GetGameTime();
    if (now >= g_DefenseUntil[client] || now < g_DefenseReady[client] || now < g_DefenseNextCheck[client]) return;
    g_DefenseNextCheck[client] = now + 0.18;
    TFClassType role = TF2_GetPlayerClass(client);
    if (role == TFClass_Spy || role == TFClass_Medic || !CanRespondToThreat(client)) return;

    Address sensor = bot.GetSensorInterface();
    int enemy = EntRefToEntIndex(g_RecentAttacker[client]);
    if (!IsDirectThreat(client, enemy, sensor, role == TFClass_Engineer ? 550.0 : 1250.0, false)) return;

    Address behavior = bot.GetBehaviorInterface();
    int current = NavBotSensorInterface.GetPrimaryKnownThreatIndex(sensor, true);
    if (current > 0 && current != enemy) return;
    if (role == TFClass_Engineer && (g_EngineerWasWorking[client] || EngineerHoldingTools(client)) &&
        !NavBotBehaviorInterface.IsRunningPluginCommand(behavior) &&
        !GetEntProp(client, Prop_Send, "m_bCarryingObject")) {
        int weapon = EngineerDefenseWeapon(client);
        if (weapon > MaxClients) {
            g_EngineerDefenseUntil[client] = now + 1.7;
            g_DefenseUntil[client] = 0.0;
            g_EngineerDefenseInterrupts++;
            bot.SendScriptedPluginCommand(EngineerDefends);
            return;
        }
    }
    if (current > 0 || NavBotBehaviorInterface.IsRunningPluginCommand(behavior)) return;
    Address control = bot.GetPlayerControllerInterface();
    NavBotPlayerControllerInterface.AimAtEntity(control, enemy, LOOK_COMBAT, 0.25, "Offline Casual: visible damage source");
    if (!NavBotSensorInterface.IsAbleToSeeEntity(sensor, enemy, true)) return;
    // Native combat still checks the weapon's range, aim, reload and line of fire.
    NavBotCombatInterface.FireWeaponAt(bot.GetCombatInterface(), enemy);
    g_ThreatReacquisitions++;
    g_DefenseUntil[client] = 0.0;
}
