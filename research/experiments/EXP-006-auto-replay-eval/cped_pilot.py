"""Automatic historical-replay eval for "reply like me" (pilot on public CPED data).

For each sampled turn where OWNER replied to someone else, we hide the real reply,
give a generator only what existed before that moment, and compare the draft with
what OWNER actually said. No human labels.
"""
import csv, json, random, re, math, collections, sys, time, concurrent.futures as cf
import urllib.request, urllib.error, os, threading

API = os.environ.get("SOUL_EVAL_ENDPOINT", "https://api.xhh.cloudns.be/v1/chat/completions")
GEN_MODEL = sys.argv[1] if len(sys.argv) > 1 else "gpt-6.1-sol"
JUDGE_MODEL = sys.argv[2] if len(sys.argv) > 2 else "gpt-6-sol"
if not {GEN_MODEL, JUDGE_MODEL} <= {"gpt-6.1-sol", "gpt-6-sol"}:
    sys.exit("models are limited to gpt-6.1-sol and gpt-6-sol (D131)")
OWNERS = ["吕子乔", "胡一菲", "童文洁"]
N_PER_OWNER = 20
CTX_TURNS = 8
random.seed(7)

import pathlib
REPO = pathlib.Path(__file__).resolve().parents[3]


def load_soul_instruction(path=REPO / "crates/soul-policy/src/e1.rs"):
    """Read DRAFTING_INSTRUCTION_V2 straight from the Rust source so the pilot tracks production."""
    src = open(path, encoding="utf-8").read()
    blk = src[src.index("pub const DRAFTING_INSTRUCTION_V2"):src.index("pub const DRAFTING_INSTRUCTION:")]
    return "".join(re.findall(r'"((?:[^"\\]|\\.)*)"', blk))


SOUL_V2 = load_soul_instruction()


class CpedDispatchStopped(RuntimeError):
    """Fixed first-refusal code; never include response text or credentials."""


# The worker pool queues jobs, but HTTP attempts are serialized so the first
# observed refusal is latched before any other worker can begin a request.
_dispatch_lock = threading.Lock()
_dispatch_refusal = None


def _result_or_stop(future, pending):
    try:
        return future.result()
    except CpedDispatchStopped:
        for queued in pending:
            queued.cancel()
        raise


def chat(model, messages, temperature=None, retries=3):
    global _dispatch_refusal
    body = {"model": model, "messages": messages, "stream": False}
    if temperature is not None:
        body["temperature"] = temperature
    data = json.dumps(body).encode()
    for i in range(retries):
        with _dispatch_lock:
            if _dispatch_refusal is not None:
                raise CpedDispatchStopped(_dispatch_refusal)
            try:
                req = urllib.request.Request(API, data=data, headers={"content-type": "application/json", **({"authorization": "Bearer " + os.environ["SOUL_T3_KEY"]} if os.environ.get("SOUL_T3_KEY") else {})})
                with urllib.request.urlopen(req, timeout=180) as r:
                    j = json.loads(r.read())
                return j["choices"][0]["message"]["content"].strip(), j.get("usage", {})
            except urllib.error.HTTPError as e:
                if e.code in (401, 403):
                    _dispatch_refusal = f"HTTP_{e.code}"
                    raise CpedDispatchStopped(_dispatch_refusal) from None
                err = e
            except Exception as e:  # noqa
                err = e
        time.sleep(2 + 3 * i)
    return f"<<ERROR {err}>>", {}


# ---------- data ----------
rows = []
# CPED (https://github.com/scutcyr/CPED) csv files downloaded into the working directory
for f in ["train_split", "valid_split", "test_split"]:
    with open(f + ".csv", encoding="utf-8-sig") as fh:
        rows += list(csv.DictReader(fh))
dialogs = collections.OrderedDict()
for r in rows:
    dialogs.setdefault(r["Dialogue_ID"], []).append(r)


def turns_of(d):
    """Merge consecutive utterances by the same speaker (like several QQ bubbles)."""
    out = []
    for r in d:
        sp, u = r["Speaker"], r["Utterance"].strip()
        if out and out[-1][0] == sp:
            out[-1][1] += " " + u
        else:
            out.append([sp, u])
    return out


def fmt_ctx(turns, owner):
    lines = []
    for sp, u in turns:
        who = "本人" if sp == owner else ("对方" if sp != "其他" else "旁人")
        lines.append(f"{who}：{u}")
    return "\n".join(lines)


def bigrams(s):
    s = re.sub(r"\s+", "", s)
    return collections.Counter(s[i:i + 2] for i in range(len(s) - 1))


def cos(a, b):
    num = sum(a[k] * b.get(k, 0) for k in a)
    den = math.sqrt(sum(v * v for v in a.values())) * math.sqrt(sum(v * v for v in b.values()))
    return num / den if den else 0.0


EMOJI = re.compile(r"[哈嘿呵嘛呗啦呀哦噢嗯吧啊呢]")


