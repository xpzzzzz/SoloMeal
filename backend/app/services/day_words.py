"""Which meals the user's words for days mean: 明晚, 周三, 这周工作日, 周一到周五, 三天, 12-25.

The assistant's model copies those words into a tool call. Turning them into dates is done here,
because a model that counts days itself is off by one often enough to ruin a plan."""

import re
from dataclasses import dataclass
from datetime import date, timedelta

from ..core.errors import AppError
from .spoken import number

SLOTS = ("breakfast", "lunch", "dinner")
NAMES = {"breakfast": "早饭", "lunch": "午饭", "dinner": "晚饭"}
# The hour of the day after which nobody starts cooking that meal any more.
OVER = {"breakfast": 10, "lunch": 14, "dinner": 21}
# How far ahead a plan may reach, today included.
HORIZON = 14
WEEKDAYS = {**{char: index for index, char in enumerate("一二三四五六日")}, "天": 6}
NEAR = {"大后天": 3, "今天": 0, "今日": 0, "明天": 1, "明日": 1, "后天": 2, "后日": 2}
SLOT_WORDS = (
    (re.compile(r"(?:一日)?三餐|三顿饭"), SLOTS), (re.compile(r"早午晚(?:餐|饭)?"), SLOTS),
    (re.compile(r"早餐|早饭|早上|早晨|早点|(?<=[今明日天])早"), ("breakfast",)),
    (re.compile(r"午餐|午饭|中餐|中饭|中午|(?<=[今明日天])午"), ("lunch",)),
    (re.compile(r"晚餐|晚饭|晚上|夜里|傍晚|(?<=[今明日天一二三四五六])晚"), ("dinner",)),
)
FILLER = re.compile(r"[\s的]|每天|天天|每日|每顿|做饭|吃饭|开始$|都$|饭$")
LEAD = re.compile(r"^(?:从|在|就|未来|接下来|往后|之后|以后|后面|接着|最近|近|这|剩下|剩余|其余)+")
SPLIT = re.compile(r"[、,，/;；]|和|跟|以及|还有|加上")
RANGE = re.compile(r"^(.+?)(?:到|至|~|～|—+|–)(.+)$")


class DaysUnclear(AppError):
    """The words cannot be turned into days. `why` tells the model how to say it instead."""

    def __init__(self, word, why):
        super().__init__(422, "DAYS_UNCLEAR", "Cannot tell which days are meant")
        self.why = f"「{word}」{why}"


@dataclass(frozen=True)
class Said:
    """The days one expression means and the meals it names. `run` counts days from the first one
    on which there still is a meal to cook."""

    days: tuple = ()
    slots: tuple = ()
    run: int = 0


def read(word, today):
    text = re.sub(r"礼拜|星期", "周", str(word).strip())
    apart = [part for part in SPLIT.split(text) if any(words.search(part) for words, _ in SLOT_WORDS)
             and _without_slots(part)]
    if len(apart) > 1:  # 明天午饭、后天晚饭 is not both meals on both days.
        raise DaysUnclear(word, "说的是不同日子的不同餐，拆成几项分别写。")
    slots = []
    for words, meant in SLOT_WORDS:
        if words.search(text):
            slots += [slot for slot in meant if slot not in slots]
    text = _without_slots(text)
    slots = tuple(slot for slot in SLOTS if slot in slots)
    if not text:
        return Said(slots=slots)
    days, run = _days(text, today, str(word))
    late = [day for day in days if (day - today).days >= HORIZON]
    if late or run > HORIZON:
        raise DaysUnclear(word, "太远了，最多安排到两周以内。")
    return Said(tuple(sorted(set(days))), slots, run)


def _without_slots(text):
    for words, _ in SLOT_WORDS:
        text = words.sub("", text)
    text = re.sub(r"^[、,，和跟]+|[、,，和跟]+$", "", FILLER.sub("", text))
    return re.sub(r"^(今|明)$", r"\1天", text)


def _days(text, today, word):
    """(dates, 0) or ([], a number of days that starts with the first free meal)."""
    spread = re.fullmatch(r"(这|本|下)?周([一二三四五六日天]{2,})", text)
    if spread:  # 周一三五, 周六日
        return [_weekday((spread[1] or "") + "周" + char, today, word) for char in spread[2]], 0
    text = re.sub(r"(?<=[一二三四五六日天])(?=[这本下]?周[一二三四五六日天])", "、", text)
    parts = [part for part in SPLIT.split(text) if part]
    if len(parts) > 1:
        found = []
        for part in parts:
            days, run = _days(part, today, word)
            found += days or [today + timedelta(days=n) for n in range(run)]
        return found, 0
    several = re.fullmatch(r"(今明后|今明|明后)天?([两二三]天)?", text)
    if several:
        return [today + timedelta(days="今明后".index(char)) for char in several[1]], 0
    if whole := _span(text, today, word):
        return whole, 0
    started = re.fullmatch(r"(?:从)?(.+?)(?:开始|起)(?:的)?(.+)", text)
    bare = LEAD.sub("", started[2] if started else text)
    if (length := _length(bare)) is not None:
        if not started:
            return [], length
        first = _days(started[1], today, word)[0]
        if first:
            return [first[0] + timedelta(days=n) for n in range(length)], 0
    ends = RANGE.match(text) or re.match(r"^(周[一二三四五六日天])[-－](周[一二三四五六日天])$", text)
    if ends:
        return _between(LEAD.sub("", ends[1]) if "周" not in ends[1] else ends[1], ends[2], today, word), 0
    return [_day(text, today, word)], 0


