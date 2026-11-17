#pragma once

#include <cstdint>

class TrophyManager {
public:
    TrophyManager();
    ~TrophyManager();

    bool Initialize();
    void Shutdown();
    bool IsInitialized() const;

    bool Unlock(uint32_t trophyId);
    bool UnlockAchievement(int achievementId);

private:
    bool initialized;
    bool moduleLoaded;
};

extern TrophyManager VitaTrophies;
