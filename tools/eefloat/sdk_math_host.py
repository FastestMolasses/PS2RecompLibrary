# Origin: <port>/tools/sdk_math_host.py @ 61ae64aa
# Status: reference (the adapter names and table layout are those of runtime/eefloat/sdk_reference/em_sdk_math_original.h, the SDK float library of one boot ELF; the technique is generic)
# Adapt: for another game, rebuild SDK_ADAPTERS and the two ctypes structures from your own SDK translation; the library is compiled through tools/oracle/oracle_project.py (native_root, include_dirs, the pinned boot ELF)
"""The SDK float math for oracle tests, answered by the translation of the SDK's own code
instead of the host libm.

Why (a lesson, port FINISH_LINE section 32): an oracle that answers sinf / cosf / atan2f / sqrtf
with the host libm on BOTH sides proves only the code around them, and the host values differ
from the original's in the last place on real cases. Oracles that can run the SDK's own
instructions should (the original runs as code on the interpreter; the native side binds the
translation); bounded oracles that cannot answer their hooks with `SdkMath.value(...)`, which a
separate test proves against the original instructions. Host libm stays acceptable for building
test INPUTS only, never for a value either side computes.

The six adapters (sinf, cosf, tanf, atanf, atan2f, sqrtf: `em_sdk_math_original_float_<address>`)
take a context holding the tables read from the user's ELF at run time (nothing disc-derived is
stored here) and the wrappers' error-path workers bound as the live game binds them. A test
asserts `fault == 0` after its calls: no value is ever substituted.

    sdk = SdkMath()                      # builds the two translation files into a shared library
    sdk.value('sine', bits_as_float)     # a direct call for an oracle hook
    workers.sine = sdk.sine()            # a float worker for a native workers struct
"""
import ctypes as C
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'oracle'))
import oracle_project as OP  # noqa: E402

# the two translation files, relative to [tool.oracle] native_root
SOURCES = ['runtime/eefloat/sdk_reference/em_sdk_math_original.c',
           'runtime/eefloat/sdk_reference/em_sdk_soft_float.c']

MATH1_FN = C.CFUNCTYPE(C.c_float, C.c_void_p, C.c_float)
MATH2_FN = C.CFUNCTYPE(C.c_float, C.c_void_p, C.c_float, C.c_float)
# name -> (address in the adapter's name, argument count). Extermination addresses.
SDK_ADAPTERS = {'sine': ('0011E2A8', 1), 'cosine': ('0011DE90', 1), 'tan': ('0011E398', 1),
                'atan': ('0011DBB8', 1), 'atan2': ('0011E620', 2), 'sqrt': ('0011E748', 1)}


class SdkMathTables(C.Structure):
    """EmSdkMathTables (em_sdk_math_original.h)."""
    _fields_ = [('d26C170', C.c_uint32), ('two_over_pi', C.c_int32 * 198), ('npio2_hw', C.c_uint32 * 32),
                ('init_jk', C.c_int32 * 4), ('pio2', C.c_uint32 * 11), ('tan_t', C.c_uint32 * 13),
                ('atan_hi', C.c_uint32 * 4), ('atan_lo', C.c_uint32 * 4), ('atan_t', C.c_uint32 * 11),
                ('d26C650', C.c_uint64)]


class SdkMathContext(C.Structure):
    """EmSdkMathContext: tables, world (D_0026C5D0), workers, fault."""
    _fields_ = [('tables', C.POINTER(SdkMathTables)), ('d26C5D0', C.POINTER(C.c_int32)),
                ('w_context', C.c_void_p), ('w_00128350', C.c_void_p), ('w_0011DB90', C.c_void_p),
                ('w_0011FD78', C.c_void_p), ('w_00127758', C.c_void_p), ('fault', C.c_uint32)]


class SoftFloatContext(C.Structure):
    """EmSdkSoftFloatContext: the wrappers' error-path workers' state."""
    _fields_ = [('d24295C', C.POINTER(C.c_uint32)), ('errno_address', C.c_uint32),
                ('errno_cell', C.POINTER(C.c_int32)), ('fault', C.c_uint32)]


SDK_TABLES, SDK_MODE = SdkMathTables(), C.c_int32(1)   # D_0026C5D0: 1 in the ELF image
SDK_D24295C = C.c_uint32(0)
_LIB = [None]


def load_sdk_tables(native, elf):
    """Bind `native`'s adapter types and read the tables from the ELF (both SDK translation
    files must be linked into it)."""
    for address, arity in SDK_ADAPTERS.values():
        f = getattr(native, 'em_sdk_math_original_float_' + address)
        f.argtypes = [C.c_void_p] + [C.c_float] * arity
        f.restype = C.c_float
    native.em_sdk_math_original_load_tables.argtypes = [C.c_char_p, C.c_size_t, C.POINTER(SdkMathTables)]
    assert native.em_sdk_math_original_load_tables(elf, len(elf), C.byref(SDK_TABLES)) == 0, 'SDK math tables'
    native.em_sdk_soft_float_load_d24295C.argtypes = [C.c_char_p, C.c_size_t, C.POINTER(C.c_uint32)]
    assert native.em_sdk_soft_float_load_d24295C(elf, len(elf), C.byref(SDK_D24295C)) == 0, 'D_0024295C'
    native.em_sdk_soft_float_bind.argtypes = [C.c_void_p, C.POINTER(SoftFloatContext)]


def library():
    """The standalone SDK math library (built through oracle_project.build_shared), with its
    tables loaded from the pinned ELF (oracle_project.read_elf refuses another build)."""
    if _LIB[0] is None:
        native = OP.build_shared('sdk_math_host', SOURCES)
        load_sdk_tables(native, OP.read_elf())
        _LIB[0] = native
    return _LIB[0]


class SdkMath:
    """One SDK context (its own errno cell and fault). worker(name) is a float worker for a
    native workers struct; value(name, *args) a direct call for an oracle hook. `calls` counts
    calls; `fault` keeps the first fault address (a test asserts it stays 0)."""

    def __init__(self, native=None):
        self.native = native if native is not None else library()
        self.ctx = SdkMathContext(C.pointer(SDK_TABLES), C.pointer(SDK_MODE))
        self.errno = C.c_int32(0)
        self.soft = SoftFloatContext(C.pointer(SDK_D24295C), SDK_D24295C.value, C.pointer(self.errno))
        assert self.native.em_sdk_soft_float_bind(C.addressof(self.ctx) + SdkMathContext.w_context.offset,
                                                  C.byref(self.soft)) == 0
        self.fault = self.calls = 0
        self.keep = []

    def checked(self, value):
        self.calls += 1
        fault = self.ctx.fault or self.soft.fault
        if fault and not self.fault:
            self.fault = fault
        return value

    def value(self, name, *args):
        address, _ = SDK_ADAPTERS[name]
        return self.checked(getattr(self.native, 'em_sdk_math_original_float_' + address)(C.byref(self.ctx), *args))

    def worker(self, name):
        address, arity = SDK_ADAPTERS[name]
        fn = getattr(self.native, 'em_sdk_math_original_float_' + address)
        kind = MATH2_FN if arity == 2 else MATH1_FN
        f = kind(lambda _, *args: self.checked(fn(C.byref(self.ctx), *args)))
        self.keep.append(f)
        return f

    def sine(self): return self.worker('sine')
    def cosine(self): return self.worker('cosine')
    def atan2(self): return self.worker('atan2')
