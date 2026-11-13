// SPDX-License-Identifier: GPL-3.0-only
bool SafeServer()
{
    if (!IsDedicatedServer() || !FindConVar("sv_lan").BoolValue || !FindConVar("sv_cheats").BoolValue) return false;
    char ip[64], command[2048];
    GetCommandLineParam("-ip", ip, sizeof(ip));
    if (!StrEqual(ip, "127.0.0.1") || !GetCommandLine(command, sizeof(command))) return false;
    // Check complete option tokens, not a substring of a path.
    char options[96][128];
    int count = ExplodeString(command, " ", options, sizeof(options), sizeof(options[]));
    bool insecure, secure;
    for (int i=0; i<count; i++) {
        if (StrEqual(options[i], "-insecure")) insecure = true;
        if (StrEqual(options[i], "-secure")) secure = true;
    }
    return insecure && !secure;
}

bool ValidSession(const char[] text)
{
    if (strlen(text) != 32) return false;
    for (int i=0; i<32; i++) if (!((text[i]>='0' && text[i]<='9') || (text[i]>='a' && text[i]<='f'))) return false;
    return true;
}

bool LocalHuman(int client)
{
    if (client <= 0 || !IsClientInGame(client) || IsFakeClient(client)) return false;
    char ip[64];
    if (!GetClientIP(client, ip, sizeof(ip), true) || !StrEqual(ip, "127.0.0.1")) return false;
    // The save belongs to a single local owner, not every process using loopback.
    for (int i=1; i<client; i++) if (IsClientInGame(i) && !IsFakeClient(i)) return false;
    return true;
}
