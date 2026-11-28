// TF2 Offline Casual SDK adapter. Distributed under SOURCE 1 SDK LICENSE.
// Compiled in tf_gc_client.cpp; public functions serve the original store UI.
#include "offline_economy.h"
#include "offline_local_items.h"
#include "store/store_panel.h"
#include "store/store_viewcart.h"
#include "vgui_controls/Label.h"
#include "offline_case_catalog.h"
#include "collection_crafting_panel.h"
#include "confirm_dialog.h"
#include "offline_inventory_bridge.h"
#include "offline_armory.h"
#include "offline_match_history.h"

static bool s_offlineOpeningCase = false;
static CUtlString s_offlineOpeningSound;
static CUtlVector<itemid_t> s_offlineCasesWithOpening;

CON_COMMAND(oc_local_inventory_status, "Inspect local inventory objects and backpack views without contacting Steam")
{
    KeyValuesAD report("OfflineLocalInventoryStatus");
    auto cache = GTFGCClientSystem()->GetGCClient()->FindSOCache(OfflineProfileOwner(), false);
    auto inventory = TFInventoryManager()->GetLocalInventory();
    report->SetInt("cache_initialized", cache && cache->BIsInitialized());
    report->SetInt("owner_matches", inventory && inventory->GetOwner() == OfflineProfileOwner());
    report->SetInt("inventory_ready", inventory && inventory->RetrievedInventoryFromSteam());
    report->SetInt("cache_subscribed", cache && cache->BIsSubscribed());
    int localObjects = 0, localViews = 0;
    auto type = cache ? cache->FindTypeCache(CEconItem::k_nTypeID) : NULL;
    if (type) for (uint32 i = 0; i < type->GetCount(); ++i)
        if (OfflineLocalItemID(static_cast<CEconItem *>(type->GetObject(i))->GetItemID())) ++localObjects;
    if (inventory) for (int i = 0; i < inventory->GetItemCount(); ++i)
    {
        auto item = inventory->GetItem(i);
        if (!OfflineLocalItemID(item->GetItemID())) continue;
        char key[32]; V_snprintf(key, sizeof(key), "%llu", item->GetItemID());
        report->FindKey("items", true)->SetInt(key, item->GetItemDefIndex()); ++localViews;
        report->FindKey("positions", true)->SetUint64(key, item->GetInventoryPosition());
        auto object = item->GetSOCData();
        report->FindKey("object_positions", true)->SetUint64(key, object ? object->GetInventoryToken() : 0);
    }
    report->SetInt("local_objects", localObjects); report->SetInt("local_views", localViews);
    report->SetInt("inventory_count", inventory ? inventory->GetItemCount() : 0);
    auto first = InventoryManager()->GetItemByBackpackPosition(1);
    report->SetInt("first_backpack_definition", first ? first->GetItemDefIndex() : -1);
    report->SaveToFile(filesystem, "offline_casual/inventory_status.cfg", "MOD");
    Msg("[Offline Casual] Inventory objects=%d local views=%d owner matches=%d\n", localObjects, localViews,
        inventory && inventory->GetOwner() == OfflineProfileOwner());
}

static void OfflineApplyProfileRating(GCSDK::CGCClientSharedObjectCache *cache, uint32 xp)
{
    if (!cache || !cache->BIsInitialized()) return;
    auto type = cache->FindTypeCache(CTFRatingData::k_nTypeID);
    const int ratings[] = {k_nMMRating_Casual_XP, k_nMMRating_Casual_XP_PlayerAcknowledged};
    for (int ratingType : ratings)
    {
        CTFRatingData *existing = NULL;
        if (type) for (uint32 i = 0; i < type->GetCount(); ++i)
        {
            auto candidate = static_cast<CTFRatingData *>(type->GetObject(i));
            if (candidate->Obj().rating_type() == ratingType) { existing = candidate; break; }
        }
        if (existing && existing->Obj().rating_primary() == xp) continue;
        CSOTFRatingData message;
        if (existing) message.CopyFrom(existing->Obj());
        message.set_account_id(OfflineProfileOwner().GetAccountID());
        message.set_rating_type(ratingType); message.set_rating_primary(xp);
        std::string bytes; message.SerializeToString(&bytes);
        if (existing) cache->BUpdateFromMsg(CTFRatingData::k_nTypeID, bytes.data(), bytes.size());
        else cache->BCreateFromMsg(CTFRatingData::k_nTypeID, bytes.data(), bytes.size());
        type = cache->FindTypeCache(CTFRatingData::k_nTypeID);
    }
}

