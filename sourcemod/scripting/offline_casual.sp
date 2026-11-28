// SPDX-License-Identifier: GPL-3.0-only
#pragma semicolon 1
#pragma newdecls required
#include <sourcemod>
#if SOURCEMOD_V_MAJOR == 1 && SOURCEMOD_V_MINOR < 13
 #error SourceMod 1.13 is required for NavBot int64 address natives on x86-64.
#endif
#include <sdktools>
#include <tf2_stocks>
#include <navbot>
#undef REQUIRE_PLUGIN
#include <tf_econ_data>
#define REQUIRE_PLUGIN

public Plugin myinfo = {
    name = "TF2 Offline Casual", author = "Offline Casual contributors",
    description = "Isolated local session manager for NavBot", version = "0.1.0",
    url = "https://github.com/caxanga334/NavBot"
};

#define POOL_MAX 513
char g_Names[POOL_MAX][64], g_Classes[POOL_MAX][24], g_Weapons[POOL_MAX][96], g_Archetypes[POOL_MAX][32];
int g_Skills[POOL_MAX], g_Levels[POOL_MAX], g_Profile[MAXPLAYERS+1], g_Count;
float g_Switch[POOL_MAX];
enum BotStyle { Style_Objective, Style_Social, Style_Aggressive, Style_Cautious }
BotStyle g_Style[POOL_MAX];
ConVar g_ServerGravity;
bool g_Used[POOL_MAX], g_Enabled, g_Generating, g_UseWeapons, g_AutoGenerate;
bool g_InitialClassPending[MAXPLAYERS+1];
int g_RareSpy = -1;
bool g_RareSpyPending;
float g_GenerationRequestedAt;
int g_Min, g_Max, g_Target, g_Sequence, g_Heal[MAXPLAYERS+1];
char g_Session[40], g_Events[PLATFORM_MAX_PATH], g_Status[PLATFORM_MAX_PATH];
float g_NextPopulation;
Handle g_Timer;

#include "include/offline_casual/guard.inc"
#include "include/offline_casual/navigation.inc"
#include "include/offline_casual/loadouts.inc"
#include "include/offline_casual/self_defense.inc"
#include "include/offline_casual/rewards.inc"
#include "include/offline_casual/pyro_combo.inc"
#include "include/offline_casual/medic_vaccinator.inc"
#include "include/offline_casual/soldier_gardener.inc"
#include "include/offline_casual/heavy_support.inc"
#include "include/offline_casual/tactics_status.inc"
#include "include/offline_casual/tactics.inc"
#include "include/offline_casual/rare_spy.inc"

public APLRes AskPluginLoad2(Handle myself, bool late, char[] error, int errMax)
{
    MarkNativeAsOptional("TF2Econ_IsValidItemDefinition");
    MarkNativeAsOptional("TF2Econ_GetItemLoadoutSlot");
    // These diagnostics were added after the pinned NavBot release. They are
    // optional; missing diagnostics must not stop the actual bot manager.
    MarkNativeAsOptional("NavBotNavMesh.ComputeTravelDistance");
    MarkNativeAsOptional("NavBotNavArea.GetCostSoFar");
    return APLRes_Success;
}

