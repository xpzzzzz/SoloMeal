"""Quantities as people say them."""

from decimal import Decimal

import pytest
from app.services.spoken import bare, base, kind, number, plain, stated, unit


@pytest.mark.parametrize("text,value", [
    ("500", "500"), ("1.5", "1.5"), ("0.25", "0.25"), ("半", "0.5"), ("两", "2"), ("十", "10"), ("十二", "12"),
    ("二十", "20"), ("一百", "100"), ("一百五", "150"), ("一百零五", "105"), ("三百五十", "350"),
    ("两千", "2000"), ("一万二", "12000"),
])
def test_definite_numbers_are_read(text, value):
    assert number(text) == Decimal(value)


@pytest.mark.parametrize("text", ["两三", "三四百", "几", "一点", "", "许多", "NaN", "Infinity"])
def test_a_range_or_a_vague_word_is_not_a_number(text):
    assert number(text) is None


@pytest.mark.parametrize("text,expected", [
    ("给大米增加200克库存", [("200", "克")]),
    ("买了3盒牛奶，每盒250毫升", [("3", "盒"), ("250", "毫升")]),
    ("刚买了1.5公斤大米", [("1.5", "公斤")]),
    ("两盒牛奶", [("2", "盒")]),
    ("三两瘦肉", [("3", "两")]),
    ("一斤半土豆", [("1.5", "斤")]),
    ("半斤虾仁和十二个鸡蛋", [("0.5", "斤"), ("12", "个")]),
    ("500g面粉、1.5L牛奶", [("500", "g"), ("1.5", "l")]),
    ("500来克", [("500", "克")]),
    ("买了土豆500", []),
    ("大米补充一点点", []),
    ("来一些青菜，大概两三个番茄", []),
])
def test_stated_amounts(text, expected):
    assert [(plain(found.value), found.word) for found in stated(text)] == expected


def test_a_number_without_a_unit_is_told_from_one_with():
    assert bare(500, "买了土豆500和两盒牛奶")
    assert not bare(500, "买了500克土豆和两盒牛奶")
    assert not bare(2, "买了土豆500和两盒牛奶")


@pytest.mark.parametrize("value,word,grams", [
    ("2", "斤", "1000"), ("3", "两", "150"), ("0.25", "千克", "250"), ("1.5", "kg", "1500"), ("1", "打", "12")])
def test_measures_become_the_unit_stock_is_kept_in(value, word, grams):
    assert base(Decimal(value), word) == Decimal(grams)


def test_a_package_measures_nothing_and_an_unknown_word_is_no_unit():
    assert kind("盒") == "package" and kind("斤") == "g" and kind("毫升") == "ml" and kind("颗") == "piece"
    assert unit("每盒") == "盒" and unit(" KG ") == "kg"
    assert unit("一点") is None and unit("") is None and unit(None) is None