bool OfflineStoreIsCase(const CEconItemView *item)
{
    if (!item) return false;
    if (s_offlineCasesWithOpening.Find(item->GetItemID()) != s_offlineCasesWithOpening.InvalidIndex())
        return true;
    KeyValuesAD details("case");
    return OfflineCaseDetails(item, details);
}

int OfflineStoreMissingKey(const CEconItemView *item)
{
    if (!item || !OfflineLocalItemID(item->GetItemID())) return 0;
    if (s_offlineCasesWithOpening.Find(item->GetItemID()) != s_offlineCasesWithOpening.InvalidIndex()) return 0;
    KeyValuesAD details("case");
    if (!OfflineCaseDetails(item, details) || !details->GetInt("requires_key")) return 0;
    auto keys = details->FindKey("keys");
    auto inventory = TFInventoryManager()->GetLocalInventory();
    int first = 0;
    if (!keys || !inventory) return 0;
    FOR_EACH_VALUE(keys, entry)
    {
        int definition = V_atoi(entry->GetName());
        if (!first || definition < first) first = definition;
        for (int i = 0; i < inventory->GetItemCount(); ++i)
        {
            auto candidate = inventory->GetItem(i);
            if (OfflineLocalItemID(candidate->GetItemID()) && candidate->GetItemDefIndex() == definition)
                return 0;
        }
    }
    return first;
}

static void OfflineBuyMissingKey(bool confirmed, void *context)
{
    if (confirmed) EconUI()->OpenStorePanel(static_cast<int>(reinterpret_cast<intptr_t>(context)), false);
}

static bool OfflineStoreBridge(char *bridge, int capacity)
{
    KeyValuesAD info("OfflineCasualBridge");
    if (!info->LoadFromFile(filesystem, "offline_casual/bridge.cfg", "MOD")) return false;
    V_strncpy(bridge, info->GetString("bridge"), capacity);
    return V_strlen(bridge) == 32;
}

static bool OfflineStoreRequest(KeyValues *request)
{
    if (OfflineStorePending().Length()) return false;
    char bridge[40], id[40];
    if (!OfflineStoreBridge(bridge, sizeof(bridge))) return false;
    V_snprintf(id, sizeof(id), "%08x%08x", RandomInt(1, 0x7fffffff), RandomInt(1, 0x7fffffff));
    request->SetString("bridge", bridge); request->SetString("id", id);
    if (!request->SaveToFile(filesystem, "offline_casual/store_request.tmp", "MOD") ||
        !filesystem->RenameFile("offline_casual/store_request.tmp", "offline_casual/store_request.cfg", "MOD")) return false;
    OfflineStorePending() = id;
    return true;
}

static void OfflineExportCatalog(const char *bridge)
{
    KeyValuesAD catalog("OfflineStoreCatalog");
    catalog->SetString("bridge", bridge);
    KeyValues *items = catalog->FindKey("items", true);
    auto &definitions = GetItemSchema()->GetItemDefinitionMap();
    FOR_EACH_MAP_FAST(definitions, i)
    {
        auto definition = static_cast<CTFItemDefinition *>(definitions[i]);
        if (!definition || definition->GetDefinitionIndex() == 0) continue;
        char key[16];
        V_snprintf(key, sizeof(key), "%u", definition->GetDefinitionIndex());
        KeyValuesAD caseEntry(key);
        CEconItemView prototype;
        prototype.Init(definition->GetDefinitionIndex(), 6, 1, 0);
        if (OfflineCaseDetails(&prototype, caseEntry))
        {
            items->AddSubKey(caseEntry->MakeCopy());
            continue;
        }
        const char *kind = NULL;
        if (OfflineKeyDefinition(definition))
            kind = "key";
        else if (definition->GetTauntData())
            kind = "taunt";
        else if (!definition->IsHidden() && !definition->IsBaseItem() && !definition->IsTool())
        {
            const int slot = definition->GetDefaultLoadoutSlot();
            if ((slot >= LOADOUT_POSITION_PRIMARY && slot <= LOADOUT_POSITION_MELEE) ||
                slot == LOADOUT_POSITION_BUILDING || slot == LOADOUT_POSITION_PDA2)
                kind = "weapon";
        }
        if (kind)
        {
            KeyValues *entry = items->FindKey(key, true);
            entry->SetString("name", definition->GetDefinitionName());
            entry->SetString("kind", kind);
        }
    }
    OfflineExportStartingArmory(catalog);
    catalog->SaveToFile(filesystem, "offline_casual/store_catalog.tmp", "MOD");
    filesystem->RenameFile("offline_casual/store_catalog.tmp", "offline_casual/store_catalog.cfg", "MOD");
}

