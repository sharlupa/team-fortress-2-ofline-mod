// TF2 Offline Casual SDK adapter. Distributed under SOURCE 1 SDK LICENSE.
#ifndef OFFLINE_LOCAL_MATCH_UI_H
#define OFFLINE_LOCAL_MATCH_UI_H

#include "inetchannelinfo.h"

inline bool OfflineLocalMatchUI()
{
    const auto *channel = engine->GetNetChannelInfo();
    const char *address = channel ? channel->GetAddress() : nullptr;
    return address && !V_strncmp(address, "127.0.0.1:", 10);
}

#endif
