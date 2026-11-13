// SPDX-License-Identifier: GPL-3.0-only
int g_PathFailures, g_StuckEvents;

void WriteStatus()
{
    bool loaded = NavBotNavMesh.IsLoaded();
    if (loaded) g_Generating = false;
    KeyValues kv = new KeyValues("OfflineCasualStatus");
    kv.SetString("session", g_Session);
    kv.SetNum("nav_loaded", loaded);
    kv.SetNum("auto_generate", g_AutoGenerate);
    // A request is not proof of generation progress: NavBot's current public
    // API has no IsGenerating or generation-failed forward.
    kv.SetNum("nav_generation_requested", g_Generating);
    kv.SetNum("nav_generation_seconds", g_Generating ? RoundToFloor(GetEngineTime() - g_GenerationRequestedAt) : 0);
    kv.SetNum("target", g_Target);
    kv.SetNum("bots", NavBotManager.GetNavBotCount());
    kv.SetNum("path_failures", g_PathFailures);
    kv.SetNum("stuck_events", g_StuckEvents);
    kv.SetNum("weapons", g_UseWeapons);
    kv.SetString("map_verification", "untested");
    char temp[PLATFORM_MAX_PATH];
    Format(temp, sizeof(temp), "%s.tmp", g_Status);
    if (kv.ExportToFile(temp)) RenameFile(g_Status, temp);
    else LogError("OC status write failed");
    delete kv;
}

void StartGeneration()
{
    if (!g_Enabled || !SafeServer() || g_Generating || NavBotNavMesh.IsLoaded()) return;
    g_Generating = true;
    g_GenerationRequestedAt = GetEngineTime();
    LogMessage("OC nav generation requested; this may block the server, result is NOT certified map support");
    WriteStatus(); // Publish the request before potentially expensive work.
    NavBotNavMesh.Generate();
}

public Action GenerateCommand(int client, int args)
{
    if (client == 0 || LocalHuman(client)) StartGeneration();
    return Plugin_Handled;
}

public void OnNavBotNavMeshLoaded()
{
    g_Generating = false;
    if (g_Enabled) CreateTimer(2.0, AuditNavigation, _, TIMER_FLAG_NO_MAPCHANGE);
}

public void OnNavBotStuck(NavBot bot, int count)
{
    if (!g_Enabled) return;
    g_StuckEvents++;
    if (count == 3 || count == 10) LogError("OC stuck client=%d consecutive=%d", bot.Index, count);
}

public void OnNavBotComputePathFailed(NavBot bot, const float goal[3], const float adjustedZ, NavBotComputePathFailureReason reason)
{
    if (!g_Enabled) return;
    g_PathFailures++;
    if (g_PathFailures % 25 == 1) LogError("OC path_failure client=%d reason=%d goal=%.0f,%.0f,%.0f total=%d", bot.Index, reason, goal[0], goal[1], goal[2], g_PathFailures);
}

public float AuditCost(Address to, Address from, Address ladder, Address offmesh, Address elevator, float length)
{
    if (from == Address_Null) return 0.0;
    // Topological connectivity only, not class/team-aware traversability certification.
    return NavBotNavArea.GetCostSoFar(from) + (length > 0.0 ? length : 1.0);
}

public Action AuditNavigation(Handle timer)
{
    if (!g_Enabled || !NavBotNavMesh.IsLoaded()) return Plugin_Stop;
    if (GetFeatureStatus(FeatureType_Native, "NavBotNavMesh.ComputeTravelDistance") != FeatureStatus_Available ||
        GetFeatureStatus(FeatureType_Native, "NavBotNavArea.GetCostSoFar") != FeatureStatus_Available) {
        LogMessage("OC preliminary connectivity audit unavailable in this NavBot build; no map verification is claimed.");
        return Plugin_Stop;
    }
    int spawn = FindEntityByClassname(-1, "info_player_teamspawn");
    if (spawn < 0) { LogError("OC audit: no spawn"); return Plugin_Stop; }
    float origin[3]; GetEntPropVector(spawn, Prop_Data, "m_vecAbsOrigin", origin);
    Address start = NavBotNavMesh.GetNearestNavArea(origin, 512.0, true, true);
    if (start == Address_Null) { LogError("OC audit: no nav near first spawn"); return Plugin_Stop; }
    char classes[][] = {"team_control_point", "item_teamflag", "func_capturezone", "func_tracktrain"};
    int checked, failed;
    for (int c=0; c<sizeof(classes); c++) {
        int entity = -1;
        while (checked < 32 && (entity = FindEntityByClassname(entity, classes[c])) != -1) {
            GetEntPropVector(entity, Prop_Data, "m_vecAbsOrigin", origin);
            Address end = NavBotNavMesh.GetNearestNavArea(origin, 1024.0, true, true);
            checked++;
            if (end == Address_Null || NavBotNavMesh.ComputeTravelDistance(start, end, AuditCost, 0.0) < 0.0) failed++;
        }
    }
    LogMessage("OC nav preliminary audit: objectives=%d unreachable=%d. One spawn; requires manual team/stage tests.", checked, failed);
    return Plugin_Stop;
}
