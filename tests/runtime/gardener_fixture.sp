// SPDX-License-Identifier: GPL-3.0-only
#pragma semicolon 1
#pragma newdecls required
#include <sourcemod>
#include <sdktools>
#include <tf2_stocks>
#include <navbot>

public Plugin myinfo = { name = "Market Gardener fixture", author = "Offline Casual", description = "Private runtime test", version = "1" };
int g_Soldier, g_Dummy, g_RocketJumps, g_AirHits, g_GroundHits;
float g_Start, g_LastSetup, g_LastReport, g_Origin[3], g_Goal[3], g_Face[3];
float g_ClosestInAir = 9999.0;
int g_AirSamples, g_AirShovelSamples;
int g_Trial;
bool g_Visible, g_Positioned;

public void OnPluginStart()
{
    HookEvent("rocket_jump", RocketJump);
    HookEvent("player_hurt", Hurt);
    CreateTimer(0.05, Tick, _, TIMER_REPEAT|TIMER_FLAG_NO_MAPCHANGE);
}

public void RocketJump(Event event, const char[] name, bool dontBroadcast)
{
    if (GetClientOfUserId(event.GetInt("userid")) == g_Soldier) g_RocketJumps++;
}

public void Hurt(Event event, const char[] name, bool dontBroadcast)
{
    if (!g_Soldier || !g_Dummy || GetClientOfUserId(event.GetInt("userid")) != g_Dummy ||
        GetClientOfUserId(event.GetInt("attacker")) != g_Soldier || event.GetInt("damageamount") <= 0 ||
        event.GetInt("weaponid") != view_as<int>(TF_WEAPON_SHOVEL)) return;
    int weapon = GetEntPropEnt(g_Soldier, Prop_Send, "m_hActiveWeapon");
    if (weapon <= MaxClients || !IsValidEntity(weapon) ||
        GetEntProp(weapon, Prop_Send, "m_iItemDefinitionIndex") != 416) return;
    // player_hurt reports the critical flag after TF2's game rules apply
    // crit_while_airborne to the hit.
    if (event.GetBool("crit") && !(GetEntityFlags(g_Soldier) & FL_ONGROUND)) g_AirHits++;
    else if (GetEntityFlags(g_Soldier) & FL_ONGROUND) g_GroundHits++;
}

bool FindGround(float x, float y, float point[3])
{
    float from[3], to[3];
    from[0] = to[0] = x;
    from[1] = to[1] = y;
    from[2] = 200.0; to[2] = -150.0;
    TR_TraceRay(from, to, MASK_SOLID_BRUSHONLY, RayType_EndPoint);
    if (!TR_DidHit() || TR_StartSolid()) return false;
    TR_GetEndPosition(point);
    point[2] += 2.0;
    from[2] = point[2] + 12.0;
    to[2] = point[2] + 310.0;
    TR_TraceRay(from, to, MASK_SOLID_BRUSHONLY, RayType_EndPoint);
    return !TR_DidHit() && NavBotNavMesh.GetNearestNavArea(point, 50.0, true, true) != Address_Null;
}

bool FindArena(int skip)
{
    float mins[3] = {-24.0, -24.0, 0.0}, maxs[3] = {24.0, 24.0, 76.0};
    for (int x = -750; x <= 750; x += 100) {
        for (int y = -650; y <= 700; y += 100) {
            if (!FindGround(float(x), float(y), g_Origin) ||
                !FindGround(float(x), float(y + 330), g_Goal) ||
                FloatAbs(g_Origin[2] - g_Goal[2]) > 22.0) continue;
            TR_TraceHull(g_Origin, g_Goal, mins, maxs, MASK_SOLID_BRUSHONLY);
            if (!TR_DidHit() && skip-- == 0) {
                g_Face[1] = 90.0;
                return true;
            }
        }
    }
    return false;
}

void SetupTrial()
{
    if (!FindArena(g_Trial++ % 5)) SetFailState("No clear Harvest test area");
    if (!IsPlayerAlive(g_Soldier)) TF2_RespawnPlayer(g_Soldier);
    if (!IsPlayerAlive(g_Dummy)) TF2_RespawnPlayer(g_Dummy);
    float velocity[3] = {0.0, 0.0, 0.0};
    TeleportEntity(g_Soldier, g_Origin, g_Face, velocity);
    TeleportEntity(g_Dummy, g_Goal, g_Face, velocity);
    SetEntityHealth(g_Soldier, 200);
    SetEntityHealth(g_Dummy, 800);
    g_LastSetup = GetGameTime();
}

