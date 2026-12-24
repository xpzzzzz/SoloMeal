"""What the user bought, from their words to one list or to one question that asks for everything."""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from app.schemas.agent_tools import StockUpInput
from app.services import food, stock_intake
from app.services.food_names import NameNotFound
from test_identity import account, auth

TODAY = date(2026, 12, 23)


@pytest.fixture
def read(client):
    """Reads one tool call against what the user wrote, in a kitchen of ten foods."""
    _, token = account(client, "intake")
    h = auth(token)
    ids = {}
    for name, unit in (("大米", "g"), ("土豆", "g"), ("番茄", "g"), ("牛奶", "ml"), ("鸡蛋", "piece")):
        ids[name] = client.post("/api/v1/ingredients", headers=h, json={"name": name, "unit": unit}).json()["id"]
    with client.app.state.sessions() as db:
        user = db.get(food.Ingredient, ids["大米"]).user_id

        def run(foods, *texts, today=TODAY):
            body = StockUpInput.model_validate({"foods": foods})
            result = stock_intake.read(db, user, body.foods, texts, today)
            result.name = next((n for n, i in ids.items() if result.batch and str(result.batch.ingredient_id) == i), None)
            return result

        yield run


@pytest.mark.parametrize("entry,text,name,quantity", [
    ({"food": "大米", "amount": 200, "unit": "克"}, "给大米增加200克库存。", "大米", "200"),
    ({"food": "大米", "amount": "0.25", "unit": "千克"}, "我买了0.25千克大米，请准备入库。", "大米", "250"),
    ({"food": "米", "amount": "2", "unit": "斤"}, "买了两斤米", "大米", "1000"),
    # The model did the sum itself; it follows from what was said.
    ({"food": "大米", "amount": "1000", "unit": "g"}, "买了两斤米", "大米", "1000"),
    ({"food": "牛奶", "amount": "3", "unit": "盒", "each_amount": "250", "each_unit": "毫升"},
     "买了3盒牛奶，每盒250毫升，放进去吧。", "牛奶", "750"),
    ({"food": "牛奶", "amount": "750", "unit": "ml"}, "买了3盒牛奶，每盒250毫升，放进去吧。", "牛奶", "750"),
    ({"food": "牛奶", "amount": "3", "unit": "盒"}, "买了3盒牛奶，每盒250毫升，放进去吧。", "牛奶", "750"),
    ({"food": "鸡蛋", "amount": "一", "unit": "打"}, "买了一打鸡蛋", "鸡蛋", "12"),
    ({"food": "鸡蛋", "amount": "10", "unit": "枚"}, "加10个鸡蛋", "鸡蛋", "10"),
    # The user's own unit wins over the one the model wrote down.
    ({"food": "大米", "amount": "2", "unit": "公斤"}, "买了2斤大米", "大米", "1000"),
    ({"food": "大米", "amount": "500克"}, "买了500克大米", "大米", "500"),
    ({"food": "大米"}, "大米补500克", "大米", "500"),
])
def test_a_complete_purchase_becomes_one_batch(read, entry, text, name, quantity):
    result = read([entry], text)
    assert result.question is None, result.question
    assert result.name == name and result.batch.quantity == Decimal(quantity)
    assert result.batch.expires_on is None and result.batch.more == []
    # Nobody said where, so it goes where its kind keeps.
    assert result.batch.location == ("常温" if name == "大米" else "fridge")


@pytest.mark.parametrize("entry,text,asked", [
    ({"food": "大米", "amount": "500"}, "买了500大米，记一下。", "大米500的单位是什么，克还是斤？"),
    # The model filled in the unit stock is kept in; the user never said it.
    ({"food": "大米", "amount": "500", "unit": "克"}, "买了500大米，记一下。", "大米500的单位是什么，克还是斤？"),
    ({"food": "大米", "amount": "1", "unit": "袋"}, "帮我把一袋米入库。", "大米每袋多少克？"),
    ({"food": "大米", "amount": "5", "unit": "千克"}, "帮我把一袋米入库。", "大米要记多少？请带上单位，比如500克或1斤。"),
    ({"food": "大米", "amount": "1", "unit": "袋", "each_amount": "5", "each_unit": "公斤"},
     "帮我把一袋米入库。", "大米每袋多少克？"),
    ({"food": "大米"}, "大米补充一点点。", "大米要记多少？请带上单位，比如500克或1斤。"),
    ({"food": "大米", "amount": "100", "unit": "克"}, "大米补充一点点。", "大米要记多少？请带上单位，比如500克或1斤。"),
    ({"food": "番茄", "amount": "3", "unit": "个"}, "买了3个番茄", "番茄按克记库存，3个一共是多少克？"),
    ({"food": "鸡蛋", "amount": "2", "unit": "盒"}, "买了两盒鸡蛋", "鸡蛋每盒多少个？"),
    ({"food": "番茄", "amount": "2", "unit": "个"}, "买了两三个番茄", "番茄要记多少？请带上单位，比如500克或1斤。"),
])
def test_what_was_not_said_is_asked_and_never_filled_in(read, entry, text, asked):
    result = read([entry], text)
    assert result.batch is None and result.question == asked


def test_everything_missing_is_asked_at_once(read):
    result = read([{"food": "土豆", "amount": "500", "unit": "克"}, {"food": "牛奶", "amount": "2", "unit": "盒"},
                   {"food": "鸡蛋", "amount": "6", "unit": "个"}], "买了土豆500、两盒牛奶和6个鸡蛋，帮我记到库存。")
    assert result.batch is None
    assert result.question == "土豆500的单位是什么，克还是斤？牛奶每盒多少毫升？"