void OfflineEconomyUpdate()
{
    static double next = 0;
    static bool exported = false;
    static bool imported = false;
    static uint64 importVersion = 0;
    static CUtlString revision;
    if (Plat_FloatTime() < next) return;
    next = Plat_FloatTime() + 0.25;
    // Steam API lifetime belongs to the engine. Initializing it here after a
    // no-Steam startup only repairs the DLL's context, leaving engine Steam
    // interfaces null (notably SetRichPresenceConnect on entering a map).
    // Periodic inventory refresh below still uses an existing valid context.
    char bridge[40];
    if (!OfflineStoreBridge(bridge, sizeof(bridge))) return;
    if (!exported && GetItemSchema()->GetItemDefinitionMap().Count())
    {
        OfflineExportCatalog(bridge); exported = true;
    }
    KeyValuesAD state("OfflineStoreState");
    if (!state->LoadFromFile(filesystem, "offline_casual/store_state.cfg", "MOD") ||
        V_strcmp(state->GetString("bridge"), bridge)) return;
    OfflineCoins() = state->GetInt("coins");
    auto cache = GTFGCClientSystem()->GetGCClient()->FindSOCache(OfflineProfileOwner(), false);
    OfflineApplyProfileRating(cache, static_cast<uint32>(state->GetUint64("casual_xp")));
    if (cache && cache->BIsInitialized() && (!imported || importVersion != cache->GetVersion()))
    {
        OfflineExportImportedContainers(cache, bridge);
        imported = true; importVersion = cache->GetVersion();
    }
    bool missing = false;
    auto localItems = state->FindKey("items");
    auto type = cache ? cache->FindTypeCache(CEconItem::k_nTypeID) : NULL;
    if (localItems)
    {
        FOR_EACH_TRUE_SUBKEY(localItems, entry)
        {
            CEconItem key; key.SetItemID(V_atoui64(entry->GetName()));
            if (!type || !type->FindSharedObject(key)) { missing = true; break; }
        }
    }
    auto hiddenImports = state->FindKey("hidden_imports");
    if (type && hiddenImports)
    {
        FOR_EACH_VALUE(hiddenImports, entry)
        {
            CEconItem key; key.SetItemID(V_atoui64(entry->GetName()));
            if (type->FindSharedObject(key)) { missing = true; break; }
        }
    }
    if (cache && cache->BIsInitialized() && (missing || revision != state->GetString("items_revision")))
    {
        s_offlineCasesWithOpening.RemoveAll();
        if (localItems)
        {
            FOR_EACH_TRUE_SUBKEY(localItems, entry)
            {
                if (entry->GetBool("opening_included"))
                    s_offlineCasesWithOpening.AddToTail(V_atoui64(entry->GetName()));
            }
        }
        OfflineApplyLocalItems(cache, OfflineProfileOwner());
        // Reapply saved selections after adding the local item objects.
        auto inventory = static_cast<CTFPlayerInventory *>(TFInventoryManager()->GetLocalInventory());
        if (inventory) inventory->LoadLocalLoadout();
        GTFGCClientSystem()->LocalInventoryChanged();
        auto backpack = EconUI()->GetBackpackPanel();
        if (backpack && backpack->IsVisible()) backpack->UpdateModelPanels();
        revision = state->GetString("items_revision");
    }
    OfflineSendEquipment(cache);
    if (OfflineStorePending().Length())
    {
        KeyValuesAD reply("OfflineStoreResponse");
        if (reply->LoadFromFile(filesystem, "offline_casual/store_response.cfg", "MOD") &&
            !V_strcmp(reply->GetString("bridge"), bridge) &&
            !V_strcmp(reply->GetString("id"), OfflineStorePending().Get()))
        {
            bool success = !V_strcmp(reply->GetString("state"), "complete");
            if (success && s_offlineOpeningCase)
            {
                auto rewards = reply->FindKey("items");
                auto reward = rewards ? rewards->GetFirstValue() : NULL;
                itemid_t id = reward ? V_atoui64(reward->GetName()) : INVALID_ITEM_ID;
                auto inventory = TFInventoryManager()->GetLocalInventory();
                // The receipt can arrive just after the state read above.
                if (id != INVALID_ITEM_ID && (!inventory || !inventory->GetInventoryItemByItemID(id))) return;
                CloseStoreStatusDialog();
                auto backpack = EconUI()->GetBackpackPanel();
                auto panel = backpack ? backpack->GetCollectionCraftPanel() : NULL;
                if (panel && id != INVALID_ITEM_ID)
                {
                    panel->ShowOfflineUnboxResult(id);
                    vgui::surface()->PlaySound(s_offlineOpeningSound.Get());
                }
                s_offlineOpeningCase = false;
                OfflineStorePending() = "";
                return;
            }
            auto store = EconUI()->GetStorePanel();
            if (success && store && !s_offlineOpeningCase)
            {
                store->GetCart()->EmptyCart();
                if (GetStoreViewCartPanel()) GetStoreViewCartPanel()->ShowPanel(false);
                store->PostTransactionCompleted();
            }
            OpenStoreStatusDialog(NULL, reply->GetString("message"), true, success);
            s_offlineOpeningCase = false;
            OfflineStorePending() = "";
        }
    }
    if (OfflineStoreOpening() && filesystem->FileExists("offline_casual/store_prices.cfg", "MOD"))
    {
        OfflineStoreOpening() = false;
        CStorePanel::RequestPricesheet();
        EconUI()->OpenStorePanel(0, false);
    }
}

