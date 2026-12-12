/*
 * Origin: extermination-port/src/em_gamepad.h @ 61ae64aa
 * Status: generic
 * Adapt:  The API is game-free (poll, present, rumble request/readback in frames). The comments
 *         use Extermination's rumble worker and gait rings as the example of why a pad backend
 *         matters.
 * (PS2RecompLibrary copy: not compiled or tested here; include paths assume
 *  -I<runtime>/include -I<runtime>. See runtime/README_GRAPHICS.md.)
 */
/* em_gamepad.h — optional real-gamepad source and force-feedback sink.
 *
 * The keyboard map in em_input.c remains the always-available source. This is
 * an OVERLAY: when a pad is attached its state replaces the keyboard's for
 * that frame, and when it is unplugged the keyboard takes over again with no
 * state carried across. To the game an unplugged controller is a DualShock 2
 * pulled out (the frame service's libpad answers, em_frame.c) until a controller
 * attaches again or a mapped key is pressed, which plugs a fresh one in.
 *
 * Why it matters beyond convenience — these engine behaviours need a pad
 * (the middle one is an old claim that nothing establishes):
 *   * force feedback (func_001B1E20, byte-matched: a 4-byte-stride effect
 *     table into {big motor, small motor, default duration}, negative
 *     duration = stop),
 *   * pressure-sensitive buttons: UNVERIFIED. No backend reads pressure, and
 *     the captured pad mode is 0x73, which has no pressure bytes (em_input.h),
 *   * the analog gait rings (raw 48 / 88 / 122 of 127 — em_input.h "GAIT HOLD
 *     TIERS"), which a keyboard can only approximate with three fixed steps.
 *
 * Backends live under src/platform/<os>/ and use that platform's own system
 * framework (macOS: GameController.framework). No third-party libraries.
 */
#ifndef EM_GAMEPAD_H
#define EM_GAMEPAD_H

#ifdef __cplusplus
extern "C" {
#endif

/* Sample the pad and push its state into em_input. Call once per frame,
 * BEFORE the frame reads em_input_pad(). A no-op on platforms without a
 * backend, and safe with no pad attached. */
void em_gamepad_poll(void);

/* Non-zero while a pad is attached and driving input. */
int  em_gamepad_present(void);

/* Force feedback. `big`/`small` are the two motor levels in 0..1 (the engine's
 * table stores them as bytes); `frames` is the duration in FRAMES, matching
 * func_001B1E20's units — it passes either the caller's short or the effect
 * table's default duration byte. frames = 0 stops immediately. frames < 0
 * holds the levels until the next call: the libpad actuator write 00111018
 * (em_pad_actuator), whose duration is the game's own countdown 001B5B70.
 *
 * Safe to call with no pad attached; the request is recorded either way so
 * callers never have to branch on presence.
 *
 * UNVERIFIED (2026-12-05): the names `big` / `small` may be swapped.
 * em_pad_actuator passes the actuator write's on/off byte as `big` and its
 * 0..255 level byte as `small`; on a DualShock 2 with the usual actuator
 * alignment the on/off motor is the small one and the level drives the large
 * one. The game's alignment call was not read, so nothing is renamed. */
void em_gamepad_rumble(float big, float small, int frames);

/* Read back the current rumble request — what the game last asked for, not
 * what any device is doing. Lets the rumble call sites be finished and tested
 * before a haptics mapping is chosen. Any pointer may be NULL. */
void em_gamepad_rumble_state(float *big, float *small, int *frames);

/* The rumble records D_0024D6F0 that 001B1E20 indexes belong to
 * em_pad_actuator (read from the user's ELF into assets/pad_rumble.emrg);
 * every game-side rumble (001B1E20, 001B61C0) runs there, and the platform
 * receives only the libpad actuator write through em_gamepad_rumble above.
 * (The header's former copy of the table and its dispatch, which only the
 * opening's camera stand-in called, was removed with that stand-in.) */

#ifdef __cplusplus
}
#endif
#endif /* EM_GAMEPAD_H */
