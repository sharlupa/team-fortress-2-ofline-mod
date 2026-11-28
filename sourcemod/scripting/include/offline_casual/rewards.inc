// SPDX-License-Identifier: GPL-3.0-only
void RecoverSequence()
{
    // Recover from the append-only journal so a plugin reload cannot reuse event ids.
    File file = OpenFile(g_Events, "r");
    if (file == null) return;
    char line[512], prefix[80];
    Format(prefix, sizeof(prefix), "{\"id\":\"%s:", g_Session);
    int offset = strlen(prefix);
    while (file.ReadLine(line, sizeof(line))) {
        if (StrContains(line, prefix) == 0) {
            int sequence = StringToInt(line[offset]);
            if (sequence > g_Sequence) g_Sequence = sequence;
            int elapsed = StrContains(line, "\"seconds\":");
            if (elapsed >= 0) {
                int seconds = StringToInt(line[elapsed+10]);
                if (seconds > 0 && seconds <= 2678400 && float(seconds) > g_HistorySeconds) g_HistorySeconds = float(seconds);
            }
        }
    }
    delete file;
}

int g_HistoryOwner;
float g_HistoryJoinedAt, g_HistorySeconds, g_HistoryNextTick;

void StartMatchHistory(int client)
{
    if (!g_Enabled || !LocalHuman(client) || GetClientTeam(client) < 2 || g_HistoryOwner != 0) return;
    g_HistoryOwner = client;
    g_HistoryJoinedAt = GetGameTime();
    g_HistoryNextTick = GetGameTime() + 15.0;
    Reward(client, "match_start");
}

void EndMatchHistory(int client)
{
    if (client != g_HistoryOwner || client <= 0) return;
    Reward(client, "match_end");
    float elapsed = GetGameTime()-g_HistoryJoinedAt;
    if (elapsed > 0.0) g_HistorySeconds += elapsed;
    g_HistoryOwner = 0;
}

void HistoryTick()
{
    if (g_HistoryOwner > 0 && GetGameTime() >= g_HistoryNextTick) {
        Reward(g_HistoryOwner, "match_tick");
        g_HistoryNextTick = GetGameTime()+15.0;
    }
}

public void HistoryDisconnect(Event event, const char[] name, bool dontBroadcast)
{
    EndMatchHistory(GetClientOfUserId(event.GetInt("userid")));
}

public void MatchCompleteEvent(Event event, const char[] name, bool dontBroadcast)
{
    RewardMatchCompletion();
}

void RewardMatchCompletion()
{
    int client = g_HistoryOwner;
    if (client > 0 && LocalHuman(client) && GetClientTeam(client) >= 2)
        Reward(client, "match_complete");
}

void Reward(int client, const char[] kind, int winner = -1)
{
    if (!g_Enabled || !LocalHuman(client)) return;
    File file = OpenFile(g_Events, "a");
    if (file == null) { LogError("OC event log write failed"); return; }
    // Sequence remains monotonic across map changes during the process lifetime.
    // Terminate a partial tail left by a crashed write, then start a fresh JSON record.
    file.WriteLine("");
    char id[64], map[96], result[16], extra[128];
    // Both game-over events and a plugin reload can report the same completion.
    if (StrEqual(kind, "match_complete"))
        Format(id, sizeof(id), "%s:match_complete", g_Session);
    else
        Format(id, sizeof(id), "%s:%d", g_Session, ++g_Sequence);
    GetCurrentMap(map, sizeof(map));
    float seconds = g_HistorySeconds;
    if (client == g_HistoryOwner && GetGameTime() > g_HistoryJoinedAt) seconds += GetGameTime()-g_HistoryJoinedAt;
    if (winner >= 0) {
        strcopy(result, sizeof(result), winner < 2 ? "stalemate" : (winner == GetClientTeam(client) ? "win" : "loss"));
        Format(extra, sizeof(extra), ",\"result\":\"%s\",\"red_score\":%d,\"blue_score\":%d", result, GetTeamScore(2), GetTeamScore(3));
    }
    file.WriteLine("{\"id\":\"%s\",\"kind\":\"%s\",\"session\":\"%s\",\"map\":\"%s\",\"time\":%d,\"seconds\":%d%s}",
        id, kind, g_Session, map, GetTime(), RoundToFloor(seconds), extra);
    file.Flush();
    delete file;
}

public void CaptureEvent(Event event, const char[] name, bool dontBroadcast)
{
    char cappers[MAXPLAYERS+1];
    event.GetString("cappers", cappers, sizeof(cappers));
    for (int i=0; i<strlen(cappers); i++) Reward(cappers[i], "capture");
}

public void DefendEvent(Event event, const char[] name, bool dontBroadcast)
{
    Reward(event.GetInt("blocker"), "defend");
}

public void HealEvent(Event event, const char[] name, bool dontBroadcast)
{
    int client = GetClientOfUserId(event.GetInt("healer"));
    if (!g_Enabled || !LocalHuman(client)) return;
    int patient = GetClientOfUserId(event.GetInt("patient"));
    if (patient <= 0 || patient == client || !IsClientInGame(patient) || GetClientTeam(patient) != GetClientTeam(client)) return;
    g_Heal[client] += event.GetInt("amount");
    while (g_Heal[client] >= 600) { g_Heal[client] -= 600; Reward(client, "heal"); }
}

public void WinEvent(Event event, const char[] name, bool dontBroadcast)
{
    for (int client=1; client<=MaxClients; client++) {
        if (!LocalHuman(client) || GetClientTeam(client) < 2) continue;
        Reward(client, "round_end", event.GetInt("team"));
        Reward(client, "participation");
        if (GetClientTeam(client) == event.GetInt("team")) Reward(client, "win");
    }
    // By default the local server can repeat rounds indefinitely without a game-over event.
    if (event.GetBool("full_round") && FindConVar("mp_timelimit").IntValue == 0
        && FindConVar("mp_winlimit").IntValue == 0 && FindConVar("mp_maxrounds").IntValue == 0
        && FindConVar("mp_windifference").IntValue == 0)
        RewardMatchCompletion();
}
