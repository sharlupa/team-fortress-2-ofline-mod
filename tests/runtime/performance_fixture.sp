// SPDX-License-Identifier: GPL-3.0-only
// Test only. Headless tick intervals without teleporting or freezing bots.
#pragma semicolon 1
#pragma newdecls required
#include <sourcemod>
#include <sdktools>
#include <navbot>
public Plugin myinfo={name="Performance Fixture",author="Offline Casual",description="Isolated runtime measurements",version="1"};
float g_Previous,g_ReadyAt,g_Start,g_Samples[10000];
int g_Count,g_Target,g_Deaths;
bool g_Recording,g_Done;
char g_Folder[PLATFORM_MAX_PATH];
public void OnPluginStart(){HookEvent("player_death",DeathEvent);}
public void DeathEvent(Event event,const char[] name,bool dontBroadcast){if(g_Recording)g_Deaths++;}
public void OnMapStart(){
 BuildPath(Path_SM,g_Folder,sizeof(g_Folder),"data/offline_casual");
 CreateTimer(0.5,Tick,_,TIMER_REPEAT|TIMER_FLAG_NO_MAPCHANGE);
}
public Action Tick(Handle timer){
 int bots;
 for(int i=1;i<=MaxClients;i++)if(IsClientInGame(i)&&NavBotManager.IsNavBot(i))bots++;
 if(!g_Target){
  char path[PLATFORM_MAX_PATH];BuildPath(Path_SM,path,sizeof(path),"configs/offline_casual/session.cfg");
  KeyValues kv=new KeyValues("OfflineCasualSession");if(kv.ImportFromFile(path))g_Target=kv.GetNum("initial")-1;delete kv;
 }
 float now=GetEngineTime();
 if(!g_Recording&&!g_Done){
  if(bots<g_Target||g_Target<1){g_ReadyAt=0.0;return Plugin_Continue;}
  if(g_ReadyAt==0.0)g_ReadyAt=now;
  if(now-g_ReadyAt<20.0)return Plugin_Continue;
  g_Recording=true;g_Start=now;g_Previous=now;
 }
 if(g_Recording){
  KeyValues kv=new KeyValues("OfflineBenchmark");
  kv.SetFloat("seconds",now-g_Start);kv.SetNum("bots",bots);kv.SetNum("deaths",g_Deaths);
  kv.SetNum("red_score",GetTeamScore(2));kv.SetNum("blue_score",GetTeamScore(3));
  kv.SetNum("samples",g_Count);kv.SetNum("done",now-g_Start>=60.0);
  char path[PLATFORM_MAX_PATH],temp[PLATFORM_MAX_PATH];
  Format(path,sizeof(path),"%s/benchmark.cfg",g_Folder);Format(temp,sizeof(temp),"%s.tmp",path);
  kv.ExportToFile(temp);RenameFile(path,temp);delete kv;
  if(now-g_Start>=60.0){
   g_Recording=false;g_Done=true;Format(path,sizeof(path),"%s/frame_intervals.csv",g_Folder);
   File file=OpenFile(path,"w");if(file!=null){for(int i=0;i<g_Count;i++)file.WriteLine("%.6f",g_Samples[i]);delete file;}
   return Plugin_Stop;
  }
 }
 return Plugin_Continue;
}
public void OnGameFrame(){
 float now=GetEngineTime();
 if(g_Recording&&g_Count<sizeof(g_Samples)&&now>g_Previous)g_Samples[g_Count++]=now-g_Previous;
 g_Previous=now;
}
