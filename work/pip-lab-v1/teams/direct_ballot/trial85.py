"""PIP-85. Use the copied candidate's two-asset condition with unchanged PIP-83 controls."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import lab
from lab import require
import recheck
import bindings


FOLDER = "pool_proof/v1/scratch"
MANIFEST = "d60490f9fd08bc00bc914dba502e5322be12548d2c2beba007198a2ed273be3f"
FEED = "b48711a7402af28a6ea72f29adbec537f0f580c56012921cdab1ca8b5c9c4446"


def verify(folder, manifest, feed):
    root = HERE.parents[1]/folder
    require(root.resolve()==root and root.is_relative_to(HERE.parents[1]), "lab copy required")
    inventory = root.parent/"Trial.json"
    require(bindings.pin(inventory)==manifest, "manifest changed")
    hashes = json.loads(inventory.read_bytes())
    prior = bindings.check_archive()["source"]
    require(all(hashes[p]==h for p,h in (prior|{"data/feeds.py":feed}).items()), "manifest mismatch")
    return len(hashes)


def install_import():
    # v1 adds a call to a helper already used in the original staged feeds module.
    # Supply that unmodified helper from the copied checks module, just as the import does.
    compile_part = lab.compile_part
    def compile_with_address(name, selected="", **env):
        if name=="data.feeds":
            env["mint_address"] = sys.modules["data.market_checks"].mint_address
        return compile_part(name, selected, **env)
    lab.compile_part = compile_with_address


async def run(study, folder=FOLDER, manifest=MANIFEST, feed=FEED):
    count = verify(folder, manifest, feed)
    install_import()
    result = await recheck.run(study, folder, feed)
    require(verify(folder,manifest,feed)==count, "manifest drift")
    result.update(trial85=bindings.pin(Path(__file__)), manifest=manifest, manifest_entries=count)
    return result


if __name__=="__main__":
    require(len(sys.argv)==2 and sys.argv[1] in ("ballot","vault"), "choose ballot or vault")
    print(json.dumps(asyncio.run(run(sys.argv[1])), indent=2, sort_keys=True))
