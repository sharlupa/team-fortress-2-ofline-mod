// SPDX-License-Identifier: GPL-3.0-only
// Test only. A Medic, an injured patient and an enemy with changing weapons.
#pragma semicolon 1
#pragma newdecls required
#include <sourcemod>
#include <sdktools>
#include <tf2_stocks>
#include <navbot>
public Plugin myinfo={name="Vaccinator Fixture",author="Offline Casual",description="Isolated runtime check",version="1"};
int g_Medic,g_Patient,g_Enemy,g_Stage=-1,g_HiddenBase,g_HiddenChanges;
int g_Seen[5],g_Healing[5],g_Visible[5];
float g_Start,g_WriteAt,g_Base[3],g_RevealAt,g_MatchAt;
char g_Weapons[5][64];
public void OnMapStart() { CreateTimer(0.1,Tick,_,TIMER_REPEAT|TIMER_FLAG_NO_MAPCHANGE); }
public Action Tick(Handle timer) {
 if(!g_Medic) {
  for(int i=1;i<=MaxClients;i++)if(IsClientInGame(i)&&IsPlayerAlive(i)&&NavBotManager.IsNavBot(i)){
   char name[64];GetClientName(i,name,sizeof(name));if(StrContains(name,"VaccProbe_")==0){g_Medic=i;break;}
  }
  if(!g_Medic)return Plugin_Continue;
  ChangeClientTeam(g_Medic,3);TF2_SetPlayerClass(g_Medic,TFClass_Medic);TF2_RespawnPlayer(g_Medic);
  g_Patient=CreateFakeClient("Vacc_Patient");g_Enemy=CreateFakeClient("Vacc_Enemy");
  if(!g_Patient||!g_Enemy)SetFailState("Cannot create fixture participants");
  ChangeClientTeam(g_Patient,3);TF2_SetPlayerClass(g_Patient,TFClass_Heavy);TF2_RespawnPlayer(g_Patient);
  ChangeClientTeam(g_Enemy,2);
  int cp=FindEntityByClassname(-1,"team_control_point");if(cp<1)SetFailState("No control point");
  GetEntPropVector(cp,Prop_Data,"m_vecAbsOrigin",g_Base);g_Base[2]+=25.0;g_Start=GetGameTime();
 }
 float age=GetGameTime()-g_Start;
 int stage=age<8.0?0:(age<16.0?1:(age<24.0?2:(age<32.0?3:4)));
 if(TF2_GetPlayerClass(g_Medic)!=TFClass_Medic){TF2_SetPlayerClass(g_Medic,TFClass_Medic);TF2_RespawnPlayer(g_Medic);}
 if(!IsPlayerAlive(g_Medic))TF2_RespawnPlayer(g_Medic);
 if(!IsPlayerAlive(g_Patient))TF2_RespawnPlayer(g_Patient);
 if(stage!=g_Stage){
  g_Stage=stage;
  TF2_SetPlayerClass(g_Enemy,stage==0?TFClass_Pyro:TFClass_Soldier);TF2_RespawnPlayer(g_Enemy);
  if(stage==2)FakeClientCommand(g_Enemy,"use tf_weapon_shotgun_soldier");
  if(stage==3){int gun=GetPlayerWeaponSlot(g_Medic,TFWeaponSlot_Secondary);g_HiddenBase=GetEntProp(gun,Prop_Send,"m_nChargeResistType");}
 }
 float medic[3],patient[3],enemy[3],face[3],opposite[3];
 for(int k=0;k<3;k++){medic[k]=g_Base[k];patient[k]=g_Base[k];enemy[k]=g_Base[k];}
 medic[0]-=90.0;patient[0]-=10.0;patient[1]-=35.0;enemy[0]+=95.0;enemy[1]+=60.0;
 if(stage==3)enemy[0]=medic[0]-400.0;
 face[1]=0.0;opposite[1]=180.0;
 TeleportEntity(g_Medic,medic,age<0.2?face:NULL_VECTOR,NULL_VECTOR);
 TeleportEntity(g_Patient,patient,face,NULL_VECTOR);TeleportEntity(g_Enemy,enemy,opposite,NULL_VECTOR);
 SetEntityMoveType(g_Medic,MOVETYPE_NONE);SetEntityMoveType(g_Patient,MOVETYPE_NONE);SetEntityMoveType(g_Enemy,MOVETYPE_NONE);
 SetEntityHealth(g_Medic,150);SetEntityHealth(g_Patient,240);SetEntityHealth(g_Enemy,300);
 int medigun=GetPlayerWeaponSlot(g_Medic,TFWeaponSlot_Secondary);
 if(medigun<=MaxClients||!IsValidEntity(medigun)||!HasEntProp(medigun,Prop_Send,"m_nChargeResistType"))return Plugin_Continue;
 int current=GetEntProp(medigun,Prop_Send,"m_nChargeResistType");
 NavBot bot=NavBotManager.GetNavBotByIndex(g_Medic);
 bool visible=NavBotSensorInterface.IsAbleToSeeEntity(bot.GetSensorInterface(),g_Enemy,true);
 if(visible)g_Visible[stage]++;
 int expected=stage==0?2:(stage==2||stage==3?0:1);
 if(current==expected) {
  g_Seen[stage]++;
  TFCond cond=expected==0?TFCond_SmallBulletResist:(expected==1?TFCond_SmallBlastResist:TFCond_SmallFireResist);
  if(GetEntPropEnt(medigun,Prop_Send,"m_hHealingTarget")==g_Patient&&TF2_IsPlayerInCondition(g_Patient,cond))g_Healing[stage]++;
 }
 if(stage==3&&current!=g_HiddenBase)g_HiddenChanges++;
 if(stage==4&&visible&&g_RevealAt==0.0)g_RevealAt=age;
 if(stage==4&&current==expected&&g_MatchAt==0.0)g_MatchAt=age;
 int weapon=GetEntPropEnt(g_Enemy,Prop_Send,"m_hActiveWeapon");
 if(weapon>MaxClients&&IsValidEntity(weapon))GetEntityClassname(weapon,g_Weapons[stage],sizeof(g_Weapons[]));
 if(age<g_WriteAt)return Plugin_Continue;g_WriteAt=age+0.5;
 ServerCommand("oc_tactics_status");
 KeyValues kv=new KeyValues("VaccinatorFixture");kv.SetFloat("seconds",age);kv.SetNum("done",age>=39.0);
 kv.SetNum("current",current);kv.SetNum("hidden_changes",g_HiddenChanges);kv.SetFloat("reacquire_delay",g_MatchAt-g_RevealAt);
 for(int i=0;i<5;i++) {char key[12];IntToString(i,key,sizeof(key));kv.JumpToKey(key,true);kv.SetNum("resist_samples",g_Seen[i]);kv.SetNum("healing_samples",g_Healing[i]);kv.SetNum("visible_samples",g_Visible[i]);kv.SetString("weapon",g_Weapons[i]);kv.GoBack();}
 char path[PLATFORM_MAX_PATH],temp[PLATFORM_MAX_PATH];BuildPath(Path_SM,path,sizeof(path),"data/offline_casual/vaccinator_fixture.cfg");Format(temp,sizeof(temp),"%s.tmp",path);if(kv.ExportToFile(temp))RenameFile(path,temp);delete kv;
 return Plugin_Continue;
}
