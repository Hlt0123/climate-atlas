# -*- coding: utf-8 -*-
# 海洋降水距平 → 2° 格点 int8(%),输出 paleocean_precip_spatial.bin(8 期)+ meta
# 数据源(全部 % 相对现代,单位无关):
#   TraCE 六期(hs1/ba/yds/eh/mh/lh)= TraCE-21K-II.ann.PRECT 各期 − 最新记录(~1990)/ 最新记录
#   lig = CESM2 lig127k Amon/pr(651-700 年平均)− piControl(700-800 年平均)/ piControl
#   mpwp = plioDA pr_annual(3.25 Ma − 0 Ma)/ 0 Ma
# 掩膜:PaleoClim 各期 precip.values == 129(海洋);除数过小(|现代| < 0.05 mm/day)→ 无数据
# 量化:scale 1(与陆地层 % 同刻度),clip ±126,-127 = 无数据
import json
import os
import numpy as np
import netCDF4 as nc

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
NLAT, NLON = 90, 180
SCALE = 1.0
NCBLOCK = NLAT * NLON
MM_DAY_THRESHOLD = 0.05

def load_raw(path):
    return json.loads(open(path, "rb").read().decode("utf-8"))

def save_raw(path, obj):
    open(path, "wb").write(json.dumps(obj, ensure_ascii=False).encode("utf-8"))

def to_2deg(field, lat, lon):
    """1°/2.8° 等规则网格 → 2° 最近邻分箱"""
    out = np.full((NLAT, NLON), np.nan)
    for gy in range(NLAT):
        latc = -90.0 + (gy + 0.5) * 2.0
        bi = int(np.argmin(np.abs(lat - latc)))
        for gx in range(NLON):
            lonc = -180.0 + (gx + 0.5) * 2.0
            dlon = np.abs(((lon - lonc + 180.0) % 360.0) - 180.0)
            bj = int(np.argmin(dlon))
            out[gy, gx] = field[bi, bj]
    return out

def to_mm_day(field, units):
    if units is None:
        return field
    u = units.lower()
    if "kg m-2 s-1" in u or "kg/m2/s" in u or "kg m**-2 s**-1" in u:
        return field * 86400.0
    if u.strip() in ("m/s", "m s-1", "m/s "):
        return field * 86400000.0  # m/s → mm/day(×86400 s/day × 1000 mm/m)
    return field

def quantize(anom2deg, ocean_mask):
    flat = anom2deg.reshape(-1)
    ok = ocean_mask.reshape(-1) & np.isfinite(flat)
    q = np.full(NCBLOCK, -127, dtype=np.int8)
    vals = np.round(flat[ok] / SCALE)
    q[ok] = np.clip(vals, -126, 126).astype(np.int8)
    return q, int(ok.sum())

def trace_precip():
    """TraCE PRECT:六期 % 距平(vs 最新记录 ~1990)"""
    d = nc.Dataset(os.path.join(ROOT, "data", "raw", "ocean", "trace_prec", "TraCE-21K-II.ann.PRECT.nc"))
    try:
        vname = "PRECT" if "PRECT" in d.variables else list(d.variables.keys())[0]
        pre = d.variables[vname]
        units = getattr(pre, "units", None)
        lat = np.asarray(d.variables["lat"][:], dtype="float64")
        lon = np.asarray(d.variables["lon"][:], dtype="float64")
        time = np.asarray(d.variables["time"][:])
        print("TraCE PRECT: 变量 %s · units %s · 网格 %s · 记录 %d" % (vname, units, pre.shape[1:], len(time)))
        recs = np.ma.masked_invalid(pre[:].astype("float64"))
        recs = to_mm_day(recs, units)
        ages = np.abs(time)
        i_base = int(np.argmin(ages))
        base = recs[i_base].filled(np.nan)
        keys = ["hs1", "ba", "yds", "eh", "mh", "lh"]
        targets = [17, 14, 12.9, 9, 6, 0.3]
        blocks = {}
        for k, tg in zip(keys, targets):
            i = int(np.argmin(np.abs(ages - tg)))
            f = recs[i].filled(np.nan)
            with np.errstate(divide="ignore", invalid="ignore"):
                pct = (f - base) / np.where(np.abs(base) < MM_DAY_THRESHOLD, np.nan, base) * 100.0
            blocks[k] = (pct, i, abs(time[i]))
            print("  %s: rec#%d(age %.2fka) 全球均值 %+.1f%%" % (k, i, abs(time[i]), np.nanmean(pct)))
        return blocks, lat, lon
    finally:
        d.close()

