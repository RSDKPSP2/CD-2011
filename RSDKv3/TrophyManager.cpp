#include "RetroEngine.hpp"
#include "TrophyManager.hpp"
#include <psp2/common_dialog.h>
#include <psp2/kernel/processmgr.h>
#include <psp2/kernel/threadmgr.h>
#include <psp2/sysmodule.h>
#include <cstdarg>
#include <cstdio>
#include <cstring>

TrophyManager VitaTrophies;

extern "C" {
int sceNpTrophyInit(void *options);
int sceNpTrophyCreateContext(int *context, const void *commId, const void *commSignature, uint64_t options);
int sceNpTrophyCreateHandle(int *handle);
int sceNpTrophyDestroyHandle(int handle);
int sceNpTrophyDestroyContext(int context);
int sceNpTrophyUnlockTrophy(int context, int handle, int trophyId, int *platinumId);
int sceNpTrophySetupDialogInit(void *param);
SceCommonDialogStatus sceNpTrophySetupDialogGetStatus(void);
int sceNpTrophySetupDialogTerm(void);
}

typedef struct SceNpTrophySetupDialogParam {
    int sdkVersion;
    SceCommonDialogParam commonParam;
    int context;
    int options;
    uint8_t reserved[128];
} SceNpTrophySetupDialogParam;

#define TROPHY_MAX_ID 13

static int sContext = -1;
static bool sReady  = false;

static uint8_t sQueue[TROPHY_MAX_ID * 2];
static volatile unsigned sQueueRead  = 0;
static volatile unsigned sQueueWrite = 0;
static bool sSubmitted[TROPHY_MAX_ID];

static SceUID sSema   = -1;
static SceUID sThread = -1;
static volatile bool sQuit = false;

static void TrophyLog(const char *fmt, ...)
{
    char line[256];
    va_list args;
    va_start(args, fmt);
    vsnprintf(line, sizeof(line), fmt, args);
    va_end(args);

    FILE *f = fopen(BASE_PATH "trophy.log", "a");
    if (f) {
        fprintf(f, "[%8u ms] %s\n", (unsigned)(sceKernelGetProcessTimeLow() / 1000), line);
        fclose(f);
    }
}

static int TrophyWorker(SceSize, void *)
{
    for (;;) {
        if (sceKernelWaitSema(sSema, 1, NULL) < 0)
            continue;
        if (sQuit)
            break;

        unsigned id = sQueue[sQueueRead % (TROPHY_MAX_ID * 2)];
        sQueueRead++;

        int handle = -1;
        int plat   = -1;
        TrophyLog("worker: unlocking id=%u", id);
        int result = sceNpTrophyCreateHandle(&handle);
        if (result >= 0) {
            result = sceNpTrophyUnlockTrophy(sContext, handle, (int)id, &plat);
            sceNpTrophyDestroyHandle(handle);
        }
        TrophyLog("unlock id=%u result=0x%08X platinum=%d", id, (unsigned)result, plat);
        if (result < 0 && id < TROPHY_MAX_ID)
            sSubmitted[id] = false;
    }
    return 0;
}

TrophyManager::TrophyManager() : initialized(false), moduleLoaded(false) {}

TrophyManager::~TrophyManager() { Shutdown(); }

