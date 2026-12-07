"""`python -m pfti ...` runs the same command as `pfti ...`.

Use this where a policy blocks the pfti.exe launcher (e.g. Windows Device Guard).
"""
import sys

from .cli import main

sys.exit(main())
