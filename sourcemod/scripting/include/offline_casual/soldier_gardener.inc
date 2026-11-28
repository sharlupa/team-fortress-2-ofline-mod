// SPDX-License-Identifier: GPL-3.0-only
// Use NavBot's rocket-jump planner and real TF2 weapon inputs.
enum GardenerPhase { Gardener_Idle, Gardener_Launch, Gardener_Airborne, Gardener_Strike }
GardenerPhase g_GardenerPhase[MAXPLAYERS+1];
int g_GardenerTarget[MAXPLAYERS+1], g_GardenerAttempts[MAXPLAYERS+1], g_GardenerJumps[MAXPLAYERS+1];
int g_GardenerSwings[MAXPLAYERS+1];
float g_GardenerNext[MAXPLAYERS+1], g_GardenerReactAt[MAXPLAYERS+1];
float g_GardenerUntil[MAXPLAYERS+1], g_GardenerAttackAt[MAXPLAYERS+1];
float g_GardenerLastSeen[MAXPLAYERS+1][3];
ConVar g_GardenerEnabled;

void ResetGardener(int client, bool counters = false)
{
    g_GardenerPhase[client] = Gardener_Idle;
    g_GardenerTarget[client] = INVALID_ENT_REFERENCE;
    g_GardenerNext[client] = 0.0;
    if (counters) {
        g_GardenerAttempts[client] = 0;
        g_GardenerJumps[client] = 0;
        g_GardenerSwings[client] = 0;
    }
}

void EndGardener(int client, float now, int skill)
{
    g_GardenerPhase[client] = Gardener_Idle;
    g_GardenerTarget[client] = INVALID_ENT_REFERENCE;
    g_GardenerNext[client] = now + 5.0 + float(15 - skill) * 0.6;
}

bool GardenerTargetUsable(int client, int target)
{
    return target >= 1 && target <= MaxClients && IsClientInGame(target) && IsPlayerAlive(target) &&
        GetClientTeam(target) != GetClientTeam(client) &&
        !TF2_IsPlayerInCondition(target, TFCond_Cloaked) &&
        !TF2_IsPlayerInCondition(target, TFCond_Ubercharged) &&
        !TF2_IsPlayerInCondition(target, TFCond_UberchargedHidden) &&
        !TF2_IsPlayerInCondition(target, TFCond_UberchargedCanteen) &&
        !TF2_IsPlayerInCondition(target, TFCond_Bonked);
}

