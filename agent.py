import html as html_lib
import json
import math
import os
import random
import re
import socket
import sqlite3
import sys
import threading
import time
import urllib.parse
import webbrowser
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from hashlib import md5
from pathlib import Path

import requests
from bs4 import BeautifulSoup
from flask import Flask, jsonify, render_template, request, Response

def _app_dir():
    """可写数据目录：打包后是 exe 所在目录，源码运行时是脚本所在目录。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def _resource_dir():
    """只读资源目录：打包后是 PyInstaller 的临时解压目录 _MEIPASS。"""
    meipass = getattr(sys, "_MEIPASS", None)
    return Path(meipass) if meipass else Path(__file__).resolve().parent


BASE = _app_dir()
RES = _resource_dir()
DB_PATH = BASE / "data" / "questions.db"
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

app = Flask(__name__, template_folder=str(RES / "templates"))

MOBILE_UA = (
    "Dalvik/2.1.0 (Linux; U; Android 11; MI12 Build/SKQ1.210216.001) "
    "(device:MI12) Language/zh_CN com.chaoxing.mobile/ChaoXingStudy_3_5.1.4_android_phone_614_74"
    " (@Kalimdor)_0123456789abcdef0123456789abcdef"
)
WEB_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

PAGE_MOBILE_EXAM = "https://mooc1-api.chaoxing.com/android/mworkspecial"
PAGE_CHAPTER_CARD = "https://mooc1-api.chaoxing.com/knowledge/cards"
API_CLASS_LST = "https://mooc1-api.chaoxing.com/mycourse/backclazzdata"
API_CHAPTER_LST = "https://mooc1-api.chaoxing.com/gas/clazz"
API_CHAPTER_CARDS = "https://mooc1-api.chaoxing.com/gas/knowledge"
API_SSO_LOGIN = "https://sso.chaoxing.com/apis/login/userLogin4Uname.do"
API_COURSE_MIDDLE = "https://mooc1.chaoxing.com/visit/stucoursemiddle"
API_WORK_LIST = [
    "https://mooc1.chaoxing.com/mooc-ans/mooc2/work/list",
    "https://mooc2-ans.chaoxing.com/mooc2/work/list",
]
API_WORK_VIEW = "https://mooc1.chaoxing.com/mooc-ans/mooc2/work/view"
API_EXAM_LIST = "https://mooc1-api.chaoxing.com/exam-ans/exam/test/examcode/examlist"
API_MATERIAL_LIST = "https://mooc2-ans.chaoxing.com/mooc2-ans/coursedata/stu-datalist"
API_MATERIAL_DOWNLOAD = "https://mooc1.chaoxing.com/mooc-ans/coursedata/downloadData"
REVIEW_URLS = [
    "https://mooc1-api.chaoxing.com/mooc-ans/work/phone/doHomeWork",
    "https://mooc1-api.chaoxing.com/mooc-ans/work/studentView",
    "https://mooc1.chaoxing.com/mooc-ans/work/studentView",
    "https://mooc1.chaoxing.com/work/studentView",
]

CHAPTER_FIELDS = (
    "id,bbsid,classscore,isstart,allowdownload,chatid,name,state,isfiled,visiblescore,begindate,"
    "coursesetting.fields(id,courseid,hiddencoursecover,coursefacecheck),"
    "course.fields(id,name,infocontent,objectid,app,bulletformat,mappingcourseid,imageurl,teacherfactor,"
    "jobcount,knowledge.fields(id,name,indexOrder,parentnodeid,status,layer,label,jobcount,begintime,endtime,"
    "attachment.fields(id,type,objectid,extension).type(video)))"
)
CARD_FIELDS = (
    "id,parentnodeid,indexorder,label,layer,name,begintime,createtime,lastmodifytime,status,"
    "jobUnfinishedCount,clickcount,openlock,"
    "card.fields(id,knowledgeid,title,knowledgeTitile,description,cardorder).contentcard(all)"
)

state = {
    "cookie": "",
    "session": None,
    "account": None,
    "courses": None,
}

# 一键登录：浏览器捕获 Cookie 的进度状态
capture = {
    "running": False,
    "status": "idle",      # idle / opening / waiting / success / failed / cancelled
    "msg": "",
    "cancel_requested": False,
}

llm_config = {
    "base": "",
    "key": "",
    "model": "",
}

crawl = {
    "running": False,
    "total": 0,
    "done": 0,
    "saved": 0,
    "logs": [],
    "result": None,
}


# --------------------------- 基础工具 ---------------------------

def get_dc():
    return str(int(time.time() * 1000))


def calc_infenc(params):
    query = urllib.parse.urlencode(params) + "&DESKey=Z(AfY@XS"
    return md5(query.encode()).hexdigest()


def make_session(cookie_str):
    s = requests.Session()
    s.headers.update({
        "User-Agent": MOBILE_UA,
        "X-Requested-With": "com.chaoxing.mobile",
        "Accept-Language": "zh-CN,zh;q=0.9",
    })
    cookies = {}
    for part in cookie_str.split(";"):
        part = part.strip()
        if "=" in part:
            k, v = part.split("=", 1)
            cookies[k.strip()] = v.strip()
    if not cookies:
        raise ValueError("没有解析到任何 Cookie")
    requests.utils.add_dict_to_cookiejar(s.cookies, cookies)
    return s


def api_get(s, url, params=None, **kwargs):
    r = s.get(url, params=params, timeout=25, **kwargs)
    r.raise_for_status()
    return r


def web_get(s, url, params=None, referer="https://mooc1.chaoxing.com/", **kwargs):
    headers = {"User-Agent": WEB_UA, "Referer": referer, "X-Requested-With": ""}
    headers.update(kwargs.pop("headers", {}))
    r = s.get(url, params=params, timeout=25, headers=headers, **kwargs)
    r.raise_for_status()
    return r


def strip_prefix(text):
    return html_lib.unescape(re.sub(r"\s+", " ", text or "").strip())


def safe_name(text, maxlen=80):
    name = re.sub(r'[\\/:*?"<>|]+', "_", str(text or "")).strip().strip(".")
    return (name or "item")[:maxlen]


def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS questions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            course TEXT NOT NULL,
            chapter TEXT NOT NULL,
            qtype TEXT NOT NULL,
            stem TEXT NOT NULL,
            options TEXT NOT NULL,
            answer TEXT NOT NULL,
            source TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS reviews (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            question_id INTEGER NOT NULL,
            correct INTEGER NOT NULL,
            choice TEXT NOT NULL,
            reviewed_at TEXT NOT NULL
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS materials (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            course TEXT NOT NULL,
            name TEXT NOT NULL,
            ext TEXT NOT NULL,
            path TEXT NOT NULL,
            text TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    """)
    # AI 解析缓存：同一题只调一次模型，之后直接读库
    conn.execute("""
        CREATE TABLE IF NOT EXISTS explanations (
            question_id INTEGER PRIMARY KEY,
            content TEXT NOT NULL,
            model TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    """)
    # 间隔重复：每题的熟悉度与下次复习日期
    spaced_new = conn.execute(
        "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='spaced'"
    ).fetchone()[0] == 0
    conn.execute("""
        CREATE TABLE IF NOT EXISTS spaced (
            question_id INTEGER PRIMARY KEY,
            level INTEGER NOT NULL DEFAULT 0,
            due_date TEXT NOT NULL,
            last_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
    """)
    # RAG：题库向量索引（稀疏向量 JSON）+ 索引签名
    conn.execute("""
        CREATE TABLE IF NOT EXISTS rag_index (
            question_id INTEGER PRIMARY KEY,
            vector TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS rag_meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_reviews_qid ON reviews(question_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_spaced_due ON spaced(due_date)")
    conn.commit()
    # 迁移：老库补 images 列
    cols = [r[1] for r in conn.execute("PRAGMA table_info(questions)").fetchall()]
    if "images" not in cols:
        conn.execute("ALTER TABLE questions ADD COLUMN images TEXT NOT NULL DEFAULT '[]'")
    # 迁移：用已有答题记录初始化复习计划（只在首次建表时做）
    if spaced_new:
        today = datetime.now().strftime("%Y-%m-%d")
        now = datetime.now().isoformat(timespec="seconds")
        last_rows = conn.execute(
            "SELECT question_id, correct, reviewed_at FROM reviews "
            "WHERE id IN (SELECT MAX(id) FROM reviews GROUP BY question_id)"
        ).fetchall()
        for qid, correct, reviewed_at in last_rows:
            # 最后一次答对 → 第 1 级；答错 → 第 0 级；都设为今天到期，立即可复习
            level = 1 if correct else 0
            conn.execute(
                "INSERT OR IGNORE INTO spaced "
                "(question_id, level, due_date, last_at, updated_at) VALUES (?, ?, ?, ?, ?)",
                (qid, level, today, reviewed_at or now, now),
            )
    conn.commit()
    conn.close()


init_db()

# --------------------------- 间隔重复 ---------------------------
# 索引 = 熟悉度等级。0=答错打回；1~6 依次为连续答对 1~6 次后的间隔（天）
REVIEW_INTERVALS = [1, 1, 3, 7, 15, 30, 60]
MASTERED_LEVEL = len(REVIEW_INTERVALS) - 1


def today_str():
    return datetime.now().strftime("%Y-%m-%d")


def schedule_after_review(conn, qid, correct):
    """按间隔重复规则更新某题的下次复习日期，返回给前端的展示信息。"""
    now = datetime.now()
    row = conn.execute("SELECT level FROM spaced WHERE question_id = ?", (qid,)).fetchone()
    level = row[0] if row else 0
    level = min(level + 1, MASTERED_LEVEL) if correct else 0
    days = REVIEW_INTERVALS[level]
    due = (now + timedelta(days=days)).strftime("%Y-%m-%d")
    stamp = now.isoformat(timespec="seconds")
    conn.execute(
        "INSERT INTO spaced (question_id, level, due_date, last_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?) "
        "ON CONFLICT(question_id) DO UPDATE SET "
        "level=excluded.level, due_date=excluded.due_date, "
        "last_at=excluded.last_at, updated_at=excluded.updated_at",
        (qid, level, due, stamp, stamp),
    )
    return {
        "level": level,
        "dueDate": due,
        "intervalDays": days,
        "mastered": level >= MASTERED_LEVEL,
    }


def due_label(sched):
    """把复习计划翻译成一句人话，用于答题反馈。"""
    if not sched:
        return ""
    days = sched["intervalDays"]
    if sched["mastered"]:
        return f"已掌握，{days} 天后再巩固"
    return f"下次复习：{days} 天后（{sched['dueDate']}）"


# 图片存储目录
IMAGES_DIR = DB_PATH.parent / "images"
IMAGES_DIR.mkdir(parents=True, exist_ok=True)


# --------------------------- 学习通接口 ---------------------------

def verify_login(s):
    r = api_get(s, API_SSO_LOGIN)
    payload = r.json()
    if payload.get("result") == 0:
        raise ValueError("登录状态已失效，请重新获取 Cookie")
    msg = payload.get("msg") or {}
    return {
        "puid": msg.get("puid", ""),
        "name": msg.get("name", ""),
        "school": msg.get("schoolname", ""),
    }


def fetch_courses(s):
    payload = api_get(s, API_CLASS_LST).json()
    if payload.get("result") != 1:
        raise ValueError("课程列表获取失败，请确认 Cookie 有效")
    courses = []
    for cla in payload.get("channelList", []):
        content = cla.get("content") or {}
        course_data = (content.get("course") or {}).get("data") or []
        if not course_data:
            continue
        c = course_data[0]
        courses.append({
            "key": cla.get("key"),
            "cpi": cla.get("cpi"),
            "clazzid": content.get("id"),
            "courseid": c.get("id"),
            "name": c.get("name", "未命名课程"),
            "teacher": c.get("teacherfactor", ""),
        })
    return courses


def fetch_chapters(s, course):
    params = {
        "id": course["key"],
        "personid": course["cpi"],
        "fields": CHAPTER_FIELDS,
        "view": "json",
    }
    payload = api_get(s, API_CHAPTER_LST, params).json()
    try:
        nodes = payload["data"][0]["course"]["data"][0]["knowledge"]["data"]
    except (KeyError, IndexError, TypeError):
        return []
    chapters = []
    for n in nodes:
        chapters.append({
            "id": n.get("id"),
            "name": (n.get("name") or "未命名章节").strip(),
            "label": n.get("label", ""),
            "layer": n.get("layer", 1),
            "jobcount": n.get("jobcount", 0),
        })
    chapters.sort(key=lambda x: [int(p) for p in str(x["label"]).split(".") if p.isdigit()] or [0])
    return chapters


def fetch_work_points(s, course, chapter_id):
    params = {
        "id": chapter_id,
        "courseid": course["courseid"],
        "fields": CARD_FIELDS,
        "view": "json",
        "token": "4faa8662c59590c6f43ae9fe5b002b42",
        "_time": get_dc(),
    }
    params["inf_enc"] = calc_infenc(params)
    payload = api_get(s, API_CHAPTER_CARDS, params).json()
    try:
        cards = payload["data"][0]["card"]["data"]
    except (KeyError, IndexError, TypeError):
        return []
    points = []
    for ci, card in enumerate(cards):
        description = card.get("description")
        if not description:
            continue
        doc = BeautifulSoup(description, "lxml")
        for pi, iframe in enumerate(doc.find_all("iframe")):
            if iframe.get("module") != "work":
                continue
            try:
                data = json.loads(iframe.get("data", "{}"))
            except (ValueError, TypeError):
                continue
            workid = data.get("workid")
            if not workid:
                continue
            points.append({
                "card_index": ci,
                "point_index": pi,
                "workid": workid,
                "jobid": data.get("_jobid", ""),
            })
    return points


def prefetch_work(s, course, chapter_id, point):
    params = {
        "clazzid": course["clazzid"],
        "courseid": course["courseid"],
        "knowledgeid": chapter_id,
        "num": point["card_index"],
        "isPhone": 1,
        "control": "true",
        "cpi": course["cpi"],
    }
    r = api_get(s, PAGE_CHAPTER_CARD, params)
    m = re.search(r"window\.AttachmentSetting\s*=\s*(\{.*?\});", r.text, re.S)
    if not m:
        return None
    try:
        attachment = json.loads(m.group(1))
    except ValueError:
        return None
    target = None
    for p in attachment.get("attachments", []):
        prop = p.get("property") or {}
        if str(prop.get("workid")) == str(point["workid"]):
            target = p
            break
    if not target:
        return None
    prop = target.get("property") or {}
    job = prop.get("job")
    if job is None:
        job = prop.get("jobid")
    return {
        "enc": target.get("enc", ""),
        "aid": target.get("aid", ""),
        "ktoken": (attachment.get("defaults") or {}).get("ktoken", ""),
        "title": prop.get("title", ""),
        "jobid": job if job is not None else point.get("jobid", ""),
    }


# --------------------------- 题目解析 ---------------------------

TYPE_LABELS = {
    "single": "单选题",
    "multiple": "多选题",
    "true_false": "判断题",
    "blank": "填空题",
    "short": "简答题",
}


def clean_title(text):
    text = re.sub(r"\s+", " ", text or "").strip()
    num = r"^\s*(?:[一二三四五六七八九十]+|\d+)\s*[、.．]\s*"
    label = r"^\s*(?:单选题|多选题|判断题|填空题|简答题|问答题|论述题)\s*[：:]?\s*"
    paren = r"^\s*[\(（]\s*(?:单选题|多选题|判断题|填空题|简答题|问答题|论述题)[^\)）]*[\)）]\s*"
    for _ in range(6):
        new = re.sub(num, "", text)
        new = re.sub(paren, "", new)
        new = re.sub(label, "", new)
        if new == text:
            break
        text = new
    return text.strip(" ：:。.")


def infer_type(title):
    if "多选" in title or "不定项" in title:
        return "multiple"
    if "判断" in title or "对错" in title:
        return "true_false"
    if "填空" in title:
        return "blank"
    if "简答" in title or "问答" in title or "论述" in title:
        return "short"
    return "single"


def parse_option(li):
    em = li.find("em")
    key = ""
    if em is not None:
        key = (em.get("id-param") or "").strip().upper()
        if not key:
            m = re.match(r"([A-H])", em.get_text(strip=True), re.I)
            key = m.group(1).upper() if m else ""
    nodes = li.find_all(["p", "cc"])
    if nodes:
        value = nodes[-1].get_text(" ", strip=True)
    else:
        value = li.get_text(" ", strip=True)
        m = re.match(r"([A-H])[.、:：]?\s*(.*)", value, re.I)
        if m:
            if not key:
                key = m.group(1).upper()
            value = m.group(2).strip()
    if not key and re.search(r"(正确|对|是|true|√)", value, re.I):
        key = "A"
    elif not key and re.search(r"(错误|错|否|false|×)", value, re.I):
        key = "B"
    return key, value


def normalize_answer(raw, qtype, options):
    raw = (raw or "").strip()
    if not raw:
        return ""
    # 填空/简答题答案是自由文本，原样保留（否则 FAT 之类会被误当选项字母）
    if qtype in ("blank", "short"):
        return raw
    if qtype == "true_false":
        if re.search(r"(正确|对|是|true|√|T)", raw, re.I):
            return "A"
        if re.search(r"(错误|错|否|false|×|F)", raw, re.I):
            return "B"
    letters = "".join(re.findall(r"[A-H]", raw.upper()))
    if letters:
        if len(letters) > 1 and set(letters) != {"A", "B"}:
            return "".join(sorted(set(letters)))
        return letters[0]
    for k, v in options.items():
        if v and (v in raw or raw in v):
            return k
    return raw


def extract_image_urls(block, base_url=""):
    """从题目块提取图片绝对 URL（跳过公式图片与装饰图标）。"""
    urls = []
    for img in block.find_all("img"):
        cls = " ".join(img.get("class") or [])
        # 公式图片已转成文本，跳过
        if "ans-formula-moudle" in cls or "formula" in cls.lower():
            continue
        src = img.get("src") or img.get("data-src") or img.get("original") or ""
        src = (src or "").strip()
        if not src or src.startswith("data:"):
            continue
        abs_url = urllib.parse.urljoin(base_url, src)
        if abs_url not in urls:
            urls.append(abs_url)
    return urls


def attach_images(s, questions, referer=""):
    """把每题的 image_urls 下载到本地，转成 {name,url} 列表存 images 字段。"""
    cache = {}
    for q in questions:
        urls = q.pop("image_urls", []) or []
        imgs = []
        for url in urls:
            if url not in cache:
                cache[url] = download_images(s, [url], referer)
            imgs.extend(cache[url])
        q["images"] = imgs
    return questions


def download_images(s, urls, referer=""):
    """下载图片到本地，返回可访问的相对路径列表。失败的图片丢弃。"""
    saved = []
    headers = {"Referer": referer} if referer else {}
    for i, url in enumerate(urls):
        try:
            r = s.get(url, headers=headers, timeout=20)
            if r.status_code != 200 or len(r.content) < 100:
                continue
            content_type = r.headers.get("Content-Type", "")
            if "image" not in content_type.lower() and not r.content[:8].startswith((b"\x89PNG", b"\xff\xd8\xff", b"GIF8")):
                continue
            ext = ".png" if "png" in content_type else (".jpg" if "jpeg" in content_type or "jpg" in content_type else (".gif" if "gif" in content_type else ".img"))
            name = md5(url.encode("utf-8")).hexdigest() + ext
            path = IMAGES_DIR / name
            if not path.exists():
                path.write_bytes(r.content)
            saved.append({"name": name, "url": url})
        except Exception:
            continue
    return saved


def extract_text_answer(block):
    """填空/简答题答案兜底：学习通这类题的答案不在 rightAnswerContent 里。
    常见位置：mark_answer 块内文本、input/textarea 的 value、含 answer 字样的 span/div。"""
    # 1) 答案容器里的文本（去掉「正确答案/答案/解析」等前缀标签）
    for sel in ["div.mark_answer", "div.mark_answer1", "span.rightAnswerContent",
                "em.rightAnswer", "div.answer", "span.answer", "div.zqda", "span.zqda"]:
        node = block.select_one(sel)
        if node is not None:
            text = node.get_text(" ", strip=True)
            text = re.sub(r"^(?:正确答案|参考答案|答案|正确答案：|答案：|参考答案：)\s*", "", text)
            if text:
                return text
    # 2) input / textarea 的 value（填空常见）
    for inp in block.find_all(["input", "textarea"]):
        val = (inp.get("value") or inp.get_text(strip=True) or "").strip()
        name = (inp.get("name") or "") + " " + " ".join(inp.get("class") or [])
        if val and re.search(r"answer|zqda|daan|answercontent", name, re.I):
            return val
    # 3) 任意 class/id 含 answer 的节点
    for node in block.find_all(True):
        cls = " ".join(node.get("class") or [])
        ident = node.get("id") or ""
        if re.search(r"answer|zqda|daan", cls + " " + ident, re.I):
            text = node.get_text(" ", strip=True)
            text = re.sub(r"^(?:正确答案|参考答案|答案)[：:]?\s*", "", text)
            if text and len(text) < 200:
                return text
    return ""


def parse_questions(html, is_review, base_url=""):
    blocks = html.find_all("div", class_="Py-mian1")
    global_right = []
    for em in html.find_all("em", class_="right-answer"):
        i_tag = em.find("i")
        if i_tag:
            global_right.append(i_tag.get_text(strip=True))

    questions = []
    for idx, block in enumerate(blocks):
        title_node = block.find("div", class_="Py-m1-title")
        if title_node is None:
            continue
        raw_title = title_node.get_text(" ", strip=True)
        stem = clean_title(raw_title)
        if not stem:
            continue

        qtype = infer_type(raw_title)
        options = {}
        ul = block.find("ul", class_="answerList") or block.find("ul")
        if ul is not None:
            for oi, li in enumerate(ul.find_all("li")):
                key, value = parse_option(li)
                if not key and oi < 8:
                    key = chr(65 + oi)
                if key and value:
                    options[key] = value

        answer = ""
        green_keys = []
        for li in block.find_all("li", class_="trueGreen"):
            em = li.find("em")
            k = ""
            if em is not None:
                k = (em.get("id-param") or "").strip().upper()
                if not k:
                    m = re.match(r"([A-H])", em.get_text(strip=True), re.I)
                    k = m.group(1).upper() if m else ""
            if k:
                green_keys.append(k)
        if green_keys:
            answer = "".join(sorted(set(green_keys)))

        if not answer:
            checked = [
                (i.get("value") or "").strip()
                for i in block.find_all("input", checked=True)
                if (i.get("value") or "").strip()
            ]
            if checked:
                answer = ",".join(checked)

        if not answer and is_review and idx < len(global_right):
            answer = normalize_answer(global_right[idx], qtype, options)

        # 填空/简答题：常规选择题逻辑拿不到文本答案，走兜底提取
        if not answer and qtype in ("blank", "short"):
            answer = extract_text_answer(block)

        answer = normalize_answer(answer, qtype, options)

        if qtype == "single" and len(answer) > 1 and all(c in options for c in answer):
            qtype = "multiple"
        if qtype == "single" and len(options) == 2 and set(options) == {"A", "B"}:
            if re.search(r"(正确|错误|对|错)", " ".join(options.values())):
                qtype = "true_false"

        questions.append({
            "qtype": qtype,
            "stem": stem,
            "options": options,
            "answer": answer,
            "image_urls": extract_image_urls(block, base_url),
        })
    return questions


def fetch_work_questions(s, course, chapter, point, pre):
    params = {
        "courseid": course["courseid"],
        "workid": point["workid"],
        "jobid": "" if pre.get("jobid") is None else pre.get("jobid"),
        "needRedirect": "true",
        "knowledgeid": chapter["id"],
        "userid": state.get("account", {}).get("puid", ""),
        "ut": "s",
        "clazzId": course["clazzid"],
        "cpi": course["cpi"],
        "ktoken": pre.get("ktoken", ""),
        "enc": pre.get("enc", ""),
    }
    r = s.get(PAGE_MOBILE_EXAM, params=params, allow_redirects=True, timeout=25)
    html = BeautifulSoup(r.text, "lxml")
    page_text = html.get_text(" ", strip=True)
    if "无效的权限" in page_text:
        return [], "无权限查看"

    is_review = bool(
        html.find("em", class_="right-answer")
        or (html.title and "已批阅" in html.title.get_text())
        or "selectWorkQuestionYiPiYue" in r.url
    )
    if not is_review:
        for url in REVIEW_URLS:
            review_params = {
                "workId": point["workid"],
                "answerId": pre.get("aid", ""),
                "classId": course["clazzid"],
                "courseId": course["courseid"],
                "cpi": course["cpi"],
                "ut": "s",
                "knowledgeid": chapter["id"],
            }
            try:
                rr = s.get(url, params=review_params, allow_redirects=True, timeout=25)
                tmp = BeautifulSoup(rr.text, "lxml")
                if tmp.find("div", class_="Py-mian1"):
                    html = tmp
                    is_review = True
                    break
            except requests.RequestException:
                continue

    questions = parse_questions(html, is_review, r.url)
    questions = attach_images(s, questions, r.url)
    return questions, "已批阅回顾" if is_review else "答题页"


# --------------------------- 独立作业 / 考试 / 资料 ---------------------------

def fetch_course_tokens(s, course):
    r = web_get(
        s,
        API_COURSE_MIDDLE,
        params={
            "courseid": course["courseid"],
            "clazzid": course["clazzid"],
            "vc": 1,
            "cpi": course["cpi"],
            "ismooc2": 1,
            "v": 2,
        },
        allow_redirects=True,
    )
    text = (r.text or "") + " " + (r.url or "")
    result = {}
    patterns = {
        "workEnc": [
            r'id=["\']workEnc["\'][^>]*value=["\']([a-f0-9]{32})["\']',
            r'value=["\']([a-f0-9]{32})["\'][^>]*id=["\']workEnc["\']',
            r'workEnc\s*[:=]\s*["\']([a-f0-9]{32})["\']',
        ],
        "stuenc": [
            r'[?&]stuenc=([a-f0-9]{32})',
            r'stuenc\s*[:=]\s*["\']([a-f0-9]{32})["\']',
            r'id=["\']stuenc["\'][^>]*value=["\']([a-f0-9]{32})["\']',
        ],
        "enc": [r'[?&]enc=([a-f0-9]{32})', r'name=["\']enc["\'][^>]*value=["\']([a-f0-9]{32})["\']'],
    }
    for key, pats in patterns.items():
        for pat in pats:
            m = re.search(pat, text, re.I)
            if m:
                result[key] = m.group(1)
                break
    return result


def parse_work_list_page(html_text, course):
    soup = BeautifulSoup(html_text, "lxml")
    items = []
    for li in soup.select("li[data]"):
        data_url = li.get("data", "")
        if "workId=" not in data_url:
            continue
        query = urllib.parse.parse_qs(urllib.parse.urlparse(data_url).query)
        work_id = query.get("workId", [None])[0]
        if not work_id:
            continue
        title_node = li.select_one(".overHidden2") or li.select_one(".right-content p")
        title = strip_prefix(title_node.get_text(" ", strip=True)) if title_node else f"作业 {work_id}"
        if re.search(r"(分组任务|PBL)", title, re.I):
            continue
        status_node = li.select_one(".status")
        status = strip_prefix(status_node.get_text(" ", strip=True)) if status_node else ""
        items.append({
            "workId": work_id,
            "answerId": query.get("answerId", [query.get("workAnswerId", [""])[0]])[0],
            "enc": query.get("enc", [""])[0],
            "title": title,
            "status": status,
        })
    page_nums = []
    for a in soup.select("a[href]"):
        q = urllib.parse.parse_qs(urllib.parse.urlparse(a.get("href", "")).query)
        if "pageNum" in q and q["pageNum"][0].isdigit():
            page_nums.append(int(q["pageNum"][0]))
    for li in soup.select("#page li"):
        t = li.get_text(strip=True)
        if t.isdigit():
            page_nums.append(int(t))
    total_pages = max(page_nums) if page_nums else 1
    return items, min(total_pages, 30)


def fetch_homework_list(s, course, tokens):
    base = {
        "courseId": course["courseid"],
        "classId": course["clazzid"],
        "cpi": course["cpi"],
        "ut": "s",
        "enc": tokens.get("workEnc") or tokens.get("enc", ""),
        "t": get_dc(),
        "stuenc": tokens.get("stuenc", ""),
        "isdisplaytable": 2,
    }
    all_items = []
    for list_url in API_WORK_LIST:
        try:
            first = web_get(s, list_url, params={**base, "pageNum": 1}, referer="https://mooc1.chaoxing.com/")
            items, pages = parse_work_list_page(first.text, course)
            if not items:
                continue
            all_items = items
            for page in range(2, pages + 1):
                time.sleep(0.5)
                try:
                    r = web_get(s, list_url, params={**base, "pageNum": page}, referer=list_url)
                    more, _ = parse_work_list_page(r.text, course)
                    all_items.extend(more)
                except requests.RequestException:
                    continue
            break
        except requests.RequestException:
            continue
    seen = set()
    unique = []
    for item in all_items:
        key = str(item["workId"])
        if key not in seen:
            seen.add(key)
            unique.append(item)
    return unique


def type_from_answerinput(value):
    mapping = {"0": "single", "1": "multiple", "2": "blank", "3": "true_false", "4": "short"}
    return mapping.get(str(value), "single")


def parse_review_questions(html, base_url=""):
    soup = html if isinstance(html, BeautifulSoup) else BeautifulSoup(html, "lxml")
    questions = []
    for block in soup.find_all("div", class_="questionLi"):
        h3 = block.find("h3", class_="mark_name")
        if h3 is None:
            continue
        raw = strip_prefix(h3.get_text(" ", strip=True))
        stem = clean_title(raw)
        if not stem:
            continue
        qtype = infer_type(raw)
        type_input = block.find("input", id=re.compile(r"^answertype\d+$"))
        if qtype == "single" and type_input is not None:
            qtype = type_from_answerinput(type_input.get("value", "0"))

        options = {}
        for oi, li in enumerate(block.find_all("li", class_="workTextWrap")):
            text = strip_prefix(li.get_text(" ", strip=True))
            m = re.match(r"^([A-H])[.、:：]?\s*(.*)", text, re.I)
            key = m.group(1).upper() if m else (chr(65 + oi) if oi < 8 else "")
            value = m.group(2).strip() if m else text
            formula = li.find("img", class_="ans-formula-moudle")
            if formula is not None and formula.get("data"):
                try:
                    formula_data = json.loads(formula["data"])
                    value = formula_data.get("formula") or value
                except (ValueError, TypeError):
                    pass
            if key and value:
                options[key] = value

        answer = ""
        mark_answer = block.find("div", class_="mark_answer")
        if mark_answer is not None:
            right = mark_answer.find("span", class_="rightAnswerContent")
            if right is not None:
                answer = right.get_text(" ", strip=True)
            if not answer:
                right = mark_answer.find("em", class_="rightAnswer")
                if right is not None:
                    answer = right.get_text(" ", strip=True)
        if not answer:
            right = block.find("span", class_="rightAnswerContent")
            if right is not None:
                answer = right.get_text(" ", strip=True)
        # 填空/简答题文本答案兜底
        if not answer and qtype in ("blank", "short"):
            answer = extract_text_answer(block)
        answer = normalize_answer(answer, qtype, options)
        questions.append({
            "qtype": qtype, "stem": stem, "options": options, "answer": answer,
            "image_urls": extract_image_urls(block, base_url),
        })
    return questions


def fetch_homework_questions(s, course, work):
    params = {
        "courseId": course["courseid"],
        "classId": course["clazzid"],
        "cpi": course["cpi"],
        "workId": work["workId"],
        "answerId": work.get("answerId", ""),
        "enc": work.get("enc", ""),
    }
    r = web_get(s, API_WORK_VIEW, params=params, referer="https://mooc1.chaoxing.com/")
    doc = BeautifulSoup(r.text, "lxml")
    questions = parse_review_questions(doc, r.url)
    if not questions and doc.find("div", class_="Py-mian1"):
        questions = parse_questions(doc, True, r.url)
    if not questions:
        review_url = "https://mooc1.chaoxing.com/work/selectWorkQuestionYiPiYue"
        try:
            rr = web_get(s, review_url, params=params, referer=r.url)
            doc = BeautifulSoup(rr.text, "lxml")
            questions = parse_review_questions(doc, rr.url) or parse_questions(doc, True, rr.url)
        except requests.RequestException:
            pass
    questions = attach_images(s, questions, r.url)
    return questions, "作业回顾"


def fetch_exam_list(s, course=None):
    params = {}
    if course:
        params = {"courseId": course["courseid"], "classId": course["clazzid"], "cpi": course["cpi"]}
    try:
        r = web_get(s, API_EXAM_LIST, params=params, referer="https://mooc1.chaoxing.com/")
    except requests.RequestException:
        r = web_get(s, API_EXAM_LIST, referer="https://mooc1.chaoxing.com/")
    soup = BeautifulSoup(r.text, "lxml")
    exams = []
    for tr in soup.find_all("tr"):
        cells = [strip_prefix(td.get_text(" ", strip=True)) for td in tr.find_all(["td", "th"])]
        if len(cells) < 3:
            continue
        title = cells[1]
        if not title or title in ("名称", "考试名称"):
            continue
        href = ""
        onclick = ""
        a = tr.find("a", href=True)
        if a is not None:
            href = urllib.parse.urljoin(r.url, a["href"])
            onclick = a.get("onclick", "")
        source = href + " " + onclick
        exam_id = ""
        answer_id = ""
        m = re.search(r"examId=([^&\"'\s]+)", source, re.I)
        if m:
            exam_id = m.group(1)
        m = re.search(r"examAnswerId=([^&\"'\s]+)", source, re.I)
        if m:
            answer_id = m.group(1)
        status = " ".join(cells[4:6]) if len(cells) > 5 else " ".join(cells)
        if not exam_id and not href:
            continue
        exams.append({
            "title": title,
            "examId": exam_id,
            "examAnswerId": answer_id,
            "url": href,
            "status": status,
            "time": cells[2] if len(cells) > 2 else "",
        })
    return exams


def fetch_exam_questions(s, course, exam):
    url = ""
    if exam.get("examId") and exam.get("examAnswerId"):
        url = (
            "https://exm-mayuan-ans.chaoxing.com/exam/phone/look-detail?"
            + urllib.parse.urlencode({
                "courseId": course["courseid"],
                "classId": course["clazzid"],
                "examId": exam["examId"],
                "examAnswerId": exam["examAnswerId"],
                "protocol_v": 1,
            })
        )
    elif exam.get("url"):
        url = exam["url"]
    if not url:
        return [], "考试无可用回顾链接"
    try:
        r = web_get(s, url, referer="https://mooc1.chaoxing.com/")
    except requests.RequestException as e:
        return [], f"考试回顾请求失败：{e}"
    doc = BeautifulSoup(r.text, "lxml")
    questions = parse_questions(doc, True, r.url) or parse_review_questions(doc, r.url)
    questions = attach_images(s, questions, r.url)
    return questions, "考试回顾"


def extract_material_text(path):
    ext = path.suffix.lower()
    try:
        if ext in (".txt", ".md", ".markdown", ".csv", ".json"):
            return path.read_text(encoding="utf-8", errors="ignore")[:200000]
        if ext == ".pdf":
            from pypdf import PdfReader
            reader = PdfReader(str(path))
            return "\n".join((p.extract_text() or "") for p in reader.pages)[:200000]
        if ext in (".doc", ".docx"):
            from docx import Document
            doc = Document(str(path))
            return "\n".join(p.text for p in doc.paragraphs)[:200000]
        if ext in (".ppt", ".pptx"):
            from pptx import Presentation
            prs = Presentation(str(path))
            texts = []
            for slide in prs.slides:
                for shape in slide.shapes:
                    if getattr(shape, "has_text_frame", False):
                        texts.append(shape.text)
            return "\n".join(texts)[:200000]
    except Exception:
        return ""
    return ""


def save_material(course, name, ext, path, text):
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        "INSERT INTO materials (course, name, ext, path, text, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (course, name, ext, str(path), text, datetime.now().isoformat(timespec="seconds")),
    )
    conn.commit()
    conn.close()


def fetch_materials(s, course, tokens, max_files=80):
    saved = []
    base_dir = BASE / "data" / "materials" / safe_name(course["name"], 50)
    base_dir.mkdir(parents=True, exist_ok=True)
    seen = set()

    def walk(data_id, data_name, parent, depth):
        if len(seen) >= max_files or depth > 3:
            return
        params = {
            "courseid": course["courseid"],
            "clazzid": course["clazzid"],
            "cpi": course["cpi"],
            "ut": "s",
            "t": get_dc(),
        }
        if tokens.get("stuenc"):
            params["stuenc"] = tokens["stuenc"]
        if tokens.get("enc"):
            params["enc"] = tokens["enc"]
        if data_id:
            params.update({"dataId": data_id, "type": 1, "parent": parent})
            if data_name:
                params["dataName"] = data_name
        try:
            r = web_get(s, API_MATERIAL_LIST, params=params, referer="https://mooc2-ans.chaoxing.com/")
        except requests.RequestException:
            return
        soup = BeautifulSoup(r.text, "lxml")
        for li in soup.select("ul.dataBody_td li"):
            item_id = li.get("id") or ""
            object_id = li.get("objectid") or ""
            name = strip_prefix(li.get("dataname") or li.get("dataName") or li.get_text(" ", strip=True))
            mtype = li.get("type", "")
            if not name or item_id in seen:
                continue
            if mtype == "afolder":
                walk(item_id, name, parent + item_id + ",", depth + 1)
                continue
            if mtype == "tch-courseware":
                continue
            seen.add(item_id)
            ext = os.path.splitext(name)[1].lower() or ".bin"
            file_path = base_dir / f"{safe_name(name, 60)}{ext}"
            try:
                dr = web_get(
                    s,
                    API_MATERIAL_DOWNLOAD,
                    params={
                        "dataId": item_id,
                        "classId": course["clazzid"],
                        "cpi": course["cpi"],
                        "courseId": course["courseid"],
                        "ut": "s",
                    },
                    referer=r.url,
                    allow_redirects=True,
                )
                content = dr.content
                if len(content) < 20 or b"<html" in content[:2000].lower():
                    continue
                file_path.write_bytes(content)
                text = extract_material_text(file_path)
                save_material(course["name"], name, ext, file_path, text)
                saved.append({"name": name, "ext": ext, "textLen": len(text), "path": str(file_path)})
            except Exception:
                continue

    walk(None, None, "", 0)
    return saved


# --------------------------- 数据库 ---------------------------

def save_questions(course_name, chapter_name, questions, source):
    if not questions:
        return 0
    conn = sqlite3.connect(DB_PATH)
    now = datetime.now().isoformat(timespec="seconds")
    saved = 0
    for q in questions:
        if not q.get("stem"):
            continue
        qtype = q.get("qtype", "single")
        options = dict(q.get("options") or {})
        # 判断题常无结构化选项，补标准「正确/错误」，答案用 A/B 表示
        if qtype == "true_false" and not options:
            options = {"A": "正确", "B": "错误"}
        answer = normalize_answer(q.get("answer", ""), qtype, options)
        images = q.get("images") or q.get("image_urls") or []
        conn.execute(
            "INSERT INTO questions (course, chapter, qtype, stem, options, answer, source, created_at, images) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                course_name,
                chapter_name,
                qtype,
                q["stem"],
                json.dumps(options, ensure_ascii=False),
                answer,
                source,
                now,
                json.dumps(images, ensure_ascii=False),
            ),
        )
        saved += 1
    conn.commit()
    conn.close()
    return saved


def clear_all():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("DELETE FROM reviews")
    conn.execute("DELETE FROM spaced")
    conn.execute("DELETE FROM questions")
    conn.execute("DELETE FROM materials")
    conn.execute("DELETE FROM explanations")
    conn.commit()
    conn.close()


def clear_reviews():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("DELETE FROM reviews")
    conn.execute("DELETE FROM spaced")
    conn.commit()
    conn.close()


# --------------------------- 抓取任务 ---------------------------

_db_write_lock = threading.Lock()


def crawl_worker(course_id, chapter_ids, sources, workers=4):
    crawl.update({"running": True, "total": 0, "done": 0, "saved": 0, "logs": [], "result": None})
    sources = sources or ["chapter", "homework", "exam", "material"]
    workers = max(1, min(int(workers or 4), 8))
    cookie = state["cookie"]

    def log(msg):
        crawl["logs"].append(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}")
        if len(crawl["logs"]) > 200:
            crawl["logs"] = crawl["logs"][-200:]

    def progress():
        crawl["done"] += 1

    # 单个抓取任务：kind 决定走哪条解析链路
    def run_task(kind, payload, course_name, label):
        # 章节名/作业名作为题库里的 chapter 字段
        chapter_field = (payload[0]["name"] if kind == "chapter"
                         else payload["title"] if kind in ("homework", "exam") else "")
        s = make_session(cookie)  # 每任务独立 session，Cookie 共享
        try:
            if kind == "chapter":
                ch, point = payload
                pre = prefetch_work(s, course, ch["id"], point)
                if not pre:
                    return f"跳过：{label}（未找到附件参数）", 0
                questions, k = fetch_work_questions(s, course, ch, point, pre)
            elif kind == "homework":
                questions, k = fetch_homework_questions(s, course, payload)
            else:  # exam
                questions, k = fetch_exam_questions(s, course, payload)
            with _db_write_lock:
                n = save_questions(course_name, chapter_field, questions, k)
            return f"{label}：{k}，入库 {n} 题", n
        except Exception as e:
            return f"抓取失败：{label}（{e}）", 0
        finally:
            s.close()

    try:
        s = make_session(cookie)
        courses = state.get("courses") or fetch_courses(s)
        course = next((c for c in courses if str(c["courseid"]) == str(course_id)), None)
        if not course:
            raise ValueError("找不到该课程，请重新连接")
        course_name = course["name"]

        tokens = {}
        if "homework" in sources or "material" in sources:
            try:
                tokens = fetch_course_tokens(s, course)
                log(f"课程令牌：{', '.join(k + '=已获取' for k in tokens) or '未获取到'}")
            except Exception as e:
                log(f"课程令牌获取失败：{e}")

        # 先串行收集任务清单（列表本身也要发请求，但每类只一次）
        work_items = []
        if "chapter" in sources:
            chapters = fetch_chapters(s, course)
            if chapter_ids:
                chapters = [c for c in chapters if str(c["id"]) in {str(i) for i in chapter_ids}]
            for ch in chapters:
                try:
                    for p in fetch_work_points(s, course, ch["id"]):
                        work_items.append(("chapter", (ch, p), f"{ch['name']} / {p['workid']}"))
                except requests.RequestException as e:
                    log(f"章节《{ch['name']}》任务点获取失败：{e}")
            log(f"章节测验：发现 {sum(1 for w in work_items if w[0]=='chapter')} 个任务点")
        if "homework" in sources:
            try:
                works = fetch_homework_list(s, course, tokens)
                log(f"独立作业：发现 {len(works)} 份")
                for w in works:
                    work_items.append(("homework", w, f"作业《{w['title']}》"))
            except Exception as e:
                log(f"作业列表抓取失败：{e}")
        if "exam" in sources:
            try:
                exams = fetch_exam_list(s, course)
                log(f"考试：发现 {len(exams)} 场（仅尝试可回顾的）")
                for e in exams:
                    work_items.append(("exam", e, f"考试《{e['title']}》"))
            except Exception as e:
                log(f"考试列表抓取失败：{e}")
        s.close()

        material_total = 0
        if "material" in sources:
            try:
                sm = make_session(cookie)
                files = fetch_materials(sm, course, tokens)
                sm.close()
                material_total = len(files)
                log(f"资料：保存 {material_total} 个文件，其中可提取文本 "
                    f"{sum(1 for f in files if f['textLen'] > 0)} 个")
                for f in files[:20]:
                    log(f"资料：{f['name']}（{f['ext']}，文本 {f['textLen']} 字）")
            except Exception as e:
                log(f"资料抓取失败：{e}")

        crawl["total"] = len(work_items) + material_total
        crawl["done"] = material_total
        log(f"开始抓取 {len(work_items)} 项任务，并发 {workers}" if workers > 1 else f"开始抓取 {len(work_items)} 项任务（串行）")

        saved_total = 0
        if workers == 1:
            for kind, payload, label in work_items:
                msg, n = run_task(kind, payload, course_name, label)
                saved_total += n
                log(msg)
                progress()
        else:
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futures = {pool.submit(run_task, kind, payload, course_name, label): label
                           for kind, payload, label in work_items}
                for fut in as_completed(futures):
                    try:
                        msg, n = fut.result()
                        saved_total += n
                        log(msg)
                    except Exception as e:
                        log(f"抓取失败：{futures[fut]}（{e}）")
                    progress()

        crawl["saved"] = saved_total
        crawl["result"] = f"完成：新增 {saved_total} 题，保存资料 {material_total} 个文件"
        log(crawl["result"])
    except Exception as e:
        crawl["result"] = f"失败：{e}"
        log(crawl["result"])
    finally:
        crawl["running"] = False


# --------------------------- RAG：题库向量检索 ---------------------------
# 零依赖实现：中文字符 unigram+bigram / 英文数字词，TF-IDF 余弦相似度。
# 向量与 IDF 落 SQLite，签名变化时自动增量重建；无需向量库、无需联网、exe 体积不变。

rag_cache = {
    "sig": "",
    "idf": {},
    "docs": {},
    "vecs": {},
    "count": 0,
    "built_at": "",
    "error": "",
}
rag_lock = threading.RLock()
RAG_ENGINE = "local-tfidf-char-ngram-v1"
_RAG_CJK = re.compile(r"[\u4e00-\u9fff]+")
_RAG_WORD = re.compile(r"[a-zA-Z0-9]+")
_RAG_STOP_CHARS = set("的了是在和与不有也都很就而及或为对中个我你他这那之其上到说以被把从")
_RAG_STOP_WORDS = {"the", "and", "for", "with", "that", "this", "from", "are", "not"}


def rag_tokens(text):
    text = html_lib.unescape(str(text or ""))
    text = re.sub(r"<[^>]+>", " ", text)
    tokens = []
    for run in _RAG_CJK.findall(text):
        clean = [ch for ch in run if ch not in _RAG_STOP_CHARS]
        tokens.extend(clean)
        tokens.extend(clean[i] + clean[i + 1] for i in range(len(clean) - 1))
    for word in _RAG_WORD.findall(text.lower()):
        if len(word) >= 2 and word not in _RAG_STOP_WORDS:
            tokens.append(word)
    return tokens


def rag_build_index(force=False):
    """确保题库向量索引与当前题库一致。返回 (是否重建, 题目数)。"""
    with rag_lock:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT q.id, q.course, q.chapter, q.qtype, q.stem, q.options, q.answer, q.source, "
            "q.images, (SELECT COUNT(*) FROM reviews r WHERE r.question_id = q.id) AS answered_count "
            "FROM questions q ORDER BY q.id"
        ).fetchall()
        sig_src = "|".join(f"{r['id']}:{r['stem']}:{r['options']}:{r['answer']}" for r in rows)
        sig = md5(sig_src.encode("utf-8", "replace")).hexdigest()
        if not force and sig == rag_cache["sig"] and rag_cache["vecs"]:
            conn.close()
            return False, len(rows)

        docs = {}
        df = Counter()
        for r in rows:
            try:
                opts = json.loads(r["options"] or "{}")
            except (ValueError, TypeError):
                opts = {}
            text = (r["stem"] or "") + " " + " ".join(str(v) for v in opts.values() if v)
            tf = Counter(rag_tokens(text))
            docs[r["id"]] = {"tf": tf, "row": dict(r)}
            df.update(tf.keys())
        total = len(rows)
        idf = {t: math.log((1 + total) / (1 + d)) + 1 for t, d in df.items()}
        vecs = {}
        for qid, item in docs.items():
            vec = {t: (1 + math.log(c)) * idf[t] for t, c in item["tf"].items() if t in idf}
            norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
            vecs[qid] = {t: v / norm for t, v in vec.items()}

        now = datetime.now().isoformat(timespec="seconds")
        conn.execute("DELETE FROM rag_index")
        conn.executemany(
            "INSERT INTO rag_index (question_id, vector, updated_at) VALUES (?, ?, ?)",
            [(qid, json.dumps(v, ensure_ascii=False), now) for qid, v in vecs.items()],
        )
        conn.execute("INSERT OR REPLACE INTO rag_meta (key, value) VALUES ('sig', ?)", (sig,))
        conn.execute("INSERT OR REPLACE INTO rag_meta (key, value) VALUES ('idf', ?)",
                     (json.dumps(idf, ensure_ascii=False),))
        conn.execute("INSERT OR REPLACE INTO rag_meta (key, value) VALUES ('built_at', ?)", (now,))
        conn.execute("INSERT OR REPLACE INTO rag_meta (key, value) VALUES ('count', ?)", (str(total),))
        conn.commit()
        conn.close()
        rag_cache.update({"sig": sig, "idf": idf, "docs": docs, "vecs": vecs,
                          "count": total, "built_at": now, "error": ""})
        return True, total


def rag_search(query, limit=20, course="", qtype="", exclude=None):
    """语义检索：返回 [(score, row_dict), ...]。"""
    try:
        rag_build_index()
    except Exception as e:
        rag_cache["error"] = str(e)
        return []
    tokens = rag_tokens(query)
    if not tokens or not rag_cache["vecs"]:
        return []
    qtf = Counter(tokens)
    qvec = {t: (1 + math.log(c)) * rag_cache["idf"].get(t, 1.0) for t, c in qtf.items()}
    norm = math.sqrt(sum(v * v for v in qvec.values())) or 1.0
    qvec = {t: v / norm for t, v in qvec.items()}
    exclude = exclude or set()
    hits = []
    seen_stems = set()
    for qid, vec in rag_cache["vecs"].items():
        if qid in exclude:
            continue
        row = rag_cache["docs"][qid]["row"]
        if course and row["course"] != course:
            continue
        if qtype and row["qtype"] != qtype:
            continue
        key = re.sub(r"\s+", "", row["stem"] or "")
        if key in seen_stems:
            continue
        score = sum(w * vec.get(t, 0.0) for t, w in qvec.items())
        if score > 0:
            seen_stems.add(key)
            hits.append((score, row))
    hits.sort(key=lambda x: -x[0])
    return hits[: max(1, min(int(limit or 20), 200))]


def rag_item(score, row):
    try:
        options = json.loads(row.get("options") or "{}")
    except (ValueError, TypeError):
        options = {}
    try:
        images = json.loads(row.get("images") or "[]")
    except (ValueError, TypeError):
        images = []
    return {
        "id": row["id"],
        "score": round(score, 4),
        "course": row["course"],
        "chapter": row["chapter"],
        "type": row["qtype"],
        "stem": row["stem"],
        "options": options,
        "answer": row.get("answer") or "",
        "hasAnswer": bool(row.get("answer")),
        "source": row["source"],
        "images": images,
        "answeredCount": row.get("answered_count") or 0,
    }


@app.route("/api/rag/status")
def api_rag_status():
    try:
        rag_build_index()
    except Exception as e:
        rag_cache["error"] = str(e)
    return jsonify({
        "ok": True,
        "engine": RAG_ENGINE,
        "indexed": len(rag_cache["vecs"]),
        "total": rag_cache["count"],
        "builtAt": rag_cache["built_at"],
        "error": rag_cache["error"],
        "llmConfigured": bool(llm_config["base"] and llm_config["key"]),
    })


@app.route("/api/rag/rebuild", methods=["POST"])
def api_rag_rebuild():
    try:
        rebuilt, total = rag_build_index(force=True)
        return jsonify({"ok": True, "rebuilt": rebuilt, "indexed": len(rag_cache["vecs"]), "total": total})
    except Exception as e:
        rag_cache["error"] = str(e)
        return jsonify({"ok": False, "msg": str(e)}), 500


@app.route("/api/rag/search")
def api_rag_search():
    q = (request.args.get("q") or "").strip()
    if not q:
        return jsonify({"ok": True, "results": []})
    limit = min(int(request.args.get("limit", 20)), 100)
    course = (request.args.get("course") or "").strip()
    qtype = (request.args.get("qtype") or "").strip()
    hits = rag_search(q, limit=limit, course=course, qtype=qtype)
    return jsonify({"ok": True, "query": q, "count": len(hits),
                    "results": [rag_item(s, r) for s, r in hits]})


@app.route("/api/rag/similar/<int:qid>")
def api_rag_similar(qid):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT stem, course, qtype FROM questions WHERE id = ?", (qid,)).fetchone()
    conn.close()
    if row is None:
        return jsonify({"ok": False, "msg": "题目不存在"}), 404
    hits = rag_search(row["stem"], limit=10, course=row["course"], exclude={qid})
    return jsonify({"ok": True, "results": [rag_item(s, r) for s, r in hits]})


# --------------------------- RAG：Agent 式智能组卷 ---------------------------
# 让模型以 Function Calling 的形式输出检索计划（多个检索词 + 过滤器），
# 再对题库做多路召回、去重、难度加权排序，最终生成一份试卷。
# 未配置大模型时自动降级为本地查询扩展，功能仍可用。

RAG_PLAN_TOOL = {
    "type": "function",
    "function": {
        "name": "build_search_plan",
        "description": "把复习主题转换成题库检索计划，输出多组检索词和筛选条件",
        "parameters": {
            "type": "object",
            "properties": {
                "queries": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "3~6 组检索词，覆盖主题的核心概念、同义表述和常见考法",
                },
                "qtype": {
                    "type": "string",
                    "enum": ["", "single", "multiple", "true_false", "blank", "short"],
                    "description": "题型筛选，留空表示不限",
                },
                "difficulty": {
                    "type": "string",
                    "enum": ["", "easy", "medium", "hard"],
                    "description": "难度偏好，留空表示不限",
                },
                "reason": {"type": "string", "description": "一句话说明为什么这样拆检索词"},
            },
            "required": ["queries"],
        },
    },
}


def local_search_plan(topic):
    """无大模型时的本地查询扩展：原词 + 同义考法 + 拆词。"""
    topic = (topic or "").strip()
    queries = []
    for suffix in ("", " 定义", " 概念", " 特点", " 作用", " 区别"):
        cand = (topic + suffix).strip()
        if cand and cand not in queries:
            queries.append(cand)
    toks = [t for t in rag_tokens(topic) if len(t) >= 2]
    for t in toks[:4]:
        if t not in queries:
            queries.append(t)
    return {
        "queries": queries[:6],
        "qtype": "",
        "difficulty": "",
        "reason": "本地关键词扩展（未配置大模型，使用同义考法与拆词）",
        "source": "local",
    }


def llm_search_plan(topic, course, count):
    """调用 OpenAI 兼容 Function Calling，让模型输出检索计划。"""
    if not llm_config["base"] or not llm_config["key"]:
        raise ValueError("未配置大模型")
    url = llm_config["base"] + "/chat/completions"
    headers = {
        "Content-Type": "application/json",
        "Authorization": "Bearer " + llm_config["key"],
    }
    prompt = (
        f"复习主题：{topic}\n课程：{course or '不限'}\n计划题数：{count}\n"
        "请调用 build_search_plan 工具，给出覆盖该主题的多路检索词。"
    )
    payload = {
        "model": llm_config["model"] or "gpt-4o-mini",
        "messages": [
            {"role": "system", "content": "你是复习规划助手，善于把一个知识点拆成适合题库检索的多个角度。"},
            {"role": "user", "content": prompt},
        ],
        "tools": [RAG_PLAN_TOOL],
        "tool_choice": {"type": "function", "function": {"name": "build_search_plan"}},
        "temperature": 0.3,
    }
    r = requests.post(url, headers=headers, json=payload, timeout=90)
    r.raise_for_status()
    msg = r.json()["choices"][0]["message"]
    call = (msg.get("tool_calls") or [{}])[0]
    args = call.get("function", {}).get("arguments") or msg.get("content") or "{}"
    data = json.loads(args) if isinstance(args, str) else args
    queries = [str(x).strip() for x in (data.get("queries") or []) if str(x).strip()]
    if not queries:
        raise ValueError("模型没有给出检索词")
    return {
        "queries": queries[:6],
        "qtype": (data.get("qtype") or "").strip(),
        "difficulty": (data.get("difficulty") or "").strip(),
        "reason": (data.get("reason") or "").strip() or "模型拆解的检索角度",
        "source": "llm",
    }


def rag_difficulty(row):
    """本地难度估计：题干长度 + 选项数 + 题型。返回 0 易 / 1 中 / 2 难。"""
    stem_len = len(row.get("stem") or "")
    try:
        opt_count = len(json.loads(row.get("options") or "{}"))
    except (ValueError, TypeError):
        opt_count = 0
    score = 0
    if stem_len > 90:
        score += 2
    elif stem_len > 45:
        score += 1
    if row.get("qtype") in ("multiple", "short", "blank"):
        score += 1
    if opt_count >= 5:
        score += 1
    return 2 if score >= 3 else (1 if score >= 1 else 0)


@app.route("/api/rag/paper", methods=["POST"])
def api_rag_paper():
    data = request.get_json() or {}
    topic = (data.get("topic") or "").strip()
    if not topic:
        return jsonify({"ok": False, "msg": "请输入复习主题"}), 400
    course = (data.get("course") or "").strip()
    count = max(1, min(int(data.get("count") or 10), 50))
    qtype = (data.get("qtype") or "").strip()
    difficulty = (data.get("difficulty") or "").strip()
    avoid_done = bool(data.get("avoidDone"))

    warnings = []
    try:
        plan = llm_search_plan(topic, course, count)
    except Exception as e:
        warnings.append(f"大模型规划失败，已降级本地扩展：{e}")
        plan = local_search_plan(topic)
    if qtype:
        plan["qtype"] = qtype
    if difficulty:
        plan["difficulty"] = difficulty

    # 多路召回：同一题被多个检索词命中时取最高分并加权，避免榜单被单一角度垄断
    fused = {}
    for query in plan["queries"]:
        for score, row in rag_search(query, limit=count * 3, course=course, qtype=plan["qtype"]):
            qid = row["id"]
            if avoid_done and row.get("answered_count"):
                continue
            prev = fused.get(qid)
            if prev is None or score > prev[0]:
                fused[qid] = (score, row)
    if not fused:
        return jsonify({"ok": True, "questions": [], "plan": plan,
                        "warnings": warnings, "msg": "没有找到相关题目"})

    ranked = []
    for qid, (score, row) in fused.items():
        d = rag_difficulty(row)
        want = {"easy": 0, "medium": 1, "hard": 2}.get(plan["difficulty"])
        adj = score + (0.08 if want is not None and d == want else 0.0)
        ranked.append((adj, score, d, row))
    ranked.sort(key=lambda x: -x[0])

    questions = []
    for adj, score, d, row in ranked[:count]:
        item = rag_item(score, row)
        item["difficulty"] = ["easy", "medium", "hard"][d]
        questions.append(item)
    return jsonify({
        "ok": True,
        "questions": questions,
        "plan": plan,
        "warnings": warnings,
        "count": len(questions),
        "model": llm_config["model"] if plan["source"] == "llm" else None,
    })


# --------------------------- Web 路由 ---------------------------

@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/status")
def api_status():
    return jsonify({
        "connected": state["session"] is not None,
        "account": state["account"],
        "courseCount": len(state["courses"]) if state["courses"] else 0,
    })


@app.route("/api/login", methods=["POST"])
def api_login():
    cookie = (request.get_json() or {}).get("cookie", "").strip()
    if not cookie:
        return jsonify({"ok": False, "msg": "请先粘贴 Cookie"}), 400
    try:
        s = make_session(cookie)
        account = verify_login(s)
        courses = fetch_courses(s)
    except Exception as e:
        return jsonify({"ok": False, "msg": f"连接失败：{e}"}), 400
    state.update({"cookie": cookie, "session": s, "account": account, "courses": courses})
    return jsonify({"ok": True, "account": account, "courseCount": len(courses)})


def cookie_capture_worker():
    """弹出系统浏览器让用户登录，登录后自动收集学习通 Cookie 并连接。"""
    pw = None
    browser = None
    try:
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            capture.update({"status": "failed", "msg": "缺少浏览器组件，请重新下载本程序"})
            return
        pw = sync_playwright().start()
        last_err = None
        for channel in ("msedge", "chrome"):
            try:
                browser = pw.chromium.launch(
                    channel=channel, headless=False, args=["--no-sandbox"]
                )
                break
            except Exception as e:
                last_err = e
        if browser is None:
            raise RuntimeError(f"找不到 Edge 或 Chrome 浏览器（{last_err}）")

        context = browser.new_context()
        page = context.new_page()
        page.goto("https://i.chaoxing.com", timeout=30000)
        capture.update({
            "status": "waiting",
            "msg": "请在弹出的浏览器里登录学习通，登录成功后这里会自动连上",
        })

        deadline = time.time() + 300  # 5 分钟
        while time.time() < deadline:
            if capture["cancel_requested"]:
                capture.update({"status": "cancelled", "msg": "已取消"})
                return
            if not browser.is_connected():
                capture.update({"status": "cancelled", "msg": "浏览器已关闭"})
                return
            try:
                cookies = context.cookies()
            except Exception:
                capture.update({"status": "cancelled", "msg": "浏览器已关闭"})
                return

            jar = {}
            for c in cookies:
                if "chaoxing.com" in (c.get("domain") or ""):
                    jar[c["name"]] = c["value"]
            # _uid 是最可靠的登录标志；部分场景只有 fid + vc3
            if "_uid" in jar or ("fid" in jar and "vc3" in jar):
                cookie_str = "; ".join(f"{k}={v}" for k, v in jar.items() if v)
                s = make_session(cookie_str)
                account = verify_login(s)
                courses = fetch_courses(s)
                state.update({
                    "cookie": cookie_str,
                    "session": s,
                    "account": account,
                    "courses": courses,
                })
                capture.update({"status": "success", "msg": "登录成功，已自动连接"})
                time.sleep(2)  # 留时间让用户看到浏览器里的成功状态
                return
            time.sleep(1)
        else:
            capture.update({
                "status": "failed",
                "msg": "等待超时（5 分钟）。可以重试，或改用手动粘贴 Cookie",
            })
    except Exception as e:
        capture.update({"status": "failed", "msg": f"出错了：{e}"})
    finally:
        if browser is not None:
            try:
                browser.close()
            except Exception:
                pass
        if pw is not None:
            try:
                pw.stop()
            except Exception:
                pass
        capture["running"] = False
        capture["cancel_requested"] = False


@app.route("/api/cookie/capture", methods=["POST"])
def api_cookie_capture():
    if capture["running"]:
        return jsonify({"ok": False, "msg": "已经在等待登录了"})
    capture.update({
        "running": True,
        "status": "opening",
        "msg": "正在打开浏览器…",
        "cancel_requested": False,
    })
    threading.Thread(target=cookie_capture_worker, daemon=True).start()
    return jsonify({"ok": True})


@app.route("/api/cookie/capture/status")
def api_cookie_capture_status():
    data = {k: capture[k] for k in ("running", "status", "msg")}
    if capture["status"] == "success":
        data["account"] = state["account"]
        data["courseCount"] = len(state["courses"]) if state["courses"] else 0
    return jsonify(data)


@app.route("/api/cookie/capture/cancel", methods=["POST"])
def api_cookie_capture_cancel():
    if capture["running"]:
        capture.update({"cancel_requested": True, "msg": "正在取消…"})
    return jsonify({"ok": True})


@app.route("/api/logout", methods=["POST"])
def api_logout():
    state.update({"cookie": "", "session": None, "account": None, "courses": None})
    return jsonify({"ok": True})


@app.route("/api/courses")
def api_courses():
    if state["session"] is None:
        return jsonify({"ok": False, "msg": "请先连接学习通"}), 401
    try:
        state["courses"] = fetch_courses(state["session"])
        return jsonify({"ok": True, "courses": state["courses"]})
    except Exception as e:
        return jsonify({"ok": False, "msg": str(e)}), 400


@app.route("/api/chapters/<course_id>")
def api_chapters(course_id):
    if state["session"] is None:
        return jsonify({"ok": False, "msg": "请先连接学习通"}), 401
    courses = state["courses"] or fetch_courses(state["session"])
    course = next((c for c in courses if str(c["courseid"]) == str(course_id)), None)
    if not course:
        return jsonify({"ok": False, "msg": "课程不存在"}), 404
    try:
        return jsonify({"ok": True, "chapters": fetch_chapters(state["session"], course)})
    except Exception as e:
        return jsonify({"ok": False, "msg": str(e)}), 400


@app.route("/api/crawl/start", methods=["POST"])
def api_crawl_start():
    if state["session"] is None:
        return jsonify({"ok": False, "msg": "请先连接学习通"}), 401
    if crawl["running"]:
        return jsonify({"ok": False, "msg": "已有抓取任务在运行"}), 409
    data = request.get_json() or {}
    course_id = data.get("courseId")
    chapter_ids = data.get("chapterIds") or []
    sources = data.get("sources") or ["chapter", "homework", "exam", "material"]
    try:
        workers = int(data.get("workers", 4))
    except (ValueError, TypeError):
        workers = 4
    if not course_id:
        return jsonify({"ok": False, "msg": "请选择课程"}), 400
    t = threading.Thread(target=crawl_worker, args=(course_id, chapter_ids, sources, workers), daemon=True)
    t.start()
    return jsonify({"ok": True})


@app.route("/api/crawl/status")
def api_crawl_status():
    return jsonify({
        "running": crawl["running"],
        "total": crawl["total"],
        "done": crawl["done"],
        "saved": crawl["saved"],
        "logs": crawl["logs"][-60:],
        "result": crawl["result"],
    })


@app.route("/api/stats")
def api_stats():
    conn = sqlite3.connect(DB_PATH)
    total = conn.execute("SELECT COUNT(*) FROM questions").fetchone()[0]
    with_answer = conn.execute("SELECT COUNT(*) FROM questions WHERE answer <> ''").fetchone()[0]
    done = conn.execute("SELECT COUNT(DISTINCT question_id) FROM reviews").fetchone()[0]
    wrong = conn.execute("SELECT COUNT(DISTINCT question_id) FROM reviews WHERE correct = 0").fetchone()[0]
    materials = conn.execute("SELECT COUNT(*) FROM materials").fetchone()[0]
    today = today_str()
    due = conn.execute(
        "SELECT COUNT(*) FROM spaced WHERE due_date <= ? AND level < ?",
        (today, MASTERED_LEVEL),
    ).fetchone()[0]
    learning = conn.execute(
        "SELECT COUNT(*) FROM spaced WHERE level < ?", (MASTERED_LEVEL,)
    ).fetchone()[0]
    mastered = conn.execute(
        "SELECT COUNT(*) FROM spaced WHERE level >= ?", (MASTERED_LEVEL,)
    ).fetchone()[0]
    by_course = conn.execute(
        "SELECT course, COUNT(*) FROM questions GROUP BY course ORDER BY COUNT(*) DESC"
    ).fetchall()
    conn.close()
    return jsonify({
        "total": total,
        "withAnswer": with_answer,
        "done": done,
        "wrong": wrong,
        "materials": materials,
        "due": due,
        "learning": learning,
        "mastered": mastered,
        "today": today,
        "byCourse": [{"course": c, "count": n} for c, n in by_course],
    })


@app.route("/api/materials")
def api_materials():
    course = request.args.get("course", "")
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    if course:
        rows = conn.execute(
            "SELECT id, course, name, ext, path, length(text) AS text_len, created_at "
            "FROM materials WHERE course = ? ORDER BY id DESC", (course,)
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT id, course, name, ext, path, length(text) AS text_len, created_at "
            "FROM materials ORDER BY id DESC"
        ).fetchall()
    conn.close()
    return jsonify({"ok": True, "materials": [dict(r) for r in rows]})


@app.route("/api/llm/config")
def api_llm_config_get():
    """读取当前模型配置（不返回 API Key 明文）。"""
    configured = bool(llm_config["base"] and llm_config["key"])
    return jsonify({
        "ok": True,
        "configured": configured,
        "base": llm_config["base"],
        "model": llm_config["model"],
        "keySet": bool(llm_config["key"]),
    })


@app.route("/api/llm/config", methods=["POST"])
def api_llm_config():
    data = request.get_json() or {}
    key = (data.get("key") or "").strip()
    if not key and data.get("keepKey") and llm_config.get("key"):
        key = llm_config["key"]  # 留空表示沿用已保存的 Key
    llm_config.update({
        "base": (data.get("base") or "").strip().rstrip("/"),
        "key": key,
        "model": (data.get("model") or "").strip(),
    })
    configured = bool(llm_config["base"] and llm_config["key"])
    return jsonify({"ok": True, "configured": configured, "model": llm_config["model"]})


LLM_PROMPT = """你是题库解析助手。请把下面的课程资料文本转成练习题。
只输出 JSON，不要 markdown 代码块，不要解释：
{"questions":[{"text":"题干","type":"SINGLE_CHOICE","options":["A选项","B选项"],"correctIndices":[0]}]}
type 只能是 SINGLE_CHOICE、MULTIPLE_CHOICE、TRUE_FALSE、FILL_BLANK、SHORT_ANSWER。
TRUE_FALSE 的 options 固定为 ["正确","错误"]。FILL_BLANK / SHORT_ANSWER 的 options 放答案文本。
correctIndices 是正确答案在 options 中的下标，从 0 开始。
题目必须来自给定资料，不要编造。找不到足够信息就少出题。最多出 12 题。

资料文本：
"""


def call_llm_for_questions(text):
    if not llm_config["base"] or not llm_config["key"]:
        raise ValueError("请先在资料页配置大模型接口")
    url = llm_config["base"] + "/chat/completions"
    headers = {
        "Content-Type": "application/json",
        "Authorization": "Bearer " + llm_config["key"],
    }
    payload = {
        "model": llm_config["model"] or "gpt-4o-mini",
        "messages": [
            {"role": "system", "content": "你只输出合法 JSON。"},
            {"role": "user", "content": LLM_PROMPT + text[:12000]},
        ],
        "temperature": 0.2,
    }
    r = requests.post(url, headers=headers, json=payload, timeout=180)
    r.raise_for_status()
    content = r.json()["choices"][0]["message"]["content"]
    m = re.search(r"\{.*\}", content, re.S)
    if not m:
        raise ValueError("大模型未返回 JSON")
    data = json.loads(m.group(0))
    return data.get("questions", [])


def llm_question_to_internal(item):
    qtype_map = {
        "SINGLE_CHOICE": "single",
        "MULTIPLE_CHOICE": "multiple",
        "TRUE_FALSE": "true_false",
        "FILL_BLANK": "blank",
        "SHORT_ANSWER": "short",
    }
    qtype = qtype_map.get(item.get("type", "SINGLE_CHOICE"), "single")
    options = [str(x).strip() for x in (item.get("options") or []) if str(x).strip()]
    indices = [int(i) for i in (item.get("correctIndices") or []) if str(i).isdigit()]
    if qtype == "true_false" and not options:
        options = ["正确", "错误"]
    option_map = {chr(65 + i): v for i, v in enumerate(options)}
    answer = "".join(sorted({chr(65 + i) for i in indices if 0 <= i < len(options)}))
    return {
        "qtype": qtype,
        "stem": str(item.get("text") or "").strip(),
        "options": option_map,
        "answer": answer,
    }


@app.route("/api/materials/generate", methods=["POST"])
def api_materials_generate():
    data = request.get_json() or {}
    course = (data.get("course") or "").strip()
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    if course:
        rows = conn.execute(
            "SELECT course, name, text FROM materials WHERE course = ? AND length(text) > 100", (course,)
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT course, name, text FROM materials WHERE length(text) > 100"
        ).fetchall()
    conn.close()
    if not rows:
        return jsonify({"ok": False, "msg": "没有可用于出题的资料文本"}), 400
    total = 0
    errors = []
    for row in rows[:30]:
        try:
            items = call_llm_for_questions(row["text"])
            converted = [llm_question_to_internal(i) for i in items]
            total += save_questions(row["course"], row["name"], converted, "资料生成")
        except Exception as e:
            errors.append(f"{row['name']}: {e}")
    return jsonify({"ok": True, "saved": total, "errors": errors[:5]})


@app.route("/api/questions")
def api_questions():
    course = request.args.get("course", "")
    chapter = request.args.get("chapter", "")
    wrong_only = request.args.get("wrongOnly") == "1"
    only_undone = request.args.get("onlyUndone") == "1"
    due_only = request.args.get("due") == "1"
    limit = min(int(request.args.get("limit", 30)), 200)

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    sql = (
        "SELECT q.*, "
        "(SELECT COUNT(*) FROM reviews r WHERE r.question_id = q.id) AS answered_count, "
        "(SELECT MAX(r.reviewed_at) FROM reviews r WHERE r.question_id = q.id) AS last_reviewed, "
        "(SELECT s.due_date FROM spaced s WHERE s.question_id = q.id) AS due_date, "
        "(SELECT s.level FROM spaced s WHERE s.question_id = q.id) AS spaced_level "
        "FROM questions q"
    )
    params = []
    conditions = []
    if wrong_only:
        conditions.append("EXISTS (SELECT 1 FROM reviews r WHERE r.question_id = q.id AND r.correct = 0)")
    if only_undone:
        conditions.append("NOT EXISTS (SELECT 1 FROM reviews r WHERE r.question_id = q.id)")
    if due_only:
        conditions.append(
            "EXISTS (SELECT 1 FROM spaced s WHERE s.question_id = q.id "
            "AND s.due_date <= ? AND s.level < ?)"
        )
        params.extend([today_str(), MASTERED_LEVEL])
    if course:
        conditions.append("q.course = ?")
        params.append(course)
    if chapter:
        conditions.append("q.chapter = ?")
        params.append(chapter)
    if conditions:
        sql += " WHERE " + " AND ".join(conditions)
    sql += " ORDER BY RANDOM() LIMIT ?"
    params.append(limit)
    rows = conn.execute(sql, params).fetchall()
    conn.close()

    items = []
    for r in rows:
        items.append({
            "id": r["id"],
            "course": r["course"],
            "chapter": r["chapter"],
            "type": r["qtype"],
            "stem": r["stem"],
            "options": json.loads(r["options"] or "{}"),
            "hasAnswer": bool(r["answer"]),
            "images": json.loads(r["images"] or "[]") if "images" in r.keys() else [],
            "answeredCount": r["answered_count"] if "answered_count" in r.keys() else 0,
            "lastReviewed": r["last_reviewed"] if "last_reviewed" in r.keys() else None,
            "dueDate": r["due_date"] if "due_date" in r.keys() else None,
            "level": r["spaced_level"] if "spaced_level" in r.keys() else None,
        })
    return jsonify({"ok": True, "questions": items})


# --------------------------- 题库管理（手动编辑） ---------------------------

def _question_row(row):
    """把 questions 表的一行转成前端可编辑的完整结构。"""
    return {
        "id": row["id"],
        "course": row["course"],
        "chapter": row["chapter"],
        "type": row["qtype"],
        "stem": row["stem"],
        "options": json.loads(row["options"] or "{}"),
        "answer": row["answer"],
        "source": row["source"],
        "images": json.loads(row["images"] or "[]") if "images" in row.keys() else [],
        "createdAt": row["created_at"],
        "answeredCount": row["answered_count"] if "answered_count" in row.keys() else 0,
    }


@app.route("/api/bank/questions")
def api_bank_questions():
    """题库浏览：分页 + 搜索 + 筛选（供手动编辑用）。"""
    page = max(1, int(request.args.get("page", 1)))
    size = min(100, max(1, int(request.args.get("size", 20))))
    search = (request.args.get("search") or "").strip()
    course = (request.args.get("course") or "").strip()
    qtype = (request.args.get("qtype") or "").strip()
    no_answer = request.args.get("noAnswer") == "1"

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    base = (
        "FROM questions q WHERE 1=1"
    )
    params = []
    if search:
        base += " AND (q.stem LIKE ? OR q.options LIKE ? OR q.answer LIKE ?)"
        kw = f"%{search}%"
        params += [kw, kw, kw]
    if course:
        base += " AND q.course = ?"
        params.append(course)
    if qtype:
        base += " AND q.qtype = ?"
        params.append(qtype)
    if no_answer:
        base += " AND (q.answer IS NULL OR q.answer = '')"

    total = conn.execute("SELECT COUNT(*) " + base, params).fetchone()[0]
    sql = (
        "SELECT q.*, (SELECT COUNT(*) FROM reviews r WHERE r.question_id = q.id) AS answered_count "
        + base + " ORDER BY q.id DESC LIMIT ? OFFSET ?"
    )
    rows = conn.execute(sql, params + [size, (page - 1) * size]).fetchall()
    conn.close()
    return jsonify({
        "ok": True,
        "total": total,
        "page": page,
        "size": size,
        "pages": max(1, (total + size - 1) // size),
        "questions": [_question_row(r) for r in rows],
    })


def _parse_editable_payload(data, partial=False):
    """校验并规范化编辑表单，返回可直接写库的字段。"""
    allowed_types = {"single", "multiple", "true_false", "blank", "short"}
    fields = {}
    if not partial or "qtype" in data:
        qtype = str(data.get("qtype") or "").strip()
        if qtype not in allowed_types:
            raise ValueError("题型不合法")
        fields["qtype"] = qtype
    if not partial or "stem" in data:
        stem = str(data.get("stem") or "").strip()
        if not stem:
            raise ValueError("题干不能为空")
        fields["stem"] = stem
    if not partial or "options" in data:
        raw = data.get("options") or {}
        if isinstance(raw, list):
            raw = {chr(65 + i): str(v).strip() for i, v in enumerate(raw) if str(v).strip()}
        if not isinstance(raw, dict):
            raise ValueError("选项格式不合法")
        options = {}
        for k, v in raw.items():
            key = str(k).strip().upper()[:1]
            val = str(v).strip()
            if key and val:
                options[key] = val
        fields["options"] = json.dumps(options, ensure_ascii=False)
    if not partial or "answer" in data:
        fields["answer"] = str(data.get("answer") or "").strip().upper()
    if "course" in data:
        fields["course"] = str(data.get("course") or "").strip() or "手动添加"
    if "chapter" in data:
        fields["chapter"] = str(data.get("chapter") or "").strip() or "未分类"
    return fields


@app.route("/api/bank/question/<int:qid>")
def api_bank_get(qid):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    row = conn.execute(
        "SELECT q.*, (SELECT COUNT(*) FROM reviews r WHERE r.question_id = q.id) AS answered_count "
        "FROM questions q WHERE q.id = ?", (qid,)
    ).fetchone()
    conn.close()
    if not row:
        return jsonify({"ok": False, "msg": "题目不存在"}), 404
    return jsonify({"ok": True, "question": _question_row(row)})


@app.route("/api/bank/question", methods=["POST"])
def api_bank_add():
    data = request.get_json() or {}
    try:
        f = _parse_editable_payload(data)
    except ValueError as e:
        return jsonify({"ok": False, "msg": str(e)}), 400
    now = datetime.now().isoformat(timespec="seconds")
    conn = sqlite3.connect(DB_PATH)
    cur = conn.execute(
        "INSERT INTO questions (course, chapter, qtype, stem, options, answer, source, created_at, images) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, '[]')",
        (f.get("course", "手动添加"), f.get("chapter", "未分类"), f["qtype"],
         f["stem"], f["options"], f["answer"], "手动添加", now),
    )
    qid = cur.lastrowid
    conn.commit()
    conn.close()
    return jsonify({"ok": True, "id": qid})


@app.route("/api/bank/question/<int:qid>", methods=["PUT"])
def api_bank_update(qid):
    data = request.get_json() or {}
    try:
        f = _parse_editable_payload(data, partial=True)
    except ValueError as e:
        return jsonify({"ok": False, "msg": str(e)}), 400
    if not f:
        return jsonify({"ok": False, "msg": "没有要更新的字段"}), 400
    conn = sqlite3.connect(DB_PATH)
    exists = conn.execute("SELECT 1 FROM questions WHERE id = ?", (qid,)).fetchone()
    if not exists:
        conn.close()
        return jsonify({"ok": False, "msg": "题目不存在"}), 404
    sets = ", ".join(f"{k} = ?" for k in f)
    conn.execute(f"UPDATE questions SET {sets} WHERE id = ?", list(f.values()) + [qid])
    # 题干/选项/答案改了，旧解析和旧复习进度都不再可信
    if any(k in f for k in ("stem", "options", "answer")):
        conn.execute("DELETE FROM explanations WHERE question_id = ?", (qid,))
        conn.execute("DELETE FROM spaced WHERE question_id = ?", (qid,))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})


@app.route("/api/bank/question/<int:qid>", methods=["DELETE"])
def api_bank_delete(qid):
    conn = sqlite3.connect(DB_PATH)
    exists = conn.execute("SELECT 1 FROM questions WHERE id = ?", (qid,)).fetchone()
    if not exists:
        conn.close()
        return jsonify({"ok": False, "msg": "题目不存在"}), 404
    conn.execute("DELETE FROM questions WHERE id = ?", (qid,))
    conn.execute("DELETE FROM reviews WHERE question_id = ?", (qid,))
    conn.execute("DELETE FROM spaced WHERE question_id = ?", (qid,))
    conn.execute("DELETE FROM explanations WHERE question_id = ?", (qid,))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})


@app.route("/api/image/<path:name>")
def api_image(name):
    from flask import send_from_directory
    # 防目录穿越：只允许文件名
    if "/" in name or "\\" in name or ".." in name:
        return "forbidden", 403
    path = IMAGES_DIR / name
    if not path.exists():
        return "not found", 404
    return send_from_directory(str(IMAGES_DIR), name)


def text_match(user_text, answer):
    """填空/简答文本比对：忽略大小写、空白、标点；多空用逗号/分号/空格分隔时逐空比对。"""
    def norm(s):
        s = str(s or "").lower()
        s = re.sub(r"[\s,，;；、。.\-_/\\()（）\[\]【】'\"：:]", "", s)
        return s
    if not answer or not user_text:
        return False
    ua, aa = norm(user_text), norm(answer)
    if not ua or not aa:
        return False
    if ua == aa:
        return True
    # 答案里含多个空（如「进程;线程」），用户用逗号分隔作答，逐空比对
    parts = re.split(r"[,，;；]", answer)
    if len(parts) > 1:
        ups = re.split(r"[,，;；]", user_text)
        if len(ups) == len(parts):
            return all(norm(u) == norm(a) for u, a in zip(ups, parts))
    return False


@app.route("/api/check", methods=["POST"])
def api_check():
    data = request.get_json() or {}
    qid = data.get("id")
    choice = str(data.get("choice") or "").strip()
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT answer, qtype FROM questions WHERE id = ?", (qid,)).fetchone()
    if row is None:
        conn.close()
        return jsonify({"ok": False, "msg": "题目不存在"}), 404
    answer = row["answer"] or ""
    qtype = row["qtype"]
    if qtype in ("blank", "short"):
        correct = text_match(choice, answer)
    else:
        normalized_choice = "".join(sorted(c for c in choice.upper() if c.isalpha())).upper()
        normalized_answer = "".join(sorted(c for c in answer if c.isalpha())).upper()
        correct = bool(answer) and normalized_choice == normalized_answer
    conn.execute(
        "INSERT INTO reviews (question_id, correct, choice, reviewed_at) VALUES (?, ?, ?, ?)",
        (qid, 1 if correct else 0, choice, datetime.now().isoformat(timespec="seconds")),
    )
    sched = schedule_after_review(conn, qid, correct)
    conn.commit()
    conn.close()
    sched["reviewLabel"] = due_label(sched)
    return jsonify({
        "ok": True,
        "correct": correct,
        "answer": answer,
        "typeLabel": TYPE_LABELS.get(qtype, "题目"),
        **sched,
    })


@app.route("/api/reveal/<int:qid>")
def api_reveal(qid):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT answer, qtype FROM questions WHERE id = ?", (qid,)).fetchone()
    if row is None:
        conn.close()
        return jsonify({"ok": False, "msg": "题目不存在"}), 404
    # 点「查看答案」等同于这次没答对：熟悉度打回 0，明天重新练
    sched = schedule_after_review(conn, qid, False)
    conn.commit()
    conn.close()
    sched["reviewLabel"] = due_label(sched)
    return jsonify({
        "ok": True,
        "answer": row["answer"] or "（该题未抓取到答案，请自行核对）",
        "typeLabel": TYPE_LABELS.get(row["qtype"], "题目"),
        **sched,
    })


@app.route("/api/history")
def api_history():
    """最近作答记录：做过哪些题、当时选了什么、对错、时间。"""
    limit = min(int(request.args.get("limit", 30)), 100)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT r.id, r.question_id, r.correct, r.choice, r.reviewed_at, "
        "q.stem, q.qtype, q.answer, q.course, q.chapter "
        "FROM reviews r JOIN questions q ON q.id = r.question_id "
        "ORDER BY r.id DESC LIMIT ?", (limit,)
    ).fetchall()
    conn.close()
    items = []
    for r in rows:
        d = dict(r)
        d["typeLabel"] = TYPE_LABELS.get(d["qtype"], "题目")
        if d["qtype"] == "true_false":
            d["answer"] = "".join("正确" if c == "A" else ("错误" if c == "B" else c)
                                  for c in (d["answer"] or ""))
        items.append(d)
    return jsonify({"ok": True, "history": items})


@app.route("/api/history/clear", methods=["POST"])
def api_history_clear():
    clear_reviews()
    return jsonify({"ok": True})


EXPLAIN_PROMPT = """你是一位耐心的考试辅导老师。请针对下面这道题给出清晰的解析，帮助学生在不看答案的情况下真正理解。
要求：
1. 先说正确答案是什么、为什么对；
2. 若是选择题，逐个说明其他选项为什么错；
3. 简要归纳涉及的知识点；
4. 最后给一句便于记忆的口诀或提示；
5. 用中文，条理分明，总长控制在 400 字以内；
6. 直接输出解析正文，不要输出 JSON、不要 markdown 代码块。

题目信息：
"""


def call_llm_for_explanation(question):
    if not llm_config["base"] or not llm_config["key"]:
        raise ValueError("请先在复习页或资料页配置大模型接口地址、模型名和 API Key")
    opts = json.loads(question["options"] or "{}")
    lines = [
        "题型：" + TYPE_LABELS.get(question["qtype"], "题目"),
        "课程：" + question["course"],
        "题干：" + question["stem"],
    ]
    if opts:
        lines.append("选项：" + "；".join(f"{k}. {v}" for k, v in opts.items()))
    ans = question["answer"] or "（题库里没有抓到答案，请根据题干推断并说明不确定之处）"
    if question["qtype"] == "true_false" and ans in ("A", "B"):
        ans = "正确" if ans == "A" else "错误"
    lines.append("参考答案：" + ans)
    url = llm_config["base"] + "/chat/completions"
    headers = {
        "Content-Type": "application/json",
        "Authorization": "Bearer " + llm_config["key"],
    }
    payload = {
        "model": llm_config["model"] or "gpt-4o-mini",
        "messages": [
            {"role": "system", "content": "你是一位善于讲解的考试辅导老师，回答准确、简洁、有条理。"},
            {"role": "user", "content": EXPLAIN_PROMPT + "\n".join(lines)},
        ],
        "temperature": 0.3,
    }
    r = requests.post(url, headers=headers, json=payload, timeout=120)
    r.raise_for_status()
    return (r.json()["choices"][0]["message"]["content"] or "").strip()


@app.route("/api/explain/<int:qid>")
def api_explain(qid):
    """AI 解析：优先读缓存；加 ?refresh=1 强制重新生成。"""
    refresh = request.args.get("refresh") == "1"
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    row = conn.execute(
        "SELECT id, course, chapter, qtype, stem, options, answer FROM questions WHERE id = ?",
        (qid,)
    ).fetchone()
    if row is None:
        conn.close()
        return jsonify({"ok": False, "msg": "题目不存在"}), 404
    if not refresh:
        cached = conn.execute(
            "SELECT content, model, created_at FROM explanations WHERE question_id = ?", (qid,)
        ).fetchone()
        if cached:
            conn.close()
            return jsonify({
                "ok": True, "content": cached["content"], "model": cached["model"],
                "createdAt": cached["created_at"], "cached": True,
            })
    try:
        content = call_llm_for_explanation(row)
    except requests.RequestException as e:
        conn.close()
        return jsonify({"ok": False, "msg": f"模型请求失败：{e}"}), 502
    except (KeyError, IndexError, ValueError) as e:
        conn.close()
        return jsonify({"ok": False, "msg": str(e) or "模型返回格式异常"}), 502
    if not content:
        conn.close()
        return jsonify({"ok": False, "msg": "模型没有返回解析内容"}), 502
    model = llm_config["model"] or "gpt-4o-mini"
    now = datetime.now().isoformat(timespec="seconds")
    conn.execute(
        "INSERT OR REPLACE INTO explanations (question_id, content, model, created_at) VALUES (?, ?, ?, ?)",
        (qid, content, model, now),
    )
    conn.commit()
    conn.close()
    return jsonify({"ok": True, "content": content, "model": model, "createdAt": now, "cached": False})


@app.route("/api/export")
def api_export():
    """导出题库：format=json 完整备份 / format=csv Excel 可打开。"""
    fmt = request.args.get("format", "json").lower()
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT id, course, chapter, qtype, stem, options, answer, source, created_at, images "
        "FROM questions ORDER BY course, chapter, id"
    ).fetchall()
    conn.close()
    if fmt == "csv":
        import csv
        import io
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["id", "课程", "章节", "题型", "题干", "选项", "答案", "来源", "创建时间"])
        for r in rows:
            opts = json.loads(r["options"] or "{}")
            opt_str = " | ".join(f"{k}. {v}" for k, v in sorted(opts.items()))
            w.writerow([r["id"], r["course"], r["chapter"], TYPE_LABELS.get(r["qtype"], r["qtype"]),
                        r["stem"], opt_str, r["answer"], r["source"], r["created_at"]])
        data = buf.getvalue().encode("utf-8-sig")
        return Response(data, mimetype="text/csv; charset=utf-8",
                        headers={"Content-Disposition": "attachment; filename=xxt-questions.csv"})
    items = [{
        "id": r["id"], "course": r["course"], "chapter": r["chapter"],
        "type": r["qtype"], "typeLabel": TYPE_LABELS.get(r["qtype"], r["qtype"]),
        "stem": r["stem"], "options": json.loads(r["options"] or "{}"),
        "answer": r["answer"], "source": r["source"], "createdAt": r["created_at"],
        "images": json.loads(r["images"] or "[]"),
    } for r in rows]
    return Response(
        json.dumps({"version": 1, "count": len(items), "questions": items}, ensure_ascii=False, indent=2),
        mimetype="application/json; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=xxt-questions.json"},
    )


@app.route("/api/clear", methods=["POST"])
def api_clear():
    clear_all()
    return jsonify({"ok": True})


def _port_available(port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.4)
        return s.connect_ex(("127.0.0.1", port)) != 0


def _is_our_service(port):
    try:
        r = requests.get(f"http://127.0.0.1:{port}/api/stats", timeout=1.5)
        return r.ok and "total" in r.json()
    except Exception:
        return False


def _pause():
    try:
        input("\n按回车退出...")
    except (EOFError, KeyboardInterrupt):
        pass


def main():
    host = os.environ.get("XXT_HOST", "127.0.0.1")
    port = int(os.environ.get("XXT_PORT", "8765"))

    # 已经有一个实例在跑：直接打开浏览器，避免重复启动
    if not _port_available(port) and _is_our_service(port):
        webbrowser.open(f"http://127.0.0.1:{port}")
        print(f"服务已经在运行：http://127.0.0.1:{port}")
        _pause()
        return

    # 端口被别的程序占用：往后找一个空闲端口
    if not _port_available(port):
        for candidate in range(port + 1, port + 11):
            if _port_available(candidate):
                port = candidate
                break
        else:
            print(f"端口 {port} 及后续 10 个端口都被占用，请先关闭占用程序。")
            _pause()
            return

    url = f"http://127.0.0.1:{port}"
    print("=" * 60)
    print("  学习通复习助手 已启动")
    print(f"  本地地址：{url}")
    print(f"  题库数据：{BASE / 'data'}")
    if host != "127.0.0.1":
        print(f"  局域网访问：http://<本机IP>:{port}")
    print("  关闭这个窗口即可停止服务")
    print("=" * 60)

    if os.environ.get("XXT_NO_BROWSER") != "1":
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()

    try:
        app.run(host=host, port=port, debug=False, use_reloader=False)
    except OSError as e:
        print(f"\n启动失败：{e}")
        _pause()


if __name__ == "__main__":
    main()
