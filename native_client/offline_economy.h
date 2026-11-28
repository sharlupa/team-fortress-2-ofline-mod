// TF2 Offline Casual SDK adapter. Distributed under SOURCE 1 SDK LICENSE.
#ifndef OFFLINE_ECONOMY_H
#define OFFLINE_ECONOMY_H
class CStorePanel;
class CEconItemView;
bool OfflineStoreIsCase(const CEconItemView *item);
int OfflineStoreMissingKey(const CEconItemView *item);
void OfflineEconomyUpdate();
bool OfflineStoreLoadPrices(CStorePanel *store);
void OfflineStoreCheckout(CStorePanel *store);
void OfflineStoreTick(CStorePanel *store);
void OfflineStoreOpenCase(itemid_t id);
inline int &OfflineCoins() { static int coins = 0; return coins; }
inline bool &OfflineStoreOpening() { static bool opening = false; return opening; }
inline CUtlString &OfflineStorePending() { static CUtlString id; return id; }
#endif
