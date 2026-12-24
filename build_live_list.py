# -*- coding: utf-8 -*-
"""自动汇总上游直播源、分类归一并输出 live.txt / live.m3u。

GitHub Actions 每天定时运行：上游清单（vbskycn / Qingyxiong / iptv-org）自身已做测活，
本脚本只做在线拉取、分类、归一、去重、限额，避免海外 runner 误杀国内专属线路。
本机可加 --probe 参数做全量并发测活。
"""
import concurrent.futures
import json
import os
import re
import sys
import time
import urllib.request
from datetime import datetime, timezone, timedelta

OUT_DIR = os.path.dirname(os.path.abspath(__file__))
DO_PROBE = "--probe" in sys.argv

UPSTREAM_TXT = [
    "https://live.zbds.top/tv/iptv4.txt",
    "https://gh-proxy.com/raw.githubusercontent.com/vbskycn/iptv/refs/heads/master/tv/iptv4.txt",
    "https://cdn.jsdelivr.net/gh/vbskycn/iptv@master/tv/iptv4.txt",
]
UPSTREAM_M3U = [
    ("https://cdn.jsdelivr.net/gh/Qingyxiong/live-sources@main/live.m3u", "qingyxiong"),
    ("https://raw.githubusercontent.com/Qingyxiong/live-sources/main/live.m3u", "qingyxiong"),
    ("https://gh-proxy.com/https://raw.githubusercontent.com/zilong7728/Collect-IPTV/main/best_sorted.m3u", "cn"),
    ("https://gh-proxy.com/https://raw.githubusercontent.com/best-fan/iptv-sources/main/cn_all.m3u8", "cn"),
    ("https://iptv-org.github.io/iptv/countries/cn.m3u", "cn"),
    ("https://iptv-org.github.io/iptv/countries/tw.m3u", "中国台湾"),
    ("https://iptv-org.github.io/iptv/countries/hk.m3u", "中国香港"),
    ("https://iptv-org.github.io/iptv/countries/mo.m3u", "中国澳门"),
    ("https://iptv-org.github.io/iptv/countries/jp.m3u", "日本"),
    ("https://iptv-org.github.io/iptv/countries/kr.m3u", "韩国"),
    ("https://iptv-org.github.io/iptv/countries/us.m3u", "欧美"),
    ("https://iptv-org.github.io/iptv/countries/de.m3u", "欧美"),
    ("https://iptv-org.github.io/iptv/countries/fr.m3u", "欧美"),
]

# 公共仓库严禁出现成人频道，上游混入时直接丢弃
ADULT_BLOCK = re.compile(r"成人|18\+|色情|情色|无码|有码|裸|AV\s*\d|XXX|Porn|Hentai", re.I)

INTL_WHITELIST = re.compile(
    r"CNN|BBC|ESPN|HBO|Discovery|National Geographic|Fox News|Sky News|\bDW\b|France 24|"
    r"Al Jazeera|CNBC|Bloomberg|MTV|Cartoon Network|Animal Planet|History|Hallmark|"
    r"Euronews|ZDF|ARD|TF1|Canal\+|NHK|KBS|MBC|SBS|World News", re.I)

CCTV_MAP = {
    "1": "CCTV-1 综合", "2": "CCTV-2 财经", "3": "CCTV-3 综艺", "4": "CCTV-4 中文国际",
    "5": "CCTV-5 体育", "6": "CCTV-6 电影", "7": "CCTV-7 国防军事", "8": "CCTV-8 电视剧",
    "9": "CCTV-9 纪录", "10": "CCTV-10 科教", "11": "CCTV-11 戏曲", "12": "CCTV-12 社会与法",
    "13": "CCTV-13 新闻", "14": "CCTV-14 少儿", "15": "CCTV-15 音乐", "16": "CCTV-16 奥林匹克",
    "17": "CCTV-17 农业农村",
}

ORDER = ["4K 超高清", "央视高清", "央视数字", "卫视高清", "电影", "体育", "新闻财经", "少儿动漫",
         "纪录科教", "音乐综艺", "地方台", "中国台湾", "中国香港", "中国澳门",
         "日本", "国外-韩国", "国外-欧美", "其他"]


def quality_score(it):
    """按名称/URL 中的画质标注打分：4K/8K=3，1080P/HD=2，720P=1，低清=-1。"""
    t = it["name"] + " " + it["url"]
    if re.search(r"(?<!\d)(?:8K|4K|UHD|2160p|超高清)(?!\d)", t, re.I):
        return 3
    if re.search(r"1080p?|1920x1080|高清|\bHD\b", t, re.I):
        return 2
    if re.search(r"720p?|1280x720", t, re.I):
        return 1
    if re.search(r"360p?|480p?|576p?|\bSD\b|标清", t, re.I):
        return -1
    return 0

LIMIT = {"地方台": 200, "新闻财经": 80, "其他": 80, "国外-欧美": 80,
         "中国台湾": 60, "中国香港": 60, "国外-韩国": 60, "音乐综艺": 60,
         "电影": 60, "体育": 60}

