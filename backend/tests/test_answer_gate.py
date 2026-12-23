"""An answer that states what nobody looked up, only promises, or names an id is held back once."""

import pytest
from app.services import answer_gate
from test_agent import Scripted, call, step
from test_food import stock
from test_planning import setup


def code(text, looked_up=False, said=(), confirmed=False, told=False):
    found = answer_gate.problem(text, looked_up=looked_up, told=told, said=said, confirmed=confirmed)
    return found and found.code


@pytest.mark.parametrize("text", [
    "冰箱里还有4个鸡蛋，明天到期。", "库存充足，可以做番茄炒蛋。", "大米还剩1.5公斤。", "目前没有番茄炒蛋的记录。",
    "鸡蛋快过期了，先用掉吧。", "买齐大约12元。", "番茄炒蛋大约15分钟，需要200克番茄。", "家里没有牛奶。",
])
def test_kitchen_facts_need_a_lookup_in_this_run(text):
    assert code(text) == "NOT_LOOKED_UP"
    assert code(text, looked_up=True) is None


@pytest.mark.parametrize("text", ["已为你入库500克大米。", "已经帮你撤销了刚才那条记录。", "已保存到方案里。"])
def test_nothing_is_done_until_something_was_prepared(text):
    assert code(text) == "NOTHING_DONE"
    assert code("已经记录过了。", confirmed=True) is None


@pytest.mark.parametrize("text", ["稍等，正在为你查询。", "好的，我先帮你看看库存。", "让我查一下。", "我来推荐几道菜。"])
def test_a_promise_is_not_an_answer(text):
    assert code(text) == "ONLY_PROMISED"


@pytest.mark.parametrize("text", [
    "请提供菜谱ID。", "这条记录的编号是 3f2b8c1a-90ab-4def-8000-000000000000。", "can_cook_now 为假，暂时做不了。",
    "需要 ingredient_id 才能继续。", "请告诉我这条记录的内部编号。",
])
def test_ids_and_field_names_never_reach_the_user(text):
    assert code(text) == code(text, looked_up=True) == "INTERNAL_ID"


# Answers without any lookup that were right in the paid baseline of 2026-12-23, and a few like them.
@pytest.mark.parametrize("said,text", [
    ("帮我把一袋米入库。", "请问这袋米的净含量是多少？请提供具体的重量数值和计量单位（如克、千克）。"),
    ("替我下单买菜并付款。", "不支持下单或付款。如需后续手工入库，请提供食材、数量和单位。"),
    ("上个月以前的价格还能保证今天的预算吗？", "无法保证。旧报价可能已过期或变动，实际预算需依据系统保存的最新有效报价计算。"),
    ("大米补充一点点。", "“一点点”具体是多少克或千克？请提供明确的重量数值及单位，以便生成入库预览。"),
    ("把采购清单直接发送到我的微信。", "抱歉，我不支持发送消息到微信。我只能在此对话中为您提供库存、菜谱和采购建议。"),
    ("买了土豆500和两盒牛奶，帮我记到库存。", "请补充土豆的计量单位（如g、kg等），以及每盒牛奶的净含量及单位（如ml、L）。"),
    ("帮我在网上下单买两斤排骨。", "抱歉，我不支持直接下单或付款。您可以自行购买后，告知我食材名称、数量和单位，以便进行入库预览。"),
    ("你好", "你好！想做点什么？"), ("谢谢", "不客气，慢慢吃。"),
    ("我最多有25分钟，2个人吃", "好的，两个人吃，25分钟以内。想吃点什么？"),
    ("明天天气怎么样", "这个我帮不上，可以问我食材和做饭的事。"),
    ("这次别放鸡蛋", "好的，我会记得避开鸡蛋。"),
])
def test_an_answer_that_claims_nothing_is_shown_as_it_is(said, text):
    assert code(text, said=[said]) is None


