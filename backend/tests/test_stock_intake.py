"""What the user bought, from their words to one batch or to one question that asks for everything."""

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
    assert result.batch.expires_on is None and result.batch.location == "fridge"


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
    assert result.note == "一次确认一种；还有牛奶500毫升没记，确认后说一声「继续」。"
    # Only half of it was answered, so only the other half is asked again.
    assert read(foods, first, "每盒250毫升").question == "土豆500的单位是什么，克还是斤？"


def test_a_food_the_kitchen_does_not_list(read):
    with pytest.raises(NameNotFound) as missing:
        read([{"food": "虾仁", "amount": "300", "unit": "克"}], "买了300克虾仁")
    assert missing.value.said == "虾仁"
    # With something else missing as well, both are said in one go.
    asked = read([{"food": "酸奶", "amount": "2", "unit": "盒"}], "酸奶记两盒，规格我忘了。").question
    assert asked.startswith("酸奶每盒多少毫升？") and "食材目录里还没有酸奶" in asked and "添加食材种类" in asked
    # What can be recorded is, and the note says what was left out.
    both = read([{"food": "虾仁", "amount": "300", "unit": "克"}, {"food": "大米", "amount": "2", "unit": "斤"}],
                "买了300克虾仁和2斤大米")
    assert both.name == "大米" and "还没有虾仁" in both.note


def test_date_and_place_are_kept_only_when_the_user_said_them(read):
    entry = {"food": "大米", "amount": "1.5", "unit": "公斤", "expires_on": "2027-3-1", "location": "常温"}
    said = read([entry], "刚买了1.5公斤大米，包装上写明年3月1号到期，放柜子里，入库。").batch
    assert said.expires_on == date(2027, 3, 1) and said.expiry_source == "package" and said.location == "常温"
    unsaid = read([entry], "刚买了1.5公斤大米，入库。").batch
    assert unsaid.expires_on is None and unsaid.expiry_source == "unknown" and unsaid.location == "fridge"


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
