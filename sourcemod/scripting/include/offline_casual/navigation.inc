// SPDX-License-Identifier: GPL-3.0-only
int g_PathFailures, g_StuckEvents;
int g_GenerationClient;
float g_RecoveryRequest[MAXPLAYERS+1], g_RecoveryNext[MAXPLAYERS+1], g_RecoveryUntil[MAXPLAYERS+1];
float g_RecoveryOrigin[MAXPLAYERS+1][3], g_RecoveryGoal[MAXPLAYERS+1][3];
float g_NavigationSampleAt[MAXPLAYERS+1], g_NavigationLastProgress[MAXPLAYERS+1];
float g_NavigationSample[MAXPLAYERS+1][3];
int g_RecoveryAttempts, g_RecoveryEscapes;

void ResetNavigationRecovery(int client)
{
    g_RecoveryRequest[client] = g_RecoveryNext[client] = g_RecoveryUntil[client] = 0.0;
    g_NavigationSampleAt[client] = g_NavigationLastProgress[client] = 0.0;
}

void RequestNavigationRecovery(int client, const float here[3], float now)
{
    if (now < g_RecoveryNext[client]) return;
    for (int axis=0; axis<3; axis++) g_RecoveryOrigin[client][axis] = here[axis];
    g_RecoveryRequest[client] = now + 0.9;
    g_RecoveryNext[client] = now + 5.0;
}

bool FindRecoveryGoal(NavBot bot, Address movement, const float here[3], float goal[3])
{
    int team = GetClientTeam(bot.Index);
    Address area = NavBotNavMesh.GetNearestNavArea(here, 120.0, true, true, team);
    if (area == Address_Null) return false;

    // The current route has already failed. Prefer a different, walkable
    // neighbour, with a clear hull sweep from where the bot actually stands.
    float pathX[3], pathY[3], pathZ[3], intended[3];
    if (bot.GetCurrentPath(pathX, pathY, pathZ, sizeof(pathX)) >= 2) {
        intended[0] = pathX[1] - here[0];
        intended[1] = pathY[1] - here[1];
        NormalizeVector(intended, intended);
    }
    float best = -1000.0;
    for (int direction=0; direction < view_as<int>(NAVBOT_NAV_DIR_NUM_DIRECTIONS); direction++) {
        NavBotNavDirType dir = view_as<NavBotNavDirType>(direction);
        int count = NavBotNavArea.GetAdjacentAreaCount(area, dir);
        for (int index=0; index<count; index++) {
            Address candidate = NavBotNavArea.GetAdjacentArea(area, dir, index);
            if (candidate == Address_Null || NavBotNavArea.IsBlocked(candidate, team) ||
                !NavBotMovementInterface.IsAreaTraversable(movement, candidate)) continue;
            float point[3], step[3];
            NavBotNavArea.GetCenter(candidate, point);
            if (FloatAbs(point[2] - here[2]) > 18.0) continue;
            MakeVectorFromPoints(here, point, step);
            step[2] = 0.0;
            float distance = NormalizeVector(step, step);
            if (distance < 42.0 || distance > 200.0) continue;
            float fraction;
            int obstacle;
            if (!NavBotMovementInterface.IsPotentiallyTraversable(movement, here, point, fraction, true, obstacle))
                continue;
            float score = -100.0 * GetVectorDotProduct(step, intended) - FloatAbs(distance - 92.0);
            if (score > best) {
                best = score;
                for (int axis=0; axis<3; axis++) goal[axis] = point[axis];
            }
        }
    }
    if (best > -1000.0) return true;

    // Wide nav areas sometimes have no useful nearby centre. Try a short
    // step within the area, still checking the hull and the ground height.
    float offsets[][] = {{72.0, 0.0}, {-72.0, 0.0}, {0.0, 72.0}, {0.0, -72.0}};
    for (int i=0; i<sizeof(offsets); i++) {
        float desired[3], point[3], step[3];
        desired[0] = here[0] + offsets[i][0];
        desired[1] = here[1] + offsets[i][1];
        desired[2] = here[2];
        NavBotNavArea.GetClosestPointOnArea(area, desired, point);
        if (FloatAbs(point[2] - here[2]) > 18.0) continue;
        MakeVectorFromPoints(here, point, step);
        step[2] = 0.0;
        float distance = NormalizeVector(step, step);
        if (distance < 42.0) continue;
        float fraction;
        int obstacle;
        if (!NavBotMovementInterface.IsPotentiallyTraversable(movement, here, point, fraction, true, obstacle))
            continue;
        float score = -100.0 * GetVectorDotProduct(step, intended) + distance;
        if (score > best) {
            best = score;
            for (int axis=0; axis<3; axis++) goal[axis] = point[axis];
        }
    }
    return best > -1000.0;
}

public Action FollowNavigationDetour(NavBot bot, float goal[3], NavBotRouteType &route)
{
    int client = bot.Index;
    if (!g_Enabled || !bot.IsAlive || GetGameTime() >= g_RecoveryUntil[client] ||
        NavBotSensorInterface.GetPrimaryKnownThreatIndex(bot.GetSensorInterface(), true) > 0) {
        g_RecoveryUntil[client] = 0.0;
        return Plugin_Stop;
    }
    float here[3];
    GetClientAbsOrigin(client, here);
    if (GetVectorDistance(here, g_RecoveryGoal[client]) < 34.0 &&
        GetVectorDistance(here, g_RecoveryOrigin[client]) >= 30.0) {
        g_RecoveryEscapes++;
        g_RecoveryUntil[client] = 0.0;
        return Plugin_Stop;
    }
    route = NAVBOT_FASTEST_ROUTE;
    for (int axis=0; axis<3; axis++) goal[axis] = g_RecoveryGoal[client][axis];
    return Plugin_Changed;
}