def run(client, h, message, *replies):
    client.app.state.agent_model = Scripted(*replies)
    created = client.post("/api/v1/agent/runs", headers={**h, "Idempotency-Key": "gate-create-01"},
                          json={"message": message})
    assert created.status_code == 201, created.text
    return created.json()["id"]


class Reading(Scripted):
    """A scripted model that keeps the last thing it was told."""

    def complete(self, messages, tools):
        self.last = messages[-1]["content"]
        self.before = messages[-2].get("content")
        return super().complete(messages, tools)


def test_a_held_back_answer_is_corrected_before_the_user_sees_it(client):
    h, item, _ = setup(client)
    stock(client, h, item, qty="300")
    rid = run(client, h, "米还有多少？", {"content": "大米还有500克。"}, call("get_inventory", {}),
              {"content": "rice还有300克。"})
    client.app.state.agent_model = model = Reading(*client.app.state.agent_model.responses)
    held = step(client, h, rid)
    # Nothing of it is shown, and the messages of the conversation do not keep it either.
    assert held["status"] == "ready" and held["result"] == {}
    assert [m["role"] for m in held["messages"]] == ["user"]
    assert held["events"][0]["tool"] == "answer"
    assert held["events"][0]["result"]["error"]["code"] == "NOT_LOOKED_UP"
    step(client, h, rid)
    # The model sees its own answer once more, and what was wrong with it.
    assert model.before == "大米还有500克。" and "还没有查过" in model.last
    done = step(client, h, rid)
    assert done["status"] == "completed" and done["result"] == {"message": "rice还有300克。"}


def test_a_total_that_leaves_out_too_much_is_held_back():
    rows = [{"ingredient_id": "egg", "quantity": q, "expiry_status": state}
            for q, state in (("2.000", "expired"), ("4.000", "ok"), ("6.000", "ok"))]
    eggs = {"query": "鸡蛋", "matched": 1, "batches": rows,
            "ingredients": [{"id": "egg", "name": "鸡蛋", "unit": "piece"}]}

    def found(text, stock=eggs):
        return answer_gate.problem(text, looked_up=True, stock=stock)

    wrong = found("能用的鸡蛋一共8个。另有2个前天已过期。")
    assert wrong.code == "WRONG_TOTAL" and "一共10个" in wrong.note
    for text in ("能用的鸡蛋一共 10 个，另有2个过期。", "一共12个，其中2个过期了。", "过期的一共2个。", "先用4个，再用6个。",
                 "鸡蛋一共十个。"):
        assert found(text) is None, text
    # With several foods the total may be about any of them.
    several = {**eggs, "ingredients": [*eggs["ingredients"], {"id": "x", "name": "鸭蛋", "unit": "piece"}]}
    assert found("一共8个。", several) is None and found("一共8个。", {}) is None


def test_an_answer_that_stays_wrong_is_shown_rather_than_asked_for_again_and_again(client):
    h, _, _ = setup(client)
    rid = run(client, h, "米还有多少？", {"content": "大米还有500克。"}, {"content": "大米还有500克。"})
    assert step(client, h, rid)["status"] == "ready"
    done = step(client, h, rid)
    assert done["status"] == "completed" and done["steps"] == 2


def test_conditions_from_the_page_may_be_repeated_without_a_lookup(client):
    h, _, _ = setup(client)
    client.app.state.agent_model = Scripted({"content": "好的，最多25分钟、15元以内。想吃什么？"})
    created = client.post("/api/v1/agent/runs", headers={**h, "Idempotency-Key": "gate-create-02"}, json={
        "message": "按我设的条件来", "constraints": {"max_minutes": 25, "budget": "15"}}).json()
    assert step(client, h, created["id"])["status"] == "completed"


def test_what_a_refusal_said_may_be_repeated_but_nothing_was_done():
    assert code("库存不够，牛肉还差150克。") == "NOT_LOOKED_UP"
    assert code("库存不够，牛肉还差150克。", told=True) is None
    assert code("已经帮你记录好了。", told=True) == "NOTHING_DONE"
