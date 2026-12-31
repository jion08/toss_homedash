"""Fetch official station coordinates and observations. Never store the API key."""
import json
import os
import time
from urllib.error import HTTPError, URLError
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.parse import urlencode, unquote
from urllib.request import urlopen, Request

KEY = unquote(os.environ.get("AIRKOREA_SERVICE_KEY", "").strip())
ROOT = "https://apis.data.go.kr/B552584/"
FILE = Path("airkorea.json")
KST = timezone(timedelta(hours=9))

def fail(message):
    raise SystemExit(message)

class FetchError(Exception):
    pass

def request_page(endpoint, page, params):
    label = endpoint.rsplit("/", 1)[-1]
    query = urlencode(dict(serviceKey=KEY, returnType="json", numOfRows=1000, pageNo=page, **params))
    for attempt in range(1, 4):
        retry = True
        try:
            req = Request(ROOT + endpoint + "?" + query, headers={"User-Agent": "TossHomeDashboard/1.0", "Accept": "application/json"})
            with urlopen(req, timeout=30) as response:
                payload = json.load(response)
            data = payload["response"]
            code = str(data["header"]["resultCode"])
            if code not in ("00", "0"):
                safe_code = code if code.isdigit() and len(code) <= 3 else "unknown"
                retry = safe_code not in ("20", "21", "22", "30", "31", "32", "33")
                raise FetchError("API result code " + safe_code)
            body = data["body"]
            items = body["items"]
            total = int(body["totalCount"])
            if not isinstance(items, list):
                raise FetchError("unexpected response format")
            return items, total
        except HTTPError as e:
            reason = "HTTP " + str(e.code)
            retry = e.code in (408, 425, 429) or e.code >= 500
        except (TimeoutError, URLError) as e:
            reason = "network timeout" if isinstance(e, TimeoutError) or isinstance(getattr(e,"reason",None), TimeoutError) else "network error"
        except FetchError as e:
            reason = str(e)
        except Exception as e:
            reason = "response error " + type(e).__name__
        print(f"{label}: attempt {attempt}/3 failed ({reason})", flush=True)
        if not retry or attempt == 3:
            raise FetchError(label + ": " + reason) from None
        time.sleep(3 * attempt)

def rows(endpoint, **params):
    out = []
    for page in range(1, 15):
        items, total = request_page(endpoint, page, params)
        out.extend(items)
        if len(out) >= total:
            return out
        if not items:
            break
    raise FetchError("Incomplete AirKorea response.")

def region(name):
    name = str(name or "").strip().split(" ")[0]
    return {"서울특별시":"서울","부산광역시":"부산","대구광역시":"대구","인천광역시":"인천","광주광역시":"광주","대전광역시":"대전","울산광역시":"울산","세종특별자치시":"세종","경기도":"경기","강원도":"강원","강원특별자치도":"강원","충청북도":"충북","충청남도":"충남","전라북도":"전북","전북특별자치도":"전북","전라남도":"전남","경상북도":"경북","경상남도":"경남","제주특별자치도":"제주","제주도":"제주"}.get(name,name)

def number(value):
    try:
        x = float(value)
        return x if 0 <= x < 10000 else None
    except (ValueError, TypeError):
        return None

def measurement_time(value):
    try:
        date, clock = str(value).strip().split()
        midnight = datetime.strptime(date, "%Y-%m-%d").replace(tzinfo=KST)
        if clock == "24:00":
            return midnight + timedelta(days=1)
        return datetime.strptime(date+" "+clock, "%Y-%m-%d %H:%M").replace(tzinfo=KST)
    except (ValueError, TypeError):
        return None

def build(stations, observations, now):
    by_key = {}
    by_name = {}
    for o in observations:
        name = str(o.get("stationName") or "").strip()
        if not name:
            continue
        by_key.setdefault((region(o.get("sidoName")),name), []).append(o)
        by_name.setdefault(name, []).append(o)
    name_counts = {}
    for s in stations:
        n = str(s.get("stationName") or "").strip()
        name_counts[n] = name_counts.get(n,0) + 1
    out = []
    for s in stations:
        n = str(s.get("stationName") or "").strip()
        addr = str(s.get("addr") or "")
        r = region(addr)
        lat, lon = number(s.get("dmX")), number(s.get("dmY"))
        if lat is None or lon is None or not (32 <= lat <= 40 and 123 <= lon <= 133):
            continue
        candidates = by_key.get((r,n), [])
        if not candidates and name_counts.get(n)==1 and len(by_name.get(n,[]))==1:
            candidates = by_name[n]
        for o in candidates:
            t = measurement_time(o.get("dataTime"))
            pm10, pm25 = number(o.get("pm10Value")), number(o.get("pm25Value"))
            if t is None or not (-600 <= (now-t).total_seconds() <= 10800) or pm10 is None or pm25 is None:
                continue
            out.append({"station":n,"region":r,"lat":lat,"lon":lon,"pm10":pm10,"pm2_5":pm25,"measuredAt":t.isoformat()})
            break
    return out

def read_previous():
    try:
        value = json.loads(FILE.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}

def catalog_for(previous, now):
    catalog = previous.get("stationCatalog") or []
    stamp = previous.get("catalogFetchedAt")
    try:
        age = (now - datetime.fromisoformat(stamp)).total_seconds()
        if catalog and 0 <= age < 7*86400:
            print("Using cached official station catalog:",len(catalog))
            return catalog, stamp
    except (ValueError, TypeError):
        pass
    try:
        fetched = rows("MsrstnInfoInqireSvc/getMsrstnList")
        catalog = [{k:s.get(k) for k in ("stationName","addr","dmX","dmY")} for s in fetched if s.get("stationName") and s.get("dmX") and s.get("dmY")]
        if not catalog:
            raise FetchError("No station coordinates")
        return catalog, now.isoformat()
    except FetchError as e:
        print("Station list refresh failed:",str(e),flush=True)
        if previous.get("stationCatalog"):
            return previous["stationCatalog"], stamp
        catalog = [{"stationName":s.get("station"),"addr":s.get("region"),"dmX":s.get("lat"),"dmY":s.get("lon")} for s in previous.get("stations",[])]
        if catalog:
            print("Using previously verified station coordinates:",len(catalog),flush=True)
            return catalog, None
        raise

def main():
    if not KEY:
        fail("Set repository Actions secret AIRKOREA_SERVICE_KEY before running.")
    previous = read_previous()
    try:
        observations = rows("ArpltnInforInqireSvc/getCtprvnRltmMesureDnsty", sidoName="전국", ver="1.3")
        now = datetime.now(timezone.utc)
        stations, stamp = catalog_for(previous, now)
    except FetchError as e:
        fail("AirKorea unavailable; preserving previous measurements. " + str(e))
    result = build(stations, observations, now)
    if not result:
        fail("No valid paired observations, keeping previously published file.")
    key = lambda s: (s["region"],s["station"],s["lat"],s["lon"])
    result.sort(key=key)
    if result == sorted(previous.get("stations",[]),key=key) and stations == previous.get("stationCatalog") and stamp == previous.get("catalogFetchedAt"):
        print("Measurements unchanged; no publication needed.")
        return
    FILE.write_text(json.dumps({"source":"한국환경공단 에어코리아","fetchedAt":now.isoformat(),"catalogFetchedAt":stamp,"stationCatalog":stations,"stations":result},ensure_ascii=False,separators=(",",":"))+"\n",encoding="utf-8")
    print("Published station count:",len(result))

if __name__ == "__main__":
    main()