def _length(text):
    """三天 is three, 一周 is seven, 几天 is a few."""
    if re.fullmatch(r"[几多]天内?", text):
        return 3
    counted = re.fullmatch(r"([\d一二两三四五六七八九十]+)(天|日|个?周)(?:内|里|之内)?", text)
    if not counted or (counted[2] == "日" and counted[1].isdigit()):
        return None
    value = number(counted[1])
    if value is None or value < 1:
        return None
    return int(value) * (7 if "周" in counted[2] else 1)


def _span(text, today, word):
    """The parts of a week people have a name for."""
    match = re.fullmatch(r"(这个?|本|下个?|剩下|剩余)?周?(工作日|周末|末|平日)", text)
    whole = re.fullmatch(r"(这个?|本|下个?)周(?:剩下|剩余|内|里|全部|所有)*(?:几天|天)?", text)
    if not match and not whole:
        return None
    following = ((match or whole)[1] or "").startswith("下")
    monday = today - timedelta(days=today.weekday()) + timedelta(days=7 if following else 0)
    wanted = range(7) if whole else range(5, 7) if "末" in match[2] else range(5)
    days = [monday + timedelta(days=n) for n in wanted]
    ahead = [day for day in days if day >= today]
    if not ahead:  # 工作日 said on a Saturday means the coming ones, 这周工作日 does not.
        if match[1]:
            raise DaysUnclear(word, "已经过去了，问用户是不是下周。")
        ahead = [day + timedelta(days=7) for day in days]
    return ahead


def _between(first, last, today, word):
    end = _day(last, today, word)
    try:
        start = _day(first, today, word)
    except DaysUnclear:
        if "已经过" not in _reason(first, today):
            raise
        start = today
    if start > end:
        # 周一到周五 on a Wednesday is the rest of this week, on a Saturday the week to come.
        if re.fullmatch(r"周[一二三四五六日天]", first) and end >= today and (end - today).days < 7:
            start = today
        else:
            end += timedelta(days=7) if last.startswith("周") else timedelta(0)
    if start > end:
        raise DaysUnclear(word, "前后颠倒了，改成从早到晚。")
    return [start + timedelta(days=n) for n in range((end - start).days + 1)]


def _reason(text, today):
    try:
        _day(text, today, text)
    except DaysUnclear as exc:
        return exc.why
    return ""


def _weekday(text, today, word):
    match = re.fullmatch(r"(这个?|本|下个?)?周([一二三四五六日天])", text)
    if not match:
        return None
    index, monday = WEEKDAYS[match[2]], today - timedelta(days=today.weekday())
    if (match[1] or "").startswith("下"):
        return monday + timedelta(days=7 + index)
    day = monday + timedelta(days=index)
    if day < today:
        if match[1]:
            raise DaysUnclear(word, "已经过去了，问用户是不是下周。")
        day += timedelta(days=7)
    return day


def _day(text, today, word):
    text = LEAD.sub("", text) if not re.match(r"^这个?周", text) else text
    if text in NEAR:
        return today + timedelta(days=NEAR[text])
    if (day := _weekday(text, today, word)) is not None:
        return day
    if text in ("昨天", "前天"):
        raise DaysUnclear(word, "已经过去了，只能安排今天和以后的饭。")
    written = re.fullmatch(r"(?:(\d{4})[-年/.])?(\d{1,2})[-月/.](\d{1,2})[日号]?", text)
    alone = re.fullmatch(r"(\d{1,2})[日号]", text)
    try:
        if written:
            year, month, day = int(written[1] or today.year), int(written[2]), int(written[3])
            found = date(year, month, day)
            if found < today and not written[1] and (today - found).days > 180:
                found = date(year + 1, month, day)
        elif alone:
            found = today.replace(day=int(alone[1]))
            if found < today:
                found = (today.replace(day=1) + timedelta(days=32)).replace(day=int(alone[1]))
        else:
            found = None
    except ValueError:
        found = None
    if found is None:
        raise DaysUnclear(word, "看不出是哪几天。改成 明天、周三、12-25、三天、这周工作日、周一到周五 这样的说法重试。")
    if found < today:
        raise DaysUnclear(word, "已经过去了，只能安排今天和以后的饭。")
    return found


def is_open(day, slot, now):
    """Whether there is still time to cook that meal."""
    return day > now.date() or (day == now.date() and now.hour < OVER[slot])


def meals(words, slots, now, *, skip=(), only=None):
    """Every (date, slot) the words mean, in order. `slots` are the meals the user named apart from
    the days; without any, a word that names none leaves them to the caller.

    A meal of today whose hour has passed is left out, unless that very meal was asked for."""
    today, found = now.date(), []
    without = [read(word, today) for word in skip]
    for word in words:
        said = read(word, today)
        wanted = said.slots or tuple(slots)
        days = said.days
        if said.run:
            first = today if any(is_open(today, slot, now) for slot in wanted) else today + timedelta(days=1)
            days = [first + timedelta(days=n) for n in range(said.run)]
        elif not days:
            days = only or ()
        plain = len(days) == 1 and len(wanted) == 1
        found += [(day, slot) for day in days for slot in wanted if plain or is_open(day, slot, now)]
    skipped = {(day, slot) for said in without for day in said.days for slot in (said.slots or SLOTS)}
    return sorted({meal for meal in found if meal not in skipped}, key=lambda meal: (meal[0], SLOTS.index(meal[1])))
