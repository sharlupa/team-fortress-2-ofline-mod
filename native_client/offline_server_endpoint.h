// TF2 Offline Casual SDK adapter. Distributed under SOURCE 1 SDK LICENSE.
#ifndef OFFLINE_SERVER_ENDPOINT_H
#define OFFLINE_SERVER_ENDPOINT_H
#include "iserver.h"
#include "filesystem.h"
#include "tier1/KeyValues.h"

static void OfflinePublishServerEndpoint()
{
    static ConVarRef lan("sv_lan");
    if (!engine->IsDedicatedServer() || !lan.GetBool()) return;
    auto server = engine->GetIServer();
    int port = server ? server->GetLocalUDPPort() : 0;
    if (port < 1 || port > 65535) return;
    KeyValuesAD session("OfflineCasualSession");
    if (!session->LoadFromFile(filesystem, "addons/sourcemod/configs/offline_casual/session.cfg", "MOD")) return;
    const char *id = session->GetString("session");
    if (V_strlen(id) != 32) return;
    for (const char *digit = id; *digit; ++digit)
        if ((*digit < '0' || *digit > '9') && (*digit < 'a' || *digit > 'f')) return;
    KeyValuesAD endpoint("OfflineCasualEndpoint");
    endpoint->SetString("session", id);
    // The engine may increment -port if another game owns the requested port.
    // Publish the actual socket, not hostport or the command-line preference.
    endpoint->SetInt("port", port);
    filesystem->CreateDirHierarchy("addons/sourcemod/data/offline_casual", "MOD");
    const char *temp = "addons/sourcemod/data/offline_casual/endpoint.tmp";
    const char *path = "addons/sourcemod/data/offline_casual/endpoint.cfg";
    if (endpoint->SaveToFile(filesystem, temp, "MOD") && filesystem->RenameFile(temp, path, "MOD"))
        Msg("[Offline Casual] Local server listening on 127.0.0.1:%d\n", port);
}
#endif
