// SPDX-License-Identifier: GPL-3.0-only
// Test only: compile the actual journal writer against an isolated fake owner.
#pragma semicolon 1
#pragma newdecls required
#include <sourcemod>
#include <sdktools>
#include <navbot>
public Plugin myinfo={name="History Fixture",author="Offline Casual",description="Isolated journal writer check",version="1"};
bool g_Enabled=true;
int g_Sequence,g_Heal[MAXPLAYERS+1],g_Probe,g_Phase;
char g_Session[40],g_Events[PLATFORM_MAX_PATH],g_Folder[PLATFORM_MAX_PATH];
float g_Start;
bool LocalHuman(int client){return client>0&&client==g_Probe&&IsClientInGame(client);}
#include "include/offline_casual/rewards.inc"
public void OnPluginStart(){
 HookEvent("teamplay_round_win",WinEvent);
 HookEvent("teamplay_game_over",MatchCompleteEvent);
 HookEvent("tf_game_over",MatchCompleteEvent);
}
public void OnMapStart(){
 BuildPath(Path_SM,g_Folder,sizeof(g_Folder),"data/offline_casual");
 Format(g_Events,sizeof(g_Events),"%s/history_probe_events.jsonl",g_Folder);
 DeleteFile(g_Events);
 CreateTimer(0.1,Tick,_,TIMER_REPEAT|TIMER_FLAG_NO_MAPCHANGE);
}
public Action Tick(Handle timer){
 HistoryTick();
 if(!g_Probe){
  for(int i=1;i<=MaxClients;i++)if(IsClientInGame(i)&&IsPlayerAlive(i)&&NavBotManager.IsNavBot(i)){g_Probe=i;break;}
  if(!g_Probe)return Plugin_Continue;
  char path[PLATFORM_MAX_PATH];BuildPath(Path_SM,path,sizeof(path),"configs/offline_casual/session.cfg");
  KeyValues kv=new KeyValues("OfflineCasualSession");if(!kv.ImportFromFile(path))SetFailState("No isolated session");
  kv.GetString("session",g_Session,sizeof(g_Session));delete kv;
  StartMatchHistory(g_Probe);Reward(g_Probe,"kill");Reward(g_Probe,"assist");Reward(g_Probe,"death");
  Reward(0,"kill"); // Invalid owner must never be written.
  g_Start=GetGameTime();g_Phase=1;
 }
 if(g_Phase==1&&GetGameTime()-g_Start>=1.2){
  FireRoundWin(GetClientTeam(g_Probe),false);
  EndMatchHistory(g_Probe);
  g_Sequence=0;g_HistorySeconds=0.0;RecoverSequence();
  if(g_Sequence!=8||g_HistorySeconds<1.0)SetFailState("Journal sequence/time recovery failed");
  StartMatchHistory(g_Probe);Reward(g_Probe,"capture");g_Phase=2;g_Start=GetGameTime();
 }
 if(g_Phase==2&&GetGameTime()-g_Start>=1.2){
  FireRoundWin(GetClientTeam(g_Probe)==2 ? 3 : 2,true);
  FireGameOver("teamplay_game_over");
  FireGameOver("tf_game_over");
  EndMatchHistory(g_Probe);
  FireGameOver("teamplay_game_over");
  char path[PLATFORM_MAX_PATH];Format(path,sizeof(path),"%s/history_fixture.cfg",g_Folder);
  KeyValues kv=new KeyValues("HistoryFixture");kv.SetNum("done",1);kv.SetNum("sequence",g_Sequence);kv.SetString("session",g_Session);
  kv.ExportToFile(path);delete kv;return Plugin_Stop;
 }
 return Plugin_Continue;
}

void FireGameOver(const char[] name){
 Event event=CreateEvent(name,true);
 if(event==null)SetFailState("Missing game over event: %s",name);
 event.Fire();
}

void FireRoundWin(int team,bool fullRound){
 Event event=CreateEvent("teamplay_round_win",true);
 if(event==null)SetFailState("Missing teamplay_round_win event");
 event.SetInt("team",team);
 event.SetBool("full_round",fullRound);
 event.Fire();
}
