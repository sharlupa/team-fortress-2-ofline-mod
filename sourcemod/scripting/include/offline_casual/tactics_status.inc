// SPDX-License-Identifier: GPL-3.0-only
ConVar g_TacticsDiagnostics;

void WriteTacticsStatus()
{
    KeyValues kv = new KeyValues("OfflineCasualTactics");
    kv.SetString("session", g_Session);
    for (int client=1; client<=MaxClients; client++) {
        if (!IsClientInGame(client) || g_Profile[client] < 0) continue;
        char key[12]; IntToString(client, key, sizeof(key)); kv.JumpToKey(key, true);
        kv.SetString("name", g_Names[g_Profile[client]]);
        kv.SetNum("class", view_as<int>(TF2_GetPlayerClass(client)));
        kv.SetNum("phase", view_as<int>(g_ComboPhase[client]));
        kv.SetNum("attempts", g_ComboAttempts[client]); kv.SetNum("burn_confirmed", g_ComboBurns[client]);
        kv.SetNum("flare_selected", g_ComboFlares[client]); kv.SetNum("melee_selected", g_ComboMelees[client]);
        kv.SetNum("flare_fired", g_ComboShots[client]);
        kv.SetNum("airblast_fired", g_ComboAirblasts[client]);
        kv.SetNum("airblast_flare_fired", g_ComboAirblastFlares[client]);
        kv.SetNum("aborted", g_ComboAborts[client]);
        kv.SetNum("active_definition", WeaponDefinition(GetEntPropEnt(client, Prop_Send, "m_hActiveWeapon")));
        WriteVaccinatorStatus(kv, client);
        kv.SetNum("gardener_attempts", g_GardenerAttempts[client]);
        kv.SetNum("gardener_jumps", g_GardenerJumps[client]);
        kv.SetNum("gardener_swings", g_GardenerSwings[client]);
        kv.SetNum("heavy_food_shared", g_HeavyFoodShared[client]);
        kv.SetNum("heavy_food_attempts", g_HeavyFoodAttempts[client]);
        kv.GoBack();
    }
    char path[PLATFORM_MAX_PATH], temp[PLATFORM_MAX_PATH];
    BuildPath(Path_SM, path, sizeof(path), "data/offline_casual/tactics.cfg");
    Format(temp, sizeof(temp), "%s.tmp", path);
    if (kv.ExportToFile(temp)) RenameFile(path, temp);
    delete kv;
}

public Action TacticsStatusCommand(int args)
{
    WriteTacticsStatus();
    PrintToServer("[OC] Tactics saved to addons/sourcemod/data/offline_casual/tactics.cfg");
    return Plugin_Handled;
}