public Action Tick(Handle timer)
{
    if (!g_Soldier) {
        for (int client = 1; client <= MaxClients; client++) {
            if (!IsClientInGame(client) || !IsPlayerAlive(client) || !NavBotManager.IsNavBot(client)) continue;
            char name[64]; GetClientName(client, name, sizeof(name));
            if (StrContains(name, "GardenerProbe_") != 0) continue;
            g_Soldier = client;
            break;
        }
        if (!g_Soldier) return Plugin_Continue;
        g_Dummy = CreateFakeClient("Gardener_Target");
        if (!g_Dummy) SetFailState("Could not create target");
        ChangeClientTeam(g_Soldier, 3);
        TF2_SetPlayerClass(g_Soldier, TFClass_Soldier);
        TF2_RespawnPlayer(g_Soldier);
        ChangeClientTeam(g_Dummy, 2);
        TF2_SetPlayerClass(g_Dummy, TFClass_Heavy);
        TF2_RespawnPlayer(g_Dummy);
        ServerCommand("oc_bot_loadouts_validate");
        g_Start = GetGameTime();
    }
    float now = GetGameTime();
    if (!g_Positioned || (now - g_LastSetup > 7.0 &&
        (!IsPlayerAlive(g_Soldier) || !TF2_IsPlayerInCondition(g_Soldier, TFCond_BlastJumping)))) {
        SetupTrial();
        g_Positioned = true;
    }
    if (IsPlayerAlive(g_Dummy)) SetEntityHealth(g_Dummy, 800);
    if (IsPlayerAlive(g_Soldier) && IsPlayerAlive(g_Dummy)) {
        NavBot bot = NavBotManager.GetNavBotByIndex(g_Soldier);
        if (!bot.IsNull && NavBotSensorInterface.IsAbleToSeeEntity(bot.GetSensorInterface(), g_Dummy, true)) g_Visible = true;
        if (TF2_IsPlayerInCondition(g_Soldier, TFCond_BlastJumping)) {
            float eyes[3], target[3];
            GetClientEyePosition(g_Soldier, eyes);
            GetClientEyePosition(g_Dummy, target);
            float range = GetVectorDistance(eyes, target);
            if (range < g_ClosestInAir) g_ClosestInAir = range;
            // A grounded opponent approaches the jumping Soldier. Only the
            // dummy's movement is scripted; the Soldier owns every input.
            if (range > 75.0 && range < 280.0 && (GetEntityFlags(g_Dummy) & FL_ONGROUND)) {
                float velocity[3]; MakeVectorFromPoints(target, eyes, velocity);
                velocity[2] = 0.0;
                NormalizeVector(velocity, velocity);
                ScaleVector(velocity, 170.0);
                TeleportEntity(g_Dummy, NULL_VECTOR, NULL_VECTOR, velocity);
            }
            g_AirSamples++;
            int active = GetEntPropEnt(g_Soldier, Prop_Send, "m_hActiveWeapon");
            if (active > MaxClients && GetEntProp(active, Prop_Send, "m_iItemDefinitionIndex") == 416) g_AirShovelSamples++;
        }
    }
    if (now - g_LastReport < 0.5) return Plugin_Continue;
    g_LastReport = now;
    ServerCommand("oc_tactics_status");
    KeyValues report = new KeyValues("GardenerFixture");
    report.SetFloat("seconds", now - g_Start);
    report.SetNum("rocket_jumps", g_RocketJumps);
    report.SetNum("gardener_crits", g_AirHits);
    report.SetNum("gardener_ground_hits", g_GroundHits);
    report.SetNum("visible", g_Visible);
    report.SetNum("soldier", g_Soldier);
    report.SetFloat("closest_in_air", g_ClosestInAir);
    report.SetNum("air_samples", g_AirSamples);
    report.SetNum("air_shovel_samples", g_AirShovelSamples);
    char path[PLATFORM_MAX_PATH]; BuildPath(Path_SM, path, sizeof(path), "data/offline_casual/gardener_fixture.cfg");
    report.ExportToFile(path);
    delete report;
    return Plugin_Continue;
}
