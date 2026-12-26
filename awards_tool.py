# Created by 青云 on 2026/12/26.
"""历年获奖数据（awards.json）的维护小工具，只在本地手动用，Actions 不跑。只用标准库。

python3 awards_tool.py check              检查 awards.json：引用的游戏都有条目、奖项代码都有中文名、商品编号格式正确
python3 awards_tool.py draft tga 2027     从维基百科生成某一届的草稿（gja = 金摇杆），打印出来，核对后手动贴进 awards.json
python3 awards_tool.py search "Hades II"  按名字搜港服商店，打印商品编号，人工挑对的填进 ids（绝不自动填）
"""
import html, json, re, sys, urllib.error, urllib.parse
from scraper import AWARDS_FILE, fetch, ps_gql

J = lambda v: json.dumps(v, ensure_ascii=False)


def clean(s):
    s = re.sub(r"<ref[^>]*/>|<ref.*?</ref>|<!--.*?-->|\{\{efn.*?\}\}(?:\}\})?|\{\{hsp\}\}", "", s, flags=re.S)
    s = re.sub(r"\{\{color\|black\|(.*?)\}\}(?=\s*$|\{|<)", r"\1", s)
    s = re.sub(r"\{\{(?:double-dagger|ddagger)\}\}", "‡", s)
    s = re.sub(r"\{\{nbsp\}\}|&nbsp;", " ", s)
    s = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", s)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", s))).strip()


plain = lambda s: re.sub(r"'{2,}|‡|^\*+\s*", "", s).strip()