public void OnPluginStart()
{
    if (GetEngineVersion() != Engine_TF2)
        SetFailState("TF2 is required");
    for (int i=0; i<=MAXPLAYERS; i++) g_Profile[i] = -1;
    RegConsoleCmd("sm_oc", MenuCommand);
    RegConsoleCmd("sm_oc_nav_generate", GenerateCommand);
    RegConsoleCmd("sm_oc_rare_spy", RareSpyCommand);
    AddCommandListener(RareSpyJoinClass, "joinclass");
    RegServerCmd("oc_tactics_status", TacticsStatusCommand);
    g_ComboEnabled = CreateConVar("oc_combo_pyro", "1", "Use short visible-target weapon combinations for equipped Pyros.", FCVAR_NONE, true, 0.0, true, 1.0);
    g_VaccinatorEnabled = CreateConVar("oc_vaccinator", "1", "Select Vaccinator resistance from a visible known enemy weapon.", FCVAR_NONE, true, 0.0, true, 1.0);
    g_GardenerEnabled = CreateConVar("oc_market_gardener", "1", "Use rocket-jump attacks for experienced Soldier bots with the Market Gardener.", FCVAR_NONE, true, 0.0, true, 1.0);
    g_ServerGravity = FindConVar("sv_gravity");
    g_HeavySupportEnabled = CreateConVar("oc_heavy_support", "1", "Allow experienced Heavies to share food with injured visible teammates.", FCVAR_NONE, true, 0.0, true, 1.0);
    g_TacticsDiagnostics = CreateConVar("oc_tactics_diagnostics", "0", "Export local bot tactics counters.", FCVAR_NONE, true, 0.0, true, 1.0);
    HookEvent("player_spawn", SpawnEvent);
    HookEvent("player_death", DeathEvent);
    HookEvent("player_hurt", RecordDamageThreat);
    HookEvent("teamplay_point_captured", CaptureEvent);
    HookEvent("teamplay_capture_blocked", DefendEvent);
    HookEvent("player_healed", HealEvent);
    HookEvent("teamplay_round_win", WinEvent);
    HookEvent("teamplay_game_over", MatchCompleteEvent);
    HookEvent("tf_game_over", MatchCompleteEvent);
    HookEvent("player_disconnect", HistoryDisconnect, EventHookMode_Pre);
    BuildPath(Path_SM, g_Events, sizeof(g_Events), "data/offline_casual/events.jsonl");
    BuildPath(Path_SM, g_Status, sizeof(g_Status), "data/offline_casual/status.cfg");
    char folder[PLATFORM_MAX_PATH];
    BuildPath(Path_SM, folder, sizeof(folder), "data/offline_casual");
    if (!DirExists(folder) && !CreateDirectory(folder, 448))
        SetFailState("Cannot create isolated save directory");
}

public void OnMapStart()
{
    g_Enabled = false;
    g_Generating = false;
    g_AutoGenerate = false;
    g_RareSpyPending = false;
    g_GenerationRequestedAt = 0.0;
    g_NextPopulation = 0.0;
    g_PathFailures = 0;
    g_StuckEvents = 0;
    g_RecoveryAttempts = g_RecoveryEscapes = g_ThreatReacquisitions = g_EngineerDefenseInterrupts = 0;
    g_HistoryOwner = 0;
    g_HistorySeconds = 0.0;
    for (int i=0; i<=MAXPLAYERS; i++) {
        g_Profile[i] = -1; g_Heal[i] = 0; g_NextDecision[i] = 0.0;
        g_InitialClassPending[i] = false;
        ResetCombo(i, true); ResetVaccinator(i, true); ResetGardener(i, true); ResetHeavySupport(i, true);
        ResetNavigationRecovery(i); ResetSelfDefense(i);
    }
    for (int i=0; i<POOL_MAX; i++) g_Used[i] = false;
}

public void OnMapEnd()
{
    EndMatchHistory(g_HistoryOwner);
    ReleaseGenerationClient();
    g_Enabled = false;
    g_Timer = null; // TIMER_FLAG_NO_MAPCHANGE destroys the timer.
}

public void OnPluginEnd()
{
    EndMatchHistory(g_HistoryOwner);
    ReleaseGenerationClient();
    if (!g_Enabled) return;
    for (int client=1; client<=MaxClients; client++) {
        if (g_Profile[client] >= 0 && IsClientInGame(client) && IsFakeClient(client))
            KickClient(client, "Offline Casual manager stopped");
    }
}