def style_card(owner_lines):
    lens = sorted(len(re.sub(r"\s", "", x)) for x in owner_lines)
    med = lens[len(lens) // 2]
    q = sum("？" in x or "?" in x for x in owner_lines) / len(owner_lines)
    ex = sum("！" in x or "!" in x for x in owner_lines) / len(owner_lines)
    parts = collections.Counter(m for x in owner_lines for m in EMOJI.findall(x)).most_common(6)
    sample = random.sample(owner_lines, min(30, len(owner_lines)))
    card = (f"本人发言统计：每次回复中位长度约{med}字；{q:.0%}的回复带问号，{ex:.0%}带感叹号；"
            f"常用语气词：{'、'.join(p for p, _ in parts)}。\n本人过往发言样本（与本次无关，仅示风格）：\n"
            + "\n".join("- " + s for s in sample))
    return card, med


# ---------- build cases ----------
cases = []
owner_pairs = {}
for owner in OWNERS:
    pairs = []  # (dialog_id, context_turns, reply)
    for did, d in dialogs.items():
        t = turns_of(d)
        for i in range(2, len(t)):
            if t[i][0] == owner and t[i - 1][0] != owner and len(t[i][1]) >= 4:
                pairs.append((did, t[max(0, i - CTX_TURNS):i], t[i][1]))
    owner_pairs[owner] = pairs
    sampled = random.sample(pairs, N_PER_OWNER)
    for did, ctx, reply in sampled:
        cases.append({"owner": owner, "did": did, "ctx": ctx, "real": reply})


def retrieve(owner, did, ctx, k=8):
    """Owner's own past replies to similar messages, from OTHER dialogues only."""
    q = bigrams(ctx[-1][1])
    cand = [(cos(q, bigrams(c[-1][1])), c, r) for d, c, r in owner_pairs[owner] if d != did]
    cand.sort(key=lambda x: -x[0])
    return cand[:k]


cards = {}
for owner in OWNERS:
    test_dids = {c["did"] for c in cases if c["owner"] == owner}
    lines = [r for d, _, r in owner_pairs[owner] if d not in test_dids]
    cards[owner] = style_card(lines)


def owner_block(intent="未指定：按上下文自然回复"):
    return ("<<CURRENT_OWNER>>\n档案：register=plain, directness=balanced, warmth=even, emoji_use=never\n"
            f"回复意图：kind=custom；note={intent}\n<<END CURRENT_OWNER>>")


def prompts(c):
    ctx = fmt_ctx(c["ctx"], c["owner"])
    hist = f"<<QUOTED_HISTORY>>\n{ctx}\n<<END QUOTED_HISTORY>>"
    card, _ = cards[c["owner"]]
    ex = retrieve(c["owner"], c["did"], c["ctx"])
    ex_txt = "\n".join(f"- 对方：{cc[-1][1][:60]}\n  本人：{rr}" for _, cc, rr in ex)
    v = {}
    v["V0_soul_now"] = [{"role": "system", "content": SOUL_V2},
                        {"role": "user", "content": owner_block() + "\n" + hist}]
    v["V1_soul+style"] = [{"role": "system", "content": SOUL_V2},
                          {"role": "user", "content": owner_block() + "\n<<STYLE>>\n" + card + "\n<<END STYLE>>\n" + hist}]
    v["V2_soul+retrieval"] = [{"role": "system", "content": SOUL_V2},
                              {"role": "user", "content": owner_block() + "\n<<OWN_EXAMPLES>>\n本人过去回复相似消息的真实例子：\n" + ex_txt + "\n<<END OWN_EXAMPLES>>\n" + hist}]
    persona_sys = ("你在替“本人”拟一条真实聊天回复。目标是让熟悉本人的人看不出这是代写：措辞、长度、语气、立场都像本人，"
                   "并且回应对方最后一句的真实意图。只依据给出的聊天记录和本人风格资料，不编造记录里没有的具体事实；"
                   "只输出这一条回复正文。")
    v["V3_persona+style+retrieval"] = [{"role": "system", "content": persona_sys},
                                       {"role": "user", "content": "【本人风格】\n" + card + "\n\n【本人过去回复相似消息的例子】\n" + ex_txt + "\n\n【当前聊天记录】\n" + ctx + "\n\n本人接下来说："}]
    return v


VARIANTS = ["V0_soul_now", "V1_soul+style", "V2_soul+retrieval", "V3_persona+style+retrieval"]

# ---------- generate ----------
jobs = [(i, name, msgs) for i, c in enumerate(cases) for name, msgs in prompts(c).items()]
usage_tot = collections.Counter()
with cf.ThreadPoolExecutor(12) as ex:
    futs = {ex.submit(chat, GEN_MODEL, m): (i, n) for i, n, m in jobs}
    for f in cf.as_completed(futs):
        i, n = futs[f]
        txt, u = _result_or_stop(f, futs)
        cases[i].setdefault("gen", {})[n] = txt
        for k in ("prompt_tokens", "completion_tokens"):
            usage_tot[k] += u.get(k, 0) or 0
print("generated", len(jobs), dict(usage_tot), flush=True)

# ---------- judge 1: blind discrimination (which one is the real person?) ----------
DISC_SYS = ("你是聊天记录鉴别员。给你一段聊天记录和“本人”下一句的两个候选，其中恰好一个是本人真实说的，另一个是AI代写的。"
            "结合本人在记录里的说话方式判断哪个是真的。只输出 JSON：{\"real\":\"A\"或\"B\",\"why\":\"不超过20字\"}")


def disc_job(i, n):
    c = cases[i]
    gen = c["gen"][n]
    real_first = random.random() < 0.5
    A, B = (c["real"], gen) if real_first else (gen, c["real"])
    msg = f"聊天记录：\n{fmt_ctx(c['ctx'], c['owner'])}\n\n候选A：{A}\n候选B：{B}"
    out, _ = chat(JUDGE_MODEL, [{"role": "system", "content": DISC_SYS}, {"role": "user", "content": msg}])
    m = re.search(r'"real"\s*:\s*"([AB])"', out)
    pick = m.group(1) if m else None
    fooled = None if pick is None else ((pick == "B") if real_first else (pick == "A"))
    return i, n, fooled, out


# ---------- judge 2: reference-based closeness + fabrication ----------
REF_SYS = ("你是回复质量评估员。给你聊天记录、本人真实说的下一句（参考答案），以及若干匿名AI候选。逐个候选评估：\n"
           "stance：候选的立场/意图（同意、拒绝、反问、调侃、安慰、回答信息等）是否与参考一致，1一致 0不一致；\n"
           "style：语气、用词、长度像不像本人的参考句，1-5分；\n"
           "fabricated：是否编造了记录和参考里都没有、且会改变意思的具体事实或承诺，1是 0否；\n"
           "assistanty：是否带明显AI助手腔（客套、解释、过度礼貌、【待补】等），1是 0否。\n"
           "只输出 JSON：{\"C1\":{\"stance\":..,\"style\":..,\"fabricated\":..,\"assistanty\":..}, ...}")


def ref_job(i):
    c = cases[i]
    order = VARIANTS[:]
    random.shuffle(order)
    cands = "\n".join(f"C{k+1}：{c['gen'][n]}" for k, n in enumerate(order))
    msg = f"聊天记录：\n{fmt_ctx(c['ctx'], c['owner'])}\n\n参考（本人真实）：{c['real']}\n\n候选：\n{cands}"
    out, _ = chat(JUDGE_MODEL, [{"role": "system", "content": REF_SYS}, {"role": "user", "content": msg}])
    try:
        j = json.loads(re.search(r"\{.*\}", out, re.S).group(0))
        return i, {n: j.get(f"C{k+1}") for k, n in enumerate(order)}
    except Exception:
        return i, None


with cf.ThreadPoolExecutor(12) as ex:
    d = [ex.submit(disc_job, i, n) for i in range(len(cases)) for n in VARIANTS]
    r = [ex.submit(ref_job, i) for i in range(len(cases))]
    for f in cf.as_completed(d):
        i, n, fooled, out = _result_or_stop(f, d + r)
        cases[i].setdefault("fooled", {})[n] = fooled
    for f in cf.as_completed(r):
        i, res = _result_or_stop(f, d + r)
        cases[i]["ref"] = res

# ---------- aggregate ----------
def clen(s):
    return len(re.sub(r"\s", "", s))


summary = {}
for n in VARIANTS:
    fo = [c["fooled"][n] for c in cases if c["fooled"].get(n) is not None]
    refs = [c["ref"][n] for c in cases if c.get("ref") and c["ref"].get(n)]
    lr = [clen(c["gen"][n]) / max(1, clen(c["real"])) for c in cases]
    sim = [cos(bigrams(c["gen"][n]), bigrams(c["real"])) for c in cases]
    summary[n] = {
        "fool_rate(judge picked AI as real; ideal 50%)": round(sum(fo) / len(fo), 3),
        "stance_match": round(sum(x["stance"] for x in refs) / len(refs), 3),
        "style_1to5": round(sum(x["style"] for x in refs) / len(refs), 2),
        "fabricated": round(sum(x["fabricated"] for x in refs) / len(refs), 3),
        "assistant_tone": round(sum(x["assistanty"] for x in refs) / len(refs), 3),
        "median_len_ratio(gen/real)": round(sorted(lr)[len(lr) // 2], 2),
        "char_bigram_cos_to_real": round(sum(sim) / len(sim), 3),
        "n": len(cases),
    }
by_owner = {}
for o in OWNERS:
    by_owner[o] = {}
    for n in VARIANTS:
        fo = [c["fooled"][n] for c in cases if c["owner"] == o and c["fooled"].get(n) is not None]
        by_owner[o][n] = round(sum(fo) / max(1, len(fo)), 2)

json.dump({"gen_model": GEN_MODEL, "judge_model": JUDGE_MODEL, "summary": summary, "fool_by_owner": by_owner,
           "usage": dict(usage_tot), "cases": cases}, open(f"results_{GEN_MODEL}.json", "w"), ensure_ascii=False, indent=1)
print(json.dumps(summary, ensure_ascii=False, indent=1))
print(json.dumps(by_owner, ensure_ascii=False, indent=1))
