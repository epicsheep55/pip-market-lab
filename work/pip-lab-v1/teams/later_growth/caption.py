"""Correct a display plural without touching the original sealed graphic or study code."""
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from inputs import HERE, old, read, require, save

if __name__=="__main__":
    old.runtime()
    src = read(HERE/"Path.svg","c99283530b4768c9b544c3822415b1821ca5155d1bbef40efaa5feae1e08d6d9")
    require(src.count(b" 1 sales<")==1)
    print(save("Chart.svg",src.replace(b" 1 sales<",b" 1 sale<")))
