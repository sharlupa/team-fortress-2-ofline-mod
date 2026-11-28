// SPDX-License-Identifier: GPL-3.0-only
// Runtime test only: positions and health are fixed in a private headless server.
#pragma semicolon 1
#pragma newdecls required
#include <sourcemod>
#include <sdktools>
#include <sdkhooks>
#include <tf2_stocks>
#include <navbot>
public Plugin myinfo={name="Isolated Combo Fixture",author="Offline Casual",description="Test only",version="1"};
int g_Pyro, g_Target, g_Flame, g_Flare, g_Axe, g_Impacts, g_AxeActual;
bool g_RushPushed;
float g_Start, g_LastWrite, g_FirstFlameHit, g_Base[3];
public void OnPluginStart() { HookEvent("player_hurt", Hurt); }
public void OnMapStart() { g_Pyro=0; g_Target=0; g_Start=0.0; g_Flame=g_Flare=g_Axe=g_Impacts=g_AxeActual=0;g_LastWrite=0.0; g_FirstFlameHit=-1.0; g_RushPushed=false; CreateTimer(0.1, Tick, _, TIMER_REPEAT|TIMER_FLAG_NO_MAPCHANGE); }
public void Hurt(Event e,const char[] n,bool d) {
 if (GetClientOfUserId(e.GetInt("attacker"))!=g_Pyro || GetClientOfUserId(e.GetInt("userid"))!=g_Target) return;
 int id=e.GetInt("weaponid");
 if (id==view_as<int>(TF_WEAPON_FLAMETHROWER)) {
  if (!g_Flame) g_FirstFlameHit=GetGameTime()-g_Start;
  g_Flame++;
 }
 if (id==view_as<int>(TF_WEAPON_FLAREGUN))g_Flare++;
 if (id==view_as<int>(TF_WEAPON_FIREAXE))g_Axe++;
}
public void Damage(int victim,int attacker,int inflictor,float damage,int type,int weapon,const float force[3],const float position[3],int custom) {
 if(victim!=g_Target||attacker!=g_Pyro||damage<=0.0||GetClientHealth(victim)>=1000)return;
 char cls[64];if(inflictor>MaxClients&&IsValidEntity(inflictor))GetEntityClassname(inflictor,cls,sizeof(cls));
 if(StrEqual(cls,"tf_projectile_flare"))g_Impacts++;
 if(custom==TF_CUSTOM_BURNING||custom==TF_CUSTOM_BURNING_FLARE)return;
 if(weapon>MaxClients&&IsValidEntity(weapon)&&GetEntProp(weapon,Prop_Send,"m_iItemDefinitionIndex")==38)g_AxeActual++;
}
public Action Tick(Handle timer) {
 if (!g_Pyro) {
  for(int i=1;i<=MaxClients;i++) if(IsClientInGame(i)&&IsPlayerAlive(i)&&NavBotManager.IsNavBot(i)) { char name[64];GetClientName(i,name,sizeof(name));if(StrContains(name,"ComboProbe_")==0){g_Pyro=i;break;} }
  if(!g_Pyro)return Plugin_Continue;
  g_Target=CreateFakeClient("Combo_Target");
  if(!g_Target)SetFailState("Target creation failed");
  ChangeClientTeam(g_Pyro,3);TF2_SetPlayerClass(g_Pyro,TFClass_Pyro);TF2_RespawnPlayer(g_Pyro);
  SDKHook(g_Target,SDKHook_OnTakeDamagePost,Damage);
  ChangeClientTeam(g_Target,2);TF2_SetPlayerClass(g_Target,TFClass_Heavy);TF2_RespawnPlayer(g_Target);
  int cp=FindEntityByClassname(-1,"team_control_point");
  if(cp<1)SetFailState("Control point missing");
  GetEntPropVector(cp,Prop_Data,"m_vecAbsOrigin",g_Base);g_Base[2]+=25.0;
  g_Start=GetGameTime();
 }
 if(!IsClientInGame(g_Pyro)||!IsClientInGame(g_Target))SetFailState("Fixture player left");
 if(TF2_GetPlayerClass(g_Pyro)!=TFClass_Pyro){TF2_SetPlayerClass(g_Pyro,TFClass_Pyro);TF2_RespawnPlayer(g_Pyro);}
 if(!IsPlayerAlive(g_Pyro))TF2_RespawnPlayer(g_Pyro);
 if(!IsPlayerAlive(g_Target))TF2_RespawnPlayer(g_Target);
 float age=GetGameTime()-g_Start;
 float a[3],b[3],face[3],opposite[3];
 for(int k=0;k<3;k++){a[k]=g_Base[k];b[k]=g_Base[k];}
 a[0]-=90.0;b[0]+=90.0;
 bool rushing = age >= 11.0 && age < 24.0;
 if (rushing) {
  b[0]=a[0]+136.0;
  if (TF2_IsPlayerInCondition(g_Target, TFCond_KnockedIntoAir)) g_RushPushed=true;
 }
 if(age>=25.0)b[0]=a[0]+60.0;
 if(age>=50.0)TF2_AddCondition(g_Target,TFCond_Ubercharged,0.3);
 face[1]=0.0;opposite[1]=180.0;
 TeleportEntity(g_Pyro,a,age<0.2?face:NULL_VECTOR,NULL_VECTOR);
 float approach[3];
 if (rushing) approach[0]=-210.0;
 SetEntityMoveType(g_Pyro,MOVETYPE_NONE);
 SetEntityMoveType(g_Target,rushing ? MOVETYPE_WALK : MOVETYPE_NONE);
 TeleportEntity(g_Target,b,opposite,approach);
 SetEntityHealth(g_Pyro,175);SetEntityHealth(g_Target,1000);
 if(age-g_LastWrite<0.5)return Plugin_Continue;
 g_LastWrite=age;ServerCommand("oc_tactics_status");
 KeyValues kv=new KeyValues("ComboFixture");
 kv.SetFloat("seconds",age);kv.SetNum("done",age>=58.0);kv.SetNum("pyro",g_Pyro);kv.SetNum("target",g_Target);
 kv.SetNum("flame_hits",g_Flame);kv.SetNum("flare_hits",g_Flare);kv.SetNum("axe_hits",g_Axe);
 kv.SetFloat("first_flame_hit",g_FirstFlameHit);
 kv.SetNum("actual_flare_impacts",g_Impacts);kv.SetNum("actual_axe_hits",g_AxeActual);
 kv.SetNum("rush_pushed",g_RushPushed);
 kv.SetNum("target_burning",TF2_IsPlayerInCondition(g_Target,TFCond_OnFire));
 NavBot bot=NavBotManager.GetNavBotByIndex(g_Pyro);
 kv.SetNum("sensor_visible",NavBotSensorInterface.IsAbleToSeeEntity(bot.GetSensorInterface(),g_Target,true));
 char path[PLATFORM_MAX_PATH];BuildPath(Path_SM,path,sizeof(path),"data/offline_casual/combo_fixture.cfg");kv.ExportToFile(path);delete kv;
 return Plugin_Continue;
}
