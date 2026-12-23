# /// script
# requires-python = ">=3.10"
# ///
"""Un PNG rendu garde la largeur naturelle du schéma : largeur_png.py IMAGE LARGEUR_MIN."""

import struct
import sys
from pathlib import Path

width = struct.unpack(">I", Path(sys.argv[1]).read_bytes()[16:20])[0]
if width < int(sys.argv[2]):
    sys.exit(f"{sys.argv[1]} : {width} px de large, {sys.argv[2]} au moins attendus")
