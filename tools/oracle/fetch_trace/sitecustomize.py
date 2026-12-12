# Origin: <port>/tools/oracle_fetch_trace/sitecustomize.py @ 61ae64aa
# Status: needs-config (untested on a second game; assumes the interpreter classes of tools/oracle/ee_core.py: a loop `run(self, pc)` that binds `load` and `hooks`, or a `fetch(self, pc)` method)
# Adapt: put this folder on PYTHONPATH of the reference tests you want traced; set the two environment variables below.
"""Instruction-fetch tracer for the original-instruction reference tests.

Python imports `sitecustomize` at start-up when its folder is on PYTHONPATH, so a test run
needs no edit. With PS2_FETCH_TRACE=<out file> (EM_FETCH_TRACE is also read) and
PS2_FETCH_TARGETS=<file of hex addresses> (EM_FETCH_TARGETS), every class built afterwards that
defines an interpreter loop `run(self, pc)` (binding `load` and `hooks`) or a `fetch(self, pc)`
method records, once per process, each target address it fetches an instruction from: one line
"<address> <class>" appended to the out file. Without the trace variable nothing is changed.

What it answers: "which of these original functions did the whole reference suite actually
execute?" (a coverage census of the ORIGINAL code the tests run, not of the native code). It
observes only, and the tests' own comparisons decide pass or fail; a test that inspects the
fetch path itself (a fault-injection case) can fail under it, so take that test's pass from an
untraced run.
"""
import builtins, os
_out = os.environ.get('PS2_FETCH_TRACE') or os.environ.get('EM_FETCH_TRACE')
if _out:
    _targets = {int(x, 16) for x in open(os.environ.get('PS2_FETCH_TARGETS') or os.environ['EM_FETCH_TARGETS'],
                                         encoding='utf-8').read().split()}
    _seen = set()
    _orig_build = builtins.__build_class__

    def _wrap_run(run):
        def run_traced(self, pc, *a, **k):
            load = self.load
            if not getattr(load, '_traced', False):
                def rec(addr, *x, **y):
                    if addr in _targets and addr not in _seen:
                        _seen.add(addr)
                        with open(_out, 'a', encoding='utf-8') as fh:
                            fh.write('%08X %s\n' % (addr, type(self).__name__))
                    return load(addr, *x, **y)
                rec._traced = True
                self.load = rec
            return run(self, pc, *a, **k)
        run_traced._traced_run = True
        return run_traced

    def _wrap_fetch(fetch):
        def fetch_traced(self, pc, *a, **k):
            if pc in _targets and pc not in _seen:
                _seen.add(pc)
                with open(_out, 'a', encoding='utf-8') as fh:
                    fh.write('%08X %s\n' % (pc, type(self).__name__))
            return fetch(self, pc, *a, **k)
        fetch_traced._traced_run = True
        return fetch_traced

    def build(func, name, *bases, **kw):
        cls = _orig_build(func, name, *bases, **kw)
        fetch = cls.__dict__.get('fetch')
        if callable(fetch) and not getattr(fetch, '_traced_run', False):
            cls.fetch = _wrap_fetch(fetch)
        run = cls.__dict__.get('run')
        if callable(run) and not getattr(run, '_traced_run', False):
            co = getattr(run, '__code__', None)
            if co and 'load' in co.co_varnames and 'hooks' in co.co_varnames:
                cls.run = _wrap_run(run)
        return cls
    builtins.__build_class__ = build
