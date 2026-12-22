import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
# app.core.config builds settings on import; give it a valid key for the tests that import it.
os.environ.setdefault("SECRET_KEY", "x" * 64)