public void OnConfigsExecuted()
{
    if (!SafeServer()) { SetFailState("Requires dedicated -insecure -ip 127.0.0.1, sv_lan 1, sv_cheats 1"); return; }
    if (g_Timer != null) { delete g_Timer; }
    KeyValues session = new KeyValues("OfflineCasualSession");
    char path[PLATFORM_MAX_PATH];
    BuildPath(Path_SM, path, sizeof(path), "configs/offline_casual/session.cfg");
    if (!session.ImportFromFile(path)) { delete session; SetFailState("Missing launcher session.cfg"); return; }
    session.GetString("session", g_Session, sizeof(g_Session));
    if (!ValidSession(g_Session)) { delete session; SetFailState("Invalid session id"); return; }
    char expected[96], actual[96];
    session.GetString("map", expected, sizeof(expected));
    GetCurrentMap(actual, sizeof(actual));
    if (!StrEqual(expected, actual)) { delete session; SetFailState("Map does not match launcher session"); return; }
    g_Min = session.GetNum("minimum", 6);
    g_Max = session.GetNum("maximum", 18);
    if (g_Min < 2 || g_Min > g_Max || g_Max > MaxClients) { delete session; SetFailState("Invalid population limits"); return; }
    g_Target = session.GetNum("initial", g_Min);
    if (g_Target < g_Min || g_Target > g_Max) g_Target = g_Min;
    g_NextPopulation = GetGameTime() + GetRandomFloat(40.0, 120.0);
    g_UseWeapons = session.GetNum("weapons", 0) != 0;
    float interval = session.GetFloat("population_interval", 5.0);
    if (interval < 2.0) interval = 2.0;
    g_AutoGenerate = session.GetNum("auto_generate", 0) != 0;
    delete session;
    LoadProfiles();
    // Map reloads can preserve fake clients. Recover their identities by the unique pool name.
    for (int client=1; client<=MaxClients; client++) {
        if (!IsClientInGame(client) || !IsFakeClient(client) || !NavBotManager.IsNavBot(client)) continue;
        char botName[64]; GetClientName(client, botName, sizeof(botName));
        for (int p=0; p<g_Count; p++) {
            if (!g_Used[p] && StrEqual(botName, g_Names[p])) {
                g_Profile[client] = p;
                g_Used[p] = true;
                NavBotManager.GetNavBotByIndex(client).SetSkillLevel(g_Skills[p]);
                break;
            }
        }
    }
    // This manager owns the quota. Native TFBots and external quota managers must be off.
    ConVar quota = FindConVar("tf_bot_quota");
    if (quota != null) quota.IntValue = 0;
    // TF2 uses its own hibernation cvar; sv_hibernate_when_empty is absent
    // on the retail TF2 dedicated server. Keep both for compatible engines.
    ConVar tfHibernate = FindConVar("tf_allow_server_hibernation");
    if (tfHibernate != null) tfHibernate.BoolValue = false;
    ConVar hibernate = FindConVar("sv_hibernate_when_empty");
    if (hibernate != null) hibernate.BoolValue = false;
    if (g_UseWeapons) ConfigureRandomizer();
    g_Enabled = true;
    RecoverSequence();
    for (int client=1; client<=MaxClients; client++) StartMatchHistory(client);
    g_Timer = CreateTimer(interval, PopulationTick, _, TIMER_REPEAT|TIMER_FLAG_NO_MAPCHANGE);
    if (!NavBotNavMesh.IsLoaded() && g_AutoGenerate) StartGeneration();
    else if (NavBotNavMesh.IsLoaded()) CreateTimer(2.0, AuditNavigation, _, TIMER_FLAG_NO_MAPCHANGE);
    WriteStatus();
    LogMessage("OC session=%s map=%s profiles=%d target=%d weapons=%d", g_Session, actual, g_Count, g_Target, g_UseWeapons);
}

void LoadProfiles()
{
    g_Count = 0;
    g_RareSpy = -1;
    KeyValues kv = new KeyValues("OfflineCasualProfiles");
    char path[PLATFORM_MAX_PATH];
    BuildPath(Path_SM, path, sizeof(path), "configs/offline_casual/profiles.cfg");
    if (!kv.ImportFromFile(path) || !kv.GotoFirstSubKey()) { delete kv; SetFailState("Missing bot profiles"); return; }
    do {
        int p = g_Count++;
        char key[24];
        kv.GetSectionName(key, sizeof(key));
        kv.GetString("name", g_Names[p], sizeof(g_Names[]));
        kv.GetString("class", g_Classes[p], sizeof(g_Classes[]));
        kv.GetString("weapons", g_Weapons[p], sizeof(g_Weapons[]));
        kv.GetString("archetype", g_Archetypes[p], sizeof(g_Archetypes[]));
        g_Skills[p] = kv.GetNum("skill");
        g_Levels[p] = kv.GetNum("level");
        g_Switch[p] = kv.GetFloat("switch_chance", 0.05);
        char style[16]; kv.GetString("style", style, sizeof(style));
        g_Style[p] = StrEqual(style, "social") ? Style_Social : StrEqual(style, "aggressive") ? Style_Aggressive :
            StrEqual(style, "cautious") ? Style_Cautious : Style_Objective;
        if (g_Skills[p] < 0 || g_Skills[p] > 15 || TF2_GetClass(g_Classes[p]) == TFClass_Unknown || !ValidWeaponList(g_Weapons[p]))
        { delete kv; SetFailState("Invalid bot profile %d", p); return; }
        if (StrEqual(key, "rare_spy")) {
            g_RareSpy = p;
            g_RareSpyPending = GetRandomInt(1, 10000) <= kv.GetNum("chance_per_10000");
        }
    } while (g_Count < POOL_MAX && kv.GotoNextKey());
    delete kv;
    if (g_Count < 32) SetFailState("At least 32 virtual profiles required");
}

