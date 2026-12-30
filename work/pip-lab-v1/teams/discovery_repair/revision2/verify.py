"""Keep a module identity for dataclasses in the nested PIP-83 AST replay."""
import hashlib
from pathlib import Path
import runpy
import sys

assert __debug__ and sys.flags.isolated and sys.flags.no_site and sys.version_info[:2] == (3,12)
assert sys.argv[1:] in ([], ['seal'])
here=Path(__file__).resolve().parent
assert hashlib.sha256((here/'Design.json').read_bytes()).hexdigest()=='1d3c177b7aaa5a40eab6665c8d942d52791564b5d12a360f3ab29ef8d31dcc84'
assert hashlib.sha256((here/'seal.py').read_bytes()).hexdigest()=='2309b6def9cf6fbd222c4feca4c7ff4771e51918273ade9a9c11521fbf1f4c9e'
# run_path unregisters each nested loader on return. The old frozen harness
# needs a registered name during construction of its isolated dataclasses.
assert '<run_path>' not in sys.modules
sys.modules['<run_path>']=sys.modules[__name__]
try:
    runpy.run_path(str(here/'seal.py'))['main']('seal' if sys.argv[1:] else 'verify')
finally:
    del sys.modules['<run_path>']
