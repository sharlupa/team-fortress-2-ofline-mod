// SPDX-License-Identifier: GPL-3.0-only
ConVar g_HeavySupportEnabled;
int g_HeavyFoodTarget[MAXPLAYERS+1], g_HeavyFoodPendingAmmo[MAXPLAYERS+1];
int g_HeavyFoodAttempts[MAXPLAYERS+1], g_HeavyFoodShared[MAXPLAYERS+1];
float g_HeavyFoodNext[MAXPLAYERS+1], g_HeavyFoodReady[MAXPLAYERS+1], g_HeavyFoodUntil[MAXPLAYERS+1];

void ResetHeavySupport(int client, bool counters = false)
{
    g_HeavyFoodTarget[client] = INVALID_ENT_REFERENCE;
    g_HeavyFoodPendingAmmo[client] = 0;
    g_HeavyFoodNext[client] = 0.0;
    if (counters) g_HeavyFoodAttempts[client] = g_HeavyFoodShared[client] = 0;
}

void FinishHeavySupport(int client, float now)
{
    ResetHeavySupport(client);
    g_HeavyFoodNext[client] = now + 2.5;
}

float HealthFraction(int client)
{
    int resource = GetPlayerResourceEntity();
    int maximum = resource > MaxClients ? GetEntProp(resource, Prop_Send, "m_iMaxHealth", _, client) : 0;
    return maximum > 0 ? float(GetClientHealth(client)) / float(maximum) : 1.0;
}

bool HeavyFoodEligible(int client, int ally, Address sensor, float healthLimit)
{
    return ally > 0 && ally <= MaxClients && ally != client && IsClientInGame(ally) && IsPlayerAlive(ally) &&
        GetClientTeam(client) == GetClientTeam(ally) && HealthFraction(ally) <= healthLimit &&
        !TF2_IsPlayerInCondition(ally, TFCond_Cloaked) &&
        NavBotSensorInterface.IsAbleToSeeEntity(sensor, ally, true);
}

public bool HeavyFoodTraceFilter(int entity, int contentsMask)
{
    // The launch starts inside the Heavy's own collision hull.
    return entity <= 0 || entity > MaxClients;
}

bool HeavyFoodAim(int client, int ally, float aim[3])
{
    float from[3], dest[3], horizontal[3];
    GetClientEyePosition(client, from);
    GetClientAbsOrigin(ally, dest);
    from[2] -= 8.0;
    dest[2] += 17.0;
    MakeVectorFromPoints(from, dest, horizontal);
    float height = horizontal[2];
    horizontal[2] = 0.0;
    float distance = NormalizeVector(horizontal, horizontal);
    if (distance < 72.0 || distance > 285.0 || FloatAbs(height + 50.0) > 90.0) return false;

    // CTFLunchBox launches at 500 units/s and subtracts ten degrees
    // from eye pitch. Choose the low arc toward the recipient's feet.
    float gravity = g_ServerGravity.FloatValue;
    float speedSquared = 250000.0;
    float discriminant = speedSquared * speedSquared - gravity *
        (gravity * distance * distance + 2.0 * height * speedSquared);
    if (discriminant < 0.0 || gravity <= 0.0) return false;
    float slope = (speedSquared - SquareRoot(discriminant)) / (gravity * distance);
    float midpoint[3];
    for (int axis=0; axis<2; axis++) midpoint[axis] = from[axis] + horizontal[axis] * distance * 0.5;
    midpoint[2] = from[2] + distance * slope * 0.5 -
        gravity * distance * distance * (1.0 + slope * slope) / (8.0 * speedSquared);
    float mins[3] = {-17.0, -17.0, -10.0}, maxs[3] = {17.0, 17.0, 10.0};
    TR_TraceHullFilter(from, midpoint, mins, maxs, MASK_SOLID_BRUSHONLY, HeavyFoodTraceFilter);
    if (TR_DidHit()) return false;
    TR_TraceHullFilter(midpoint, dest, mins, maxs, MASK_SOLID_BRUSHONLY, HeavyFoodTraceFilter);
    if (TR_DidHit()) return false;

    float angles[3], direction[3];
    GetVectorAngles(horizontal, angles);
    angles[0] = 10.0 - ArcTangent(slope) * 180.0 / FLOAT_PI;
    GetAngleVectors(angles, direction, NULL_VECTOR, NULL_VECTOR);
    GetClientEyePosition(client, from);
    for (int axis=0; axis<3; axis++) aim[axis] = from[axis] + direction[axis] * 320.0;
    return true;
}