void UpdateNavigationRecovery(NavBot bot)
{
    int client = bot.Index;
    float now = GetGameTime();
    if (now < g_RecoveryUntil[client]) return;
    bool recovering = now < g_RecoveryRequest[client];
    if (!recovering && now < g_NavigationSampleAt[client]) return;
    g_NavigationSampleAt[client] = now + 0.85;
    if (!(GetEntityFlags(client) & FL_ONGROUND) || TF2_IsPlayerInCondition(client, TFCond_Taunting) ||
        TF2_IsPlayerInCondition(client, TFCond_Dazed) ||
        NavBotBehaviorInterface.IsRunningPluginCommand(bot.GetBehaviorInterface()) ||
        NavBotSensorInterface.GetPrimaryKnownThreatIndex(bot.GetSensorInterface(), true) > 0) {
        g_RecoveryRequest[client] = g_RecoveryUntil[client] = 0.0;
        g_NavigationLastProgress[client] = 0.0;
        return;
    }
    float here[3];
    GetClientAbsOrigin(client, here);
    if (!recovering) {
        float pathX[3], pathY[3], pathZ[3];
        int segments = bot.GetCurrentPath(pathX, pathY, pathZ, sizeof(pathX));
        if (segments < 2) {
            g_NavigationLastProgress[client] = 0.0;
            return;
        }
        float ahead[3];
        ahead[0] = pathX[segments-1]; ahead[1] = pathY[segments-1]; ahead[2] = pathZ[segments-1];
        if (!g_NavigationLastProgress[client] || GetVectorDistance(here, g_NavigationSample[client]) >= 34.0 ||
            GetVectorDistance(here, ahead) <= 70.0) {
            g_NavigationLastProgress[client] = now;
            for (int axis=0; axis<3; axis++) g_NavigationSample[client][axis] = here[axis];
        } else if (now - g_NavigationLastProgress[client] >= 4.0) {
            // A stale route can keep pointing forward without producing a
            // native stuck event. Idle defenders have no route to recover.
            RequestNavigationRecovery(client, here, now);
        }
        return;
    }
    Address movement = bot.GetMovementInterface();
    g_RecoveryRequest[client] = 0.0;
    if (GetVectorDistance(here, g_RecoveryOrigin[client]) > 38.0 ||
        !FindRecoveryGoal(bot, movement, here, g_RecoveryGoal[client])) return;
    g_RecoveryAttempts++;
    g_NavigationLastProgress[client] = 0.0;
    for (int axis=0; axis<3; axis++) g_RecoveryOrigin[client][axis] = here[axis];
    g_RecoveryUntil[client] = now + 1.8;
    NavBotMovementInterface.ClearStuckStatus(movement, "Offline Casual: walk around blocked route");
    bot.SendScriptedPluginCommand(FollowNavigationDetour);
}

void ReleaseGenerationClient()
{
    int client = GetClientOfUserId(g_GenerationClient);
    g_GenerationClient = 0;
    if (client > 0 && IsFakeClient(client) && !IsClientInKickQueue(client)) {
        KickClient(client, "Offline Casual navigation preparation finished");
        LogMessage("OC navigation preparation client removed");
    }
}

void WriteStatus()
{
    bool loaded = NavBotNavMesh.IsLoaded();
    if (loaded) {
        g_Generating = false;
        ReleaseGenerationClient();
    }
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
    bool localConnected;
    for (int client=1; client<=MaxClients; client++) {
        if (!LocalHuman(client) || IsClientInKickQueue(client)) continue;
        localConnected = true;
        break;
    }
    kv.SetNum("local_connected", localConnected);
    kv.SetNum("path_failures", g_PathFailures);
    kv.SetNum("stuck_events", g_StuckEvents);
    kv.SetNum("stuck_detours", g_RecoveryAttempts);
    kv.SetNum("stuck_detours_reached", g_RecoveryEscapes);
    kv.SetNum("threat_reacquisitions", g_ThreatReacquisitions);
    kv.SetNum("engineer_defense_interrupts", g_EngineerDefenseInterrupts);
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
    // NavBot 0.1.2-pr2 skips GameFrame(false). TF2 reports false on an
    // empty dedicated server even with hibernation disabled. A temporary
    // spectator keeps simulation running until the mesh has been saved.
    int client = CreateFakeClient("OC Navigation Preparation");
    if (client == 0) {
        LogError("OC cannot start navigation generation: no slot for preparation client");
        return;
    }
    g_GenerationClient = GetClientUserId(client);
    ChangeClientTeam(client, 1);
    LogMessage("OC navigation preparation spectator connected");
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
    ReleaseGenerationClient();
    if (g_Enabled) CreateTimer(2.0, AuditNavigation, _, TIMER_FLAG_NO_MAPCHANGE);
}

public void OnNavBotStuck(NavBot bot, int count)
{
    if (!g_Enabled) return;
    g_StuckEvents++;
    if (count == 3 || count == 10) LogError("OC stuck client=%d consecutive=%d", bot.Index, count);
    int client = bot.Index;
    float now = GetGameTime();
    if (g_Profile[client] >= 0 && count >= 3) {
        float here[3];
        GetClientAbsOrigin(client, here);
        RequestNavigationRecovery(client, here, now);
    }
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
