#!/usr/bin/env python3
"""Apply the isolated native-menu adapter to the pinned Valve SDK checkout."""
import argparse
import hashlib
import json
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SDK_REVISION = 'e1f1fd42271805072f052051c26c21caa2c87b04'


def function_body(source, signature, content):
    start = source.index('{', source.index(signature))
    end = source.index('\n}', start)
    return source[:start + 1] + '\n' + content + '\n' + source[end:]


def patch(sdk):
    sdk = Path(sdk).resolve()
    revision = subprocess.check_output(['git', '-C', str(sdk), 'rev-parse', 'HEAD'], encoding='utf-8').strip()
    if revision != SDK_REVISION:
        raise ValueError(f'Expected Valve SDK {SDK_REVISION}, got {revision}')
    base = sdk/'src/game/client/tf'
    record_path = sdk/'.offline-casual-sdk-patch.json'
    record = json.loads(record_path.read_text(encoding='utf-8')) if record_path.exists() else {}
    changes = {}
    previous = {}
    rich_text = sdk/'src/vgui2/vgui_controls/RichText.cpp'
    original = subprocess.check_output(['git', '-C', str(sdk), 'show',
                                        'HEAD:src/vgui2/vgui_controls/RichText.cpp'], encoding='utf-8')
    # The pinned SDK sees an unqualified min template on Linux only.
    changes[rich_text] = original.replace('#include "vgui/ILocalize.h"',
                                         '#include "vgui/ILocalize.h"\n#include <algorithm>').replace(
                                             'min<size_t>(', '(std::min<size_t>)(')
    server_project = sdk/'src/game/server/server_base.vpc'
    original = subprocess.check_output(['git', '-C', str(sdk), 'show',
                                        'HEAD:src/game/server/server_base.vpc'], encoding='utf-8')
    changes[server_project] = original.replace('texttoarray.py $(InputPath)', 'texttoarray.py $QUOTE$(InputPath)$QUOTE', 1)
    repeated_field = sdk/'src/thirdparty/protobuf-2.6.1/src/google/protobuf/repeated_field.h'
    original = subprocess.check_output(['git', '-C', str(sdk), 'show',
                                        'HEAD:'+repeated_field.relative_to(sdk).as_posix()], encoding='utf-8')
    # Win32 headers can define max as a macro before the server includes Protobuf.
    changes[repeated_field] = original.replace('std::max(', '(std::max)(')
    panel = base/'vgui/tf_matchmaking_dashboard_casual_criteria.cpp'
    original = subprocess.check_output(['git', '-C', str(sdk), 'show', 'HEAD:'+panel.relative_to(sdk).as_posix()], encoding='utf-8')
    original = original.replace('class CCasualSidePanel', '#include "offline_casual_panel.h"\n\nclass CCasualSidePanel', 1)
    original = original.replace('SetupQueueButton( k_eTFMatchGroup_Casual_12v12 );', '''SetupButtonAndTooltip( FindControl< Button >( "QueueButton" ),
			FindControl< EditablePanel >( "ToolTipButtonHack" ),
			OfflineCasualSearching() ? g_pVGuiLocalize->Find( "#TF_MM_AlreadyQueued" ) : nullptr );''', 1)
    changes[panel] = original.replace('GTFPartyClient()->RequestQueueForMatch( k_eTFMatchGroup_Casual_12v12 );', 'OfflineCasualStart();', 1)
    playlist = base/'vgui/tf_matchmaking_dashboard_playlist.cpp'
    original = subprocess.check_output(['git', '-C', str(sdk), 'show', 'HEAD:'+playlist.relative_to(sdk).as_posix()], encoding='utf-8')
    marker = 'void CPlayListEntry::UpdateDisabledState()\n{'
    changes[playlist] = original.replace(marker, marker+'\n\t// Local Casual is available without GC connectivity.\n\tif (m_eMatchGroup == k_eTFMatchGroup_Casual_12v12) { SetEnabled(); return; }', 1)
    dashboard = base/'vgui/tf_matchmaking_dashboard.cpp'
    original = subprocess.check_output(['git', '-C', str(sdk), 'show', 'HEAD:'+dashboard.relative_to(sdk).as_posix()], encoding='utf-8')
    # Valve's stock SDK redirects Find a Game to the community browser.
    changes[dashboard] = original.replace('\t\tOnPlayCommunity();\n\t\treturn;\n\t\tPopStack( 100, k_eSideRight );', '\t\tPopStack( 100, k_eSideRight );', 1)
    previous[dashboard] = changes[dashboard]
    changes[dashboard] = changes[dashboard].replace('#include "cbase.h"', '#include "cbase.h"\n#include "offline_casual_state.h"', 1)
    changes[dashboard] = changes[dashboard].replace('void GetQueuedString( wchar_t* pwszBuff, int nSize )\n{', '''void GetQueuedString( wchar_t* pwszBuff, int nSize )
{
    if (OfflineCasualSearching())
    {
        auto group = GetMatchGroupDescription(k_eTFMatchGroup_Casual_12v12);
        g_pVGuiLocalize->ConstructString(pwszBuff, nSize,
            g_pVGuiLocalize->Find("#TF_MM_QueueState_Format"), 1,
            g_pVGuiLocalize->Find(group->GetNameLocToken()));
        return;
    }''', 1)
    marker = 'void CTFMatchmakingDashboard::UpdateQueuePanel()\n{\n\tif ( '
    changes[dashboard] = changes[dashboard].replace(marker, marker+'OfflineCasualSearching() || ', 1)
    changes[dashboard] = changes[dashboard].replace('bool bCanManageQueue = false;', 'bool bCanManageQueue = OfflineCasualSearching();', 1)
    marker = '\telse if ( FStrEq( command, "leave_queue" ) ) \n\t{'
    changes[dashboard] = changes[dashboard].replace(marker, marker+'\n\t\tif (OfflineCasualSearching()) { OfflineCasualCancel(); return; }', 1)
    marker = '\t// THIS IS A HACK and works wonderfully\n\tGetMMDashboardParentManager()->UpdateParenting();'
    changes[dashboard] = changes[dashboard].replace(marker, '\tOfflineCasualPoll();\n\n'+marker, 1)
    gc_client = base/'tf_gc_client.cpp'
    original = subprocess.check_output(['git', '-C', str(sdk), 'show', 'HEAD:'+gc_client.relative_to(sdk).as_posix()], encoding='utf-8')
    original = original.replace('#include "mini_sha256.h"', '#include "mini_sha256.h"\n#include "inetchannelinfo.h"')
    marker = '\t\t// Build message to send server listing equipped items'
    original = original.replace(marker, '#include "offline_inventory_client.h"\n\n'+marker, 1)
    marker = '\t\tCGCClientSharedObjectCache *pSOCache = GetGCClient()->AddLocalSOCache( userSteamID, bufMsgSubscription.Base(), bufMsgSubscription.TellPut() );'
    capture = '''
        // Keep the API subscription in our private local bridge. No auth tickets are stored.
        char offlinePath[MAX_PATH];
        if (SteamUser() && userSteamID == SteamUser()->GetSteamID() &&
            filesystem->GetSearchPath("OC_INVENTORY", false, offlinePath, sizeof(offlinePath)) > 0 &&
            filesystem->WriteFile("inventory.tmp", "OC_INVENTORY", bufMsgSubscription) &&
            filesystem->RenameFile("inventory.tmp", "inventory.bin", "OC_INVENTORY"))
        {
            KeyValuesAD owner("OfflineInventoryOwner");
            owner->SetUint64("steamid", userSteamID.ConvertToUint64());
            owner->SaveToFile(filesystem, "owner.tmp", "OC_INVENTORY");
            filesystem->RenameFile("owner.tmp", "owner.cfg", "OC_INVENTORY");
        }
'''
    # Reject empty updates before they can clear the live cache. Persist only
    # after the SDK has accepted the subscription, keeping the old disk copy.
    guard = '''
        if (bufMsgSubscription.TellPut() <= 0 || bufMsgSubscription.TellPut() > 8 * 1024 * 1024 ||
            userSteamID != OfflineProfileOwner())
        {
            Warning("[Offline Casual] Ignored empty or mismatched inventory refresh.\\n");
            state.RequestSucceeded();
            state.m_eState = kWebapiInventoryState_InventoryReceived;
            return;
        }
'''
    changes[gc_client] = original.replace(marker, guard+'\n'+marker, 1)
    accepted = '\t\t// Version should match the one they said we have'
    changes[gc_client] = changes[gc_client].replace(accepted, capture+'\n'+accepted, 1)
    previous[gc_client] = changes[gc_client]
    marker = 'using namespace GCSDK;'
    changes[gc_client] = changes[gc_client].replace(marker, marker+'\nstatic ConVar oc_inventory_refresh("oc_inventory_refresh", "0", FCVAR_NONE, "Set to 1 to refresh the saved Steam inventory snapshot.");', 1)
    marker = '\tWebapiInventoryState_t &state = m_WebapiInventory;'
    changes[gc_client] = changes[gc_client].replace(marker, marker+'''
    if (oc_inventory_refresh.GetBool())
    {
        oc_inventory_refresh.SetValue(0);
        state.RequestSucceeded();
        state.m_eState = kWebapiInventoryState_RequestAuthToken;
    }
''', 1)
    marker = '\tcase kWebapiInventoryState_Init:\n'
    changes[gc_client] = changes[gc_client].replace(marker, marker+'''
    {
        // Once imported, a saved subscription can power the native inventory
        // without requesting a web auth ticket or contacting the inventory API.
        if (!SteamUser()) return;
        KeyValuesAD owner("OfflineInventoryOwner");
        unsigned int size = filesystem->Size("inventory.bin", "OC_INVENTORY");
        CUtlBuffer saved;
        if (size > 0 && size <= 8 * 1024 * 1024 &&
            owner->LoadFromFile(filesystem, "owner.cfg", "OC_INVENTORY") &&
            owner->GetUint64("steamid") == SteamUser()->GetSteamID().ConvertToUint64() &&
            filesystem->ReadFile("inventory.bin", "OC_INVENTORY", saved) &&
            saved.TellPut() == size &&
            GetGCClient()->AddLocalSOCache(SteamUser()->GetSteamID(), saved.Base(), saved.TellPut()))
        {
            Msg("[Offline Casual] Loaded saved inventory without a web request.\\n");
            state.m_eState = kWebapiInventoryState_InventoryReceived;
            break;
        }
    }
''', 1)
    server = sdk/'src/game/server/tf'
    gc_server = server/'tf_gc_server.cpp'
    original = subprocess.check_output(['git', '-C', str(sdk), 'show', 'HEAD:'+gc_server.relative_to(sdk).as_posix()], encoding='utf-8')
    original = original.replace('#include "iserver.h"', '#include "iserver.h"\n#include "filesystem.h"\n#include "inetchannelinfo.h"\n#include "func_respawnroom.h"')
    changes[gc_server] = original.replace('#endif // #ifdef ENABLE_GC_MATCHMAKING', '#include "offline_inventory_server.h"\n\n#endif // #ifdef ENABLE_GC_MATCHMAKING', 1)
    gc_server_h = server/'tf_gc_server.h'
    original = subprocess.check_output(['git', '-C', str(sdk), 'show', 'HEAD:'+gc_server_h.relative_to(sdk).as_posix()], encoding='utf-8')
    marker = '\tvoid ProcessPlayerInventoryRequest( CSteamID steamID, KeyValues* pKVRequest );'
    changes[gc_server_h] = original.replace(marker, marker+'\n\tbool ProcessOfflineInventory(CTFPlayer *player, KeyValues *request);', 1)
    rules = sdk/'src/game/shared/tf/tf_gamerules.cpp'
    original = subprocess.check_output(['git', '-C', str(sdk), 'show', 'HEAD:'+rules.relative_to(sdk).as_posix()], encoding='utf-8')
    marker = '\t\telse if ( FStrEq( pszCommand, "sdk_inventory" ) )'
    changes[rules] = original.replace(marker, '\t\telse if (FStrEq(pszCommand, "oc_local_inventory"))\n\t\t{\n\t\t\tGTFGCClientSystem()->ProcessOfflineInventory(pTFPlayer, pKeyValues);\n\t\t}\n'+marker, 1)
    changes[rules] = changes[rules].replace('#include "cbase.h"', '#include "cbase.h"\n#ifdef GAME_DLL\n#include "offline_server_endpoint.h"\n#endif', 1)
    marker = 'void CTFGameRules::LevelInitPostEntity( void )\n{\n\tBaseClass::LevelInitPostEntity();\n\n#ifdef GAME_DLL'
    if marker not in changes[rules]:
        raise ValueError('Server endpoint hook location changed')
    changes[rules] = changes[rules].replace(marker, marker+'\n\tOfflinePublishServerEndpoint();', 1)
    changes[rules] = changes[rules].replace('#include "offline_server_endpoint.h"',
        '#include "offline_server_endpoint.h"\nclass CTFPlayer;\nclass CTFWeaponBase;\n'
        'void OfflineRecordBotStrangeKill(CTFPlayer *scorer, CTFPlayer *victim, CTFWeaponBase *weapon);', 1)
    marker = 'EconEntity_OnOwnerKillEaterEvent( pAttackerEconWeapon, pTFPlayerScorer, pTFPlayerVictim, eKillEaterEvent );'
    if changes[rules].count(marker) != 1:
        raise ValueError('Strange kill attribution hook location changed')
    changes[rules] = changes[rules].replace(marker,
        'if (eKillEaterEvent == kKillEaterEvent_PlayerKill)\n'
        '\t\t\t\tOfflineRecordBotStrangeKill(pTFPlayerScorer, pTFPlayerVictim, pTFWeapon);\n\t\t\t\t'+marker, 1)
    menu = base/'tf_hud_mainmenuoverride.cpp'
    original = subprocess.check_output(['git', '-C', str(sdk), 'show', 'HEAD:'+menu.relative_to(sdk).as_posix()], encoding='utf-8')
    # The normal rank/avatar area must not disappear just because the local
    # match does not use the GC. Its rank data still comes from the SDK cache.
    original = original.replace('bool bConnectedToGC = GTFGCClientSystem()->BConnectedtoGC();', 'bool bConnectedToGC = true;', 1)
    original = original.replace('SetControlVisible("RankBorder", false);',
                                'SetControlVisible("RankBorder", true);', 1)
    original = original.replace('pPanelToAddTooltipTipTo->SetVisible(false);',
                                'pPanelToAddTooltipTipTo->SetVisible(true);', 1)
    marker = '\tlambdaAddTooltip( "TF2SettingsButton", "#MMenu_Tooltip_AdvOptions" );'
    original = original.replace(marker, marker+'''
    if (FindChildByName("SettingsButton"))
        SetControlVisible("SettingsButtonSDK", false);
    if (FindChildByName("TF2SettingsButton"))
        SetControlVisible("TF2SettingsButtonSDK", false);
''', 1)
    original = original.replace(
        'if ( steamapicontext && steamapicontext->SteamFriends() )\n'
        '\t\t{\n\t\t\tsteamapicontext->SteamFriends()->ActivateGameOverlayToWebPage( "https://steamcommunity.com/app/440/discussions/" );\n'
        '\t\t}',
        'vgui::system()->ShellExecute("open", "https://steamcommunity.com/app/440/discussions/");', 1)
    changes[menu] = original
    # Native local economy: keep Valve's store widgets, replace data/checkout.
    previous[gc_client] = changes[gc_client]
    changes[gc_client] = changes[gc_client].replace('using namespace GCSDK;', 'using namespace GCSDK;\n#include "offline_economy_client.h"', 1)
    marker = '\tWebapiInventoryThink();'
    before_economy_update = changes[gc_client]
    changes[gc_client] = changes[gc_client].replace(marker, marker+'\n\tOfflineEconomyUpdate();', 1)
    previous[gc_client] = before_economy_update.replace('\tBaseClass::Update( frametime );', '\tBaseClass::Update( frametime );\n\tOfflineEconomyUpdate();', 1)
    previous[gc_server] = changes[gc_server]
    changes[gc_server] = changes[gc_server].replace('#include "func_respawnroom.h"', '#include "func_respawnroom.h"\n#include "offline_local_items.h"', 1)
    previous[menu] = changes[menu]
    changes[menu] = changes[menu].replace('m_pStoreButton->SetVisible(false);', 'm_pStoreButton->SetVisible(true);\n\t\tm_pStoreButton->SetEnabled(true);\n\t\tm_pStoreButton->SetCommand("open_store");', 1)
    previous[menu] = changes[menu]
    changes[menu] = changes[menu].replace('m_pStoreButton->SetCommand("open_store");', 'm_pStoreButton->SetCommand("open_store");\n\t\tm_pStoreButton->AddActionSignalTarget(this);', 1)
    marker = 'void CHudMainMenuOverride::OnCommand( const char *command )\n{'
    changes[menu] = changes[menu].replace(marker, marker+'\n\tif (FStrEq(command, "open_store")) { EconUI()->OpenStorePanel(0, false); return; }', 1)
    changes[menu] = changes[menu].replace(marker, marker+'''
    if (FStrEq(command, "engine cl_coach_toggle") && !GTFGCClientSystem()->BConnectedtoGC())
    {
        ShowMessageBox("TF2 Offline Casual", L"Для наставничества требуется подключение к серверам TF2.", "#GameUI_OK");
        return;
    }
#ifndef REPLAY_ENABLED
    if (FStrEq(command, "engine replay_reloadbrowser"))
    {
        ShowMessageBox("TF2 Offline Casual", L"Повторы TF2 недоступны в этой сборке.", "#GameUI_OK");
        return;
    }
#endif
''', 1)
    store = sdk/'src/game/client/econ/store/store_panel.cpp'
    original = subprocess.check_output(['git', '-C', str(sdk), 'show', 'HEAD:'+store.relative_to(sdk).as_posix()], encoding='utf-8')
    original = original.replace('#include "econ/econ_storecategory.h"', '#include "econ/econ_storecategory.h"\n#include "offline_economy.h"', 1)
    original = function_body(original, 'void CStorePanel::RequestPricesheet( void )', '''
    if (IsPricesheetLoaded()) return;
    if (!EconUI()->GetStorePanel()) EconUI()->CreateStorePanel();
    if (!OfflineStoreLoadPrices(EconUI()->GetStorePanel())) OfflineStoreOpening() = true;''')
    original = function_body(original, 'void CStorePanel::DoCheckout()', '    OfflineStoreCheckout(this);')
    original = function_body(original, 'void CStorePanel::InitiateCheckout(', '    DoCheckout();')
    original = function_body(original, 'void CStorePanel::FinalizeTransaction(', '    return; // Local receipts are finalized by SQLite, never by Steam.')
    original = original.replace('void CStorePanel::OnTick( void )\n{', 'void CStorePanel::OnTick( void )\n{\n\tOfflineStoreTick(this);', 1)
    original = original.replace('for ( int i = 1; i < iPages; i++ )', 'for ( int i = 0; i < iPages; i++ )', 1)
    previous[store] = original
    marker = '\tg_StoreStatusPanel->SetDialogVariable( "updatetext", g_pVGuiLocalize->Find( pszText ) );'
    original = original.replace(marker, '''
    wchar_t fallback[1024];
    V_UTF8ToUnicode(pszText, fallback, sizeof(fallback));
    const wchar_t *localized = g_pVGuiLocalize->Find(pszText);
    g_StoreStatusPanel->SetDialogVariable("updatetext", localized ? localized : fallback);''', 1)
    changes[store] = original
    root_ui = base/'vgui/character_info_panel.cpp'
    original = subprocess.check_output(['git', '-C', str(sdk), 'show', 'HEAD:'+root_ui.relative_to(sdk).as_posix()], encoding='utf-8')
    original = original.replace('#include "tf_matchmaking_dashboard.h"', '#include "tf_matchmaking_dashboard.h"\n#include "offline_economy.h"', 1)
    changes[root_ui] = function_body(original, 'CStorePanel\t*CCharacterInfoPanel::OpenStorePanel(', '''
    if (!CStorePanel::IsPricesheetLoaded()) CStorePanel::RequestPricesheet();
    if (!CStorePanel::IsPricesheetLoaded() || !g_StorePanel)
    {
        OfflineStoreOpening() = true;
        OpenStoreStatusDialog(NULL, "Подготовка локального магазина…", false, false);
        return NULL;
    }
    engine->ClientCmd_Unrestricted("gameui_activate");
    if (iItemDef) g_StorePanel->StartAtItemDef(iItemDef, bAddToCart);
    g_StorePanel->ShowPanel(true);
    return g_StorePanel;''')
    econ_store = sdk/'src/game/shared/econ/econ_store.cpp'
    original = subprocess.check_output(['git', '-C', str(sdk), 'show', 'HEAD:'+econ_store.relative_to(sdk).as_posix()], encoding='utf-8')
    marker = 'int MakeMoneyStringInternal( wchar_t *pchDest, uint32 nDest, item_price_t unPrice, ECurrency eCurrencyCode, ELanguage eLanguage )\n{'
    changes[econ_store] = original.replace(marker, marker+'\n\tif (eCurrencyCode == k_ECurrencyUSD)\n\t\treturn V_snwprintf(pchDest, nDest, L"$%u.00", (unsigned int)unPrice);\n', 1)
    # Remove the former preview override from SDK checkouts that already applied it.
    preview = base/'vgui/store/v2/tf_store_preview_item2.cpp'
    changes[preview] = subprocess.check_output(['git', '-C', str(sdk), 'show', 'HEAD:'+preview.relative_to(sdk).as_posix()], encoding='utf-8')
    page = base/'vgui/store/v2/tf_store_page2.cpp'
    original = subprocess.check_output(['git', '-C', str(sdk), 'show', 'HEAD:'+page.relative_to(sdk).as_posix()], encoding='utf-8')
    marker = '\tconst StoreCategoryID_t unSubcategoryID = m_pPageData->m_vecSubcategories[ m_iCurrentSubcategory ]->m_unID;'
    changes[page] = original.replace(marker, '''
    if (m_iCurrentSubcategory < 0 || m_iCurrentSubcategory >= m_pPageData->m_vecSubcategories.Count())
        return;
'''+marker, 1)
    page_base = sdk/'src/game/client/econ/store/store_page.cpp'
    original = subprocess.check_output(['git', '-C', str(sdk), 'show', 'HEAD:'+page_base.relative_to(sdk).as_posix()], encoding='utf-8')
    marker = 'void CStorePage::OnCommand( const char *command )\n{'
    changes[page_base] = original.replace(marker, marker+'\n\tif (!Q_strnicmp(command, "marketplace", 11)) return;', 1)
    backpack = sdk/'src/game/client/econ/backpack_panel.cpp'
    original = subprocess.check_output(['git', '-C', str(sdk), 'show', 'HEAD:'+backpack.relative_to(sdk).as_posix()], encoding='utf-8')
    original = original.replace('#include "cbase.h"', '#include "cbase.h"\n#include "offline_economy.h"\n#include "offline_local_items.h"', 1)
    original = original.replace('if ( GetFirstCompatibleKeyForCrate( pItem ) != NULL )', 'if ((OfflineLocalItemID(pItem->GetItemID()) && pItem->GetItemDefIndex() == 5041) || GetFirstCompatibleKeyForCrate(pItem) != NULL)', 1)
    changes[backpack] = function_body(original, 'void CBackpackPanel::DoOpenCrateWithKey()', '''
    CUtlVector<CItemModelPanel *> selected;
    GetSelectedPanels(SELECT_FIRST, selected);
    if (selected.IsEmpty()) return;
    CEconItemView *crate = selected.Head()->GetItem();
    if (crate && OfflineLocalItemID(crate->GetItemID()) && crate->GetItemDefIndex() == 5041)
        OfflineStoreOpenCase(crate->GetItemID());
    else
        ShowMessageBox("TF2 Offline Casual", "Для открытия нужен кейс из локального магазина.", "#GameUI_OK");''')
    previous[backpack] = changes[backpack]
    changes[backpack] = changes[backpack].replace('void CBackpackPanel::OpenContextMenu()\n{\n\treturn;', 'void CBackpackPanel::OpenContextMenu()\n{', 1)
    marker = '\t\tif ( StrangeCountTransferItemDef == pItem->GetItemDefinition() )'
    changes[backpack] = changes[backpack].replace(marker, '''
        if (OfflineLocalItemID(pItem->GetItemID()) && OfflineStoreIsCase(pItem))
        {
            contextMenuBuilder.AddMenuItem(OfflineStoreMissingKey(pItem) ? L"Купить ключ" : L"Открыть", new KeyValues("Context_OpenCrateWithKey"), "primaryaction");
        }
        else if ( StrangeCountTransferItemDef == pItem->GetItemDefinition() )''', 1)
    changes[backpack] = function_body(changes[backpack], 'void CBackpackPanel::DoOpenCrateWithKey()', '''
    CUtlVector<CItemModelPanel *> selected;
    GetSelectedPanels(SELECT_FIRST, selected);
    if (selected.IsEmpty()) return;
    CEconItemView *crate = selected.Head()->GetItem();
    if (crate && OfflineLocalItemID(crate->GetItemID()) && OfflineStoreIsCase(crate))
        OfflineStoreOpenCase(crate->GetItemID());
    else
        ShowMessageBox("TF2 Offline Casual", "Подождите загрузки локальной копии контейнера.", "#GameUI_OK");''')
    # Backpack search is a menu interaction. Simulation time can stand still here.
    changes[backpack] = changes[backpack].replace('gpGlobals->curtime + 0.1f', 'Plat_FloatTime() + 0.1', 1)
    changes[backpack] = changes[backpack].replace('gpGlobals->curtime + 0.5f', 'Plat_FloatTime() + 0.5', 1)
    changes[backpack] = changes[backpack].replace('gpGlobals->curtime >= m_flFilterItemTime',
                                                   'Plat_FloatTime() >= m_flFilterItemTime', 1)
    changes[backpack] = changes[backpack].replace('ClearNameFilter( true );',
                                                  'ClearNameFilter( false );\n\t\tUpdateModelPanels();', 1)
    collection = base/'vgui/collection_crafting_panel.h'
    original = subprocess.check_output(['git', '-C', str(sdk), 'show', 'HEAD:'+collection.relative_to(sdk).as_posix()], encoding='utf-8')
    changes[collection] = original.replace('void SetWaitingForItem( eEconItemOrigin eOrigin );', '''void SetWaitingForItem( eEconItemOrigin eOrigin );
    // Local receipts feed the same animated reveal as a GC unbox response.
    void ShowOfflineUnboxResult(itemid_t id)
    {
        SetWaitingForItem(kEconItemOrigin_FoundInCrate);
        m_bShowImmediately = false;
        m_nFoundItemID.AddToTail(id);
    }''', 1)
    # Local ownership is independent from the optional real Steam API.
    def upstream(relative):
        path = sdk/'src'/relative
        return path, subprocess.check_output(['git', '-C', str(sdk), 'show', 'HEAD:'+path.relative_to(sdk).as_posix()], encoding='utf-8')
    path, text = upstream('game/server/tf/tf_weapon_builder.cpp')
    marker = '\tif ( ( pOwner->m_nButtons & IN_ATTACK ) && ( m_flNextPrimaryAttack <= gpGlobals->curtime ) )'
    if text.count(marker) != 1:
        raise ValueError('Unexpected TF2 builder input handler')
    changes[path] = text.replace(marker, '''\t// A bot must be able to inspect the actual server placement preview
\t// before pressing build. The stock client computes its own preview.
\tif ( pOwner->IsFakeClient() && m_hObjectBeingBuilt &&
\t     ( m_iBuildState == BS_PLACING || m_iBuildState == BS_PLACING_INVALID ) &&
\t     gpGlobals->tickcount % 4 == pOwner->entindex() % 4 )
\t{
\t\tUpdatePlacementState();
\t}

'''+marker, 1)
    path, text = upstream('game/client/tf/clientmode_tf.cpp')
    changes[path] = function_body(text, 'void ClientModeTFNormal::UpdateSteamRichPresence()', '''
    // Local Casual has no online party/join presence. The engine's Steam
    // context can be unavailable even if the game DLL sees Steam interfaces.
    // Calling engine->SetRichPresenceConnect then dereferences null in engine.so.
    return;''')
    path, text = upstream('game/client/clientmode_shared.cpp')
    text = text.replace('#include "cbase.h"', '#include "cbase.h"\n#include "offline_local_match_ui.h"', 1)
    marker = '\t\t\tif (IsPC())\n\t\t\t{\n\t\t\t\tg_pVGuiLocalize->ConstructString_safe( wszLocalized, g_pVGuiLocalize->Find( "#game_player_left_game" ), 2, wszPlayerName, wszReason );'
    text = text.replace(marker, '''			if (OfflineLocalMatchUI() && event->GetInt("bot") != 0)
			{
				const wchar_t *format = g_pVGuiLocalize->Find("#game_player_left_game");
				if (format)
				{
					g_pVGuiLocalize->ConstructString_safe(wszLocalized, format, 2, wszPlayerName, L"\\x001e");
					wchar_t *reason = wcschr(wszLocalized, L'\\x001e');
					if (reason)
					{
						while (reason > wszLocalized && (reason[-1] == L' ' || reason[-1] == L'(' || reason[-1] == L'[')) --reason;
						*reason = 0;
					}
				}
				else V_snwprintf(wszLocalized, ARRAYSIZE(wszLocalized), L"%ls left the game", wszPlayerName);
			}
			else if (IsPC())
			{
				g_pVGuiLocalize->ConstructString_safe( wszLocalized, g_pVGuiLocalize->Find( "#game_player_left_game" ), 2, wszPlayerName, wszReason );''', 1)
    marker = '\telse if ( Q_strcmp( "server_cvar", eventname ) == 0 )\n\t{'
    changes[path] = text.replace(marker, marker+'\n\t\tif (OfflineLocalMatchUI()) return;', 1)

    path, text = upstream('game/client/tf/vgui/tf_clientscoreboard.h')
    marker = 'm_iImagePingDead[SCOREBOARD_PING_ICONS];'
    changes[path] = text.replace(marker, marker+'\n\tint m_iOfflineAvatarBase = 0;', 1)

    path, text = upstream('game/client/tf/vgui/tf_clientscoreboard.cpp')
    text = text.replace('#include "cbase.h"', '#include "cbase.h"\n#include "offline_scoreboard.h"', 1)
    marker = '\tSetPlayerListImages( m_pPlayerListBlue );'
    text = text.replace(marker, '\tm_iOfflineAvatarBase = m_pImageList ? OfflineScoreboardAvatars(m_pImageList, QuickPropScale(16)) : 0;\n\n'+marker, 1)
    text = text.replace('if ( g_PR->IsFakePlayer( playerIndex ) )', 'const bool localBot = g_PR->IsFakePlayer(playerIndex) && OfflineLocalMatchUI();\n\t\t\tif (g_PR->IsFakePlayer(playerIndex) && !localBot)', 1)
    text = text.replace('int nPing = g_PR->GetPing( playerIndex );', 'int nPing = localBot ? OfflineScoreboardPing(g_PR->GetPlayerName(playerIndex), gpGlobals->curtime) : g_PR->GetPing(playerIndex);', 1)
    marker = '\t\t\tUpdatePlayerAvatar( playerIndex, pKeyValues );'
    changes[path] = text.replace(marker, '''			if (localBot && ShowAvatars() && m_iOfflineAvatarBase)
				pKeyValues->SetInt("avatar", m_iOfflineAvatarBase + OfflineScoreboardAvatarIndex(g_PR->GetPlayerName(playerIndex)));
			else
'''+marker, 1)
    profile_include = '#include "offline_profile.h"\n'
    changes[gc_client] = profile_include + changes[gc_client]
    changes[gc_client] = changes[gc_client].replace('steamapicontext && steamapicontext->SteamUser()', 'OfflineProfileOwner().IsValid()')
    changes[gc_client] = changes[gc_client].replace('steamapicontext->SteamUser()->GetSteamID()', 'OfflineProfileOwner()')
    changes[gc_client] = changes[gc_client].replace('        if (!SteamUser()) return;\n        KeyValuesAD owner', '        if (!OfflineProfileOwner().IsValid()) return;\n        KeyValuesAD owner', 1)
    changes[gc_client] = changes[gc_client].replace('owner->GetUint64("steamid") == SteamUser()->GetSteamID().ConvertToUint64()', 'owner->GetUint64("steamid") == OfflineProfileOwner().ConvertToUint64()')
    changes[gc_client] = changes[gc_client].replace('AddLocalSOCache(SteamUser()->GetSteamID(), saved.Base()', 'AddLocalSOCache(OfflineProfileOwner(), saved.Base()')
    changes[gc_client] = changes[gc_client].replace('void CTFGCClientSystem::PostInit()\n{\n\tBaseClass::PostInit();', 'void CTFGCClientSystem::PostInit()\n{\n\tBaseClass::PostInit();\n\tSetupGC();', 1)
    changes[gc_client] = changes[gc_client].replace('if ( state.m_hServerAuthTicket != k_HAuthTicketInvalid )', 'if ( SteamUser() && state.m_hServerAuthTicket != k_HAuthTicketInvalid )')
    signature = '\t\tif ( !SteamUser() )\n\t\t\treturn;\n\n\t\tCGCClientSharedObjectCache* pSOCache = GetSOCache( SteamUser()->GetSteamID() );'
    changes[gc_client] = changes[gc_client].replace(signature, '\t\tCGCClientSharedObjectCache* pSOCache = GetSOCache( OfflineProfileOwner() );', 1)
    changes[gc_client] = changes[gc_client].replace('#include "offline_inventory_client.h"', '''
        auto channel = engine->GetNetChannelInfo();
        if (channel && !V_strncmp(channel->GetAddress(), "127.0.0.1:", 10))
        {
            state.m_bLocalChangesApplied = false;
            state.m_eState = kWebapiInventoryState_SentToServer;
            return; // The local bridge is driven independently from web refresh.
        }
        if (!SteamUser()) return;''', 1)
    marker = '\tWebapiInventoryState_t &state = m_WebapiInventory;'
    changes[gc_client] = changes[gc_client].replace(marker, marker+'''
    static double nextOnlineRefresh = 10;
    if (Plat_FloatTime() >= nextOnlineRefresh &&
        (state.m_eState == kWebapiInventoryState_InventoryReceived || state.m_eState == kWebapiInventoryState_SentToServer))
    {
        nextOnlineRefresh = Plat_FloatTime() + 300;
        if (SteamUser() && SteamUser()->BLoggedOn() && SteamUser()->GetSteamID() == OfflineProfileOwner())
        {
            state.RequestSucceeded();
            state.m_eState = kWebapiInventoryState_RequestAuthToken;
        }
    }
''', 1)
    path, text = upstream('game/client/clientsteamcontext.h')
    changes[path] = profile_include + text.replace('return m_SteamIDLocalPlayer;', 'return OfflineProfileOwner().IsValid() ? OfflineProfileOwner() : m_SteamIDLocalPlayer;', 1)
    path, text = upstream('game/shared/econ/econ_item_inventory.cpp')
    text = text.replace('if ( steamapicontext->SteamUser() && GetLocalInventory() )', 'if ( OfflineProfileOwner().IsValid() && GetLocalInventory() )', 1)
    text = text.replace('CSteamID steamID = steamapicontext->SteamUser()->GetSteamID();', 'CSteamID steamID = OfflineProfileOwner();', 1)
    changes[path] = profile_include + text
    path, text = upstream('game/shared/tf/tf_item_inventory.cpp')
    text = text.replace('steamapicontext->SteamUser()->GetSteamID()', 'OfflineProfileOwner()')
    text = text.replace('!steamapicontext || !steamapicontext->SteamUser()', '!OfflineProfileOwner().IsValid()')
    text = text.replace('return MIN( iMaxItems, MAX_NUM_BACKPACK_SLOTS );', '''// The local armory must fit even when the imported Steam account is F2P.
#ifdef CLIENT_DLL
    if (m_OwnerID == OfflineProfileOwner()) iMaxItems = MAX(iMaxItems, DEFAULT_NUM_BACKPACK_SLOTS);
#endif
    return MIN( iMaxItems, MAX_NUM_BACKPACK_SLOTS );''', 1)
    text = text.replace('bool CTFPlayerInventory::CanPurchaseItems( int iItemCount ) const\n{', '''bool CTFPlayerInventory::CanPurchaseItems( int iItemCount ) const
{
#ifdef CLIENT_DLL
    if (m_OwnerID == OfflineProfileOwner()) return BaseClass::CanPurchaseItems(iItemCount);
#endif''', 1)
    start = text.index('void CTFPlayerInventory::LoadLocalLoadout()')
    end = text.index('\n}', start)
    loadout = text[start:end].replace('KeyValues *pLoadoutKV = new KeyValues("local_loadout");',
                                      'KeyValuesAD pLoadoutKV("local_loadout");', 1)
    loadout = loadout.replace('\tKeyValues *pActivePresetKV', '''
    const int numPresets = static_cast<int>(GetItemSchema()->GetNumAllowedItemPresets());
    if (numPresets <= 0) return;

\tKeyValues *pActivePresetKV''', 1)
    loadout = loadout.replace('m_ActivePreset[iClass] = activePreset;',
                              'm_ActivePreset[iClass] = clamp(activePreset, 0, numPresets - 1);', 1)
    loadout = loadout.replace('\n\tint numPresets = static_cast<int>(GetItemSchema()->GetNumAllowedItemPresets());', '', 1)
    marker = 'const int iClass = GetClassIndexFromString(pszClassName, TF_CLASS_COUNT_ALL);'
    loadout = loadout.replace(marker, marker+'''
            if (iClass < TF_FIRST_NORMAL_CLASS || iClass >= TF_LAST_NORMAL_CLASS)
                continue;''', 1)
    marker = 'const int iSlot = V_atoi(pLoadoutEntry->GetName());'
    loadout = loadout.replace(marker, marker+'''
                if (iSlot < 0 || iSlot >= CLASS_LOADOUT_POSITION_COUNT)
                    continue;''', 1)
    start_equip = loadout.index('\t\t\t\tif (iPreset == m_ActivePreset[iClass])')
    finish_equip = loadout.index('\n\t\t\t}', start_equip)
    loadout = loadout[:start_equip]+'''                if (iPreset == m_ActivePreset[iClass])
                    m_LoadoutItems[iClass][iSlot] = uItemId;'''+loadout[finish_equip:]
    loadout = loadout.replace('\tpLoadoutKV->deleteThis();', '''
    // The imported cache still marks Steam's selections as equipped. Use the
    // active local loadout to reconcile every item's class and slot flags.
    for (int index = 0; index < GetItemCount(); ++index)
    {
        auto item = GetItem(index);
        auto object = item ? item->GetSOCData() : NULL;
        if (!object) continue;
        for (int iClass = TF_FIRST_NORMAL_CLASS; iClass < TF_LAST_NORMAL_CLASS; ++iClass)
            object->UnequipFromClass(iClass);
    }
    for (int iClass = TF_FIRST_NORMAL_CLASS; iClass < TF_LAST_NORMAL_CLASS; ++iClass)
    {
        for (int iSlot = 0; iSlot < CLASS_LOADOUT_POSITION_COUNT; ++iSlot)
        {
            auto item = GetItemInLoadout(iClass, iSlot);
            auto object = item ? item->GetSOCData() : NULL;
            if (object) object->Equip(iClass, iSlot);
        }
    }
''', 1)
    text = text[:start]+loadout+text[end:]
    changes[path] = profile_include + text
    changes[dashboard] = profile_include + changes[dashboard].replace('SteamUser()->GetSteamID()', 'OfflineProfileOwner()')
    path, text = upstream('game/client/tf/vgui/tf_badge_panel.cpp')
    changes[path] = profile_include + text.replace('SteamUser()->GetSteamID()', 'OfflineProfileOwner()')
    path, text = upstream('game/client/tf/vgui/tf_pvp_rank_panel.cpp')
    text = text.replace('steamapicontext->SteamUser()->GetSteamID()', 'OfflineProfileOwner()').replace('SteamUser()->GetSteamID()', 'OfflineProfileOwner()')
    text = text.replace('!steamapicontext || !steamapicontext->SteamUser()', '!OfflineProfileOwner().IsValid()')
    text = text.replace('steamapicontext->SteamUser() ?', 'OfflineProfileOwner().IsValid() ?').replace('SteamUser() ?', 'OfflineProfileOwner().IsValid() ?')
    changes[path] = profile_include + text
    path, text = upstream('game/shared/gc_clientsystem.cpp')
    changes[path] = text.replace('void CGCClientSystem::SetupGC()\n{', 'void CGCClientSystem::SetupGC()\n{\n\tif (m_bInittedGC) return;', 1)
    path, text = upstream('game/client/tf/c_tf_player.cpp')
    start = text.index('void C_TFPlayer::UpdateInventory( bool bInit )')
    before, body = text[:start], text[start:]
    body = body.replace('if ( GetSteamID( &steamIDForPlayer ) )', 'if ((IsLocalPlayer() && (steamIDForPlayer = OfflineProfileOwner()).IsValid()) || GetSteamID(&steamIDForPlayer))', 1)
    changes[path] = profile_include + before + body
    path, text = upstream('game/client/tf/vgui/tf_statsummary.cpp')
    changes[path] = text
    path, text = upstream('game/client/tf/c_tf_gamestats.cpp')
    for event in ('Event_Catalog(', 'Event_Crafting(', 'Event_Store(', 'Event_ItemTransaction('):
        text = function_body(text, 'void C_CTFGameStats::'+event, '    return; // Local economy records stay in SQLite, never in Steam telemetry.')
    changes[path] = text
    changes[store] = function_body(changes[store], 'bool CStorePanel::ShouldUpsellStamps(', '    return false; // Local shop has no Steam donation upsell.')
    changes[store] = function_body(changes[store], 'bool CStorePanel::HasValidUpsellStamps(', '    return false;')
    path, text = upstream('game/server/tf/tf_player.cpp')
    text = text.replace('#include "tier0/memdbgon.h"', '#include "offline_bot_loadouts.h"\n#include "tier0/memdbgon.h"', 1)
    run_command = text.index('void CTFPlayer::PlayerRunCommand(')
    base_call = text.index('\tBaseClass::PlayerRunCommand( ucmd, moveHelper );', run_command)
    text = text[:base_call] + '\tOfflineHandleRareSpyAttack(this, ucmd);\n' + text[base_call:]
    text = text.replace('CEconItemView *pItem = m_Inventory.GetItemInLoadout( iClass, iSlot );', '''CEconItemView *pItem = OfflineBotLoadoutItem(this, iClass, iSlot);
    if (!pItem) pItem = m_Inventory.GetItemInLoadout(iClass, iSlot);''', 1)
    start = text.index('void CTFPlayer::ValidateWearables(')
    end = text.index('void CTFPlayer::PostInventoryApplication(', start)
    section = text[start:end]
    for slot in ('iLoadoutSlot', 'i'):
        original_call = f'TFInventoryManager()->GetItemInLoadoutForClass( GetPlayerClass()->GetClassIndex(), {slot}, &steamIDForPlayer )'
        section = section.replace(original_call, f'(IsFakeClient() ? GetLoadoutItem(GetPlayerClass()->GetClassIndex(), {slot}) : {original_call})')
    text = text[:start] + section + text[end:]
    changes[path] = text
    for path, changed in changes.items():
        upstream = subprocess.check_output(['git', '-C', str(sdk), 'show', 'HEAD:'+path.relative_to(sdk).as_posix()], encoding='utf-8')
        owned = record.get(path.relative_to(sdk).as_posix()) == hashlib.sha256(path.read_bytes()).hexdigest()
        if path.read_text(encoding='utf-8') not in (upstream, changed, previous.get(path)) and not owned:
            raise ValueError(f'Refusing to replace local SDK edits: {path}')
    for path, changed in changes.items():
        if path.read_text(encoding='utf-8') != changed:
            path.write_text(changed, encoding='utf-8')
    record_path.write_text(json.dumps({path.relative_to(sdk).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
                                      for path in changes}, indent=2)+'\n')
    for source, destination in [('offline_profile.h', sdk/'src/game/shared'),
                                ('offline_inventory_bridge.h', base),
                                ('offline_casual_panel.h', base/'vgui'),
                                ('offline_casual_state.h', base/'vgui'),
                                ('offline_local_match_ui.h', sdk/'src/game/client'),
                                ('offline_scoreboard.h', base/'vgui'),
                                ('offline_inventory_client.h', base),
                                ('offline_inventory_server.h', server),
                                ('offline_bot_loadouts.h', server),
                                ('offline_bot_cosmetics.h', server),
                                ('offline_bot_weapon_finishes.h', server),
                                ('offline_server_endpoint.h', sdk/'src/game/shared/tf'),
                                ('offline_local_items.h', base),
                                ('offline_local_items.h', server),
                                ('offline_economy.h', base),
                                ('offline_armory.h', base),
                                ('offline_match_history.h', base),
                                ('offline_case_catalog.h', base),
                                ('offline_economy_client.h', base)]:
        header = destination/source
        content = (ROOT/'native_client'/source).read_bytes()
        if not header.exists() or header.read_bytes() != content:
            header.write_bytes(content)
    print('Native Casual adapter applied:', sdk)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('sdk', type=Path)
    patch(parser.parse_args().sdk)