bool UpdateGardener(NavBot bot)
{
    int client = bot.Index, skill = g_Skills[g_Profile[client]];
    float now = GetGameTime();
    GardenerPhase phase = g_GardenerPhase[client];
    if (!g_UseWeapons || !g_GardenerEnabled.BoolValue || skill < 8 ||
        TF2_GetPlayerClass(client) != TFClass_Soldier ||
        TF2_IsPlayerInCondition(client, TFCond_Taunting) ||
        TF2_IsPlayerInCondition(client, TFCond_Dazed) ||
        NavBotBehaviorInterface.IsRunningPluginCommand(bot.GetBehaviorInterface())) {
        if (phase != Gardener_Idle) EndGardener(client, now, skill);
        return false;
    }
    if (phase == Gardener_Idle && now < g_GardenerNext[client]) return false;

    int melee = GetPlayerWeaponSlot(client, TFWeaponSlot_Melee);
    int primary = GetPlayerWeaponSlot(client, TFWeaponSlot_Primary);
    int launcher = WeaponDefinition(primary);
    if (WeaponDefinition(melee) != 416 || (launcher != 18 && launcher != 237)) {
        if (phase != Gardener_Idle) EndGardener(client, now, skill);
        return false;
    }

    bool grounded = (GetEntityFlags(client) & FL_ONGROUND) != 0;
    bool blastJump = !grounded && TF2_IsPlayerInCondition(client, TFCond_BlastJumping);
    Address sensor = bot.GetSensorInterface();
    Address combat = bot.GetCombatInterface();
    if (phase == Gardener_Idle) {
        g_GardenerNext[client] = now + 0.35;
        int target = NavBotSensorInterface.GetPrimaryKnownThreatIndex(sensor, true);
        if (!grounded || GetClientHealth(client) < 110 || GetEntProp(primary, Prop_Send, "m_iClip1") <= 0 ||
            !GardenerTargetUsable(client, target) ||
            !NavBotSensorInterface.IsAbleToSeeEntity(sensor, target, true) ||
            !(GetEntityFlags(target) & FL_ONGROUND)) {
            g_GardenerTarget[client] = INVALID_ENT_REFERENCE;
            return false;
        }
        int reference = EntIndexToEntRef(target);
        if (reference != g_GardenerTarget[client]) {
            g_GardenerTarget[client] = reference;
            g_GardenerReactAt[client] = now + 0.65 - float(skill) * 0.026;
            return false;
        }
        if (now < g_GardenerReactAt[client]) return false;

        float here[3], goal[3];
        GetClientAbsOrigin(client, here);
        GetClientAbsOrigin(target, goal);
        float range = GetVectorDistance(here, goal);
        if (range < 185.0 || range > 460.0 || FloatAbs(goal[2] - here[2]) > 64.0) return false;
        if (GetRandomFloat(0.0, 1.0) > 0.30 + float(skill - 8) * 0.09) {
            g_GardenerNext[client] = now + 1.5;
            return false;
        }
        GetClientEyePosition(target, g_GardenerLastSeen[client]);
        g_GardenerAttempts[client]++;
        g_GardenerPhase[client] = Gardener_Launch;
        g_GardenerUntil[client] = now + 3.5;
        NavBotCombatInterface.Disable(combat, 0.25);
        NavBotMovementInterface.BlastJumpTo(bot.GetMovementInterface(), goal);
        return true;
    }

    int target = EntRefToEntIndex(g_GardenerTarget[client]);
    if (now > g_GardenerUntil[client] || !GardenerTargetUsable(client, target) ||
        !NavBotSensorInterface.IsLineOfSightClearEntity(sensor, target) ||
        (phase == Gardener_Airborne && !blastJump)) {
        EndGardener(client, now, skill);
        return false;
    }

    NavBotCombatInterface.Disable(combat, 0.25);
    if (phase == Gardener_Launch) {
        if (!blastJump) return true;
        g_GardenerJumps[client]++;
        g_GardenerPhase[client] = Gardener_Airborne;
        g_GardenerUntil[client] = now + 1.8;
        g_GardenerAttackAt[client] = 0.0;
    }
    if (GetEntPropEnt(client, Prop_Send, "m_hActiveWeapon") != melee) {
        NavBotInventoryInterface.EquipWeapon(bot.GetInventoryInterface(), melee);
        return true;
    }

    float nextAttack = GetEntPropFloat(melee, Prop_Send, "m_flNextPrimaryAttack");
    if (g_GardenerPhase[client] == Gardener_Airborne && g_GardenerAttackAt[client] > 0.0 &&
        nextAttack > g_GardenerAttackAt[client]) {
        g_GardenerSwings[client]++;
        g_GardenerPhase[client] = Gardener_Strike;
        g_GardenerUntil[client] = now + 0.32;
    }
    if (g_GardenerAttackAt[client] == 0.0) g_GardenerAttackAt[client] = nextAttack;

    float eyes[3], goal[3], projection[3], velocity[3], targetVelocity[3];
    GetClientEyePosition(client, eyes);
    bool visible = NavBotSensorInterface.IsAbleToSeeEntity(sensor, target, true);
    if (visible) {
        GetClientEyePosition(target, g_GardenerLastSeen[client]);
        GetEntPropVector(target, Prop_Data, "m_vecVelocity", targetVelocity);
    }
    for (int axis=0; axis<3; axis++) goal[axis] = g_GardenerLastSeen[client][axis];
    goal[2] -= 16.0;
    if (GetVectorDistance(eyes, goal) > 225.0) return true;

    Address controller = bot.GetPlayerControllerInterface();
    GetEntPropVector(client, Prop_Data, "m_vecVelocity", velocity);
    for (int axis=0; axis<3; axis++) {
        // The swing connects shortly after the input. Aim at the observed
        // target's near future position and account for our own travel there.
        goal[axis] += targetVelocity[axis] * 0.20;
        projection[axis] = eyes[axis] + velocity[axis] * 0.20;
    }
    projection[2] -= g_ServerGravity.FloatValue * 0.02;
    NavBotPlayerControllerInterface.AimAtPos(controller, goal, LOOK_CRITICAL, 0.20, "Market Gardener");
    if (!visible || g_GardenerPhase[client] == Gardener_Strike || nextAttack > now ||
        GetVectorDistance(projection, goal) > 75.0) return true;
    float look[3], towards[3];
    GetClientEyeAngles(client, look);
    GetAngleVectors(look, look, NULL_VECTOR, NULL_VECTOR);
    MakeVectorFromPoints(eyes, goal, towards);
    NormalizeVector(towards, towards);
    if (GetVectorDotProduct(look, towards) >= 0.76)
        NavBotPlayerControllerInterface.PressButtonByID(controller, NAVBOT_BUTTON_ATTACKPRIM, 0.12);
    return true;
}
