// SPDX-License-Identifier: GPL-3.0-only
// Low-frequency decisions layered on NavBot's native objective/class behavior.
// Ally information is usable only after a sensor FOV + LOS check.
float g_NextDecision[MAXPLAYERS+1];

public void OnPreNavBotUpdate(NavBot bot)
{
    if (!g_Enabled || !bot.IsAlive) return;
    int client = bot.Index, p = g_Profile[client];
    if (p < 0) return;
    if (UpdatePyroCombo(bot)) return;
    if (UpdateGardener(bot)) return;
    if (UpdateHeavySupport(bot)) return;
    UpdateVaccinator(bot);
    UpdateSelfDefense(bot);
    UpdateNavigationRecovery(bot);
    if (GetGameTime() < g_NextDecision[client]) return;
    g_NextDecision[client] = GetGameTime() + GetRandomFloat(6.0, 12.0);
    Address behavior = bot.GetBehaviorInterface();
    if (NavBotBehaviorInterface.IsRunningPluginCommand(behavior)) return;
    Address sensor = bot.GetSensorInterface();
    if (NavBotSensorInterface.GetPrimaryKnownThreatIndex(sensor, true) > 0) return;
    // Skill changes decisions as well as aim. Novices rarely coordinate.
    float skill = float(g_Skills[p]) / 15.0;
    float teamwork = 0.10 + skill*0.65;
    if (g_Style[p] == Style_Social) teamwork += 0.15;
    else if (g_Style[p] == Style_Aggressive) teamwork -= 0.08;
    if (GetRandomFloat(0.0, 1.0) > teamwork) return;
    TFClassType role = TFClass_Unknown;
    if (bot.GetHealthState() != NAVBOT_HEALTH_OK) role = TFClass_Medic;
    else if (TF2_GetPlayerClass(client) == TFClass_Pyro &&
        WeaponDefinition(GetPlayerWeaponSlot(client, TFWeaponSlot_Melee)) == 153) role = TFClass_Engineer;
    if (role == TFClass_Unknown) return;
    float here[3]; GetClientAbsOrigin(client, here);
    int chosen;
    float nearest = 1000.0;
    for (int ally=1; ally<=MaxClients; ally++) {
        if (ally == client || !IsClientInGame(ally) || !IsPlayerAlive(ally) ||
            GetClientTeam(ally) != GetClientTeam(client) || TF2_GetPlayerClass(ally) != role) continue;
        if (!NavBotSensorInterface.IsAbleToSeeEntity(sensor, ally, true)) continue;
        float position[3]; GetClientAbsOrigin(ally, position);
        float distance = GetVectorDistance(here, position);
        if (distance < nearest) { nearest = distance; chosen = ally; }
    }
    if (chosen > 0) bot.SendPluginCommand(NAVBOT_PLUGINCMD_FOLLOW_ENTITY, chosen, 6.0, 200.0);
}