# 每频道多留备选线路，并限制同一域名占比，避免单源故障导致整频道不可用
MAX_LINES_PER_CHANNEL = 8
MAX_LINES_PER_HOST = 2


def host_of(url):
    m = re.match(r"https?://([^/:]+)", url, re.I)
    return m.group(1).lower() if m else ""


def fetch(url, timeout=25):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read().decode("utf-8", errors="ignore")
    except Exception as e:
        print("fetch failed:", url, str(e)[:60], flush=True)
        return ""


items = []

# 1. 上游 TXT（合并所有成功源，后续按 URL 去重）
txt_lines = []
for u in UPSTREAM_TXT:
    part = fetch(u)
    if part:
        txt_lines.extend(part.splitlines())
cur = ""
for line in txt_lines:
    line = line.strip()
    if line.endswith(",#genre#"):
        cur = line.split(",")[0]
        continue
    if "," in line:
        n, u = line.split(",", 1)
        if "支持作者" in n or "更新时间" in n or ADULT_BLOCK.search(n):
            continue
        # vbskycn 的电影/春晚/解说轮播组实测大面积失效，跳过
        if cur in ("电影频道", "春晚频道", "解说频道"):
            continue
        if u.startswith("http"):
            items.append({"name": n.strip(), "url": u.strip(), "hint": cur})

# 2. 上游 M3U
for url, region in UPSTREAM_M3U:
    txt = fetch(url)
    if not txt:
        continue
    ls = txt.splitlines()
    for i, l in enumerate(ls):
        if not (l.startswith("#EXTINF") and i + 1 < len(ls) and ls[i + 1].startswith("http")):
            continue
        name = l.split(",")[-1].strip()
        if "[Geo-blocked]" in name or ADULT_BLOCK.search(name):
            continue
        name = re.sub(r"\s*\[[^\]]+\]", "", name).strip()
        if region == "欧美" and not INTL_WHITELIST.search(name):
            continue
        items.append({"name": name, "url": ls[i + 1].strip(), "hint": region})

# URL 去重
seen, uniq = set(), []
for it in items:
    k = it["url"].split("?")[0] + ("|" + it["url"].split("?")[1][:60] if "?" in it["url"] else "")
    if k in seen:
        continue
    seen.add(k)
    uniq.append(it)
items = uniq
print("candidates:", len(items), flush=True)


def probe(it):
    t0 = time.monotonic()
    try:
        req = urllib.request.Request(it["url"], headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=6) as r:
            if r.status != 200:
                return None
            b = r.read(400).decode("utf-8", errors="ignore")
        if "#EXTM3U" in b or "#EXTINF" in b or "#EXT-X-STREAM-INF" in b:
            it["latency"] = int((time.monotonic() - t0) * 1000)
            return it
    except Exception:
        pass
    return None


if DO_PROBE:
    with concurrent.futures.ThreadPoolExecutor(max_workers=60) as ex:
        items = [r for r in ex.map(probe, items) if r]
    before = len(items)
    items = [r for r in items if quality_score(r) >= 0]
    print("after probe:", len(items), "dropped low-res:", before - len(items), flush=True)


def norm_name(it):
    if "cctv4k" in it["url"].lower():
        return "CCTV-4K 超高清"
    n = it["name"]
    n = re.sub(r"\s*\((?:720p|1080p|600p|480p|SD|HD)\)\s*", "", n, flags=re.I).strip()
    # 5+ / 8K 是独立频道，不能归一到普通编号
    if re.search(r"CCTV\s*-?\s*5\+", n, re.I):
        return "CCTV-5+ 体育赛事"
    if re.search(r"CCTV\s*-?\s*8K", n, re.I):
        return "CCTV-8K 超高清"
    m = re.search(r"CCTV\+?\s*-?\s*(\d{1,2})(?:\+|K)?\b", n, re.I)
    if m and m.group(1) in CCTV_MAP:
        return CCTV_MAP[m.group(1)]
    if n == "CCTV13":
        return "CCTV-13 新闻"
    if n == "CCTV17":
        return "CCTV-17 农业农村"
    return n


