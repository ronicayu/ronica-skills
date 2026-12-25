"""Start run.py from its cached bytecode.

Python compiles a script that it is given by path on every start, and never caches the result. run.py is large, so that
costs more than everything else a short command does. A module that is imported is compiled once.
"""
import os
import runpy
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
runpy.run_module("run", run_name="__main__", alter_sys=True)
