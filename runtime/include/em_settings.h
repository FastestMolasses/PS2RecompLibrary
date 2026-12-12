/*
 * Origin: extermination-port/src/em_settings.h @ 61ae64aa
 * Status: needs-config
 * Adapt:  Replace the two switches with your own list. Keep the shape: ONE struct holds every switch, a
 *         const `_original` instance holds every Original value, the choice is made once at launch
 *         (launcher or environment) before the engine boots, and game code only reads it.
 * (PS2RecompLibrary copy: not compiled or tested here. #include paths are the port's
 *  ("game/...", "em_*.h"); map them to runtime/core/<service>/ and runtime/include/.
 *  See knowledge/recomp/architecture.md.)
 */
/* em_settings.h — the port's switches (docs/PORT_PROFILES.md "Profile switch
 * plumbing"; the registry of every option is docs/LAUNCHER_OPTIONS.md).
 *
 * One struct holds every switch. em_settings_original is the Original
 * profile: every switch at its Original value. The switches are chosen once
 * at launch, before the engine boots; the launcher will set them later, and
 * until then (and for the tests) em_settings_from_env reads them from the
 * environment. Game code reads them through em_settings() and never changes
 * them while a game runs.
 *
 * Built so far:
 *   ps2_disc_drive_timing  LAUNCHER_OPTIONS.md "PS2 disc-drive timing".
 *                          Original value 0: the disc answers at host speed
 *                          (the code is the oracle; PS2 hardware timing is
 *                          not reproduced). 1: the IOP stream backend's
 *                          drive model measured from the PCSX2 recordings
 *                          (docs/IOP_STREAM.md "Drive model"), so voiced
 *                          lines start and end on the PS2's frames; and the
 *                          screen-module loader's recorded drive time
 *                          (docs/MODULE_LOADER.md 1.7: module 0x21's two
 *                          reads), so the BATTERY page's load takes the
 *                          PS2's 24 frames instead of its 10 host-speed
 *                          dispatches.
 *                          Environment: EM_PS2_DISC_DRIVE_TIMING=0|1.
 *   gpu_renderer           LAUNCHER_OPTIONS.md "Resolution". Original value
 *                          0: the world frame is the 512x224 GS field the
 *                          CPU GS model draws (src/gs/em_gs_world.h,
 *                          GS_EXACT.md section 9), presented by the platform
 *                          layer. 1: the GPU renderer at the host resolution
 *                          (the Metal path the Enhanced profile builds on).
 *                          Environment: EM_GPU_RENDERER=0|1.
 *   sound_dry_mix          Original value 0: the sound producers' per-core
 *                          sums go through the SPU2 core stage (the reverb,
 *                          the effect return, the masters, core 0 into core 1,
 *                          the movie's sound data input). 1: the port's
 *                          earlier dry mix (every producer's voices summed, no
 *                          stage): a comparison switch.
 *                          Environment: EM_SOUND_DRY_MIX=0|1.
 */
#ifndef EM_SETTINGS_H
#define EM_SETTINGS_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct EmSettings {
    uint8_t ps2_disc_drive_timing;
    uint8_t gpu_renderer;
    uint8_t sound_dry_mix;
} EmSettings;

/* The Original profile: every switch at its Original value. */
extern const EmSettings em_settings_original;

/* The switches in force (the Original profile until something sets them). */
const EmSettings *em_settings(void);
void em_settings_set(const EmSettings *s);

/* Launch-time selection from the environment (the launcher's stand-in):
 * starts from the Original profile and applies every EM_* switch variable
 * that is set. 0, or -1 with a message on stderr for a malformed value
 * (the settings are then left unchanged). */
int em_settings_from_env(void);

#ifdef __cplusplus
}
#endif

#endif /* EM_SETTINGS_H */
