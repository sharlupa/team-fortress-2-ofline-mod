// SPDX-License-Identifier: GPL-3.0-only
// Short weapon sequences; movement, aim limits and hit tests remain NavBot/TF2.
enum ComboPhase { Combo_Idle, Combo_Ignite, Combo_Flare, Combo_Melee, Combo_Airblast }
ComboPhase g_ComboPhase[MAXPLAYERS+1];
int g_ComboTarget[MAXPLAYERS+1], g_ComboAttempts[MAXPLAYERS+1], g_ComboBurns[MAXPLAYERS+1];
int g_ComboFlares[MAXPLAYERS+1], g_ComboMelees[MAXPLAYERS+1], g_ComboAborts[MAXPLAYERS+1];
int g_ComboShots[MAXPLAYERS+1], g_ComboAirblasts[MAXPLAYERS+1];
int g_ComboAirblastAmmo[MAXPLAYERS+1], g_ComboAirblastFlares[MAXPLAYERS+1];
float g_ComboReactAt[MAXPLAYERS+1], g_ComboUntil[MAXPLAYERS+1], g_ComboNext[MAXPLAYERS+1];
float g_ComboFireAt[MAXPLAYERS+1];
bool g_ComboSelected[MAXPLAYERS+1], g_ComboAfterAirblast[MAXPLAYERS+1];
ConVar g_ComboEnabled;


void ResetCombo(int client, bool counters = false)
{
    g_ComboPhase[client] = Combo_Idle;
    g_ComboTarget[client] = INVALID_ENT_REFERENCE;
    g_ComboReactAt[client] = g_ComboUntil[client] = g_ComboNext[client] = 0.0;
    g_ComboSelected[client] = false;
    if (counters) {
        g_ComboAttempts[client] = g_ComboBurns[client] = g_ComboFlares[client] = 0;
        g_ComboMelees[client] = g_ComboAborts[client] = 0;
        g_ComboShots[client] = g_ComboAirblasts[client] = 0;
        g_ComboAirblastFlares[client] = 0;
    }
}

void EndCombo(int client, float now, bool aborted)
{
    if (aborted && g_ComboPhase[client] != Combo_Idle) g_ComboAborts[client]++;
    g_ComboPhase[client] = Combo_Idle;
    g_ComboSelected[client] = false;
    g_ComboNext[client] = now + 2.0 + float(15-g_Skills[g_Profile[client]]) * 0.16;
}

bool ComboHasAmmo(int client, int weapon)
{
    return GetEntProp(weapon, Prop_Send, "m_iClip1") > 0 || WeaponReserveAmmo(client, weapon) > 0;
}

bool ComboOpponentClosing(int client, int target, const float here[3], const float there[3])
{
    float direction[3], ownVelocity[3], opponentVelocity[3];
    MakeVectorFromPoints(here, there, direction);
    direction[2] = 0.0;
    NormalizeVector(direction, direction);
    GetEntPropVector(client, Prop_Data, "m_vecVelocity", ownVelocity);
    GetEntPropVector(target, Prop_Data, "m_vecVelocity", opponentVelocity);
    return GetVectorDotProduct(opponentVelocity, direction) < -100.0 &&
        GetVectorDotProduct(opponentVelocity, direction) - GetVectorDotProduct(ownVelocity, direction) < -120.0;
}

void BeginComboFlare(int client, int flareGun, float now, bool afterAirblast = false)
{
    g_ComboPhase[client] = Combo_Flare;
    g_ComboUntil[client] = now + 1.3;
    g_ComboFireAt[client] = GetEntPropFloat(flareGun, Prop_Send, "m_flLastFireTime");
    g_ComboSelected[client] = false;
    g_ComboAfterAirblast[client] = afterAirblast;
}

