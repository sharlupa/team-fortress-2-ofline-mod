// SPDX-License-Identifier: GPL-3.0-only
#pragma semicolon 1
#pragma newdecls required
#include <sourcemod>
#include <sdktools>
#include <tf2_stocks>
#include <navbot>

public Plugin myinfo = { name = "Heavy support fixture", author = "Offline Casual", description = "Private runtime test", version = "1" };
int g_Heavy, g_Ally, g_Stage = -1, g_LastDrop, g_EarlyDrops, g_Drops;
int g_BestAllyHealth;
float g_Since, g_LastReport, g_HeavySpot[3], g_AllySpot[3];
bool g_SawHealthy, g_WoundedVisible, g_WoundedHidden;

public void OnPluginStart()
{
    CreateTimer(0.1, Tick, _, TIMER_REPEAT|TIMER_FLAG_NO_MAPCHANGE);
}

bool FindFloor(float x, float y, float position[3])
{
    float above[3], below[3];
    above[0] = below[0] = x;
    above[1] = below[1] = y;
    above[2] = 120.0;
    below[2] = -100.0;
    TR_TraceRay(above, below, MASK_SOLID_BRUSHONLY, RayType_EndPoint);
    if (!TR_DidHit() || TR_StartSolid()) return false;
    TR_GetEndPosition(position);
    position[2] += 1.0;
    return true;
}

bool FindClearThrow()
{
    float mins[3] = {-18.0, -18.0, -12.0}, maxs[3] = {18.0, 18.0, 12.0};
    for (int x=-650; x<=500; x+=100) {
        for (int y=-500; y<=500; y+=100) {
            if (!FindFloor(float(x), float(y), g_HeavySpot) ||
                !FindFloor(float(x + 145), float(y), g_AllySpot) ||
                FloatAbs(g_HeavySpot[2] - g_AllySpot[2]) > 8.0) continue;
            float from[3], dest[3];
            from = g_HeavySpot; dest = g_AllySpot;
            from[2] += 60.0; dest[2] += 17.0;
            TR_TraceHull(from, dest, mins, maxs, MASK_SOLID_BRUSHONLY);
            if (!TR_DidHit()) return true;
        }
    }
    return false;
}

public Action Tick(Handle timer)
{
    if (!g_Heavy) {
        for (int client=1; client<=MaxClients; client++) {
            if (!IsClientInGame(client) || !IsPlayerAlive(client) || !NavBotManager.IsNavBot(client)) continue;
            char name[64]; GetClientName(client, name, sizeof(name));
            if (StrContains(name, "FoodProbe_") != 0) continue;
            g_Heavy = client;
            break;
        }
        if (!g_Heavy) return Plugin_Continue;
        g_Ally = CreateFakeClient("Food_Test_Ally");
        if (!g_Ally) SetFailState("Could not create the test ally");
        ChangeClientTeam(g_Heavy, 3);
        TF2_SetPlayerClass(g_Heavy, TFClass_Heavy);
        TF2_RespawnPlayer(g_Heavy);
        ChangeClientTeam(g_Ally, 3);
        TF2_SetPlayerClass(g_Ally, TFClass_Soldier);
        TF2_RespawnPlayer(g_Ally);
        if (!FindClearThrow()) SetFailState("No clear Harvest test area");
        g_Since = GetGameTime();
    }
    if (!IsPlayerAlive(g_Heavy) || !IsPlayerAlive(g_Ally)) SetFailState("Fixture player stopped");
    float age = GetGameTime() - g_Since;
    int stage = age < 4.0 ? 0 : age < 9.0 ? 1 : 2;
    float view[3], stationary[3];
    view[1] = stage == 1 ? 180.0 : 0.0;
    TeleportEntity(g_Heavy, g_HeavySpot, stage < 2 || stage != g_Stage ? view : NULL_VECTOR, stationary);
    SetEntityMoveType(g_Heavy, MOVETYPE_NONE);
    if (stage != g_Stage) {
        TeleportEntity(g_Ally, g_AllySpot, NULL_VECTOR, stationary);
        SetEntityHealth(g_Ally, stage == 0 ? 200 : 40);
        g_Stage = stage;
    }

    NavBot bot = NavBotManager.GetNavBotByIndex(g_Heavy);
    bool visible = NavBotSensorInterface.IsAbleToSeeEntity(bot.GetSensorInterface(), g_Ally, true);
    if (stage == 0 && visible) g_SawHealthy = true;
    if (stage == 1 && !visible) g_WoundedHidden = true;
    if (stage == 2 && visible) g_WoundedVisible = true;
    if (stage == 2 && GetClientHealth(g_Ally) > g_BestAllyHealth) g_BestAllyHealth = GetClientHealth(g_Ally);

    int plate = -1;
    while ((plate = FindEntityByClassname(plate, "item_healthkit_medium")) != -1) {
        if (GetEntPropEnt(plate, Prop_Data, "m_hOwnerEntity") != g_Heavy) continue;
        int ref = EntIndexToEntRef(plate);
        if (ref != g_LastDrop) {
            g_LastDrop = ref;
            if (stage < 2) g_EarlyDrops++;
            else g_Drops++;
        }
    }

    if (age - g_LastReport < 0.4) return Plugin_Continue;
    g_LastReport = age;
    ServerCommand("oc_tactics_status");
    KeyValues report = new KeyValues("HeavySupportFixture");
    report.SetFloat("seconds", age);
    report.SetNum("heavy", g_Heavy);
    report.SetNum("visible_healthy", g_SawHealthy);
    report.SetNum("hidden_wounded", g_WoundedHidden);
    report.SetNum("visible_wounded", g_WoundedVisible);
    report.SetNum("early_drops", g_EarlyDrops);
    report.SetNum("drops", g_Drops);
    report.SetNum("max_wounded_ally_health", g_BestAllyHealth);
    int playerResource = GetPlayerResourceEntity();
    report.SetNum("ally_max_health", GetEntProp(playerResource, Prop_Send, "m_iMaxHealth", _, g_Ally));
    int lunchbox = GetPlayerWeaponSlot(g_Heavy, TFWeaponSlot_Secondary);
    int ammoType = GetEntProp(lunchbox, Prop_Send, "m_iPrimaryAmmoType");
    report.SetNum("food_ammo", GetEntProp(g_Heavy, Prop_Send, "m_iAmmo", _, ammoType));
    report.SetFloat("ally_height", g_AllySpot[2]);
    report.SetFloat("heavy_height", g_HeavySpot[2]);
    char path[PLATFORM_MAX_PATH]; BuildPath(Path_SM, path, sizeof(path), "data/offline_casual/heavy_support_fixture.cfg");
    report.ExportToFile(path);
    delete report;
    return Plugin_Continue;
}
