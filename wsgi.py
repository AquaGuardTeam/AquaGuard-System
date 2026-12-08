# WSGI hosts load the shared app object created in this module.
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / 'src'))

from aquaguard import create_app

app = create_app()