bool UpdatePyroCombo(NavBot bot)
{
    int client = bot.Index, p = g_Profile[client];
    float now = GetGameTime();
    if (!g_UseWeapons || !g_ComboEnabled.BoolValue || TF2_GetPlayerClass(client) != TFClass_Pyro ||
        g_Skills[p] < 6 || bot.GetHealthState() == NAVBOT_HEALTH_CRITICAL ||
        TF2_IsPlayerInCondition(client, TFCond_Taunting) || TF2_IsPlayerInCondition(client, TFCond_Dazed) ||
        NavBotBehaviorInterface.IsRunningPluginCommand(bot.GetBehaviorInterface())) {
        if (g_ComboPhase[client] != Combo_Idle) EndCombo(client, now, true);
        return false;
    }
    int primary = GetPlayerWeaponSlot(client, TFWeaponSlot_Primary);
    int secondary = GetPlayerWeaponSlot(client, TFWeaponSlot_Secondary);
    int melee = GetPlayerWeaponSlot(client, TFWeaponSlot_Melee);
    // Inspect current entities, not the profile's preferred class before a switch.
    if (WeaponDefinition(primary) != 215 || WeaponDefinition(secondary) != 39 || WeaponDefinition(melee) != 38) {
        if (g_ComboPhase[client] != Combo_Idle) EndCombo(client, now, true);
        return false;
    }
    Address sensor = bot.GetSensorInterface();
    int target = NavBotSensorInterface.GetPrimaryKnownThreatIndex(sensor, true);
    if (target < 1 || target > MaxClients || !IsClientInGame(target) || !IsPlayerAlive(target) ||
        GetClientTeam(target) == GetClientTeam(client) ||
        !NavBotSensorInterface.IsAbleToSeeEntity(sensor, target, true) ||
        TF2_IsPlayerInCondition(target, TFCond_Ubercharged) || TF2_IsPlayerInCondition(target, TFCond_UberchargedHidden) ||
        TF2_IsPlayerInCondition(target, TFCond_UberchargedCanteen) || TF2_IsPlayerInCondition(target, TFCond_Bonked)) {
        if (g_ComboPhase[client] != Combo_Idle) EndCombo(client, now, true);
        g_ComboTarget[client] = INVALID_ENT_REFERENCE;
        return false;
    }
    int reference = EntIndexToEntRef(target);
    if (g_ComboTarget[client] != reference) {
        if (g_ComboPhase[client] != Combo_Idle) EndCombo(client, now, true);
        g_ComboTarget[client] = reference;
        g_ComboReactAt[client] = now + 0.65 - float(g_Skills[p]) * 0.025;
    }
    float here[3], there[3]; GetClientAbsOrigin(client, here); GetClientAbsOrigin(target, there);
    float distance = GetVectorDistance(here, there);
    bool burning = TF2_IsPlayerInCondition(target, TFCond_OnFire);
    if (g_ComboPhase[client] == Combo_Flare &&
        GetEntPropFloat(secondary, Prop_Send, "m_flLastFireTime") > g_ComboFireAt[client]) {
        g_ComboShots[client]++;
        if (g_ComboAfterAirblast[client]) g_ComboAirblastFlares[client]++;
        EndCombo(client, now, false); return false;
    }
    if (g_ComboPhase[client] == Combo_Idle) {
        if (now < g_ComboNext[client] || now < g_ComboReactAt[client] || distance > 330.0) return false;
        if (!burning && !ComboHasAmmo(client, primary)) return false;
        g_ComboNext[client] = now + 1.0;
        if (GetRandomFloat(0.0, 1.0) > 0.30 + float(g_Skills[p]-6)*0.06) return false;
        g_ComboPhase[client] = Combo_Ignite;
        g_ComboUntil[client] = now + 1.1;
        g_ComboAttempts[client]++;
    }
    if (distance > 650.0 || now > g_ComboUntil[client]) {
        EndCombo(client, now, true); return false;
    }
    if (g_ComboPhase[client] == Combo_Ignite && burning) {
        g_ComboBurns[client]++;
        if (g_Skills[p] >= 10 && distance >= 90.0 && distance <= 155.0 && ComboHasAmmo(client, secondary) &&
            WeaponReserveAmmo(client, primary) >= 25 && ComboOpponentClosing(client, target, here, there)) {
            g_ComboPhase[client] = Combo_Airblast;
            g_ComboUntil[client] = now + 0.8;
            g_ComboFireAt[client] = 0.0;
            g_ComboAirblastAmmo[client] = 0;
        } else if (distance <= 90.0 && g_Skills[p] >= 10) {
            g_ComboPhase[client] = Combo_Melee;
            g_ComboUntil[client] = now + 0.8;
            g_ComboSelected[client] = false;
        } else if (ComboHasAmmo(client, secondary)) {
            BeginComboFlare(client, secondary, now);
        } else {
            EndCombo(client, now, false); return false;
        }
    }
    if (g_ComboPhase[client] != Combo_Ignite && (!burning ||
        (g_ComboPhase[client] == Combo_Melee && distance > 125.0))) {
        // An Axtinguisher hit itself removes afterburn. Release the sequence.
        EndCombo(client, now, burning || g_ComboPhase[client] != Combo_Melee); return false;
    }
    if (g_ComboPhase[client] == Combo_Airblast) {
        float readyAt = GetEntPropFloat(primary, Prop_Send, "m_flNextSecondaryAttack");
        int ammo = WeaponReserveAmmo(client, primary);
        if (g_ComboAirblastAmmo[client] > 0 && readyAt > g_ComboFireAt[client] && ammo < g_ComboAirblastAmmo[client]) {
            g_ComboAirblasts[client]++;
            BeginComboFlare(client, secondary, now, true);
        } else {
            if (distance > 175.0 || ammo < 25) {
                EndCombo(client, now, true); return false;
            }
            if (!EquipForTactic(bot, primary)) return true;
            Address controller = bot.GetPlayerControllerInterface();
            NavBotPlayerControllerInterface.AimAtEntity(controller, target, LOOK_PRIORITY, 0.20, "Combo airblast");
            if (readyAt <= now && NavBotPlayerControllerInterface.IsAimOnTarget(controller)) {
                g_ComboFireAt[client] = readyAt;
                g_ComboAirblastAmmo[client] = ammo;
                NavBotPlayerControllerInterface.PressButtonByID(controller, NAVBOT_BUTTON_ATTACKSEC, 0.12);
            }
            return true;
        }
    }
    int weapon = g_ComboPhase[client] == Combo_Ignite ? primary :
        (g_ComboPhase[client] == Combo_Flare ? secondary : melee);
    if (!EquipForTactic(bot, weapon)) return true;
    if (!g_ComboSelected[client] && g_ComboPhase[client] != Combo_Ignite) {
        // Selection counters require the engine's actual active weapon to match.
        if (g_ComboPhase[client] == Combo_Flare) g_ComboFlares[client]++;
        else g_ComboMelees[client]++;
        g_ComboSelected[client] = true;
    }
    NavBotCombatInterface.FireWeaponAt(bot.GetCombatInterface(), target, true);
    return true;
}