bool TrophyManager::Initialize()
{
    if (initialized)
        return true;

    int result = sceSysmoduleLoadModule(SCE_SYSMODULE_NP_TROPHY);
    TrophyLog("load np_trophy module = 0x%08X", (unsigned)result);
    if (result < 0)
        return false;
    moduleLoaded = true;

    result = sceNpTrophyInit(NULL);
    TrophyLog("sceNpTrophyInit = 0x%08X", (unsigned)result);
    if (result < 0) {
        Shutdown();
        return false;
    }

    static const char commId[12] = "NPUB00789";
    static const unsigned char signature[160] = { 0xb9, 0xdd, 0xe1, 0x3b, 0x01, 0x00 };

    result = sceNpTrophyCreateContext(&sContext, commId, signature, 0);
    TrophyLog("sceNpTrophyCreateContext = 0x%08X ctx=%d", (unsigned)result, sContext);
    if (result < 0) {
        sContext = -1;
        Shutdown();
        return false;
    }

    SceNpTrophySetupDialogParam param;
    memset(&param, 0, sizeof(param));
    _sceCommonDialogSetMagicNumber(&param.commonParam);
    param.sdkVersion = PSP2_SDK_VERSION;
    param.context    = sContext;

    result = sceNpTrophySetupDialogInit(&param);
    TrophyLog("sceNpTrophySetupDialogInit = 0x%08X", (unsigned)result);
    if (result < 0) {
        Shutdown();
        return false;
    }

    SceCommonDialogStatus status = sceNpTrophySetupDialogGetStatus();
    int lastStatus               = -1;
    unsigned frames              = 0;
    TrophyLog("setup dialog first status=%d", (int)status);
    while (status == SCE_COMMON_DIALOG_STATUS_RUNNING) {
        SDL_PumpEvents();
        SDL_RenderClear(Engine.renderer);
        SDL_RenderPresent(Engine.renderer);
        status = sceNpTrophySetupDialogGetStatus();
        if ((int)status != lastStatus) {
            TrophyLog("setup dialog status changed to %d (frame %u)", (int)status, frames);
            lastStatus = (int)status;
        }
        if (++frames > 3600) {
            TrophyLog("setup dialog timed out");
            break;
        }
    }

    result = sceNpTrophySetupDialogTerm();
    TrophyLog("setup dialog status=%d term=0x%08X frames=%u", (int)status, (unsigned)result, frames);
    if (result < 0 || status != SCE_COMMON_DIALOG_STATUS_FINISHED) {
        Shutdown();
        return false;
    }

    sSema = sceKernelCreateSema("sonic trophy sema", 0, 0, TROPHY_MAX_ID * 2, NULL);
    if (sSema < 0) {
        TrophyLog("CreateSema failed 0x%08X", (unsigned)sSema);
        Shutdown();
        return false;
    }
    sQuit   = false;
    sThread = sceKernelCreateThread("sonic trophy worker", TrophyWorker, 0x10000100, 0x40000, 0, 0, NULL);
    if (sThread < 0 || sceKernelStartThread(sThread, 0, NULL) < 0) {
        TrophyLog("worker thread failed 0x%08X", (unsigned)sThread);
        Shutdown();
        return false;
    }

    initialized = true;
    sReady      = true;
    TrophyLog("trophy service ready");
    return true;
}

bool TrophyManager::Unlock(uint32_t trophyId)
{
    if (!initialized || trophyId == 0 || trophyId >= TROPHY_MAX_ID) {
        TrophyLog("Unlock(%u) ignored: initialized=%d", (unsigned)trophyId, (int)initialized);
        return false;
    }
    if (sSubmitted[trophyId]) {
        TrophyLog("Unlock(%u) skipped: already submitted this session", (unsigned)trophyId);
        return true;
    }
    sSubmitted[trophyId] = true;
    TrophyLog("Unlock(%u) queued", (unsigned)trophyId);

    sQueue[sQueueWrite % (TROPHY_MAX_ID * 2)] = (uint8_t)trophyId;
    sQueueWrite++;
    return sceKernelSignalSema(sSema, 1) >= 0;
}

bool TrophyManager::UnlockAchievement(int achievementId)
{
    if (achievementId < 0 || achievementId >= 12)
        return false;
    return Unlock((uint32_t)achievementId + 1);
}

bool TrophyManager::IsInitialized() const { return initialized; }

void TrophyManager::Shutdown()
{
    if (sThread >= 0) {
        sQuit = true;
        sceKernelSignalSema(sSema, 1);
        SceUInt32 timeout = 3 * 1000 * 1000;
        sceKernelWaitThreadEnd(sThread, NULL, &timeout);
        sceKernelDeleteThread(sThread);
        sThread = -1;
    }
    if (sSema >= 0) {
        sceKernelDeleteSema(sSema);
        sSema = -1;
    }
    if (sContext >= 0) {
        sceNpTrophyDestroyContext(sContext);
        sContext = -1;
    }
    initialized = false;
    sReady      = false;
    if (moduleLoaded) {
        sceSysmoduleUnloadModule(SCE_SYSMODULE_NP_TROPHY);
        moduleLoaded = false;
    }
}