public Action PopulationTick(Handle timer)
{
    if (!g_Enabled || !SafeServer()) return Plugin_Continue;
    HistoryTick();
    if (!NavBotNavMesh.IsLoaded()) { WriteStatus(); return Plugin_Continue; }
    int humans, bots;
    for (int i=1; i<=MaxClients; i++) {
        if (!IsClientInGame(i)) continue;
        if (!IsFakeClient(i)) humans++;
        else if (g_Profile[i] >= 0) bots++;
    }
    if (GetGameTime() >= g_NextPopulation) {
        g_Target += GetRandomInt(-2, 2);
        if (g_Target < g_Min) g_Target = g_Min;
        if (g_Target > g_Max) g_Target = g_Max;
        g_NextPopulation = GetGameTime() + GetRandomFloat(40.0, 120.0);
    }
    // Reserve the owner's slot even before the client joins; never fill it with a bot.
    int desired = g_Target - (humans > 0 ? humans : 1);
    if (desired < 0) desired = 0;
    bool rare = g_RareSpyPending && RareSpyAvailable() && !g_Used[g_RareSpy];
    if (bots < desired && bots + humans < MaxClients) {
        int p = rare ? g_RareSpy : PickAvailableBotProfile(bots);
        if (p >= 0 && SpawnManagedBot(p) && rare) g_RareSpyPending = false;
    } else if (bots > desired || (rare && bots == desired)) {
        for (int i=MaxClients; i>=1; i--) {
            if (IsClientInGame(i) && !IsClientInKickQueue(i) && g_Profile[i] >= 0 && g_Profile[i] != g_RareSpy) {
                KickClient(i, "Disconnect by user.");
                break;
            }
        }
    }
    WriteStatus();
    ConVar diagnostics = FindConVar("oc_bot_loadouts_diagnostics");
    if (g_TacticsDiagnostics.BoolValue) WriteTacticsStatus();
    if (NativeBotLoadouts() && diagnostics != null && diagnostics.BoolValue)
        ServerCommand("oc_bot_loadouts_status");
    return Plugin_Continue;
}

bool SpawnManagedBot(int profile)
{
    NavBot bot = NavBot(g_Names[profile]);
    if (bot.IsNull) {
        LogError("OC NavBot creation failed");
        return false;
    }
    int client = bot.Index;
    g_Profile[client] = profile;
    g_Used[profile] = true;
    bot.SetSkillLevel(g_Skills[profile]);
    // NavBot joins a team before the manager applies the preferred class.
    g_InitialClassPending[client] = true;
    if (IsPlayerAlive(client))
        CreateTimer(0.25, EquipAfterSpawn, GetClientUserId(client), TIMER_FLAG_NO_MAPCHANGE);
    LogMessage("OC join id=%d name=%s level=%d skill=%d", profile, g_Names[profile], g_Levels[profile], g_Skills[profile]);
    return true;
}

int PickAvailableBotProfile(int bots)
{
    // Alternate the extremes with middle-skill players, even in small lobbies.
    int slot = bots % 4;
    int minimum = slot == 1 ? 11 : slot == 0 ? 0 : 5;
    int maximum = slot == 0 ? 4 : slot == 1 ? 15 : 10;
    int start = GetRandomInt(0, g_Count - 1), fallback = -1;
    for (int offset = 0; offset < g_Count; offset++) {
        int profile = (start + offset) % g_Count;
        if (g_Used[profile] || profile == g_RareSpy) continue;
        if (g_Skills[profile] >= minimum && g_Skills[profile] <= maximum) return profile;
        if (fallback < 0) fallback = profile;
    }
    return fallback;
}