bool OfflineStoreLoadPrices(CStorePanel *store)
{
    char bridge[40];
    KeyValuesAD prices("prices");
    if (!OfflineStoreBridge(bridge, sizeof(bridge)) ||
        !prices->LoadFromFile(filesystem, "offline_casual/store_prices.cfg", "MOD") ||
        V_strcmp(prices->GetString("offline_bridge"), bridge)) return false;
    store->SetCurrency(k_ECurrencyUSD);
    store->SetCountryCode("OC");
    if (!store->LoadPricesheet(&prices)) return false;
    store->ClearPopularItems();
    auto &featured = store->GetPriceSheet()->GetFeaturedItems();
    FOR_EACH_VEC(featured, i) store->AddPopularItem(featured[i]);
    CloseStoreStatusDialog();
    IGameEvent *event = gameeventmanager->CreateEvent("store_pricesheet_updated");
    if (event) gameeventmanager->FireEventClientSide(event);
    return true;
}

void OfflineStoreCheckout(CStorePanel *store)
{
    auto cache = GTFGCClientSystem()->GetGCClient()->FindSOCache(OfflineProfileOwner(), false);
    if (!cache || !cache->BIsInitialized())
    {
        OpenStoreStatusDialog(NULL, "Локальный инвентарь ещё загружается. Попробуйте снова через несколько секунд.", true, false); return;
    }
    if (!store || !store->GetCart()->GetNumEntries())
    {
        OpenStoreStatusDialog(NULL, "Корзина пуста.", true, false); return;
    }
    if (!InventoryManager()->GetLocalInventory()->CanPurchaseItems(store->GetCart()->GetTotalConcreteItems()))
    {
        OpenStoreStatusDialog(NULL, "Недостаточно места в рюкзаке.", true, false); return;
    }
    KeyValuesAD request("OfflineStoreRequest"); request->SetString("action", "checkout");
    KeyValues *cart = request->FindKey("cart", true);
    for (int i = 0; i < store->GetCart()->GetNumEntries(); ++i)
    {
        auto item = store->GetCart()->GetItem(i);
        char key[16]; V_snprintf(key, sizeof(key), "%u", item->pEntry->GetItemDefinitionIndex());
        cart->SetInt(key, item->iQuantity);
    }
    if (OfflineStoreRequest(request)) OpenStoreStatusDialog(NULL, "Оформление покупки…", false, false);
}