def test_the_answer_to_the_question_completes_the_purchase(read):
    first = "买了土豆500和两盒牛奶，帮我记到库存。"
    foods = [{"food": "土豆", "amount": "500", "unit": "克"},
             {"food": "牛奶", "amount": "2", "unit": "盒", "each_amount": "250", "each_unit": "毫升"}]
    result = read(foods, first, "土豆是克，牛奶一盒250毫升")
    assert result.name == "土豆" and result.batch.quantity == 500
    # Everything of one purchase is confirmed at once.
    [milk] = result.batch.more
    assert (milk.quantity, milk.unit, milk.location, result.note) == (500, "ml", "fridge", None)
    # Only half of it was answered, so only the other half is asked again.
    assert read(foods, first, "每盒250毫升").question == "土豆500的单位是什么，克还是斤？"


def test_a_food_the_kitchen_does_not_list_comes_with_its_first_purchase(read):
    foods = [{"food": "虾仁", "amount": "300", "unit": "克"}, {"food": "大米", "amount": "2", "unit": "斤"},
             {"food": "气泡水", "amount": "6", "unit": "瓶", "each_amount": "330", "each_unit": "毫升"},
             {"food": "速冻水饺", "amount": "1", "unit": "公斤"}, {"food": "柚子", "amount": "2", "unit": "斤"}]
    both = read(foods, "买了300克虾仁、2斤大米、6瓶330毫升的气泡水、1公斤速冻水饺和两斤柚子")
    assert both.note is None and both.batch.name == "虾仁" and both.batch.ingredient_id is None
    assert [(line.name, line.quantity, line.unit, line.location) for line in both.batch.lines] == [
        ("虾仁", 300, "g", "fridge"), (None, 1000, "g", "常温"), ("气泡水", 1980, "ml", "fridge"),
        ("速冻水饺", 1000, "g", "冷冻"), ("柚子", 1000, "g", "fridge")]
    # What is missing is asked for it as for any other. Recipes measure pomelos in grams, so a count
    # is not enough; nobody has a rule for 灯笼果, and it is kept the way the user counts it.
    assert read([{"food": "酸奶", "amount": "2", "unit": "盒"}], "酸奶记两盒，规格我忘了。").question == "酸奶每盒多少毫升？"
    assert read([{"food": "柚子", "amount": "2", "unit": "个"}], "买了2个柚子").question == "柚子按克记库存，2个一共是多少克？"
    assert read([{"food": "灯笼果", "amount": "9", "unit": "个"}], "买了9个灯笼果").batch.unit == "piece"


def test_a_name_close_to_a_listed_food_makes_no_second_one(read):
    # The model can look again with the kitchen's own names before anything is listed twice.
    with pytest.raises(NameNotFound) as missing:
        read([{"food": "黄土豆", "amount": "300", "unit": "克"}], "买了300克黄土豆")
    assert missing.value.said == "黄土豆" and "土豆" in missing.value.choices
    # Nor does a food that the user never named.
    with pytest.raises(NameNotFound):
        read([{"food": "虾仁", "amount": "300", "unit": "克"}], "买了300克海鲜")
    # What can be recorded is, and the note says what was left out.
    both = read([{"food": "黄土豆", "amount": "300", "unit": "克"}, {"food": "大米", "amount": "2", "unit": "斤"}],
                "买了300克黄土豆和2斤大米")
    assert both.name == "大米" and both.batch.more == [] and "还没有黄土豆" in both.note
    asked = read([{"food": "黄土豆", "amount": "2", "unit": "袋"}], "黄土豆记两袋").question
    assert asked.startswith("黄土豆每袋多少克？") and "食材目录里还没有黄土豆" in asked and "添加食材种类" in asked


def test_date_and_place_are_kept_only_when_the_user_said_them(read):
    entry = {"food": "大米", "amount": "1.5", "unit": "公斤", "expires_on": "2027-3-1", "location": "常温"}
    said = read([entry], "刚买了1.5公斤大米，包装上写明年3月1号到期，放柜子里，入库。").batch
    assert said.expires_on == date(2027, 3, 1) and said.expiry_source == "package" and said.location == "常温"
    unsaid = read([entry], "刚买了1.5公斤大米，入库。").batch
    assert unsaid.expires_on is None and unsaid.expiry_source == "unknown"
    cold = read([{**entry, "food": "番茄"}], "刚买了1.5公斤番茄，入库。").batch
    assert cold.location == "fridge", "a place that only the model names does not count"


def test_a_date_that_has_passed_goes_back_to_the_model(read):
    entry = {"food": "大米", "amount": "1.5", "unit": "公斤", "expires_on": "2026-03-01"}
    with pytest.raises(stock_intake.PastDate):
        read([entry], "买了1.5公斤大米，3月1号到期")
    yesterday = {**entry, "expires_on": (TODAY - timedelta(days=1)).isoformat()}
    assert read([yesterday], "还有1.5公斤大米，昨天到期的，记一下").batch.expires_on == TODAY - timedelta(days=1)


@pytest.mark.parametrize("written", ["", "未知", "null", None])
def test_a_field_filled_with_nothing_counts_as_not_said(read, written):
    entry = {"food": "大米", "amount": "500", "unit": written, "each_amount": written, "expires_on": written,
             "location": written}
    assert read([entry], "买了500大米").question == "大米500的单位是什么，克还是斤？"
