// TF2 Offline Casual SDK adapter. Distributed under SOURCE 1 SDK LICENSE.
#ifndef OFFLINE_SCOREBOARD_H
#define OFFLINE_SCOREBOARD_H

#include "offline_local_match_ui.h"
#include "filesystem.h"
#include "vgui/ISurface.h"
#include "vgui_avatarimage.h"
#include "vgui_controls/Controls.h"
#include "vgui_controls/Image.h"
#include "vgui_controls/ImageList.h"

inline uint32 OfflineScoreboardIdentity(const char *name)
{
    uint32 hash = 2166136261U;
    for (const char *p = name; p && *p; ++p)
        hash = (hash ^ static_cast<unsigned char>(*p)) * 16777619U;
    return hash ^ (hash >> 16);
}

inline int OfflineScoreboardPing(const char *name, float elapsed)
{
    const uint32 identity = OfflineScoreboardIdentity(name);
    const uint32 period = static_cast<uint32>(MAX(0.0f, elapsed) / 4.0f);
    const int base = identity % 10 < 8 ? 18 + (identity >> 7) % 77 : 70 + (identity >> 7) % 73;
    const int swing = static_cast<int>(((identity ^ (period * 2654435761U)) >> 9) % 11) - 5;
    return base + swing;
}

// The launcher installs one material atlas of 32px tiles, plus a default avatar.
constexpr int kOfflineAvatarTile = 32;
constexpr int kOfflineAvatarColumns = 16;
constexpr int kOfflineAvatarRows = 8;
constexpr int kOfflineAvatarCount = 116;

inline int OfflineScoreboardAvatarIndex(const char *name)
{
    const uint32 identity = OfflineScoreboardIdentity(name);
    return (identity >> 16) % 6 == 0 ? kOfflineAvatarCount : identity % kOfflineAvatarCount;
}

inline int OfflineScoreboardAvatarTexture()
{
    static int texture = -1;
    auto *surface = vgui::surface();
    if (texture == -1 || !surface->IsTextureIDValid(texture))
    {
        texture = surface->CreateNewTextureID();
        surface->DrawSetTextureFile(texture, "vgui/offline_casual/scoreboard_avatars", true, false);
    }
    return texture;
}

class COfflineScoreboardAvatar : public vgui::Image
{
    int m_variant = 0;
    int m_avatarWide = 0;
    int m_avatarTall = 0;
public:
    void Init(int variant, int size)
    {
        m_variant = variant;
        // Use the stock avatar's frame so the list applies the same clipping
        // and places the texture at the same point in the column.
        m_avatarWide = m_avatarTall = size;
        vgui::Image::SetSize(FRIEND_ICON_SIZE_X * size / DEFAULT_AVATAR_SIZE,
                             FRIEND_ICON_SIZE_Y * size / DEFAULT_AVATAR_SIZE);
    }

    void SetSize(int wide, int tall) override
    {
        vgui::Image::SetSize(wide, tall);
        m_avatarWide = DEFAULT_AVATAR_SIZE * wide / FRIEND_ICON_SIZE_X;
        m_avatarTall = DEFAULT_AVATAR_SIZE * tall / FRIEND_ICON_SIZE_Y;
    }

    void Paint() override
    {
        int x, y;
        GetPos(x, y);
        x += FRIEND_ICON_AVATAR_INDENT_X * m_avatarWide / DEFAULT_AVATAR_SIZE;
        y += FRIEND_ICON_AVATAR_INDENT_Y * m_avatarTall / DEFAULT_AVATAR_SIZE;
        const int column = m_variant % kOfflineAvatarColumns;
        const int row = m_variant / kOfflineAvatarColumns;
        constexpr float inset = 0.5f / kOfflineAvatarTile;
        auto *surface = vgui::surface();
        surface->DrawSetColor(255, 255, 255, 255);
        surface->DrawSetTexture(OfflineScoreboardAvatarTexture());
        surface->DrawTexturedSubRect(x, y, x + m_avatarWide, y + m_avatarTall,
                                    (column + inset) / kOfflineAvatarColumns,
                                    (row + inset) / kOfflineAvatarRows,
                                    (column + 1 - inset) / kOfflineAvatarColumns,
                                    (row + 1 - inset) / kOfflineAvatarRows);
    }
};

inline int OfflineScoreboardAvatars(vgui::ImageList *images, int size)
{
    if (!filesystem->FileExists("materials/vgui/offline_casual/scoreboard_avatars.vtf", "MOD"))
        return 0;

    static COfflineScoreboardAvatar avatars[kOfflineAvatarCount + 1];
    const int base = images->GetImageCount();
    for (int i = 0; i < ARRAYSIZE(avatars); ++i)
    {
        avatars[i].Init(i, size);
        images->AddImage(&avatars[i]);
    }
    return base;
}

#endif