public void OnClientDisconnect(int client)
{
    if (g_Profile[client] >= 0) g_Used[g_Profile[client]] = false;
    g_Profile[client] = -1;
    g_InitialClassPending[client] = false;
    g_Heal[client] = 0;
    ResetCombo(client, true);
    ResetVaccinator(client, true);
    ResetGardener(client, true);
    ResetHeavySupport(client, true);
    ResetNavigationRecovery(client);
    ResetSelfDefense(client);
}

public void OnClientPostAdminCheck(int client)
{
    if (IsFakeClient(client)) return;
    if (!LocalHuman(client)) KickClient(client, "Offline Casual accepts one loopback player only");
    else if (g_Enabled) WriteStatus();
}

public void SpawnEvent(Event event, const char[] name, bool dontBroadcast)
{
    if (!g_Enabled) return;
    int client = GetClientOfUserId(event.GetInt("userid"));
    StartMatchHistory(client);
    if (client > 0) {
        ResetCombo(client); ResetVaccinator(client); ResetGardener(client); ResetHeavySupport(client);
        ResetNavigationRecovery(client); ResetSelfDefense(client);
    }
    CreateTimer(0.25, EquipAfterSpawn, event.GetInt("userid"), TIMER_FLAG_NO_MAPCHANGE);
}

public void DeathEvent(Event event, const char[] name, bool dontBroadcast)
{
    if (!g_Enabled) return;
    if ((event.GetInt("death_flags") & TF_DEATHFLAG_DEADRINGER) != 0) return;
    int victim = GetClientOfUserId(event.GetInt("userid"));
    Reward(victim, "death");
    if (victim > 0) {
        ResetCombo(victim); ResetVaccinator(victim); ResetGardener(victim); ResetHeavySupport(victim);
        ResetNavigationRecovery(victim); ResetSelfDefense(victim);
    }
    int attacker = GetClientOfUserId(event.GetInt("attacker"));
    if (victim > 0 && attacker != victim) {
        Reward(attacker, "kill");
        Reward(GetClientOfUserId(event.GetInt("assister")), "assist");
    }
    if (victim > 0 && g_Profile[victim] >= 0 && GetRandomFloat(0.0, 1.0) < g_Switch[g_Profile[victim]]) {
        // Delayed client command changes the requested class; NavBot may later choose a team need.
        NavBot bot = NavBotManager.GetNavBotByIndex(victim);
        char command[64];
        if (GetRandomInt(0, 3) == 0) Format(command, sizeof(command), "joinclass random");
        else Format(command, sizeof(command), "joinclass %s", g_Classes[g_Profile[victim]]);
        bot.DelayedFakeClientCommand(command);
    }
}

public Action MenuCommand(int client, int args)
{
    if (!LocalHuman(client) || !g_Enabled) return Plugin_Handled;
    Menu menu = new Menu(MainMenuHandler);
    menu.SetTitle("Offline Casual — local only");
    char text[100];
    Format(text, sizeof(text), "Participants target: %d (%d..%d)", g_Target, g_Min, g_Max);
    menu.AddItem("status", text);
    menu.AddItem("weapons", "Unlocked weapon candidates", g_UseWeapons ? ITEMDRAW_DEFAULT : ITEMDRAW_DISABLED);
    menu.AddItem("nav", "Generate missing navigation (may freeze)", NavBotNavMesh.IsLoaded() ? ITEMDRAW_DISABLED : ITEMDRAW_DEFAULT);
    menu.Display(client, 30);
    return Plugin_Handled;
}

public int MainMenuHandler(Menu menu, MenuAction action, int client, int item)
{
    if (action == MenuAction_End) delete menu;
    else if (action == MenuAction_Select && LocalHuman(client)) {
        char key[24]; menu.GetItem(item, key, sizeof(key));
        if (StrEqual(key, "weapons")) ShowWeapons(client);
        else if (StrEqual(key, "nav")) StartGeneration();
        else PrintToChat(client, "[OC] Nav loaded: %d. Target: %d. Save/economy: external launcher.", NavBotNavMesh.IsLoaded(), g_Target);
    }
    return 0;
}