def wiki(title):
    q = {"action": "query", "prop": "revisions", "rvprop": "content", "rvslots": "main", "titles": title, "redirects": 1, "format": "json", "formatversion": 2}
    try:
        r = fetch("https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode(q), headers={"User-Agent": "AwardsDraft/1.0 (static site data check)"})
    except urllib.error.HTTPError as e:
        sys.exit(f"维基百科返回 {e.code} {e.reason}（多半是限流），过一会儿再试")
    p = json.loads(r)["query"]["pages"][0]
    if p.get("missing"):
        sys.exit(f"维基百科还没有 {title} 这一页")
    return p["revisions"][0]["slots"]["main"]["content"]


def tga(year):
    """每个奖项 = 表头 + 一格列表，获奖的那条加粗并带 ‡。返回 [(奖项, 获奖, [其余提名])]。"""
    for table in re.findall(r"\{\|\s*class=\"?wikitable.*?\n\|\}", wiki(f"The_Game_Awards_{year}"), re.S):
        heads = None
        for row in re.split(r"\n\|-[^\n]*", table):
            h = [clean(re.sub(r"^!\s*(?:[^|\[{]*\|)?", "", l)).replace("{{color|black|", "").strip() for l in row.split("\n") if l.startswith("!")]
            heads = h or heads
            cells = re.split(r"\n\|\s*(?:valign=\"?top\"?|style=\"[^\"]*\")?[^\n|]*\|?[ \t]*(?=\n\*)", row)[1:]
            if cells and heads:
                for name, c in zip(heads, cells):
                    items = [clean(l) for l in c.split("\n") if l.startswith("*")]
                    win = [x for x in items if "‡" in x or re.match(r"\*\s*'''", x)]
                    yield name, " / ".join(map(plain, win)), [plain(x) for x in items if x not in win]
                heads = None


def gja(year):
    m = re.search(r"\n===\s*(?:\[\[[^|\]]*\|)?%d(?:\]\])?\s*===\n(.*?)(?=\n==)" % year, wiki("Golden_Joystick_Awards"), re.S)
    if not m:
        sys.exit(f"维基百科的金摇杆页面还没有 {year} 年")
    for row in re.split(r"\n\|-[^\n]*", re.sub(r"<ref[^>]*/>|<ref.*?</ref>", "", m.group(1), flags=re.S)):
        c = [l[1:] for l in re.sub(r"\n\|\}.*", "", row, flags=re.S).split("\n") if l.startswith("|")]
        c = c[0].split("||") if len(c) == 1 and "||" in c[0] else c
        if len(c) >= 2:
            raw = clean(c[1])
            game = [plain(x) for x in re.findall(r"'{2,5}(.+?)'{2,5}", raw)]                # 游戏名是斜体，后面括号里是厂商或演员
            who = plain(re.sub(r"'{2,5}.+?'{2,5}", "", raw))
            yield plain(clean(c[0])), (game or [who])[-1] + ("｜" + who if re.search(r"\bas\b", who) else ""), []


def draft(show, year):
    d = json.loads(AWARDS_FILE.read_text("utf-8"))
    kind = {(e["show"], a["en"]): a["k"] for e in d["events"] for a in e["awards"]}      # 往届用过的奖项名 → 代码
    names, rows, other = set(), [], []
    for en, win, nom in {"tga": tga, "gja": gja}[show](year):
        k = kind.get((show, en))
        if not k:
            other.append(f"{en}：{win}")
            continue
        a = {"k": k, "g": win, "en": en}
        m = re.match(r"(.+?) as (.+?)\s*–\s*(.+)$", win)
        if show == "gja":
            a["g"], _, who = win.partition("｜")
            who and a.update(who=who)
        elif k == "perf" and m:
            a.update(g=m[3], who=f"{m[1]}（{m[2]}）")
        else:
            a["g"] = re.split(r"\s+–\s*", win)[0]
        if k == "goty" and nom:
            a["nom"] = [re.split(r"\s+–\s*", x)[0] for x in nom]
        names |= {a["g"], *a.get("nom", [])}
        rows.append(a)
    print(f'  {{"show": {J(show)}, "year": {year}, "src": [["维基百科", "…"], ["第二来源", "…"]], "awards": [')
    print(",\n".join("   " + J(a) for a in rows) + "\n  ]},")
    print("\n没收录的奖项（电竞、人物、预告片这类本来就不收；新设的游戏奖项要在 cats 里加代码）：", *other, sep="\n  ")
    print("\n还没有条目、要在 games 里补的游戏（用 search 查编号）：", *sorted(names - set(d["games"])), sep="\n  ")


def search(q):
    r = ps_gql("getSearchResults", {"countryCode": "HK", "languageCode": "zh", "nextCursor": "", "pageOffset": 0, "pageSize": 24, "searchTerm": q})
    for x in (r.get("universalSearch") or {}).get("results") or []:
        if x.get("__typename") == "Product":
            print(J({x["id"]: " ".join(sorted(x.get("platforms") or []))}), x["name"], x.get("storeDisplayClassification"),
                  (x.get("price") or {}).get("discountedPrice"), sep="  ")


def check():
    d, bad, seen = json.loads(AWARDS_FILE.read_text("utf-8")), [], set()
    for e in d["events"]:
        at = f'{e["show"]} {e["year"]}'
        if at in seen:
            bad.append(f"{at} 重复")
        seen.add(at)
        if e["show"] not in d["shows"] or len(e.get("src") or []) < 2:
            bad.append(f"{at} 典礼代码不对或来源少于两个")
        if sum(a["k"] == "goty" for a in e["awards"]) != 1:
            bad.append(f"{at} 年度游戏不是正好一个")
        for a in e["awards"]:
            bad += [f"{at} {a['en']}：games 里没有「{g}」" for g in [a["g"], *a.get("nom", [])] if g not in d["games"]]
            if a["k"] not in d["cats"]:
                bad.append(f"{at} {a['en']}：cats 里没有 {a['k']}")
    used = {g for e in d["events"] for a in e["awards"] for g in [a["g"], *a.get("nom", [])]}
    bad += [f"「{g}」没有任何奖项用到" for g in d["games"] if g not in used]
    for g, v in d["games"].items():
        if v.get("ids") and not v["ps"]:
            bad.append(f"「{g}」标了没有 PS 版却填了商品编号")
        bad += [f"「{g}」编号格式不对：{i}" for i, p in (v.get("ids") or {}).items() if not re.fullmatch(r"[A-Z0-9]{6}-[A-Z]{4}\d{5}_00-[A-Z0-9]{16}", i) or not re.fullmatch(r"PS[45]( PS5)?", p)]
    print("\n".join(bad) or f"没问题：{len(d['events'])} 届，{sum(len(e['awards']) for e in d['events'])} 个奖项，{len(d['games'])} 款游戏")
    sys.exit(bool(bad))


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["check"]:
        check()
    elif a[:1] == ["draft"] and len(a) == 3 and a[1] in ("tga", "gja"):
        draft(a[1], int(a[2]))
    elif a[:1] == ["search"] and len(a) == 2:
        search(a[1])
    else:
        print(__doc__)
