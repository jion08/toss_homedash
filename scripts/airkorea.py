"""Fetch official station coordinates and observations. Never store the API key."""
import json
import os
import sys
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

def rows(endpoint, **params):
    out = []
    for page in range(1, 15):
        query = urlencode(dict(serviceKey=KEY, returnType="json", numOfRows=1000, pageNo=page, **params))
        try:
            req = Request(ROOT + endpoint + "?" + query, headers={"User-Agent": "TossHomeDashboard/1.0"})
            with urlopen(req, timeout=35) as response:
                payload = json.load(response)
            data = payload["response"]
            if str(data["header"]["resultCode"]) not in ("00", "0"):
                fail("AirKorea refused request. Check the API subscription and key.")
            body = data["body"]
            items = body["items"]
            total = int(body["totalCount"])
        except Exception:
            fail("AirKorea request failed. Check the API subscription and key.")
        if not isinstance(items, list):
            fail("Unexpected AirKorea response.")
        out.extend(items)
        if len(out) >= total:
            return out
        if not items:
            break
    fail("Incomplete AirKorea response.")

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

def main():
    if not KEY:
        fail("Set repository Actions secret AIRKOREA_SERVICE_KEY before running.")
    stations = rows("MsrstnInfoInqireSvc/getMsrstnList")
    observations = rows("ArpltnInforInqireSvc/getCtprvnRltmMesureDnsty", sidoName="전국", ver="1.3")
    now = datetime.now(timezone.utc)
    result = build(stations, observations, now)
    if not result:
        fail("No valid paired observations, keeping previously published file.")
    FILE.write_text(json.dumps({"source":"한국환경공단 에어코리아","fetchedAt":now.isoformat(),"stations":result},ensure_ascii=False,separators=(",",":"))+"\n",encoding="utf-8")
    print("Published station count:",len(result))

if __name__ == "__main__":
    main()
