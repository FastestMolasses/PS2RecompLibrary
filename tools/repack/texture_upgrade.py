# Origin: interface stub written for this library. The original
#         <decomp>/tools/repack/texture_upgrade.py @ 61be81f3 was NOT copied: it carries a
#         re-authored machine-code replacement of one game function and that game's TEX0
#         values, which do not belong in a shared library.
# Status: reference (stub: validate_tree works, apply_boot_patches refuses)
# Adapt: implement one closed "profile" per screen of your game, following the steps below.
"""Logical texture upgrades that also need a code patch: the design, as a stub.

A texture's *logical* size and palette depth live in the TEX0 values its
consumers pass to the GS, not in the upload packet. Changing them therefore
needs every consumer. The first project did it for one closed set (its title
menu, ten textures) and no more. The method, in order:

1. Close the reference set. Prove from the code which function draws the
   textures of the profile, that it is the only consumer, and that the screen
   rectangle and the UV range do not depend on the constants you will change
   (there, the sprite helper derived the UV range from TEX0's TW/TH, so a
   larger texture kept its on-screen size).
2. Stay inside the original GS footprint. Re-lay the textures and palettes
   out inside the page range the module already owns; never assume free VRAM.
   Reserve whole GS pages per texture; reject a layout that does not fit and
   report required versus available bytes.
3. Check the hardware limits of the consumer, not only of the GS: there the
   sprite helper computed a far UV as size * 16, so 1024 overflowed the
   14-bit UV field and the profile refuses it.
4. If the compiler shared immediate fragments between the constants, they
   cannot be edited independently. Then: pin the original function by
   address, size and SHA-256 of the freshly built bytes; emit a hand-written
   equivalent that reads the TEX0 values from a small table, entirely inside
   the original function's byte span; refuse if it does not fit.
5. Prove equivalence before writing: interpret the original and the
   replacement for every selector and branch, and require identical call
   targets, arguments (except the intended TEX0 values), ordered memory
   writes, stack, return address and saved registers.
6. Record the edit as a strict semantic descriptor (profile name, sizes,
   palette counts, content hashes). No addresses, opcodes or byte patches are
   accepted from a descriptor or a mod pack; the build regenerates the patch.
7. Apply after the matching source build, to the freshly linked boot only,
   and prove it in the running original (read the loaded function and the
   sampler fields back; capture the screen).

``build_disc`` and ``modpack`` call the two functions below.
"""
from __future__ import annotations

from pathlib import Path

PROFILE = "none"
DESCRIPTOR = "texture-upgrades.json"


def validate_tree(tree: Path) -> dict:
    """Report whether the loose tree carries a texture-upgrade descriptor."""
    descriptor = Path(tree).resolve() / DESCRIPTOR
    if descriptor.is_symlink():
        raise ValueError("texture descriptor may not be a symlink")
    if not descriptor.exists():
        return dict(active=False, profile=PROFILE)
    raise ValueError("this library ships no texture-upgrade profile; implement one for your game "
                     "(see the module docstring) before building a tree that carries " + DESCRIPTOR)


def apply_boot_patches(fresh_canonical_boot: Path, tree: Path, outboot: Path) -> dict:
    """Would patch the freshly built boot for an active profile; not implemented here."""
    raise NotImplementedError("no texture-upgrade profile is implemented in this library")
