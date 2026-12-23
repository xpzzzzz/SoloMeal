"""The last look at an answer before the user sees it.

Three mistakes show in the text itself: it states kitchen facts that nobody looked up, it promises
to look instead of looking, or it brings up an internal id. An answer that makes one of them is held
back and the model gets one note that says what to do instead, so none of it is a rule it has to
remember on every turn."""

import re
from dataclasses import dataclass

from .spoken import number

SENTENCES = re.compile(r"[^。！？!?；;\n]+[。！？!?；;]?")
INTERNAL = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-|(?<![a-z0-9])(?:uu)?ids?(?![a-z0-9])|(?<![a-z])[a-z]+_[a-z_]+"
    r"|(?:内部|食材|菜谱|记录|批次|用户)的?编号", re.I)
# A question, an example or a condition states nothing about this kitchen.
NOT_A_CLAIM = re.compile(r"[？?]|请|告诉|提供|补充|比如|例如|如果|假如|要是|若|多少|几[个份盒袋克]|需要你|可以(?:帮|替)")
AMOUNT = re.compile(
    r"(\d+(?:\.\d+)?|[一二两三四五六七八九十百半]+)\s*"
    r"(?:克|千克|公斤|斤|kg|g|毫升|升|ml|l|个|只|颗|根|盒|袋|包|瓶|元|块|千卡|分钟)(?![a-z])", re.I)
STOCK = re.compile(
    r"(?:库存|冰箱|家里|现在|目前|当前)[^，。]{0,8}(?:还有|有|剩|只有|没有|没了|不足|不够|充足|足够|够)"
    r"|(?:没有|查不到|找不到|还没)[^，。]{0,8}(?:记录|报价|库存|这道菜)|(?:快|已经?)(?:到期|过期)了")
DONE = re.compile(
    r"已(?:经)?(?:为|帮|给|替)?(?:你|您)?(?:把[^，。]{0,12})?(?:成功)?(?:入库|扣减|扣除|撤销|记录|登记|记好|记下|保存|添加)(?!的|过)")
PROMISE = re.compile(
    r"稍等|请稍候|正在(?:为|帮|给|查|处理|准备)"
    r"|(?:让我|(?:我|现在)(?:先|来|去|这就|马上|会|将|就))(?:先|来|去|就)*(?:帮|为|给|替)?(?:你|您)?(?:先|去)?"
    r"(?:查|看|找|算|推荐|准备|处理|记(?!得|住)|预览)")


@dataclass(frozen=True)
class Problem:
    code: str
    note: str  # What the model is told.


NOT_LOOKED_UP = Problem("NOT_LOOKED_UP", "刚才的回答说到了库存、菜谱、价格或记录，可是这次还没有查过。先调用对应的工具，再按查到的内容回答。")
NOTHING_DONE = Problem("NOTHING_DONE", "刚才的回答说事情已经办好了，可是还没有任何操作。要记录就先调用对应的工具生成待确认的操作；做不到就直说。")
ONLY_PROMISED = Problem("ONLY_PROMISED", "刚才的回答只说会去查，没有结果。现在就调用工具，查到以后再回答。")
INTERNAL_ID = Problem("INTERNAL_ID", "刚才的回答里出现了内部编号或字段名，用户看不懂也不知道。用菜名和食材名重新回答；需要查的自己用工具查。")


def problem(text, *, looked_up, said=(), confirmed=False):
    """The mistake to fix before this text may be shown, or None.

    `looked_up` says whether any tool returned something in this run, `said` is what the user wrote
    in the conversation, and `confirmed` whether the user has already confirmed an operation in it."""
    if INTERNAL.search(text) and not any(INTERNAL.search(one) for one in said):
        return INTERNAL_ID
    if looked_up:
        return None
    if PROMISE.search(text) and not NOT_A_CLAIM.search(text):
        return ONLY_PROMISED
    claims = [sentence for sentence in SENTENCES.findall(text) if not NOT_A_CLAIM.search(sentence)]
    if not confirmed and any(DONE.search(sentence) for sentence in claims):
        return NOTHING_DONE
    known = {number(raw) for one in said for raw in re.findall(r"\d+(?:\.\d+)?|[一二两三四五六七八九十百半]+", one)}
    for sentence in claims:
        amounts = [number(raw) for raw in AMOUNT.findall(sentence)]
        if STOCK.search(sentence) or any(value is not None and value not in known and value != 1 for value in amounts):
            return NOT_LOOKED_UP
    return None
