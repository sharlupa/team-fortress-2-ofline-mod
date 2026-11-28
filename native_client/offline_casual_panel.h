// TF2 Offline Casual SDK adapter. Distributed under SOURCE 1 SDK LICENSE.
#include "econ/confirm_dialog.h"
#include "filesystem.h"
#include "tf_item_schema.h"
#include "tf_matchcriteria.h"
#include "tier1/KeyValues.h"
#include "offline_casual_state.h"
#include "steam/steam_api.h"

namespace
{
    bool searching = false;
    double lastReply = 0.0;
    double nextPoll = 0.0;
    char bridge[40] = {};
    char requestId[40] = {};
    char heartbeat[40] = {};

    void ShowQueueError(const wchar_t *message)
    {
        ShowMessageBox("TF2 Offline Casual", message);
    }

    void SetSearching(bool active)
    {
        searching = active;
        IGameEvent *event = gameeventmanager->CreateEvent("party_queue_state_changed");
        if (event)
            gameeventmanager->FireEventClientSide(event);
    }

    bool SendRequest(const char *action)
    {
        KeyValuesAD request("OfflineCasualRequest");
        request->SetString("bridge", bridge);
        request->SetString("id", requestId);
        request->SetString("action", action);
        if (FStrEq(action, "queue"))
        {
            const auto &criteria = GTFPartyClient()->GetLocalGroupCriteria();
            const auto &maps = GetItemSchema()->GetMasterMapsList();
            KeyValues *selected = request->FindKey("maps", true);
            FOR_EACH_VEC(maps, i)
            {
                if (maps[i] && criteria.IsCasualMapSelected(maps[i]->m_nDefIndex))
                    selected->SetInt(maps[i]->pszMapName, 1);
            }
            if (!selected->GetFirstValue())
            {
                ShowQueueError(L"Выберите хотя бы одну карту.");
                return false;
            }
        }

        filesystem->CreateDirHierarchy("offline_casual", "MOD");
        if (!request->SaveToFile(filesystem, "offline_casual/request.tmp", "MOD") ||
            !filesystem->RenameFile("offline_casual/request.tmp", "offline_casual/request.cfg", "MOD"))
        {
            ShowQueueError(L"Не удалось отправить запрос поиска.");
            return false;
        }
        return true;
    }
}

bool OfflineCasualSearching()
{
    return searching;
}

void OfflineCasualStart()
{
    if (searching)
        return;

    KeyValuesAD config("OfflineCasualBridge");
    if (!config->LoadFromFile(filesystem, "offline_casual/bridge.cfg", "MOD") || !config->GetString("bridge")[0])
    {
        ShowQueueError(L"Запустите мод через TF2 Offline Casual.");
        return;
    }
    V_strncpy(bridge, config->GetString("bridge"), sizeof(bridge));

    if (!SteamAPI_IsSteamRunning())
    {
        ShowQueueError(L"Для подключения к LAN-матчу запустите Steam перед запуском мода.");
        Warning("[Offline Casual] Search stopped: SDK multiplayer requires Steam running.\n");
        return;
    }
    if (!steamapicontext || !steamapicontext->SteamUser())
    {
        ShowQueueError(L"Steam запущен после мода. Перезапустите мод для подключения.");
        return;
    }

    V_snprintf(requestId, sizeof(requestId), "%08x%08x", RandomInt(1, 0x7fffffff), RandomInt(1, 0x7fffffff));
    if (!SendRequest("queue"))
        return;

    GTFPartyClient()->SaveCasualCriteria();
    heartbeat[0] = 0;
    nextPoll = lastReply = Plat_FloatTime();
    SetSearching(true);
    GetMMDashboard()->OnCommand("dimmer_clicked");
}

void OfflineCasualCancel()
{
    if (searching && SendRequest("cancel"))
        SetSearching(false);
}

void OfflineCasualPoll()
{
    const double now = Plat_FloatTime();
    if (!searching || now < nextPoll)
        return;
    nextPoll = now + 0.25;

    KeyValuesAD reply("OfflineCasualResponse");
    if (reply->LoadFromFile(filesystem, "offline_casual/response.cfg", "MOD") &&
        FStrEq(reply->GetString("bridge"), bridge) && FStrEq(reply->GetString("id"), requestId))
    {
        const char *updated = reply->GetString("heartbeat");
        if (!FStrEq(updated, heartbeat))
        {
            V_strncpy(heartbeat, updated, sizeof(heartbeat));
            lastReply = now;
        }

        const char *state = reply->GetString("state");
        if (FStrEq(state, "ready"))
        {
            const int port = reply->GetInt("port");
            if (!SteamAPI_IsSteamRunning() || port < 1 || port > 65535)
            {
                SendRequest("cancel");
                SetSearching(false);
                ShowQueueError(port < 1 || port > 65535 ? L"Локальный сервер не передал корректный адрес."
                    : L"Steam закрыт. Для входа в LAN-матч мод должен запуститься при работающем Steam.");
                return;
            }
            SetSearching(false);
            char connect[64];
            V_snprintf(connect, sizeof(connect), "connect 127.0.0.1:%d\n", port);
            engine->ClientCmd_Unrestricted(connect);
        }
        else if (FStrEq(state, "error"))
        {
            SetSearching(false);
            wchar_t message[640];
            V_UTF8ToUnicode(reply->GetString("message"), message, sizeof(message));
            ShowQueueError(message);
        }
        else if (FStrEq(state, "cancelled"))
        {
            SetSearching(false);
        }
    }

    if (searching && now - lastReply > 30.0)
    {
        SendRequest("cancel");
        SetSearching(false);
        ShowQueueError(L"Сервис подготовки не отвечает. Запустите мод заново.");
    }
}

// Console equivalents exercise the same handlers as the native dashboard.
CON_COMMAND(oc_casual_search, "Start local Casual using the checked maps")
{
    OfflineCasualStart();
}

CON_COMMAND(oc_casual_cancel, "Cancel a local Casual search")
{
    OfflineCasualCancel();
}

CON_COMMAND(oc_casual_open, "Open the native Casual map selection panel")
{
    GetMMDashboard()->PostMessage(GetMMDashboard(), new KeyValues("PlayCasual"));
}

CON_COMMAND(oc_casual_select_map, "Select one local Casual map")
{
    if (args.ArgC() != 2)
        return;
    const MapDef_t *map = GetItemSchema()->GetMasterMapDefByName(args[1]);
    if (!map)
        return;
    auto &criteria = GTFPartyClient()->MutLocalGroupCriteria();
    criteria.ClearCasualCriteria();
    criteria.SetCasualMapSelected(map->m_nDefIndex, true);
}