void OfflineStoreOpenCase(itemid_t id)
{
    if (!OfflineLocalItemID(id) || OfflineStorePending().Length()) return;
    auto inventory = TFInventoryManager()->GetLocalInventory();
    auto item = inventory ? inventory->GetInventoryItemByItemID(id) : NULL;
    if (!item) return;
    if (const int missingKey = OfflineStoreMissingKey(item))
    {
        auto dialog = vgui::SETUP_PANEL(new CTFGenericConfirmDialog("TF2 Offline Casual",
            L"Для этого контейнера нужен подходящий ключ. Открыть его страницу в магазине?",
            "Купить ключ", "#GameUI_Cancel", OfflineBuyMissingKey, NULL));
        dialog->SetContext(reinterpret_cast<void *>(static_cast<intptr_t>(missingKey)));
        dialog->Show();
        return;
    }
    s_offlineOpeningSound = item->GetItemDefIndex() == 5635 ? "/mvm/mvm_tank_deploy.wav" : "ui/item_open_crate_short.wav";
    static CSchemaAttributeDefHandle winter("is winter case");
    uint32 winterValue = 0;
    if (item->FindAttribute(winter, &winterValue) && winterValue) s_offlineOpeningSound = "ui/item_open_holiday_crate.wav";
    KeyValuesAD request("OfflineStoreRequest"); request->SetString("action", "open_case");
    char key[32]; V_snprintf(key, sizeof(key), "%llu", id); request->SetString("item", key);
    if (OfflineStoreRequest(request))
    {
        s_offlineOpeningCase = true;
        OpenStoreStatusDialog(NULL, "Открытие локального кейса…", false, false);
    }
}

void OfflineStoreTick(CStorePanel *store)
{
    auto wallet = dynamic_cast<vgui::Label *>(store->FindChildByName("OfflineCoins"));
    if (!wallet) wallet = new vgui::Label(store, "OfflineCoins", "");
    wchar_t text[96]; MakeMoneyString(text, ARRAYSIZE(text), OfflineCoins(), k_ECurrencyUSD);
    wallet->SetContentAlignment(vgui::Label::a_east);
    wallet->SetText(text); wallet->SetFgColor(Color(235, 226, 202, 255));
    wallet->SetFont(vgui::scheme()->GetIScheme(store->GetScheme())->GetFont("HudFontMediumSmallBold", true));
    wallet->SetBounds(store->GetWide() - vgui::scheme()->GetProportionalScaledValue(240),
        vgui::scheme()->GetProportionalScaledValue(27), vgui::scheme()->GetProportionalScaledValue(220),
        vgui::scheme()->GetProportionalScaledValue(25));
    wallet->SetZPos(100);
    const char *hidden[] = {"CommunityMarketButton", "ViewMarketButton", "SupportCommunityMapMakersCheckButton", "SupportCommunityMapMakersLabel"};
    for (const char *name : hidden) store->SetControlVisible(name, false, true);
}

CON_COMMAND(oc_local_items_status, "Inspect offline item definitions and backpack positions.")
{
    auto inventory = TFInventoryManager()->GetLocalInventory();
    if (!inventory) return;
    for (int index = 0; index < inventory->GetItemCount(); ++index)
    {
        auto item = inventory->GetItem(index);
        if (OfflineLocalItemID(item->GetItemID()))
            Msg("[Offline Casual] local definition=%d quality=%d backpack=%u\n", item->GetItemDefIndex(),
                item->GetItemQuality(), item->GetInventoryPosition());
    }
}
