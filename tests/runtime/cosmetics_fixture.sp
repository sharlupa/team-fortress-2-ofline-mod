// SPDX-License-Identifier: GPL-3.0-only
// Isolated test only: exercise all classes, regeneration and stable appearance.
#pragma semicolon 1
#pragma newdecls required
#include <sourcemod>
#include <sdktools>
#include <tf2_stocks>
#include <navbot>
public Plugin myinfo={name="Cosmetics Fixture",author="Offline Casual",description="Isolated runtime check",version="1"};
int g_Bots[3],g_Stage=-1,g_Respawned=-1,g_Snapshot=-1;
float g_Start;
char g_Folder[PLATFORM_MAX_PATH];
public void OnMapStart(){
 BuildPath(Path_SM,g_Folder,sizeof(g_Folder),"data/offline_casual");
 CreateTimer(0.1,Tick,_,TIMER_REPEAT|TIMER_FLAG_NO_MAPCHANGE);
}
public Action Tick(Handle timer){
 if(!g_Bots[0]){
  int count=0;
  for(int i=1;i<=MaxClients&&count<3;i++)if(IsClientInGame(i)&&IsPlayerAlive(i)&&NavBotManager.IsNavBot(i)){
   char name[64];GetClientName(i,name,sizeof(name));if(StrContains(name,"OutfitProbe_")==0)g_Bots[count++]=i;
  }
  if(count<3){g_Bots[0]=0;return Plugin_Continue;}
  g_Start=GetGameTime();ServerCommand("oc_bot_cosmetics_validate; oc_bot_loadouts_validate");
 }
 float age=GetGameTime()-g_Start;
 int stage=RoundToFloor(age/6.0);
 if(stage>=9){
  char path[PLATFORM_MAX_PATH];Format(path,sizeof(path),"%s/cosmetics_done.cfg",g_Folder);
  KeyValues kv=new KeyValues("CosmeticsFixture");kv.SetNum("done",1);kv.ExportToFile(path);delete kv;
  return Plugin_Stop;
 }
 if(stage!=g_Stage){
  g_Stage=stage;
  for(int i=0;i<3;i++){
   int bot=g_Bots[i];ChangeClientTeam(bot,3);TF2_SetPlayerClass(bot,view_as<TFClassType>((stage+i)%9+1));TF2_RespawnPlayer(bot);
  }
 }
 if(age-stage*6.0>3.0&&g_Respawned!=stage){
  g_Respawned=stage;for(int i=0;i<3;i++)TF2_RespawnPlayer(g_Bots[i]);
 }
 for(int i=0;i<3;i++){
  int bot=g_Bots[i];SetEntityMoveType(bot,MOVETYPE_NONE);SetEntityHealth(bot,300);
  TF2_AddCondition(bot,TFCond_Ubercharged,0.3);
 }
 int snapshot=stage*2+(age-stage*6.0>=4.5?1:0);
 if(age-stage*6.0<1.5||g_Snapshot==snapshot)return Plugin_Continue;
 g_Snapshot=snapshot;
 ServerCommand("oc_bot_loadouts_status");ServerExecute();
 char from[PLATFORM_MAX_PATH],to[PLATFORM_MAX_PATH];
 Format(from,sizeof(from),"%s/bot_equipment.cfg",g_Folder);Format(to,sizeof(to),"%s/cosmetics_%02d.cfg",g_Folder,snapshot);
 KeyValues kv=new KeyValues("OfflineBotEquipment");if(kv.ImportFromFile(from))kv.ExportToFile(to);delete kv;
 return Plugin_Continue;
}
