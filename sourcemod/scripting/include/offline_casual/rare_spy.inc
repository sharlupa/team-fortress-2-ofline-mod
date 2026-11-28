// SPDX-License-Identifier: GPL-3.0-only
bool RareSpyAvailable()
{
    ConVar loadouts = FindConVar("oc_native_bot_loadouts");
    return g_RareSpy >= 0 && g_UseWeapons && loadouts != null && loadouts.BoolValue;
}

bool IsRareSpy(int client)
{
    return g_RareSpy >= 0 && client > 0 && g_Profile[client] == g_RareSpy;
}

public Action RareSpyCommand(int client, int args)
{
    if ((client != 0 && !LocalHuman(client)) || !g_Enabled || !SafeServer())
        return Plugin_Handled;
    if (!RareSpyAvailable()) {
        ReplyToCommand(client, "[Offline Casual] Rare Spy requires native bot loadouts.");
    } else if (g_Used[g_RareSpy]) {
        ReplyToCommand(client, "[Offline Casual] %s is already in this match.", g_Names[g_RareSpy]);
    } else {
        g_RareSpyPending = true;
        ReplyToCommand(client, "[Offline Casual] %s will join when navigation is ready.", g_Names[g_RareSpy]);
    }
    return Plugin_Handled;
}

public Action RareSpyJoinClass(int client, const char[] command, int args)
{
    if (!g_Enabled || !IsRareSpy(client)) return Plugin_Continue;
    char choice[24];
    GetCmdArg(1, choice, sizeof(choice));
    if (StrEqual(choice, "spy", false)) return Plugin_Continue;
    if (!IsPlayerAlive(client) && TF2_GetPlayerClass(client) != TFClass_Spy)
        FakeClientCommandEx(client, "joinclass spy");
    return Plugin_Handled;
}

