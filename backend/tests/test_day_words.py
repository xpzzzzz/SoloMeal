"""What the user's words for days mean, seen from one Thursday morning."""

from datetime import date, datetime

import pytest
from app.core.clock import SHANGHAI
from app.services import day_words
from app.services.day_words import DaysUnclear, meals, read

TODAY = date(2026, 12, 24)  # a Thursday
MORNING = datetime(2026, 12, 24, 9, 0, tzinfo=SHANGHAI)


def days(word, today=TODAY):
    """The days as 24 25 26, or +3 for three days from the first free meal on."""
    said = read(word, today)
    return f"+{said.run}" if said.run else " ".join(str(day.day) for day in said.days)


@pytest.mark.parametrize("word,expected", [
    ("今天", "24"), ("今晚", "24"), ("明天", "25"), ("后天", "26"), ("大后天", "27"), ("明早", "25"),
    ("周五", "25"), ("这周五", "25"), ("星期六", "26"), ("礼拜天", "27"), ("周一", "28"), ("下周三", "30"), ("下周一", "28"),
    ("周四", "24"), ("三天", "+3"), ("未来三天", "+3"), ("接下来5天", "+5"), ("一周", "+7"), ("两周", "+14"), ("几天", "+3"),
    ("这周", "24 25 26 27"), ("这周剩下几天", "24 25 26 27"), ("下周", "28 29 30 31 1 2 3"), ("周末", "26 27"),
    ("这周末", "26 27"), ("工作日", "24 25"), ("这周工作日", "24 25"), ("下周工作日", "28 29 30 31 1"),
    ("周一到周五", "24 25"), ("下周一到下周三", "28 29 30"), ("周五到周日", "25 26 27"), ("今天到周六", "24 25 26"),
    ("明天开始三天", "25 26 27"), ("今明两天", "24 25"), ("明后天", "25 26"), ("周六日", "26 27"), ("周一三五", "25 28 30"),
    ("周五和周日", "25 27"), ("明天、周日", "25 27"), ("12-26", "26"), ("12月26日", "26"), ("2026-12-26", "26"), ("26号", "26"),
    ("1月2日", "2"), ("每天", ""),
])
def test_the_days_people_name(word, expected):
    assert days(word) == expected


@pytest.mark.parametrize("word,slots", [
    ("明天中午", ["lunch"]), ("周五晚饭", ["dinner"]), ("今晚", ["dinner"]), ("明早", ["breakfast"]), ("三餐", list(day_words.SLOTS)),
    ("周六三餐", list(day_words.SLOTS)), ("明天午饭和晚饭", ["lunch", "dinner"]), ("这周的晚饭", ["dinner"]), ("周五", []),
])
def test_the_meals_people_name(word, slots):
    assert list(read(word, TODAY).slots) == slots


@pytest.mark.parametrize("word,told", [
    ("昨天", "已经过去了"), ("这周一", "已经过去了"), ("12-20", "已经过去了"), ("下个月", "看不出"), ("春节", "看不出"),
    ("明天午饭、后天晚饭", "拆成几项"), ("三周", "太远了"), ("1月20日", "太远了"), ("13月5日", "看不出"), ("", "看不出"),
])
def test_words_that_mean_no_day_say_why(word, told):
    if not word:
        assert read(word, TODAY) == day_words.Said()
        return
    with pytest.raises(DaysUnclear) as refused:
        read(word, TODAY)
    assert told in refused.value.why and word in refused.value.why


def test_the_week_from_its_last_days():
    sunday = date(2026, 12, 27)
    assert days("工作日", sunday) == "28 29 30 31 1"
    assert days("周末", sunday) == "27"
    assert days("周一到周五", sunday) == "28 29 30 31 1"
    with pytest.raises(DaysUnclear):
        read("这周工作日", sunday)


def named(found):
    return [f"{day.day}{slot[0]}" for day, slot in found]


def test_a_meal_whose_hour_has_passed_is_left_out():
    evening = MORNING.replace(hour=22)
    assert named(meals(["三天"], ("dinner",), MORNING)) == ["24d", "25d", "26d"]
    assert named(meals(["三天"], ("dinner",), evening)) == ["25d", "26d", "27d"]
    assert named(meals(["今天"], ("breakfast", "lunch", "dinner"), MORNING.replace(hour=13))) == ["24l", "24d"]
    # Someone who asks for this very meal eats late; that is theirs to decide.
    assert named(meals(["今晚"], (), evening)) == ["24d"]


def test_days_can_be_taken_out_again():
    assert named(meals(["这周"], ("lunch", "dinner"), MORNING, skip=["周五", "周六晚饭"])) == ["24l", "24d", "26l", "27l", "27d"]


def test_a_date_at_the_turn_of_the_year():
    assert read("1-2", date(2026, 12, 30)).days == (date(2027, 1, 2),)
