"""農水省「農業集落境界データ」(都道府県別zip) を、アプリ用の軽量GeoJSONに変換する。

使い方(リポジトリのルートで実行):
  pip install geopandas pyogrio
  python tools/prepare_data.py            # raw/ 内のzip・フォルダをすべて変換
  python tools/prepare_data.py raw/13_東京都.zip raw/21_岐阜県.zip   # 個別指定も可

出力: data/<都道府県コード2桁>.geojson と data/manifest.json
  各集落の属性は n=集落名(RCOM_NAME) k=読み(RCOM_KANA) p=都道府県 m=市区町村 c=KEY
"""
import json, sys, zipfile
from pathlib import Path
import geopandas as gpd

ROOT = Path(__file__).resolve().parent.parent
RAW, OUT = ROOT / "raw", ROOT / "data"
TOL = 0.00005  # 簡略化の許容誤差(度)。約5m。小さくすると精密だがファイルが重くなる


def find_shp(p: Path):
    """zip / フォルダ / .shp から rcom.shp の読み込みパスを返す"""
    if p.suffix.lower() == ".shp":
        return [str(p)]
    if p.suffix.lower() == ".zip":
        with zipfile.ZipFile(p) as z:
            inner = [n for n in z.namelist() if n.lower().endswith("rcom.shp")]
        return [f"zip://{p.as_posix()}!{n}" for n in inner]
    if p.is_dir():
        return [str(s) for s in p.rglob("*.shp") if s.name.lower() == "rcom.shp"]
    return []


def convert(src):
    try:
        g = gpd.read_file(src, encoding="cp932")
    except UnicodeDecodeError:
        g = gpd.read_file(src, encoding="utf-8")
    g = g[g["HININTEI"] != 1]  # 非認定地域(名称なし)は除外 → アプリでは「範囲外」扱い
    g = g[g["RCOM_NAME"].notna()]
    out = gpd.GeoDataFrame(
        {
            "n": g["RCOM_NAME"].astype(str),
            "k": g["RCOM_KANA"].fillna("").astype(str),
            "p": g["PREF_NAME"].astype(str),
            "m": g["CITY_NAME"].fillna("").astype(str),
            "c": g["KEY"].astype(str),
        },
        geometry=g.geometry,
        crs=g.crs,
    ).to_crs(4326)  # 元データはJGD2000(EPSG:4612)。WGS84との差は実用上ゼロ
    out["geometry"] = out.geometry.make_valid().simplify(TOL, preserve_topology=True)
    return out[~out.geometry.is_empty]


def main(args):
    targets = [Path(a) for a in args] or sorted(RAW.iterdir())
    OUT.mkdir(exist_ok=True)
    for t in targets:
        for shp in find_shp(t):
            o = convert(shp)
            if o.empty:
                continue
            code = o["c"].iloc[0][:2]
            path = OUT / f"{code}.geojson"
            o.to_file(path, driver="GeoJSON", COORDINATE_PRECISION=5)
            print(f"{o['p'].iloc[0]}: {len(o)}件 → {path.name} ({path.stat().st_size/1e6:.1f}MB)")
    # manifest: data/ 内の全ファイルから再生成
    items = []
    for f in sorted(OUT.glob("??.geojson")):
        d = json.loads(f.read_text(encoding="utf-8"))
        name = d["features"][0]["properties"]["p"] if d["features"] else f.stem
        items.append({"code": f.stem, "name": name, "file": f.name, "size": f.stat().st_size})
    (OUT / "manifest.json").write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    print("manifest.json:", len(items), "都道府県")


if __name__ == "__main__":
    main(sys.argv[1:])