def lig_precip():
    """CESM2 lig127k vs piControl:% 距平(651-700 年均 vs 700-800 年均)"""
    lig_f = os.path.join(ROOT, "data", "raw", "ocean", "lig_pr", "pr_Amon_CESM2_lig127k_r1i1p1f1_gn_065101-070012.nc")
    pi_f = os.path.join(ROOT, "data", "raw", "ocean", "lig_pr", "pr_Amon_CESM2_piControl_r1i1p1f1_gn_070001-079912.nc")
    def mean(path):
        d = nc.Dataset(path)
        try:
            pr = d.variables["pr"]
            units = getattr(pr, "units", None)
            arr = np.ma.masked_invalid(pr[:].astype("float64"))
            arr = to_mm_day(arr, units)
            return arr.mean(axis=0).filled(np.nan), np.asarray(d.variables["lat"][:], dtype="float64"), np.asarray(d.variables["lon"][:], dtype="float64")
        finally:
            d.close()
    lig, lat, lon = mean(lig_f)
    pi, lat2, lon2 = mean(pi_f)
    assert lat.shape == lat2.shape, "网格不一致"
    with np.errstate(divide="ignore", invalid="ignore"):
        pct = (lig - pi) / np.where(np.abs(pi) < MM_DAY_THRESHOLD, np.nan, pi) * 100.0
    print("LIG 降水距平 (CESM2 651-700 vs piControl 700-800): 全球均值 %+.1f%%" % np.nanmean(pct))
    return pct, lat, lon

def plio_precip():
    """plioDA pr_annual:3.25 Ma − 0 Ma / 0 Ma"""
    d = nc.Dataset(os.path.join(ROOT, "data", "raw", "ocean", "plioDA_main.nc"))
    try:
        t = np.asarray(d.variables["time"][:])
        pr = np.ma.masked_invalid(d.variables["pr_annual"][:].astype("float64"))
        lat = np.asarray(d.variables["lat"][:], dtype="float64")
        lon = np.asarray(d.variables["lon"][:], dtype="float64")
    finally:
        d.close()
    i_mod = int(np.argmin(np.abs(t)))
    i_plio = int(np.argmin(np.abs(t - 3.25)))
    mod = pr[i_mod].filled(np.nan)
    plio = pr[i_plio].filled(np.nan)
    with np.errstate(divide="ignore", invalid="ignore"):
        pct = (plio - mod) / np.where(np.abs(mod) < MM_DAY_THRESHOLD, np.nan, mod) * 100.0
    print("Pliocene 降水距平 (plioDA 3.25Ma vs 0Ma): 全球均值 %+.1f%%" % np.nanmean(pct))
    return pct, lat, lon

def main():
    pc = load_raw(os.path.join(ROOT, "data", "processed", "paleoclim_snapshots.json"))
    import base64
    order = ["hs1", "ba", "yds", "eh", "mh", "lh", "lig", "mpwp"]

    blocks = {}
    lat = lon = None
    # TraCE 六期
    tb, tlat, tlon = trace_precip()
    for k in ["hs1", "ba", "yds", "eh", "mh", "lh"]:
        blocks[k] = to_2deg(tb[k][0], tlat, tlon)
        lat, lon = tlat, tlon
    # LIG
    lg, llat, llon = lig_precip()
    blocks["lig"] = to_2deg(lg, llat, llon)
    # Pliocene
    pl, plat, plon = plio_precip()
    blocks["mpwp"] = to_2deg(pl, plat, plon)

    out = np.full(NCBLOCK * len(order), -127, dtype=np.int8)
    stats = []
    for i, k in enumerate(order):
        land_bytes = base64.b64decode(pc["periods"][k]["precip"]["values"])
        ocean = np.frombuffer(bytes(land_bytes), dtype=np.uint8) == 129
        q, n = quantize(blocks[k], ocean.reshape(NLAT, NLON))
        out[i * NCBLOCK:(i + 1) * NCBLOCK] = q
        vals = np.array([v for v in q if v != -127], dtype="float64")
        mean = vals.mean() if len(vals) else 0
        stats.append("%s 有值 %d 均值 %+.0f%%" % (k, n, mean))
    print("; ".join(stats))

    open(os.path.join(ROOT, "data", "processed", "paleocean_precip_spatial.bin"), "wb").write(out.tobytes())
    meta = {
        "meta": {
            "nlat": NLAT, "nlon": NLON, "order": order,
            "scale": SCALE, "nodata": -127,
            "keys": {k: {"label": {"hs1": "TraCE-21K-II", "ba": "TraCE-21K-II", "yds": "TraCE-21K-II", "eh": "TraCE-21K-II", "mh": "TraCE-21K-II", "lh": "TraCE-21K-II", "lig": "PMIP4 CESM2", "mpwp": "plioDA"}[k]} for k in order},
            "source": "海洋降水距平(% 相对现代):TraCE-21K-II ann.PRECT 六期 vs 最新记录(~1990);CESM2 lig127k Amon/pr 651-700 年均 − piControl 700-800 年均;plioDA pr_annual 3.25Ma − 0Ma;掩膜 = PaleoClim precip nodata 补集;除数 <0.05mm/day → 无数据"
        }
    }
    save_raw(os.path.join(ROOT, "data", "processed", "paleocean_precip_meta.json"), meta)
    print("paleocean_precip_spatial.bin %d B(%d 期)%s" % (len(out.tobytes()), len(order), os.path.getsize(os.path.join(ROOT, "data", "processed", "paleocean_precip_spatial.bin"))))

if __name__ == "__main__":
    main()
