// SPDX-License-Identifier: GPL-3.0-only
// Cycle the real Vaccinator through reload inputs; never change its properties.
ConVar g_VaccinatorEnabled;
int g_VaccThreat[MAXPLAYERS+1], g_VaccWanted[MAXPLAYERS+1];
int g_VaccCycles[MAXPLAYERS+1], g_VaccMatches[MAXPLAYERS+1];
float g_VaccReactAt[MAXPLAYERS+1], g_VaccNextInput[MAXPLAYERS+1];
bool g_VaccRelease[MAXPLAYERS+1], g_VaccConfirmed[MAXPLAYERS+1];

void ResetVaccinator(int client, bool counters = false)
{
    g_VaccThreat[client] = INVALID_ENT_REFERENCE;
    g_VaccWanted[client] = -1;
    g_VaccReactAt[client] = g_VaccNextInput[client] = 0.0;
    g_VaccRelease[client] = g_VaccConfirmed[client] = false;
    if (counters) g_VaccCycles[client] = g_VaccMatches[client] = 0;
}

int VisibleWeaponResistance(int weapon)
{
    if (weapon <= MaxClients || !IsValidEntity(weapon)) return -1;
    char name[64]; GetEntityClassname(weapon, name, sizeof(name));
    // Fireball must be tested before the general rocket-launcher prefix.
    if (StrEqual(name, "tf_weapon_flamethrower") || StrContains(name, "tf_weapon_flaregun") == 0 ||
        StrEqual(name, "tf_weapon_rocketlauncher_fireball")) return 2;
    if (StrContains(name, "tf_weapon_rocketlauncher") == 0 || StrEqual(name, "tf_weapon_grenadelauncher") ||
        StrEqual(name, "tf_weapon_pipebomblauncher") || StrEqual(name, "tf_weapon_cannon")) return 1;
    if (StrContains(name, "tf_weapon_shotgun") == 0 || StrContains(name, "tf_weapon_pistol") == 0 ||
        StrContains(name, "tf_weapon_handgun_scout") == 0 || StrContains(name, "tf_weapon_sniperrifle") == 0 ||
        StrContains(name, "tf_weapon_smg") == 0 || StrEqual(name, "tf_weapon_charged_smg") ||
        StrEqual(name, "tf_weapon_minigun") || StrEqual(name, "tf_weapon_scattergun") ||
        StrEqual(name, "tf_weapon_soda_popper") || StrEqual(name, "tf_weapon_pep_brawler_blaster") ||
        StrEqual(name, "tf_weapon_sentry_revenge") || StrEqual(name, "tf_weapon_revolver")) return 0;
    // Melee and unclassified weapons do not justify inventing a damage type.
    return -1;
}

void UpdateVaccinator(NavBot bot)
{
    int client = bot.Index, p = g_Profile[client];
    float now = GetGameTime();
    Address control = bot.GetPlayerControllerInterface();
    if (g_VaccRelease[client]) {
        NavBotPlayerControllerInterface.ReleaseButtonByID(control, NAVBOT_BUTTON_RELOAD);
        g_VaccRelease[client] = false;
        // Leave a real released input frame before the next reload edge.
        g_VaccNextInput[client] = now + 0.20;
        return;
    }
    if (!g_UseWeapons || !g_VaccinatorEnabled.BoolValue || TF2_GetPlayerClass(client) != TFClass_Medic ||
        g_Skills[p] < 5 || TF2_IsPlayerInCondition(client, TFCond_Taunting) ||
        TF2_IsPlayerInCondition(client, TFCond_Dazed)) {
        g_VaccWanted[client] = -1; g_VaccThreat[client] = INVALID_ENT_REFERENCE;
        return;
    }
    int medigun = GetPlayerWeaponSlot(client, TFWeaponSlot_Secondary);
    if (WeaponDefinition(medigun) != 998 || GetEntPropEnt(client, Prop_Send, "m_hActiveWeapon") != medigun ||
        !HasEntProp(medigun, Prop_Send, "m_nChargeResistType") || GetEntProp(medigun, Prop_Send, "m_bChargeRelease")) {
        g_VaccWanted[client] = -1; g_VaccThreat[client] = INVALID_ENT_REFERENCE;
        return;
    }
    if (now < g_VaccNextInput[client]) return;
    g_VaccNextInput[client] = now + 0.15;
    Address sensor = bot.GetSensorInterface();
    int threat = NavBotSensorInterface.GetPrimaryKnownThreatIndex(sensor, true);
    int wanted = -1;
    if (threat >= 1 && threat <= MaxClients && IsClientInGame(threat) && IsPlayerAlive(threat) &&
        !TF2_IsPlayerInCondition(threat, TFCond_Cloaked) && !TF2_IsPlayerInCondition(threat, TFCond_Disguised) &&
        NavBotSensorInterface.IsEnemy(sensor, threat) &&
        NavBotSensorInterface.IsAbleToSeeEntity(sensor, threat, true))
        wanted = VisibleWeaponResistance(GetEntPropEnt(threat, Prop_Send, "m_hActiveWeapon"));
    if (wanted < 0) {
        g_VaccWanted[client] = -1; g_VaccThreat[client] = INVALID_ENT_REFERENCE;
        return;
    }
    int reference = EntIndexToEntRef(threat);
    if (reference != g_VaccThreat[client] || wanted != g_VaccWanted[client]) {
        g_VaccThreat[client] = reference; g_VaccWanted[client] = wanted;
        g_VaccReactAt[client] = now + 1.05 - float(g_Skills[p]) * 0.035;
        g_VaccConfirmed[client] = false;
    }
    if (now < g_VaccReactAt[client]) return;
    int current = GetEntProp(medigun, Prop_Send, "m_nChargeResistType");
    if (current < 0 || current > 2) return;
    if (current == wanted) {
        if (!g_VaccConfirmed[client]) { g_VaccMatches[client]++; g_VaccConfirmed[client] = true; }
        return;
    }
    NavBotPlayerControllerInterface.PressButtonByID(control, NAVBOT_BUTTON_RELOAD);
    g_VaccRelease[client] = true;
    g_VaccCycles[client]++;
}

void WriteVaccinatorStatus(KeyValues kv, int client)
{
    int medigun = GetPlayerWeaponSlot(client, TFWeaponSlot_Secondary);
    int current = -1;
    if (WeaponDefinition(medigun) == 998 && HasEntProp(medigun, Prop_Send, "m_nChargeResistType"))
        current = GetEntProp(medigun, Prop_Send, "m_nChargeResistType");
    kv.SetNum("vaccinator_resist", current);
    kv.SetNum("vaccinator_wanted", g_VaccWanted[client]);
    kv.SetNum("vaccinator_reload_inputs", g_VaccCycles[client]);
    kv.SetNum("vaccinator_matches", g_VaccMatches[client]);
}