def classify(it):
    n = it["name"]
    h = it["hint"]
    if h == "中国台湾" or re.search(r"台湾|台视|中视|华视|民视|公视|三立|东森|纬来|八大|年代|壹电视|TVBS|SETN", n):
        return "中国台湾"
    if h == "中国香港" or re.search(r"香港|TVB|翡翠|明珠|本港|HOY|ViuTV|now ?TV|亚视|ATV|港台", n):
        return "中国香港"
    if h == "中国澳门" or re.search(r"澳门|澳视", n):
        return "中国澳门"
    if h == "日本" or re.search(r"日本|NHK|富士|朝日|日视|东京电视|BS日视|BS朝日|BS富士|TBS|WOWOW", n):
        return "日本"
    if h == "韩国" or re.search(r"韩国|KBS|MBC|SBS|EBS|tvN|JTBC", n):
        return "国外-韩国"
    if h == "欧美" or re.search(r"CNN|BBC|ESPN|HBO|Discovery|National Geographic|Fox News|Sky News|DW|France 24|Al Jazeera|CNBC|Bloomberg|Euronews", n, re.I):
        return "国外-欧美"
    if re.search(r"CCTV|CGTN|央视", n, re.I):
        if re.search(r"数字|付费|风云|兵器|怀旧|第一剧场|文化精品|健康|高尔夫|网球|台球|足球|咪咕|电视指南|CGTN", n):
            return "央视数字"
        return "央视高清"
    if "卫视" in n:
        return "卫视高清"
    if re.search(r"体育|足球|篮球|奥运|健身|赛车|台球|高尔夫|羽球|乒乓|搏击|斯诺克|WWE|UFC|NBA|英超|中超|西甲|欧冠|ATP|MLB|F1", n, re.I):
        return "体育"
    if re.search(r"电影|影厅|大片|动作片|喜剧片|战争片|谍战|悬疑片|贺岁|院线|Movie|Cinema|枪战|丧尸|武侠|惊悚|科幻片", n, re.I):
        return "电影"
    if re.search(r"新闻|财经|资讯|评论|News|Bloomberg", n, re.I):
        return "新闻财经"
    if re.search(r"少儿|儿童|动漫|卡通|动画|亲子|Kids|Baby", n, re.I):
        return "少儿动漫"
    if re.search(r"纪录|地理|探索|科学|科教|历史|自然|Discovery|National Geographic", n, re.I):
        return "纪录科教"
    if re.search(r"音乐|MTV|演唱会|戏曲|综艺|娱乐|Music|VH1|格莱美|民谣|老歌", n, re.I):
        return "音乐综艺"
    if h == "地方频道" or re.search(r"电视台|综合|生活|都市|公共|教育|有线|信息|文旅|农村|经济台", n):
        return "地方台"
    return "其他"


grouped = {k: [] for k in ORDER}
for it in items:
    it["name"] = norm_name(it)
    grouped[classify(it)].append(it)

# 电影/体育从已收录央视频道补入（保证两类有内容）
for it in items:
    n = it["name"]
    if re.search(r"CCTV-6 电影|电影|影厅|剧场", n):
        grouped["电影"].append(dict(it))
    if re.search(r"CCTV-5 体育|CCTV-5\+|CCTV-16 奥林匹克|体育|足球|台球|高尔夫|网球", n):
        grouped["体育"].append(dict(it))

# 4K/8K 单独置顶分组
for g in ORDER[1:]:
    for it in grouped[g]:
        if quality_score(it) == 3:
            grouped["4K 超高清"].append(dict(it))

# 每组按画质从高到低、同画质按连通延迟从低到高排序
for g in grouped:
    grouped[g].sort(key=lambda x: (-quality_score(x), x.get("latency", 9999)))

for g in grouped:
    cnt, host_cnt, ch, keep = {}, {}, {}, []
    for it in grouped[g]:
        key = it["name"]
        if cnt.get(key, 0) >= MAX_LINES_PER_CHANNEL:
            continue
        hk = (key, host_of(it["url"]))
        if host_cnt.get(hk, 0) >= MAX_LINES_PER_HOST:
            continue
        if g in LIMIT and ch.get(key, 0) == 0 and len(ch) >= LIMIT[g]:
            continue
        cnt[key] = cnt.get(key, 0) + 1
        host_cnt[hk] = host_cnt.get(hk, 0) + 1
        ch[key] = 1
        keep.append(it)
    grouped[g] = keep

txt_out = []
for g in ORDER:
    if not grouped[g]:
        continue
    txt_out.append("%s,#genre#" % g)
    for it in grouped[g]:
        txt_out.append("%s,%s" % (it["name"], it["url"]))
content = "\n".join(txt_out) + "\n"
open(os.path.join(OUT_DIR, "live.txt"), "w", encoding="utf-8").write(content)

with open(os.path.join(OUT_DIR, "live.m3u"), "w", encoding="utf-8") as f:
    f.write('#EXTM3U x-tvg-url="https://epg.erw.cc/all.xml"\n')
    cur = ""
    for l in txt_out:
        if l.endswith(",#genre#"):
            cur = l.split(",")[0]
            continue
        if "," in l:
            n, u = l.split(",", 1)
            f.write('#EXTINF:-1 group-title="%s",%s\n%s\n' % (cur, n, u))

now = datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M:%S +08:00")
stat = {"updated": now, "lines": len(txt_out),
        "groups": {g: len(grouped[g]) for g in ORDER if grouped[g]}}
open(os.path.join(OUT_DIR, "status.json"), "w", encoding="utf-8").write(
    json.dumps(stat, ensure_ascii=False, indent=2) + "\n")
print(json.dumps(stat, ensure_ascii=False, indent=2), flush=True)
