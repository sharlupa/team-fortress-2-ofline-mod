// TF2 Offline Casual SDK adapter. Distributed under SOURCE 1 SDK LICENSE.
#ifndef OFFLINE_MATCH_HISTORY_H
#define OFFLINE_MATCH_HISTORY_H
#include <time.h>
#include "ienginevgui.h"
#include "vgui/ISurface.h"
#include "vgui_controls/Frame.h"
#include "vgui_controls/RichText.h"
#include "vgui_controls/Button.h"

class COfflineHistoryFrame : public vgui::Frame
{
    DECLARE_CLASS_SIMPLE(COfflineHistoryFrame, vgui::Frame);
public:
    COfflineHistoryFrame() : BaseClass(NULL, "OfflineMatchHistory")
    {
        SetParent(enginevgui->GetPanel(PANEL_GAMEUIDLL));
        SetScheme(vgui::scheme()->LoadSchemeFromFile("Resource/ClientScheme.res", "ClientScheme"));
        SetTitle(L"Offline Casual — история матчей", true);
        SetDeleteSelfOnClose(true);
        SetSizeable(false);
        SetCloseButtonVisible(true);
        SetMinimizeButtonVisible(false);
        SetPaintBackgroundEnabled(true);
        SetBgColor(Color(39, 36, 32, 255));
        m_text = new vgui::RichText(this, "Matches");
        m_text->SetVerticalScrollbar(true);
        m_refresh = new vgui::Button(this, "Refresh", L"Обновить", this, "refresh");
        m_stats = new vgui::Button(this, "ClassStats", L"Статистика классов", this, "class_stats");
        m_close = new vgui::Button(this, "CloseHistory", L"Закрыть", this, "close");
    }

    virtual void PerformLayout() OVERRIDE
    {
        BaseClass::PerformLayout();
        int width, height; vgui::surface()->GetScreenSize(width, height);
        int w = MIN(width-32, 1000), h = MIN(height-40, 570);
        SetSize(w, h); SetPos((width-w)/2, (height-h)/2);
        m_text->SetBounds(20, 42, w-40, h-104);
        m_refresh->SetBounds(20, h-48, 130, 30);
        m_stats->SetBounds(170, h-48, 220, 30);
        m_close->SetBounds(w-150, h-48, 130, 30);
        auto font = vgui::scheme()->GetIScheme(GetScheme())->GetFont("HudFontSmall", true);
        m_text->SetFont(font); m_refresh->SetFont(font); m_stats->SetFont(font); m_close->SetFont(font);
        m_text->SetPaintBackgroundEnabled(true);
        m_text->SetBgColor(Color(28, 27, 24, 255));
        m_text->SetFgColor(Color(235, 226, 202, 255));
    }

    virtual void PaintBackground() OVERRIDE
    {
        vgui::surface()->DrawSetColor(Color(39, 36, 32, 255));
        vgui::surface()->DrawFilledRect(0, 0, GetWide(), GetTall());
        BaseClass::PaintBackground();
    }

    void Refresh()
    {
        m_text->SetText(L"");
        KeyValuesAD bridge("OfflineCasualBridge"), history("OfflineMatchHistory");
        if (!bridge->LoadFromFile(filesystem, "offline_casual/bridge.cfg", "MOD") ||
            filesystem->Size("offline_casual/match_history.cfg", "MOD") > 128*1024 ||
            !history->LoadFromFile(filesystem, "offline_casual/match_history.cfg", "MOD") ||
            !FStrEq(bridge->GetString("bridge"), history->GetString("bridge")))
        {
            m_text->InsertString(L"История пока недоступна. Запустите мод через launch.sh."); return;
        }
        char line[1024];
        V_snprintf(line, sizeof(line), "Локальный прогресс: %d XP   |   Баланс $%d.00\n\n",
            history->GetInt("xp"), history->GetInt("coins"));
        Append(line);
        if (auto drops = history->FindKey("drops"))
        {
            if (drops->GetInt("enabled"))
            {
                int remaining = drops->GetInt("next_in");
                V_snprintf(line, sizeof(line), "Локальные выпадения: %d   |   До следующего: %d:%02d%s\n\n",
                    drops->GetInt("claimed"), remaining/60, remaining%60,
                    drops->GetInt("daily_remaining") == 0 ? "   (дневной лимит)" : "");
                Append(line);
            }
        }
        auto matches = history->FindKey("matches");
        if (!matches || !matches->GetFirstTrueSubKey())
        {
            m_text->InsertString(L"Пока нет сыгранных локальных матчей. История появится после входа за класс.\n"); return;
        }
        FOR_EACH_TRUE_SUBKEY(matches, match)
        {
            time_t timestamp = static_cast<time_t>(match->GetInt("started"));
            char date[40] = {}; auto when = localtime(&timestamp);
            if (when) strftime(date, sizeof(date), "%d.%m.%Y %H:%M", when);
            const char *result = match->GetString("result");
            const char *label = FStrEq(result, "win") ? "Победа" : FStrEq(result, "loss") ? "Поражение" :
                FStrEq(result, "stalemate") ? "Ничья" : "Без завершённого раунда";
            int seconds = match->GetInt("seconds");
            V_snprintf(line, sizeof(line), "%s   %s   —   Последний раунд: %s   |   %d:%02d\n"
                "У/С/П: %d/%d/%d   |   Раунды: %d (побед: %d)   |   +%d XP, +$%d.00\n\n",
                date, match->GetString("map"), label, seconds/60, seconds%60,
                match->GetInt("kills"), match->GetInt("deaths"), match->GetInt("assists"),
                match->GetInt("rounds"), match->GetInt("wins"), match->GetInt("xp"), match->GetInt("coins"));
            Append(line);
        }
        m_text->GotoTextStart();
    }

    virtual void OnCommand(const char *command) OVERRIDE
    {
        if (FStrEq(command, "refresh")) Refresh();
        else if (FStrEq(command, "close")) Close();
        else if (FStrEq(command, "class_stats")) { Close(); engine->ClientCmd_Unrestricted("showstatsdlg\n"); }
        else BaseClass::OnCommand(command);
    }
private:
    void Append(const char *text)
    {
        wchar_t wide[2048]; V_UTF8ToUnicode(text, wide, sizeof(wide)); m_text->InsertString(wide);
    }
    vgui::RichText *m_text;
    vgui::Button *m_refresh, *m_stats, *m_close;
};

CON_COMMAND(oc_match_history, "Show local match history and earned rewards")
{
    static vgui::DHANDLE<COfflineHistoryFrame> frame;
    if (!frame.Get()) frame = new COfflineHistoryFrame();
    frame->Refresh(); frame->Activate();
}
#endif
