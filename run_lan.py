import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/"backend"/"src"))
from unitrack.http_api import serve
serve(str(ROOT/"unitrack.db"),host="0.0.0.0",port=8766,static_dir=ROOT/"frontend")
