// SPDX-License-Identifier: GPL-3.0-only
void RecoverSequence()
{
    // Recover from the append-only journal so a plugin reload cannot reuse event ids.
    File file = OpenFile(g_Events, "r");
    if (file == null) return;
    char line[256], prefix[80];
    Format(prefix, sizeof(prefix), "{\"id\":\"%s:", g_Session);
    int offset = strlen(prefix);
    while (file.ReadLine(line, sizeof(line))) {
        if (StrContains(line, prefix) == 0) {
            int sequence = StringToInt(line[offset]);
            if (sequence > g_Sequence) g_Sequence = sequence;
        }
    }
    delete file;
}

void Reward(int client, const char[] kind)
{
    if (!g_Enabled || !LocalHuman(client)) return;
    File file = OpenFile(g_Events, "a");
    if (file == null) { LogError("OC event log write failed"); return; }
    // Sequence remains monotonic across map changes during the process lifetime.
    // Terminate a partial tail left by a crashed write, then start a fresh JSON record.
    file.WriteLine("");
    file.WriteLine("{\"id\":\"%s:%d\",\"kind\":\"%s\"}", g_Session, ++g_Sequence, kind);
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
        Reward(client, "participation");
        if (GetClientTeam(client) == event.GetInt("team")) Reward(client, "win");
    }
}
