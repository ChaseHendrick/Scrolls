# Connect your tool: Recto Slab

The page makes its synthetic crops itself and reads no scan; here are the benchmark the crops come from, the code to run the same tool on your own crops, and the page's API and MCP server.

Checked 2026-12-01. Generated from `connect.json` by `kit spaceconnect` in [ChaseHendrick/Scrolls](https://github.com/ChaseHendrick/Scrolls).

## The ScrollSim 3D ink benchmark manifest (crop ids, seeds, hashes)

`https://raw.githubusercontent.com/ChaseHendrick/Scrolls/main/docs/benchmarks/scrollsim-ink3d/manifest.json`

License: Apache 2.0 (synthetic data and code). python -m kit.simink3d make OUT --split train --count 3 makes the page's crops r0001 to r0003 on any computer (about 75 s each on one CPU core). Synthetic: no scan data.

### Python (tested 2026-10-24)

```python
import json, urllib.request

data = json.load(urllib.request.urlopen("https://raw.githubusercontent.com/ChaseHendrick/Scrolls/main/docs/benchmarks/scrollsim-ink3d/manifest.json"))
```

### curl (tested 2026-10-24)

```bash
curl -L -O https://raw.githubusercontent.com/ChaseHendrick/Scrolls/main/docs/benchmarks/scrollsim-ink3d/manifest.json
```

## The tool itself: kit/rectoslab.py

`https://raw.githubusercontent.com/ChaseHendrick/Scrolls/main/kit/rectoslab.py`

License: Apache 2.0. python -m kit.rectoslab crop --ct CT.npy --ink INK.npy --voxel-um 9 --out OUT lays your own ink volume flat; window reads open-data CT by URL only after kit.ink3dreserve says OK. Tiles are model output, not a reading.

### Python (tested 2026-10-24)

```python
import urllib.request

raw = urllib.request.urlopen("https://raw.githubusercontent.com/ChaseHendrick/Scrolls/main/kit/rectoslab.py").read()
```

### curl (tested 2026-10-24)

```bash
curl -L -O https://raw.githubusercontent.com/ChaseHendrick/Scrolls/main/kit/rectoslab.py
```

## Lay a synthetic crop flat, from code or an agent

`https://huggingface.co/spaces/SharpMeow/rectoslab`

License: Code Apache 2.0; synthetic data only. render_sheet returns the truth tile and the zcontrast baseline tile side by side, the CT row with the sheet marked, and the tile's record. The baseline is model output, not a reading.

### Python /list_crops (tested 2026-10-24)

```python
# pip install gradio_client
from gradio_client import Client

client = Client("SharpMeow/rectoslab")
result = client.predict(api_name="/list_crops")
```

### Python /render_sheet (tested 2026-10-24)

```python
# pip install gradio_client
from gradio_client import Client

client = Client("SharpMeow/rectoslab")
result = client.predict(crop="small", sheet=0, half=2.0, face=0.0, mirror=False, z=-1, api_name="/render_sheet")
```

### curl /list_crops (tested 2026-10-24)

```bash
URL=https://sharpmeow-rectoslab.hf.space
EVENT=$(curl -s -X POST $URL/gradio_api/call/list_crops -H 'Content-Type: application/json' \
  -d '{"data": []}' | python3 -c 'import json,sys; print(json.load(sys.stdin)["event_id"])')
curl -sN $URL/gradio_api/call/list_crops/$EVENT
```

### MCP (Claude, Cursor and other agents) (tested 2026-10-24)

```json
{
  "mcpServers": {
    "rectoslab": {
      "url": "https://sharpmeow-rectoslab.hf.space/gradio_api/mcp/sse"
    }
  }
}

Tool list: https://sharpmeow-rectoslab.hf.space/gradio_api/mcp/schema
```