bool UpdateHeavySupport(NavBot bot)
{
    int client = bot.Index, profile = g_Profile[client], skill = g_Skills[profile];
    float now = GetGameTime();
    bool serving = g_HeavyFoodTarget[client] != INVALID_ENT_REFERENCE;
    if (!g_UseWeapons || !g_HeavySupportEnabled.BoolValue || TF2_GetPlayerClass(client) != TFClass_Heavy || skill < 6) {
        if (serving) FinishHeavySupport(client, now);
        return false;
    }
    if (now < g_HeavyFoodNext[client]) return false;
    int food = GetPlayerWeaponSlot(client, TFWeaponSlot_Secondary);
    if (WeaponDefinition(food) < 0 || WeaponDefinition(food) == 311) {
        if (serving) FinishHeavySupport(client, now);
        return false;
    }
    char classname[32]; GetEntityClassname(food, classname, sizeof(classname));
    if (!StrEqual(classname, "tf_weapon_lunchbox")) {
        if (serving) FinishHeavySupport(client, now);
        return false;
    }

    int ammo = WeaponReserveAmmo(client, food);
    if (g_HeavyFoodPendingAmmo[client] > 0 && ammo < g_HeavyFoodPendingAmmo[client]) {
        g_HeavyFoodShared[client]++;
        FinishHeavySupport(client, now);
        return false;
    }
    Address sensor = bot.GetSensorInterface();
    float ownLimit = g_Style[profile] == Style_Cautious ? 0.68 : 0.46;
    if (ammo == 0 || HealthFraction(client) < ownLimit ||
        TF2_IsPlayerInCondition(client, TFCond_Taunting) || TF2_IsPlayerInCondition(client, TFCond_Dazed) ||
        NavBotBehaviorInterface.IsRunningPluginCommand(bot.GetBehaviorInterface()) ||
        NavBotSensorInterface.GetPrimaryKnownThreatIndex(sensor, true) > 0) {
        if (serving) FinishHeavySupport(client, now);
        else g_HeavyFoodNext[client] = now + 0.6;
        return false;
    }

    float limit = 0.43 + 0.012 * float(skill);
    if (g_Style[profile] == Style_Social) limit += 0.10;
    else if (g_Style[profile] == Style_Aggressive) limit -= 0.10;
    float aim[3];
    if (!serving) {
        int recipient;
        float priority = 0.0;
        float here[3]; GetClientAbsOrigin(client, here);
        for (int ally=1; ally<=MaxClients; ally++) {
            if (!IsClientInGame(ally) || !IsPlayerAlive(ally) || GetClientTeam(ally) != GetClientTeam(client) || ally == client)
                continue;
            float there[3]; GetClientAbsOrigin(ally, there);
            float distance = GetVectorDistance(here, there);
            if (distance < 72.0 || distance > 295.0 || !HeavyFoodEligible(client, ally, sensor, limit) ||
                !HeavyFoodAim(client, ally, aim)) continue;
            float score = 1.0 - HealthFraction(ally) - distance * 0.0005;
            if (score > priority) { priority = score; recipient = ally; }
        }
        if (recipient == 0) {
            g_HeavyFoodNext[client] = now + 0.65;
            return false;
        }
        g_HeavyFoodTarget[client] = EntIndexToEntRef(recipient);
        g_HeavyFoodAttempts[client]++;
        g_HeavyFoodReady[client] = now + 0.95 - float(skill) * 0.035;
        g_HeavyFoodUntil[client] = g_HeavyFoodReady[client] + 1.35;
        return false;
    }

    int recipient = EntRefToEntIndex(g_HeavyFoodTarget[client]);
    if (now > g_HeavyFoodUntil[client] || !HeavyFoodEligible(client, recipient, sensor, limit) ||
        !HeavyFoodAim(client, recipient, aim)) {
        FinishHeavySupport(client, now);
        return false;
    }
    if (now < g_HeavyFoodReady[client]) return false;
    if (!EquipForTactic(bot, food)) return true;
    Address controller = bot.GetPlayerControllerInterface();
    NavBotPlayerControllerInterface.AimAtPos(controller, aim, LOOK_SUPPORT, 0.18, "Share food");
    float eyes[3], angles[3], view[3], desired[3];
    GetClientEyePosition(client, eyes);
    GetClientEyeAngles(client, angles);
    GetAngleVectors(angles, view, NULL_VECTOR, NULL_VECTOR);
    MakeVectorFromPoints(eyes, aim, desired);
    NormalizeVector(desired, desired);
    if (g_HeavyFoodPendingAmmo[client] == 0 && GetVectorDotProduct(view, desired) >= 0.997) {
        g_HeavyFoodPendingAmmo[client] = ammo;
        NavBotPlayerControllerInterface.PressButtonByID(controller, NAVBOT_BUTTON_ATTACKSEC, 0.14);
    }
    return true;
}
